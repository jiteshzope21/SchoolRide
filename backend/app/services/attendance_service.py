from datetime import datetime, timezone
from bson import ObjectId
from app.core.exceptions import BadRequestException, ConflictException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import AttendanceStatus, NotificationType, TripStatus, UserRole
from app.schemas.attendance import AttendanceActionRequest, AttendanceCorrectionRequest, TripAttendanceOut
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log
from app.services.notification_service import dispatch_background_notification, notify_parents_for_student
from app.services.trip_service import ACTIVE_TRIP_STATUSES, _authorize_trip_access, _initialize_trip_attendance, record_trip_event


def _to_attendance_out(doc: dict) -> TripAttendanceOut:
    return TripAttendanceOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        trip_id=str(doc["trip_id"]),
        student_id=str(doc["student_id"]),
        student_name=doc["student_name"],
        admission_number=doc.get("admission_number"),
        class_name=doc.get("class_name"),
        division=doc.get("division"),
        stop_id=str(doc["stop_id"]) if doc.get("stop_id") else None,
        stop_name=doc.get("stop_name"),
        stop_address=doc.get("stop_address"),
        status=AttendanceStatus(doc["status"]),
        boarded_at=doc.get("boarded_at"),
        dropped_off_at=doc.get("dropped_off_at"),
        marked_at=doc.get("marked_at"),
        note=doc.get("note"),
    )


async def get_trip_attendance(trip_id: str, actor: UserMeOut) -> list[TripAttendanceOut]:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip ID")
    db = get_database()
    sid = ObjectId(actor.school_id)
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, actor)

    count = await db.trip_attendance.count_documents({"trip_id": trip["_id"], "school_id": sid})
    if count == 0 and trip["status"] in (TripStatus.READY.value, TripStatus.SCHEDULED.value, *ACTIVE_TRIP_STATUSES):
        await _initialize_trip_attendance(db, sid, trip)

    docs = await db.trip_attendance.find({"trip_id": trip["_id"], "school_id": sid}).sort("student_name", 1).to_list(300)
    return [_to_attendance_out(d) for d in docs]


async def mark_attendance_action(
    target_status: AttendanceStatus,
    payload: AttendanceActionRequest,
    actor: UserMeOut,
) -> TripAttendanceOut:
    if not ObjectId.is_valid(payload.trip_id) or not ObjectId.is_valid(payload.student_id):
        raise BadRequestException("Invalid trip_id or student_id")

    db = get_database()
    sid = ObjectId(actor.school_id)
    t_oid = ObjectId(payload.trip_id)
    st_oid = ObjectId(payload.student_id)

    trip = await db.trips.find_one({"_id": t_oid, "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, actor)

    if trip["status"] not in ACTIVE_TRIP_STATUSES:
        raise ConflictException(f"Attendance can only be marked on an active trip (current status: '{trip['status']}')")

    record = await db.trip_attendance.find_one({"school_id": sid, "trip_id": t_oid, "student_id": st_oid})
    if not record:
        raise NotFoundException("Student is not part of this active trip")

    # Idempotency replay check
    if payload.idempotency_key and record.get("last_idempotency_key") == payload.idempotency_key:
        return _to_attendance_out(record)

    current = record["status"]
    if target_status == AttendanceStatus.BOARDED:
        if current == AttendanceStatus.BOARDED.value:
            raise ConflictException("Student is already marked as BOARDED on this trip")
        if current == AttendanceStatus.DROPPED_OFF.value:
            raise ConflictException("Student has already been DROPPED_OFF on this trip")
    elif target_status == AttendanceStatus.DROPPED_OFF:
        if current == AttendanceStatus.DROPPED_OFF.value:
            raise ConflictException("Student is already marked as DROPPED_OFF on this trip")
        if current != AttendanceStatus.BOARDED.value:
            raise ConflictException("Cannot mark DROPPED_OFF before student has been marked BOARDED")
    elif target_status in (AttendanceStatus.ABSENT, AttendanceStatus.NOT_BOARDED, AttendanceStatus.EXCEPTION):
        if current in (AttendanceStatus.BOARDED.value, AttendanceStatus.DROPPED_OFF.value):
            raise ConflictException(f"Cannot mark '{target_status.value}' after student is '{current}'")

    now = datetime.now(timezone.utc)
    updates: dict = {
        "status": target_status.value,
        "marked_at": now,
        "marked_by_user_id": ObjectId(actor.id),
        "updated_at": now,
    }
    if target_status == AttendanceStatus.BOARDED:
        updates["boarded_at"] = now
    elif target_status == AttendanceStatus.DROPPED_OFF:
        updates["dropped_off_at"] = now
    if payload.note is not None:
        updates["note"] = payload.note
    if payload.idempotency_key:
        updates["last_idempotency_key"] = payload.idempotency_key

    await db.trip_attendance.update_one({"_id": record["_id"]}, {"$set": updates})
    await record_trip_event(
        db,
        sid,
        t_oid,
        f"ATTENDANCE_{target_status.value}",
        actor,
        {"student_id": payload.student_id, "stop_id": payload.stop_id or str(record.get("stop_id") or "")},
    )
    updated = await db.trip_attendance.find_one({"_id": record["_id"]})
    if target_status == AttendanceStatus.BOARDED:
        dispatch_background_notification(
            notify_parents_for_student(
                db, sid, st_oid, NotificationType.STUDENT_BOARDED,
                "Student Boarded", f"{record['student_name']} has boarded the school bus.",
                trip_id=t_oid, dedup_prefix=f"trip:{payload.trip_id}:boarded:{payload.student_id}",
            )
        )
    elif target_status == AttendanceStatus.DROPPED_OFF:
        dispatch_background_notification(
            notify_parents_for_student(
                db, sid, st_oid, NotificationType.STUDENT_DROPPED_OFF,
                "Student Dropped Off", f"{record['student_name']} has been dropped off.",
                trip_id=t_oid, dedup_prefix=f"trip:{payload.trip_id}:dropped:{payload.student_id}",
            )
        )
    elif target_status == AttendanceStatus.ABSENT:
        dispatch_background_notification(
            notify_parents_for_student(
                db, sid, st_oid, NotificationType.STUDENT_ABSENT,
                "Student Marked Absent", f"{record['student_name']} was marked absent for this trip.",
                trip_id=t_oid, dedup_prefix=f"trip:{payload.trip_id}:absent:{payload.student_id}",
            )
        )
    return _to_attendance_out(updated)


async def correct_attendance(
    trip_id: str,
    student_id: str,
    payload: AttendanceCorrectionRequest,
    actor: UserMeOut,
) -> TripAttendanceOut:
    if actor.role != UserRole.SCHOOL_ADMIN:
        raise ForbiddenException("Only school administrators can manually correct attendance")
    if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid trip_id or student_id")

    db = get_database()
    sid = ObjectId(actor.school_id)
    t_oid = ObjectId(trip_id)
    st_oid = ObjectId(student_id)

    record = await db.trip_attendance.find_one({"school_id": sid, "trip_id": t_oid, "student_id": st_oid})
    if not record:
        raise NotFoundException("Attendance record not found")

    now = datetime.now(timezone.utc)
    previous_status = record["status"]
    updates: dict = {
        "status": payload.status.value,
        "note": payload.note,
        "marked_at": now,
        "corrected_by_user_id": ObjectId(actor.id),
        "updated_at": now,
    }
    if payload.status == AttendanceStatus.BOARDED and not record.get("boarded_at"):
        updates["boarded_at"] = now
    if payload.status == AttendanceStatus.DROPPED_OFF and not record.get("dropped_off_at"):
        updates["dropped_off_at"] = now

    await db.trip_attendance.update_one({"_id": record["_id"]}, {"$set": updates})
    await record_trip_event(
        db,
        sid,
        t_oid,
        "ATTENDANCE_CORRECTED",
        actor,
        {"student_id": student_id, "from": previous_status, "to": payload.status.value, "note": payload.note},
    )
    await record_audit_log(
        action="ATTENDANCE_MANUAL_CORRECTION",
        entity_type="trip_attendance",
        entity_id=str(record["_id"]),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"trip_id": trip_id, "student_id": student_id, "from": previous_status, "to": payload.status.value, "note": payload.note},
    )
    updated = await db.trip_attendance.find_one({"_id": record["_id"]})
    return _to_attendance_out(updated)

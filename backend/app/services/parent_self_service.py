from datetime import datetime, timezone
from typing import List, Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import AttendanceStatus, NotificationType, TripStatus
from app.schemas.auth import UserMeOut
from app.schemas.parent_self_service import (
    AuthorizedPickupCreate,
    AuthorizedPickupOut,
    AuthorizedPickupReviewAdmin,
    ParentRequestCreate,
    ParentRequestOut,
    ParentRequestUpdateAdmin,
    TransportIntentionOut,
    TransportIntentionUpsert,
)
from app.services.audit_service import record_audit_log
from app.services.notification_service import create_notification, dispatch_background_notification, notify_school_admins
from app.utils.phone import normalize_mobile


async def _get_parent_and_verify_child(db, actor: UserMeOut, student_id: str) -> tuple[dict, dict, ObjectId]:
    if not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid student ID")
    sid = ObjectId(actor.school_id)
    st_oid = ObjectId(student_id)
    parent = await db.parents.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not parent:
        raise ForbiddenException("Parent profile not found")
    if st_oid not in parent.get("linked_student_ids", []):
        raise ForbiddenException("You are not authorized to access this student")
    student = await db.students.find_one({"_id": st_oid, "school_id": sid})
    if not student:
        raise NotFoundException("Student not found")
    return parent, student, sid


def _intention_to_out(doc: dict) -> TransportIntentionOut:
    return TransportIntentionOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        student_id=str(doc["student_id"]),
        date=doc["date"],
        intention=doc["intention"],
        reason=doc.get("reason"),
        submitted_by_role=doc.get("submitted_by_role", "PARENT"),
        submitted_at=doc["submitted_at"],
        updated_at=doc["updated_at"],
    )


async def set_transport_intention(
    actor: UserMeOut,
    student_id: str,
    payload: TransportIntentionUpsert,
) -> TransportIntentionOut:
    db = get_database()
    parent, student, sid = await _get_parent_and_verify_child(db, actor, student_id)
    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()

    if payload.date < today_str:
        raise BadRequestException("Historical dates cannot be modified")

    # Enforce configurable school cutoff for same-day changes
    if payload.date == today_str:
        school = await db.schools.find_one({"_id": sid}, {"configuration": 1})
        cfg = (school or {}).get("configuration") or {}
        now_hhmm = now.strftime("%H:%M")
        morning_cutoff = cfg.get("morning_intention_cutoff_hhmm")
        afternoon_cutoff = cfg.get("afternoon_intention_cutoff_hhmm")
        if morning_cutoff and payload.intention in ("NONE", "AFTERNOON_ONLY") and now_hhmm > str(morning_cutoff):
            raise BadRequestException(
                f"Morning transport cutoff ({morning_cutoff} UTC) has passed. Contact school administration for an override."
            )
        if afternoon_cutoff and payload.intention in ("NONE", "MORNING_ONLY") and now_hhmm > str(afternoon_cutoff):
            raise BadRequestException(
                f"Afternoon transport cutoff ({afternoon_cutoff} UTC) has passed. Contact school administration for an override."
            )

    # Check if an active or completed trip for today has already recorded or started for this student
    if payload.date == today_str:
        active_att = await db.trip_attendance.find_one(
            {
                "school_id": sid,
                "student_id": student["_id"],
                "status": {"$in": [AttendanceStatus.BOARDED.value, AttendanceStatus.DROPPED_OFF.value, AttendanceStatus.ABSENT.value]},
            }
        )
        if active_att:
            trip = await db.trips.find_one({"_id": active_att["trip_id"], "scheduled_date": today_str})
            if trip and trip.get("status") in (TripStatus.IN_PROGRESS.value, TripStatus.COMPLETED.value):
                raise BadRequestException(
                    "Cannot change transport intention after the student has already been marked on today's trip"
                )

    doc = await db.transport_intentions.find_one_and_update(
        {"school_id": sid, "student_id": student["_id"], "date": payload.date},
        {
            "$set": {
                "intention": payload.intention,
                "reason": payload.reason.strip() if payload.reason else None,
                "submitted_by_user_id": ObjectId(actor.id),
                "submitted_by_role": actor.role.value,
                "updated_at": now,
            },
            "$setOnInsert": {
                "school_id": sid,
                "student_id": student["_id"],
                "parent_id": parent["_id"],
                "created_at": now,
                "submitted_at": now,
            },
        },
        upsert=True,
        return_document=True,
    )

    # If a SCHEDULED/READY trip already exists for payload.date (today or future), sync EXPECTED vs NOT_EXPECTED
    if payload.date >= today_str:
        trips_for_date = await db.trips.find(
            {
                "school_id": sid,
                "scheduled_date": payload.date,
                "status": {"$in": [TripStatus.SCHEDULED.value, TripStatus.READY.value]},
            }
        ).to_list(length=100)
        for tr in trips_for_date:
            not_travelling = (
                payload.intention == "NONE"
                or (tr["trip_type"] == "MORNING_PICKUP" and payload.intention == "AFTERNOON_ONLY")
                or (tr["trip_type"] == "AFTERNOON_DROP" and payload.intention == "MORNING_ONLY")
            )
            new_status = AttendanceStatus.NOT_EXPECTED.value if not_travelling else AttendanceStatus.EXPECTED.value
            await db.trip_attendance.update_one(
                {
                    "school_id": sid,
                    "trip_id": tr["_id"],
                    "student_id": student["_id"],
                    "status": {"$in": [AttendanceStatus.EXPECTED.value, AttendanceStatus.NOT_EXPECTED.value]},
                },
                {"$set": {"status": new_status, "note": "Parent intention updated" if not_travelling else None, "updated_at": now}},
            )
            if not_travelling and tr.get("driver_id"):
                drv = await db.drivers.find_one({"_id": tr["driver_id"]}, {"user_id": 1})
                if drv and drv.get("user_id"):
                    dispatch_background_notification(
                        create_notification(
                            db=db,
                            school_id=sid,
                            recipient_user_id=drv["user_id"],
                            notification_type=NotificationType.STUDENT_ABSENT,
                            title="Student Not Travelling Today",
                            message=f"{student.get('full_name')} was marked not travelling ({payload.intention}).",
                            student_id=student["_id"],
                            trip_id=tr["_id"],
                            dedup_key=f"intent:{tr['_id']}:{student['_id']}:{payload.intention}",
                        )
                    )

        if payload.intention != "BOTH":
            dispatch_background_notification(
                notify_school_admins(
                    db,
                    sid,
                    NotificationType.STUDENT_ABSENT,
                    "Parent Transport Update",
                    f"{student.get('full_name')} marked {payload.intention} for {payload.date}.",
                    dedup_prefix=f"admin_intent:{sid}:{student['_id']}:{payload.date}:{payload.intention}",
                    metadata={"student_id": student_id},
                )
            )

    await record_audit_log(
        action="TRANSPORT_INTENTION_SET",
        entity_type="transport_intention",
        entity_id=str(doc["_id"]),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"student_id": student_id, "date": payload.date, "intention": payload.intention},
    )
    return _intention_to_out(doc)


async def admin_override_transport_intention(
    school_id: str,
    student_id: str,
    payload: TransportIntentionUpsert,
    actor: UserMeOut,
) -> TransportIntentionOut:
    if not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid student ID")
    db = get_database()
    sid = ObjectId(school_id)
    st_oid = ObjectId(student_id)
    student = await db.students.find_one({"_id": st_oid, "school_id": sid})
    if not student:
        raise NotFoundException("Student not found")
    now = datetime.now(timezone.utc)
    doc = await db.transport_intentions.find_one_and_update(
        {"school_id": sid, "student_id": st_oid, "date": payload.date},
        {
            "$set": {
                "intention": payload.intention,
                "reason": payload.reason.strip() if payload.reason else "Admin override",
                "submitted_by_user_id": ObjectId(actor.id),
                "submitted_by_role": actor.role.value,
                "updated_at": now,
            },
            "$setOnInsert": {
                "school_id": sid,
                "student_id": st_oid,
                "created_at": now,
                "submitted_at": now,
            },
        },
        upsert=True,
        return_document=True,
    )
    await record_audit_log(
        action="TRANSPORT_INTENTION_ADMIN_OVERRIDE",
        entity_type="transport_intention",
        entity_id=str(doc["_id"]),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"student_id": student_id, "date": payload.date, "intention": payload.intention},
    )
    return _intention_to_out(doc)


async def get_child_calendar(actor: UserMeOut, student_id: str, month_prefix: Optional[str] = None) -> dict:
    db = get_database()
    _, student, sid = await _get_parent_and_verify_child(db, actor, student_id)
    if not month_prefix:
        month_prefix = datetime.now(timezone.utc).date().isoformat()[:7]

    intentions_cursor = db.transport_intentions.find(
        {"school_id": sid, "student_id": student["_id"], "date": {"$regex": f"^{month_prefix}"}}
    ).sort("date", 1)
    intentions = [_intention_to_out(d).model_dump() async for d in intentions_cursor]

    holidays_cursor = db.school_calendar.find(
        {"school_id": sid, "date": {"$regex": f"^{month_prefix}"}}
    ).sort("date", 1)
    holidays = [
        {"date": h["date"], "title": h.get("title", "Holiday"), "is_holiday": bool(h.get("is_holiday", True))}
        async for h in holidays_cursor
    ]

    # Attendance history for trips in that month
    trips_map = {}
    async for tr in db.trips.find({"school_id": sid, "scheduled_date": {"$regex": f"^{month_prefix}"}}):
        trips_map[tr["_id"]] = tr

    attendance_history = []
    if trips_map:
        att_cursor = db.trip_attendance.find(
            {"school_id": sid, "student_id": student["_id"], "trip_id": {"$in": list(trips_map.keys())}}
        )
        async for att in att_cursor:
            tr = trips_map.get(att["trip_id"])
            if tr:
                attendance_history.append(
                    {
                        "date": tr["scheduled_date"],
                        "trip_type": tr["trip_type"],
                        "status": att["status"],
                        "stop_name": att.get("stop_name"),
                        "boarded_at": att.get("boarded_at"),
                        "dropped_off_at": att.get("dropped_off_at"),
                    }
                )

    return {
        "student_id": student_id,
        "month": month_prefix,
        "intentions": intentions,
        "holidays": holidays,
        "attendance_history": attendance_history,
    }


def _req_to_out(doc: dict, parent_name: Optional[str] = None, student_name: Optional[str] = None) -> ParentRequestOut:
    return ParentRequestOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        parent_id=str(doc["parent_id"]),
        parent_name=parent_name or doc.get("parent_name"),
        student_id=str(doc["student_id"]),
        student_name=student_name or doc.get("student_name"),
        request_type=doc["request_type"],
        subject=doc["subject"],
        details=doc["details"],
        effective_date=doc.get("effective_date"),
        status=doc["status"],
        admin_notes=doc.get("admin_notes"),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


async def create_parent_request(actor: UserMeOut, payload: ParentRequestCreate) -> ParentRequestOut:
    db = get_database()
    parent, student, sid = await _get_parent_and_verify_child(db, actor, payload.student_id)
    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "parent_id": parent["_id"],
        "parent_name": parent.get("full_name"),
        "student_id": student["_id"],
        "student_name": student.get("full_name"),
        "request_type": payload.request_type,
        "subject": payload.subject.strip(),
        "details": payload.details.strip(),
        "effective_date": payload.effective_date,
        "status": "SUBMITTED",
        "admin_notes": None,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.parent_requests.insert_one(doc)
    doc["_id"] = res.inserted_id
    await record_audit_log(
        action="PARENT_REQUEST_CREATED",
        entity_type="parent_request",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"request_type": payload.request_type, "student_id": payload.student_id},
    )
    return _req_to_out(doc)


async def list_parent_requests(actor: UserMeOut) -> List[ParentRequestOut]:
    db = get_database()
    sid = ObjectId(actor.school_id)
    parent = await db.parents.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not parent:
        return []
    cursor = db.parent_requests.find({"school_id": sid, "parent_id": parent["_id"]}).sort("created_at", -1).limit(50)
    return [_req_to_out(d) async for d in cursor]


async def cancel_parent_request(actor: UserMeOut, request_id: str) -> ParentRequestOut:
    if not ObjectId.is_valid(request_id):
        raise BadRequestException("Invalid request ID")
    db = get_database()
    sid = ObjectId(actor.school_id)
    parent = await db.parents.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not parent:
        raise ForbiddenException("Parent profile not found")
    doc = await db.parent_requests.find_one({"_id": ObjectId(request_id), "school_id": sid, "parent_id": parent["_id"]})
    if not doc:
        raise NotFoundException("Request not found")
    if doc["status"] not in ("SUBMITTED", "UNDER_REVIEW"):
        raise BadRequestException("Only open requests can be cancelled")
    now = datetime.now(timezone.utc)
    await db.parent_requests.update_one({"_id": doc["_id"]}, {"$set": {"status": "CANCELLED", "updated_at": now}})
    doc["status"] = "CANCELLED"
    doc["updated_at"] = now
    return _req_to_out(doc)


async def admin_list_parent_requests(school_id: str, status: Optional[str] = None) -> List[ParentRequestOut]:
    db = get_database()
    query: dict = {"school_id": ObjectId(school_id)}
    if status:
        query["status"] = status
    cursor = db.parent_requests.find(query).sort("created_at", -1).limit(100)
    return [_req_to_out(d) async for d in cursor]


async def admin_review_parent_request(
    school_id: str, request_id: str, payload: ParentRequestUpdateAdmin, actor: UserMeOut
) -> ParentRequestOut:
    if not ObjectId.is_valid(request_id):
        raise BadRequestException("Invalid request ID")
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)
    updated = await db.parent_requests.find_one_and_update(
        {"_id": ObjectId(request_id), "school_id": sid},
        {
            "$set": {
                "status": payload.status,
                "admin_notes": payload.admin_notes.strip() if payload.admin_notes else None,
                "reviewed_by_user_id": ObjectId(actor.id),
                "updated_at": now,
            }
        },
        return_document=True,
    )
    if not updated:
        raise NotFoundException("Parent request not found")
    await record_audit_log(
        action="PARENT_REQUEST_REVIEWED",
        entity_type="parent_request",
        entity_id=request_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"status": payload.status},
    )
    return _req_to_out(updated)


def _pickup_to_out(doc: dict) -> AuthorizedPickupOut:
    return AuthorizedPickupOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        parent_id=str(doc["parent_id"]),
        student_id=str(doc["student_id"]),
        student_name=doc.get("student_name"),
        full_name=doc["full_name"],
        relationship=doc["relationship"],
        contact_number=doc["contact_number"],
        is_permanent=bool(doc.get("is_permanent", False)),
        valid_from=doc.get("valid_from"),
        valid_until=doc.get("valid_until"),
        notes=doc.get("notes"),
        status=doc["status"],
        admin_notes=doc.get("admin_notes"),
        created_at=doc["created_at"],
    )


async def create_authorized_pickup(actor: UserMeOut, payload: AuthorizedPickupCreate) -> AuthorizedPickupOut:
    db = get_database()
    parent, student, sid = await _get_parent_and_verify_child(db, actor, payload.student_id)
    norm_contact = normalize_mobile(payload.contact_number)
    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "parent_id": parent["_id"],
        "student_id": student["_id"],
        "student_name": student.get("full_name"),
        "full_name": payload.full_name.strip(),
        "relationship": payload.relationship.strip(),
        "contact_number": norm_contact,
        "is_permanent": payload.is_permanent,
        "valid_from": payload.valid_from,
        "valid_until": payload.valid_until,
        "notes": payload.notes.strip() if payload.notes else None,
        "status": "PENDING",
        "admin_notes": None,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.authorized_pickups.insert_one(doc)
    doc["_id"] = res.inserted_id
    await record_audit_log(
        action="AUTHORIZED_PICKUP_REQUESTED",
        entity_type="authorized_pickup",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"student_id": payload.student_id},
    )
    return _pickup_to_out(doc)


async def list_authorized_pickups(actor: UserMeOut) -> List[AuthorizedPickupOut]:
    db = get_database()
    sid = ObjectId(actor.school_id)
    parent = await db.parents.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not parent:
        return []
    cursor = db.authorized_pickups.find({"school_id": sid, "parent_id": parent["_id"]}).sort("created_at", -1)
    return [_pickup_to_out(d) async for d in cursor]


async def delete_authorized_pickup(actor: UserMeOut, pickup_id: str) -> None:
    if not ObjectId.is_valid(pickup_id):
        raise BadRequestException("Invalid pickup ID")
    db = get_database()
    sid = ObjectId(actor.school_id)
    parent = await db.parents.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not parent:
        raise ForbiddenException("Parent profile not found")
    res = await db.authorized_pickups.delete_one(
        {"_id": ObjectId(pickup_id), "school_id": sid, "parent_id": parent["_id"]}
    )
    if res.deleted_count == 0:
        raise NotFoundException("Authorized pickup record not found")


async def admin_list_authorized_pickups(school_id: str, status: Optional[str] = None) -> List[AuthorizedPickupOut]:
    db = get_database()
    query: dict = {"school_id": ObjectId(school_id)}
    if status:
        query["status"] = status
    cursor = db.authorized_pickups.find(query).sort("created_at", -1).limit(100)
    return [_pickup_to_out(d) async for d in cursor]


async def admin_review_authorized_pickup(
    school_id: str, pickup_id: str, payload: AuthorizedPickupReviewAdmin, actor: UserMeOut
) -> AuthorizedPickupOut:
    if not ObjectId.is_valid(pickup_id):
        raise BadRequestException("Invalid pickup ID")
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)
    updated = await db.authorized_pickups.find_one_and_update(
        {"_id": ObjectId(pickup_id), "school_id": sid},
        {
            "$set": {
                "status": payload.status,
                "admin_notes": payload.admin_notes.strip() if payload.admin_notes else None,
                "reviewed_by_user_id": ObjectId(actor.id),
                "updated_at": now,
            }
        },
        return_document=True,
    )
    if not updated:
        raise NotFoundException("Authorized pickup record not found")
    await record_audit_log(
        action="AUTHORIZED_PICKUP_REVIEWED",
        entity_type="authorized_pickup",
        entity_id=pickup_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"status": payload.status},
    )
    return _pickup_to_out(updated)

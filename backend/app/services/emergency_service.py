import math
from datetime import datetime, timedelta, timezone
from typing import Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ConflictException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import (
    AllocationStatus,
    EmergencyStatus,
    NotificationType,
    TripStatus,
    UserRole,
)
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse, serialize_doc
from app.schemas.emergency import (
    DriverSOSRequest,
    EmergencyEventOut,
    EmergencyUpdateRequest,
    ParentConcernRequest,
)
from app.services.audit_service import record_audit_log
from app.services.notification_service import create_notification, dispatch_background_notification, notify_school_admins
from app.services.trip_service import ACTIVE_TRIP_STATUSES, record_trip_event
from app.services.websocket_manager import ws_manager


async def raise_driver_sos(payload: DriverSOSRequest, actor: UserMeOut) -> EmergencyEventOut:
    if actor.role != UserRole.DRIVER:
        raise ForbiddenException("Only drivers can raise trip SOS alerts")

    db = get_database()
    sid = ObjectId(actor.school_id)
    driver = await db.drivers.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not driver:
        raise NotFoundException("Driver profile not found")

    t_oid: Optional[ObjectId] = None
    vehicle_oid: Optional[ObjectId] = driver.get("assigned_vehicle_id")
    trip = None

    if payload.trip_id:
        if not ObjectId.is_valid(payload.trip_id):
            raise BadRequestException("Invalid trip_id")
        t_oid = ObjectId(payload.trip_id)
        trip = await db.trips.find_one({"_id": t_oid, "school_id": sid})
        if not trip:
            raise NotFoundException("Trip not found")
        if trip["driver_id"] != driver["_id"]:
            raise ForbiddenException("You can only raise SOS for your own assigned trip")
        allowed_sos_statuses = set(ACTIVE_TRIP_STATUSES) | {TripStatus.SCHEDULED.value, TripStatus.READY.value}
        if trip["status"] not in allowed_sos_statuses:
            raise ConflictException("SOS cannot be raised on a completed or cancelled trip")
        vehicle_oid = trip["vehicle_id"]

    if payload.idempotency_key:
        existing_idem = await db.emergency_events.find_one(
            {"school_id": sid, "reported_by_user_id": ObjectId(actor.id), "idempotency_key": payload.idempotency_key}
        )
        if existing_idem:
            return EmergencyEventOut(**serialize_doc(existing_idem))

    # Prevent accidental rapid duplicate SOS spam within 60 seconds
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=60)
    dup_query: dict = {
        "school_id": sid,
        "driver_id": driver["_id"],
        "source_role": UserRole.DRIVER.value,
        "status": {"$in": [EmergencyStatus.OPEN.value, EmergencyStatus.ACKNOWLEDGED.value]},
        "created_at": {"$gte": cutoff},
    }
    if t_oid:
        dup_query["trip_id"] = t_oid
    recent_sos = await db.emergency_events.find_one(dup_query)
    if recent_sos:
        raise ConflictException("An active SOS alert was already raised in the last 60 seconds")

    veh = await db.vehicles.find_one({"_id": vehicle_oid}, {"registration_number": 1}) if vehicle_oid else None
    live_loc = await db.vehicle_live_locations.find_one({"school_id": sid, "vehicle_id": vehicle_oid}) if vehicle_oid else None
    loc_snapshot = (
        {
            "latitude": live_loc["latitude"],
            "longitude": live_loc["longitude"],
            "recorded_at": live_loc["recorded_at"],
            "speed": live_loc.get("speed", 0.0),
        }
        if live_loc
        else None
    )

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "source_role": UserRole.DRIVER.value,
        "reported_by_user_id": ObjectId(actor.id),
        "reported_by_name": actor.full_name,
        "trip_id": t_oid,
        "vehicle_id": vehicle_oid,
        "vehicle_registration": veh.get("registration_number") if veh else None,
        "driver_id": driver["_id"],
        "student_id": None,
        "student_name": None,
        "category": payload.category.value,
        "severity": payload.severity.value,
        "status": EmergencyStatus.OPEN.value,
        "description": payload.description,
        "last_known_location": loc_snapshot,
        "assigned_admin_id": None,
        "assigned_admin_name": None,
        "escalated": False,
        "escalated_at": None,
        "acknowledged_at": None,
        "resolved_at": None,
        "resolution_notes": None,
        "notes_history": [],
        "idempotency_key": payload.idempotency_key,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.emergency_events.insert_one(doc)
    doc["_id"] = res.inserted_id
    out = EmergencyEventOut(**serialize_doc(doc))

    if t_oid:
        await record_trip_event(db, sid, t_oid, "EMERGENCY_SOS_RAISED", actor, {"emergency_id": out.id, "category": payload.category.value})
    await record_audit_log(
        action="EMERGENCY_SOS_RAISED",
        entity_type="emergency_event",
        entity_id=out.id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"trip_id": payload.trip_id, "category": payload.category.value, "severity": payload.severity.value},
    )
    dispatch_background_notification(
        notify_school_admins(
            db,
            sid,
            NotificationType.EMERGENCY_SOS,
            f"SOS Alert: {payload.category.value}",
            f"Driver {actor.full_name} ({doc['vehicle_registration'] or 'Vehicle'}) raised an SOS alert.",
            trip_id=t_oid,
            metadata={"emergency_id": out.id},
        )
    )
    await ws_manager.broadcast_to_admins(actor.school_id, {"type": "EMERGENCY_UPDATE", "emergency": out.model_dump(mode="json")})
    return out


async def submit_parent_concern(payload: ParentConcernRequest, actor: UserMeOut) -> EmergencyEventOut:
    if actor.role != UserRole.PARENT:
        raise ForbiddenException("Only parents can submit child emergency concerns")
    if not ObjectId.is_valid(payload.student_id):
        raise BadRequestException("Invalid student_id")

    db = get_database()
    sid = ObjectId(actor.school_id)
    st_oid = ObjectId(payload.student_id)

    parent = await db.parents.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
    if not parent:
        raise NotFoundException("Parent profile not found")
    if st_oid not in parent.get("linked_student_ids", []):
        raise ForbiddenException("You can only submit concerns for your own linked children")

    if payload.idempotency_key:
        existing_idem = await db.emergency_events.find_one(
            {"school_id": sid, "reported_by_user_id": ObjectId(actor.id), "idempotency_key": payload.idempotency_key}
        )
        if existing_idem:
            return EmergencyEventOut(**serialize_doc(existing_idem))

    student = await db.students.find_one({"_id": st_oid, "school_id": sid}, {"full_name": 1})
    alloc = await db.student_transport_allocations.find_one(
        {"school_id": sid, "student_id": st_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    veh = await db.vehicles.find_one({"_id": alloc["vehicle_id"]}, {"registration_number": 1}) if alloc else None
    active_trip = (
        await db.trips.find_one({"school_id": sid, "vehicle_id": alloc["vehicle_id"], "status": {"$in": ACTIVE_TRIP_STATUSES}})
        if alloc
        else None
    )
    live_loc = (
        await db.vehicle_live_locations.find_one({"school_id": sid, "vehicle_id": alloc["vehicle_id"]})
        if alloc
        else None
    )

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "source_role": UserRole.PARENT.value,
        "reported_by_user_id": ObjectId(actor.id),
        "reported_by_name": actor.full_name,
        "trip_id": active_trip["_id"] if active_trip else None,
        "vehicle_id": alloc["vehicle_id"] if alloc else None,
        "vehicle_registration": veh.get("registration_number") if veh else None,
        "driver_id": active_trip["driver_id"] if active_trip else None,
        "student_id": st_oid,
        "student_name": student.get("full_name") if student else None,
        "category": payload.category.value,
        "severity": payload.severity.value,
        "status": EmergencyStatus.OPEN.value,
        "description": payload.description,
        "last_known_location": (
            {
                "latitude": live_loc["latitude"],
                "longitude": live_loc["longitude"],
                "recorded_at": live_loc["recorded_at"],
            }
            if live_loc
            else None
        ),
        "assigned_admin_id": None,
        "acknowledged_at": None,
        "resolved_at": None,
        "resolution_notes": None,
        "notes_history": [],
        "idempotency_key": payload.idempotency_key,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.emergency_events.insert_one(doc)
    doc["_id"] = res.inserted_id
    out = EmergencyEventOut(**serialize_doc(doc))

    await record_audit_log(
        action="PARENT_EMERGENCY_CONCERN_SUBMITTED",
        entity_type="emergency_event",
        entity_id=out.id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"student_id": payload.student_id, "category": payload.category.value},
    )
    dispatch_background_notification(
        notify_school_admins(
            db,
            sid,
            NotificationType.EMERGENCY_CONCERN,
            f"Parent Concern: {payload.category.value}",
            f"Parent {actor.full_name} submitted a concern for {doc['student_name'] or 'student'}.",
            trip_id=doc["trip_id"],
            metadata={"emergency_id": out.id},
        )
    )
    await ws_manager.broadcast_to_admins(actor.school_id, {"type": "EMERGENCY_UPDATE", "emergency": out.model_dump(mode="json")})
    return out


async def check_and_escalate_emergencies(school_id: str, threshold_minutes: int = 5) -> int:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=threshold_minutes)
    overdue = await db.emergency_events.find(
        {
            "school_id": sid,
            "status": EmergencyStatus.OPEN.value,
            "escalated": {"$ne": True},
            "created_at": {"$lte": cutoff},
        }
    ).to_list(length=50)

    escalated_count = 0
    for doc in overdue:
        res = await db.emergency_events.update_one(
            {"_id": doc["_id"], "status": EmergencyStatus.OPEN.value, "escalated": {"$ne": True}},
            {
                "$set": {"escalated": True, "escalated_at": now, "updated_at": now},
                "$push": {
                    "notes_history": {
                        "author_id": "SYSTEM",
                        "author_name": "System Escalation",
                        "note": f"Auto-escalated after {threshold_minutes} minutes without acknowledgement.",
                        "timestamp": now,
                    }
                },
            },
        )
        if res.modified_count > 0:
            escalated_count += 1
            await record_audit_log(
                action="EMERGENCY_ESCALATED",
                entity_type="emergency_event",
                entity_id=str(doc["_id"]),
                actor_id="SYSTEM",
                actor_role="SYSTEM",
                school_id=school_id,
                metadata={"threshold_minutes": threshold_minutes},
            )
            dispatch_background_notification(
                notify_school_admins(
                    db,
                    sid,
                    NotificationType.EMERGENCY_SOS,
                    f"ESCALATED: {doc.get('category', 'SOS')}",
                    f"Emergency reported by {doc.get('reported_by_name', 'User')} has not been acknowledged within {threshold_minutes} minutes.",
                    trip_id=doc.get("trip_id"),
                    metadata={"emergency_id": str(doc["_id"]), "escalated": True},
                )
            )
            updated_doc = await db.emergency_events.find_one({"_id": doc["_id"]})
            if updated_doc:
                out_esc = EmergencyEventOut(**serialize_doc(updated_doc))
                await ws_manager.broadcast_to_admins(
                    school_id, {"type": "EMERGENCY_UPDATE", "emergency": out_esc.model_dump(mode="json")}
                )
    return escalated_count


async def get_emergency_detail(emergency_id: str, actor: UserMeOut) -> EmergencyEventOut:
    if not ObjectId.is_valid(emergency_id):
        raise BadRequestException("Invalid emergency_id")
    db = get_database()
    query: dict = {"_id": ObjectId(emergency_id), "school_id": ObjectId(actor.school_id)}
    if actor.role in (UserRole.DRIVER, UserRole.PARENT):
        query["reported_by_user_id"] = ObjectId(actor.id)
    doc = await db.emergency_events.find_one(query)
    if not doc:
        raise NotFoundException("Emergency incident not found")
    return EmergencyEventOut(**serialize_doc(doc))


async def list_school_responders(school_id: str) -> list[dict]:
    db = get_database()
    docs = await db.users.find(
        {"school_id": ObjectId(school_id), "role": UserRole.SCHOOL_ADMIN.value, "account_status": "ACTIVE"},
        {"full_name": 1, "email": 1},
    ).to_list(length=50)
    return [{"id": str(d["_id"]), "full_name": d.get("full_name"), "email": d.get("email")} for d in docs]


async def list_emergencies(
    actor: UserMeOut,
    page: int = 1,
    page_size: int = 20,
    status: Optional[str] = None,
) -> PaginatedResponse[EmergencyEventOut]:
    db = get_database()
    if actor.role == UserRole.SCHOOL_ADMIN:
        await check_and_escalate_emergencies(actor.school_id)
    query: dict = {"school_id": ObjectId(actor.school_id)}
    if actor.role in (UserRole.DRIVER, UserRole.PARENT):
        query["reported_by_user_id"] = ObjectId(actor.id)
    if status:
        query["status"] = status

    total = await db.emergency_events.count_documents(query)
    skip = (page - 1) * page_size
    docs = await db.emergency_events.find(query).sort("created_at", -1).skip(skip).limit(page_size).to_list(page_size)
    return PaginatedResponse(
        items=[EmergencyEventOut(**serialize_doc(d)) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def update_emergency(
    emergency_id: str, payload: EmergencyUpdateRequest, actor: UserMeOut
) -> EmergencyEventOut:
    if actor.role != UserRole.SCHOOL_ADMIN:
        raise ForbiddenException("Only school administrators can update emergency incidents")
    if not ObjectId.is_valid(emergency_id):
        raise BadRequestException("Invalid emergency_id")

    db = get_database()
    sid = ObjectId(actor.school_id)
    e_oid = ObjectId(emergency_id)
    existing = await db.emergency_events.find_one({"_id": e_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Emergency incident not found")

    now = datetime.now(timezone.utc)
    updates: dict = {"updated_at": now}
    if payload.status is not None:
        updates["status"] = payload.status.value
        if payload.status == EmergencyStatus.ACKNOWLEDGED and not existing.get("acknowledged_at"):
            updates["acknowledged_at"] = now
        if payload.status in (EmergencyStatus.RESOLVED, EmergencyStatus.CLOSED) and not existing.get("resolved_at"):
            updates["resolved_at"] = now
    if payload.assigned_admin_id is not None:
        if payload.assigned_admin_id and ObjectId.is_valid(payload.assigned_admin_id):
            admin_user = await db.users.find_one(
                {"_id": ObjectId(payload.assigned_admin_id), "school_id": sid, "role": UserRole.SCHOOL_ADMIN.value},
                {"full_name": 1},
            )
            if not admin_user:
                raise BadRequestException("Assigned responder not found in this school")
            updates["assigned_admin_id"] = ObjectId(payload.assigned_admin_id)
            updates["assigned_admin_name"] = admin_user.get("full_name")
        else:
            updates["assigned_admin_id"] = None
            updates["assigned_admin_name"] = None
    if payload.resolution_notes is not None:
        updates["resolution_notes"] = payload.resolution_notes

    update_ops: dict = {"$set": updates}
    if payload.investigation_note:
        update_ops["$push"] = {
            "notes_history": {
                "author_id": actor.id,
                "author_name": actor.full_name,
                "note": payload.investigation_note,
                "timestamp": now,
            }
        }

    await db.emergency_events.update_one({"_id": e_oid}, update_ops)
    updated = await db.emergency_events.find_one({"_id": e_oid})
    out = EmergencyEventOut(**serialize_doc(updated))

    await record_audit_log(
        action="EMERGENCY_INCIDENT_UPDATED",
        entity_type="emergency_event",
        entity_id=emergency_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"status": out.status.value},
    )
    dispatch_background_notification(
        create_notification(
            db=db,
            school_id=sid,
            recipient_user_id=existing["reported_by_user_id"],
            notification_type=NotificationType(
                NotificationType.EMERGENCY_SOS.value
                if existing["source_role"] == UserRole.DRIVER.value
                else NotificationType.EMERGENCY_CONCERN.value
            ),
            title=f"Incident {out.status.value}",
            message=f"Your reported incident ({out.category.value}) is now {out.status.value}.",
            trip_id=existing.get("trip_id"),
            metadata={"emergency_id": out.id},
        )
    )
    await ws_manager.broadcast_to_user(
        actor.school_id,
        str(existing["reported_by_user_id"]),
        {"type": "EMERGENCY_UPDATE", "emergency": out.model_dump(mode="json")},
    )
    return out

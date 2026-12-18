import math
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ConflictException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.integrations.cache.redis_client import cache_service
from app.models.enums import (
    AccountStatus,
    AllocationStatus,
    AttendanceStatus,
    NotificationType,
    OperationalStatus,
    RouteDeviationStatus,
    TripStatus,
    TripType,
    UserRole,
)
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse, serialize_doc
from app.schemas.trip import TripCreate, TripEventOut, TripOut
from app.services.audit_service import record_audit_log
from app.services.notification_service import dispatch_background_notification, notify_parents_for_trip

ACTIVE_TRIP_STATUSES = [TripStatus.IN_PROGRESS.value, TripStatus.PAUSED.value]

VALID_TRANSITIONS: dict[str, set[str]] = {
    TripStatus.SCHEDULED.value: {TripStatus.READY.value, TripStatus.IN_PROGRESS.value, TripStatus.CANCELLED.value},
    TripStatus.READY.value: {TripStatus.IN_PROGRESS.value, TripStatus.CANCELLED.value},
    TripStatus.IN_PROGRESS.value: {
        TripStatus.PAUSED.value,
        TripStatus.COMPLETED.value,
        TripStatus.INTERRUPTED.value,
        TripStatus.CANCELLED.value,
    },
    TripStatus.PAUSED.value: {
        TripStatus.IN_PROGRESS.value,
        TripStatus.COMPLETED.value,
        TripStatus.INTERRUPTED.value,
        TripStatus.CANCELLED.value,
    },
    TripStatus.COMPLETED.value: set(),
    TripStatus.CANCELLED.value: set(),
    TripStatus.INTERRUPTED.value: set(),
}


async def record_trip_event(
    db,
    school_id: ObjectId,
    trip_id: ObjectId,
    event_type: str,
    actor: Optional[UserMeOut] = None,
    metadata: Optional[dict] = None,
) -> None:
    await db.trip_events.insert_one(
        {
            "school_id": school_id,
            "trip_id": trip_id,
            "event_type": event_type,
            "actor_id": ObjectId(actor.id) if actor and ObjectId.is_valid(actor.id) else None,
            "actor_role": actor.role.value if actor else "SYSTEM",
            "timestamp": datetime.now(timezone.utc),
            "metadata": metadata or {},
        }
    )


async def _hydrate_trip(db, doc: dict) -> TripOut:
    veh = await db.vehicles.find_one(
        {"_id": doc["vehicle_id"]},
        {"registration_number": 1, "vehicle_type": 1, "capacity": 1, "gps_tracking_source": 1},
    )
    drv = await db.drivers.find_one(
        {"_id": doc["driver_id"]},
        {"full_name": 1, "mobile_number": 1},
    )
    rt = await db.routes.find_one(
        {"_id": doc["route_id"]},
        {"route_name": 1, "route_type": 1, "ordered_stop_ids": 1},
    )

    att_counts = {"expected": 0, "boarded": 0, "dropped_off": 0, "absent": 0, "total": 0}
    cursor = db.trip_attendance.find({"trip_id": doc["_id"], "school_id": doc["school_id"]}, {"status": 1})
    async for a in cursor:
        att_counts["total"] += 1
        st = a.get("status", "")
        if st == AttendanceStatus.EXPECTED.value:
            att_counts["expected"] += 1
        elif st == AttendanceStatus.BOARDED.value:
            att_counts["boarded"] += 1
        elif st == AttendanceStatus.DROPPED_OFF.value:
            att_counts["dropped_off"] += 1
        elif st in (AttendanceStatus.ABSENT.value, AttendanceStatus.NOT_BOARDED.value):
            att_counts["absent"] += 1

    return TripOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        vehicle_id=str(doc["vehicle_id"]),
        vehicle_summary={
            "id": str(veh["_id"]),
            "registration_number": veh["registration_number"],
            "vehicle_type": veh["vehicle_type"],
            "capacity": veh["capacity"],
            "gps_tracking_source": veh.get("gps_tracking_source"),
        }
        if veh
        else None,
        driver_id=str(doc["driver_id"]),
        driver_summary={
            "id": str(drv["_id"]),
            "full_name": drv["full_name"],
            "mobile_number": drv["mobile_number"],
        }
        if drv
        else None,
        route_id=str(doc["route_id"]),
        route_summary={
            "id": str(rt["_id"]),
            "route_name": rt["route_name"],
            "route_type": rt["route_type"],
            "stop_count": len(rt.get("ordered_stop_ids", [])),
        }
        if rt
        else None,
        trip_type=TripType(doc["trip_type"]),
        scheduled_date=doc["scheduled_date"],
        scheduled_start_time=doc["scheduled_start_time"],
        expected_completion_time=doc.get("expected_completion_time"),
        actual_start_time=doc.get("actual_start_time"),
        actual_completion_time=doc.get("actual_completion_time"),
        status=TripStatus(doc["status"]),
        deviation_status=RouteDeviationStatus(doc.get("deviation_status", "NORMAL")),
        arrived_stop_ids=[str(s) for s in doc.get("arrived_stop_ids", [])],
        completed_stop_ids=[str(s) for s in doc.get("completed_stop_ids", [])],
        current_stop_id=str(doc["current_stop_id"]) if doc.get("current_stop_id") else None,
        upcoming_stop_id=str(doc["upcoming_stop_id"]) if doc.get("upcoming_stop_id") else None,
        attendance_summary=att_counts,
        created_at=doc.get("created_at"),
    )


async def _get_driver_for_user(db, user: UserMeOut) -> dict:
    driver = await db.drivers.find_one({"user_id": ObjectId(user.id), "school_id": ObjectId(user.school_id)})
    if not driver:
        raise NotFoundException("Driver profile not found")
    return driver


async def _authorize_trip_access(db, trip: dict, actor: UserMeOut) -> None:
    if str(trip["school_id"]) != actor.school_id:
        raise NotFoundException("Trip not found")
    if actor.role == UserRole.DRIVER:
        driver = await _get_driver_for_user(db, actor)
        if trip["driver_id"] != driver["_id"]:
            raise ForbiddenException("You are not authorized to access or control this trip")


async def _initialize_trip_attendance(db, sid: ObjectId, trip: dict) -> int:
    route_field = "morning_route_id" if trip["trip_type"] == TripType.MORNING_PICKUP.value else "afternoon_route_id"
    stop_field = "morning_stop_id" if trip["trip_type"] == TripType.MORNING_PICKUP.value else "afternoon_stop_id"

    allocs = await db.student_transport_allocations.find(
        {
            "school_id": sid,
            "vehicle_id": trip["vehicle_id"],
            "allocation_status": AllocationStatus.ACTIVE.value,
            "$or": [{route_field: trip["route_id"]}, {route_field: None}],
        }
    ).to_list(length=300)

    # Prefer allocations explicitly matching this route; fallback to vehicle allocations only if route_field matches
    matched = [a for a in allocs if a.get(route_field) == trip["route_id"]]
    if not matched:
        matched = allocs

    now = datetime.now(timezone.utc)
    inserted = 0
    for al in matched:
        st = await db.students.find_one({"_id": al["student_id"], "school_id": sid, "account_status": AccountStatus.ACTIVE.value})
        if not st:
            continue
        stop_id = al.get(stop_field)
        stop = await db.route_stops.find_one({"_id": stop_id}) if stop_id else None
        existing = await db.trip_attendance.find_one(
            {"school_id": sid, "trip_id": trip["_id"], "student_id": st["_id"]}
        )
        if not existing:
            # Check parent daily transport intention ("Will Your Child Travel Today?")
            intention_doc = await db.transport_intentions.find_one(
                {"school_id": sid, "student_id": st["_id"], "date": trip["scheduled_date"]}
            )
            initial_status = AttendanceStatus.EXPECTED.value
            initial_note = None
            if intention_doc:
                intent = intention_doc.get("intention")
                if (
                    intent == "NONE"
                    or (trip["trip_type"] == TripType.MORNING_PICKUP.value and intent == "AFTERNOON_ONLY")
                    or (trip["trip_type"] == TripType.AFTERNOON_DROP.value and intent == "MORNING_ONLY")
                ):
                    initial_status = AttendanceStatus.NOT_EXPECTED.value
                    initial_note = "Parent marked not travelling"

            await db.trip_attendance.insert_one(
                {
                    "school_id": sid,
                    "trip_id": trip["_id"],
                    "student_id": st["_id"],
                    "student_name": st["full_name"],
                    "admission_number": st.get("admission_number"),
                    "class_name": st.get("class_name"),
                    "division": st.get("division"),
                    "stop_id": stop_id,
                    "stop_name": stop.get("stop_name") if stop else None,
                    "stop_address": stop.get("address") if stop else None,
                    "status": initial_status,
                    "boarded_at": None,
                    "dropped_off_at": None,
                    "marked_at": None,
                    "note": initial_note,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            inserted += 1
    return inserted


async def create_trip(school_id: str, payload: TripCreate, actor: UserMeOut) -> TripOut:
    db = get_database()
    sid = ObjectId(school_id)

    for label, val in [("vehicle_id", payload.vehicle_id), ("driver_id", payload.driver_id), ("route_id", payload.route_id)]:
        if not ObjectId.is_valid(val):
            raise BadRequestException(f"Invalid {label}")

    v_oid, d_oid, r_oid = ObjectId(payload.vehicle_id), ObjectId(payload.driver_id), ObjectId(payload.route_id)

    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle:
        raise NotFoundException("Vehicle not found in this school")
    if vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Cannot schedule trip for an inactive or maintenance vehicle")

    driver = await db.drivers.find_one({"_id": d_oid, "school_id": sid})
    if not driver:
        raise NotFoundException("Driver not found in this school")
    if driver.get("account_status") != AccountStatus.ACTIVE.value:
        raise BadRequestException("Cannot schedule trip for an inactive driver")

    route = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not route:
        raise NotFoundException("Route not found in this school")
    if route.get("status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Cannot schedule trip for an inactive route")

    alloc_count = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "vehicle_id": v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if alloc_count == 0:
        raise BadRequestException("Cannot schedule trip: vehicle has no active student transport allocations")

    stops = await db.route_stops.find({"route_id": r_oid, "school_id": sid}).sort("sequence_number", 1).to_list(500)
    first_stop_id = stops[0]["_id"] if stops else None

    now = datetime.now(timezone.utc)
    initial_status = TripStatus.READY.value if payload.mark_ready else TripStatus.SCHEDULED.value
    doc = {
        "school_id": sid,
        "vehicle_id": v_oid,
        "driver_id": d_oid,
        "route_id": r_oid,
        "trip_type": payload.trip_type.value,
        "scheduled_date": payload.scheduled_date.isoformat(),
        "scheduled_start_time": payload.scheduled_start_time.strip(),
        "expected_completion_time": payload.expected_completion_time,
        "actual_start_time": None,
        "actual_completion_time": None,
        "status": initial_status,
        "is_active_instance": True,
        "deviation_status": RouteDeviationStatus.NORMAL.value,
        "deviation_consecutive_count": 0,
        "arrived_stop_ids": [],
        "completed_stop_ids": [],
        "current_stop_id": None,
        "upcoming_stop_id": first_stop_id,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.trips.insert_one(doc)
    await record_trip_event(db, sid, res.inserted_id, "TRIP_SCHEDULED", actor, {"status": initial_status})
    await record_audit_log(
        action="TRIP_CREATED",
        entity_type="trip",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"trip_type": payload.trip_type.value, "scheduled_date": doc["scheduled_date"]},
    )
    created = await db.trips.find_one({"_id": res.inserted_id})
    return await _hydrate_trip(db, created)


async def list_trips(
    school_id: str,
    actor: UserMeOut,
    page: int = 1,
    page_size: int = 20,
    scheduled_date: Optional[str] = None,
    status: Optional[str] = None,
    trip_type: Optional[str] = None,
    vehicle_id: Optional[str] = None,
) -> PaginatedResponse[TripOut]:
    db = get_database()
    sid = ObjectId(school_id)
    query: dict = {"school_id": sid}

    if actor.role == UserRole.DRIVER:
        driver = await _get_driver_for_user(db, actor)
        query["driver_id"] = driver["_id"]
    elif vehicle_id:
        if not ObjectId.is_valid(vehicle_id):
            raise BadRequestException("Invalid vehicle_id")
        query["vehicle_id"] = ObjectId(vehicle_id)

    if scheduled_date:
        query["scheduled_date"] = scheduled_date
    if status:
        query["status"] = status
    if trip_type:
        query["trip_type"] = trip_type

    total = await db.trips.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.trips.find(query).sort([("scheduled_date", -1), ("created_at", -1)]).skip(skip).limit(page_size)
    items = [await _hydrate_trip(db, doc) async for doc in cursor]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def get_trip(trip_id: str, actor: UserMeOut) -> TripOut:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip ID")
    db = get_database()
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": ObjectId(actor.school_id)})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, actor)
    return await _hydrate_trip(db, trip)


async def start_trip(trip_id: str, actor: UserMeOut) -> TripOut:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip ID")
    db = get_database()
    sid = ObjectId(actor.school_id)
    t_oid = ObjectId(trip_id)
    trip = await db.trips.find_one({"_id": t_oid, "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, actor)

    if TripStatus.IN_PROGRESS.value not in VALID_TRANSITIONS.get(trip["status"], set()):
        raise ConflictException(f"Cannot start trip from status '{trip['status']}'")

    # Pre-start operational validations
    driver = await db.drivers.find_one({"_id": trip["driver_id"], "school_id": sid})
    if not driver or driver.get("account_status") != AccountStatus.ACTIVE.value:
        raise BadRequestException("Assigned driver is not active")
    if driver.get("availability_status") in ("ON_LEAVE", "INACTIVE"):
        raise BadRequestException("Assigned driver is currently marked ON_LEAVE or INACTIVE")
    today_str = datetime.now(timezone.utc).date().isoformat()
    if driver.get("license_expiry") and str(driver["license_expiry"])[:10] < today_str:
        raise BadRequestException("Assigned driver's license is expired")

    vehicle = await db.vehicles.find_one({"_id": trip["vehicle_id"], "school_id": sid})
    if not vehicle or vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Assigned vehicle is inactive or under maintenance")

    route = await db.routes.find_one({"_id": trip["route_id"], "school_id": sid})
    if not route or route.get("status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Assigned route is not active")

    # Prevent conflicting active trips for same vehicle or driver
    conflict = await db.trips.find_one(
        {
            "school_id": sid,
            "_id": {"$ne": t_oid},
            "status": {"$in": ACTIVE_TRIP_STATUSES},
            "$or": [{"vehicle_id": trip["vehicle_id"]}, {"driver_id": trip["driver_id"]}],
        }
    )
    if conflict:
        raise ConflictException("Another active trip is already in progress for this vehicle or driver")

    veh_candidates = [trip["vehicle_id"]]
    if trip.get("substituted_from_vehicle_id"):
        veh_candidates.append(trip["substituted_from_vehicle_id"])
    alloc_count = await db.student_transport_allocations.count_documents(
        {
            "school_id": sid,
            "$or": [
                {"vehicle_id": {"$in": veh_candidates}},
                {"afternoon_vehicle_id": {"$in": veh_candidates}},
            ],
            "allocation_status": AllocationStatus.ACTIVE.value,
        }
    )
    if alloc_count == 0:
        raise BadRequestException("Cannot start trip without active student transport allocations")

    now = datetime.now(timezone.utc)
    await db.trips.update_one(
        {"_id": t_oid},
        {"$set": {"status": TripStatus.IN_PROGRESS.value, "actual_start_time": now, "updated_at": now}},
    )
    updated_trip = await db.trips.find_one({"_id": t_oid})
    await _initialize_trip_attendance(db, sid, updated_trip)
    await record_trip_event(db, sid, t_oid, "TRIP_STARTED", actor)
    await cache_service.set_json(
        f"school:{actor.school_id}:vehicle:{str(trip['vehicle_id'])}:trip",
        {"trip_id": trip_id, "status": TripStatus.IN_PROGRESS.value},
        ttl_seconds=3600,
    )
    dispatch_background_notification(
        notify_parents_for_trip(
            db,
            updated_trip,
            NotificationType.TRIP_STARTED,
            "Bus Trip Started",
            f"Your child's bus has started its {updated_trip['trip_type'].replace('_', ' ').lower()} trip.",
            dedup_prefix=f"trip:{trip_id}:started",
        )
    )
    return await _hydrate_trip(db, updated_trip)


async def transition_trip(
    trip_id: str,
    target_status: TripStatus,
    actor: UserMeOut,
    reason: Optional[str] = None,
) -> TripOut:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip ID")
    db = get_database()
    sid = ObjectId(actor.school_id)
    t_oid = ObjectId(trip_id)
    trip = await db.trips.find_one({"_id": t_oid, "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, actor)

    if target_status.value not in VALID_TRANSITIONS.get(trip["status"], set()):
        raise ConflictException(f"Invalid trip transition: '{trip['status']}' -> '{target_status.value}'")

    now = datetime.now(timezone.utc)
    updates: dict = {"status": target_status.value, "updated_at": now}
    if target_status in (TripStatus.COMPLETED, TripStatus.CANCELLED, TripStatus.INTERRUPTED):
        updates["actual_completion_time"] = now
    if target_status == TripStatus.CANCELLED:
        updates["is_active_instance"] = False

    await db.trips.update_one({"_id": t_oid}, {"$set": updates})
    await record_trip_event(
        db,
        sid,
        t_oid,
        f"TRIP_{target_status.value}",
        actor,
        {"reason": reason} if reason else None,
    )
    if target_status in (TripStatus.COMPLETED, TripStatus.CANCELLED, TripStatus.INTERRUPTED):
        await cache_service.delete(f"school:{actor.school_id}:vehicle:{str(trip['vehicle_id'])}:trip")
    else:
        await cache_service.set_json(
            f"school:{actor.school_id}:vehicle:{str(trip['vehicle_id'])}:trip",
            {"trip_id": trip_id, "status": target_status.value},
            ttl_seconds=3600,
        )

    updated = await db.trips.find_one({"_id": t_oid})
    if target_status == TripStatus.COMPLETED and updated:
        dispatch_background_notification(
            notify_parents_for_trip(
                db,
                updated,
                NotificationType.TRIP_COMPLETED,
                "Bus Trip Completed",
                f"Your child's {updated['trip_type'].replace('_', ' ').lower()} trip has been completed.",
                dedup_prefix=f"trip:{trip_id}:completed",
            )
        )
    return await _hydrate_trip(db, updated)


async def list_trip_events(trip_id: str, actor: UserMeOut) -> list[TripEventOut]:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip ID")
    db = get_database()
    sid = ObjectId(actor.school_id)
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, actor)

    docs = await db.trip_events.find({"trip_id": trip["_id"], "school_id": sid}).sort("timestamp", -1).to_list(200)
    return [TripEventOut(**serialize_doc(d)) for d in docs]

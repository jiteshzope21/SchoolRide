from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import (
    AccountStatus,
    AllocationStatus,
    OperationalStatus,
    TripStatus,
    UserRole,
)
from app.schemas.auth import UserMeOut
from app.schemas.operations import (
    GenerateTripsRequest,
    PreTripChecklistRequest,
    RecurringScheduleCreate,
    RecurringScheduleOut,
    VehicleDocumentCreate,
    VehicleDocumentOut,
)
from app.schemas.trip import TripCreate
from app.services import trip_service
from app.services.audit_service import record_audit_log

WEEKDAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


async def create_recurring_schedule(
    school_id: str, payload: RecurringScheduleCreate, actor: UserMeOut
) -> RecurringScheduleOut:
    db = get_database()
    sid = ObjectId(school_id)
    for label, val in [("vehicle_id", payload.vehicle_id), ("driver_id", payload.driver_id), ("route_id", payload.route_id)]:
        if not ObjectId.is_valid(val):
            raise BadRequestException(f"Invalid {label}")

    v_oid, d_oid, r_oid = ObjectId(payload.vehicle_id), ObjectId(payload.driver_id), ObjectId(payload.route_id)
    veh = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    drv = await db.drivers.find_one({"_id": d_oid, "school_id": sid})
    rte = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not veh or not drv or not rte:
        raise NotFoundException("Vehicle, driver, or route not found in this school")

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "name": payload.name.strip(),
        "trip_type": payload.trip_type.value,
        "vehicle_id": v_oid,
        "driver_id": d_oid,
        "route_id": r_oid,
        "days_of_week": payload.days_of_week,
        "scheduled_start_time": payload.scheduled_start_time,
        "expected_completion_time": payload.expected_completion_time,
        "effective_from": payload.effective_from,
        "effective_until": payload.effective_until,
        "auto_mark_ready": payload.auto_mark_ready,
        "active": True,
        "created_by_user_id": ObjectId(actor.id),
        "created_at": now,
        "updated_at": now,
    }
    res = await db.recurring_trip_schedules.insert_one(doc)
    await record_audit_log(
        action="RECURRING_SCHEDULE_CREATED",
        entity_type="recurring_schedule",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"name": doc["name"]},
    )
    return RecurringScheduleOut(
        id=str(res.inserted_id),
        school_id=school_id,
        name=doc["name"],
        trip_type=payload.trip_type,
        vehicle_id=payload.vehicle_id,
        vehicle_registration=veh.get("registration_number"),
        driver_id=payload.driver_id,
        driver_name=drv.get("full_name"),
        route_id=payload.route_id,
        route_name=rte.get("route_name"),
        days_of_week=doc["days_of_week"],
        scheduled_start_time=doc["scheduled_start_time"],
        expected_completion_time=doc["expected_completion_time"],
        effective_from=doc["effective_from"],
        effective_until=doc["effective_until"],
        auto_mark_ready=doc["auto_mark_ready"],
        active=True,
        created_at=now,
    )


async def list_recurring_schedules(school_id: str) -> List[RecurringScheduleOut]:
    db = get_database()
    sid = ObjectId(school_id)
    docs = await db.recurring_trip_schedules.find({"school_id": sid, "active": True}).sort("created_at", -1).to_list(100)
    out: List[RecurringScheduleOut] = []
    for d in docs:
        veh = await db.vehicles.find_one({"_id": d["vehicle_id"]}, {"registration_number": 1})
        drv = await db.drivers.find_one({"_id": d["driver_id"]}, {"full_name": 1})
        rte = await db.routes.find_one({"_id": d["route_id"]}, {"route_name": 1})
        out.append(
            RecurringScheduleOut(
                id=str(d["_id"]),
                school_id=school_id,
                name=d["name"],
                trip_type=d["trip_type"],
                vehicle_id=str(d["vehicle_id"]),
                vehicle_registration=veh.get("registration_number") if veh else None,
                driver_id=str(d["driver_id"]),
                driver_name=drv.get("full_name") if drv else None,
                route_id=str(d["route_id"]),
                route_name=rte.get("route_name") if rte else None,
                days_of_week=d.get("days_of_week", []),
                scheduled_start_time=d["scheduled_start_time"],
                expected_completion_time=d.get("expected_completion_time"),
                effective_from=d["effective_from"],
                effective_until=d.get("effective_until"),
                auto_mark_ready=bool(d.get("auto_mark_ready", True)),
                active=bool(d.get("active", True)),
                created_at=d["created_at"],
            )
        )
    return out


async def deactivate_recurring_schedule(school_id: str, schedule_id: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(schedule_id):
        raise BadRequestException("Invalid schedule ID")
    db = get_database()
    res = await db.recurring_trip_schedules.update_one(
        {"_id": ObjectId(schedule_id), "school_id": ObjectId(school_id)},
        {"$set": {"active": False, "updated_at": datetime.now(timezone.utc)}},
    )
    if res.matched_count == 0:
        raise NotFoundException("Recurring schedule not found")


async def generate_trips_from_schedules(
    school_id: str, payload: GenerateTripsRequest, actor: UserMeOut
) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    start_dt = date.fromisoformat(payload.start_date) if payload.start_date else datetime.now(timezone.utc).date()
    schedules = await db.recurring_trip_schedules.find({"school_id": sid, "active": True}).to_list(100)

    holidays = set()
    async for h in db.school_calendar.find({"school_id": sid, "is_holiday": True}):
        holidays.add(h["date"])

    created = 0
    skipped_duplicate = 0
    skipped_holiday = 0
    errors: List[str] = []

    for offset in range(payload.days_ahead):
        target = start_dt + timedelta(days=offset)
        target_str = target.isoformat()
        day_code = WEEKDAY_NAMES[target.weekday()]

        if target_str in holidays:
            skipped_holiday += len(schedules)
            continue

        for sc in schedules:
            if day_code not in sc.get("days_of_week", []):
                continue
            if target_str < sc["effective_from"]:
                continue
            if sc.get("effective_until") and target_str > sc["effective_until"]:
                continue

            dup = await db.trips.find_one(
                {
                    "school_id": sid,
                    "vehicle_id": sc["vehicle_id"],
                    "route_id": sc["route_id"],
                    "trip_type": sc["trip_type"],
                    "scheduled_date": target_str,
                    "status": {"$ne": TripStatus.CANCELLED.value},
                }
            )
            if dup:
                skipped_duplicate += 1
                continue

            try:
                await trip_service.create_trip(
                    school_id,
                    TripCreate(
                        vehicle_id=str(sc["vehicle_id"]),
                        driver_id=str(sc["driver_id"]),
                        route_id=str(sc["route_id"]),
                        trip_type=sc["trip_type"],
                        scheduled_date=target_str,
                        scheduled_start_time=sc["scheduled_start_time"],
                        expected_completion_time=sc.get("expected_completion_time"),
                        mark_ready=bool(sc.get("auto_mark_ready", True)),
                    ),
                    actor,
                )
                created += 1
            except Exception as exc:
                errors.append(f"{sc['name']} ({target_str}): {getattr(exc, 'detail', str(exc))}")

    return {
        "created_count": created,
        "skipped_duplicate": skipped_duplicate,
        "skipped_holiday": skipped_holiday,
        "errors": errors,
    }


async def get_trip_readiness(trip_id: str, actor: UserMeOut) -> dict:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip_id")
    db = get_database()
    sid = ObjectId(actor.school_id)
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")

    drv = await db.drivers.find_one({"_id": trip["driver_id"], "school_id": sid})
    veh = await db.vehicles.find_one({"_id": trip["vehicle_id"], "school_id": sid})
    driver_active = bool(drv and drv.get("account_status") == AccountStatus.ACTIVE.value)
    vehicle_active = bool(veh and veh.get("operational_status") == OperationalStatus.ACTIVE.value)

    today_str = datetime.now(timezone.utc).date().isoformat()
    license_valid = True
    if drv and drv.get("license_expiry"):
        license_valid = str(drv["license_expiry"])[:10] >= today_str

    route_field = "morning_route_id" if trip["trip_type"] == "MORNING_PICKUP" else "afternoon_route_id"
    allocs = await db.student_transport_allocations.find(
        {"school_id": sid, "vehicle_id": trip["vehicle_id"], "allocation_status": AllocationStatus.ACTIVE.value}
    ).to_list(length=300)
    matched = [a for a in allocs if a.get(route_field) == trip["route_id"]] or allocs

    not_travelling = 0
    for al in matched:
        intent = await db.transport_intentions.find_one(
            {"school_id": sid, "student_id": al["student_id"], "date": trip["scheduled_date"]}
        )
        if intent:
            iv = intent.get("intention")
            if iv == "NONE" or (trip["trip_type"] == "MORNING_PICKUP" and iv == "AFTERNOON_ONLY") or (trip["trip_type"] == "AFTERNOON_DROP" and iv == "MORNING_ONLY"):
                not_travelling += 1

    expected_count = max(0, len(matched) - not_travelling)
    capacity_ok = bool(veh and expected_count <= int(veh.get("capacity", 0)))
    checklist = trip.get("pre_trip_checklist")

    warnings: List[str] = []
    if not driver_active:
        warnings.append("Assigned driver is inactive")
    if not license_valid:
        warnings.append("Driver license is expired")
    if not vehicle_active:
        warnings.append("Vehicle is inactive or under maintenance")
    if not capacity_ok:
        warnings.append("Expected students exceed vehicle capacity")

    readiness_state = "READY"
    if warnings:
        readiness_state = "BLOCKED"
    elif not checklist:
        readiness_state = "WARNING"

    return {
        "trip_id": trip_id,
        "readiness_state": readiness_state,
        "driver_active": driver_active,
        "driver_license_valid": license_valid,
        "vehicle_active": vehicle_active,
        "capacity_sufficient": capacity_ok,
        "expected_students_count": expected_count,
        "not_travelling_count": not_travelling,
        "checklist_completed": bool(checklist),
        "pre_trip_checklist": checklist,
        "ready_to_start": driver_active and vehicle_active and capacity_ok,
        "warnings": warnings,
    }


async def submit_pre_trip_checklist(
    trip_id: str, payload: PreTripChecklistRequest, actor: UserMeOut
) -> dict:
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip_id")
    db = get_database()
    sid = ObjectId(actor.school_id)
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    if actor.role == UserRole.DRIVER:
        drv = await db.drivers.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
        if not drv or trip["driver_id"] != drv["_id"]:
            raise ForbiddenException("You can only submit checklist for your assigned trip")

    now = datetime.now(timezone.utc)
    checklist_doc = {
        **payload.model_dump(),
        "submitted_by_user_id": actor.id,
        "submitted_at": now.isoformat(),
    }
    await db.trips.update_one(
        {"_id": trip["_id"]},
        {"$set": {"pre_trip_checklist": checklist_doc, "updated_at": now}},
    )
    await trip_service.record_trip_event(db, sid, trip["_id"], "PRE_TRIP_CHECKLIST_COMPLETED", actor, checklist_doc)
    return {"trip_id": trip_id, "checklist": checklist_doc}


def _doc_status(expiry_str: str) -> tuple[int, str]:
    today = datetime.now(timezone.utc).date()
    exp = date.fromisoformat(expiry_str[:10])
    days = (exp - today).days
    if days < 0:
        return days, "EXPIRED"
    if days <= 30:
        return days, "EXPIRING_SOON"
    return days, "VALID"


async def add_vehicle_document(
    school_id: str, vehicle_id: str, payload: VehicleDocumentCreate, actor: UserMeOut
) -> VehicleDocumentOut:
    if not ObjectId.is_valid(vehicle_id):
        raise BadRequestException("Invalid vehicle_id")
    db = get_database()
    sid = ObjectId(school_id)
    v_oid = ObjectId(vehicle_id)
    veh = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not veh:
        raise NotFoundException("Vehicle not found")

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "vehicle_id": v_oid,
        "doc_type": payload.doc_type,
        "document_number": payload.document_number.strip(),
        "expiry_date": payload.expiry_date,
        "notes": payload.notes.strip() if payload.notes else None,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.vehicle_documents.insert_one(doc)
    days_rem, status = _doc_status(payload.expiry_date)
    await record_audit_log(
        action="VEHICLE_DOCUMENT_ADDED",
        entity_type="vehicle_document",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"vehicle_id": vehicle_id, "doc_type": payload.doc_type, "expiry_date": payload.expiry_date},
    )
    return VehicleDocumentOut(
        id=str(res.inserted_id),
        school_id=school_id,
        vehicle_id=vehicle_id,
        vehicle_registration=veh.get("registration_number"),
        doc_type=doc["doc_type"],
        document_number=doc["document_number"],
        expiry_date=doc["expiry_date"],
        days_remaining=days_rem,
        status=status,  # type: ignore[arg-type]
        notes=doc["notes"],
        created_at=now,
    )


async def list_vehicle_documents(school_id: str, vehicle_id: Optional[str] = None) -> List[VehicleDocumentOut]:
    db = get_database()
    sid = ObjectId(school_id)
    query: dict = {"school_id": sid}
    if vehicle_id:
        if not ObjectId.is_valid(vehicle_id):
            raise BadRequestException("Invalid vehicle_id")
        query["vehicle_id"] = ObjectId(vehicle_id)
    docs = await db.vehicle_documents.find(query).sort("expiry_date", 1).to_list(200)
    veh_map = {}
    async for v in db.vehicles.find({"school_id": sid}, {"registration_number": 1}):
        veh_map[v["_id"]] = v.get("registration_number")

    out: List[VehicleDocumentOut] = []
    for d in docs:
        days_rem, status = _doc_status(d["expiry_date"])
        out.append(
            VehicleDocumentOut(
                id=str(d["_id"]),
                school_id=school_id,
                vehicle_id=str(d["vehicle_id"]),
                vehicle_registration=veh_map.get(d["vehicle_id"]),
                doc_type=d["doc_type"],
                document_number=d["document_number"],
                expiry_date=d["expiry_date"],
                days_remaining=days_rem,
                status=status,  # type: ignore[arg-type]
                notes=d.get("notes"),
                created_at=d["created_at"],
            )
        )
    return out


async def get_compliance_alerts(school_id: str) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    vehicle_docs = await list_vehicle_documents(school_id)
    expiring_vehicle_docs = [d.model_dump(mode="json") for d in vehicle_docs if d.status in ("EXPIRED", "EXPIRING_SOON")]

    expiring_licenses = []
    async for drv in db.drivers.find({"school_id": sid, "account_status": AccountStatus.ACTIVE.value}):
        if drv.get("license_expiry"):
            days_rem, status = _doc_status(str(drv["license_expiry"]))
            if status in ("EXPIRED", "EXPIRING_SOON"):
                expiring_licenses.append(
                    {
                        "driver_id": str(drv["_id"]),
                        "full_name": drv.get("full_name"),
                        "license_number": drv.get("license_number"),
                        "expiry_date": str(drv["license_expiry"])[:10],
                        "days_remaining": days_rem,
                        "status": status,
                    }
                )
    return {
        "expiring_vehicle_documents": expiring_vehicle_docs,
        "expiring_driver_licenses": expiring_licenses,
    }


async def get_daily_operations_summary(school_id: str) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    today_str = datetime.now(timezone.utc).date().isoformat()

    trips_today = await db.trips.find({"school_id": sid, "scheduled_date": today_str}).to_list(200)
    not_started = sum(1 for t in trips_today if t["status"] in (TripStatus.SCHEDULED.value, TripStatus.READY.value))
    active = sum(1 for t in trips_today if t["status"] in (TripStatus.IN_PROGRESS.value, TripStatus.PAUSED.value))
    completed = sum(1 for t in trips_today if t["status"] == TripStatus.COMPLETED.value)
    delayed = sum(1 for t in trips_today if t.get("deviation_status") == "DEVIATED")

    vehicles_maintenance = await db.vehicles.count_documents(
        {"school_id": sid, "operational_status": OperationalStatus.MAINTENANCE.value}
    )
    open_emergencies = await db.emergency_events.count_documents(
        {"school_id": sid, "status": {"$in": ["OPEN", "ACKNOWLEDGED", "INVESTIGATING"]}}
    )
    pending_requests = await db.parent_requests.count_documents(
        {"school_id": sid, "status": {"$in": ["SUBMITTED", "UNDER_REVIEW"]}}
    )
    pending_pickups = await db.authorized_pickups.count_documents({"school_id": sid, "status": "PENDING"})
    not_travelling_today = await db.transport_intentions.count_documents(
        {"school_id": sid, "date": today_str, "intention": "NONE"}
    )
    compliance = await get_compliance_alerts(school_id)

    return {
        "date": today_str,
        "trips_scheduled_today": len(trips_today),
        "trips_not_started": not_started,
        "trips_active": active,
        "trips_completed": completed,
        "trips_delayed_or_deviated": delayed,
        "vehicles_maintenance": vehicles_maintenance,
        "open_emergencies": open_emergencies,
        "pending_parent_requests": pending_requests,
        "pending_authorized_pickups": pending_pickups,
        "students_marked_not_travelling_today": not_travelling_today,
        "expiring_documents_count": len(compliance["expiring_vehicle_documents"]) + len(compliance["expiring_driver_licenses"]),
    }

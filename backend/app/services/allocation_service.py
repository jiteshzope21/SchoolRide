import math
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, AllocationStatus, OperationalStatus, RecurrencePattern
from app.schemas.allocation import AllocationCreate, AllocationOut, AllocationUpdate, BulkAllocationCreate
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.services.audit_service import record_audit_log


async def _hydrate_allocation(db, doc: dict) -> AllocationOut:
    student_summary = None
    st = await db.students.find_one(
        {"_id": doc["student_id"]},
        {"admission_number": 1, "full_name": 1, "class_name": 1, "division": 1},
    )
    if st:
        student_summary = {
            "id": str(st["_id"]),
            "admission_number": st.get("admission_number"),
            "full_name": st.get("full_name"),
            "class_name": st.get("class_name"),
            "division": st.get("division"),
        }

    vehicle_summary = None
    veh = await db.vehicles.find_one({"_id": doc["vehicle_id"]}, {"registration_number": 1, "capacity": 1})
    if veh:
        vehicle_summary = {
            "id": str(veh["_id"]),
            "registration_number": veh.get("registration_number"),
            "capacity": veh.get("capacity"),
        }

    m_route_summary = None
    if doc.get("morning_route_id"):
        mr = await db.routes.find_one({"_id": doc["morning_route_id"]}, {"route_name": 1})
        if mr:
            m_route_summary = {"id": str(mr["_id"]), "route_name": mr.get("route_name")}

    m_stop_summary = None
    if doc.get("morning_stop_id"):
        ms = await db.route_stops.find_one({"_id": doc["morning_stop_id"]}, {"stop_name": 1})
        if ms:
            m_stop_summary = {"id": str(ms["_id"]), "stop_name": ms.get("stop_name")}

    a_route_summary = None
    if doc.get("afternoon_route_id"):
        ar = await db.routes.find_one({"_id": doc["afternoon_route_id"]}, {"route_name": 1})
        if ar:
            a_route_summary = {"id": str(ar["_id"]), "route_name": ar.get("route_name")}

    a_stop_summary = None
    if doc.get("afternoon_stop_id"):
        astop = await db.route_stops.find_one({"_id": doc["afternoon_stop_id"]}, {"stop_name": 1})
        if astop:
            a_stop_summary = {"id": str(astop["_id"]), "stop_name": astop.get("stop_name")}

    return AllocationOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        student_id=str(doc["student_id"]),
        student_summary=student_summary,
        vehicle_id=str(doc["vehicle_id"]),
        vehicle_summary=vehicle_summary,
        afternoon_vehicle_id=str(doc["afternoon_vehicle_id"]) if doc.get("afternoon_vehicle_id") else None,
        morning_route_id=str(doc["morning_route_id"]) if doc.get("morning_route_id") else None,
        morning_route_summary=m_route_summary,
        morning_stop_id=str(doc["morning_stop_id"]) if doc.get("morning_stop_id") else None,
        morning_stop_summary=m_stop_summary,
        afternoon_route_id=str(doc["afternoon_route_id"]) if doc.get("afternoon_route_id") else None,
        afternoon_route_summary=a_route_summary,
        afternoon_stop_id=str(doc["afternoon_stop_id"]) if doc.get("afternoon_stop_id") else None,
        afternoon_stop_summary=a_stop_summary,
        allocation_status=AllocationStatus(doc.get("allocation_status", "ACTIVE")),
        effective_date=doc.get("effective_date"),
        morning_enabled=bool(doc.get("morning_enabled", True)),
        afternoon_enabled=bool(doc.get("afternoon_enabled", True)),
        recurrence_pattern=RecurrencePattern(doc.get("recurrence_pattern", RecurrencePattern.SCHOOL_WORKING_DAY.value)),
        custom_weekdays=doc.get("custom_weekdays", []),
        effective_start_date=doc.get("effective_start_date") or doc.get("effective_date"),
        effective_end_date=doc.get("effective_end_date"),
        special_instructions=doc.get("special_instructions"),
        created_at=doc.get("created_at"),
    )


async def _validate_route_and_stop(db, sid: ObjectId, route_id: Optional[str], stop_id: Optional[str], label: str):
    r_oid = None
    s_oid = None
    if route_id:
        if not ObjectId.is_valid(route_id):
            raise BadRequestException(f"Invalid {label} route ID")
        r_oid = ObjectId(route_id)
        route = await db.routes.find_one({"_id": r_oid, "school_id": sid})
        if not route:
            raise NotFoundException(f"{label.capitalize()} route not found in this school")
        if stop_id:
            if not ObjectId.is_valid(stop_id):
                raise BadRequestException(f"Invalid {label} stop ID")
            s_oid = ObjectId(stop_id)
            stop = await db.route_stops.find_one({"_id": s_oid, "route_id": r_oid, "school_id": sid})
            if not stop:
                raise BadRequestException(f"{label.capitalize()} stop does not belong to the selected {label} route")
    elif stop_id:
        raise BadRequestException(f"Cannot specify a {label} stop without a {label} route")
    return r_oid, s_oid


async def list_allocations(
    school_id: str,
    page: int = 1,
    page_size: int = 20,
    vehicle_id: Optional[str] = None,
    status: Optional[str] = "ACTIVE",
) -> PaginatedResponse[AllocationOut]:
    db = get_database()
    query: dict = {"school_id": ObjectId(school_id)}
    if vehicle_id:
        if not ObjectId.is_valid(vehicle_id):
            raise BadRequestException("Invalid vehicle ID")
        query["vehicle_id"] = ObjectId(vehicle_id)
    if status:
        query["allocation_status"] = status

    total = await db.student_transport_allocations.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.student_transport_allocations.find(query).sort("created_at", -1).skip(skip).limit(page_size)
    items = [await _hydrate_allocation(db, doc) async for doc in cursor]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def create_allocation(school_id: str, payload: AllocationCreate, actor: UserMeOut) -> AllocationOut:
    db = get_database()
    sid = ObjectId(school_id)

    if not ObjectId.is_valid(payload.student_id) or not ObjectId.is_valid(payload.vehicle_id):
        raise BadRequestException("Invalid student or vehicle ID")
    st_oid = ObjectId(payload.student_id)
    v_oid = ObjectId(payload.vehicle_id)

    student = await db.students.find_one({"_id": st_oid, "school_id": sid})
    if not student:
        raise NotFoundException("Student not found in this school")
    if student.get("account_status") != AccountStatus.ACTIVE.value:
        raise BadRequestException("Inactive students cannot receive transport allocations")

    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle:
        raise NotFoundException("Vehicle not found in this school")
    if vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Inactive or maintenance vehicles cannot receive allocations")

    existing_active = await db.student_transport_allocations.find_one(
        {"school_id": sid, "student_id": st_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if existing_active:
        raise ConflictException("Student already has an active transport allocation. Edit or deactivate it first.")

    current_occupancy = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "vehicle_id": v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if current_occupancy >= vehicle["capacity"]:
        raise ConflictException(
            f"Vehicle '{vehicle['registration_number']}' is at full capacity ({current_occupancy}/{vehicle['capacity']})"
        )

    m_r_oid, m_s_oid = await _validate_route_and_stop(
        db, sid, payload.morning_route_id, payload.morning_stop_id, "morning"
    )
    a_r_oid, a_s_oid = await _validate_route_and_stop(
        db, sid, payload.afternoon_route_id, payload.afternoon_stop_id, "afternoon"
    )

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "student_id": st_oid,
        "vehicle_id": v_oid,
        "afternoon_vehicle_id": ObjectId(payload.afternoon_vehicle_id) if payload.afternoon_vehicle_id and ObjectId.is_valid(payload.afternoon_vehicle_id) else None,
        "morning_route_id": m_r_oid,
        "morning_stop_id": m_s_oid,
        "afternoon_route_id": a_r_oid,
        "afternoon_stop_id": a_s_oid,
        "allocation_status": AllocationStatus.ACTIVE.value,
        "effective_date": payload.effective_date.isoformat() if payload.effective_date else now.date().isoformat(),
        "morning_enabled": payload.morning_enabled,
        "afternoon_enabled": payload.afternoon_enabled,
        "recurrence_pattern": payload.recurrence_pattern.value,
        "custom_weekdays": payload.custom_weekdays,
        "effective_start_date": payload.effective_start_date or (payload.effective_date.isoformat() if payload.effective_date else now.date().isoformat()),
        "effective_end_date": payload.effective_end_date,
        "special_instructions": payload.special_instructions,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.student_transport_allocations.insert_one(doc)

    await record_audit_log(
        action="ALLOCATION_CREATED",
        entity_type="allocation",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"student_id": payload.student_id, "vehicle_id": payload.vehicle_id},
    )
    created = await db.student_transport_allocations.find_one({"_id": res.inserted_id})
    return await _hydrate_allocation(db, created)


async def bulk_create_allocations(school_id: str, payload: BulkAllocationCreate, actor: UserMeOut) -> list[AllocationOut]:
    db = get_database()
    sid = ObjectId(school_id)
    if not ObjectId.is_valid(payload.vehicle_id):
        raise BadRequestException("Invalid vehicle ID")
    v_oid = ObjectId(payload.vehicle_id)
    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle or vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Target vehicle not found or not active")

    if len(set(payload.student_ids)) != len(payload.student_ids):
        raise BadRequestException("Duplicate student IDs in bulk allocation request")

    current_occupancy = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "vehicle_id": v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if current_occupancy + len(payload.student_ids) > vehicle["capacity"]:
        raise ConflictException(
            f"Bulk allocation exceeds vehicle capacity ({current_occupancy} + {len(payload.student_ids)} > {vehicle['capacity']})"
        )

    # Pre-validate routes & stops once
    m_r_oid, m_s_oid = await _validate_route_and_stop(
        db, sid, payload.morning_route_id, payload.morning_stop_id, "morning"
    )
    a_r_oid, a_s_oid = await _validate_route_and_stop(
        db, sid, payload.afternoon_route_id, payload.afternoon_stop_id, "afternoon"
    )

    # Pre-validate all students before any insert so bulk allocation never leaves partial state
    student_oids = []
    for student_id in payload.student_ids:
        if not ObjectId.is_valid(student_id):
            raise BadRequestException(f"Invalid student ID: {student_id}")
        st_oid = ObjectId(student_id)
        student = await db.students.find_one({"_id": st_oid, "school_id": sid})
        if not student:
            raise NotFoundException(f"Student not found in this school: {student_id}")
        if student.get("account_status") != AccountStatus.ACTIVE.value:
            raise BadRequestException(f"Inactive student cannot receive allocation: {student.get('full_name', student_id)}")
        existing_active = await db.student_transport_allocations.find_one(
            {"school_id": sid, "student_id": st_oid, "allocation_status": AllocationStatus.ACTIVE.value}
        )
        if existing_active:
            raise ConflictException(f"Student '{student.get('full_name', student_id)}' already has an active allocation")
        student_oids.append(st_oid)

    now = datetime.now(timezone.utc)
    eff_date = payload.effective_date.isoformat() if payload.effective_date else now.date().isoformat()
    results = []
    for st_oid in student_oids:
        doc = {
            "school_id": sid,
            "student_id": st_oid,
            "vehicle_id": v_oid,
            "morning_route_id": m_r_oid,
            "morning_stop_id": m_s_oid,
            "afternoon_route_id": a_r_oid,
            "afternoon_stop_id": a_s_oid,
            "allocation_status": AllocationStatus.ACTIVE.value,
            "effective_date": eff_date,
            "created_at": now,
            "updated_at": now,
        }
        res = await db.student_transport_allocations.insert_one(doc)
        await record_audit_log(
            action="ALLOCATION_CREATED",
            entity_type="allocation",
            entity_id=str(res.inserted_id),
            actor_id=actor.id,
            actor_role=actor.role.value,
            school_id=school_id,
            metadata={"student_id": str(st_oid), "vehicle_id": payload.vehicle_id, "bulk": True},
        )
        created = await db.student_transport_allocations.find_one({"_id": res.inserted_id})
        results.append(await _hydrate_allocation(db, created))
    return results


async def update_allocation(
    school_id: str, allocation_id: str, payload: AllocationUpdate, actor: UserMeOut
) -> AllocationOut:
    if not ObjectId.is_valid(allocation_id):
        raise BadRequestException("Invalid allocation ID")
    db = get_database()
    sid = ObjectId(school_id)
    al_oid = ObjectId(allocation_id)
    existing = await db.student_transport_allocations.find_one({"_id": al_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Allocation not found")

    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if payload.vehicle_id is not None:
        if not ObjectId.is_valid(payload.vehicle_id):
            raise BadRequestException("Invalid vehicle ID")
        new_v_oid = ObjectId(payload.vehicle_id)
        if new_v_oid != existing["vehicle_id"]:
            vehicle = await db.vehicles.find_one({"_id": new_v_oid, "school_id": sid})
            if not vehicle or vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
                raise BadRequestException("Target vehicle not found or inactive")
            occ = await db.student_transport_allocations.count_documents(
                {"school_id": sid, "vehicle_id": new_v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
            )
            if occ >= vehicle["capacity"]:
                raise ConflictException("Target vehicle is at full capacity")
            updates["vehicle_id"] = new_v_oid

    if payload.morning_route_id is not None or payload.morning_stop_id is not None:
        if payload.morning_route_id == "":
            updates["morning_route_id"] = None
            updates["morning_stop_id"] = None
        else:
            r_id = payload.morning_route_id if payload.morning_route_id is not None else (
                str(existing["morning_route_id"]) if existing.get("morning_route_id") else None
            )
            s_id = None if payload.morning_stop_id == "" else payload.morning_stop_id
            mr, ms = await _validate_route_and_stop(db, sid, r_id, s_id, "morning")
            updates["morning_route_id"] = mr
            updates["morning_stop_id"] = ms

    if payload.afternoon_route_id is not None or payload.afternoon_stop_id is not None:
        if payload.afternoon_route_id == "":
            updates["afternoon_route_id"] = None
            updates["afternoon_stop_id"] = None
        else:
            r_id = payload.afternoon_route_id if payload.afternoon_route_id is not None else (
                str(existing["afternoon_route_id"]) if existing.get("afternoon_route_id") else None
            )
            s_id = None if payload.afternoon_stop_id == "" else payload.afternoon_stop_id
            ar, a_s = await _validate_route_and_stop(db, sid, r_id, s_id, "afternoon")
            updates["afternoon_route_id"] = ar
            updates["afternoon_stop_id"] = a_s

    if payload.allocation_status is not None:
        updates["allocation_status"] = payload.allocation_status.value
    if payload.effective_date is not None:
        updates["effective_date"] = payload.effective_date.isoformat()
    if payload.morning_enabled is not None:
        updates["morning_enabled"] = payload.morning_enabled
    if payload.afternoon_enabled is not None:
        updates["afternoon_enabled"] = payload.afternoon_enabled
    if payload.recurrence_pattern is not None:
        updates["recurrence_pattern"] = payload.recurrence_pattern.value
    if payload.custom_weekdays is not None:
        updates["custom_weekdays"] = payload.custom_weekdays
    if payload.effective_start_date is not None:
        updates["effective_start_date"] = payload.effective_start_date
    if payload.effective_end_date is not None:
        updates["effective_end_date"] = payload.effective_end_date or None
    if payload.special_instructions is not None:
        updates["special_instructions"] = payload.special_instructions or None

    await db.student_transport_allocations.update_one({"_id": al_oid}, {"$set": updates})

    # Safely sync future unstarted (SCHEDULED/READY) trip_attendance rows without touching started/completed trips
    if payload.allocation_status in (AllocationStatus.SUSPENDED, AllocationStatus.INACTIVE, AllocationStatus.ACTIVE):
        today_str = datetime.now(timezone.utc).date().isoformat()
        future_trips = await db.trips.find(
            {
                "school_id": sid,
                "scheduled_date": {"$gte": today_str},
                "status": {"$in": ["SCHEDULED", "READY"]},
            },
            {"_id": 1},
        ).to_list(200)
        if future_trips:
            ft_ids = [t["_id"] for t in future_trips]
            new_att = "NOT_EXPECTED" if payload.allocation_status in (AllocationStatus.SUSPENDED, AllocationStatus.INACTIVE) else "EXPECTED"
            note_msg = f"Assignment {payload.allocation_status.value.lower()}" if new_att == "NOT_EXPECTED" else None
            await db.trip_attendance.update_many(
                {"school_id": sid, "trip_id": {"$in": ft_ids}, "student_id": existing["student_id"], "status": {"$in": ["EXPECTED", "NOT_EXPECTED"]}},
                {"$set": {"status": new_att, "note": note_msg, "updated_at": updates["updated_at"]}},
            )

    await record_audit_log(
        action="ALLOCATION_UPDATED",
        entity_type="allocation",
        entity_id=allocation_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(updates.keys())},
    )
    updated = await db.student_transport_allocations.find_one({"_id": al_oid})
    return await _hydrate_allocation(db, updated)


async def deactivate_allocation(school_id: str, allocation_id: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(allocation_id):
        raise BadRequestException("Invalid allocation ID")
    db = get_database()
    sid = ObjectId(school_id)
    al_oid = ObjectId(allocation_id)
    existing = await db.student_transport_allocations.find_one({"_id": al_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Allocation not found")

    await db.student_transport_allocations.update_one(
        {"_id": al_oid},
        {"$set": {"allocation_status": AllocationStatus.INACTIVE.value, "updated_at": datetime.now(timezone.utc)}},
    )
    await record_audit_log(
        action="ALLOCATION_DEACTIVATED",
        entity_type="allocation",
        entity_id=allocation_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )

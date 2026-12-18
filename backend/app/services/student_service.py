import math
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, AllocationStatus, TransportationStatus
from app.schemas.auth import UserMeOut
from app.schemas.common import LatLng, PaginatedResponse
from app.schemas.student import StudentCreate, StudentOut, StudentUpdate
from app.services.audit_service import record_audit_log


async def _hydrate_student(db, doc: dict) -> StudentOut:
    coords = None
    if doc.get("home_location") and doc["home_location"].get("coordinates"):
        c = doc["home_location"]["coordinates"]
        coords = LatLng(lat=c[1], lng=c[0])

    parent_ids = [str(pid) for pid in doc.get("parent_ids", [])]
    parents_summary = []
    if parent_ids:
        p_cursor = db.parents.find({"_id": {"$in": [ObjectId(pid) for pid in parent_ids]}})
        async for p in p_cursor:
            parents_summary.append(
                {
                    "id": str(p["_id"]),
                    "full_name": p.get("full_name"),
                    "mobile_number": p.get("mobile_number"),
                    "email": p.get("email"),
                }
            )

    alloc = await db.student_transport_allocations.find_one(
        {
            "school_id": doc["school_id"],
            "student_id": doc["_id"],
            "allocation_status": AllocationStatus.ACTIVE.value,
        }
    )
    allocation_summary = None
    if alloc:
        veh = await db.vehicles.find_one({"_id": alloc["vehicle_id"]}, {"registration_number": 1})
        allocation_summary = {
            "allocation_id": str(alloc["_id"]),
            "vehicle_id": str(alloc["vehicle_id"]),
            "vehicle_registration": veh.get("registration_number") if veh else None,
            "morning_route_id": str(alloc["morning_route_id"]) if alloc.get("morning_route_id") else None,
            "afternoon_route_id": str(alloc["afternoon_route_id"]) if alloc.get("afternoon_route_id") else None,
        }

    return StudentOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        admission_number=doc["admission_number"],
        full_name=doc["full_name"],
        class_name=doc["class_name"],
        division=doc["division"],
        date_of_birth=doc.get("date_of_birth"),
        parent_ids=parent_ids,
        residential_address=doc["residential_address"],
        home_location=coords,
        transportation_status=TransportationStatus(doc.get("transportation_status", "REQUIRED")),
        preferred_pickup_note=doc.get("preferred_pickup_note"),
        preferred_drop_note=doc.get("preferred_drop_note"),
        account_status=AccountStatus(doc.get("account_status", "ACTIVE")),
        allocation_summary=allocation_summary,
        parents_summary=parents_summary,
        created_at=doc.get("created_at"),
    )


async def list_students(
    school_id: str,
    page: int = 1,
    page_size: int = 20,
    search: Optional[str] = None,
    class_name: Optional[str] = None,
    division: Optional[str] = None,
    vehicle_id: Optional[str] = None,
    allocation_status: Optional[str] = None,
    account_status: Optional[str] = None,
) -> PaginatedResponse[StudentOut]:
    db = get_database()
    sid = ObjectId(school_id)
    query: dict = {"school_id": sid}

    if search:
        query["$or"] = [
            {"full_name": {"$regex": search, "$options": "i"}},
            {"admission_number": {"$regex": search, "$options": "i"}},
            {"residential_address": {"$regex": search, "$options": "i"}},
        ]
    if class_name:
        query["class_name"] = class_name
    if division:
        query["division"] = division
    if account_status:
        query["account_status"] = account_status

    if vehicle_id:
        if not ObjectId.is_valid(vehicle_id):
            raise BadRequestException("Invalid vehicle_id")
        alloc_student_ids = await db.student_transport_allocations.distinct(
            "student_id",
            {"school_id": sid, "vehicle_id": ObjectId(vehicle_id), "allocation_status": AllocationStatus.ACTIVE.value},
        )
        query["_id"] = {"$in": alloc_student_ids}
    elif allocation_status in ("ALLOCATED", "UNALLOCATED"):
        alloc_student_ids = await db.student_transport_allocations.distinct(
            "student_id",
            {"school_id": sid, "allocation_status": AllocationStatus.ACTIVE.value},
        )
        if allocation_status == "ALLOCATED":
            query["_id"] = {"$in": alloc_student_ids}
        else:
            query["_id"] = {"$nin": alloc_student_ids}

    total = await db.students.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.students.find(query).sort("created_at", -1).skip(skip).limit(page_size)
    items = [await _hydrate_student(db, doc) async for doc in cursor]
    total_pages = max(1, math.ceil(total / page_size))

    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_student(school_id: str, student_id: str) -> StudentOut:
    if not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid student ID")
    db = get_database()
    doc = await db.students.find_one({"_id": ObjectId(student_id), "school_id": ObjectId(school_id)})
    if not doc:
        raise NotFoundException("Student not found")
    return await _hydrate_student(db, doc)


async def create_student(school_id: str, payload: StudentCreate, actor: UserMeOut) -> StudentOut:
    db = get_database()
    sid = ObjectId(school_id)
    adm_no = payload.admission_number.strip()

    existing_adm = await db.students.find_one({"school_id": sid, "admission_number": adm_no}, {"_id": 1})
    if existing_adm:
        raise ConflictException(f"Student with admission number '{adm_no}' already exists")

    parent_oids = []
    for pid in payload.parent_ids:
        if not ObjectId.is_valid(pid):
            raise BadRequestException(f"Invalid parent ID: {pid}")
        p = await db.parents.find_one({"_id": ObjectId(pid), "school_id": sid})
        if not p:
            raise BadRequestException(f"Parent not found in this school: {pid}")
        parent_oids.append(ObjectId(pid))

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "admission_number": payload.admission_number.strip(),
        "full_name": payload.full_name.strip(),
        "class_name": payload.class_name.strip(),
        "division": payload.division.strip(),
        "date_of_birth": payload.date_of_birth.isoformat() if payload.date_of_birth else None,
        "parent_ids": parent_oids,
        "residential_address": payload.residential_address.strip(),
        "home_location": (
            {"type": "Point", "coordinates": [payload.home_location.lng, payload.home_location.lat]}
            if payload.home_location
            else None
        ),
        "transportation_status": payload.transportation_status.value,
        "preferred_pickup_note": payload.preferred_pickup_note,
        "preferred_drop_note": payload.preferred_drop_note,
        "account_status": AccountStatus.ACTIVE.value,
        "created_at": now,
        "updated_at": now,
    }

    try:
        res = await db.students.insert_one(doc)
    except DuplicateKeyError:
        raise ConflictException(f"Student with admission number '{payload.admission_number}' already exists")

    student_oid = res.inserted_id
    if parent_oids:
        await db.parents.update_many(
            {"_id": {"$in": parent_oids}, "school_id": sid},
            {"$addToSet": {"linked_student_ids": student_oid}},
        )

    await record_audit_log(
        action="STUDENT_CREATED",
        entity_type="student",
        entity_id=str(student_oid),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"admission_number": doc["admission_number"], "full_name": doc["full_name"]},
    )

    created = await db.students.find_one({"_id": student_oid})
    return await _hydrate_student(db, created)


async def update_student(school_id: str, student_id: str, payload: StudentUpdate, actor: UserMeOut) -> StudentOut:
    if not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid student ID")
    db = get_database()
    sid = ObjectId(school_id)
    st_oid = ObjectId(student_id)
    existing = await db.students.find_one({"_id": st_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Student not found")

    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if payload.admission_number is not None:
        updates["admission_number"] = payload.admission_number.strip()
    if payload.full_name is not None:
        updates["full_name"] = payload.full_name.strip()
    if payload.class_name is not None:
        updates["class_name"] = payload.class_name.strip()
    if payload.division is not None:
        updates["division"] = payload.division.strip()
    if payload.date_of_birth is not None:
        updates["date_of_birth"] = payload.date_of_birth.isoformat()
    if payload.residential_address is not None:
        updates["residential_address"] = payload.residential_address.strip()
    if payload.home_location is not None:
        updates["home_location"] = {
            "type": "Point",
            "coordinates": [payload.home_location.lng, payload.home_location.lat],
        }
    if payload.transportation_status is not None:
        updates["transportation_status"] = payload.transportation_status.value
    if payload.preferred_pickup_note is not None:
        updates["preferred_pickup_note"] = payload.preferred_pickup_note
    if payload.preferred_drop_note is not None:
        updates["preferred_drop_note"] = payload.preferred_drop_note
    if payload.account_status is not None:
        updates["account_status"] = payload.account_status.value

    if payload.parent_ids is not None:
        new_parent_oids = []
        for pid in payload.parent_ids:
            if not ObjectId.is_valid(pid):
                raise BadRequestException(f"Invalid parent ID: {pid}")
            p = await db.parents.find_one({"_id": ObjectId(pid), "school_id": sid})
            if not p:
                raise BadRequestException(f"Parent not found in this school: {pid}")
            new_parent_oids.append(ObjectId(pid))

        old_parent_oids = existing.get("parent_ids", [])
        removed = set(old_parent_oids) - set(new_parent_oids)
        added = set(new_parent_oids) - set(old_parent_oids)
        if removed:
            await db.parents.update_many(
                {"_id": {"$in": list(removed)}},
                {"$pull": {"linked_student_ids": st_oid}},
            )
        if added:
            await db.parents.update_many(
                {"_id": {"$in": list(added)}},
                {"$addToSet": {"linked_student_ids": st_oid}},
            )
        updates["parent_ids"] = new_parent_oids

    try:
        await db.students.update_one({"_id": st_oid, "school_id": sid}, {"$set": updates})
    except DuplicateKeyError:
        raise ConflictException("Another student with this admission number already exists")

    if payload.account_status == AccountStatus.INACTIVE:
        await db.student_transport_allocations.update_many(
            {"student_id": st_oid, "school_id": sid, "allocation_status": AllocationStatus.ACTIVE.value},
            {"$set": {"allocation_status": AllocationStatus.INACTIVE.value, "updated_at": updates["updated_at"]}},
        )

    await record_audit_log(
        action="STUDENT_UPDATED",
        entity_type="student",
        entity_id=student_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(updates.keys())},
    )

    updated = await db.students.find_one({"_id": st_oid})
    return await _hydrate_student(db, updated)


async def deactivate_student(school_id: str, student_id: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid student ID")
    db = get_database()
    sid = ObjectId(school_id)
    st_oid = ObjectId(student_id)
    existing = await db.students.find_one({"_id": st_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Student not found")

    now = datetime.now(timezone.utc)
    await db.students.update_one(
        {"_id": st_oid, "school_id": sid},
        {"$set": {"account_status": AccountStatus.INACTIVE.value, "updated_at": now}},
    )
    await db.student_transport_allocations.update_many(
        {"student_id": st_oid, "school_id": sid, "allocation_status": AllocationStatus.ACTIVE.value},
        {"$set": {"allocation_status": AllocationStatus.INACTIVE.value, "updated_at": now}},
    )
    await record_audit_log(
        action="STUDENT_DEACTIVATED",
        entity_type="student",
        entity_id=student_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )

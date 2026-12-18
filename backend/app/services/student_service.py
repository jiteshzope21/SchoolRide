import csv
import io
import math
from datetime import datetime, timezone
from typing import List, Optional
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, AllocationStatus, OperationalStatus, TransportationStatus, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import LatLng, PaginatedResponse
from app.schemas.student import (
    BulkImportConfirmResponse,
    BulkImportPreviewResponse,
    BulkImportRowPreview,
    BulkImportRowResult,
    StudentCreate,
    StudentOut,
    StudentUpdate,
    UnifiedStudentRegistrationRequest,
    UnifiedStudentRegistrationResponse,
)
from app.services.audit_service import record_audit_log
from app.services.parent_service import _hydrate_parent, create_parent_invitation
from app.utils.phone import normalize_mobile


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


async def lookup_parent_by_mobile(school_id: str, mobile: str) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    norm = normalize_mobile(mobile)
    parent = await db.parents.find_one({"school_id": sid, "mobile_number": norm})
    if not parent:
        return {"found": False, "normalized_mobile": norm}
    return {
        "found": True,
        "normalized_mobile": norm,
        "parent_id": str(parent["_id"]),
        "full_name": parent.get("full_name"),
        "email": parent.get("email"),
        "linked_children_count": len(parent.get("linked_student_ids", [])),
        "account_status": parent.get("account_status", "ACTIVE"),
    }


async def _try_auto_allocate(
    db,
    sid: ObjectId,
    student_oid: ObjectId,
    payload: UnifiedStudentRegistrationRequest,
    actor: UserMeOut,
    now: datetime,
) -> tuple[bool, List[str]]:
    warnings: List[str] = []
    if payload.transportation_status != TransportationStatus.REQUIRED or not payload.auto_allocate:
        return False, warnings
    if not payload.vehicle_id:
        warnings.append("Auto-allocation skipped: no vehicle selected.")
        return False, warnings
    if not ObjectId.is_valid(payload.vehicle_id):
        warnings.append("Auto-allocation skipped: invalid vehicle ID.")
        return False, warnings

    v_oid = ObjectId(payload.vehicle_id)
    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle or vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
        warnings.append("Auto-allocation skipped: selected vehicle is missing or not ACTIVE.")
        return False, warnings

    # Check assigned driver active if present
    if vehicle.get("assigned_driver_id"):
        drv = await db.drivers.find_one({"_id": vehicle["assigned_driver_id"], "school_id": sid})
        if not drv or drv.get("account_status") != AccountStatus.ACTIVE.value:
            warnings.append("Auto-allocation skipped: assigned driver is inactive.")
            return False, warnings

    active_count = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "vehicle_id": v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if active_count >= int(vehicle.get("capacity", 0)):
        warnings.append(f"Auto-allocation skipped: vehicle {vehicle.get('registration_number')} is at full capacity.")
        return False, warnings

    m_route_oid = ObjectId(payload.morning_route_id) if payload.morning_route_id and ObjectId.is_valid(payload.morning_route_id) else None
    m_stop_oid = ObjectId(payload.morning_stop_id) if payload.morning_stop_id and ObjectId.is_valid(payload.morning_stop_id) else None
    a_route_oid = ObjectId(payload.afternoon_route_id) if payload.afternoon_route_id and ObjectId.is_valid(payload.afternoon_route_id) else None
    a_stop_oid = ObjectId(payload.afternoon_stop_id) if payload.afternoon_stop_id and ObjectId.is_valid(payload.afternoon_stop_id) else None

    if m_route_oid and m_stop_oid:
        stop_ok = await db.route_stops.find_one({"_id": m_stop_oid, "route_id": m_route_oid, "school_id": sid})
        if not stop_ok:
            warnings.append("Morning stop does not belong to selected morning route; morning route cleared.")
            m_route_oid, m_stop_oid = None, None
    if a_route_oid and a_stop_oid:
        stop_ok = await db.route_stops.find_one({"_id": a_stop_oid, "route_id": a_route_oid, "school_id": sid})
        if not stop_ok:
            warnings.append("Afternoon stop does not belong to selected afternoon route; afternoon route cleared.")
            a_route_oid, a_stop_oid = None, None

    if not m_route_oid and not a_route_oid:
        warnings.append("Auto-allocation skipped: at least one valid route and stop must be selected.")
        return False, warnings

    alloc_doc = {
        "school_id": sid,
        "student_id": student_oid,
        "vehicle_id": v_oid,
        "morning_route_id": m_route_oid,
        "morning_stop_id": m_stop_oid,
        "afternoon_route_id": a_route_oid,
        "afternoon_stop_id": a_stop_oid,
        "allocation_status": AllocationStatus.ACTIVE.value,
        "created_at": now,
        "updated_at": now,
    }
    alloc_res = await db.student_transport_allocations.insert_one(alloc_doc)
    await record_audit_log(
        action="ALLOCATION_AUTO_CREATED",
        entity_type="allocation",
        entity_id=str(alloc_res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=str(sid),
        metadata={"student_id": str(student_oid), "vehicle_id": str(v_oid)},
    )
    return True, warnings


async def register_student_unified(
    school_id: str,
    payload: UnifiedStudentRegistrationRequest,
    actor: UserMeOut,
) -> UnifiedStudentRegistrationResponse:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)
    adm_no = payload.admission_number.strip()

    if await db.students.find_one({"school_id": sid, "admission_number": adm_no}, {"_id": 1}):
        raise ConflictException(f"Admission number '{adm_no}' already exists in this school")

    norm_mobile = normalize_mobile(payload.parent_mobile_number)
    parent_email = payload.parent_email.lower().strip() if payload.parent_email else None
    parent_name = payload.parent_full_name.strip()

    existing_parent = await db.parents.find_one({"school_id": sid, "mobile_number": norm_mobile})
    if not existing_parent and parent_email:
        existing_parent = await db.parents.find_one({"school_id": sid, "email": parent_email})

    activation_token: Optional[str] = None
    activation_url: Optional[str] = None

    if existing_parent:
        if (
            existing_parent.get("full_name", "").strip().lower() != parent_name.lower()
            and not payload.confirm_name_mismatch
        ):
            raise ConflictException(
                f"Mobile {norm_mobile} is already linked to parent '{existing_parent.get('full_name')}'. "
                "Confirm name mismatch to link this student to the existing parent account."
            )
        parent_oid = existing_parent["_id"]
        parent_action = "REUSED_EXISTING"
    else:
        user_doc = {
            "school_id": sid,
            "role": UserRole.PARENT.value,
            "full_name": parent_name,
            "email": parent_email,
            "mobile_number": norm_mobile,
            "password_hash": "",
            "account_status": AccountStatus.PENDING_ACTIVATION.value,
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
        try:
            user_res = await db.users.insert_one(user_doc)
        except DuplicateKeyError:
            raise ConflictException("A user account with this mobile number or email already exists")

        parent_doc = {
            "user_id": user_res.inserted_id,
            "school_id": sid,
            "full_name": parent_name,
            "mobile_number": norm_mobile,
            "email": parent_email,
            "relationship": payload.parent_relationship.strip(),
            "secondary_guardian_contact": payload.secondary_guardian_contact.strip()
            if payload.secondary_guardian_contact
            else None,
            "emergency_contact": payload.emergency_contact.strip() if payload.emergency_contact else None,
            "verified": False,
            "account_status": AccountStatus.PENDING_ACTIVATION.value,
            "linked_student_ids": [],
            "created_at": now,
            "updated_at": now,
        }
        parent_res = await db.parents.insert_one(parent_doc)
        parent_oid = parent_res.inserted_id
        parent_action = "CREATED_INVITED"
        activation_token, activation_url, _ = await create_parent_invitation(
            db, sid, parent_oid, user_res.inserted_id, actor
        )

    home_loc = None
    if payload.home_location:
        home_loc = {"type": "Point", "coordinates": [payload.home_location.lng, payload.home_location.lat]}

    student_doc = {
        "school_id": sid,
        "admission_number": adm_no,
        "full_name": payload.full_name.strip(),
        "class_name": payload.class_name.strip(),
        "division": payload.division.strip(),
        "date_of_birth": payload.date_of_birth.isoformat() if payload.date_of_birth else None,
        "gender": payload.gender.strip() if payload.gender else None,
        "parent_ids": [parent_oid],
        "residential_address": payload.residential_address.strip(),
        "home_location": home_loc,
        "transportation_status": payload.transportation_status.value,
        "preferred_pickup_note": payload.preferred_pickup_note.strip() if payload.preferred_pickup_note else None,
        "preferred_drop_note": payload.preferred_drop_note.strip() if payload.preferred_drop_note else None,
        "account_status": AccountStatus.ACTIVE.value,
        "created_at": now,
        "updated_at": now,
    }
    try:
        st_res = await db.students.insert_one(student_doc)
    except Exception as exc:
        # Roll back newly created invited parent/user/invitation if student insert fails
        if parent_action == "CREATED_INVITED":
            await db.parent_invitations.delete_many({"parent_id": parent_oid})
            await db.parents.delete_one({"_id": parent_oid})
            await db.users.delete_one({"_id": user_res.inserted_id})
        if isinstance(exc, DuplicateKeyError):
            raise ConflictException(f"Admission number '{adm_no}' already exists")
        raise

    student_oid = st_res.inserted_id
    await db.parents.update_one(
        {"_id": parent_oid},
        {"$addToSet": {"linked_student_ids": student_oid}, "$set": {"updated_at": now}},
    )

    alloc_created, alloc_warnings = await _try_auto_allocate(db, sid, student_oid, payload, actor, now)

    await record_audit_log(
        action="UNIFIED_STUDENT_REGISTERED",
        entity_type="student",
        entity_id=str(student_oid),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={
            "admission_number": adm_no,
            "parent_id": str(parent_oid),
            "parent_action": parent_action,
            "allocation_created": alloc_created,
        },
    )

    created_student = await db.students.find_one({"_id": student_oid})
    created_parent = await db.parents.find_one({"_id": parent_oid})
    return UnifiedStudentRegistrationResponse(
        student=await _hydrate_student(db, created_student),
        parent=await _hydrate_parent(db, created_parent),
        parent_action=parent_action,
        activation_token=activation_token,
        activation_url=activation_url,
        allocation_created=alloc_created,
        allocation_warnings=alloc_warnings,
    )


def get_bulk_import_template_csv() -> str:
    return (
        "admission_number,full_name,class_name,division,residential_address,"
        "transportation_status,parent_full_name,parent_mobile_number,parent_email,parent_relationship\n"
        "ADM-1001,Aarav Sharma,5,A,12 Maple Street Springfield,REQUIRED,Priya Sharma,+919876543210,priya@example.com,Mother\n"
        "ADM-1002,Ananya Sharma,3,B,12 Maple Street Springfield,REQUIRED,Priya Sharma,+919876543210,priya@example.com,Mother\n"
    )


async def preview_bulk_student_import(school_id: str, csv_content: str) -> BulkImportPreviewResponse:
    db = get_database()
    sid = ObjectId(school_id)
    reader = csv.DictReader(io.StringIO(csv_content.strip()))
    if not reader.fieldnames:
        raise BadRequestException("CSV file is empty or missing header row")

    existing_adms = set(
        await db.students.distinct("admission_number", {"school_id": sid})
    )
    existing_parents_by_mob: dict = {}
    async for p in db.parents.find({"school_id": sid}, {"mobile_number": 1, "full_name": 1}):
        if p.get("mobile_number"):
            existing_parents_by_mob[p["mobile_number"]] = p.get("full_name", "")

    seen_adms_in_csv: set = set()
    rows: List[BulkImportRowPreview] = []
    valid_count = 0

    for idx, raw in enumerate(reader, start=1):
        adm = (raw.get("admission_number") or "").strip()
        fname = (raw.get("full_name") or "").strip()
        cls = (raw.get("class_name") or "").strip()
        div = (raw.get("division") or "").strip()
        addr = (raw.get("residential_address") or "").strip()
        t_status = (raw.get("transportation_status") or "REQUIRED").strip().upper()
        p_name = (raw.get("parent_full_name") or "").strip()
        p_mob = (raw.get("parent_mobile_number") or "").strip()
        p_email = (raw.get("parent_email") or "").strip() or None
        p_rel = (raw.get("parent_relationship") or "Parent").strip() or "Parent"

        errors: List[str] = []
        warnings: List[str] = []
        match_status = "NEW"

        if not adm:
            errors.append("Missing admission_number")
        elif adm in existing_adms:
            errors.append(f"Admission number '{adm}' already exists")
        elif adm in seen_adms_in_csv:
            errors.append(f"Duplicate admission_number '{adm}' in CSV")
        seen_adms_in_csv.add(adm)

        if len(fname) < 2:
            errors.append("Invalid or missing student full_name")
        if not cls:
            errors.append("Missing class_name")
        if not div:
            errors.append("Missing division")
        if len(addr) < 3:
            errors.append("Missing residential_address")
        if t_status not in ("REQUIRED", "NOT_REQUIRED"):
            errors.append("transportation_status must be REQUIRED or NOT_REQUIRED")
        if len(p_name) < 2:
            errors.append("Missing parent_full_name")

        norm_mob = ""
        try:
            norm_mob = normalize_mobile(p_mob)
        except BadRequestException as exc:
            errors.append(str(exc.detail))

        if norm_mob and norm_mob in existing_parents_by_mob:
            existing_pname = existing_parents_by_mob[norm_mob]
            if existing_pname.strip().lower() != p_name.lower():
                match_status = "NAME_CONFLICT"
                warnings.append(f"Mobile {norm_mob} already registered to '{existing_pname}'")
            else:
                match_status = "REUSE_EXISTING"

        is_valid = len(errors) == 0
        if is_valid:
            valid_count += 1

        rows.append(
            BulkImportRowPreview(
                row_number=idx,
                admission_number=adm,
                full_name=fname,
                class_name=cls,
                division=div,
                residential_address=addr,
                transportation_status=t_status if t_status in ("REQUIRED", "NOT_REQUIRED") else "REQUIRED",
                parent_full_name=p_name,
                parent_mobile_number=norm_mob or p_mob,
                parent_email=p_email,
                parent_relationship=p_rel,
                valid=is_valid,
                parent_match_status=match_status,
                errors=errors,
                warnings=warnings,
            )
        )

    return BulkImportPreviewResponse(
        total_rows=len(rows),
        valid_count=valid_count,
        invalid_count=len(rows) - valid_count,
        rows=rows,
    )


async def confirm_bulk_student_import(
    school_id: str,
    rows: List[UnifiedStudentRegistrationRequest],
    actor: UserMeOut,
) -> BulkImportConfirmResponse:
    results: List[BulkImportRowResult] = []
    imported = 0
    failed = 0
    new_parents = 0
    reused_parents = 0

    for idx, row in enumerate(rows, start=1):
        try:
            res = await register_student_unified(school_id, row, actor)
            imported += 1
            if res.parent_action == "CREATED_INVITED":
                new_parents += 1
            else:
                reused_parents += 1
            results.append(
                BulkImportRowResult(
                    row_number=idx,
                    admission_number=row.admission_number,
                    status="IMPORTED",
                    parent_action=res.parent_action,
                    activation_url=res.activation_url,
                )
            )
        except Exception as exc:
            failed += 1
            err_msg = getattr(exc, "detail", str(exc))
            results.append(
                BulkImportRowResult(
                    row_number=idx,
                    admission_number=row.admission_number,
                    status="FAILED",
                    error=str(err_msg),
                )
            )

    return BulkImportConfirmResponse(
        imported_count=imported,
        failed_count=failed,
        new_parents_created=new_parents,
        existing_parents_reused=reused_parents,
        results=results,
    )

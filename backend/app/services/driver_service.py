import math
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.core.security import hash_password
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, DriverAvailabilityStatus, OperationalStatus, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.driver import DriverCreate, DriverOut, DriverUpdate
from app.services.audit_service import record_audit_log


async def _hydrate_driver(db, doc: dict) -> DriverOut:
    user = await db.users.find_one({"_id": doc["user_id"]}, {"must_change_password": 1})
    veh_summary = None
    if doc.get("assigned_vehicle_id"):
        veh = await db.vehicles.find_one(
            {"_id": doc["assigned_vehicle_id"]},
            {"registration_number": 1, "vehicle_type": 1, "capacity": 1},
        )
        if veh:
            veh_summary = {
                "id": str(veh["_id"]),
                "registration_number": veh.get("registration_number"),
                "vehicle_type": veh.get("vehicle_type"),
                "capacity": veh.get("capacity"),
            }
    return DriverOut(
        id=str(doc["_id"]),
        user_id=str(doc["user_id"]),
        school_id=str(doc["school_id"]),
        full_name=doc["full_name"],
        mobile_number=doc["mobile_number"],
        email=doc.get("email"),
        emergency_contact=doc["emergency_contact"],
        license_number=doc["license_number"],
        license_expiry=doc["license_expiry"],
        address=doc.get("address"),
        assigned_vehicle_id=str(doc["assigned_vehicle_id"]) if doc.get("assigned_vehicle_id") else None,
        assigned_vehicle_summary=veh_summary,
        availability_status=DriverAvailabilityStatus(doc.get("availability_status", "AVAILABLE")),
        account_status=AccountStatus(doc.get("account_status", "ACTIVE")),
        must_change_password=bool(user.get("must_change_password", False)) if user else False,
        created_at=doc.get("created_at"),
    )


async def list_drivers(
    school_id: str,
    page: int = 1,
    page_size: int = 20,
    search: Optional[str] = None,
    account_status: Optional[str] = None,
) -> PaginatedResponse[DriverOut]:
    db = get_database()
    sid = ObjectId(school_id)
    query: dict = {"school_id": sid}
    if search:
        query["$or"] = [
            {"full_name": {"$regex": search, "$options": "i"}},
            {"mobile_number": {"$regex": search, "$options": "i"}},
            {"license_number": {"$regex": search, "$options": "i"}},
        ]
    if account_status:
        query["account_status"] = account_status

    total = await db.drivers.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.drivers.find(query).sort("created_at", -1).skip(skip).limit(page_size)
    items = [await _hydrate_driver(db, doc) async for doc in cursor]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def get_driver(school_id: str, driver_id: str) -> DriverOut:
    if not ObjectId.is_valid(driver_id):
        raise BadRequestException("Invalid driver ID")
    db = get_database()
    doc = await db.drivers.find_one({"_id": ObjectId(driver_id), "school_id": ObjectId(school_id)})
    if not doc:
        raise NotFoundException("Driver not found")
    return await _hydrate_driver(db, doc)


async def create_driver(school_id: str, payload: DriverCreate, actor: UserMeOut) -> DriverOut:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)

    user_doc = {
        "school_id": sid,
        "role": UserRole.DRIVER.value,
        "full_name": payload.full_name.strip(),
        "email": payload.email.lower().strip() if payload.email else None,
        "mobile_number": payload.mobile_number.strip(),
        "password_hash": hash_password(payload.initial_password),
        "account_status": AccountStatus.ACTIVE.value,
        "must_change_password": True,
        "created_at": now,
        "updated_at": now,
    }
    try:
        user_res = await db.users.insert_one(user_doc)
    except DuplicateKeyError:
        raise ConflictException("A driver account with this mobile number or email already exists")

    driver_doc = {
        "user_id": user_res.inserted_id,
        "school_id": sid,
        "full_name": payload.full_name.strip(),
        "mobile_number": payload.mobile_number.strip(),
        "email": payload.email.lower().strip() if payload.email else None,
        "emergency_contact": payload.emergency_contact.strip(),
        "license_number": payload.license_number.strip().upper(),
        "license_expiry": payload.license_expiry.isoformat(),
        "address": payload.address,
        "assigned_vehicle_id": None,
        "availability_status": DriverAvailabilityStatus.AVAILABLE.value,
        "account_status": AccountStatus.ACTIVE.value,
        "created_at": now,
        "updated_at": now,
    }
    try:
        d_res = await db.drivers.insert_one(driver_doc)
    except DuplicateKeyError:
        await db.users.delete_one({"_id": user_res.inserted_id})
        raise ConflictException("A driver with this license number already exists in this school")

    await record_audit_log(
        action="DRIVER_CREATED",
        entity_type="driver",
        entity_id=str(d_res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"full_name": driver_doc["full_name"], "license_number": driver_doc["license_number"]},
    )
    created = await db.drivers.find_one({"_id": d_res.inserted_id})
    return await _hydrate_driver(db, created)


async def update_driver(school_id: str, driver_id: str, payload: DriverUpdate, actor: UserMeOut) -> DriverOut:
    if not ObjectId.is_valid(driver_id):
        raise BadRequestException("Invalid driver ID")
    db = get_database()
    sid = ObjectId(school_id)
    d_oid = ObjectId(driver_id)
    existing = await db.drivers.find_one({"_id": d_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Driver not found")

    now = datetime.now(timezone.utc)
    d_updates: dict = {"updated_at": now}
    u_updates: dict = {"updated_at": now}

    if payload.full_name is not None:
        d_updates["full_name"] = payload.full_name.strip()
        u_updates["full_name"] = payload.full_name.strip()
    if payload.mobile_number is not None:
        d_updates["mobile_number"] = payload.mobile_number.strip()
        u_updates["mobile_number"] = payload.mobile_number.strip()
    if payload.email is not None:
        d_updates["email"] = payload.email.lower().strip()
        u_updates["email"] = payload.email.lower().strip()
    if payload.emergency_contact is not None:
        d_updates["emergency_contact"] = payload.emergency_contact.strip()
    if payload.license_number is not None:
        d_updates["license_number"] = payload.license_number.strip().upper()
    if payload.license_expiry is not None:
        d_updates["license_expiry"] = payload.license_expiry.isoformat()
    if payload.address is not None:
        d_updates["address"] = payload.address
    if payload.availability_status is not None:
        d_updates["availability_status"] = payload.availability_status.value
    if payload.account_status is not None:
        d_updates["account_status"] = payload.account_status.value
        u_updates["account_status"] = payload.account_status.value
        if payload.account_status == AccountStatus.INACTIVE and existing.get("assigned_vehicle_id"):
            await db.vehicles.update_one(
                {"_id": existing["assigned_vehicle_id"], "school_id": sid, "assigned_driver_id": d_oid},
                {"$set": {"assigned_driver_id": None, "updated_at": now}},
            )
            d_updates["assigned_vehicle_id"] = None
            d_updates["availability_status"] = DriverAvailabilityStatus.INACTIVE.value

    try:
        await db.users.update_one({"_id": existing["user_id"]}, {"$set": u_updates})
        await db.drivers.update_one({"_id": d_oid, "school_id": sid}, {"$set": d_updates})
    except DuplicateKeyError:
        raise ConflictException("Duplicate mobile number, email, or license number")

    await record_audit_log(
        action="DRIVER_UPDATED",
        entity_type="driver",
        entity_id=driver_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(d_updates.keys())},
    )
    updated = await db.drivers.find_one({"_id": d_oid})
    return await _hydrate_driver(db, updated)


async def assign_vehicle_to_driver(
    school_id: str, driver_id: str, vehicle_id: Optional[str], actor: UserMeOut
) -> DriverOut:
    if not ObjectId.is_valid(driver_id):
        raise BadRequestException("Invalid driver ID")
    db = get_database()
    sid = ObjectId(school_id)
    d_oid = ObjectId(driver_id)
    driver = await db.drivers.find_one({"_id": d_oid, "school_id": sid})
    if not driver:
        raise NotFoundException("Driver not found")

    if driver.get("account_status") != AccountStatus.ACTIVE.value and vehicle_id is not None:
        raise BadRequestException("Cannot assign a vehicle to an inactive driver")

    now = datetime.now(timezone.utc)

    # Clear previous vehicle link if any
    if driver.get("assigned_vehicle_id"):
        await db.vehicles.update_one(
            {"_id": driver["assigned_vehicle_id"], "school_id": sid, "assigned_driver_id": d_oid},
            {"$set": {"assigned_driver_id": None, "updated_at": now}},
        )

    if vehicle_id is None:
        await db.drivers.update_one(
            {"_id": d_oid},
            {
                "$set": {
                    "assigned_vehicle_id": None,
                    "availability_status": DriverAvailabilityStatus.AVAILABLE.value,
                    "updated_at": now,
                }
            },
        )
    else:
        if not ObjectId.is_valid(vehicle_id):
            raise BadRequestException("Invalid vehicle ID")
        v_oid = ObjectId(vehicle_id)
        vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
        if not vehicle:
            raise NotFoundException("Vehicle not found")
        if vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
            raise BadRequestException("Cannot assign an inactive or maintenance vehicle")

        # Unassign previous driver from this vehicle if any
        if vehicle.get("assigned_driver_id") and vehicle["assigned_driver_id"] != d_oid:
            await db.drivers.update_one(
                {"_id": vehicle["assigned_driver_id"], "school_id": sid},
                {
                    "$set": {
                        "assigned_vehicle_id": None,
                        "availability_status": DriverAvailabilityStatus.AVAILABLE.value,
                        "updated_at": now,
                    }
                },
            )

        await db.vehicles.update_one(
            {"_id": v_oid},
            {"$set": {"assigned_driver_id": d_oid, "updated_at": now}},
        )
        await db.drivers.update_one(
            {"_id": d_oid},
            {
                "$set": {
                    "assigned_vehicle_id": v_oid,
                    "availability_status": DriverAvailabilityStatus.ASSIGNED.value,
                    "updated_at": now,
                }
            },
        )

    await record_audit_log(
        action="DRIVER_VEHICLE_ASSIGNMENT_CHANGED",
        entity_type="driver",
        entity_id=driver_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"vehicle_id": vehicle_id},
    )
    updated = await db.drivers.find_one({"_id": d_oid})
    return await _hydrate_driver(db, updated)


async def reset_driver_password(school_id: str, driver_id: str, new_password: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(driver_id):
        raise BadRequestException("Invalid driver ID")
    db = get_database()
    existing = await db.drivers.find_one({"_id": ObjectId(driver_id), "school_id": ObjectId(school_id)})
    if not existing:
        raise NotFoundException("Driver not found")

    await db.users.update_one(
        {"_id": existing["user_id"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "must_change_password": True,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    await db.refresh_tokens.update_many({"user_id": existing["user_id"]}, {"$set": {"revoked": True}})
    await record_audit_log(
        action="DRIVER_PASSWORD_RESET",
        entity_type="driver",
        entity_id=driver_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )

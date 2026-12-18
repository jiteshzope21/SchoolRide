import math
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import (
    AccountStatus,
    AllocationStatus,
    DriverAvailabilityStatus,
    GPSSourceType,
    OperationalStatus,
)
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.vehicle import VehicleCreate, VehicleOut, VehicleUpdate
from app.services.audit_service import record_audit_log


async def _hydrate_vehicle(db, doc: dict) -> VehicleOut:
    driver_summary = None
    if doc.get("assigned_driver_id"):
        d = await db.drivers.find_one(
            {"_id": doc["assigned_driver_id"]},
            {"full_name": 1, "mobile_number": 1, "license_number": 1},
        )
        if d:
            driver_summary = {
                "id": str(d["_id"]),
                "full_name": d.get("full_name"),
                "mobile_number": d.get("mobile_number"),
                "license_number": d.get("license_number"),
            }

    gps_summary = None
    if doc.get("gps_device_id"):
        g = await db.gps_devices.find_one({"_id": doc["gps_device_id"]})
        if g:
            gps_summary = {
                "id": str(g["_id"]),
                "manufacturer": g.get("manufacturer"),
                "model": g.get("model"),
                "device_identifier": g.get("device_identifier"),
                "protocol": g.get("protocol"),
                "status": g.get("status"),
            }

    allocated_count = await db.student_transport_allocations.count_documents(
        {
            "school_id": doc["school_id"],
            "vehicle_id": doc["_id"],
            "allocation_status": AllocationStatus.ACTIVE.value,
        }
    )

    return VehicleOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        registration_number=doc["registration_number"],
        vehicle_type=doc["vehicle_type"],
        capacity=doc["capacity"],
        manufacturer=doc.get("manufacturer"),
        model=doc.get("model"),
        assigned_driver_id=str(doc["assigned_driver_id"]) if doc.get("assigned_driver_id") else None,
        assigned_driver_summary=driver_summary,
        gps_tracking_source=GPSSourceType(doc.get("gps_tracking_source", "HARDWARE")),
        gps_device_id=str(doc["gps_device_id"]) if doc.get("gps_device_id") else None,
        gps_device_summary=gps_summary,
        operational_status=OperationalStatus(doc.get("operational_status", "ACTIVE")),
        allocated_student_count=allocated_count,
        created_at=doc.get("created_at"),
    )


async def list_vehicles(
    school_id: str,
    page: int = 1,
    page_size: int = 20,
    search: Optional[str] = None,
    operational_status: Optional[str] = None,
) -> PaginatedResponse[VehicleOut]:
    db = get_database()
    sid = ObjectId(school_id)
    query: dict = {"school_id": sid}
    if search:
        query["$or"] = [
            {"registration_number": {"$regex": search, "$options": "i"}},
            {"manufacturer": {"$regex": search, "$options": "i"}},
            {"model": {"$regex": search, "$options": "i"}},
        ]
    if operational_status:
        query["operational_status"] = operational_status

    total = await db.vehicles.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.vehicles.find(query).sort("created_at", -1).skip(skip).limit(page_size)
    items = [await _hydrate_vehicle(db, doc) async for doc in cursor]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def get_vehicle(school_id: str, vehicle_id: str) -> VehicleOut:
    if not ObjectId.is_valid(vehicle_id):
        raise BadRequestException("Invalid vehicle ID")
    db = get_database()
    doc = await db.vehicles.find_one({"_id": ObjectId(vehicle_id), "school_id": ObjectId(school_id)})
    if not doc:
        raise NotFoundException("Vehicle not found")
    return await _hydrate_vehicle(db, doc)


async def create_vehicle(school_id: str, payload: VehicleCreate, actor: UserMeOut) -> VehicleOut:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)

    vehicle_doc = {
        "school_id": sid,
        "registration_number": payload.registration_number.strip().upper(),
        "vehicle_type": payload.vehicle_type.strip().upper(),
        "capacity": payload.capacity,
        "manufacturer": payload.manufacturer,
        "model": payload.model,
        "assigned_driver_id": None,
        "gps_tracking_source": payload.gps_tracking_source.value,
        "gps_device_id": None,
        "operational_status": payload.operational_status.value,
        "created_at": now,
        "updated_at": now,
    }
    try:
        v_res = await db.vehicles.insert_one(vehicle_doc)
    except DuplicateKeyError:
        raise ConflictException(f"Vehicle '{payload.registration_number}' already exists")

    v_oid = v_res.inserted_id
    if payload.gps_device and payload.gps_device.device_identifier:
        gps_doc = {
            "school_id": sid,
            "vehicle_id": v_oid,
            "manufacturer": payload.gps_device.manufacturer,
            "model": payload.gps_device.model,
            "device_identifier": payload.gps_device.device_identifier.strip(),
            "protocol": payload.gps_device.protocol or "GENERIC",
            "status": "CONFIGURED",
            "created_at": now,
            "updated_at": now,
        }
        try:
            g_res = await db.gps_devices.insert_one(gps_doc)
            await db.vehicles.update_one({"_id": v_oid}, {"$set": {"gps_device_id": g_res.inserted_id}})
        except DuplicateKeyError:
            await db.vehicles.delete_one({"_id": v_oid})
            raise ConflictException(f"GPS device identifier '{payload.gps_device.device_identifier}' is already registered")

    await record_audit_log(
        action="VEHICLE_CREATED",
        entity_type="vehicle",
        entity_id=str(v_oid),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"registration_number": vehicle_doc["registration_number"], "capacity": vehicle_doc["capacity"]},
    )
    created = await db.vehicles.find_one({"_id": v_oid})
    return await _hydrate_vehicle(db, created)


async def update_vehicle(school_id: str, vehicle_id: str, payload: VehicleUpdate, actor: UserMeOut) -> VehicleOut:
    if not ObjectId.is_valid(vehicle_id):
        raise BadRequestException("Invalid vehicle ID")
    db = get_database()
    sid = ObjectId(school_id)
    v_oid = ObjectId(vehicle_id)
    existing = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Vehicle not found")

    now = datetime.now(timezone.utc)
    updates: dict = {"updated_at": now}
    if payload.registration_number is not None:
        updates["registration_number"] = payload.registration_number.strip().upper()
    if payload.vehicle_type is not None:
        updates["vehicle_type"] = payload.vehicle_type.strip().upper()
    if payload.capacity is not None:
        allocated_count = await db.student_transport_allocations.count_documents(
            {"school_id": sid, "vehicle_id": v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
        )
        if payload.capacity < allocated_count:
            raise BadRequestException(
                f"Cannot reduce capacity to {payload.capacity}; {allocated_count} students are currently allocated"
            )
        updates["capacity"] = payload.capacity
    if payload.manufacturer is not None:
        updates["manufacturer"] = payload.manufacturer
    if payload.model is not None:
        updates["model"] = payload.model
    if payload.gps_tracking_source is not None:
        updates["gps_tracking_source"] = payload.gps_tracking_source.value
    if payload.operational_status is not None:
        updates["operational_status"] = payload.operational_status.value

    if payload.gps_device is not None and payload.gps_device.device_identifier:
        dev_id = payload.gps_device.device_identifier.strip()
        if existing.get("gps_device_id"):
            try:
                await db.gps_devices.update_one(
                    {"_id": existing["gps_device_id"]},
                    {
                        "$set": {
                            "manufacturer": payload.gps_device.manufacturer,
                            "model": payload.gps_device.model,
                            "device_identifier": dev_id,
                            "protocol": payload.gps_device.protocol or "GENERIC",
                            "updated_at": now,
                        }
                    },
                )
            except DuplicateKeyError:
                raise ConflictException(f"GPS device identifier '{dev_id}' is already in use")
        else:
            try:
                g_res = await db.gps_devices.insert_one(
                    {
                        "school_id": sid,
                        "vehicle_id": v_oid,
                        "manufacturer": payload.gps_device.manufacturer,
                        "model": payload.gps_device.model,
                        "device_identifier": dev_id,
                        "protocol": payload.gps_device.protocol or "GENERIC",
                        "status": "CONFIGURED",
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                updates["gps_device_id"] = g_res.inserted_id
            except DuplicateKeyError:
                raise ConflictException(f"GPS device identifier '{dev_id}' is already in use")

    try:
        await db.vehicles.update_one({"_id": v_oid, "school_id": sid}, {"$set": updates})
    except DuplicateKeyError:
        raise ConflictException("Another vehicle with this registration number already exists")

    await record_audit_log(
        action="VEHICLE_UPDATED",
        entity_type="vehicle",
        entity_id=vehicle_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(updates.keys())},
    )
    updated = await db.vehicles.find_one({"_id": v_oid})
    return await _hydrate_vehicle(db, updated)


async def assign_driver_to_vehicle(
    school_id: str, vehicle_id: str, driver_id: Optional[str], actor: UserMeOut
) -> VehicleOut:
    if not ObjectId.is_valid(vehicle_id):
        raise BadRequestException("Invalid vehicle ID")
    db = get_database()
    sid = ObjectId(school_id)
    v_oid = ObjectId(vehicle_id)
    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle:
        raise NotFoundException("Vehicle not found")

    if vehicle.get("operational_status") != OperationalStatus.ACTIVE.value and driver_id is not None:
        raise BadRequestException("Cannot assign a driver to an inactive or maintenance vehicle")

    now = datetime.now(timezone.utc)
    if vehicle.get("assigned_driver_id"):
        await db.drivers.update_one(
            {"_id": vehicle["assigned_driver_id"], "school_id": sid, "assigned_vehicle_id": v_oid},
            {
                "$set": {
                    "assigned_vehicle_id": None,
                    "availability_status": DriverAvailabilityStatus.AVAILABLE.value,
                    "updated_at": now,
                }
            },
        )

    if driver_id is None:
        await db.vehicles.update_one({"_id": v_oid}, {"$set": {"assigned_driver_id": None, "updated_at": now}})
    else:
        if not ObjectId.is_valid(driver_id):
            raise BadRequestException("Invalid driver ID")
        d_oid = ObjectId(driver_id)
        driver = await db.drivers.find_one({"_id": d_oid, "school_id": sid})
        if not driver:
            raise NotFoundException("Driver not found")
        if driver.get("account_status") != AccountStatus.ACTIVE.value:
            raise BadRequestException("Cannot assign an inactive driver")

        school = await db.schools.find_one({"_id": sid}, {"configuration": 1})
        allow_multi = bool((school or {}).get("configuration", {}).get("allow_driver_multiple_vehicles", False))
        if not allow_multi and driver.get("assigned_vehicle_id") and driver["assigned_vehicle_id"] != v_oid:
            raise ConflictException("Driver is already assigned to another vehicle")

        await db.vehicles.update_one({"_id": v_oid}, {"$set": {"assigned_driver_id": d_oid, "updated_at": now}})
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
        action="VEHICLE_DRIVER_ASSIGNMENT_CHANGED",
        entity_type="vehicle",
        entity_id=vehicle_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"driver_id": driver_id},
    )
    updated = await db.vehicles.find_one({"_id": v_oid})
    return await _hydrate_vehicle(db, updated)

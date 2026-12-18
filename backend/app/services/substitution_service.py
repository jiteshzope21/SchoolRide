from datetime import datetime, timezone
from typing import List, Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import (
    AccountStatus,
    AllocationStatus,
    DriverAvailabilityStatus,
    OperationalStatus,
    TripStatus,
)
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log
from app.services.trip_service import record_trip_event


async def create_vehicle_substitution(
    school_id: str,
    original_vehicle_id: str,
    substitute_vehicle_id: str,
    start_date: str,
    end_date: str,
    reason: str,
    actor: UserMeOut,
) -> dict:
    if not ObjectId.is_valid(original_vehicle_id) or not ObjectId.is_valid(substitute_vehicle_id):
        raise BadRequestException("Invalid vehicle ID")
    if original_vehicle_id == substitute_vehicle_id:
        raise BadRequestException("Substitute vehicle must be different from original vehicle")
    if end_date < start_date:
        raise BadRequestException("end_date must be on or after start_date")

    db = get_database()
    sid = ObjectId(school_id)
    orig_oid = ObjectId(original_vehicle_id)
    sub_oid = ObjectId(substitute_vehicle_id)

    orig_v = await db.vehicles.find_one({"_id": orig_oid, "school_id": sid})
    sub_v = await db.vehicles.find_one({"_id": sub_oid, "school_id": sid})
    if not orig_v or not sub_v:
        raise NotFoundException("Vehicle not found in this school")
    if sub_v.get("operational_status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Substitute vehicle must be ACTIVE and not under maintenance")

    occ = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "vehicle_id": orig_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if occ > int(sub_v.get("capacity", 0)):
        raise ConflictException(
            f"Substitute vehicle capacity ({sub_v.get('capacity')}) is less than allocated students ({occ})"
        )

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "original_vehicle_id": orig_oid,
        "substitute_vehicle_id": sub_oid,
        "start_date": start_date,
        "end_date": end_date,
        "reason": reason.strip(),
        "active": True,
        "created_by": ObjectId(actor.id),
        "created_at": now,
        "updated_at": now,
    }
    res = await db.vehicle_substitutions.insert_one(doc)

    # Also update any already-generated SCHEDULED/READY trips in that date range
    await db.trips.update_many(
        {
            "school_id": sid,
            "vehicle_id": orig_oid,
            "scheduled_date": {"$gte": start_date, "$lte": end_date},
            "status": {"$in": [TripStatus.SCHEDULED.value, TripStatus.READY.value]},
        },
        {"$set": {"vehicle_id": sub_oid, "substituted_from_vehicle_id": orig_oid, "updated_at": now}},
    )

    await record_audit_log(
        action="VEHICLE_SUBSTITUTION_CREATED",
        entity_type="vehicle_substitution",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={
            "original_vehicle_id": original_vehicle_id,
            "substitute_vehicle_id": substitute_vehicle_id,
            "start_date": start_date,
            "end_date": end_date,
            "reason": doc["reason"],
        },
    )
    return {
        "id": str(res.inserted_id),
        "original_vehicle_id": original_vehicle_id,
        "original_registration": orig_v.get("registration_number"),
        "substitute_vehicle_id": substitute_vehicle_id,
        "substitute_registration": sub_v.get("registration_number"),
        "start_date": start_date,
        "end_date": end_date,
        "reason": doc["reason"],
        "active": True,
    }


async def list_vehicle_substitutions(school_id: str) -> List[dict]:
    db = get_database()
    sid = ObjectId(school_id)
    docs = await db.vehicle_substitutions.find({"school_id": sid, "active": True}).sort("created_at", -1).to_list(100)
    veh_map = {}
    async for v in db.vehicles.find({"school_id": sid}, {"registration_number": 1}):
        veh_map[v["_id"]] = v.get("registration_number")
    return [
        {
            "id": str(d["_id"]),
            "original_vehicle_id": str(d["original_vehicle_id"]),
            "original_registration": veh_map.get(d["original_vehicle_id"]),
            "substitute_vehicle_id": str(d["substitute_vehicle_id"]),
            "substitute_registration": veh_map.get(d["substitute_vehicle_id"]),
            "start_date": d["start_date"],
            "end_date": d["end_date"],
            "reason": d.get("reason", ""),
            "active": bool(d.get("active", True)),
        }
        for d in docs
    ]


async def deactivate_vehicle_substitution(school_id: str, sub_id: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(sub_id):
        raise BadRequestException("Invalid substitution ID")
    db = get_database()
    res = await db.vehicle_substitutions.update_one(
        {"_id": ObjectId(sub_id), "school_id": ObjectId(school_id)},
        {"$set": {"active": False, "updated_at": datetime.now(timezone.utc)}},
    )
    if res.matched_count == 0:
        raise NotFoundException("Vehicle substitution not found")


async def reassign_trip_driver(
    school_id: str, trip_id: str, driver_id: str, reason: Optional[str], actor: UserMeOut
) -> dict:
    if not ObjectId.is_valid(trip_id) or not ObjectId.is_valid(driver_id):
        raise BadRequestException("Invalid trip_id or driver_id")
    db = get_database()
    sid = ObjectId(school_id)
    t_oid = ObjectId(trip_id)
    d_oid = ObjectId(driver_id)

    trip = await db.trips.find_one({"_id": t_oid, "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    if trip["status"] not in (TripStatus.SCHEDULED.value, TripStatus.READY.value, TripStatus.PAUSED.value):
        raise ConflictException("Driver can only be reassigned on SCHEDULED, READY, or PAUSED trips")

    drv = await db.drivers.find_one({"_id": d_oid, "school_id": sid})
    if not drv or drv.get("account_status") != AccountStatus.ACTIVE.value:
        raise BadRequestException("Replacement driver is not active in this school")
    if drv.get("availability_status") in (DriverAvailabilityStatus.ON_LEAVE.value, DriverAvailabilityStatus.INACTIVE.value):
        raise BadRequestException("Replacement driver is currently marked ON_LEAVE or INACTIVE")

    today_str = datetime.now(timezone.utc).date().isoformat()
    if drv.get("license_expiry") and str(drv["license_expiry"])[:10] < today_str:
        raise BadRequestException("Replacement driver license is expired")

    now = datetime.now(timezone.utc)
    await db.trips.update_one(
        {"_id": t_oid},
        {"$set": {"driver_id": d_oid, "updated_at": now}},
    )
    await record_trip_event(
        db, sid, t_oid, "TRIP_DRIVER_REASSIGNED", actor, {"driver_id": driver_id, "reason": reason}
    )
    await record_audit_log(
        action="TRIP_DRIVER_REASSIGNED",
        entity_type="trip",
        entity_id=trip_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"driver_id": driver_id, "reason": reason},
    )
    return {"trip_id": trip_id, "driver_id": driver_id, "driver_name": drv.get("full_name")}

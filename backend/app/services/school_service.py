from datetime import datetime, timezone
from bson import ObjectId
from app.core.exceptions import NotFoundException
from app.database.mongodb import get_database
from app.integrations.cache.redis_client import cache_service
from app.models.enums import AccountStatus, AllocationStatus, OperationalStatus
from app.schemas.auth import UserMeOut
from app.schemas.school import DashboardStatsOut, SchoolConfig, SchoolOut, SchoolUpdate
from app.services.audit_service import record_audit_log


def _to_school_out(doc: dict) -> SchoolOut:
    coords = doc.get("location", {}).get("coordinates", [77.2090, 28.6139])
    return SchoolOut(
        id=str(doc["_id"]),
        name=doc["name"],
        address=doc["address"],
        contact_number=doc["contact_number"],
        transport_contact=doc["transport_contact"],
        location={"lat": coords[1], "lng": coords[0]},
        academic_year=doc.get("academic_year", "2026-2027"),
        configuration=SchoolConfig(**(doc.get("configuration") or {})),
    )


async def get_school(school_id: str) -> SchoolOut:
    db = get_database()
    doc = await db.schools.find_one({"_id": ObjectId(school_id)})
    if not doc:
        raise NotFoundException("School not found")
    return _to_school_out(doc)


async def update_school(school_id: str, payload: SchoolUpdate, actor: UserMeOut) -> SchoolOut:
    db = get_database()
    sid = ObjectId(school_id)
    doc = await db.schools.find_one({"_id": sid})
    if not doc:
        raise NotFoundException("School not found")

    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.address is not None:
        updates["address"] = payload.address.strip()
    if payload.contact_number is not None:
        updates["contact_number"] = payload.contact_number.strip()
    if payload.transport_contact is not None:
        updates["transport_contact"] = payload.transport_contact.strip()
    if payload.academic_year is not None:
        updates["academic_year"] = payload.academic_year.strip()
    if payload.location is not None:
        updates["location"] = {"type": "Point", "coordinates": [payload.location.lng, payload.location.lat]}
    if payload.configuration is not None:
        updates["configuration"] = payload.configuration.model_dump()

    await db.schools.update_one({"_id": sid}, {"$set": updates})
    await cache_service.delete(f"school:{school_id}:dashboard_stats")
    await record_audit_log(
        action="SCHOOL_SETTINGS_UPDATED",
        entity_type="school",
        entity_id=school_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(updates.keys())},
    )
    updated = await db.schools.find_one({"_id": sid})
    return _to_school_out(updated)


async def get_dashboard_stats(school_id: str) -> DashboardStatsOut:
    db = get_database()
    sid = ObjectId(school_id)

    total_students = await db.students.count_documents({"school_id": sid, "account_status": AccountStatus.ACTIVE.value})
    total_parents = await db.parents.count_documents({"school_id": sid, "account_status": AccountStatus.ACTIVE.value})
    total_drivers = await db.drivers.count_documents({"school_id": sid, "account_status": AccountStatus.ACTIVE.value})
    total_vehicles = await db.vehicles.count_documents({"school_id": sid})
    active_vehicles = await db.vehicles.count_documents(
        {"school_id": sid, "operational_status": OperationalStatus.ACTIVE.value}
    )
    vehicles_unassigned = await db.vehicles.count_documents(
        {
            "school_id": sid,
            "operational_status": OperationalStatus.ACTIVE.value,
            "assigned_driver_id": None,
        }
    )
    drivers_unassigned = await db.drivers.count_documents(
        {
            "school_id": sid,
            "account_status": AccountStatus.ACTIVE.value,
            "assigned_vehicle_id": None,
        }
    )
    total_routes = await db.routes.count_documents({"school_id": sid, "status": OperationalStatus.ACTIVE.value})
    students_allocated = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    students_unallocated = max(0, total_students - students_allocated)

    return DashboardStatsOut(
        total_students=total_students,
        total_parents=total_parents,
        total_drivers=total_drivers,
        total_vehicles=total_vehicles,
        active_vehicles=active_vehicles,
        available_vehicles=vehicles_unassigned,
        total_routes=total_routes,
        students_allocated=students_allocated,
        students_unallocated=students_unallocated,
        drivers_unassigned=drivers_unassigned,
        vehicles_unassigned=vehicles_unassigned,
    )

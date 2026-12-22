from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo
from bson import ObjectId
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from app.dependencies.auth import require_roles
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, DriverAvailabilityStatus, OperationalStatus, TripStatus, UserRole
from app.schemas.auth import UserMeOut
from app.services import trip_generation_service, trip_service

router = APIRouter(prefix="/dispatch", tags=["Dispatch Centre"])


class DispatchGenerateRequest(BaseModel):
    date: str
    force: bool = False
    allow_override: bool = False
    override_reason: Optional[str] = None


@router.get("/overview")
async def get_dispatch_overview(
    target_date: Optional[str] = Query(default=None),
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    db = get_database()
    sid = ObjectId(actor.school_id)

    if not target_date:
        school = await db.schools.find_one({"_id": sid}, {"configuration": 1})
        tz_name = ((school or {}).get("configuration") or {}).get("timezone") or "UTC"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
        target_date = datetime.now(tz).date().isoformat()

    preview = await trip_generation_service.preview_trips_for_date(actor.school_id, target_date, force=False)
    trips_page = await trip_service.list_trips(actor.school_id, actor, scheduled_date=target_date, page=1, page_size=200)
    trips = trips_page.items

    used_vehicle_ids = {t.vehicle_id for t in trips}
    used_driver_ids = {t.driver_id for t in trips if t.driver_id}

    vehicles = await db.vehicles.find({"school_id": sid, "operational_status": OperationalStatus.ACTIVE.value}).to_list(200)
    drivers = await db.drivers.find(
        {
            "school_id": sid,
            "account_status": AccountStatus.ACTIVE.value,
            "availability_status": {"$nin": [DriverAvailabilityStatus.ON_LEAVE.value, DriverAvailabilityStatus.INACTIVE.value]},
        }
    ).to_list(200)

    unassigned_vehicles = [
        {"id": str(v["_id"]), "registration_number": v.get("registration_number"), "capacity": v.get("capacity", 0)}
        for v in vehicles
        if str(v["_id"]) not in used_vehicle_ids
    ]
    unassigned_drivers = [
        {"id": str(d["_id"]), "full_name": d.get("full_name"), "license_expiry": d.get("license_expiry")}
        for d in drivers
        if str(d["_id"]) not in used_driver_ids
    ]

    last_run = await db.scheduler_runs.find_one({}, sort=[("finished_at", -1)])

    return {
        "date": target_date,
        "is_working_day": preview["is_working_day"],
        "day_reason": preview["day_reason"],
        "summary": {
            "total_trips": len(trips),
            "scheduled": sum(1 for t in trips if t.status == TripStatus.SCHEDULED),
            "ready": sum(1 for t in trips if t.status == TripStatus.READY),
            "in_progress": sum(1 for t in trips if t.status in (TripStatus.IN_PROGRESS, TripStatus.PAUSED)),
            "completed": sum(1 for t in trips if t.status == TripStatus.COMPLETED),
            "blocked_or_cancelled": sum(1 for t in trips if t.status in (TripStatus.CANCELLED, TripStatus.INTERRUPTED)),
            "conflicts_count": len(preview["exceptions"]),
        },
        "trips": [t.model_dump(mode="json") for t in trips],
        "proposed_trips": preview["proposed_trips"],
        "conflicts": preview["exceptions"],
        "unassigned_vehicles": unassigned_vehicles,
        "unassigned_drivers": unassigned_drivers,
        "last_scheduler_run": {
            "finished_at": last_run["finished_at"].isoformat() if last_run and last_run.get("finished_at") else None,
            "trips_created": last_run.get("trips_created", 0) if last_run else 0,
        },
    }


@router.post("/generate")
async def generate_dispatch_trips(
    payload: DispatchGenerateRequest,
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await trip_generation_service.generate_trips_from_assignments(
        actor.school_id,
        payload.date,
        actor,
        force=payload.force,
        allow_override=payload.allow_override,
        override_reason=payload.override_reason,
    )

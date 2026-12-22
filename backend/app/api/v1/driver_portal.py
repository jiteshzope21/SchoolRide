from typing import Optional
from bson import ObjectId
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.dependencies.auth import require_driver
from app.models.enums import NotificationType
from app.schemas.auth import UserMeOut
from app.services import portal_service
from app.services.audit_service import record_audit_log
from app.services.notification_service import dispatch_background_notification, notify_school_admins
from app.services.trip_service import record_trip_event

router = APIRouter(prefix="/driver", tags=["Driver Portal"])


class DriverIssueReport(BaseModel):
    trip_id: str
    issue_type: str = Field(..., min_length=2, max_length=40)  # DELAY | BREAKDOWN | STOP_ISSUE | TRAFFIC
    description: str = Field(..., min_length=3, max_length=1000)
    stop_id: Optional[str] = None


@router.get("/dashboard")
async def driver_dashboard(current_user: UserMeOut = Depends(require_driver)):
    return await portal_service.get_driver_dashboard_data(current_user)


@router.get("/my-vehicle")
async def driver_vehicle(current_user: UserMeOut = Depends(require_driver)):
    data = await portal_service.get_driver_dashboard_data(current_user)
    return {"assigned_vehicle": data["assigned_vehicle"], "assigned_student_count": data["assigned_student_count"]}


@router.get("/my-students")
async def driver_students(current_user: UserMeOut = Depends(require_driver)):
    return {"items": await portal_service.get_driver_students(current_user)}


@router.get("/my-routes")
async def driver_routes(current_user: UserMeOut = Depends(require_driver)):
    data = await portal_service.get_driver_dashboard_data(current_user)
    return {"items": data["assigned_routes"]}


@router.post("/report-issue")
async def driver_report_issue(
    payload: DriverIssueReport,
    current_user: UserMeOut = Depends(require_driver),
):
    if not ObjectId.is_valid(payload.trip_id):
        raise BadRequestException("Invalid trip_id")
    db = get_database()
    sid = ObjectId(current_user.school_id)
    driver = await db.drivers.find_one({"user_id": ObjectId(current_user.id), "school_id": sid})
    if not driver:
        raise ForbiddenException("Driver profile not found")
    trip = await db.trips.find_one({"_id": ObjectId(payload.trip_id), "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    if trip.get("driver_id") != driver["_id"]:
        raise ForbiddenException("You are not assigned to this trip")

    issue_type = payload.issue_type.strip().upper()
    await record_trip_event(
        db,
        sid,
        trip["_id"],
        f"DRIVER_ISSUE_{issue_type}",
        current_user,
        {"description": payload.description.strip(), "stop_id": payload.stop_id},
    )
    await record_audit_log(
        action="DRIVER_ISSUE_REPORTED",
        entity_type="trip",
        entity_id=payload.trip_id,
        actor_id=current_user.id,
        actor_role=current_user.role.value,
        school_id=current_user.school_id,
        metadata={"issue_type": issue_type, "stop_id": payload.stop_id},
    )
    dispatch_background_notification(
        notify_school_admins(
            db,
            sid,
            NotificationType.BUS_DELAYED,
            f"Driver Reported {issue_type}",
            f"{driver.get('full_name', 'Driver')}: {payload.description.strip()}",
            trip_id=trip["_id"],
        )
    )
    return {"reported": True, "trip_id": payload.trip_id, "issue_type": issue_type}

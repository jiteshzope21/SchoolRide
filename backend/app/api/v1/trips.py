from typing import List, Optional
from fastapi import APIRouter, Body, Depends, Query
from app.dependencies.auth import require_roles, require_school_admin
from app.models.enums import TripStatus, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.operations import (
    GenerateTripsRequest,
    PreTripChecklistRequest,
    RecurringScheduleCreate,
    RecurringScheduleOut,
)
from app.schemas.trip import TripCancelRequest, TripCreate, TripEventOut, TripOut
from app.services import operations_service, substitution_service, trip_generation_service, trip_service

router = APIRouter(prefix="/trips", tags=["Trips"])


@router.get("", response_model=PaginatedResponse[TripOut])
async def list_trips(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    scheduled_date: Optional[str] = None,
    status: Optional[str] = None,
    trip_type: Optional[str] = None,
    vehicle_id: Optional[str] = None,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.list_trips(
        school_id=current_user.school_id,
        actor=current_user,
        page=page,
        page_size=page_size,
        scheduled_date=scheduled_date,
        status=status,
        trip_type=trip_type,
        vehicle_id=vehicle_id,
    )


@router.post("", response_model=TripOut, status_code=201)
async def create_trip(payload: TripCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await trip_service.create_trip(current_user.school_id, payload, current_user)


@router.get("/schedules", response_model=List[RecurringScheduleOut])
async def list_recurring_schedules(current_user: UserMeOut = Depends(require_school_admin)):
    return await operations_service.list_recurring_schedules(current_user.school_id)


@router.post("/schedules", response_model=RecurringScheduleOut, status_code=201)
async def create_recurring_schedule(
    payload: RecurringScheduleCreate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await operations_service.create_recurring_schedule(current_user.school_id, payload, current_user)


@router.delete("/schedules/{schedule_id}", response_model=MessageResponse)
async def delete_recurring_schedule(schedule_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    await operations_service.deactivate_recurring_schedule(current_user.school_id, schedule_id, current_user)
    return MessageResponse(message="Recurring schedule deactivated")


@router.post("/schedules/generate")
async def generate_recurring_trips(
    payload: GenerateTripsRequest = GenerateTripsRequest(),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await operations_service.generate_trips_from_schedules(current_user.school_id, payload, current_user)


@router.post("/generate/preview")
async def preview_assignment_trips(
    payload: dict = Body(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await trip_generation_service.preview_trips_for_date(
        current_user.school_id,
        payload["date"],
        force=bool(payload.get("force", False)),
    )


@router.post("/generate/confirm")
async def confirm_assignment_trips(
    payload: dict = Body(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await trip_generation_service.generate_trips_from_assignments(
        current_user.school_id,
        payload["date"],
        current_user,
        force=bool(payload.get("force", False)),
    )


@router.post("/{trip_id}/assign-driver")
async def reassign_trip_driver(
    trip_id: str,
    payload: dict = Body(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await substitution_service.reassign_trip_driver(
        current_user.school_id, trip_id, payload["driver_id"], payload.get("reason"), current_user
    )


@router.get("/{trip_id}/readiness")
async def get_trip_readiness(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await operations_service.get_trip_readiness(trip_id, current_user)


@router.post("/{trip_id}/checklist")
async def submit_pre_trip_checklist(
    trip_id: str,
    payload: PreTripChecklistRequest,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await operations_service.submit_pre_trip_checklist(trip_id, payload, current_user)


@router.get("/{trip_id}", response_model=TripOut)
async def get_trip(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.get_trip(trip_id, current_user)


@router.post("/{trip_id}/start", response_model=TripOut)
async def start_trip(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.start_trip(trip_id, current_user)


@router.post("/{trip_id}/pause", response_model=TripOut)
async def pause_trip(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.transition_trip(trip_id, TripStatus.PAUSED, current_user)


@router.post("/{trip_id}/resume", response_model=TripOut)
async def resume_trip(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.transition_trip(trip_id, TripStatus.IN_PROGRESS, current_user)


@router.post("/{trip_id}/complete", response_model=TripOut)
async def complete_trip(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.transition_trip(trip_id, TripStatus.COMPLETED, current_user)


@router.post("/{trip_id}/cancel", response_model=TripOut)
async def cancel_trip(
    trip_id: str,
    payload: TripCancelRequest = TripCancelRequest(),
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.transition_trip(trip_id, TripStatus.CANCELLED, current_user, reason=payload.reason)


@router.get("/{trip_id}/events", response_model=list[TripEventOut])
async def get_trip_events(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await trip_service.list_trip_events(trip_id, current_user)

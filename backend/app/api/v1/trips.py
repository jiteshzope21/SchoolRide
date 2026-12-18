from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_roles, require_school_admin
from app.models.enums import TripStatus, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.trip import TripCancelRequest, TripCreate, TripEventOut, TripOut
from app.services import trip_service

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

from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_school_admin
from app.schemas.auth import ResetPasswordRequest, UserMeOut
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.driver import AssignVehicleRequest, DriverCreate, DriverOut, DriverUpdate
from app.services import driver_service

router = APIRouter(prefix="/drivers", tags=["Drivers"])


@router.get("", response_model=PaginatedResponse[DriverOut])
async def list_drivers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    account_status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await driver_service.list_drivers(
        current_user.school_id, page=page, page_size=page_size, search=search, account_status=account_status
    )


@router.post("", response_model=DriverOut, status_code=201)
async def create_driver(payload: DriverCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await driver_service.create_driver(current_user.school_id, payload, current_user)


@router.get("/{driver_id}", response_model=DriverOut)
async def get_driver(driver_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await driver_service.get_driver(current_user.school_id, driver_id)


@router.put("/{driver_id}", response_model=DriverOut)
async def update_driver(
    driver_id: str,
    payload: DriverUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await driver_service.update_driver(current_user.school_id, driver_id, payload, current_user)


@router.post("/{driver_id}/assign-vehicle", response_model=DriverOut)
async def assign_vehicle(
    driver_id: str,
    payload: AssignVehicleRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await driver_service.assign_vehicle_to_driver(
        current_user.school_id, driver_id, payload.vehicle_id, current_user
    )


@router.post("/{driver_id}/reset-password", response_model=MessageResponse)
async def reset_password(
    driver_id: str,
    payload: ResetPasswordRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    await driver_service.reset_driver_password(current_user.school_id, driver_id, payload.new_password, current_user)
    return MessageResponse(message="Driver password reset successfully")

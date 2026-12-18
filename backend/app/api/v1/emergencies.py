from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_driver, require_parent, require_roles, require_school_admin
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.emergency import (
    DriverSOSRequest,
    EmergencyEventOut,
    EmergencyUpdateRequest,
    ParentConcernRequest,
)
from app.services import emergency_service

router = APIRouter(prefix="/emergencies", tags=["Emergency & SOS"])


@router.post("/sos", response_model=EmergencyEventOut, status_code=201)
async def raise_sos(payload: DriverSOSRequest, current_user: UserMeOut = Depends(require_driver)):
    return await emergency_service.raise_driver_sos(payload, current_user)


@router.post("/concern", response_model=EmergencyEventOut, status_code=201)
async def submit_concern(payload: ParentConcernRequest, current_user: UserMeOut = Depends(require_parent)):
    return await emergency_service.submit_parent_concern(payload, current_user)


@router.get("", response_model=PaginatedResponse[EmergencyEventOut])
async def list_emergencies(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER, UserRole.PARENT)),
):
    return await emergency_service.list_emergencies(current_user, page=page, page_size=page_size, status=status)


@router.get("/responders/list")
async def list_responders(current_user: UserMeOut = Depends(require_school_admin)):
    return await emergency_service.list_school_responders(current_user.school_id)


@router.get("/{emergency_id}", response_model=EmergencyEventOut)
async def get_emergency_detail(
    emergency_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER, UserRole.PARENT)),
):
    return await emergency_service.get_emergency_detail(emergency_id, current_user)


@router.put("/{emergency_id}", response_model=EmergencyEventOut)
async def update_emergency(
    emergency_id: str,
    payload: EmergencyUpdateRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await emergency_service.update_emergency(emergency_id, payload, current_user)

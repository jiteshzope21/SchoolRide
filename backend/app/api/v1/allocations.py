from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_school_admin
from app.schemas.allocation import AllocationCreate, AllocationOut, AllocationUpdate, BulkAllocationCreate
from app.schemas.auth import UserMeOut
from app.schemas.common import MessageResponse, PaginatedResponse
from app.services import allocation_service

router = APIRouter(prefix="/allocations", tags=["Student Transport Allocations"])


@router.get("", response_model=PaginatedResponse[AllocationOut])
async def list_allocations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    vehicle_id: Optional[str] = None,
    status: Optional[str] = "ACTIVE",
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await allocation_service.list_allocations(
        current_user.school_id, page=page, page_size=page_size, vehicle_id=vehicle_id, status=status
    )


@router.post("", response_model=AllocationOut, status_code=201)
async def create_allocation(payload: AllocationCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await allocation_service.create_allocation(current_user.school_id, payload, current_user)


@router.post("/bulk", response_model=List[AllocationOut], status_code=201)
async def bulk_create_allocations(
    payload: BulkAllocationCreate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await allocation_service.bulk_create_allocations(current_user.school_id, payload, current_user)


@router.put("/{allocation_id}", response_model=AllocationOut)
async def update_allocation(
    allocation_id: str,
    payload: AllocationUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await allocation_service.update_allocation(current_user.school_id, allocation_id, payload, current_user)


@router.delete("/{allocation_id}", response_model=MessageResponse)
async def deactivate_allocation(allocation_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    await allocation_service.deactivate_allocation(current_user.school_id, allocation_id, current_user)
    return MessageResponse(message="Allocation deactivated successfully")

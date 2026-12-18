from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_school_admin
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.vehicle import AssignDriverRequest, VehicleCreate, VehicleOut, VehicleUpdate
from app.services import vehicle_service

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])


@router.get("", response_model=PaginatedResponse[VehicleOut])
async def list_vehicles(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    operational_status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await vehicle_service.list_vehicles(
        current_user.school_id,
        page=page,
        page_size=page_size,
        search=search,
        operational_status=operational_status,
    )


@router.post("", response_model=VehicleOut, status_code=201)
async def create_vehicle(payload: VehicleCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await vehicle_service.create_vehicle(current_user.school_id, payload, current_user)


@router.get("/{vehicle_id}", response_model=VehicleOut)
async def get_vehicle(vehicle_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await vehicle_service.get_vehicle(current_user.school_id, vehicle_id)


@router.put("/{vehicle_id}", response_model=VehicleOut)
async def update_vehicle(
    vehicle_id: str,
    payload: VehicleUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await vehicle_service.update_vehicle(current_user.school_id, vehicle_id, payload, current_user)


@router.post("/{vehicle_id}/assign-driver", response_model=VehicleOut)
async def assign_driver(
    vehicle_id: str,
    payload: AssignDriverRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await vehicle_service.assign_driver_to_vehicle(
        current_user.school_id, vehicle_id, payload.driver_id, current_user
    )

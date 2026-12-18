from typing import Optional
from fastapi import APIRouter, Depends, Header, Query, Request
from app.core.exceptions import ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.dependencies.auth import require_roles, require_school_admin
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.schemas.gps import (
    GPSDeviceOut,
    GPSDeviceRegisterRequest,
    HardwareGPSPayloadIn,
    LiveVehicleLocationOut,
    NormalizedGPSEventIn,
)
from app.services import gps_service
from bson import ObjectId

router = APIRouter(prefix="/gps", tags=["GPS Tracking"])


@router.post("/ingest", response_model=LiveVehicleLocationOut)
async def ingest_gps(
    payload: NormalizedGPSEventIn,
    request: Request,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    client_ip = request.client.host if request.client else "unknown"
    return await gps_service.ingest_authenticated_gps(payload, current_user, client_ip)


@router.post("/hardware/ingest", response_model=LiveVehicleLocationOut)
async def ingest_hardware_gps(
    payload: HardwareGPSPayloadIn,
    request: Request,
    x_device_key: Optional[str] = Header(default=None, alias="X-Device-Key"),
):
    client_ip = request.client.host if request.client else "unknown"
    return await gps_service.ingest_hardware_gps(payload, x_device_key, client_ip)


@router.get("/vehicles/{vehicle_id}/latest", response_model=Optional[LiveVehicleLocationOut])
async def get_latest_location(
    vehicle_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    if current_user.role == UserRole.DRIVER:
        db = get_database()
        drv = await db.drivers.find_one(
            {"user_id": ObjectId(current_user.id), "school_id": ObjectId(current_user.school_id)}
        )
        if not drv or str(drv.get("assigned_vehicle_id")) != vehicle_id:
            raise ForbiddenException("Drivers can only view their own assigned vehicle location")
    return await gps_service.get_latest_vehicle_location(current_user.school_id, vehicle_id)


@router.get("/devices", response_model=list[GPSDeviceOut])
async def list_devices(current_user: UserMeOut = Depends(require_school_admin)):
    return await gps_service.list_gps_devices(current_user.school_id)


@router.post("/devices", response_model=GPSDeviceOut, status_code=201)
async def register_device(
    payload: GPSDeviceRegisterRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await gps_service.register_gps_device(current_user.school_id, payload, current_user)


@router.patch("/devices/{device_id}/status", response_model=GPSDeviceOut)
async def update_device_status(
    device_id: str,
    status: str = Query(..., pattern="^(ACTIVE|INACTIVE)$"),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await gps_service.set_gps_device_status(current_user.school_id, device_id, status, current_user)

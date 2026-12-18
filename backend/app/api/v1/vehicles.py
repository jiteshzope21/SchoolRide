from typing import List, Optional
from fastapi import APIRouter, Body, Depends, Query
from app.dependencies.auth import require_school_admin
from app.schemas.auth import UserMeOut
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.operations import VehicleDocumentCreate, VehicleDocumentOut
from app.schemas.vehicle import AssignDriverRequest, VehicleCreate, VehicleOut, VehicleUpdate
from app.services import operations_service, substitution_service, vehicle_service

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


@router.get("/compliance/alerts")
async def get_compliance_alerts(current_user: UserMeOut = Depends(require_school_admin)):
    return await operations_service.get_compliance_alerts(current_user.school_id)


@router.get("/documents/all", response_model=List[VehicleDocumentOut])
async def list_all_vehicle_documents(current_user: UserMeOut = Depends(require_school_admin)):
    return await operations_service.list_vehicle_documents(current_user.school_id)


@router.get("/substitutions")
async def list_vehicle_substitutions(current_user: UserMeOut = Depends(require_school_admin)):
    return await substitution_service.list_vehicle_substitutions(current_user.school_id)


@router.post("/substitutions", status_code=201)
async def create_vehicle_substitution(
    payload: dict = Body(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await substitution_service.create_vehicle_substitution(
        current_user.school_id,
        payload["original_vehicle_id"],
        payload["substitute_vehicle_id"],
        payload["start_date"],
        payload["end_date"],
        payload.get("reason", "Vehicle substitution"),
        current_user,
    )


@router.delete("/substitutions/{sub_id}", response_model=MessageResponse)
async def deactivate_vehicle_substitution(sub_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    await substitution_service.deactivate_vehicle_substitution(current_user.school_id, sub_id, current_user)
    return MessageResponse(message="Vehicle substitution deactivated")


@router.get("/{vehicle_id}/documents", response_model=List[VehicleDocumentOut])
async def list_vehicle_documents(vehicle_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await operations_service.list_vehicle_documents(current_user.school_id, vehicle_id)


@router.post("/{vehicle_id}/documents", response_model=VehicleDocumentOut, status_code=201)
async def add_vehicle_document(
    vehicle_id: str,
    payload: VehicleDocumentCreate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await operations_service.add_vehicle_document(current_user.school_id, vehicle_id, payload, current_user)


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

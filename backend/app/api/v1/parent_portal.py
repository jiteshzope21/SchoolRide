from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_parent
from app.schemas.auth import UserMeOut
from app.schemas.common import MessageResponse
from app.schemas.parent_self_service import (
    AuthorizedPickupCreate,
    AuthorizedPickupOut,
    ParentRequestCreate,
    ParentRequestOut,
    TransportIntentionOut,
    TransportIntentionUpsert,
)
from app.services import parent_self_service, portal_service

router = APIRouter(prefix="/parent", tags=["Parent Portal"])


@router.get("/dashboard")
async def parent_dashboard(current_user: UserMeOut = Depends(require_parent)):
    return await portal_service.get_parent_dashboard_data(current_user)


@router.get("/my-children")
async def parent_children(current_user: UserMeOut = Depends(require_parent)):
    data = await portal_service.get_parent_dashboard_data(current_user)
    return {"items": data["children"]}


@router.get("/children/{student_id}/transport")
async def parent_child_transport(student_id: str, current_user: UserMeOut = Depends(require_parent)):
    return await portal_service.get_parent_child_transport(current_user, student_id)


@router.get("/children/{student_id}/live-tracking")
async def parent_child_live_tracking(student_id: str, current_user: UserMeOut = Depends(require_parent)):
    return await portal_service.get_parent_child_transport(current_user, student_id)


@router.put("/children/{student_id}/intention", response_model=TransportIntentionOut)
async def set_child_transport_intention(
    student_id: str,
    payload: TransportIntentionUpsert,
    current_user: UserMeOut = Depends(require_parent),
):
    return await parent_self_service.set_transport_intention(current_user, student_id, payload)


@router.get("/children/{student_id}/calendar")
async def get_child_calendar(
    student_id: str,
    month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    current_user: UserMeOut = Depends(require_parent),
):
    return await parent_self_service.get_child_calendar(current_user, student_id, month)


@router.post("/requests", response_model=ParentRequestOut, status_code=201)
async def create_parent_request(
    payload: ParentRequestCreate,
    current_user: UserMeOut = Depends(require_parent),
):
    return await parent_self_service.create_parent_request(current_user, payload)


@router.get("/requests", response_model=List[ParentRequestOut])
async def list_parent_requests(current_user: UserMeOut = Depends(require_parent)):
    return await parent_self_service.list_parent_requests(current_user)


@router.post("/requests/{request_id}/cancel", response_model=ParentRequestOut)
async def cancel_parent_request(request_id: str, current_user: UserMeOut = Depends(require_parent)):
    return await parent_self_service.cancel_parent_request(current_user, request_id)


@router.post("/authorized-pickups", response_model=AuthorizedPickupOut, status_code=201)
async def create_authorized_pickup(
    payload: AuthorizedPickupCreate,
    current_user: UserMeOut = Depends(require_parent),
):
    return await parent_self_service.create_authorized_pickup(current_user, payload)


@router.get("/authorized-pickups", response_model=List[AuthorizedPickupOut])
async def list_authorized_pickups(current_user: UserMeOut = Depends(require_parent)):
    return await parent_self_service.list_authorized_pickups(current_user)


@router.delete("/authorized-pickups/{pickup_id}", response_model=MessageResponse)
async def delete_authorized_pickup(pickup_id: str, current_user: UserMeOut = Depends(require_parent)):
    await parent_self_service.delete_authorized_pickup(current_user, pickup_id)
    return MessageResponse(message="Authorized pickup removed")

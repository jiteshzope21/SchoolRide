from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_school_admin
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.route import (
    ReorderStopsRequest,
    RouteCreate,
    RouteOut,
    RouteStopCreate,
    RouteUpdate,
)
from app.services import route_service

router = APIRouter(prefix="/routes", tags=["Routes & Stops"])


@router.get("", response_model=PaginatedResponse[RouteOut])
async def list_routes(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    route_type: Optional[str] = None,
    status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await route_service.list_routes(
        current_user.school_id, page=page, page_size=page_size, route_type=route_type, status=status
    )


@router.post("", response_model=RouteOut, status_code=201)
async def create_route(payload: RouteCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await route_service.create_route(current_user.school_id, payload, current_user)


@router.get("/{route_id}", response_model=RouteOut)
async def get_route(route_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await route_service.get_route(current_user.school_id, route_id)


@router.put("/{route_id}", response_model=RouteOut)
async def update_route(
    route_id: str,
    payload: RouteUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await route_service.update_route(current_user.school_id, route_id, payload, current_user)


@router.post("/{route_id}/stops", response_model=RouteOut, status_code=201)
async def add_stop(
    route_id: str,
    payload: RouteStopCreate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await route_service.add_stop_to_route(current_user.school_id, route_id, payload, current_user)


@router.delete("/{route_id}/stops/{stop_id}", response_model=RouteOut)
async def remove_stop(
    route_id: str,
    stop_id: str,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await route_service.remove_stop_from_route(current_user.school_id, route_id, stop_id, current_user)


@router.put("/{route_id}/stops/reorder", response_model=RouteOut)
async def reorder_stops(
    route_id: str,
    payload: ReorderStopsRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await route_service.reorder_route_stops(current_user.school_id, route_id, payload, current_user)

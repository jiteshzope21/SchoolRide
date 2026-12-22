from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_roles
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.services.route_optimization_service import (
    ApplyOptimizationRequest,
    OptimizeRouteRequest,
    apply_route_optimization,
    generate_route_optimization,
    list_route_optimizations,
    reject_route_optimization,
)

router = APIRouter(prefix="/route-optimization", tags=["Route Optimization"])


@router.post("/generate")
async def generate_optimization(
    payload: OptimizeRouteRequest,
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await generate_route_optimization(actor.school_id, payload, actor)


@router.get("")
async def list_optimizations(
    route_id: Optional[str] = Query(default=None),
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await list_route_optimizations(actor.school_id, route_id=route_id)


@router.post("/{recommendation_id}/apply")
async def apply_optimization(
    recommendation_id: str,
    payload: ApplyOptimizationRequest = ApplyOptimizationRequest(),
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await apply_route_optimization(actor.school_id, recommendation_id, payload, actor)


@router.post("/{recommendation_id}/reject")
async def reject_optimization(
    recommendation_id: str,
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await reject_route_optimization(actor.school_id, recommendation_id, actor)

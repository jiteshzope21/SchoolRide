from fastapi import APIRouter, Depends
from app.dependencies.auth import require_roles
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.services.gps_health_service import get_school_gps_health_dashboard

router = APIRouter(prefix="/gps-health", tags=["GPS Health & Diagnostics"])


@router.get("")
async def get_gps_health(
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await get_school_gps_health_dashboard(actor.school_id)

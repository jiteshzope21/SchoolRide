from bson import ObjectId
from fastapi import APIRouter, Depends
from app.core.exceptions import BadRequestException, NotFoundException
from app.database.mongodb import get_database
from app.dependencies.auth import require_roles, require_school_admin
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.schemas.monitoring import LiveFleetVehicleOut, TripETAOut
from app.services import eta_service, gps_service, monitoring_service
from app.services.trip_service import _authorize_trip_access

router = APIRouter(prefix="/monitoring", tags=["Fleet Monitoring"])


@router.get("/live-fleet", response_model=list[LiveFleetVehicleOut])
async def get_live_fleet(current_user: UserMeOut = Depends(require_school_admin)):
    return await monitoring_service.get_live_fleet(current_user.school_id)


@router.get("/trips/{trip_id}/eta", response_model=TripETAOut)
async def get_trip_eta(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip_id")
    db = get_database()
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": ObjectId(current_user.school_id)})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, current_user)

    live_loc = await gps_service.get_latest_vehicle_location(current_user.school_id, str(trip["vehicle_id"]))
    return await eta_service.compute_trip_eta(db, trip, live_loc.model_dump() if live_loc else None)

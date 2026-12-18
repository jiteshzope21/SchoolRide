from bson import ObjectId
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from app.core.exceptions import BadRequestException, NotFoundException
from app.database.mongodb import get_database
from app.dependencies.auth import require_roles, require_school_admin
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import serialize_doc
from app.schemas.monitoring import GeofenceEventOut
from app.services.trip_service import _authorize_trip_access

router = APIRouter(prefix="/geofences", tags=["Geofences"])


class StopGeofenceUpdate(BaseModel):
    geofence_radius_meters: int = Field(..., ge=30, le=1000)


@router.get("/trips/{trip_id}/events", response_model=list[GeofenceEventOut])
async def get_trip_geofence_events(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    if not ObjectId.is_valid(trip_id):
        raise BadRequestException("Invalid trip_id")
    db = get_database()
    sid = ObjectId(current_user.school_id)
    trip = await db.trips.find_one({"_id": ObjectId(trip_id), "school_id": sid})
    if not trip:
        raise NotFoundException("Trip not found")
    await _authorize_trip_access(db, trip, current_user)

    docs = await db.geofence_events.find({"trip_id": trip["_id"], "school_id": sid}).sort("timestamp", -1).to_list(200)
    return [GeofenceEventOut(**serialize_doc(d)) for d in docs]


@router.put("/stops/{stop_id}")
async def update_stop_geofence(
    stop_id: str,
    payload: StopGeofenceUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    if not ObjectId.is_valid(stop_id):
        raise BadRequestException("Invalid stop_id")
    db = get_database()
    res = await db.route_stops.update_one(
        {"_id": ObjectId(stop_id), "school_id": ObjectId(current_user.school_id)},
        {"$set": {"geofence_radius_meters": payload.geofence_radius_meters}},
    )
    if res.matched_count == 0:
        raise NotFoundException("Route stop not found")
    return {"stop_id": stop_id, "geofence_radius_meters": payload.geofence_radius_meters}

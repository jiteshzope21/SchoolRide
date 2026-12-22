import math
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from app.core.config import get_settings
from app.models.enums import NotificationType, RouteDeviationStatus, SafetyEventType
from app.services.notification_service import dispatch_background_notification, notify_school_admins
from app.services.safety_service import _upsert_open_safety_event
from app.services.trip_service import record_trip_event


def _point_to_segment_meters(
    plat: float, plng: float, alat: float, alng: float, blat: float, blng: float
) -> float:
    """Equirectangular projection distance in meters from point P to segment AB."""
    lat_rad = math.radians(plat)
    meters_per_deg_lat = 111132.92
    meters_per_deg_lng = 111412.84 * math.cos(lat_rad)

    px, py = 0.0, 0.0
    ax, ay = (alng - plng) * meters_per_deg_lng, (alat - plat) * meters_per_deg_lat
    bx, by = (blng - plng) * meters_per_deg_lng, (blat - plat) * meters_per_deg_lat

    dx, dy = bx - ax, by - ay
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq == 0:
        return math.hypot(ax, ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len_sq))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(proj_x, proj_y)


def min_distance_to_polyline_meters(lat: float, lng: float, polyline: List[Tuple[float, float]]) -> float:
    if not polyline:
        return 0.0
    if len(polyline) == 1:
        return _point_to_segment_meters(lat, lng, polyline[0][0], polyline[0][1], polyline[0][0], polyline[0][1])
    min_d = float("inf")
    for i in range(len(polyline) - 1):
        d = _point_to_segment_meters(
            lat, lng, polyline[i][0], polyline[i][1], polyline[i + 1][0], polyline[i + 1][1]
        )
        if d < min_d:
            min_d = d
    return min_d


async def evaluate_route_deviation(
    db,
    trip: dict,
    lat: float,
    lng: float,
    accuracy: Optional[float],
) -> RouteDeviationStatus:
    settings = get_settings()
    current_status = RouteDeviationStatus(trip.get("deviation_status", RouteDeviationStatus.NORMAL.value))
    if accuracy is not None and accuracy > settings.GPS_MIN_ACCURACY_METERS:
        return current_status

    route = await db.routes.find_one({"_id": trip["route_id"], "school_id": trip["school_id"]})
    if not route:
        return current_status

    polyline = [tuple(p) for p in route.get("polyline_coordinates", [])]
    if len(polyline) < 2:
        return current_status

    dist_m = min_distance_to_polyline_meters(lat, lng, polyline)
    threshold = settings.ROUTE_DEVIATION_THRESHOLD_METERS
    required_consecutive = settings.ROUTE_DEVIATION_CONSECUTIVE_READINGS
    count = int(trip.get("deviation_consecutive_count", 0))
    now = datetime.now(timezone.utc)

    new_status = current_status
    if dist_m > threshold:
        count += 1
        if count >= required_consecutive:
            new_status = RouteDeviationStatus.DEVIATED
            if current_status != RouteDeviationStatus.DEVIATED:
                await record_trip_event(
                    db,
                    trip["school_id"],
                    trip["_id"],
                    "ROUTE_DEVIATION_STARTED",
                    None,
                    {"latitude": lat, "longitude": lng, "distance_meters": round(dist_m, 1)},
                )
                dispatch_background_notification(
                    notify_school_admins(
                        db, trip["school_id"], NotificationType.ROUTE_DEVIATION,
                        "Route Deviation Detected",
                        f"A vehicle on trip {str(trip['_id'])} deviated {round(dist_m)}m from its planned route.",
                        trip_id=trip["_id"], dedup_prefix=f"trip:{str(trip['_id'])}:deviation",
                    )
                )
                await _upsert_open_safety_event(
                    db=db,
                    school_id=trip["school_id"],
                    vehicle_id=trip["vehicle_id"],
                    trip_id=trip["_id"],
                    driver_id=trip.get("driver_id"),
                    event_type=SafetyEventType.ROUTE_DEVIATION,
                    severity="HIGH",
                    title="Potential safety event detected: Route Deviation",
                    explanation=f"Vehicle deviated {round(dist_m)}m from its planned route.",
                    lat=lat,
                    lng=lng,
                    now=now,
                )
        else:
            if current_status in (RouteDeviationStatus.NORMAL, RouteDeviationStatus.RECOVERED):
                new_status = RouteDeviationStatus.POSSIBLE_DEVIATION
    else:
        count = 0
        if current_status == RouteDeviationStatus.DEVIATED:
            new_status = RouteDeviationStatus.RECOVERED
            await record_trip_event(
                db,
                trip["school_id"],
                trip["_id"],
                "ROUTE_DEVIATION_RECOVERED",
                None,
                {"latitude": lat, "longitude": lng, "distance_meters": round(dist_m, 1)},
            )
        elif current_status == RouteDeviationStatus.POSSIBLE_DEVIATION:
            new_status = RouteDeviationStatus.NORMAL

    await db.trips.update_one(
        {"_id": trip["_id"]},
        {
            "$set": {
                "deviation_status": new_status.value,
                "deviation_consecutive_count": count,
                "last_deviation_distance_meters": round(dist_m, 1),
                "updated_at": now,
            }
        },
    )
    return new_status

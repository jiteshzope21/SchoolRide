from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from app.integrations.cache.redis_client import cache_service
from app.integrations.maps.routing import get_routing_provider
from app.models.enums import ETAMode
from app.schemas.monitoring import StopETAOut, TripETAOut
from app.services.geofence_service import haversine_meters

DEFAULT_BUS_SPEED_KMH = 25.0
STOP_DWELL_SECONDS = 45.0


async def compute_trip_eta(db, trip: dict, live_loc: Optional[dict]) -> TripETAOut:
    now = datetime.now(timezone.utc)
    trip_id = str(trip["_id"])
    vehicle_id = str(trip["vehicle_id"])

    stops = await db.route_stops.find(
        {"route_id": trip["route_id"], "school_id": trip["school_id"]}
    ).sort("sequence_number", 1).to_list(500)

    if not live_loc or not stops:
        return TripETAOut(
            trip_id=trip_id,
            vehicle_id=vehicle_id,
            eta_mode=ETAMode.UNAVAILABLE,
            calculated_at=now,
            note="ETA unavailable (no live GPS or route stops)",
        )

    arrived_ids = set(trip.get("arrived_stop_ids", []))
    completed_ids = set(trip.get("completed_stop_ids", []))
    cur_lat = float(live_loc["latitude"])
    cur_lng = float(live_loc["longitude"])
    speed_kmh = float(live_loc.get("speed") or 0.0)
    effective_speed_mps = (speed_kmh if speed_kmh >= 8.0 else DEFAULT_BUS_SPEED_KMH) * 1000.0 / 3600.0

    upcoming_stops = [s for s in stops if s["_id"] not in completed_ids]
    eta_mode = ETAMode.LIVE_GPS if speed_kmh >= 8.0 else ETAMode.APPROXIMATE_FALLBACK

    # Try routing provider for upcoming leg if available
    if upcoming_stops:
        waypoints: List[Tuple[float, float]] = [(cur_lat, cur_lng)] + [
            (s["location"]["coordinates"][1], s["location"]["coordinates"][0]) for s in upcoming_stops
        ]
        try:
            provider = get_routing_provider()
            route_res = await provider.calculate_route(waypoints)
            if not route_res.is_approximate:
                eta_mode = ETAMode.ROUTING_PROVIDER
        except Exception:
            pass

    stop_etas: List[StopETAOut] = []
    cumulative_seconds = 0.0
    prev_lat, prev_lng = cur_lat, cur_lng
    next_stop_id = None
    next_stop_name = None
    next_stop_eta_seconds = None

    for stop in stops:
        s_id = str(stop["_id"])
        if stop["_id"] in completed_ids:
            stop_etas.append(
                StopETAOut(
                    stop_id=s_id,
                    stop_name=stop["stop_name"],
                    sequence_number=stop["sequence_number"],
                    status="COMPLETED",
                )
            )
            continue

        s_coords = stop["location"]["coordinates"]
        s_lat, s_lng = s_coords[1], s_coords[0]
        dist_m = haversine_meters(prev_lat, prev_lng, s_lat, s_lng)
        leg_seconds = dist_m / effective_speed_mps
        cumulative_seconds += leg_seconds

        st_status = "ARRIVED" if stop["_id"] in arrived_ids else "UPCOMING"
        if next_stop_id is None and st_status == "UPCOMING":
            next_stop_id = s_id
            next_stop_name = stop["stop_name"]
            next_stop_eta_seconds = round(cumulative_seconds, 0)

        stop_etas.append(
            StopETAOut(
                stop_id=s_id,
                stop_name=stop["stop_name"],
                sequence_number=stop["sequence_number"],
                distance_meters=round(dist_m, 1),
                eta_seconds=round(cumulative_seconds, 0),
                estimated_arrival_at=now + timedelta(seconds=cumulative_seconds),
                status=st_status,
            )
        )
        cumulative_seconds += STOP_DWELL_SECONDS
        prev_lat, prev_lng = s_lat, s_lng

    out = TripETAOut(
        trip_id=trip_id,
        vehicle_id=vehicle_id,
        eta_mode=eta_mode,
        next_stop_id=next_stop_id,
        next_stop_name=next_stop_name,
        next_stop_eta_seconds=next_stop_eta_seconds,
        remaining_trip_seconds=round(cumulative_seconds, 0) if upcoming_stops else 0.0,
        stops=stop_etas,
        calculated_at=now,
        note="Approximate ETA (traffic data unavailable)" if eta_mode != ETAMode.ROUTING_PROVIDER else "Road-network ETA (approximate without live traffic)",
    )
    await cache_service.set_json(
        f"school:{str(trip['school_id'])}:vehicle:{vehicle_id}:eta",
        out.model_dump(mode="json"),
        ttl_seconds=120,
    )
    return out

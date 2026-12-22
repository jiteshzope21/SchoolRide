from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple
from app.integrations.cache.redis_client import cache_service
from app.integrations.maps.routing import get_routing_provider
from app.models.enums import ETAConfidence, ETAMode, TripStatus
from app.schemas.monitoring import StopETAOut, TripETAOut
from app.services.geofence_service import haversine_meters

DEFAULT_BUS_SPEED_KMH = 25.0
STOP_DWELL_SECONDS = 45.0


async def _get_historical_duration_stats(db, trip: dict, target_weekday: int) -> tuple[int, Optional[float]]:
    """Compute weighted historical trip duration from validated completed trips."""
    cursor = db.trips.find(
        {
            "school_id": trip["school_id"],
            "route_id": trip["route_id"],
            "trip_type": trip["trip_type"],
            "status": TripStatus.COMPLETED.value,
            "actual_start_time": {"$ne": None},
            "actual_completion_time": {"$ne": None},
        },
        {"actual_start_time": 1, "actual_completion_time": 1},
    ).sort("actual_completion_time", -1).limit(30)

    weighted_sum = 0.0
    total_weight = 0.0
    sample_count = 0

    async for doc in cursor:
        st = doc.get("actual_start_time")
        en = doc.get("actual_completion_time")
        if not st or not en:
            continue
        if st.tzinfo is None:
            st = st.replace(tzinfo=timezone.utc)
        if en.tzinfo is None:
            en = en.replace(tzinfo=timezone.utc)
        dur = (en - st).total_seconds()
        # Exclude clearly corrupted or invalid durations (< 60s or > 4h)
        if dur < 60.0 or dur > 14400.0:
            continue
        sample_count += 1
        w = 2.0 if st.weekday() == target_weekday else 1.0
        weighted_sum += dur * w
        total_weight += w

    if sample_count == 0 or total_weight == 0:
        return 0, None
    return sample_count, round(weighted_sum / total_weight, 1)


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
            confidence=ETAConfidence.APPROXIMATE_ONLY,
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

    road_duration_seconds: Optional[float] = None
    if upcoming_stops:
        waypoints: List[Tuple[float, float]] = [(cur_lat, cur_lng)] + [
            (s["location"]["coordinates"][1], s["location"]["coordinates"][0]) for s in upcoming_stops
        ]
        try:
            provider = get_routing_provider()
            route_res = await provider.calculate_route(waypoints)
            if not route_res.is_approximate:
                eta_mode = ETAMode.ROUTING_PROVIDER
                road_duration_seconds = route_res.duration_seconds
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

    sample_count, hist_avg_dur = await _get_historical_duration_stats(db, trip, now.weekday())
    raw_remaining = road_duration_seconds if road_duration_seconds is not None else cumulative_seconds
    if upcoming_stops and hist_avg_dur is not None and sample_count >= 2:
        hist_remaining = hist_avg_dur * (len(upcoming_stops) / max(1, len(stops)))
        blended_remaining = round(0.65 * raw_remaining + 0.35 * hist_remaining, 0)
    else:
        blended_remaining = round(raw_remaining, 0) if upcoming_stops else 0.0

    if eta_mode == ETAMode.ROUTING_PROVIDER and sample_count >= 5:
        confidence = ETAConfidence.HIGH_CONFIDENCE
    elif eta_mode in (ETAMode.ROUTING_PROVIDER, ETAMode.LIVE_GPS) and sample_count >= 2:
        confidence = ETAConfidence.MODERATE_CONFIDENCE
    elif eta_mode in (ETAMode.ROUTING_PROVIDER, ETAMode.LIVE_GPS):
        confidence = ETAConfidence.LOW_CONFIDENCE
    else:
        confidence = ETAConfidence.APPROXIMATE_ONLY

    if eta_mode == ETAMode.ROUTING_PROVIDER and sample_count >= 2:
        note = f"Road-network + historical blend ({sample_count} completed trips)"
    elif eta_mode == ETAMode.ROUTING_PROVIDER:
        note = "Road-network ETA (approximate without live traffic)"
    else:
        note = "Approximate ETA (fallback speed / limited historical data)"

    out = TripETAOut(
        trip_id=trip_id,
        vehicle_id=vehicle_id,
        eta_mode=eta_mode,
        confidence=confidence,
        historical_sample_count=sample_count,
        historical_avg_duration_seconds=hist_avg_dur,
        next_stop_id=next_stop_id,
        next_stop_name=next_stop_name,
        next_stop_eta_seconds=next_stop_eta_seconds,
        remaining_trip_seconds=blended_remaining,
        stops=stop_etas,
        calculated_at=now,
        note=note,
    )

    # Track ETA prediction for future evaluation
    await db.eta_predictions.update_one(
        {"school_id": trip["school_id"], "trip_id": trip["_id"]},
        {
            "$set": {
                "last_predicted_remaining_seconds": blended_remaining,
                "confidence": confidence.value,
                "historical_sample_count": sample_count,
                "updated_at": now,
            },
            "$setOnInsert": {
                "initial_predicted_remaining_seconds": blended_remaining,
                "created_at": now,
            },
        },
        upsert=True,
    )

    await cache_service.set_json(
        f"school:{str(trip['school_id'])}:vehicle:{vehicle_id}:eta",
        out.model_dump(mode="json"),
        ttl_seconds=120,
    )
    return out

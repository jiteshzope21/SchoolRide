import math
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from app.core.config import get_settings
from app.models.enums import GeofenceEventType, NotificationType
from app.services.notification_service import dispatch_background_notification, notify_parents_for_student
from app.services.trip_service import record_trip_event


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


async def evaluate_geofences(
    db,
    trip: dict,
    lat: float,
    lng: float,
    accuracy: Optional[float],
) -> list[dict]:
    settings = get_settings()
    if accuracy is not None and accuracy > settings.GPS_MIN_ACCURACY_METERS:
        return []

    sid = trip["school_id"]
    t_oid = trip["_id"]
    v_oid = trip["vehicle_id"]
    stops = await db.route_stops.find({"route_id": trip["route_id"], "school_id": sid}).sort("sequence_number", 1).to_list(500)
    if not stops:
        return []

    arrived_ids = set(trip.get("arrived_stop_ids", []))
    completed_ids = set(trip.get("completed_stop_ids", []))
    current_stop_id = trip.get("current_stop_id")
    hysteresis = settings.GEOFENCE_EXIT_HYSTERESIS_METERS
    now = datetime.now(timezone.utc)
    emitted_events: list[dict] = []

    for stop in stops:
        stop_oid = stop["_id"]
        stop_coords = stop["location"]["coordinates"]  # [lng, lat]
        dist = haversine_meters(lat, lng, stop_coords[1], stop_coords[0])
        radius = float(stop.get("geofence_radius_meters") or settings.GEOFENCE_DEFAULT_RADIUS_METERS)

        # Entry check (atomic upsert prevents duplicate arrival events)
        if dist <= radius and stop_oid not in arrived_ids:
            ev = {
                "school_id": sid,
                "trip_id": t_oid,
                "vehicle_id": v_oid,
                "stop_id": stop_oid,
                "stop_name": stop["stop_name"],
                "event_type": GeofenceEventType.STOP_ARRIVAL.value,
                "latitude": lat,
                "longitude": lng,
                "distance_meters": round(dist, 2),
                "timestamp": now,
            }
            res = await db.geofence_events.update_one(
                {"school_id": sid, "trip_id": t_oid, "stop_id": stop_oid, "event_type": GeofenceEventType.STOP_ARRIVAL.value},
                {"$setOnInsert": ev},
                upsert=True,
            )
            if res.upserted_id is not None:
                await record_trip_event(
                    db, sid, t_oid, "GEOFENCE_STOP_ARRIVAL", None, {"stop_id": str(stop_oid), "stop_name": stop["stop_name"]}
                )
                emitted_events.append(ev)
                # Notify parents of students assigned to this stop
                stop_students = await db.trip_attendance.find(
                    {"school_id": sid, "trip_id": t_oid, "stop_id": stop_oid}, {"student_id": 1}
                ).to_list(100)
                for st_doc in stop_students:
                    dispatch_background_notification(
                        notify_parents_for_student(
                            db, sid, st_doc["student_id"], NotificationType.BUS_APPROACHING,
                            "Bus Arriving at Stop", f"The school bus has arrived at {stop['stop_name']}.",
                            trip_id=t_oid, dedup_prefix=f"trip:{str(t_oid)}:approaching:{str(stop_oid)}:{str(st_doc['student_id'])}",
                        )
                    )
            arrived_ids.add(stop_oid)
            current_stop_id = stop_oid

        # Exit check with hysteresis (atomic upsert prevents oscillation & duplicates)
        elif stop_oid in arrived_ids and stop_oid not in completed_ids and dist >= (radius + hysteresis):
            ev = {
                "school_id": sid,
                "trip_id": t_oid,
                "vehicle_id": v_oid,
                "stop_id": stop_oid,
                "stop_name": stop["stop_name"],
                "event_type": GeofenceEventType.STOP_DEPARTURE.value,
                "latitude": lat,
                "longitude": lng,
                "distance_meters": round(dist, 2),
                "timestamp": now,
            }
            res = await db.geofence_events.update_one(
                {"school_id": sid, "trip_id": t_oid, "stop_id": stop_oid, "event_type": GeofenceEventType.STOP_DEPARTURE.value},
                {"$setOnInsert": ev},
                upsert=True,
            )
            if res.upserted_id is not None:
                await record_trip_event(
                    db, sid, t_oid, "GEOFENCE_STOP_DEPARTURE", None, {"stop_id": str(stop_oid), "stop_name": stop["stop_name"]}
                )
                emitted_events.append(ev)
            completed_ids.add(stop_oid)
            if current_stop_id == stop_oid:
                current_stop_id = None

    upcoming_stop_id = None
    for stop in stops:
        if stop["_id"] not in completed_ids:
            upcoming_stop_id = stop["_id"]
            break

    await db.trips.update_one(
        {"_id": t_oid},
        {
            "$set": {
                "arrived_stop_ids": list(arrived_ids),
                "completed_stop_ids": list(completed_ids),
                "current_stop_id": current_stop_id,
                "upcoming_stop_id": upcoming_stop_id,
                "updated_at": now,
            }
        },
    )
    return emitted_events

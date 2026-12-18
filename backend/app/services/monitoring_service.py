from datetime import datetime, timezone
from bson import ObjectId
from app.core.config import get_settings
from app.database.mongodb import get_database
from app.models.enums import OperationalStatus, RouteDeviationStatus, TripStatus
from app.schemas.monitoring import LiveFleetVehicleOut
from app.services.eta_service import compute_trip_eta
from app.services.gps_service import get_latest_vehicle_location
from app.services.trip_service import ACTIVE_TRIP_STATUSES


async def get_live_fleet(school_id: str) -> list[LiveFleetVehicleOut]:
    db = get_database()
    sid = ObjectId(school_id)
    settings = get_settings()
    now = datetime.now(timezone.utc)

    vehicles = await db.vehicles.find(
        {"school_id": sid, "operational_status": OperationalStatus.ACTIVE.value}
    ).to_list(200)

    fleet: list[LiveFleetVehicleOut] = []
    for veh in vehicles:
        v_oid = veh["_id"]
        v_id = str(v_oid)

        driver_info = None
        if veh.get("assigned_driver_id"):
            drv = await db.drivers.find_one({"_id": veh["assigned_driver_id"]}, {"full_name": 1, "mobile_number": 1})
            if drv:
                driver_info = {"id": str(drv["_id"]), "full_name": drv["full_name"], "mobile_number": drv["mobile_number"]}

        active_trip = await db.trips.find_one(
            {"school_id": sid, "vehicle_id": v_oid, "status": {"$in": ACTIVE_TRIP_STATUSES}}
        )
        latest_trip = active_trip or await db.trips.find_one(
            {"school_id": sid, "vehicle_id": v_oid},
            sort=[("updated_at", -1)],
        )

        live_loc = await get_latest_vehicle_location(school_id, v_id)
        if not live_loc:
            gps_status = "UNAVAILABLE"
        elif live_loc.is_stale:
            gps_status = "STALE"
        else:
            gps_status = "LIVE"

        deviation_status = RouteDeviationStatus.NORMAL
        next_stop_info = None
        eta_out = None
        polyline = []
        is_approx = True
        trip_summary = None

        if latest_trip:
            rt = await db.routes.find_one({"_id": latest_trip["route_id"]})
            if rt:
                polyline = rt.get("polyline_coordinates", [])
                is_approx = bool(rt.get("is_approximate_route", True))

            trip_summary = {
                "id": str(latest_trip["_id"]),
                "trip_type": latest_trip["trip_type"],
                "status": latest_trip["status"],
                "scheduled_date": latest_trip["scheduled_date"],
                "scheduled_start_time": latest_trip["scheduled_start_time"],
                "route_id": str(latest_trip["route_id"]),
                "route_name": rt.get("route_name") if rt else None,
            }

            if active_trip:
                deviation_status = RouteDeviationStatus(
                    active_trip.get("deviation_status", RouteDeviationStatus.NORMAL.value)
                )
                if active_trip.get("upcoming_stop_id"):
                    nst = await db.route_stops.find_one({"_id": active_trip["upcoming_stop_id"]})
                    if nst:
                        next_stop_info = {
                            "id": str(nst["_id"]),
                            "stop_name": nst["stop_name"],
                            "sequence_number": nst["sequence_number"],
                        }
                eta_out = await compute_trip_eta(
                    db,
                    active_trip,
                    live_loc.model_dump() if live_loc else None,
                )

        # Marker state logic
        if active_trip and deviation_status == RouteDeviationStatus.DEVIATED:
            marker_state = "ROUTE_DEVIATION"
        elif gps_status in ("UNAVAILABLE", "STALE"):
            marker_state = "GPS_UNAVAILABLE"
        elif latest_trip and not active_trip and latest_trip.get("status") == TripStatus.COMPLETED.value:
            marker_state = "TRIP_COMPLETED"
        elif live_loc and live_loc.speed >= 5.0:
            marker_state = "MOVING"
        else:
            marker_state = "STATIONARY"

        fleet.append(
            LiveFleetVehicleOut(
                vehicle_id=v_id,
                registration_number=veh["registration_number"],
                vehicle_type=veh["vehicle_type"],
                capacity=veh["capacity"],
                operational_status=veh["operational_status"],
                assigned_driver=driver_info,
                active_trip=trip_summary,
                live_location=live_loc.model_dump(mode="json") if live_loc else None,
                gps_connection_status=gps_status,
                marker_state=marker_state,
                deviation_status=deviation_status,
                next_stop=next_stop_info,
                eta=eta_out,
                route_polyline=polyline,
                is_approximate_route=is_approx,
            )
        )
    return fleet

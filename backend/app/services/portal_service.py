from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import AllocationStatus
from app.schemas.auth import UserMeOut
from app.services import eta_service, gps_service
from app.services.route_service import _hydrate_route
from app.services.trip_service import ACTIVE_TRIP_STATUSES


async def get_driver_dashboard_data(user: UserMeOut) -> dict:
    db = get_database()
    sid = ObjectId(user.school_id)
    driver = await db.drivers.find_one({"user_id": ObjectId(user.id), "school_id": sid})
    if not driver:
        raise NotFoundException("Driver profile not found")

    vehicle = None
    assigned_students_count = 0
    routes = []

    if driver.get("assigned_vehicle_id"):
        veh = await db.vehicles.find_one({"_id": driver["assigned_vehicle_id"], "school_id": sid})
        if veh:
            assigned_students_count = await db.student_transport_allocations.count_documents(
                {
                    "school_id": sid,
                    "vehicle_id": veh["_id"],
                    "allocation_status": AllocationStatus.ACTIVE.value,
                }
            )
            vehicle = {
                "id": str(veh["_id"]),
                "registration_number": veh["registration_number"],
                "vehicle_type": veh["vehicle_type"],
                "capacity": veh["capacity"],
                "gps_tracking_source": veh.get("gps_tracking_source"),
                "operational_status": veh.get("operational_status"),
            }
            route_cursor = db.routes.find(
                {"school_id": sid, "$or": [{"assigned_vehicle_id": veh["_id"]}, {"assigned_driver_id": driver["_id"]}]}
            )
            routes = [await _hydrate_route(db, r) async for r in route_cursor]

    return {
        "driver": {
            "id": str(driver["_id"]),
            "full_name": driver["full_name"],
            "mobile_number": driver["mobile_number"],
            "emergency_contact": driver["emergency_contact"],
            "license_number": driver["license_number"],
            "license_expiry": driver["license_expiry"],
            "availability_status": driver.get("availability_status"),
        },
        "assigned_vehicle": vehicle,
        "assigned_student_count": assigned_students_count,
        "assigned_routes": [r.model_dump() for r in routes],
        "phase_notice": "Live GPS tracking and trip execution controls will be activated in Phase 2.",
    }


async def get_driver_students(user: UserMeOut) -> list[dict]:
    db = get_database()
    sid = ObjectId(user.school_id)
    driver = await db.drivers.find_one({"user_id": ObjectId(user.id), "school_id": sid})
    if not driver:
        raise NotFoundException("Driver profile not found")

    if not driver.get("assigned_vehicle_id"):
        return []

    allocs = await db.student_transport_allocations.find(
        {
            "school_id": sid,
            "vehicle_id": driver["assigned_vehicle_id"],
            "allocation_status": AllocationStatus.ACTIVE.value,
        }
    ).to_list(length=200)

    results = []
    for al in allocs:
        st = await db.students.find_one({"_id": al["student_id"], "school_id": sid})
        if not st:
            continue
        m_stop = await db.route_stops.find_one({"_id": al["morning_stop_id"]}) if al.get("morning_stop_id") else None
        a_stop = await db.route_stops.find_one({"_id": al["afternoon_stop_id"]}) if al.get("afternoon_stop_id") else None
        pickups_cursor = db.authorized_pickups.find(
            {"school_id": sid, "student_id": st["_id"], "status": "APPROVED"}
        )
        today_iso = datetime.now(timezone.utc).date().isoformat()
        auth_pickups = []
        async for pk in pickups_cursor:
            if not pk.get("is_permanent"):
                if pk.get("valid_from") and pk["valid_from"] > today_iso:
                    continue
                if pk.get("valid_until") and pk["valid_until"] < today_iso:
                    continue
            auth_pickups.append(
                {
                    "id": str(pk["_id"]),
                    "full_name": pk["full_name"],
                    "relationship": pk["relationship"],
                    "contact_number": pk["contact_number"],
                    "is_permanent": bool(pk.get("is_permanent", False)),
                }
            )

        results.append(
            {
                "student_id": str(st["_id"]),
                "full_name": st["full_name"],
                "class_name": st["class_name"],
                "division": st["division"],
                "authorized_pickups": auth_pickups,
                "morning_stop": {
                    "id": str(m_stop["_id"]),
                    "stop_name": m_stop["stop_name"],
                    "address": m_stop["address"],
                    "lat": m_stop["location"]["coordinates"][1],
                    "lng": m_stop["location"]["coordinates"][0],
                }
                if m_stop
                else None,
                "afternoon_stop": {
                    "id": str(a_stop["_id"]),
                    "stop_name": a_stop["stop_name"],
                    "address": a_stop["address"],
                    "lat": a_stop["location"]["coordinates"][1],
                    "lng": a_stop["location"]["coordinates"][0],
                }
                if a_stop
                else None,
            }
        )
    return results


async def get_parent_dashboard_data(user: UserMeOut) -> dict:
    db = get_database()
    sid = ObjectId(user.school_id)
    parent = await db.parents.find_one({"user_id": ObjectId(user.id), "school_id": sid})
    if not parent:
        raise NotFoundException("Parent profile not found")

    school = await db.schools.find_one({"_id": sid}, {"name": 1, "transport_contact": 1, "configuration": 1})
    expose_driver_contact = bool((school or {}).get("configuration", {}).get("expose_driver_contact_to_parents", True))

    children = []
    for st_oid in parent.get("linked_student_ids", []):
        st = await db.students.find_one({"_id": st_oid, "school_id": sid})
        if not st:
            continue
        transport = await _get_child_transport_detail(db, sid, st["_id"], expose_driver_contact)
        children.append(
            {
                "student_id": str(st["_id"]),
                "admission_number": st["admission_number"],
                "full_name": st["full_name"],
                "class_name": st["class_name"],
                "division": st["division"],
                "transportation_status": st.get("transportation_status"),
                "transport": transport,
            }
        )

    return {
        "parent": {
            "id": str(parent["_id"]),
            "full_name": parent["full_name"],
            "mobile_number": parent["mobile_number"],
            "email": parent.get("email"),
            "verified": bool(parent.get("verified", True)),
        },
        "school_transport_contact": school.get("transport_contact") if school else None,
        "children": children,
        "phase_notice": "Live vehicle GPS tracking and real-time ETA will be activated in Phase 2.",
    }


async def get_parent_child_transport(user: UserMeOut, student_id: str) -> dict:
    if not ObjectId.is_valid(student_id):
        raise BadRequestException("Invalid student ID")
    db = get_database()
    sid = ObjectId(user.school_id)
    st_oid = ObjectId(student_id)

    parent = await db.parents.find_one({"user_id": ObjectId(user.id), "school_id": sid})
    if not parent:
        raise NotFoundException("Parent profile not found")

    if st_oid not in parent.get("linked_student_ids", []):
        raise ForbiddenException("You do not have access to this student's transportation records")

    school = await db.schools.find_one({"_id": sid}, {"configuration": 1})
    expose_driver_contact = bool((school or {}).get("configuration", {}).get("expose_driver_contact_to_parents", True))
    transport = await _get_child_transport_detail(db, sid, st_oid, expose_driver_contact)
    return {"student_id": student_id, "transport": transport}


async def _get_child_transport_detail(db, sid: ObjectId, st_oid: ObjectId, expose_driver_contact: bool) -> Optional[dict]:
    alloc = await db.student_transport_allocations.find_one(
        {"school_id": sid, "student_id": st_oid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    if not alloc:
        return None

    veh = await db.vehicles.find_one({"_id": alloc["vehicle_id"], "school_id": sid})
    drv = (
        await db.drivers.find_one({"_id": veh["assigned_driver_id"], "school_id": sid})
        if veh and veh.get("assigned_driver_id")
        else None
    )

    m_route = await db.routes.find_one({"_id": alloc["morning_route_id"]}) if alloc.get("morning_route_id") else None
    a_route = await db.routes.find_one({"_id": alloc["afternoon_route_id"]}) if alloc.get("afternoon_route_id") else None
    m_stop = await db.route_stops.find_one({"_id": alloc["morning_stop_id"]}) if alloc.get("morning_stop_id") else None
    a_stop = await db.route_stops.find_one({"_id": alloc["afternoon_stop_id"]}) if alloc.get("afternoon_stop_id") else None

    school = await db.schools.find_one({"_id": sid}, {"location": 1, "name": 1})
    school_coords = school.get("location", {}).get("coordinates", [77.2090, 28.6139]) if school else [77.2090, 28.6139]

    # Resolve active trip or latest today's trip for this child's vehicle(s) (including afternoon_vehicle_id and substitutions)
    today_str = datetime.now(timezone.utc).date().isoformat()
    vehicle_candidates = [v for v in [alloc.get("vehicle_id"), alloc.get("afternoon_vehicle_id")] if v]
    route_candidates = [r for r in [alloc.get("morning_route_id"), alloc.get("afternoon_route_id")] if r]
    vehicle_match = {
        "$or": [
            {"vehicle_id": {"$in": vehicle_candidates}},
            {"substituted_from_vehicle_id": {"$in": vehicle_candidates}},
        ]
    }
    trip_query: dict = {"school_id": sid, **vehicle_match, "status": {"$in": ACTIVE_TRIP_STATUSES}}
    if route_candidates:
        trip_query["route_id"] = {"$in": route_candidates}

    active_trip = await db.trips.find_one(trip_query)
    latest_trip = active_trip or await db.trips.find_one(
        {
            "school_id": sid,
            **vehicle_match,
            "scheduled_date": today_str,
            **({"route_id": {"$in": route_candidates}} if route_candidates else {}),
        },
        sort=[("updated_at", -1)],
    )
    if latest_trip and latest_trip.get("vehicle_id") and latest_trip["vehicle_id"] != alloc["vehicle_id"]:
        trip_veh = await db.vehicles.find_one({"_id": latest_trip["vehicle_id"], "school_id": sid})
        if trip_veh:
            veh = trip_veh
            drv = (
                await db.drivers.find_one({"_id": trip_veh["assigned_driver_id"], "school_id": sid})
                if trip_veh.get("assigned_driver_id")
                else drv
            )

    live_location = None
    eta_out = None
    next_stop_info = None
    child_attendance = None
    trip_info = None

    if latest_trip:
        att_doc = await db.trip_attendance.find_one(
            {"school_id": sid, "trip_id": latest_trip["_id"], "student_id": st_oid}
        )
        if att_doc:
            child_attendance = {
                "status": att_doc["status"],
                "boarded_at": att_doc.get("boarded_at"),
                "dropped_off_at": att_doc.get("dropped_off_at"),
                "stop_name": att_doc.get("stop_name"),
                "note": att_doc.get("note"),
            }

        if latest_trip.get("upcoming_stop_id"):
            nst = await db.route_stops.find_one({"_id": latest_trip["upcoming_stop_id"]})
            if nst:
                next_stop_info = {
                    "id": str(nst["_id"]),
                    "stop_name": nst["stop_name"],
                    "sequence_number": nst["sequence_number"],
                }

        trip_info = {
            "id": str(latest_trip["_id"]),
            "trip_type": latest_trip["trip_type"],
            "status": latest_trip["status"],
            "scheduled_date": latest_trip["scheduled_date"],
            "scheduled_start_time": latest_trip["scheduled_start_time"],
            "actual_start_time": latest_trip.get("actual_start_time"),
            "actual_completion_time": latest_trip.get("actual_completion_time"),
            "deviation_status": latest_trip.get("deviation_status", "NORMAL"),
            "next_stop": next_stop_info,
        }

        # Data minimization: expose live vehicle location ONLY during active trips
        if active_trip:
            loc_obj = await gps_service.get_latest_vehicle_location(str(sid), str(alloc["vehicle_id"]))
            if loc_obj:
                live_location = loc_obj.model_dump(mode="json")
            eta_obj = await eta_service.compute_trip_eta(db, active_trip, live_location)
            eta_out = eta_obj.model_dump(mode="json")

    today_str = datetime.now(timezone.utc).date().isoformat()
    today_intent_doc = await db.transport_intentions.find_one(
        {"school_id": sid, "student_id": st_oid, "date": today_str}
    )

    return {
        "allocation_id": str(alloc["_id"]),
        "allocation_status": alloc["allocation_status"],
        "vehicle": {
            "id": str(veh["_id"]),
            "registration_number": veh["registration_number"],
            "vehicle_type": veh["vehicle_type"],
        }
        if veh
        else None,
        "driver": {
            "full_name": drv["full_name"],
            "mobile_number": drv["mobile_number"] if expose_driver_contact else None,
        }
        if drv
        else None,
        "school_location": {"lat": school_coords[1], "lng": school_coords[0], "name": school.get("name") if school else None},
        "morning_route": {
            "id": str(m_route["_id"]),
            "route_name": m_route["route_name"],
            "polyline_coordinates": m_route.get("polyline_coordinates", []),
            "is_approximate_route": bool(m_route.get("is_approximate_route", True)),
        }
        if m_route
        else None,
        "morning_stop": {
            "id": str(m_stop["_id"]),
            "stop_name": m_stop["stop_name"],
            "address": m_stop["address"],
            "lat": m_stop["location"]["coordinates"][1],
            "lng": m_stop["location"]["coordinates"][0],
        }
        if m_stop
        else None,
        "afternoon_route": {
            "id": str(a_route["_id"]),
            "route_name": a_route["route_name"],
            "polyline_coordinates": a_route.get("polyline_coordinates", []),
            "is_approximate_route": bool(a_route.get("is_approximate_route", True)),
        }
        if a_route
        else None,
        "afternoon_stop": {
            "id": str(a_stop["_id"]),
            "stop_name": a_stop["stop_name"],
            "address": a_stop["address"],
            "lat": a_stop["location"]["coordinates"][1],
            "lng": a_stop["location"]["coordinates"][0],
        }
        if a_stop
        else None,
        "active_trip": trip_info,
        "live_location": live_location,
        "eta": eta_out,
        "attendance": child_attendance,
        "today_intention": {
            "date": today_str,
            "intention": today_intent_doc["intention"] if today_intent_doc else "BOTH",
            "reason": today_intent_doc.get("reason") if today_intent_doc else None,
        },
    }

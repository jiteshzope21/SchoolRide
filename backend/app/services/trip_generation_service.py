from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Tuple
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.database.mongodb import get_database
from app.models.enums import (
    AccountStatus,
    AllocationStatus,
    AttendanceStatus,
    DriverAvailabilityStatus,
    OperationalStatus,
    RecurrencePattern,
    TripStatus,
    TripType,
)
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log
from app.services.calendar_service import WEEKDAY_CODES, is_school_working_day


def _matches_recurrence(alloc: dict, target_date: str, working_day_ok: bool) -> bool:
    start_d = alloc.get("effective_start_date") or alloc.get("effective_date")
    end_d = alloc.get("effective_end_date")
    if start_d and target_date < str(start_d)[:10]:
        return False
    if end_d and target_date > str(end_d)[:10]:
        return False

    pattern = alloc.get("recurrence_pattern", RecurrencePattern.SCHOOL_WORKING_DAY.value)
    day_code = WEEKDAY_CODES[date.fromisoformat(target_date).weekday()]

    if pattern == RecurrencePattern.SCHOOL_WORKING_DAY.value:
        return working_day_ok
    if pattern == RecurrencePattern.MON_FRI.value:
        return day_code in ("MON", "TUE", "WED", "THU", "FRI")
    if pattern == RecurrencePattern.MON_SAT.value:
        return day_code in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    if pattern == RecurrencePattern.EVERY_DAY.value:
        return True
    if pattern == RecurrencePattern.WEEKENDS.value:
        return day_code in ("SAT", "SUN")
    if pattern == RecurrencePattern.CUSTOM.value:
        return day_code in (alloc.get("custom_weekdays") or [])
    return working_day_ok


async def _resolve_vehicle_for_date(db, sid: ObjectId, original_v_oid: ObjectId, target_date: str) -> tuple[ObjectId, bool]:
    sub = await db.vehicle_substitutions.find_one(
        {
            "school_id": sid,
            "original_vehicle_id": original_v_oid,
            "active": True,
            "start_date": {"$lte": target_date},
            "end_date": {"$gte": target_date},
        }
    )
    if sub and sub.get("substitute_vehicle_id"):
        return sub["substitute_vehicle_id"], True
    return original_v_oid, False


async def preview_trips_for_date(school_id: str, target_date: str, force: bool = False) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    working_ok, day_reason = await is_school_working_day(db, sid, target_date)

    allocs = await db.student_transport_allocations.find(
        {"school_id": sid, "allocation_status": AllocationStatus.ACTIVE.value}
    ).to_list(2000)

    # Pre-fetch students, intentions, vehicles, drivers, routes in bulk (avoid N+1)
    student_ids = list({a["student_id"] for a in allocs})
    students_map: Dict[ObjectId, dict] = {}
    if student_ids:
        async for st in db.students.find(
            {"_id": {"$in": student_ids}, "school_id": sid, "account_status": AccountStatus.ACTIVE.value}
        ):
            students_map[st["_id"]] = st

    intentions_map: Dict[ObjectId, str] = {}
    if student_ids:
        async for it in db.transport_intentions.find(
            {"school_id": sid, "student_id": {"$in": student_ids}, "date": target_date}
        ):
            intentions_map[it["student_id"]] = it["intention"]

    vehicles_map: Dict[ObjectId, dict] = {}
    async for v in db.vehicles.find({"school_id": sid}):
        vehicles_map[v["_id"]] = v

    drivers_map: Dict[ObjectId, dict] = {}
    async for d in db.drivers.find({"school_id": sid}):
        drivers_map[d["_id"]] = d

    routes_map: Dict[ObjectId, dict] = {}
    async for r in db.routes.find({"school_id": sid}):
        routes_map[r["_id"]] = r

    # Group eligible students by (effective_vehicle_id, route_id, trip_type)
    groups: Dict[Tuple[ObjectId, ObjectId, str], dict] = {}
    warnings: List[str] = []

    if not working_ok and not force:
        return {
            "date": target_date,
            "is_working_day": False,
            "day_reason": day_reason,
            "proposed_trips": [],
            "exceptions": [],
            "warnings": [f"No trips scheduled: {day_reason}"],
        }

    for al in allocs:
        st = students_map.get(al["student_id"])
        if not st:
            continue
        if not _matches_recurrence(al, target_date, working_ok or force):
            continue

        intent = intentions_map.get(st["_id"], "BOTH")
        for t_type, r_field, s_field, enabled_field, veh_override_field in [
            (TripType.MORNING_PICKUP.value, "morning_route_id", "morning_stop_id", "morning_enabled", None),
            (TripType.AFTERNOON_DROP.value, "afternoon_route_id", "afternoon_stop_id", "afternoon_enabled", "afternoon_vehicle_id"),
        ]:
            if not al.get(enabled_field, True):
                continue
            r_oid = al.get(r_field)
            if not r_oid:
                continue
            base_v_oid = al.get(veh_override_field) or al["vehicle_id"] if veh_override_field else al["vehicle_id"]
            eff_v_oid, is_sub = await _resolve_vehicle_for_date(db, sid, base_v_oid, target_date)

            excluded = (
                intent == "NONE"
                or (t_type == TripType.MORNING_PICKUP.value and intent == "AFTERNOON_ONLY")
                or (t_type == TripType.AFTERNOON_DROP.value and intent == "MORNING_ONLY")
            )
            key = (eff_v_oid, r_oid, t_type)
            if key not in groups:
                groups[key] = {
                    "vehicle_id": eff_v_oid,
                    "route_id": r_oid,
                    "trip_type": t_type,
                    "is_substituted_vehicle": is_sub,
                    "eligible_students": [],
                    "excluded_students": [],
                }
            entry = {
                "student_id": str(st["_id"]),
                "full_name": st["full_name"],
                "admission_number": st.get("admission_number"),
                "class_name": st.get("class_name"),
                "division": st.get("division"),
                "stop_id": str(al[s_field]) if al.get(s_field) else None,
            }
            if excluded:
                groups[key]["excluded_students"].append(entry)
            else:
                groups[key]["eligible_students"].append(entry)

    proposed_trips = []
    exceptions = []
    today_str = datetime.now(timezone.utc).date().isoformat()

    # Track existing active trips on target_date for double-booking detection
    existing_trips_for_date = await db.trips.find(
        {"school_id": sid, "scheduled_date": target_date, "is_active_instance": True},
        {"_id": 1, "vehicle_id": 1, "driver_id": 1, "route_id": 1, "trip_type": 1, "status": 1},
    ).to_list(length=500)

    existing_by_key = {
        (t["vehicle_id"], t["route_id"], t["trip_type"]): t for t in existing_trips_for_date
    }
    booked_vehicles_by_type: Dict[str, set] = {}
    booked_drivers_by_type: Dict[str, set] = {}
    for t in existing_trips_for_date:
        tt = t["trip_type"]
        booked_vehicles_by_type.setdefault(tt, set()).add(t["vehicle_id"])
        if t.get("driver_id"):
            booked_drivers_by_type.setdefault(tt, set()).add(t["driver_id"])

    # Pre-check stop counts per route
    route_stop_counts: Dict[ObjectId, int] = {}
    if routes_map:
        async for rs in db.route_stops.aggregate([
            {"$match": {"school_id": sid, "route_id": {"$in": list(routes_map.keys())}}},
            {"$group": {"_id": "$route_id", "count": {"$sum": 1}}},
        ]):
            route_stop_counts[rs["_id"]] = rs["count"]

    proposed_vehicle_seen: Dict[str, set] = {}
    proposed_driver_seen: Dict[str, set] = {}

    for (v_oid, r_oid, t_type), grp in groups.items():
        veh = vehicles_map.get(v_oid)
        rte = routes_map.get(r_oid)
        drv_oid = (veh or {}).get("assigned_driver_id") or (rte or {}).get("assigned_driver_id")
        drv = drivers_map.get(drv_oid) if drv_oid else None
        existing = existing_by_key.get((v_oid, r_oid, t_type))

        trip_issues: List[str] = []
        conflict_details: List[dict] = []
        if not veh or veh.get("operational_status") != OperationalStatus.ACTIVE.value:
            trip_issues.append("VEHICLE_UNAVAILABLE")
            conflict_details.append({
                "code": "VEHICLE_UNAVAILABLE",
                "severity": "HIGH",
                "message": "Assigned vehicle is inactive or under maintenance.",
                "suggested_resolution": "Substitute an active vehicle with sufficient seating capacity.",
            })
        if veh and len(grp["eligible_students"]) > int(veh.get("capacity", 0)):
            trip_issues.append("CAPACITY_EXCEEDED")
            conflict_details.append({
                "code": "CAPACITY_EXCEEDED",
                "severity": "HIGH",
                "message": f"{len(grp['eligible_students'])} students exceed vehicle capacity ({veh.get('capacity', 0)}).",
                "suggested_resolution": "Assign a larger vehicle or split students across two routes.",
            })
        if not drv or drv.get("account_status") != AccountStatus.ACTIVE.value or drv.get("availability_status") in (
            DriverAvailabilityStatus.ON_LEAVE.value,
            DriverAvailabilityStatus.INACTIVE.value,
        ):
            trip_issues.append("DRIVER_UNAVAILABLE")
            conflict_details.append({
                "code": "DRIVER_UNAVAILABLE",
                "severity": "HIGH",
                "message": "No active available driver assigned (driver may be on leave or unassigned).",
                "suggested_resolution": "Assign an available driver with a valid license.",
            })
        elif drv.get("license_expiry") and str(drv["license_expiry"])[:10] < today_str:
            trip_issues.append("DRIVER_LICENSE_EXPIRED")
            conflict_details.append({
                "code": "DRIVER_LICENSE_EXPIRED",
                "severity": "HIGH",
                "message": f"Driver license expired on {str(drv['license_expiry'])[:10]}.",
                "suggested_resolution": "Assign a replacement driver with a valid license.",
            })

        if route_stop_counts.get(r_oid, 0) == 0:
            trip_issues.append("MISSING_ROUTE_STOPS")
            conflict_details.append({
                "code": "MISSING_ROUTE_STOPS",
                "severity": "MEDIUM",
                "message": "Route has no configured stops.",
                "suggested_resolution": "Add at least one stop to the route before dispatch.",
            })

        if not existing:
            if v_oid in proposed_vehicle_seen.get(t_type, set()) or v_oid in booked_vehicles_by_type.get(t_type, set()):
                trip_issues.append("VEHICLE_DOUBLE_BOOKED")
                conflict_details.append({
                    "code": "VEHICLE_DOUBLE_BOOKED",
                    "severity": "HIGH",
                    "message": f"Vehicle is already assigned to another {t_type} trip on {target_date}.",
                    "suggested_resolution": "Substitute an unbooked active vehicle for this route.",
                })
            if drv_oid and (drv_oid in proposed_driver_seen.get(t_type, set()) or drv_oid in booked_drivers_by_type.get(t_type, set())):
                trip_issues.append("DRIVER_DOUBLE_BOOKED")
                conflict_details.append({
                    "code": "DRIVER_DOUBLE_BOOKED",
                    "severity": "HIGH",
                    "message": f"Driver is already assigned to another {t_type} trip on {target_date}.",
                    "suggested_resolution": "Assign an unbooked available driver.",
                })
            proposed_vehicle_seen.setdefault(t_type, set()).add(v_oid)
            if drv_oid:
                proposed_driver_seen.setdefault(t_type, set()).add(drv_oid)

        recommended_vehicles = []
        recommended_drivers = []
        if trip_issues:
            needed_cap = len(grp["eligible_students"])
            busy_v = booked_vehicles_by_type.get(t_type, set()) | proposed_vehicle_seen.get(t_type, set())
            for cand_v in vehicles_map.values():
                if (
                    cand_v.get("operational_status") == OperationalStatus.ACTIVE.value
                    and int(cand_v.get("capacity", 0)) >= needed_cap
                    and cand_v["_id"] not in busy_v
                ):
                    recommended_vehicles.append({
                        "id": str(cand_v["_id"]),
                        "registration_number": cand_v.get("registration_number"),
                        "capacity": cand_v.get("capacity", 0),
                    })
                    if len(recommended_vehicles) >= 3:
                        break
            busy_d = booked_drivers_by_type.get(t_type, set()) | proposed_driver_seen.get(t_type, set())
            for cand_d in drivers_map.values():
                if (
                    cand_d.get("account_status") == AccountStatus.ACTIVE.value
                    and cand_d.get("availability_status") not in (
                        DriverAvailabilityStatus.ON_LEAVE.value,
                        DriverAvailabilityStatus.INACTIVE.value,
                    )
                    and (not cand_d.get("license_expiry") or str(cand_d["license_expiry"])[:10] >= today_str)
                    and cand_d["_id"] not in busy_d
                ):
                    recommended_drivers.append({
                        "id": str(cand_d["_id"]),
                        "full_name": cand_d.get("full_name"),
                        "license_expiry": cand_d.get("license_expiry"),
                    })
                    if len(recommended_drivers) >= 3:
                        break

        item = {
            "vehicle_id": str(v_oid),
            "vehicle_registration": (veh or {}).get("registration_number"),
            "vehicle_capacity": (veh or {}).get("capacity", 0),
            "is_substituted_vehicle": grp["is_substituted_vehicle"],
            "driver_id": str(drv["_id"]) if drv else None,
            "driver_name": drv.get("full_name") if drv else None,
            "route_id": str(r_oid),
            "route_name": (rte or {}).get("route_name"),
            "trip_type": t_type,
            "eligible_count": len(grp["eligible_students"]),
            "excluded_count": len(grp["excluded_students"]),
            "already_generated": bool(existing),
            "existing_trip_status": existing.get("status") if existing else None,
            "issues": trip_issues,
            "conflict_details": conflict_details,
            "recommended_vehicles": recommended_vehicles,
            "recommended_drivers": recommended_drivers,
            "can_generate": len(trip_issues) == 0 and not existing and len(grp["eligible_students"]) > 0,
            "eligible_students": grp["eligible_students"],
            "excluded_students": grp["excluded_students"],
        }
        if trip_issues:
            exceptions.append(item)
        proposed_trips.append(item)

    return {
        "date": target_date,
        "is_working_day": working_ok,
        "day_reason": day_reason,
        "proposed_trips": proposed_trips,
        "exceptions": exceptions,
        "warnings": warnings,
    }


HARD_BLOCKERS = {"VEHICLE_UNAVAILABLE", "DRIVER_UNAVAILABLE", "DRIVER_LICENSE_EXPIRED"}


async def generate_trips_from_assignments(
    school_id: str,
    target_date: str,
    actor: UserMeOut,
    force: bool = False,
    allow_override: bool = False,
    override_reason: Optional[str] = None,
) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    preview = await preview_trips_for_date(school_id, target_date, force=force)
    if not preview["is_working_day"] and not force:
        return {
            "date": target_date,
            "created_count": 0,
            "skipped_duplicate": 0,
            "exceptions_count": 0,
            "reason": preview["day_reason"],
            "exceptions": [],
        }

    now = datetime.now(timezone.utc)
    created_count = 0
    skipped_duplicate = 0

    for item in preview["proposed_trips"]:
        if item["already_generated"]:
            skipped_duplicate += 1
            continue
        has_hard_blocker = any(code in HARD_BLOCKERS for code in item["issues"])
        overridden = False
        if not item["can_generate"]:
            if allow_override and not has_hard_blocker and item["driver_id"] and item["eligible_count"] > 0:
                overridden = True
            else:
                continue

        v_oid = ObjectId(item["vehicle_id"])
        d_oid = ObjectId(item["driver_id"])
        r_oid = ObjectId(item["route_id"])
        start_time = "07:30" if item["trip_type"] == TripType.MORNING_PICKUP.value else "14:30"

        stops = await db.route_stops.find({"route_id": r_oid, "school_id": sid}).sort("sequence_number", 1).to_list(100)
        upcoming_stop_id = stops[0]["_id"] if stops else None

        trip_doc = {
            "school_id": sid,
            "vehicle_id": v_oid,
            "driver_id": d_oid,
            "route_id": r_oid,
            "trip_type": item["trip_type"],
            "scheduled_date": target_date,
            "scheduled_start_time": start_time,
            "expected_completion_time": None,
            "actual_start_time": None,
            "actual_completion_time": None,
            "status": TripStatus.READY.value,
            "is_active_instance": True,
            "generated_by": "ASSIGNMENT_AUTOMATION",
            "deviation_status": "NORMAL",
            "arrived_stop_ids": [],
            "completed_stop_ids": [],
            "current_stop_id": None,
            "upcoming_stop_id": upcoming_stop_id,
            "created_by": ObjectId(actor.id) if ObjectId.is_valid(actor.id) else None,
            "created_at": now,
            "updated_at": now,
        }
        try:
            res = await db.trips.insert_one(trip_doc)
        except DuplicateKeyError:
            skipped_duplicate += 1
            continue

        trip_oid = res.inserted_id
        created_count += 1

        # Initialize roster for both eligible (EXPECTED) and parent-cancelled (NOT_EXPECTED)
        stop_ids = [ObjectId(s["stop_id"]) for s in item["eligible_students"] + item["excluded_students"] if s.get("stop_id")]
        stops_map: Dict[ObjectId, dict] = {}
        if stop_ids:
            async for stp in db.route_stops.find({"_id": {"$in": stop_ids}}):
                stops_map[stp["_id"]] = stp

        attendance_docs = []
        for s_entry, status_val, note_val in [
            *[(s, AttendanceStatus.EXPECTED.value, None) for s in item["eligible_students"]],
            *[(s, AttendanceStatus.NOT_EXPECTED.value, "Parent marked not travelling") for s in item["excluded_students"]],
        ]:
            stp_oid = ObjectId(s_entry["stop_id"]) if s_entry.get("stop_id") else None
            stp = stops_map.get(stp_oid) if stp_oid else None
            attendance_docs.append(
                {
                    "school_id": sid,
                    "trip_id": trip_oid,
                    "student_id": ObjectId(s_entry["student_id"]),
                    "student_name": s_entry["full_name"],
                    "admission_number": s_entry.get("admission_number"),
                    "class_name": s_entry.get("class_name"),
                    "division": s_entry.get("division"),
                    "stop_id": stp_oid,
                    "stop_name": stp.get("stop_name") if stp else None,
                    "stop_address": stp.get("address") if stp else None,
                    "status": status_val,
                    "boarded_at": None,
                    "dropped_off_at": None,
                    "marked_at": None,
                    "note": note_val,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        if attendance_docs:
            await db.trip_attendance.insert_many(attendance_docs, ordered=False)

        await record_audit_log(
            action="TRIP_AUTO_GENERATED_OVERRIDE" if overridden else "TRIP_AUTO_GENERATED",
            entity_type="trip",
            entity_id=str(trip_oid),
            actor_id=actor.id,
            actor_role=actor.role.value,
            school_id=school_id,
            metadata={
                "date": target_date,
                "trip_type": item["trip_type"],
                "eligible": item["eligible_count"],
                "overridden_issues": item["issues"] if overridden else [],
                "override_reason": override_reason if overridden else None,
            },
        )

    return {
        "date": target_date,
        "created_count": created_count,
        "skipped_duplicate": skipped_duplicate,
        "exceptions_count": len(preview["exceptions"]),
        "exceptions": preview["exceptions"],
    }

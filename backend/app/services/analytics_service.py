import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional
from bson import ObjectId
from app.core.config import get_settings
from app.database.mongodb import get_database
from app.models.enums import (
    AccountStatus,
    AllocationStatus,
    AttendanceStatus,
    EmergencyStatus,
    OperationalStatus,
    RouteDeviationStatus,
    TripStatus,
)


def _date_bounds(start_date: Optional[str], end_date: Optional[str]) -> tuple[str, str]:
    today = datetime.now(timezone.utc).date()
    s = start_date or (today - timedelta(days=30)).isoformat()
    e = end_date or today.isoformat()
    return s, e


async def get_analytics_overview(
    school_id: str, start_date: Optional[str] = None, end_date: Optional[str] = None
) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    s_date, e_date = _date_bounds(start_date, end_date)
    settings = get_settings()
    now = datetime.now(timezone.utc)

    total_allocated_students = await db.student_transport_allocations.count_documents(
        {"school_id": sid, "allocation_status": AllocationStatus.ACTIVE.value}
    )
    total_vehicles = await db.vehicles.count_documents({"school_id": sid})
    active_vehicles = await db.vehicles.count_documents(
        {"school_id": sid, "operational_status": OperationalStatus.ACTIVE.value}
    )
    active_drivers = await db.drivers.count_documents(
        {"school_id": sid, "account_status": AccountStatus.ACTIVE.value}
    )

    trip_filter = {"school_id": sid, "scheduled_date": {"$gte": s_date, "$lte": e_date}}
    trips = await db.trips.find(trip_filter).to_list(1000)
    trip_ids = [t["_id"] for t in trips]

    completed_trips = sum(1 for t in trips if t.get("status") == TripStatus.COMPLETED.value)
    cancelled_trips = sum(1 for t in trips if t.get("status") == TripStatus.CANCELLED.value)
    in_progress_trips = sum(1 for t in trips if t.get("status") == TripStatus.IN_PROGRESS.value)
    deviated_trips = sum(1 for t in trips if t.get("deviation_status") == RouteDeviationStatus.DEVIATED.value)

    # Delay check: actual_start_time > scheduled_start_time + 10m where both exist
    delayed_trips = 0
    for t in trips:
        if t.get("actual_start_time") and t.get("scheduled_date") and t.get("scheduled_start_time"):
            try:
                sched_dt = datetime.fromisoformat(f"{t['scheduled_date']}T{t['scheduled_start_time']}:00+00:00")
                act_dt = t["actual_start_time"]
                if act_dt.tzinfo is None:
                    act_dt = act_dt.replace(tzinfo=timezone.utc)
                if (act_dt - sched_dt).total_seconds() > 600:
                    delayed_trips += 1
            except ValueError:
                pass

    att_counts = {"boarded": 0, "dropped_off": 0, "absent": 0, "expected": 0, "exception": 0, "total": 0}
    if trip_ids:
        att_docs = await db.trip_attendance.find({"school_id": sid, "trip_id": {"$in": trip_ids}}, {"status": 1}).to_list(5000)
        for a in att_docs:
            att_counts["total"] += 1
            st = a.get("status")
            if st == AttendanceStatus.BOARDED.value:
                att_counts["boarded"] += 1
            elif st == AttendanceStatus.DROPPED_OFF.value:
                att_counts["dropped_off"] += 1
            elif st in (AttendanceStatus.ABSENT.value, AttendanceStatus.NOT_BOARDED.value):
                att_counts["absent"] += 1
            elif st == AttendanceStatus.EXCEPTION.value:
                att_counts["exception"] += 1
            else:
                att_counts["expected"] += 1

    # GPS reliability across active vehicles
    live_docs = await db.vehicle_live_locations.find({"school_id": sid}).to_list(200)
    live_fresh = 0
    for loc in live_docs:
        rec = loc.get("recorded_at")
        if rec:
            if rec.tzinfo is None:
                rec = rec.replace(tzinfo=timezone.utc)
            if (now - rec).total_seconds() <= settings.GPS_STALE_LIVE_SECONDS:
                live_fresh += 1

    # Emergencies in date window
    s_dt = datetime.fromisoformat(f"{s_date}T00:00:00+00:00")
    e_dt = datetime.fromisoformat(f"{e_date}T23:59:59+00:00")
    emergencies = await db.emergency_events.find(
        {"school_id": sid, "created_at": {"$gte": s_dt, "$lte": e_dt}}, {"status": 1}
    ).to_list(500)
    open_emerg = sum(
        1
        for e in emergencies
        if e.get("status") in (EmergencyStatus.OPEN.value, EmergencyStatus.ACKNOWLEDGED.value, EmergencyStatus.INVESTIGATING.value)
    )
    resolved_emerg = sum(
        1 for e in emergencies if e.get("status") in (EmergencyStatus.RESOLVED.value, EmergencyStatus.CLOSED.value)
    )

    return {
        "date_range": {"start_date": s_date, "end_date": e_date},
        "fleet": {
            "total_allocated_students": total_allocated_students,
            "total_vehicles": total_vehicles,
            "active_vehicles": active_vehicles,
            "active_drivers": active_drivers,
        },
        "trips": {
            "total": len(trips),
            "completed": completed_trips,
            "cancelled": cancelled_trips,
            "in_progress": in_progress_trips,
            "deviated": deviated_trips,
            "delayed": delayed_trips,
        },
        "attendance": att_counts,
        "gps_reliability": {
            "active_vehicles": active_vehicles,
            "vehicles_live": live_fresh,
            "vehicles_stale_or_offline": max(0, active_vehicles - live_fresh),
        },
        "emergencies": {
            "total": len(emergencies),
            "open": open_emerg,
            "resolved": resolved_emerg,
        },
    }


async def get_vehicle_utilization_report(school_id: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> list[dict]:
    db = get_database()
    sid = ObjectId(school_id)
    s_date, e_date = _date_bounds(start_date, end_date)
    vehicles = await db.vehicles.find({"school_id": sid}).to_list(200)
    rows = []
    for v in vehicles:
        v_oid = v["_id"]
        alloc_count = await db.student_transport_allocations.count_documents(
            {"school_id": sid, "vehicle_id": v_oid, "allocation_status": AllocationStatus.ACTIVE.value}
        )
        trips_total = await db.trips.count_documents(
            {"school_id": sid, "vehicle_id": v_oid, "scheduled_date": {"$gte": s_date, "$lte": e_date}}
        )
        trips_completed = await db.trips.count_documents(
            {
                "school_id": sid,
                "vehicle_id": v_oid,
                "scheduled_date": {"$gte": s_date, "$lte": e_date},
                "status": TripStatus.COMPLETED.value,
            }
        )
        cap = max(1, int(v.get("capacity", 1)))
        rows.append(
            {
                "vehicle_id": str(v_oid),
                "registration_number": v["registration_number"],
                "vehicle_type": v["vehicle_type"],
                "capacity": cap,
                "allocated_students": alloc_count,
                "utilization_percent": round((alloc_count / cap) * 100, 1),
                "trips_scheduled": trips_total,
                "trips_completed": trips_completed,
            }
        )
    return rows


async def get_route_performance_report(school_id: str, start_date: Optional[str] = None, end_date: Optional[str] = None) -> list[dict]:
    db = get_database()
    sid = ObjectId(school_id)
    s_date, e_date = _date_bounds(start_date, end_date)
    routes = await db.routes.find({"school_id": sid}).to_list(200)
    rows = []
    for r in routes:
        r_oid = r["_id"]
        trips = await db.trips.find(
            {"school_id": sid, "route_id": r_oid, "scheduled_date": {"$gte": s_date, "$lte": e_date}}
        ).to_list(500)
        rows.append(
            {
                "route_id": str(r_oid),
                "route_name": r["route_name"],
                "route_type": r["route_type"],
                "stop_count": len(r.get("ordered_stop_ids", [])),
                "trips_total": len(trips),
                "trips_completed": sum(1 for t in trips if t.get("status") == TripStatus.COMPLETED.value),
                "deviations": sum(1 for t in trips if t.get("deviation_status") == RouteDeviationStatus.DEVIATED.value),
            }
        )
    return rows


async def export_report_csv(
    school_id: str,
    report_type: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> str:
    db = get_database()
    sid = ObjectId(school_id)
    s_date, e_date = _date_bounds(start_date, end_date)
    buf = io.StringIO()
    writer = csv.writer(buf)

    if report_type == "vehicles":
        writer.writerow(["Registration", "Type", "Capacity", "Allocated Students", "Utilization %", "Trips Scheduled", "Trips Completed"])
        for row in await get_vehicle_utilization_report(school_id, s_date, e_date):
            writer.writerow([
                row["registration_number"], row["vehicle_type"], row["capacity"],
                row["allocated_students"], row["utilization_percent"],
                row["trips_scheduled"], row["trips_completed"],
            ])
    elif report_type == "routes":
        writer.writerow(["Route Name", "Type", "Stops", "Total Trips", "Completed Trips", "Deviations"])
        for row in await get_route_performance_report(school_id, s_date, e_date):
            writer.writerow([
                row["route_name"], row["route_type"], row["stop_count"],
                row["trips_total"], row["trips_completed"], row["deviations"],
            ])
    elif report_type == "incidents":
        s_dt = datetime.fromisoformat(f"{s_date}T00:00:00+00:00")
        e_dt = datetime.fromisoformat(f"{e_date}T23:59:59+00:00")
        docs = await db.emergency_events.find(
            {"school_id": sid, "created_at": {"$gte": s_dt, "$lte": e_dt}}
        ).sort("created_at", -1).to_list(1000)
        writer.writerow(["Created At", "Source", "Reporter", "Category", "Severity", "Status", "Vehicle", "Student", "Description"])
        for d in docs:
            writer.writerow([
                d["created_at"].isoformat(), d["source_role"], d["reported_by_name"],
                d["category"], d["severity"], d["status"],
                d.get("vehicle_registration") or "", d.get("student_name") or "", d.get("description") or "",
            ])
    else:
        # Default: trips report
        docs = await db.trips.find(
            {"school_id": sid, "scheduled_date": {"$gte": s_date, "$lte": e_date}}
        ).sort("scheduled_date", -1).to_list(1000)
        writer.writerow(["Date", "Start Time", "Trip Type", "Status", "Deviation Status", "Vehicle ID", "Route ID"])
        for d in docs:
            writer.writerow([
                d["scheduled_date"], d["scheduled_start_time"], d["trip_type"],
                d["status"], d.get("deviation_status", "NORMAL"),
                str(d["vehicle_id"]), str(d["route_id"]),
            ])

    return buf.getvalue()

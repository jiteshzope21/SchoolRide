"""Benchmark trip preview & generation for 100, 500, and 1,000 students (mongomock-motor)."""
import asyncio
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.database.mongodb import mongo_manager
from app.models.enums import AccountStatus, UserRole
from app.schemas.auth import UserMeOut
from app.services.trip_generation_service import generate_trips_from_assignments, preview_trips_for_date


async def run_bench(n_students: int):
    client = AsyncMongoMockClient()
    db = client["schoolride_bench"]
    mongo_manager.client = client
    mongo_manager.db = db
    now = datetime.now(timezone.utc)
    today_str = "2026-12-21"  # Monday

    sid = (await db.schools.insert_one({"name": f"Bench {n_students}", "configuration": {"working_days": ["MON", "TUE", "WED", "THU", "FRI"]}})).inserted_id
    num_buses = max(1, n_students // 25)
    vehicles, m_routes, a_routes = [], [], []
    for b in range(num_buses):
        v_id = (await db.vehicles.insert_one({"school_id": sid, "registration_number": f"B-{b}", "capacity": 30, "operational_status": "ACTIVE"})).inserted_id
        d_id = (await db.drivers.insert_one({"school_id": sid, "full_name": f"D-{b}", "account_status": "ACTIVE", "availability_status": "ASSIGNED"})).inserted_id
        await db.vehicles.update_one({"_id": v_id}, {"$set": {"assigned_driver_id": d_id}})
        mr = (await db.routes.insert_one({"school_id": sid, "route_name": f"MR-{b}", "status": "ACTIVE"})).inserted_id
        ar = (await db.routes.insert_one({"school_id": sid, "route_name": f"AR-{b}", "status": "ACTIVE"})).inserted_id
        vehicles.append(v_id)
        m_routes.append(mr)
        a_routes.append(ar)

    for i in range(n_students):
        b = i % num_buses
        st_id = (await db.students.insert_one({"school_id": sid, "admission_number": f"S-{i}", "full_name": f"Student {i}", "class_name": "5", "division": "A", "account_status": "ACTIVE"})).inserted_id
        await db.student_transport_allocations.insert_one({
            "school_id": sid, "student_id": st_id, "vehicle_id": vehicles[b],
            "morning_route_id": m_routes[b], "afternoon_route_id": a_routes[b],
            "allocation_status": "ACTIVE", "morning_enabled": True, "afternoon_enabled": True,
            "recurrence_pattern": "SCHOOL_WORKING_DAY", "created_at": now,
        })

    actor = UserMeOut(id=str(ObjectId()), school_id=str(sid), role=UserRole.SCHOOL_ADMIN, full_name="Bench", account_status=AccountStatus.ACTIVE)

    t0 = time.perf_counter()
    prev = await preview_trips_for_date(str(sid), today_str)
    t_prev = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    gen = await generate_trips_from_assignments(str(sid), today_str, actor)
    t_gen = (time.perf_counter() - t1) * 1000

    print(f"students={n_students} buses={num_buses} preview_ms={t_prev:.1f} generate_ms={t_gen:.1f} trips_created={gen['created_count']} proposed={len(prev['proposed_trips'])}")


async def main():
    for n in (100, 500, 1000):
        await run_bench(n)


if __name__ == "__main__":
    asyncio.run(main())

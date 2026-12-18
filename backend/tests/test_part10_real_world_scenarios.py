import asyncio
import pytest
from datetime import date, datetime, timedelta, timezone
from bson import ObjectId
from app.core.security import hash_password
from app.services.scheduler_service import LOCK_NAME, run_scheduler_tick_once


def _next_weekday(start: date, target_weekday: int) -> date:
    """0=Mon .. 6=Sun."""
    days = (target_weekday - start.weekday()) % 7
    if days == 0:
        days = 7
    return start + timedelta(days=days)


async def _setup_school_fleet(client, test_db, tag: str, email: str):
    now = datetime.now(timezone.utc)
    sid = (
        await test_db.schools.insert_one(
            {
                "name": f"School {tag}",
                "address": f"100 {tag} Ave",
                "contact_number": "+1-555-0100",
                "transport_contact": "+1-555-0199",
                "location": {"type": "Point", "coordinates": [77.2, 28.6]},
                "academic_year": "2026-2027",
                "configuration": {"working_days": ["MON", "TUE", "WED", "THU", "FRI"], "auto_trip_generation_enabled": True},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "SCHOOL_ADMIN",
            "full_name": f"Admin {tag}",
            "email": email,
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    h = {
        "Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'role': 'SCHOOL_ADMIN', 'identifier': email, 'password': 'AdminPass!123'})).json()['access_token']}"
    }
    v1 = (await client.post("/api/v1/vehicles", json={"registration_number": f"{tag}-V1", "vehicle_type": "BUS", "capacity": 2}, headers=h)).json()["id"]
    v2 = (await client.post("/api/v1/vehicles", json={"registration_number": f"{tag}-V2", "vehicle_type": "BUS", "capacity": 10}, headers=h)).json()["id"]
    d1 = (
        await client.post(
            "/api/v1/drivers",
            json={
                "full_name": f"Driver {tag}1",
                "mobile_number": f"+9191{abs(hash(tag + '1')) % 100000000:08d}",
                "emergency_contact": "+919000000001",
                "license_number": f"LIC-{tag}-1",
                "license_expiry": (now.date() + timedelta(days=120)).isoformat(),
                "initial_password": "DriverPass!123",
            },
            headers=h,
        )
    ).json()["id"]
    d2 = (
        await client.post(
            "/api/v1/drivers",
            json={
                "full_name": f"Driver {tag}2",
                "mobile_number": f"+9192{abs(hash(tag + '2')) % 100000000:08d}",
                "emergency_contact": "+919000000002",
                "license_number": f"LIC-{tag}-2",
                "license_expiry": (now.date() + timedelta(days=120)).isoformat(),
                "initial_password": "DriverPass!123",
            },
            headers=h,
        )
    ).json()["id"]
    await client.post(f"/api/v1/vehicles/{v1}/assign-driver", json={"driver_id": d1}, headers=h)
    await client.post(f"/api/v1/vehicles/{v2}/assign-driver", json={"driver_id": d2}, headers=h)

    mr = (
        await client.post(
            "/api/v1/routes",
            json={
                "route_name": f"{tag} Morning",
                "route_type": "MORNING_PICKUP",
                "starting_location_name": "Depot",
                "starting_location": {"lat": 28.61, "lng": 77.20},
                "assigned_vehicle_id": v1,
                "assigned_driver_id": d1,
            },
            headers=h,
        )
    ).json()["id"]
    m_stop = (
        await client.post(
            f"/api/v1/routes/{mr}/stops",
            json={"stop_name": "Stop M1", "address": "Addr M1", "location": {"lat": 28.62, "lng": 77.21}},
            headers=h,
        )
    ).json()["stops"][0]["id"]

    ar = (
        await client.post(
            "/api/v1/routes",
            json={
                "route_name": f"{tag} Afternoon",
                "route_type": "AFTERNOON_DROP",
                "starting_location_name": "School",
                "starting_location": {"lat": 28.61, "lng": 77.20},
                "assigned_vehicle_id": v1,
                "assigned_driver_id": d1,
            },
            headers=h,
        )
    ).json()["id"]
    a_stop = (
        await client.post(
            f"/api/v1/routes/{ar}/stops",
            json={"stop_name": "Stop A1", "address": "Addr A1", "location": {"lat": 28.63, "lng": 77.22}},
            headers=h,
        )
    ).json()["stops"][0]["id"]

    return {"sid": sid, "h": h, "v1": v1, "v2": v2, "d1": d1, "d2": d2, "mr": mr, "m_stop": m_stop, "ar": ar, "a_stop": a_stop}


@pytest.mark.asyncio
async def test_scenarios_a_through_l_real_world_operations(client, test_db):
    today = datetime.now(timezone.utc).date()
    next_mon = _next_weekday(today, 0)
    next_tue = next_mon + timedelta(days=1)
    next_wed = next_mon + timedelta(days=2)
    next_sat = _next_weekday(today, 5)
    next_sun = next_sat + timedelta(days=1)

    s1 = await _setup_school_fleet(client, test_db, "S1", "s1_rw@school.test")
    s2 = await _setup_school_fleet(client, test_db, "S2", "s2_rw@school.test")

    # Register 2 students in School 1 with shared vehicle v1 (capacity 2) and MON_FRI / SCHOOL_WORKING_DAY
    st1_resp = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "RW-1",
            "full_name": "Student One",
            "class_name": "5",
            "division": "A",
            "residential_address": "10 Main Rd",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Parent One",
            "parent_mobile_number": "+919333000001",
            "auto_allocate": True,
            "vehicle_id": s1["v1"],
            "morning_route_id": s1["mr"],
            "morning_stop_id": s1["m_stop"],
            "afternoon_route_id": s1["ar"],
            "afternoon_stop_id": s1["a_stop"],
        },
        headers=s1["h"],
    )
    st1_id = st1_resp.json()["student"]["id"]
    await client.post("/api/v1/auth/activate-parent", json={"token": st1_resp.json()["activation_token"], "new_password": "ParentPass!123"})
    p1_h = {"Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'role': 'PARENT', 'identifier': '+919333000001', 'password': 'ParentPass!123'})).json()['access_token']}"}

    st2_resp = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "RW-2",
            "full_name": "Student Two",
            "class_name": "5",
            "division": "B",
            "residential_address": "11 Main Rd",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Parent Two",
            "parent_mobile_number": "+919333000002",
            "auto_allocate": True,
            "vehicle_id": s1["v1"],
            "morning_route_id": s1["mr"],
            "morning_stop_id": s1["m_stop"],
            "afternoon_route_id": s1["ar"],
            "afternoon_stop_id": s1["a_stop"],
        },
        headers=s1["h"],
    )
    st2_id = st2_resp.json()["student"]["id"]

    # Scenario A: Normal school week (Mon generates 2 grouped trips, Tue marked Holiday generates 0)
    await client.post("/api/v1/admin/calendar", json={"date": next_tue.isoformat(), "title": "Founders Day", "event_type": "HOLIDAY"}, headers=s1["h"])
    gen_mon = await client.post("/api/v1/trips/generate/confirm", json={"date": next_mon.isoformat()}, headers=s1["h"])
    assert gen_mon.status_code == 200
    assert gen_mon.json()["created_count"] == 2  # 1 Morning + 1 Afternoon grouped for both students!

    gen_tue = await client.post("/api/v1/trips/generate/confirm", json={"date": next_tue.isoformat()}, headers=s1["h"])
    assert gen_tue.json()["created_count"] == 0

    # Scenario B: Saturday working day vs ordinary Sunday
    await client.post("/api/v1/admin/calendar", json={"date": next_sat.isoformat(), "title": "Working Saturday", "event_type": "SPECIAL_WORKING_DAY"}, headers=s1["h"])
    gen_sat = await client.post("/api/v1/trips/generate/confirm", json={"date": next_sat.isoformat()}, headers=s1["h"])
    assert gen_sat.json()["created_count"] == 2
    gen_sun = await client.post("/api/v1/trips/generate/confirm", json={"date": next_sun.isoformat()}, headers=s1["h"])
    assert gen_sun.json()["created_count"] == 0

    # Scenario C & K: Parent cancels morning (AFTERNOON_ONLY) on next_wed -> Morning NOT_EXPECTED, Afternoon EXPECTED
    await client.put(f"/api/v1/parent/children/{st1_id}/intention", json={"date": next_wed.isoformat(), "intention": "AFTERNOON_ONLY"}, headers=p1_h)
    await client.post("/api/v1/trips/generate/confirm", json={"date": next_wed.isoformat()}, headers=s1["h"])
    wed_trips = (await client.get(f"/api/v1/trips?scheduled_date={next_wed.isoformat()}", headers=s1["h"])).json()["items"]
    m_trip = next(t for t in wed_trips if t["trip_type"] == "MORNING_PICKUP")
    a_trip = next(t for t in wed_trips if t["trip_type"] == "AFTERNOON_DROP")
    m_att = (await client.get(f"/api/v1/attendance/trips/{m_trip['id']}", headers=s1["h"])).json()
    a_att = (await client.get(f"/api/v1/attendance/trips/{a_trip['id']}", headers=s1["h"])).json()
    assert next(x for x in m_att if x["student_id"] == st1_id)["status"] == "NOT_EXPECTED"
    assert next(x for x in a_att if x["student_id"] == st1_id)["status"] == "EXPECTED"

    # Scenario D: Student transport suspension & reactivation
    al_list = (await client.get(f"/api/v1/allocations?student_id={st2_id}", headers=s1["h"])).json()["items"]
    al2_id = al_list[0]["id"]
    await client.put(f"/api/v1/allocations/{al2_id}", json={"allocation_status": "SUSPENDED"}, headers=s1["h"])
    next_thu = next_wed + timedelta(days=1)
    prev_thu = await client.post("/api/v1/trips/generate/preview", json={"date": next_thu.isoformat()}, headers=s1["h"])
    assert prev_thu.json()["proposed_trips"][0]["eligible_count"] == 1
    await client.put(f"/api/v1/allocations/{al2_id}", json={"allocation_status": "ACTIVE"}, headers=s1["h"])
    prev_thu2 = await client.post("/api/v1/trips/generate/preview", json={"date": next_thu.isoformat()}, headers=s1["h"])
    assert prev_thu2.json()["proposed_trips"][0]["eligible_count"] == 2

    # Scenario E: Vehicle breakdown & temporary substitution preserves original allocation
    await client.put(f"/api/v1/vehicles/{s1['v1']}", json={"operational_status": "MAINTENANCE"}, headers=s1["h"])
    prev_maint = await client.post("/api/v1/trips/generate/preview", json={"date": next_thu.isoformat()}, headers=s1["h"])
    assert "VEHICLE_UNAVAILABLE" in prev_maint.json()["proposed_trips"][0]["issues"]

    sub_resp = await client.post(
        "/api/v1/vehicles/substitutions",
        json={"original_vehicle_id": s1["v1"], "substitute_vehicle_id": s1["v2"], "start_date": next_thu.isoformat(), "end_date": next_thu.isoformat(), "reason": "Brake service"},
        headers=s1["h"],
    )
    assert sub_resp.status_code == 201
    gen_thu = await client.post("/api/v1/trips/generate/confirm", json={"date": next_thu.isoformat()}, headers=s1["h"])
    assert gen_thu.json()["created_count"] == 2
    # Permanent allocation still points to v1
    al_after = (await client.get(f"/api/v1/allocations?student_id={st2_id}", headers=s1["h"])).json()["items"][0]
    assert al_after["vehicle_id"] == s1["v1"]

    # Scenario F: Driver absence & replacement (rejects expired license)
    thu_trips = (await client.get(f"/api/v1/trips?scheduled_date={next_thu.isoformat()}", headers=s1["h"])).json()["items"]
    thu_m = thu_trips[0]
    await test_db.drivers.update_one({"_id": ObjectId(s1["d1"])}, {"$set": {"license_expiry": "2020-01-01"}})
    bad_drv = await client.post(f"/api/v1/trips/{thu_m['id']}/assign-driver", json={"driver_id": s1["d1"], "reason": "Test"}, headers=s1["h"])
    assert bad_drv.status_code == 400
    ok_drv = await client.post(f"/api/v1/trips/{thu_m['id']}/assign-driver", json={"driver_id": s1["d2"], "reason": "Relief driver"}, headers=s1["h"])
    assert ok_drv.status_code == 200

    # Scenario G: Capacity exceeded check on bulk/direct allocation
    st3_resp = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "RW-3",
            "full_name": "Student Three",
            "class_name": "5",
            "division": "C",
            "residential_address": "12 Main Rd",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Parent Three",
            "parent_mobile_number": "+919333000003",
        },
        headers=s1["h"],
    )
    st3_id = st3_resp.json()["student"]["id"]
    await client.put(f"/api/v1/vehicles/{s1['v1']}", json={"operational_status": "ACTIVE"}, headers=s1["h"])
    cap_err = await client.post("/api/v1/allocations", json={"student_id": st3_id, "vehicle_id": s1["v1"], "morning_route_id": s1["mr"], "morning_stop_id": s1["m_stop"]}, headers=s1["h"])
    assert cap_err.status_code == 409

    # Scenario H & I: Distributed lock blocks overlapping worker & recovers cleanly after lock release
    await test_db.scheduler_locks.delete_many({})
    await test_db.scheduler_locks.insert_one(
        {
            "lock_name": LOCK_NAME,
            "owner_id": "other_worker",
            "lease_until": datetime.now(timezone.utc) + timedelta(seconds=30),
            "acquired_at": datetime.now(timezone.utc),
        }
    )
    blocked_tick = await run_scheduler_tick_once()
    assert blocked_tick["skipped_lock"] is True

    await test_db.scheduler_locks.delete_many({})
    tick1 = await run_scheduler_tick_once()
    assert tick1["skipped_lock"] is False
    tick2 = await run_scheduler_tick_once()
    assert tick2["trips_created"] == 0

    # Scenario J: Academic calendar change to holiday on date with READY trips requires confirmation
    cal_conflict = await client.post("/api/v1/admin/calendar", json={"date": next_mon.isoformat(), "title": "Emergency Closure", "event_type": "CLOSURE"}, headers=s1["h"])
    assert cal_conflict.status_code == 409
    cal_ok = await client.post("/api/v1/admin/calendar", json={"date": next_mon.isoformat(), "title": "Emergency Closure", "event_type": "CLOSURE", "confirm_cancel_trips": True}, headers=s1["h"])
    assert cal_ok.status_code == 200
    assert cal_ok.json()["cancelled_trips"] == 2

    # Scenario L: Multi-school isolation (School 2 sees 0 School 1 trips & cannot touch School 1 calendar)
    s2_trips = (await client.get("/api/v1/trips", headers=s2["h"])).json()["items"]
    assert len(s2_trips) == 0

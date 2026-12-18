import pytest
from datetime import datetime, timedelta, timezone
from bson import ObjectId
from app.core.security import hash_password
from app.services.scheduler_service import run_scheduler_tick_once


@pytest.mark.asyncio
async def test_not_expected_vs_not_boarded_cutoff_and_admin_override(client, test_db):
    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()

    # School with morning cutoff already passed ("00:00") for one test, and open for another
    s_res = await test_db.schools.insert_one(
        {
            "name": "Audit School 1",
            "address": "100 Main St",
            "contact_number": "+1-555-0100",
            "transport_contact": "+1-555-0199",
            "location": {"type": "Point", "coordinates": [77.209, 28.6139]},
            "academic_year": "2026-2027",
            "configuration": {},
            "created_at": now,
            "updated_at": now,
        }
    )
    sid = s_res.inserted_id
    await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "SCHOOL_ADMIN",
            "full_name": "Audit Admin",
            "email": "audit_admin@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "audit_admin@school.test", "password": "AdminPass!123"},
    )
    h_adm = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    v_id = (await client.post("/api/v1/vehicles", json={"registration_number": "AUD-BUS-1", "vehicle_type": "BUS", "capacity": 20}, headers=h_adm)).json()["id"]
    d_id = (
        await client.post(
            "/api/v1/drivers",
            json={
                "full_name": "Audit Driver",
                "mobile_number": "+919555111222",
                "emergency_contact": "+919555111000",
                "license_number": "LIC-AUD-1",
                "license_expiry": (now.date() + timedelta(days=90)).isoformat(),
                "initial_password": "DriverPass!123",
            },
            headers=h_adm,
        )
    ).json()["id"]
    await client.post(f"/api/v1/vehicles/{v_id}/assign-driver", json={"driver_id": d_id}, headers=h_adm)
    r_id = (
        await client.post(
            "/api/v1/routes",
            json={
                "route_name": "Audit Route",
                "route_type": "MORNING_PICKUP",
                "starting_location_name": "Depot",
                "starting_location": {"lat": 28.61, "lng": 77.20},
                "assigned_vehicle_id": v_id,
                "assigned_driver_id": d_id,
            },
            headers=h_adm,
        )
    ).json()["id"]
    stop_id = (
        await client.post(
            f"/api/v1/routes/{r_id}/stops",
            json={"stop_name": "Stop A", "address": "Stop A Addr", "location": {"lat": 28.62, "lng": 77.21}},
            headers=h_adm,
        )
    ).json()["stops"][0]["id"]

    st_resp = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "AUD-101",
            "full_name": "Aarav Audit",
            "class_name": "5",
            "division": "A",
            "residential_address": "10 Main Rd",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Nisha Audit",
            "parent_mobile_number": "+919555333444",
            "auto_allocate": True,
            "vehicle_id": v_id,
            "morning_route_id": r_id,
            "morning_stop_id": stop_id,
        },
        headers=h_adm,
    )
    st_id = st_resp.json()["student"]["id"]
    token = st_resp.json()["activation_token"]
    await client.post("/api/v1/auth/activate-parent", json={"token": token, "new_password": "ParentPass!123"})

    # Verify invitation token never appears in audit logs
    audit_hits = await test_db.audit_logs.count_documents({"metadata.activation_token": {"$exists": True}})
    assert audit_hits == 0

    p_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919555333444", "password": "ParentPass!123"},
    )
    h_parent = {"Authorization": f"Bearer {p_login.json()['access_token']}"}

    # 1. Parent marks NONE -> trip starts -> attendance row is NOT_EXPECTED (not NOT_BOARDED)
    int_resp = await client.put(
        f"/api/v1/parent/children/{st_id}/intention",
        json={"date": today_str, "intention": "NONE", "reason": "Family trip"},
        headers=h_parent,
    )
    assert int_resp.status_code == 200

    trip_resp = await client.post(
        "/api/v1/trips",
        json={
            "vehicle_id": v_id,
            "driver_id": d_id,
            "route_id": r_id,
            "trip_type": "MORNING_PICKUP",
            "scheduled_date": today_str,
            "scheduled_start_time": "07:30",
            "mark_ready": True,
        },
        headers=h_adm,
    )
    trip_id = trip_resp.json()["id"]
    await client.post(f"/api/v1/trips/{trip_id}/start", headers=h_adm)

    att_resp = await client.get(f"/api/v1/attendance/trips/{trip_id}", headers=h_adm)
    assert att_resp.status_code == 200
    assert att_resp.json()[0]["status"] == "NOT_EXPECTED"

    # 2. Cutoff enforcement: set morning cutoff to "00:00" -> parent blocked, admin override allowed
    await test_db.schools.update_one(
        {"_id": sid},
        {"$set": {"configuration.morning_intention_cutoff_hhmm": "00:00"}},
    )
    late_resp = await client.put(
        f"/api/v1/parent/children/{st_id}/intention",
        json={"date": today_str, "intention": "AFTERNOON_ONLY"},
        headers=h_parent,
    )
    assert late_resp.status_code == 400

    ovr_resp = await client.put(
        f"/api/v1/admin/transport-intentions/{st_id}",
        json={"date": today_str, "intention": "BOTH", "reason": "Admin override"},
        headers=h_adm,
    )
    assert ovr_resp.status_code == 200
    assert ovr_resp.json()["intention"] == "BOTH"


@pytest.mark.asyncio
async def test_autonomous_scheduler_tick_idempotency_and_cross_school_isolation(client, test_db):
    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()
    all_days = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]

    # Seed School A
    s1 = (
        await test_db.schools.insert_one(
            {
                "name": "Sched School 1",
                "address": "10 Main",
                "contact_number": "+1-555-0101",
                "transport_contact": "+1-555-0191",
                "location": {"type": "Point", "coordinates": [77.2, 28.6]},
                "academic_year": "2026-2027",
                "configuration": {},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    await test_db.users.insert_one(
        {
            "school_id": s1,
            "role": "SCHOOL_ADMIN",
            "full_name": "Sched Admin 1",
            "email": "sched1@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )

    # Seed School B for cross-school isolation check
    s2 = (
        await test_db.schools.insert_one(
            {
                "name": "Sched School 2",
                "address": "20 Main",
                "contact_number": "+1-555-0102",
                "transport_contact": "+1-555-0192",
                "location": {"type": "Point", "coordinates": [77.2, 28.6]},
                "academic_year": "2026-2027",
                "configuration": {},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    await test_db.users.insert_one(
        {
            "school_id": s2,
            "role": "SCHOOL_ADMIN",
            "full_name": "Sched Admin 2",
            "email": "sched2@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )

    h1 = {"Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'role': 'SCHOOL_ADMIN', 'identifier': 'sched1@school.test', 'password': 'AdminPass!123'})).json()['access_token']}"}
    h2 = {"Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'role': 'SCHOOL_ADMIN', 'identifier': 'sched2@school.test', 'password': 'AdminPass!123'})).json()['access_token']}"}

    # Create overdue OPEN emergency in School 1
    em_id = (
        await test_db.emergency_events.insert_one(
            {
                "school_id": s1,
                "source_role": "DRIVER",
                "reported_by_user_id": ObjectId(),
                "reported_by_name": "Driver X",
                "category": "BREAKDOWN",
                "severity": "HIGH",
                "status": "OPEN",
                "escalated": False,
                "notes_history": [],
                "created_at": now - timedelta(minutes=8),
                "updated_at": now - timedelta(minutes=8),
            }
        )
    ).inserted_id

    # Create recurring schedule in School 1
    v_id = (await client.post("/api/v1/vehicles", json={"registration_number": "SCH-1", "vehicle_type": "BUS", "capacity": 20}, headers=h1)).json()["id"]
    d_id = (
        await client.post(
            "/api/v1/drivers",
            json={
                "full_name": "Sched Driver",
                "mobile_number": "+919444111222",
                "emergency_contact": "+919444111000",
                "license_number": "LIC-SCH-1",
                "license_expiry": (now.date() + timedelta(days=5)).isoformat(),
                "initial_password": "DriverPass!123",
            },
            headers=h1,
        )
    ).json()["id"]
    await client.post(f"/api/v1/vehicles/{v_id}/assign-driver", json={"driver_id": d_id}, headers=h1)
    r_id = (
        await client.post(
            "/api/v1/routes",
            json={
                "route_name": "Sched Route",
                "route_type": "MORNING_PICKUP",
                "starting_location_name": "Depot",
                "starting_location": {"lat": 28.61, "lng": 77.20},
                "assigned_vehicle_id": v_id,
                "assigned_driver_id": d_id,
            },
            headers=h1,
        )
    ).json()["id"]
    stop_id = (
        await client.post(
            f"/api/v1/routes/{r_id}/stops",
            json={"stop_name": "Stop S1", "address": "Stop S1 Addr", "location": {"lat": 28.62, "lng": 77.21}},
            headers=h1,
        )
    ).json()["stops"][0]["id"]
    await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "SCH-101",
            "full_name": "Student S1",
            "class_name": "4",
            "division": "A",
            "residential_address": "10 Main",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Parent S1",
            "parent_mobile_number": "+919444333222",
            "auto_allocate": True,
            "vehicle_id": v_id,
            "morning_route_id": r_id,
            "morning_stop_id": stop_id,
        },
        headers=h1,
    )
    await client.post(
        "/api/v1/trips/schedules",
        json={
            "name": "Auto Morning",
            "trip_type": "MORNING_PICKUP",
            "vehicle_id": v_id,
            "driver_id": d_id,
            "route_id": r_id,
            "days_of_week": all_days,
            "scheduled_start_time": "07:30",
            "effective_from": today_str,
        },
        headers=h1,
    )

    # First autonomous tick
    res1 = await run_scheduler_tick_once()
    assert res1["escalated"] == 1
    assert res1["trips_created"] == 1
    assert res1["compliance_alerts"] >= 1

    # Second tick must be completely idempotent (no duplicate escalation or trip)
    res2 = await run_scheduler_tick_once()
    assert res2["escalated"] == 0
    assert res2["trips_created"] == 0

    # School 2 admin must NOT see School 1's emergency
    cross_em = await client.get(f"/api/v1/emergencies/{str(em_id)}", headers=h2)
    assert cross_em.status_code == 404

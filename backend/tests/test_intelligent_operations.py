import pytest
from datetime import datetime, timedelta, timezone
from bson import ObjectId
from app.core.security import hash_password
from app.services.eta_service import compute_trip_eta


async def _setup_school_and_actors(client, test_db):
    now = datetime.now(timezone.utc)
    s_res = await test_db.schools.insert_one(
        {
            "name": "IntelOps School",
            "address": "100 Innovation Blvd",
            "contact_number": "+1-555-0100",
            "transport_contact": "+1-555-0199",
            "location": {"type": "Point", "coordinates": [77.209, 28.6139]},
            "academic_year": "2026-2027",
            "configuration": {"timezone": "UTC"},
            "created_at": now,
            "updated_at": now,
        }
    )
    sid = s_res.inserted_id
    await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "SCHOOL_ADMIN",
            "full_name": "Admin IO",
            "email": "admin_io@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin_io@school.test", "password": "AdminPass!123"},
    )
    h_adm = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    v1 = (
        await client.post(
            "/api/v1/vehicles",
            json={"registration_number": "MH-12-IO01", "vehicle_type": "BUS", "capacity": 20},
            headers=h_adm,
        )
    ).json()
    v2 = (
        await client.post(
            "/api/v1/vehicles",
            json={"registration_number": "MH-12-IO02", "vehicle_type": "BUS", "capacity": 25},
            headers=h_adm,
        )
    ).json()

    d1_res = (
        await client.post(
            "/api/v1/drivers",
            json={
                "full_name": "Driver IO1",
                "mobile_number": "+919555111222",
                "emergency_contact": "+919555111223",
                "license_number": "LIC-IO-001",
                "license_expiry": (now.date() + timedelta(days=365)).isoformat(),
                "initial_password": "DriverPass!123",
            },
            headers=h_adm,
        )
    ).json()
    d2_res = (
        await client.post(
            "/api/v1/drivers",
            json={
                "full_name": "Driver IO2",
                "mobile_number": "+919555111224",
                "emergency_contact": "+919555111225",
                "license_number": "LIC-IO-002",
                "license_expiry": (now.date() + timedelta(days=365)).isoformat(),
                "initial_password": "DriverPass!123",
            },
            headers=h_adm,
        )
    ).json()

    await client.post(f"/api/v1/vehicles/{v1['id']}/assign-driver", json={"driver_id": d1_res["id"]}, headers=h_adm)
    await client.post(f"/api/v1/vehicles/{v2['id']}/assign-driver", json={"driver_id": d2_res["id"]}, headers=h_adm)

    # Clear must_change_password for test convenience
    await test_db.users.update_many({"school_id": sid}, {"$set": {"must_change_password": False}})

    drv1_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": "+919555111222", "password": "DriverPass!123"},
    )
    h_drv1 = {"Authorization": f"Bearer {drv1_login.json()['access_token']}"}

    drv2_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": "+919555111224", "password": "DriverPass!123"},
    )
    h_drv2 = {"Authorization": f"Bearer {drv2_login.json()['access_token']}"}

    # Create parent + student via unified registration and activate
    st_res = (
        await client.post(
            "/api/v1/students/unified",
            json={
                "full_name": "Student IO",
                "admission_number": "ADM-IO-1",
                "class_name": "5",
                "division": "A",
                "residential_address": "Stop 1 Road",
                "transportation_status": "REQUIRED",
                "parent_full_name": "Parent IO",
                "parent_mobile_number": "+919555333444",
                "parent_relationship": "Father",
            },
            headers=h_adm,
        )
    ).json()
    act_res = await client.post(
        "/api/v1/auth/activate-parent",
        json={"token": st_res["activation_token"], "new_password": "ParentPass!123"},
    )
    assert act_res.status_code == 200, act_res.text
    par_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919555333444", "password": "ParentPass!123"},
    )
    assert par_login.status_code == 200, par_login.text
    h_par = {"Authorization": f"Bearer {par_login.json()['access_token']}"}
    st_id = st_res["student"]["id"]

    # Create route with 3 stops
    route_resp = await client.post(
        "/api/v1/routes",
        json={
            "route_name": "IO Morning Loop",
            "route_type": "MORNING_PICKUP",
            "starting_location_name": "Depot IO",
            "starting_location": {"lat": 28.61, "lng": 77.20},
            "assigned_vehicle_id": v1["id"],
            "assigned_driver_id": d1_res["id"],
        },
        headers=h_adm,
    )
    assert route_resp.status_code == 201, route_resp.text
    route = route_resp.json()

    await client.post(
        f"/api/v1/routes/{route['id']}/stops",
        json={"stop_name": "Stop A", "address": "Addr A", "location": {"lat": 28.630, "lng": 77.220}, "sequence_number": 1},
        headers=h_adm,
    )
    await client.post(
        f"/api/v1/routes/{route['id']}/stops",
        json={"stop_name": "Stop B", "address": "Addr B", "location": {"lat": 28.650, "lng": 77.250}, "sequence_number": 2},
        headers=h_adm,
    )
    s3_resp = (
        await client.post(
            f"/api/v1/routes/{route['id']}/stops",
            json={"stop_name": "Stop C", "address": "Addr C", "location": {"lat": 28.622, "lng": 77.212}, "sequence_number": 3},
            headers=h_adm,
        )
    ).json()
    stops = s3_resp["stops"]
    s1 = stops[0]

    await client.post(
        "/api/v1/allocations",
        json={
            "student_id": st_id,
            "vehicle_id": v1["id"],
            "morning_route_id": route["id"],
            "morning_stop_id": s1["id"],
            "recurrence_pattern": "EVERY_DAY",
        },
        headers=h_adm,
    )

    return sid, h_adm, h_drv1, h_drv2, h_par, v1, v2, d1_res, d2_res, route, stops


@pytest.mark.asyncio
async def test_dispatch_conflict_detection_route_opt_safety_gps_health_and_rbac(client, test_db):
    sid, h_adm, h_drv1, h_drv2, h_par, v1, v2, d1, d2, route, stops = await _setup_school_and_actors(client, test_db)
    today_str = datetime.now(timezone.utc).date().isoformat()

    # 1. RBAC Negative Authorization Checks
    for path in ["/api/v1/dispatch/overview", "/api/v1/route-optimization", "/api/v1/safety-events", "/api/v1/gps-health"]:
        r_par = await client.get(path, headers=h_par)
        assert r_par.status_code == 403
        r_drv = await client.get(path, headers=h_drv1)
        assert r_drv.status_code == 403

    r_ann_par = await client.post("/api/v1/announcements", json={"title": "Test", "message": "Body"}, headers=h_par)
    assert r_ann_par.status_code == 403

    # 2. Dispatch Overview & Generation
    ov = await client.get("/api/v1/dispatch/overview", params={"target_date": today_str}, headers=h_adm)
    assert ov.status_code == 200
    assert ov.json()["date"] == today_str
    assert len(ov.json()["proposed_trips"]) == 1

    gen = await client.post("/api/v1/dispatch/generate", json={"date": today_str}, headers=h_adm)
    assert gen.status_code == 200
    assert gen.json()["created_count"] == 1

    ov2 = await client.get("/api/v1/dispatch/overview", params={"target_date": today_str}, headers=h_adm)
    trip_id = ov2.json()["trips"][0]["id"]

    # Driver 2 cannot report issue on Driver 1's trip; Parent cannot report driver issue
    rep_par = await client.post(
        "/api/v1/driver/report-issue",
        json={"trip_id": trip_id, "issue_type": "DELAY", "description": "Blocked"},
        headers=h_par,
    )
    assert rep_par.status_code == 403
    rep_drv2 = await client.post(
        "/api/v1/driver/report-issue",
        json={"trip_id": trip_id, "issue_type": "DELAY", "description": "Not mine"},
        headers=h_drv2,
    )
    assert rep_drv2.status_code == 403

    # 3. Route Optimization + Honest Fallback / Apply
    opt = await client.post("/api/v1/route-optimization/generate", json={"route_id": route["id"]}, headers=h_adm)
    assert opt.status_code == 200
    opt_data = opt.json()
    assert len(opt_data["proposed_sequence"]) == 3
    if not opt_data["is_road_network_verified"]:
        assert "Approximate" in opt_data["verification_note"]

    applied = await client.post(f"/api/v1/route-optimization/{opt_data['id']}/apply", json={}, headers=h_adm)
    assert applied.status_code == 200
    assert applied.json()["status"] == "ACCEPTED"

    # 4. Start Trip -> Safety Monitoring (ignore inaccurate reading, detect 3 consecutive speeding readings)
    start_res = await client.post(f"/api/v1/trips/{trip_id}/start", headers=h_adm)
    assert start_res.status_code == 200

    # Driver 1 can report delay issue on own trip
    rep_ok = await client.post(
        "/api/v1/driver/report-issue",
        json={"trip_id": trip_id, "issue_type": "DELAY", "description": "Heavy traffic near Stop A"},
        headers=h_drv1,
    )
    assert rep_ok.status_code == 200
    assert rep_ok.json()["reported"] is True

    now = datetime.now(timezone.utc)
    # Inaccurate speeding reading (accuracy 250m > 150m) must NOT trigger speeding
    await client.post(
        "/api/v1/gps/ingest",
        json={
            "vehicle_id": v1["id"],
            "latitude": 28.630,
            "longitude": 77.220,
            "speed": 90.0,
            "accuracy": 250.0,
            "recorded_at": (now - timedelta(seconds=20)).isoformat(),
            "source_type": "SIMULATED",
        },
        headers=h_adm,
    )
    ev_none = await client.get("/api/v1/safety-events", headers=h_adm)
    assert ev_none.json()["summary"]["speeding"] == 0

    # 3 consecutive valid speeding readings (80 km/h, accuracy 10m)
    for idx in range(3):
        await client.post(
            "/api/v1/gps/ingest",
            json={
                "vehicle_id": v1["id"],
                "latitude": 28.631 + idx * 0.001,
                "longitude": 77.221,
                "speed": 80.0,
                "accuracy": 10.0,
                "recorded_at": (now - timedelta(seconds=15 - idx * 3)).isoformat(),
                "source_type": "SIMULATED",
            },
            headers=h_adm,
        )

    ev_after = await client.get("/api/v1/safety-events", headers=h_adm)
    assert ev_after.status_code == 200
    assert ev_after.json()["summary"]["speeding"] == 1
    speed_ev_id = ev_after.json()["items"][0]["id"]

    rev_res = await client.patch(
        f"/api/v1/safety-events/{speed_ev_id}",
        json={"status": "RESOLVED", "review_note": "Verified with driver"},
        headers=h_adm,
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["status"] == "RESOLVED"

    # 5. GPS Health Dashboard (battery_level is None when not supplied, status HEALTHY)
    health_res = await client.get("/api/v1/gps-health", headers=h_adm)
    assert health_res.status_code == 200
    v1_health = next(v for v in health_res.json()["vehicles"] if v["vehicle_id"] == v1["id"])
    assert v1_health["health_status"] == "HEALTHY"
    assert v1_health["battery_level"] is None

    # 6. Historical Predictive ETA
    for i in range(2):
        await test_db.trips.insert_one(
            {
                "school_id": sid,
                "vehicle_id": ObjectId(v1["id"]),
                "driver_id": ObjectId(d1["id"]),
                "route_id": ObjectId(route["id"]),
                "trip_type": "MORNING_PICKUP",
                "scheduled_date": f"2026-12-0{i + 1}",
                "status": "COMPLETED",
                "is_active_instance": False,
                "actual_start_time": now - timedelta(minutes=30),
                "actual_completion_time": now,
            }
        )
    trip_doc = await test_db.trips.find_one({"_id": ObjectId(trip_id)})
    eta_res = await compute_trip_eta(
        test_db,
        trip_doc,
        {"latitude": 28.633, "longitude": 77.221, "speed": 30.0},
    )
    assert eta_res.historical_sample_count == 2
    assert eta_res.confidence.value in ("MODERATE_CONFIDENCE", "HIGH_CONFIDENCE")

    # 7. Announcements: Parent sees PARENT announcement, Driver does not
    ann_res = await client.post(
        "/api/v1/announcements",
        json={"title": "Winter Timing", "message": "Buses start 15m later", "category": "POLICY", "target_roles": ["PARENT"]},
        headers=h_adm,
    )
    assert ann_res.status_code == 200

    par_anns = await client.get("/api/v1/announcements", headers=h_par)
    assert par_anns.status_code == 200
    assert len(par_anns.json()["items"]) == 1

    drv_anns = await client.get("/api/v1/announcements", headers=h_drv1)
    assert drv_anns.status_code == 200
    assert len(drv_anns.json()["items"]) == 0

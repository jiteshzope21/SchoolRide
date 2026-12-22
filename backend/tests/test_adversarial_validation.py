import asyncio
import statistics
from datetime import datetime, timedelta, timezone
import pytest
from bson import ObjectId
from app.core.security import hash_password
from app.services import eta_service, gps_health_service, scheduler_service, trip_generation_service
from app.services.route_optimization_service import _nearest_neighbour_2opt, _sequence_cost


@pytest.mark.asyncio
async def test_adversarial_rbac_cross_school_and_credential_exposure(client, test_db):
    now = datetime.now(timezone.utc)
    # Create School A and School B
    s_a = (
        await test_db.schools.insert_one(
            {
                "name": "School A",
                "address": "A",
                "contact_number": "+1-555-0001",
                "transport_contact": "+1-555-0002",
                "location": {"type": "Point", "coordinates": [77.209, 28.6139]},
                "configuration": {"timezone": "UTC"},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    s_b = (
        await test_db.schools.insert_one(
            {
                "name": "School B",
                "address": "B",
                "contact_number": "+1-555-0003",
                "transport_contact": "+1-555-0004",
                "location": {"type": "Point", "coordinates": [77.209, 28.6139]},
                "configuration": {"timezone": "UTC"},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id

    for sid, email in [(s_a, "adm_a@test.com"), (s_b, "adm_b@test.com")]:
        await test_db.users.insert_one(
            {
                "school_id": sid,
                "role": "SCHOOL_ADMIN",
                "full_name": "Admin",
                "email": email,
                "password_hash": hash_password("AdminPass!123"),
                "account_status": "ACTIVE",
                "must_change_password": False,
                "created_at": now,
                "updated_at": now,
            }
        )

    tok_a = (await client.post("/api/v1/auth/login", json={"role": "SCHOOL_ADMIN", "identifier": "adm_a@test.com", "password": "AdminPass!123"})).json()["access_token"]
    tok_b = (await client.post("/api/v1/auth/login", json={"role": "SCHOOL_ADMIN", "identifier": "adm_b@test.com", "password": "AdminPass!123"})).json()["access_token"]
    h_a = {"Authorization": f"Bearer {tok_a}"}
    h_b = {"Authorization": f"Bearer {tok_b}"}

    # School A creates vehicle + GPS device
    v_a = (await client.post("/api/v1/vehicles", json={"registration_number": "A-BUS-1", "vehicle_type": "BUS", "capacity": 20}, headers=h_a)).json()
    dev_a = (await client.post("/api/v1/gps/devices", json={"vehicle_id": v_a["id"], "device_identifier": "DEV-A-1"}, headers=h_a)).json()
    assert dev_a.get("api_key_plaintext")

    # Verify GPS health & device list NEVER expose api_key_hash or api_key_plaintext
    health_a = (await client.get("/api/v1/gps-health", headers=h_a)).json()
    assert "api_key" not in str(health_a)
    devs_a = (await client.get("/api/v1/gps/devices", headers=h_a)).json()
    assert "api_key_hash" not in str(devs_a)
    assert "api_key_plaintext" not in str(devs_a) or "'api_key_plaintext': None" in str(devs_a)

    # School B admin cannot see School A's vehicle in GPS health or optimize School A's route
    health_b = (await client.get("/api/v1/gps-health", headers=h_b)).json()
    assert health_b["summary"]["total_vehicles"] == 0

    route_a = (
        await client.post(
            "/api/v1/routes",
            json={"route_name": "Route A", "route_type": "MORNING_PICKUP", "starting_location_name": "Depot", "starting_location": {"lat": 28.61, "lng": 77.20}},
            headers=h_a,
        )
    ).json()
    cross_opt = await client.post("/api/v1/route-optimization/generate", json={"route_id": route_a["id"]}, headers=h_b)
    assert cross_opt.status_code == 404


@pytest.mark.asyncio
async def test_route_optimization_2opt_improvement_and_invalid_coords(client, test_db):
    now = datetime.now(timezone.utc)
    sid = (
        await test_db.schools.insert_one(
            {
                "name": "Opt School",
                "address": "Opt",
                "contact_number": "+1-555-0010",
                "transport_contact": "+1-555-0011",
                "location": {"type": "Point", "coordinates": [77.20, 28.60]},
                "configuration": {"timezone": "UTC"},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "SCHOOL_ADMIN",
            "full_name": "Admin Opt",
            "email": "adm_opt@test.com",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    tok = (await client.post("/api/v1/auth/login", json={"role": "SCHOOL_ADMIN", "identifier": "adm_opt@test.com", "password": "AdminPass!123"})).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    # Verify Nearest-Neighbour + 2-Opt reduces distance on a zig-zag matrix
    pts = [(0.0, 0.0), (10.0, 0.0), (1.0, 0.0), (9.0, 0.0)]  # school at idx 4 = (11.0, 0.0)
    all_pts = pts + [(11.0, 0.0)]
    mat = [[abs(all_pts[i][0] - all_pts[j][0]) for j in range(5)] for i in range(5)]
    orig_cost = _sequence_cost([0, 1, 2, 3], mat, 4, True)  # 10 + 9 + 8 + 2 = 29
    opt_seq = _nearest_neighbour_2opt([0, 1, 2, 3], mat, 4, True)
    opt_cost = _sequence_cost(opt_seq, mat, 4, True)
    assert opt_cost < orig_cost  # 1 + 8 + 1 + 2 = 12 < 29

    # Verify invalid (0.0, 0.0) stop coordinates are rejected by API
    route = (
        await client.post(
            "/api/v1/routes",
            json={"route_name": "Bad Coords Route", "route_type": "MORNING_PICKUP", "starting_location_name": "Depot", "starting_location": {"lat": 28.61, "lng": 77.20}},
            headers=h,
        )
    ).json()
    await test_db.route_stops.insert_many([
        {"school_id": sid, "route_id": ObjectId(route["id"]), "stop_name": "Zero", "address": "Z", "location": {"type": "Point", "coordinates": [0.0, 0.0]}, "sequence_number": 1},
        {"school_id": sid, "route_id": ObjectId(route["id"]), "stop_name": "Valid", "address": "V", "location": {"type": "Point", "coordinates": [77.21, 28.62]}, "sequence_number": 2},
    ])
    bad_opt = await client.post("/api/v1/route-optimization/generate", json={"route_id": route["id"]}, headers=h)
    assert bad_opt.status_code == 400


@pytest.mark.asyncio
async def test_dispatch_concurrency_scheduler_locking_and_eta_mae(client, test_db):
    now = datetime.now(timezone.utc)
    sid = (
        await test_db.schools.insert_one(
            {
                "name": "Disp School",
                "address": "Disp",
                "contact_number": "+1-555-0020",
                "transport_contact": "+1-555-0021",
                "location": {"type": "Point", "coordinates": [77.20, 28.60]},
                "configuration": {"timezone": "UTC", "auto_trip_generation_enabled": False},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "SCHOOL_ADMIN",
            "full_name": "Admin D",
            "email": "adm_disp@test.com",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    tok = (await client.post("/api/v1/auth/login", json={"role": "SCHOOL_ADMIN", "identifier": "adm_disp@test.com", "password": "AdminPass!123"})).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    # Atomic distributed lock exclusion: second acquisition while held must fail
    got1 = await scheduler_service._acquire_distributed_lock(test_db, ttl_seconds=30)
    got2 = await scheduler_service._acquire_distributed_lock(test_db, ttl_seconds=30)
    assert got1 is True
    assert got2 is False
    await scheduler_service._release_distributed_lock(test_db)
    got3 = await scheduler_service._acquire_distributed_lock(test_db, ttl_seconds=30)
    assert got3 is True
    await scheduler_service._release_distributed_lock(test_db)

    # Seed historical trips: 5 valid (1200s = 20m), 1 CANCELLED (9999s), 1 corrupted (15s)
    r_oid = ObjectId()
    v_oid = ObjectId()
    await test_db.route_stops.insert_many([
        {"school_id": sid, "route_id": r_oid, "stop_name": "S1", "sequence_number": 1, "location": {"type": "Point", "coordinates": [77.21, 28.61]}},
        {"school_id": sid, "route_id": r_oid, "stop_name": "S2", "sequence_number": 2, "location": {"type": "Point", "coordinates": [77.22, 28.62]}},
    ])
    for i in range(5):
        await test_db.trips.insert_one({
            "school_id": sid, "vehicle_id": v_oid, "route_id": r_oid, "trip_type": "MORNING_PICKUP",
            "scheduled_date": f"2026-11-0{i+1}", "status": "COMPLETED", "is_active_instance": False,
            "actual_start_time": now - timedelta(seconds=1200), "actual_completion_time": now,
        })
    await test_db.trips.insert_one({
        "school_id": sid, "vehicle_id": v_oid, "route_id": r_oid, "trip_type": "MORNING_PICKUP",
        "scheduled_date": "2026-11-06", "status": "CANCELLED", "is_active_instance": False,
        "actual_start_time": now - timedelta(seconds=9999), "actual_completion_time": now,
    })
    await test_db.trips.insert_one({
        "school_id": sid, "vehicle_id": v_oid, "route_id": r_oid, "trip_type": "MORNING_PICKUP",
        "scheduled_date": "2026-11-07", "status": "COMPLETED", "is_active_instance": False,
        "actual_start_time": now - timedelta(seconds=15), "actual_completion_time": now,
    })

    active_trip = {
        "_id": ObjectId(), "school_id": sid, "vehicle_id": v_oid, "route_id": r_oid,
        "trip_type": "MORNING_PICKUP", "arrived_stop_ids": [], "completed_stop_ids": [],
    }
    eta_out = await eta_service.compute_trip_eta(test_db, active_trip, {"latitude": 28.605, "longitude": 77.205, "speed": 25.0})
    assert eta_out.historical_sample_count == 5
    assert eta_out.historical_avg_duration_seconds == 1200.0
    # Compute MAE against baseline 1200s
    abs_err = abs((eta_out.remaining_trip_seconds or 0) - 1200.0)
    assert abs_err < 1200.0

    # GPS health states verification
    h_stale, _ = gps_health_service.classify_vehicle_health(
        {"recorded_at": now - timedelta(seconds=120), "source_type": "HARDWARE_DEVICE", "accuracy": 10.0}, None, None, now
    )
    h_off, _ = gps_health_service.classify_vehicle_health(
        {"recorded_at": now - timedelta(seconds=600), "source_type": "HARDWARE_DEVICE", "accuracy": 10.0}, None, None, now
    )
    h_deg, _ = gps_health_service.classify_vehicle_health(
        {"recorded_at": now - timedelta(seconds=5), "source_type": "HARDWARE_DEVICE", "accuracy": 110.0}, None, None, now
    )
    assert h_stale == "STALE"
    assert h_off == "OFFLINE"
    assert h_deg == "DEGRADED"

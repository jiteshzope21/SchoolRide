import pytest
from tests.test_phase1_full import seed_school_and_admin


async def _setup_school_entities(client, test_db, suffix="1"):
    school_id, _ = await seed_school_and_admin(test_db, f"P2 School {suffix}", f"admin{suffix}@p2.edu", "AdminPass123!")
    login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": f"admin{suffix}@p2.edu", "password": "AdminPass123!"},
    )
    admin_h = {"Authorization": f"Bearer {login.json()['access_token']}"}

    st_id = (
        await client.post(
            "/api/v1/students",
            headers=admin_h,
            json={
                "admission_number": f"P2-{suffix}-01",
                "full_name": f"Student {suffix}",
                "class_name": "5",
                "division": "A",
                "residential_address": "100 Main St",
            },
        )
    ).json()["id"]

    drv_id = (
        await client.post(
            "/api/v1/drivers",
            headers=admin_h,
            json={
                "full_name": f"Driver {suffix}",
                "mobile_number": f"+91980001000{suffix}",
                "emergency_contact": f"+91980002000{suffix}",
                "license_number": f"LIC-P2-{suffix}",
                "license_expiry": "2030-01-01",
                "initial_password": "DriverInit123!",
            },
        )
    ).json()["id"]

    # Driver changes initial password
    d_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": f"+91980001000{suffix}", "password": "DriverInit123!"},
    )
    await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {d_login.json()['access_token']}"},
        json={"current_password": "DriverInit123!", "new_password": "DriverStrong123!"},
    )
    d_login2 = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": f"+91980001000{suffix}", "password": "DriverStrong123!"},
    )
    drv_h = {"Authorization": f"Bearer {d_login2.json()['access_token']}"}

    veh_id = (
        await client.post(
            "/api/v1/vehicles",
            headers=admin_h,
            json={"registration_number": f"P2-BUS-{suffix}", "vehicle_type": "BUS", "capacity": 20},
        )
    ).json()["id"]
    await client.post(f"/api/v1/vehicles/{veh_id}/assign-driver", headers=admin_h, json={"driver_id": drv_id})

    # Morning & Afternoon routes
    mr = (
        await client.post(
            "/api/v1/routes",
            headers=admin_h,
            json={
                "route_name": f"Morning Route {suffix}",
                "route_type": "MORNING_PICKUP",
                "starting_location_name": "Depot",
                "starting_location": {"lat": 28.60, "lng": 77.20},
                "assigned_vehicle_id": veh_id,
                "assigned_driver_id": drv_id,
            },
        )
    ).json()
    mr_stop = (
        await client.post(
            f"/api/v1/routes/{mr['id']}/stops",
            headers=admin_h,
            json={
                "stop_name": "Morning Stop A",
                "address": "100 Main St",
                "location": {"lat": 28.61, "lng": 77.21},
                "geofence_radius_meters": 100,
            },
        )
    ).json()["stops"][0]["id"]

    ar = (
        await client.post(
            "/api/v1/routes",
            headers=admin_h,
            json={
                "route_name": f"Afternoon Route {suffix}",
                "route_type": "AFTERNOON_DROP",
                "starting_location_name": "School",
                "starting_location": {"lat": 28.6139, "lng": 77.209},
                "assigned_vehicle_id": veh_id,
                "assigned_driver_id": drv_id,
            },
        )
    ).json()
    ar_stop = (
        await client.post(
            f"/api/v1/routes/{ar['id']}/stops",
            headers=admin_h,
            json={
                "stop_name": "Afternoon Stop B",
                "address": "200 Oak St",
                "location": {"lat": 28.62, "lng": 77.22},
                "geofence_radius_meters": 100,
            },
        )
    ).json()["stops"][0]["id"]

    await client.post(
        "/api/v1/allocations",
        headers=admin_h,
        json={
            "student_id": st_id,
            "vehicle_id": veh_id,
            "morning_route_id": mr["id"],
            "morning_stop_id": mr_stop,
            "afternoon_route_id": ar["id"],
            "afternoon_stop_id": ar_stop,
        },
    )

    return {
        "school_id": school_id,
        "admin_h": admin_h,
        "drv_h": drv_h,
        "st_id": st_id,
        "drv_id": drv_id,
        "veh_id": veh_id,
        "mr_id": mr["id"],
        "mr_stop": mr_stop,
        "ar_id": ar["id"],
        "ar_stop": ar_stop,
    }


@pytest.mark.asyncio
async def test_trip_lifecycle_conflicts_and_cross_school_isolation(client, test_db):
    s1 = await _setup_school_entities(client, test_db, "1")
    s2 = await _setup_school_entities(client, test_db, "2")

    # Schedule Morning Trip 1
    t1_res = await client.post(
        "/api/v1/trips",
        headers=s1["admin_h"],
        json={
            "vehicle_id": s1["veh_id"],
            "driver_id": s1["drv_id"],
            "route_id": s1["mr_id"],
            "trip_type": "MORNING_PICKUP",
            "scheduled_date": "2026-12-18",
            "scheduled_start_time": "07:30",
        },
    )
    assert t1_res.status_code == 201
    t1_id = t1_res.json()["id"]
    assert t1_res.json()["status"] == "READY"

    # Schedule second trip for same vehicle/driver to test conflict
    t2_res = await client.post(
        "/api/v1/trips",
        headers=s1["admin_h"],
        json={
            "vehicle_id": s1["veh_id"],
            "driver_id": s1["drv_id"],
            "route_id": s1["ar_id"],
            "trip_type": "AFTERNOON_DROP",
            "scheduled_date": "2026-12-18",
            "scheduled_start_time": "14:30",
        },
    )
    t2_id = t2_res.json()["id"]

    # Driver starts t1
    start1 = await client.post(f"/api/v1/trips/{t1_id}/start", headers=s1["drv_h"])
    assert start1.status_code == 200
    assert start1.json()["status"] == "IN_PROGRESS"

    # Conflicting active trip t2 cannot start while t1 is IN_PROGRESS
    conflict_start = await client.post(f"/api/v1/trips/{t2_id}/start", headers=s1["drv_h"])
    assert conflict_start.status_code == 409

    # Cross-school isolation: School 2 admin & driver cannot access School 1 trip
    assert (await client.get(f"/api/v1/trips/{t1_id}", headers=s2["admin_h"])).status_code == 404
    assert (await client.post(f"/api/v1/trips/{t1_id}/pause", headers=s2["drv_h"])).status_code == 404

    # Pause -> Resume -> Complete
    assert (await client.post(f"/api/v1/trips/{t1_id}/pause", headers=s1["drv_h"])).json()["status"] == "PAUSED"
    assert (await client.post(f"/api/v1/trips/{t1_id}/resume", headers=s1["drv_h"])).json()["status"] == "IN_PROGRESS"
    assert (await client.post(f"/api/v1/trips/{t1_id}/complete", headers=s1["drv_h"])).json()["status"] == "COMPLETED"

    # Invalid transition after COMPLETED
    assert (await client.post(f"/api/v1/trips/{t1_id}/resume", headers=s1["drv_h"])).status_code == 409


@pytest.mark.asyncio
async def test_attendance_lifecycle_idempotency_and_morning_afternoon_separation(client, test_db):
    s1 = await _setup_school_entities(client, test_db, "3")

    # Morning Trip
    t_morn = (
        await client.post(
            "/api/v1/trips",
            headers=s1["admin_h"],
            json={
                "vehicle_id": s1["veh_id"],
                "driver_id": s1["drv_id"],
                "route_id": s1["mr_id"],
                "trip_type": "MORNING_PICKUP",
                "scheduled_date": "2026-12-18",
                "scheduled_start_time": "07:30",
            },
        )
    ).json()["id"]
    await client.post(f"/api/v1/trips/{t_morn}/start", headers=s1["drv_h"])

    morn_att = (await client.get(f"/api/v1/attendance/trips/{t_morn}", headers=s1["drv_h"])).json()
    assert len(morn_att) == 1
    assert morn_att[0]["stop_name"] == "Morning Stop A"
    assert morn_att[0]["status"] == "EXPECTED"

    # Invalid transition: DROPPED_OFF before BOARDED -> 409
    bad_drop = await client.post(
        "/api/v1/attendance/drop-off",
        headers=s1["drv_h"],
        json={"trip_id": t_morn, "student_id": s1["st_id"]},
    )
    assert bad_drop.status_code == 409

    # Valid BOARDED with idempotency key
    board_res = await client.post(
        "/api/v1/attendance/board",
        headers=s1["drv_h"],
        json={"trip_id": t_morn, "student_id": s1["st_id"], "idempotency_key": "k-board-1"},
    )
    assert board_res.status_code == 200
    assert board_res.json()["status"] == "BOARDED"

    # Replay same idempotency key -> 200 idempotent
    replay_res = await client.post(
        "/api/v1/attendance/board",
        headers=s1["drv_h"],
        json={"trip_id": t_morn, "student_id": s1["st_id"], "idempotency_key": "k-board-1"},
    )
    assert replay_res.status_code == 200

    # Duplicate boarding with different/no key -> 409
    dup_board = await client.post(
        "/api/v1/attendance/board",
        headers=s1["drv_h"],
        json={"trip_id": t_morn, "student_id": s1["st_id"]},
    )
    assert dup_board.status_code == 409

    # Valid DROPPED_OFF
    drop_res = await client.post(
        "/api/v1/attendance/drop-off",
        headers=s1["drv_h"],
        json={"trip_id": t_morn, "student_id": s1["st_id"]},
    )
    assert drop_res.status_code == 200
    assert drop_res.json()["status"] == "DROPPED_OFF"

    # Admin manual correction with audit log
    corr = await client.put(
        f"/api/v1/attendance/trips/{t_morn}/students/{s1['st_id']}/correct",
        headers=s1["admin_h"],
        json={"status": "EXCEPTION", "note": "Parent picked up directly at gate"},
    )
    assert corr.status_code == 200
    assert corr.json()["status"] == "EXCEPTION"

    await client.post(f"/api/v1/trips/{t_morn}/complete", headers=s1["drv_h"])

    # Afternoon Trip uses Afternoon Stop B
    t_aft = (
        await client.post(
            "/api/v1/trips",
            headers=s1["admin_h"],
            json={
                "vehicle_id": s1["veh_id"],
                "driver_id": s1["drv_id"],
                "route_id": s1["ar_id"],
                "trip_type": "AFTERNOON_DROP",
                "scheduled_date": "2026-12-18",
                "scheduled_start_time": "14:30",
            },
        )
    ).json()["id"]
    await client.post(f"/api/v1/trips/{t_aft}/start", headers=s1["drv_h"])
    aft_att = (await client.get(f"/api/v1/attendance/trips/{t_aft}", headers=s1["drv_h"])).json()
    assert len(aft_att) == 1
    assert aft_att[0]["stop_name"] == "Afternoon Stop B"

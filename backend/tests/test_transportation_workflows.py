import pytest
from bson import ObjectId
from tests.test_phase1_full import seed_school_and_admin


async def _login_admin(client, email="admin@t.edu", password="AdminPass123!"):
    res = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": email, "password": password},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_geojson_coordinates_and_student_deactivation_cascade(client, test_db):
    await seed_school_and_admin(test_db, "Geo School", "admin@geo.edu", "AdminPass123!")
    headers = await _login_admin(client, "admin@geo.edu")

    # Invalid latitude (>90) must fail validation
    bad_geo = await client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "admission_number": "G-001",
            "full_name": "Bad Geo",
            "class_name": "1",
            "division": "A",
            "residential_address": "123 St",
            "home_location": {"lat": 120.0, "lng": 77.0},
        },
    )
    assert bad_geo.status_code == 422

    # Valid student with home_location -> stored in MongoDB as [lng, lat]
    st_res = await client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "admission_number": "G-002",
            "full_name": "Good Geo",
            "class_name": "2",
            "division": "B",
            "residential_address": "456 St",
            "home_location": {"lat": 28.55, "lng": 77.25},
        },
    )
    assert st_res.status_code == 201
    st_id = st_res.json()["id"]
    raw_doc = await test_db.students.find_one({"_id": ObjectId(st_id)})
    assert raw_doc["home_location"]["type"] == "Point"
    assert raw_doc["home_location"]["coordinates"] == [77.25, 28.55]

    # Duplicate admission number rejected (409)
    dup_st = await client.post(
        "/api/v1/students",
        headers=headers,
        json={
            "admission_number": "G-002",
            "full_name": "Dup Student",
            "class_name": "2",
            "division": "B",
            "residential_address": "789 St",
        },
    )
    assert dup_st.status_code == 409

    # Create vehicle and allocate student, then deactivate student via PUT -> allocation becomes INACTIVE
    v_res = await client.post(
        "/api/v1/vehicles",
        headers=headers,
        json={"registration_number": "KA-01-9999", "vehicle_type": "BUS", "capacity": 20},
    )
    v_id = v_res.json()["id"]
    al_res = await client.post("/api/v1/allocations", headers=headers, json={"student_id": st_id, "vehicle_id": v_id})
    assert al_res.status_code == 201

    deact = await client.put(f"/api/v1/students/{st_id}", headers=headers, json={"account_status": "INACTIVE"})
    assert deact.status_code == 200
    assert deact.json()["allocation_summary"] is None


@pytest.mark.asyncio
async def test_independent_morning_afternoon_routes_and_osrm_fallback(client, test_db, monkeypatch):
    await seed_school_and_admin(test_db, "Route School", "admin@rt.edu", "AdminPass123!")
    headers = await _login_admin(client, "admin@rt.edu")

    # Force OSRM to fail -> verify straight-line approximate fallback
    from app.integrations.maps.routing import OSRMRoutingProvider, compute_straight_line_fallback

    async def failing_osrm(self, waypoints):
        return compute_straight_line_fallback(waypoints)

    monkeypatch.setattr(OSRMRoutingProvider, "calculate_route", failing_osrm)

    v_res = await client.post(
        "/api/v1/vehicles",
        headers=headers,
        json={"registration_number": "MH-01-1111", "vehicle_type": "BUS", "capacity": 10},
    )
    v_id = v_res.json()["id"]

    mr_res = await client.post(
        "/api/v1/routes",
        headers=headers,
        json={
            "route_name": "Morning Loop",
            "route_type": "MORNING_PICKUP",
            "starting_location_name": "Depot A",
            "starting_location": {"lat": 28.60, "lng": 77.20},
            "assigned_vehicle_id": v_id,
        },
    )
    assert mr_res.status_code == 201
    mr_id = mr_res.json()["id"]
    assert mr_res.json()["is_approximate_route"] is True

    # Add 2 stops and reorder them
    s1 = await client.post(
        f"/api/v1/routes/{mr_id}/stops",
        headers=headers,
        json={"stop_name": "Stop One", "address": "Addr 1", "location": {"lat": 28.61, "lng": 77.21}},
    )
    s2 = await client.post(
        f"/api/v1/routes/{mr_id}/stops",
        headers=headers,
        json={"stop_name": "Stop Two", "address": "Addr 2", "location": {"lat": 28.62, "lng": 77.22}},
    )
    stops = s2.json()["stops"]
    assert [s["stop_name"] for s in stops] == ["Stop One", "Stop Two"]

    reordered = await client.put(
        f"/api/v1/routes/{mr_id}/stops/reorder",
        headers=headers,
        json={"ordered_stop_ids": [stops[1]["id"], stops[0]["id"]]},
    )
    assert reordered.status_code == 200
    assert [s["stop_name"] for s in reordered.json()["stops"]] == ["Stop Two", "Stop One"]

    # Create Afternoon route & stop
    ar_res = await client.post(
        "/api/v1/routes",
        headers=headers,
        json={
            "route_name": "Afternoon Drop",
            "route_type": "AFTERNOON_DROP",
            "starting_location_name": "School Gate",
            "starting_location": {"lat": 28.6139, "lng": 77.209},
            "assigned_vehicle_id": v_id,
        },
    )
    ar_id = ar_res.json()["id"]
    as1 = await client.post(
        f"/api/v1/routes/{ar_id}/stops",
        headers=headers,
        json={"stop_name": "Afternoon Stop", "address": "Addr 3", "location": {"lat": 28.63, "lng": 77.23}},
    )
    a_stop_id = as1.json()["stops"][0]["id"]
    m_stop_id = stops[0]["id"]

    # Student + Allocation with independent morning & afternoon routes
    st_res = await client.post(
        "/api/v1/students",
        headers=headers,
        json={"admission_number": "R-01", "full_name": "Riya", "class_name": "4", "division": "C", "residential_address": "Addr 1"},
    )
    st_id = st_res.json()["id"]
    al_res = await client.post(
        "/api/v1/allocations",
        headers=headers,
        json={
            "student_id": st_id,
            "vehicle_id": v_id,
            "morning_route_id": mr_id,
            "morning_stop_id": m_stop_id,
            "afternoon_route_id": ar_id,
            "afternoon_stop_id": a_stop_id,
        },
    )
    assert al_res.status_code == 201
    al_id = al_res.json()["id"]
    assert al_res.json()["morning_route_id"] == mr_id
    assert al_res.json()["afternoon_route_id"] == ar_id

    # Clear afternoon route independently while keeping morning route intact
    upd_al = await client.put(
        f"/api/v1/allocations/{al_id}",
        headers=headers,
        json={"afternoon_route_id": ""},
    )
    assert upd_al.status_code == 200
    assert upd_al.json()["morning_route_id"] == mr_id
    assert upd_al.json()["afternoon_route_id"] is None


@pytest.mark.asyncio
async def test_bulk_allocation_atomicity_and_driver_deactivation_cascade(client, test_db):
    await seed_school_and_admin(test_db, "Bulk School", "admin@bulk.edu", "AdminPass123!")
    headers = await _login_admin(client, "admin@bulk.edu")

    st1 = (await client.post("/api/v1/students", headers=headers, json={"admission_number": "B1", "full_name": "S1", "class_name": "1", "division": "A", "residential_address": "123 Street A"})).json()["id"]
    st2 = (await client.post("/api/v1/students", headers=headers, json={"admission_number": "B2", "full_name": "S2", "class_name": "1", "division": "A", "residential_address": "456 Street B"})).json()["id"]
    # Deactivate st2
    await client.delete(f"/api/v1/students/{st2}", headers=headers)

    v_id = (await client.post("/api/v1/vehicles", headers=headers, json={"registration_number": "BK-01", "vehicle_type": "BUS", "capacity": 10})).json()["id"]

    # Bulk allocation containing inactive st2 must fail AND must NOT allocate st1!
    bulk_fail = await client.post(
        "/api/v1/allocations/bulk",
        headers=headers,
        json={"student_ids": [st1, st2], "vehicle_id": v_id},
    )
    assert bulk_fail.status_code == 400
    active_allocs = await test_db.student_transport_allocations.count_documents({"allocation_status": "ACTIVE"})
    assert active_allocs == 0

    # Driver assignment & deactivation cascade
    drv = (await client.post(
        "/api/v1/drivers",
        headers=headers,
        json={
            "full_name": "Driver Bob",
            "mobile_number": "+919911111111",
            "emergency_contact": "+919911111112",
            "license_number": "LIC-BOB",
            "license_expiry": "2030-01-01",
            "initial_password": "DriverPass123!",
        },
    )).json()["id"]
    await client.post(f"/api/v1/vehicles/{v_id}/assign-driver", headers=headers, json={"driver_id": drv})

    # Deactivating driver clears vehicle.assigned_driver_id
    await client.put(f"/api/v1/drivers/{drv}", headers=headers, json={"account_status": "INACTIVE"})
    veh_after = (await client.get(f"/api/v1/vehicles/{v_id}", headers=headers)).json()
    assert veh_after["assigned_driver_id"] is None

from datetime import datetime, timezone
import pytest
from bson import ObjectId
from app.core.security import hash_password
from app.models.enums import AccountStatus, UserRole


async def seed_school_and_admin(db, school_name="Alpha School", admin_email="admin@alpha.edu", password="AdminPass123!"):
    now = datetime.now(timezone.utc)
    s_res = await db.schools.insert_one(
        {
            "name": school_name,
            "address": "1 School Lane",
            "contact_number": "+1000000000",
            "transport_contact": "+1000000001",
            "location": {"type": "Point", "coordinates": [77.209, 28.6139]},
            "academic_year": "2026-2027",
            "configuration": {
                "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
                "default_geofence_radius_meters": 150,
                "default_gps_source": "HARDWARE",
                "allow_driver_multiple_vehicles": False,
                "expose_driver_contact_to_parents": True,
            },
            "created_at": now,
            "updated_at": now,
        }
    )
    u_res = await db.users.insert_one(
        {
            "school_id": s_res.inserted_id,
            "role": UserRole.SCHOOL_ADMIN.value,
            "full_name": "Alpha Admin",
            "email": admin_email,
            "mobile_number": None,
            "password_hash": hash_password(password),
            "account_status": AccountStatus.ACTIVE.value,
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    return str(s_res.inserted_id), str(u_res.inserted_id)


@pytest.mark.asyncio
async def test_full_phase1_integration_and_security(client, test_db):
    school1_id, _ = await seed_school_and_admin(test_db, "School One", "admin1@school.edu", "AdminPass123!")
    school2_id, _ = await seed_school_and_admin(test_db, "School Two", "admin2@school.edu", "AdminPass123!")

    # 1. Admin Login & Refresh Token Rotation
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin1@school.edu", "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    admin1_token = login_res.json()["access_token"]
    admin1_headers = {"Authorization": f"Bearer {admin1_token}"}

    # Refresh token rotation
    refresh_res = await client.post("/api/v1/auth/refresh")
    assert refresh_res.status_code == 200
    assert refresh_res.json()["access_token"]

    # 2. Admin creates Student 1 & Student 2
    st1_res = await client.post(
        "/api/v1/students",
        headers=admin1_headers,
        json={
            "admission_number": "ADM-001",
            "full_name": "Aarav Sharma",
            "class_name": "5",
            "division": "A",
            "residential_address": "12 Oak Street",
            "home_location": {"lat": 28.62, "lng": 77.21},
            "transportation_status": "REQUIRED",
        },
    )
    assert st1_res.status_code == 201
    st1_id = st1_res.json()["id"]

    st2_res = await client.post(
        "/api/v1/students",
        headers=admin1_headers,
        json={
            "admission_number": "ADM-002",
            "full_name": "Meera Patel",
            "class_name": "6",
            "division": "B",
            "residential_address": "45 Pine Ave",
            "transportation_status": "REQUIRED",
        },
    )
    assert st2_res.status_code == 201
    st2_id = st2_res.json()["id"]

    # 3. Admin creates Parent 1 (linked to Student 1) and Parent 2 (linked to Student 2)
    p1_res = await client.post(
        "/api/v1/parents",
        headers=admin1_headers,
        json={
            "full_name": "Rajesh Sharma",
            "mobile_number": "+919800000001",
            "email": "rajesh@parent.com",
            "initial_password": "ParentInit123!",
            "linked_student_ids": [st1_id],
        },
    )
    assert p1_res.status_code == 201
    assert p1_res.json()["must_change_password"] is True

    # 4. Admin creates Driver 1
    d1_res = await client.post(
        "/api/v1/drivers",
        headers=admin1_headers,
        json={
            "full_name": "Ramesh Kumar",
            "mobile_number": "+919900000001",
            "emergency_contact": "+919900000099",
            "license_number": "DL-01-2026-9999",
            "license_expiry": "2029-12-31",
            "initial_password": "DriverInit123!",
        },
    )
    assert d1_res.status_code == 201
    d1_id = d1_res.json()["id"]

    # 5. Admin creates Vehicle (capacity = 1 to test capacity validation!)
    v1_res = await client.post(
        "/api/v1/vehicles",
        headers=admin1_headers,
        json={
            "registration_number": "DL-01-AB-1234",
            "vehicle_type": "VAN",
            "capacity": 1,
            "manufacturer": "Tata",
            "model": "Winger",
            "gps_tracking_source": "HARDWARE",
            "gps_device": {"manufacturer": "Teltonika", "model": "FMB920", "device_identifier": "IMEI-123456"},
        },
    )
    assert v1_res.status_code == 201
    v1_id = v1_res.json()["id"]

    # 6. Admin assigns Driver 1 to Vehicle 1
    assign_res = await client.post(
        f"/api/v1/vehicles/{v1_id}/assign-driver",
        headers=admin1_headers,
        json={"driver_id": d1_id},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["assigned_driver_id"] == d1_id

    # 7. Admin creates Route and adds stops
    r_res = await client.post(
        "/api/v1/routes",
        headers=admin1_headers,
        json={
            "route_name": "North Sector Morning",
            "route_type": "MORNING_PICKUP",
            "starting_location_name": "North Depot",
            "starting_location": {"lat": 28.63, "lng": 77.22},
            "assigned_vehicle_id": v1_id,
            "assigned_driver_id": d1_id,
        },
    )
    assert r_res.status_code == 201
    r_id = r_res.json()["id"]

    stop_res = await client.post(
        f"/api/v1/routes/{r_id}/stops",
        headers=admin1_headers,
        json={
            "stop_name": "Oak Street Gate",
            "address": "12 Oak Street",
            "location": {"lat": 28.62, "lng": 77.21},
            "geofence_radius_meters": 150,
            "stop_type": "PICKUP",
        },
    )
    assert stop_res.status_code == 201
    stop1_id = stop_res.json()["stops"][0]["id"]

    # 8. Admin allocates Student 1 to Vehicle 1 & Route/Stop
    al1_res = await client.post(
        "/api/v1/allocations",
        headers=admin1_headers,
        json={
            "student_id": st1_id,
            "vehicle_id": v1_id,
            "morning_route_id": r_id,
            "morning_stop_id": stop1_id,
        },
    )
    assert al1_res.status_code == 201

    # Capacity validation: allocating Student 2 to capacity-1 vehicle must fail (409)
    al2_res = await client.post(
        "/api/v1/allocations",
        headers=admin1_headers,
        json={
            "student_id": st2_id,
            "vehicle_id": v1_id,
            "morning_route_id": r_id,
            "morning_stop_id": stop1_id,
        },
    )
    assert al2_res.status_code == 409

    # 9. Driver logs in -> must change initial password -> sees only assigned vehicle & Student 1
    drv_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": "+919900000001", "password": "DriverInit123!"},
    )
    assert drv_login.status_code == 200
    drv_token = drv_login.json()["access_token"]

    # Before password change, accessing driver dashboard is blocked (403)
    blocked_drv = await client.get("/api/v1/driver/dashboard", headers={"Authorization": f"Bearer {drv_token}"})
    assert blocked_drv.status_code == 403

    # Driver changes password
    chg_drv = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {drv_token}"},
        json={"current_password": "DriverInit123!", "new_password": "DriverStrong999!"},
    )
    assert chg_drv.status_code == 200

    # Driver logs in with new password
    drv_login2 = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": "+919900000001", "password": "DriverStrong999!"},
    )
    drv_headers = {"Authorization": f"Bearer {drv_login2.json()['access_token']}"}
    drv_students = await client.get("/api/v1/driver/my-students", headers=drv_headers)
    assert drv_students.status_code == 200
    assert len(drv_students.json()["items"]) == 1
    assert drv_students.json()["items"][0]["full_name"] == "Aarav Sharma"

    # Driver cannot access Admin endpoints
    drv_admin_attempt = await client.get("/api/v1/students", headers=drv_headers)
    assert drv_admin_attempt.status_code == 403

    # 10. Parent logs in -> changes password -> sees Student 1, CANNOT see Student 2
    par_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919800000001", "password": "ParentInit123!"},
    )
    par_token = par_login.json()["access_token"]
    await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {par_token}"},
        json={"current_password": "ParentInit123!", "new_password": "ParentStrong999!"},
    )
    par_login2 = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "rajesh@parent.com", "password": "ParentStrong999!"},
    )
    par_headers = {"Authorization": f"Bearer {par_login2.json()['access_token']}"}

    par_dash = await client.get("/api/v1/parent/dashboard", headers=par_headers)
    assert par_dash.status_code == 200
    assert len(par_dash.json()["children"]) == 1
    assert par_dash.json()["children"][0]["full_name"] == "Aarav Sharma"

    # Negative check: Parent 1 tries to access Student 2's transport
    forbidden_st2 = await client.get(f"/api/v1/parent/children/{st2_id}/transport", headers=par_headers)
    assert forbidden_st2.status_code == 403

    # 11. Cross-school isolation check: Admin 2 cannot access School 1's student
    admin2_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin2@school.edu", "password": "AdminPass123!"},
    )
    admin2_headers = {"Authorization": f"Bearer {admin2_login.json()['access_token']}"}
    cross_school = await client.get(f"/api/v1/students/{st1_id}", headers=admin2_headers)
    assert cross_school.status_code == 404

    # 12. Dashboard stats & audit logs check
    stats_res = await client.get("/api/v1/admin/dashboard/stats", headers=admin1_headers)
    assert stats_res.status_code == 200
    assert stats_res.json()["total_students"] == 2
    assert stats_res.json()["students_allocated"] == 1
    assert stats_res.json()["students_unallocated"] == 1

    audit_res = await client.get("/api/v1/admin/audit-logs", headers=admin1_headers)
    assert audit_res.status_code == 200
    assert audit_res.json()["total"] > 0

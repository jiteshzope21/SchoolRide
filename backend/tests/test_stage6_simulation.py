import pytest
from datetime import date, datetime, timedelta, timezone
from bson import ObjectId
from app.core.security import hash_password
from app.services.trip_generation_service import generate_trips_from_assignments, preview_trips_for_date


@pytest.mark.asyncio
async def test_two_week_100_student_realistic_school_simulation(client, test_db):
    now = datetime.now(timezone.utc)
    # Start on a Monday
    today = now.date()
    days_to_mon = (0 - today.weekday()) % 7 or 7
    week1_mon = today + timedelta(days=days_to_mon)

    sid = (
        await test_db.schools.insert_one(
            {
                "name": "Sim High School",
                "address": "100 Campus Rd",
                "contact_number": "+1-555-0100",
                "transport_contact": "+1-555-0199",
                "location": {"type": "Point", "coordinates": [77.2, 28.6]},
                "academic_year": "2026-2027",
                "configuration": {"working_days": ["MON", "TUE", "WED", "THU", "FRI"], "timezone": "UTC"},
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    adm_id = (
        await test_db.users.insert_one(
            {
                "school_id": sid,
                "role": "SCHOOL_ADMIN",
                "full_name": "Sim Admin",
                "email": "sim_admin@school.test",
                "password_hash": hash_password("AdminPass!123"),
                "account_status": "ACTIVE",
                "must_change_password": False,
                "created_at": now,
                "updated_at": now,
            }
        )
    ).inserted_id
    h_adm = {
        "Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'role': 'SCHOOL_ADMIN', 'identifier': 'sim_admin@school.test', 'password': 'AdminPass!123'})).json()['access_token']}"
    }

    # 4 buses (capacities 30, 30, 25, 25 = 110), 4 drivers, 4 morning + 4 afternoon routes
    capacities = [30, 30, 25, 25]
    vehicles, drivers, m_routes, a_routes, m_stops, a_stops = [], [], [], [], [], []
    for i in range(4):
        v_id = (
            await test_db.vehicles.insert_one(
                {
                    "school_id": sid,
                    "registration_number": f"SIM-BUS-{i+1}",
                    "vehicle_type": "BUS",
                    "capacity": capacities[i],
                    "operational_status": "ACTIVE",
                    "created_at": now,
                    "updated_at": now,
                }
            )
        ).inserted_id
        d_id = (
            await test_db.drivers.insert_one(
                {
                    "school_id": sid,
                    "user_id": ObjectId(),
                    "full_name": f"Sim Driver {i+1}",
                    "mobile_number": f"+91980000000{i}",
                    "license_number": f"SIM-LIC-{i+1}",
                    "license_expiry": (today + timedelta(days=180)).isoformat(),
                    "assigned_vehicle_id": v_id,
                    "availability_status": "ASSIGNED",
                    "account_status": "ACTIVE",
                    "created_at": now,
                    "updated_at": now,
                }
            )
        ).inserted_id
        await test_db.vehicles.update_one({"_id": v_id}, {"$set": {"assigned_driver_id": d_id}})
        mr_id = (
            await test_db.routes.insert_one(
                {"school_id": sid, "route_name": f"Sim Morning {i+1}", "route_type": "MORNING_PICKUP", "assigned_vehicle_id": v_id, "assigned_driver_id": d_id, "status": "ACTIVE", "created_at": now}
            )
        ).inserted_id
        ar_id = (
            await test_db.routes.insert_one(
                {"school_id": sid, "route_name": f"Sim Afternoon {i+1}", "route_type": "AFTERNOON_DROP", "assigned_vehicle_id": v_id, "assigned_driver_id": d_id, "status": "ACTIVE", "created_at": now}
            )
        ).inserted_id
        ms_id = (
            await test_db.route_stops.insert_one(
                {"school_id": sid, "route_id": mr_id, "sequence_number": 1, "stop_name": f"MStop {i+1}", "address": "Addr", "location": {"type": "Point", "coordinates": [77.21, 28.62]}}
            )
        ).inserted_id
        as_id = (
            await test_db.route_stops.insert_one(
                {"school_id": sid, "route_id": ar_id, "sequence_number": 1, "stop_name": f"AStop {i+1}", "address": "Addr", "location": {"type": "Point", "coordinates": [77.22, 28.63]}}
            )
        ).inserted_id
        vehicles.append(v_id)
        drivers.append(d_id)
        m_routes.append(mr_id)
        a_routes.append(ar_id)
        m_stops.append(ms_id)
        a_stops.append(as_id)

    # 100 students distributed across 4 buses (25 each)
    student_ids = []
    for idx in range(100):
        bus_idx = idx % 4
        st_id = (
            await test_db.students.insert_one(
                {
                    "school_id": sid,
                    "admission_number": f"SIM-{idx+1:03d}",
                    "full_name": f"Sim Student {idx+1}",
                    "class_name": "5",
                    "division": "A",
                    "residential_address": "10 Sim Rd",
                    "transportation_status": "REQUIRED",
                    "account_status": "ACTIVE",
                    "created_at": now,
                    "updated_at": now,
                }
            )
        ).inserted_id
        student_ids.append(st_id)
        await test_db.student_transport_allocations.insert_one(
            {
                "school_id": sid,
                "student_id": st_id,
                "vehicle_id": vehicles[bus_idx],
                "morning_route_id": m_routes[bus_idx],
                "morning_stop_id": m_stops[bus_idx],
                "afternoon_route_id": a_routes[bus_idx],
                "afternoon_stop_id": a_stops[bus_idx],
                "allocation_status": "SUSPENDED" if idx == 0 else "ACTIVE",  # 1 suspended student
                "morning_enabled": True,
                "afternoon_enabled": True,
                "recurrence_pattern": "SCHOOL_WORKING_DAY",
                "effective_start_date": week1_mon.isoformat(),
                "created_at": now,
                "updated_at": now,
            }
        )

    # Calendar: Week 1 Wed = Public Holiday, Week 1 Sat = Working Saturday, Week 1 Sun = Sunday
    w1_wed = week1_mon + timedelta(days=2)
    w1_sat = week1_mon + timedelta(days=5)
    w1_sun = week1_mon + timedelta(days=6)
    await client.post("/api/v1/admin/calendar", json={"date": w1_wed.isoformat(), "title": "Public Holiday", "event_type": "HOLIDAY"}, headers=h_adm)
    await client.post("/api/v1/admin/calendar", json={"date": w1_sat.isoformat(), "title": "Working Saturday", "event_type": "SPECIAL_WORKING_DAY"}, headers=h_adm)

    # 3 parent cancellations on Week 1 Monday (NONE)
    w1_mon_str = week1_mon.isoformat()
    for s_id in student_ids[1:4]:
        await test_db.transport_intentions.insert_one(
            {"school_id": sid, "student_id": s_id, "date": w1_mon_str, "intention": "NONE", "submitted_at": now, "updated_at": now}
        )

    # Week 2 Tue: Bus 4 in maintenance, Driver 3 on leave
    w2_tue = week1_mon + timedelta(days=8)
    await test_db.vehicles.update_one({"_id": vehicles[3]}, {"$set": {"operational_status": "MAINTENANCE"}})
    await test_db.drivers.update_one({"_id": drivers[2]}, {"$set": {"availability_status": "ON_LEAVE"}})

    from app.schemas.auth import UserMeOut
    from app.models.enums import AccountStatus, UserRole
    actor = UserMeOut(
        id=str(adm_id),
        school_id=str(sid),
        role=UserRole.SCHOOL_ADMIN,
        full_name="Sim Admin",
        account_status=AccountStatus.ACTIVE,
    )

    # Simulate 14 days
    # First simulate Week 1 with all 4 buses/drivers healthy, then apply Week 2 breakdowns
    await test_db.vehicles.update_one({"_id": vehicles[3]}, {"$set": {"operational_status": "ACTIVE"}})
    await test_db.drivers.update_one({"_id": drivers[2]}, {"$set": {"availability_status": "ASSIGNED"}})

    w1_trips_total = 0
    for d_off in range(7):
        d_str = (week1_mon + timedelta(days=d_off)).isoformat()
        res = await generate_trips_from_assignments(str(sid), d_str, actor)
        w1_trips_total += res["created_count"]

    # Week 1: Mon, Tue, Thu, Fri, Sat = 5 working days * 8 trips/day = 40 trips (Wed holiday=0, Sun=0)
    assert w1_trips_total == 40

    # Verify Week 1 Monday roster: 99 active assignments (1 suspended), 3 NOT_EXPECTED, 96 EXPECTED per direction
    w1_mon_m_trips = await test_db.trips.find({"school_id": sid, "scheduled_date": w1_mon_str, "trip_type": "MORNING_PICKUP"}).to_list(10)
    assert len(w1_mon_m_trips) == 4
    w1_mon_m_att = await test_db.trip_attendance.find({"school_id": sid, "trip_id": {"$in": [t["_id"] for t in w1_mon_m_trips]}}).to_list(200)
    assert len(w1_mon_m_att) == 99
    assert sum(1 for a in w1_mon_m_att if a["status"] == "NOT_EXPECTED") == 3
    assert sum(1 for a in w1_mon_m_att if a["status"] == "EXPECTED") == 96

    # Week 2: apply Bus 4 maintenance + Driver 3 leave -> only Bus 1 & Bus 2 (4 trips/day) generate, Bus 3 & 4 flagged!
    await test_db.vehicles.update_one({"_id": vehicles[3]}, {"$set": {"operational_status": "MAINTENANCE"}})
    await test_db.drivers.update_one({"_id": drivers[2]}, {"$set": {"availability_status": "ON_LEAVE"}})

    prev_w2 = await preview_trips_for_date(str(sid), w2_tue.isoformat())
    assert len(prev_w2["exceptions"]) == 4  # Bus 3 (2 trips) + Bus 4 (2 trips)
    gen_w2 = await generate_trips_from_assignments(str(sid), w2_tue.isoformat(), actor)
    assert gen_w2["created_count"] == 4
    assert gen_w2["exceptions_count"] == 4

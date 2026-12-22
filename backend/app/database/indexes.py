from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING, GEOSPHERE
from app.core.config import get_settings
from app.core.logging import logger


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    logger.info("Ensuring MongoDB indexes...")

    # 1. schools
    await db.schools.create_index([("location", GEOSPHERE)], name="idx_schools_location")

    # 2. users
    await db.users.create_index(
        [("email", ASCENDING)],
        unique=True,
        partialFilterExpression={"email": {"$type": "string"}},
        name="idx_users_email_unique",
    )
    await db.users.create_index(
        [("school_id", ASCENDING), ("mobile_number", ASCENDING), ("role", ASCENDING)],
        unique=True,
        partialFilterExpression={"mobile_number": {"$type": "string"}},
        name="idx_users_school_mobile_role_unique",
    )
    await db.users.create_index([("school_id", ASCENDING), ("role", ASCENDING)], name="idx_users_school_role")

    # Refresh tokens (session management)
    await db.refresh_tokens.create_index([("jti", ASCENDING)], unique=True, name="idx_rt_jti_unique")
    await db.refresh_tokens.create_index([("user_id", ASCENDING), ("family_id", ASCENDING)], name="idx_rt_user_family")
    await db.refresh_tokens.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="idx_rt_ttl")

    # 3. students
    await db.students.create_index(
        [("school_id", ASCENDING), ("admission_number", ASCENDING)],
        unique=True,
        name="idx_students_school_admission_unique",
    )
    await db.students.create_index([("school_id", ASCENDING), ("class_name", ASCENDING), ("division", ASCENDING)], name="idx_students_class")
    await db.students.create_index([("school_id", ASCENDING), ("parent_ids", ASCENDING)], name="idx_students_parents")
    await db.students.create_index([("home_location", GEOSPHERE)], name="idx_students_home_location")

    # 4. parents
    await db.parents.create_index([("school_id", ASCENDING), ("user_id", ASCENDING)], unique=True, name="idx_parents_school_user_unique")
    await db.parents.create_index([("school_id", ASCENDING), ("linked_student_ids", ASCENDING)], name="idx_parents_students")

    # 5. drivers
    await db.drivers.create_index([("school_id", ASCENDING), ("user_id", ASCENDING)], unique=True, name="idx_drivers_school_user_unique")
    await db.drivers.create_index([("school_id", ASCENDING), ("assigned_vehicle_id", ASCENDING)], name="idx_drivers_vehicle")
    await db.drivers.create_index(
        [("school_id", ASCENDING), ("license_number", ASCENDING)],
        unique=True,
        name="idx_drivers_license_unique",
    )

    # 6. vehicles
    await db.vehicles.create_index(
        [("school_id", ASCENDING), ("registration_number", ASCENDING)],
        unique=True,
        name="idx_vehicles_reg_unique",
    )
    await db.vehicles.create_index([("school_id", ASCENDING), ("assigned_driver_id", ASCENDING)], name="idx_vehicles_driver")

    # 7. gps_devices
    await db.gps_devices.create_index([("device_identifier", ASCENDING)], unique=True, name="idx_gps_device_id_unique")
    await db.gps_devices.create_index([("school_id", ASCENDING), ("vehicle_id", ASCENDING)], name="idx_gps_school_vehicle")

    # 8. routes
    await db.routes.create_index([("school_id", ASCENDING), ("route_type", ASCENDING)], name="idx_routes_school_type")
    await db.routes.create_index([("school_id", ASCENDING), ("assigned_vehicle_id", ASCENDING)], name="idx_routes_vehicle")

    # 9. route_stops
    await db.route_stops.create_index([("school_id", ASCENDING), ("route_id", ASCENDING), ("sequence_number", ASCENDING)], name="idx_stops_route_seq")
    await db.route_stops.create_index([("location", GEOSPHERE)], name="idx_stops_location")

    # 10. student_transport_allocations
    await db.student_transport_allocations.create_index(
        [("school_id", ASCENDING), ("student_id", ASCENDING)],
        unique=True,
        partialFilterExpression={"allocation_status": "ACTIVE"},
        name="idx_alloc_active_student_unique",
    )
    await db.student_transport_allocations.create_index([("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("allocation_status", ASCENDING)], name="idx_alloc_vehicle")
    await db.student_transport_allocations.create_index(
        [("school_id", ASCENDING), ("allocation_status", ASCENDING), ("effective_start_date", ASCENDING)],
        name="idx_alloc_status_start",
    )

    # 11. school_calendar
    await db.school_calendar.create_index([("school_id", ASCENDING), ("date", ASCENDING)], unique=True, name="idx_calendar_school_date_unique")

    # 12. audit_logs
    await db.audit_logs.create_index([("school_id", ASCENDING), ("timestamp", DESCENDING)], name="idx_audit_school_time")
    await db.audit_logs.create_index([("entity_type", ASCENDING), ("entity_id", ASCENDING)], name="idx_audit_entity")

    # Geocoding cache
    await db.geocode_cache.create_index([("query_hash", ASCENDING)], unique=True, name="idx_geocode_query_unique")

    # --- Phase 2 Collections ---
    # 13. trips
    await db.trips.create_index([("school_id", ASCENDING), ("scheduled_date", DESCENDING), ("status", ASCENDING)], name="idx_trips_school_date_status")
    await db.trips.create_index([("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("status", ASCENDING)], name="idx_trips_vehicle_status")
    await db.trips.create_index([("school_id", ASCENDING), ("driver_id", ASCENDING), ("status", ASCENDING)], name="idx_trips_driver_status")

    # 14. trip_attendance
    await db.trip_attendance.create_index(
        [("school_id", ASCENDING), ("trip_id", ASCENDING), ("student_id", ASCENDING)],
        unique=True,
        name="idx_attendance_trip_student_unique",
    )
    await db.trip_attendance.create_index([("school_id", ASCENDING), ("trip_id", ASCENDING), ("status", ASCENDING)], name="idx_attendance_trip_status")

    # 15. trip_events
    await db.trip_events.create_index([("school_id", ASCENDING), ("trip_id", ASCENDING), ("timestamp", DESCENDING)], name="idx_trip_events_time")

    # 16. gps_events (with TTL retention)
    settings = get_settings()
    retention_seconds = max(1, settings.GPS_HISTORY_RETENTION_DAYS) * 86400
    await db.gps_events.create_index([("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("recorded_at", DESCENDING)], name="idx_gps_events_vehicle_time")
    await db.gps_events.create_index([("location", GEOSPHERE)], name="idx_gps_events_location")
    await db.gps_events.create_index([("recorded_at", ASCENDING)], expireAfterSeconds=retention_seconds, name="idx_gps_events_ttl")

    # 17. vehicle_live_locations
    await db.vehicle_live_locations.create_index(
        [("school_id", ASCENDING), ("vehicle_id", ASCENDING)],
        unique=True,
        name="idx_live_loc_school_vehicle_unique",
    )
    await db.vehicle_live_locations.create_index([("location", GEOSPHERE)], name="idx_live_loc_location")

    # 18. geofence_events
    await db.geofence_events.create_index([("school_id", ASCENDING), ("trip_id", ASCENDING), ("timestamp", DESCENDING)], name="idx_geofence_trip_time")
    await db.geofence_events.create_index(
        [("school_id", ASCENDING), ("trip_id", ASCENDING), ("stop_id", ASCENDING), ("event_type", ASCENDING)],
        name="idx_geofence_trip_stop_type",
    )

    # --- Phase 3 Collections ---
    # 19. notifications
    await db.notifications.create_index([("school_id", ASCENDING), ("recipient_user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_notif_recipient_time")
    await db.notifications.create_index([("recipient_user_id", ASCENDING), ("is_read", ASCENDING)], name="idx_notif_unread")
    await db.notifications.create_index(
        [("dedup_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"dedup_key": {"$type": "string"}},
        name="idx_notif_dedup_unique",
    )

    # 20. notification_preferences
    await db.notification_preferences.create_index([("user_id", ASCENDING), ("school_id", ASCENDING)], unique=True, name="idx_notif_pref_user_unique")

    # 21. emergency_events
    await db.emergency_events.create_index([("school_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)], name="idx_emerg_school_status")
    await db.emergency_events.create_index([("school_id", ASCENDING), ("trip_id", ASCENDING)], name="idx_emerg_trip")

    # 22. parent_invitations (single-use activation tokens)
    await db.parent_invitations.create_index([("token_hash", ASCENDING)], unique=True, name="idx_parent_inv_token_unique")
    await db.parent_invitations.create_index([("school_id", ASCENDING), ("parent_id", ASCENDING)], name="idx_parent_inv_parent")
    await db.parent_invitations.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="idx_parent_inv_ttl")

    # 23. transport_intentions (daily parent travel confirmation)
    await db.transport_intentions.create_index(
        [("school_id", ASCENDING), ("student_id", ASCENDING), ("date", ASCENDING)],
        unique=True,
        name="idx_intentions_school_student_date_unique",
    )

    # 24. parent_requests (self-service transport & support requests)
    await db.parent_requests.create_index([("school_id", ASCENDING), ("parent_id", ASCENDING), ("created_at", DESCENDING)], name="idx_preq_parent_time")
    await db.parent_requests.create_index([("school_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)], name="idx_preq_school_status")

    # 25. authorized_pickups
    await db.authorized_pickups.create_index([("school_id", ASCENDING), ("student_id", ASCENDING), ("status", ASCENDING)], name="idx_auth_pickup_student")

    # 26. recurring_trip_schedules
    await db.recurring_trip_schedules.create_index([("school_id", ASCENDING), ("active", ASCENDING)], name="idx_rec_sched_school_active")

    # 27. vehicle_documents (compliance & expiry tracking)
    await db.vehicle_documents.create_index([("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("doc_type", ASCENDING)], name="idx_veh_doc_type")
    await db.vehicle_documents.create_index([("school_id", ASCENDING), ("expiry_date", ASCENDING)], name="idx_veh_doc_expiry")

    # 28. vehicle_substitutions
    await db.vehicle_substitutions.create_index(
        [("school_id", ASCENDING), ("original_vehicle_id", ASCENDING), ("start_date", ASCENDING), ("end_date", ASCENDING)],
        name="idx_veh_sub_range",
    )

    # 29. scheduler_locks & scheduler_runs
    await db.scheduler_locks.create_index([("lock_name", ASCENDING)], unique=True, name="idx_sched_lock_name_unique")
    await db.scheduler_runs.create_index([("started_at", DESCENDING)], name="idx_sched_runs_time")

    # Partial unique index on trips to prevent duplicate active daily trip instances
    await db.trips.create_index(
        [("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("route_id", ASCENDING), ("trip_type", ASCENDING), ("scheduled_date", ASCENDING)],
        unique=True,
        partialFilterExpression={"is_active_instance": True},
        name="idx_trips_unique_daily_instance",
    )
    await db.emergency_events.create_index([("reported_by_user_id", ASCENDING), ("created_at", DESCENDING)], name="idx_emerg_reporter")

    # 30. Intelligent Operations, Route Optimization, Safety, ETA & GPS Health
    await db.route_optimization_recommendations.create_index(
        [("school_id", ASCENDING), ("route_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_route_opt_school_route",
    )
    await db.driving_safety_events.create_index(
        [("school_id", ASCENDING), ("status", ASCENDING), ("last_observed_at", DESCENDING)],
        name="idx_safety_school_status",
    )
    await db.driving_safety_events.create_index(
        [("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("event_type", ASCENDING)],
        name="idx_safety_vehicle_type",
    )
    await db.vehicle_safety_state.create_index(
        [("school_id", ASCENDING), ("vehicle_id", ASCENDING)],
        unique=True,
        name="idx_safety_state_unique",
    )
    await db.eta_predictions.create_index(
        [("school_id", ASCENDING), ("trip_id", ASCENDING)],
        unique=True,
        name="idx_eta_pred_trip_unique",
    )
    await db.device_health_stats.create_index(
        [("school_id", ASCENDING), ("vehicle_id", ASCENDING)],
        name="idx_dev_health_stats_veh",
    )
    await db.device_health_events.create_index(
        [("school_id", ASCENDING), ("vehicle_id", ASCENDING), ("status", ASCENDING)],
        name="idx_dev_health_events_status",
    )
    await db.announcements.create_index(
        [("school_id", ASCENDING), ("active", ASCENDING), ("created_at", DESCENDING)],
        name="idx_announcements_school_time",
    )

    logger.info("MongoDB indexes ensured successfully.")

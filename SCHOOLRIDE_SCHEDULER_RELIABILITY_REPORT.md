# SchoolRide — Scheduler Reliability & Distributed Locking Report

**Date:** 2026-12-19

---

## 1. Lease & Coordination Architecture

Implemented in [scheduler_service.py](file:///c:/Users/Jitesh/Desktop/SchoolRide/backend/app/services/scheduler_service.py) and [indexes.py](file:///c:/Users/Jitesh/Desktop/SchoolRide/backend/app/database/indexes.py):

- **Atomic Lease Acquisition:** `_acquire_distributed_lock` uses `find_one_and_update` on `{"lock_name": LOCK_NAME, "lease_until": {"$lte": now}}` followed by `insert_one` guarded by unique index `idx_sched_lock_name_unique`.
- **Crash Recovery (Bounded TTL Lease):** If a worker crashes while holding the lock, `lease_until` expires automatically (default `max(30, SCHEDULER_INTERVAL_SECONDS - 5)` seconds) so the next healthy worker claims the lock cleanly.
- **Safe Lease Renewal:** `_renew_distributed_lock` extends `lease_until` per school during multi-school ticks, matching `owner_id == _INSTANCE_ID`.
- **Owner-Only Release:** `_release_distributed_lock` expires the lease only when `owner_id == _INSTANCE_ID`.
- **Timezone-Aware Date Boundaries:** Resolves each school's `configuration.timezone` via Python `zoneinfo.ZoneInfo` before computing `school_today`.
- **Duplicate Trip Prevention:** Even if a lease edge case occurred, `idx_trips_unique_daily_instance` on `(school_id, vehicle_id, route_id, trip_type, scheduled_date)` (`partialFilterExpression={"is_active_instance": True}`) prevents duplicate daily trips atomically.
- **Monitoring:** `scheduler_runs` records `started_at`, `finished_at`, `status`, and `summary`, exposed via `GET /api/v1/admin/scheduler/status`.

# SchoolRide — Automated Recurring Transport & Calendar Design

**Date:** 2026-12-19

---

## 1. Core Separation: Permanent Assignment vs. Daily Trip Instance

1. **Recurring Student Transport Assignment (`student_transport_allocations`)** — Permanent/long-term configuration per student:
   - Existing fields preserved (`school_id`, `student_id`, `vehicle_id`, `morning_route_id`, `morning_stop_id`, `afternoon_route_id`, `afternoon_stop_id`, `allocation_status`: `ACTIVE` | `SUSPENDED` | `INACTIVE`).
   - New backward-compatible fields (safe defaults for existing records):
     - `morning_enabled: bool = True`
     - `afternoon_enabled: bool = True`
     - `recurrence_pattern: "SCHOOL_WORKING_DAY" | "MON_FRI" | "MON_SAT" | "EVERY_DAY" | "WEEKENDS" | "CUSTOM"` (default `"SCHOOL_WORKING_DAY"`)
     - `custom_weekdays: List[str]` (`["MON", ...]`)
     - `effective_start_date: Optional[str]` (`YYYY-MM-DD`)
     - `effective_end_date: Optional[str]` (`YYYY-MM-DD`)
     - `special_instructions: Optional[str]`
2. **School Academic Calendar (`school_calendar` + `SchoolConfig`)**
   - `SchoolConfig`: `timezone` (default `"UTC"`), `auto_trip_generation_enabled` (default `True`), `working_days` (default `["MON","TUE","WED","THU","FRI"]`).
   - `school_calendar` entries: `event_type`: `HOLIDAY` | `VACATION` | `SPECIAL_WORKING_DAY` | `CLOSURE`, `is_holiday: bool`, `title`, `override_allow_trips: bool`.
   - `SCHOOL_WORKING_DAY` checks `school_calendar` first (`SPECIAL_WORKING_DAY` → working; `HOLIDAY`/`VACATION`/`CLOSURE` unless `override_allow_trips=True` → non-working), then falls back to `school.configuration.working_days`.
3. **Vehicle Substitutions (`vehicle_substitutions`) & Driver Absences**
   - Temporary date-range vehicle substitution (`original_vehicle_id`, `substitute_vehicle_id`, `start_date`, `end_date`, `reason`) validates capacity & `ACTIVE` status without modifying `student_transport_allocations`.
   - Driver `availability_status = ON_LEAVE` or `INACTIVE` flags affected trips; admin can assign an active replacement driver (`POST /trips/{id}/assign-driver` or `POST /trips/{id}/substitute-vehicle`).
4. **Assignment-Driven Trip Generation & Preview (`POST /trips/generate/preview`, `POST /trips/generate/confirm`)**
   - Evaluates active recurring assignments for `target_date`:
     - Resolves vehicle (applying active `vehicle_substitutions`), route, and driver.
     - Groups eligible students by `(school_id, effective_vehicle_id, route_id, trip_type)` — **one trip per vehicle+route+direction**, never one trip per student.
     - Applies `transport_intentions` (`NONE`, `MORNING_ONLY`, `AFTERNOON_ONLY`) -> initializes `NOT_EXPECTED` (preserving permanent assignment).
     - Enforces partial unique index on `trips` `(school_id, vehicle_id, route_id, trip_type, scheduled_date)` where `status != "CANCELLED"`.
     - Records generation exceptions (`MISSING_DRIVER`, `VEHICLE_MAINTENANCE`, `CAPACITY_EXCEEDED`) when a trip cannot be safely created.
5. **Distributed Scheduler Coordination (`scheduler_locks` & `scheduler_runs`)**
   - Atomic MongoDB lease (`find_one_and_update` with `lease_until`) ensures only one backend worker executes a tick at a time.
   - `scheduler_runs` stores heartbeat, `last_success_at`, `trips_created`, `escalated`, and missed-execution recovery (`lookback` for today if missed during downtime).

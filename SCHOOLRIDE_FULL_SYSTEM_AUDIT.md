# SchoolRide — Full System Architecture & Readiness Audit

**Date:** 2026-12-19  
**Baseline Verified Before Optimization:**  
- Backend `pytest`: **22/22 passed** (`19.11s`)  
- Frontend `tsc && vite build`: **Passed** (`1693` modules, `0` TS errors)  
- Playwright Chromium UI: **10/10 passed** (`1.7m`, `0` console/page/5xx errors)  
- Live Phase 3 E2E (Atlas + WS): **15/15 passed**

---

## 1. Existing Architecture Summary

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, React Router, Leaflet/OSM, centralized Axios client (`frontend/src/services/api.ts`), in-memory JWT + HttpOnly refresh rotation (`AuthContext.tsx`), and WebSocket hook (`useTrackingSocket.ts`).
- **Backend:** FastAPI (`backend/app/main.py`), Pydantic v2, Motor/PyMongo against MongoDB Atlas, optional Redis/Valkey cache with MongoDB fallback, Argon2id password hashing, and in-process `asyncio` scheduler (`scheduler_service.py`).
- **Database:** 27 MongoDB collections with `2dsphere` geospatial indexes, partial unique constraints, and 30-day TTL on `gps_events`.

---

## 2. Identified Architectural Weaknesses & Operational Gaps

### Gap 1: Recurring Trips Are Route-Schedule-Driven Rather Than Student-Assignment-Driven
- `recurring_trip_schedules` (added in Stage D) generates trips from static route schedules, **not** from recurring student transport assignments (`student_transport_allocations`).
- `student_transport_allocations` lacks `recurrence_pattern` (`SCHOOL_WORKING_DAY`, `MON_FRI`, `MON_SAT`, `EVERY_DAY`, `WEEKENDS`, `CUSTOM`), `custom_weekdays`, `morning_enabled`, `afternoon_enabled`, `effective_start_date`, `effective_end_date`, `special_instructions`, and `SUSPENDED` status.
- There is no **Trip Generation Preview** endpoint/UI showing eligible students, excluded students (due to parent cancellations or suspension), capacity utilization, missing drivers, or vehicle maintenance blocks before generation.

### Gap 2: School Academic Calendar Management Module Missing
- `school_calendar` collection and unique index `(school_id, date)` exist in `indexes.py`, and `operations_service.py` reads `is_holiday: True`, **but there is no API or Admin UI** to create/edit/delete holidays, vacation ranges, special working Saturdays, or CSV holiday imports, nor a `timezone` / `auto_trip_generation_enabled` setting on `schools`.

### Gap 3: No Vehicle Substitution or Driver Absence / Replacement Workflow
- If a vehicle breaks down or enters `MAINTENANCE`, or a driver goes `ON_LEAVE`, there is no temporary date-scoped **Vehicle Substitution** or **Temporary Replacement Driver** workflow that preserves permanent student assignments.
- `start_trip` checks basic active status, but there is no formal `READY` / `WARNING` / `BLOCKED` readiness gate with explicit authorized override + reason logging.

### Gap 4: Scheduler Multi-Instance Lock, Heartbeat & Missed-Execution Recovery
- `scheduler_service.py` runs an `asyncio` loop in-process, **without** a MongoDB atomic distributed lock (`scheduler_locks`) or persistent `scheduler_runs` / heartbeat tracking, and **without** a unique index on `trips` preventing concurrent workers from inserting duplicate daily trips.

### Gap 5: N+1 Queries & Missing Compound Indexes
- `operations_service.list_recurring_schedules` and `list_vehicle_documents` perform per-document `find_one` queries inside loops.
- `trips` lacks a partial unique index preventing duplicate non-cancelled `(school_id, vehicle_id, route_id, trip_type, scheduled_date)` instances.
- `student_transport_allocations` lacks a compound index on `(school_id, allocation_status, effective_start_date)`.

### Gap 6: Academic Calendar Change Impact on Already-Generated Trips
- Turning a previously working day into a holiday does not warn or flag already-generated `SCHEDULED`/`READY` trips for admin confirmation before cancellation.

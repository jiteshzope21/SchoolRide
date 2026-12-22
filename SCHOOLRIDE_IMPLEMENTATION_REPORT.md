# SchoolRide — Intelligent Operations & Role-Based Experience Implementation Report

**Date:** 2026-12-19  
**Project Directory:** `C:\Users\Jitesh\Desktop\SchoolRide`

---

## 1. Existing Features Reused

- **Authentication, JWT, Refresh Rotation & RBAC**: `auth_service.py`, `dependencies/auth.py`, `security.py`.
- **School-Level Data Isolation & Ownership**: `school_id` scoping across MongoDB queries, `parent.linked_student_ids`, `driver.assigned_vehicle_id`, and WebSocket rooms.
- **Recurring Assignments, Academic Calendar & Scheduler**: `allocation_service.py`, `calendar_service.py`, `trip_generation_service.py`, `scheduler_service.py` (distributed lease lock + timezone awareness).
- **GPS Ingestion, Geofencing, Deviation & WebSockets**: `gps_service.py`, `geofence_service.py`, `deviation_service.py`, `websocket_manager.py`.
- **Leaflet Map Component**: `frontend/src/components/maps/SchoolMap.tsx`.

---

## 2. New & Upgraded Features Implemented

1. **Intelligent Dispatch & Conflict Detection**
   - Extended `trip_generation_service.py` to detect `VEHICLE_DOUBLE_BOOKED`, `DRIVER_DOUBLE_BOOKED`, `MISSING_ROUTE_STOPS`, `CAPACITY_EXCEEDED`, `VEHICLE_UNAVAILABLE`, `DRIVER_UNAVAILABLE`, and `DRIVER_LICENSE_EXPIRED`, with recommended unbooked vehicles/drivers and audited soft-conflict override.
   - Created `backend/app/api/v1/dispatch.py` (`GET /api/v1/dispatch/overview`, `POST /api/v1/dispatch/generate`).
   - Created `frontend/src/pages/admin/DispatchPage.tsx` (`/admin/dispatch`).
2. **Provider-Independent Route Optimization**
   - Extended `backend/app/integrations/maps/routing.py` with `ValhallaRoutingProvider`, Redis route/matrix caching, `ROUTING_TIMEOUT_SECONDS`, and `calculate_matrix` (OSRM `/table` + Haversine fallback).
   - Created `backend/app/services/route_optimization_service.py` (Nearest-Neighbour + 2-Opt + capacity utilization + honest `is_road_network_verified` flag) and `backend/app/api/v1/route_optimization.py`.
   - Created `frontend/src/pages/admin/RouteOptimizationPage.tsx` (`/admin/route-optimization`) with existing vs proposed polyline comparison, manual stop reordering, and accept/reject workflow.
3. **Explainable Rule-Based Driving Safety Monitoring**
   - Created `backend/app/services/safety_service.py` and `backend/app/api/v1/safety_events.py` (`GET /api/v1/safety-events`, `PATCH /api/v1/safety-events/{event_id}`).
   - Detects sustained speeding (ignoring poor-accuracy/implausible readings), excessive idling outside approved stop zones, out-of-hours movement, and route deviations with deduplication and neutral wording.
   - Created `frontend/src/pages/admin/SafetyEventsPage.tsx` (`/admin/safety-events`).
4. **Predictive ETA with Historical Calibration**
   - Upgraded `backend/app/services/eta_service.py` and `backend/app/schemas/monitoring.py` to blend live routing/GPS estimates with validated historical completed trip durations (`0.65` live / `0.35` historical), expose explicit `ETAConfidence`, and record `eta_predictions`.
5. **GPS Reliability & Device Health Dashboard**
   - Created `backend/app/services/gps_health_service.py` and `backend/app/api/v1/gps_health.py` (`GET /api/v1/gps-health`).
   - Tracks `invalid_reading_count`, `duplicate_reading_count`, `auth_failure_count`, `rate_limit_count`, `last_received_at`, `last_accepted_at`, optional `battery_level` (never defaults missing to 0%), `HEALTHY`/`DEGRADED`/`STALE`/`OFFLINE`/`UNKNOWN` classification, and auto-resolving `device_health_events`.
   - Created `frontend/src/pages/admin/GpsHealthPage.tsx` (`/admin/gps-health`).
6. **Role-Based Portals & Communication Centre**
   - Created `backend/app/api/v1/announcements.py` (`GET/POST/DELETE /api/v1/announcements`, `GET /api/v1/announcements/operational-alerts`).
   - Added `POST /api/v1/driver/report-issue` in `backend/app/api/v1/driver_portal.py`.
   - Upgraded `ParentPortalPage.tsx` (human-readable countdown + freshness badge + Communication tab separating School Announcements from Child Alerts) and `DriverPortalPage.tsx` (Report Issue modal + turn-by-turn navigation link).

---

## 3. Database & Index Additions

Added compound and unique indexes in `backend/app/database/indexes.py` for:
- `route_optimization_recommendations` (`idx_route_opt_school_route`)
- `driving_safety_events` (`idx_safety_school_status`, `idx_safety_vehicle_type`)
- `vehicle_safety_state` (`idx_safety_state_unique`)
- `eta_predictions` (`idx_eta_pred_trip_unique`)
- `device_health_stats` (`idx_dev_health_stats_veh`)
- `device_health_events` (`idx_dev_health_events_status`)
- `announcements` (`idx_announcements_school_time`)

---

## 4. Routing Provider & Deployment Notes

- Public OSRM (`https://router.project-osrm.org`) and public Valhalla (`https://valhalla1.openstreetmap.de`) demo servers are **not** suitable for unrestricted commercial production SLAs.
- Set `ROUTING_PROVIDER=osrm` or `ROUTING_PROVIDER=valhalla` with self-hosted `OSRM_BASE_URL` or `VALHALLA_BASE_URL` in `.env` for production deployments.
- When routing providers are unavailable, SchoolRide falls back to straight-line/Haversine calculations and explicitly marks outputs `is_approximate=True` / `APPROXIMATE_ONLY`.

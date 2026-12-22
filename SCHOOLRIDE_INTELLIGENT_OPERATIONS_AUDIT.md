# SchoolRide — Intelligent Operations System Audit

**Date:** 2026-12-19  
**Scope:** Full-stack audit of `C:\Users\Jitesh\Desktop\SchoolRide` prior to Intelligent Operations, Route Optimization & Role-Based Experience Upgrade.

---

## 1. Executive Summary

SchoolRide already possesses a strong multi-tenant (`school_id`) FastAPI + MongoDB + React + TypeScript + Leaflet foundation covering authentication, student/parent unified registration, recurring transport assignments, academic calendar, automatic trip generation with distributed MongoDB lease locking, GPS ingestion, WebSockets, geofencing, route deviation, ETA, notifications, SOS emergencies, compliance/maintenance, and analytics.

To reach commercial SaaS operational readiness, the audit identified specific gaps in **dispatch conflict detection & recommendation**, **road-network route optimization**, **explainable rule-based driving safety monitoring**, **historical ETA calibration**, **GPS device health diagnostics**, **parent communication separation (announcements vs child alerts)**, and **role-specific map-centric UX**.

---

## 2. Feature Audit Matrix

| Domain | Existing Implementation | Audit Classification | Required Upgrade |
| :--- | :--- | :--- | :--- |
| **Auth, JWT, Refresh Rotation & RBAC** | `auth_service.py`, `dependencies/auth.py`, `security.py` | **Implemented correctly** | Preserve; enforce on all new endpoints & add negative RBAC tests. |
| **School-Level Data Isolation** | `school_id` scoping across queries & WS rooms | **Implemented correctly** | Preserve across all new collections & endpoints. |
| **Recurring Assignments & Calendar** | `allocation_service.py`, `calendar_service.py`, `trip_generation_service.py` | **Implemented, requires improvement** | Add driver/vehicle double-booking conflict detection, actionable vehicle/driver recommendations, and audited conflict override. |
| **Scheduler & Distributed Locking** | `scheduler_service.py` (lease lock + renewal + `ZoneInfo`) | **Implemented correctly** | Reuse existing scheduler; surface scheduler run health in Dispatch & Alerts. |
| **Dispatch Operations** | Split across `TripPlanningPage.tsx` and `LiveFleetPage.tsx` | **Partially implemented** | Add unified **Dispatch Centre** (`/admin/dispatch`) with status buckets, conflict resolution, and one-click actions. |
| **Routing Provider Abstraction** | `integrations/maps/routing.py` (`OSRMRoutingProvider`, straight-line fallback) | **Implemented, requires improvement** | Add `ValhallaRoutingProvider` adapter, configurable caching, rate-limiting/timeouts, and explicit road-network vs approximate flags. |
| **Route Optimization** | None | **Missing** | Build `route_optimization_service.py` (Nearest-Neighbour + 2-Opt + capacity check) + `RouteOptimizationPage.tsx` with map comparison & approval workflow. |
| **Abnormal Driving Detection** | `deviation_service.py` (route deviation only) | **Partially implemented** | Add `safety_service.py` for sustained speeding, excessive idling, unusual stops, out-of-hours movement, deduplication, and `SafetyEventsPage.tsx`. |
| **Predictive ETA** | `eta_service.py` (live GPS + Haversine/OSRM) | **Implemented, requires improvement** | Add historical completed-trip duration aggregation (`eta_predictions`), weighted blending, and explicit confidence levels. |
| **GPS Reliability & Device Health** | `gps_service.py`, `gps_devices`, `vehicle_live_locations` | **Partially implemented** | Track invalid/duplicate/auth-fail/rate-limit counters, classify `HEALTHY`/`DEGRADED`/`STALE`/`OFFLINE`/`UNKNOWN`, auto-alert/recover, and build `GpsHealthPage.tsx`. |
| **Parent Live Tracking & Self-Service** | `portal_service.py`, `parent_self_service.py`, `ParentPortalPage.tsx` | **Implemented, requires improvement** | Simplify into parent-friendly Home + Countdown Card + Scoped Live Map + Cancellation Outcomes + Separated Communication Centre (Announcements vs Child Alerts). |
| **Driver Portal** | `driver_portal.py`, `DriverPortalPage.tsx` | **Implemented, requires improvement** | Add mobile-first Today's Trip + Route Map (next stop, navigation link) + Attendance + Issue/Breakdown/Delay reporting + SOS. |
| **Admin Live Fleet Map** | `LiveFleetPage.tsx` | **Implemented, requires improvement** | Add filters (active, delayed, GPS offline, deviated, emergency), vehicle health badges, and slide-over detail panel. |

---

## 3. Architectural Principles for Upgrade

1. **Zero Duplicate Infrastructure:** Reuse `trips`, `trip_attendance`, `routes`, `route_stops`, `gps_devices`, `vehicle_live_locations`, `notifications`, `audit_logs`, and `websocket_manager`.
2. **Additive Collections Only Where Justified:** Add `route_optimization_recommendations`, `driving_safety_events`, `eta_predictions`, `device_health_events`, and `announcements` — all `school_id`-scoped with compound indexes.
3. **Backward Compatibility:** Preserve all Phase 1–4 API contracts, routes, and existing test suites.

# SchoolRide — RBAC & Role-Based Map Visibility Matrix

**Date:** 2026-12-19

---

## 1. Backend Enforcement Principle

**Hiding UI elements in React is never authorization.** Every REST endpoint and WebSocket channel enforces:
1. Valid JWT signature, expiry, and `UserRole`.
2. `school_id` isolation from the authenticated token (`current_user.school_id`), never trusting client-supplied `school_id`.
3. Resource ownership checks (`parent.linked_student_ids` for `PARENT`, `driver._id` / `assigned_vehicle_id` for `DRIVER`).

---

## 2. Role-Based Map Visibility

| Capability / Layer | `SCHOOL_ADMIN` | `PARENT` | `DRIVER` |
| :--- | :---: | :---: | :---: |
| **All school vehicles** | Yes (school-scoped) | **Forbidden** | **Forbidden** |
| **Selected child's assigned bus** | Yes | **Yes (linked child only)** | N/A |
| **Driver's assigned vehicle** | Yes | N/A | **Yes (own vehicle only)** |
| **All school routes & stops** | Yes | **Forbidden** | **Forbidden** |
| **Relevant trip route & stops** | Yes | **Yes (selected child's trip)** | **Yes (own assigned trip)** |
| **School location marker** | Yes | Yes | Yes |
| **Operational / safety alerts** | Yes | **Forbidden** | **Own trip issues / SOS only** |
| **WebSocket `vehicle_location`** | All school vehicles | Linked children's active vehicles only | Own assigned vehicle only |

---

## 3. Endpoint Authorization Matrix (New & Upgraded Endpoints)

| Endpoint Group | Allowed Roles | Ownership / Scope Check |
| :--- | :--- | :--- |
| `/api/v1/dispatch/*` | `SCHOOL_ADMIN` | `school_id == actor.school_id` |
| `/api/v1/route-optimization/*` | `SCHOOL_ADMIN` | `school_id == actor.school_id` |
| `/api/v1/safety-events/*` | `SCHOOL_ADMIN` | `school_id == actor.school_id` |
| `/api/v1/gps-health/*` | `SCHOOL_ADMIN` | `school_id == actor.school_id` |
| `/api/v1/announcements` (POST/DELETE) | `SCHOOL_ADMIN` | `school_id == actor.school_id` |
| `/api/v1/announcements` (GET) | `SCHOOL_ADMIN`, `PARENT`, `DRIVER` | Filtered by `school_id` + `target_roles` |
| `/api/v1/driver-portal/report-issue` | `DRIVER` | Driver must own active/assigned trip & `school_id` |
| `/api/v1/parent-portal/live-tracking` | `PARENT` | `student_id in parent.linked_student_ids` + `school_id` |
| `/api/v1/parent-portal/intentions/*` | `PARENT`, `SCHOOL_ADMIN` | Parent ownership + cutoff check; Admin override |

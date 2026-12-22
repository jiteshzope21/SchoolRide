# SchoolRide — Security & RBAC Acceptance Report

**Date:** 2026-12-19  
**Scope:** Adversarial security, RBAC, WebSocket authorization, and credential-hygiene validation.

---

## 1. Findings & Fixes

| ID | Severity | Finding | Status |
| :--- | :---: | :--- | :--- |
| **SEC-01** | **HIGH** | `ws.py` (`PARENT` role) only added `allocation.vehicle_id` to `allowed_vehicle_ids`, omitting `afternoon_vehicle_id` and active `vehicle_substitutions`. | **Fixed & Verified** (`ws.py` now includes `afternoon_vehicle_id` and active `vehicle_substitutions`). |
| **SEC-02** | **HIGH** | `portal_service.py` (`_get_child_transport_detail`) only matched `trip.vehicle_id == alloc.vehicle_id`, missing trips using `afternoon_vehicle_id` or `substituted_from_vehicle_id`. | **Fixed & Verified** (`portal_service.py` now matches both and hydrates substitute vehicle/driver). |
| **SEC-03** | **LOW** | `ws.py` still accepts legacy `?token=` query parameter fallback for non-browser clients even though frontend uses first-message `{type: "auth", token}` auth. | **Documented** (recommend disabling query-string fallback in strict production reverse-proxy configs). |

---

## 2. Adversarial Verification Results

- **Cross-School Isolation**: `School B` admin cannot see `School A` vehicles in `/api/v1/gps-health` (`total_vehicles == 0`) and receives `404` when attempting `/api/v1/route-optimization/generate` on `School A`'s route (`test_adversarial_validation.py`).
- **Role-Based Endpoint Enforcement**: `PARENT` and `DRIVER` receive `403 Forbidden` on `/api/v1/dispatch/overview`, `/api/v1/route-optimization`, `/api/v1/safety-events`, `/api/v1/gps-health`, and `POST /api/v1/announcements` (`test_intelligent_operations.py`).
- **Driver Ownership**: `PARENT` and unrelated `DRIVER` receive `403 Forbidden` on `POST /api/v1/driver/report-issue` for another driver's trip (`test_intelligent_operations.py`).
- **Hardware Credential Hygiene**: `GET /api/v1/gps-health` and `GET /api/v1/gps/devices` never expose `api_key_hash` or `api_key_plaintext` after initial registration (`test_adversarial_validation.py`).

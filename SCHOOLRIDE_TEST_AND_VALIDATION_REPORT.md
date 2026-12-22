# SchoolRide — Test & Validation Report

**Date:** 2026-12-19  
**Project Directory:** `C:\Users\Jitesh\Desktop\SchoolRide`

---

## 1. Automated Test Results (Observed Post-Final Edit)

| Suite | Command | Result |
| :--- | :--- | :--- |
| **Backend `pytest` Suite** (`25/25`) | `backend\.venv\Scripts\python.exe -m pytest backend\tests` | **25 passed, 6 warnings in 16.90s** |
| **Playwright Chromium E2E UI Suite** (`10/10`) | `cd frontend; npm run test:e2e` | **10 passed (2.0m)** (`PW_SEED_OK`, `PW_CLEANUP_OK`) |
| **Frontend TypeScript & Vite Build** | `cd frontend; npm run build` | **Passed** (`✓ 1697 modules transformed`, `✓ built in 6.39s`, `0` TS errors) |

---

## 2. New Capabilities Verified in `test_intelligent_operations.py`

- **RBAC Negative Authorization**: Verified `PARENT` and `DRIVER` receive `403 Forbidden` on `/api/v1/dispatch/overview`, `/api/v1/route-optimization`, `/api/v1/safety-events`, `/api/v1/gps-health`, and `POST /api/v1/announcements`; `PARENT` and unauthorized `DRIVER` receive `403 Forbidden` on `/api/v1/driver/report-issue`.
- **Dispatch & Conflict Detection**: Verified `/api/v1/dispatch/overview` and `/api/v1/dispatch/generate` create expected trips idempotently.
- **Route Optimization**: Verified stop-sequence optimization, honest approximate verification note when OSRM is unreachable in sandbox, and `ACCEPTED` application updating stop sequence.
- **Rule-Based Safety Monitoring**: Verified single inaccurate GPS reading (`accuracy: 250.0m`) does not trigger speeding, 3 consecutive valid readings (`80.0 km/h`, `accuracy: 10.0m`) create a single deduplicated `SPEEDING` event, and Admin review transitions it to `RESOLVED`.
- **GPS Health Diagnostics**: Verified `HEALTHY` classification and `battery_level is None` when battery is not supplied.
- **Historical Predictive ETA**: Verified `compute_trip_eta` incorporates completed historical trips (`historical_sample_count == 2`, `confidence == MODERATE_CONFIDENCE`).
- **Role-Scoped Announcements**: Verified `PARENT` receives `PARENT`-targeted announcements while `DRIVER` does not.

---

## 3. Known Limitations & Production Requirements

- **Routing Provider SLAs**: Public OSRM/Valhalla demo servers are rate-limited; production deployments should configure self-hosted OSRM or Valhalla via `OSRM_BASE_URL` / `VALHALLA_BASE_URL`.
- **Physical Hardware & Mobile Background GPS**: Hardware GPS (`X-Device-Key`) and mobile GPS were verified via API and browser tests; physical tracker hardware and real iOS/Android background browser throttling require on-device pilot testing.
- **External Push/SMS/Email**: `InAppOnlyProvider` is active by default; external providers remain optional and disabled unless explicitly configured.

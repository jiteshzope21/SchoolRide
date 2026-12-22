# SchoolRide — Final Pilot Readiness Report

**Date:** 2026-12-19  
**Project Directory:** `C:\Users\Jitesh\Desktop\SchoolRide`

---

## 1. Pilot Readiness Decision

**Decision: `READY WITH RESTRICTIONS`**

SchoolRide is ready for a **controlled, single-school pilot** using in-app notifications, driver mobile web GPS (foreground), and MongoDB Atlas + optional Redis caching. Before scaling to unrestricted commercial production across multiple schools, the operational restrictions in Section 4 must be addressed.

---

## 2. Severity Summary of Audit Findings & Fixes

| ID | Severity | Area | Summary & Resolution |
| :--- | :---: | :--- | :--- |
| **SEC-01** | **HIGH** | WebSocket RBAC (`ws.py`) | Parent WebSocket `allowed_vehicle_ids` omitted `afternoon_vehicle_id` and active `vehicle_substitutions`. **Fixed & verified.** |
| **SEC-02** | **HIGH** | Parent Transport (`portal_service.py`) | `_get_child_transport_detail` did not match trips on `afternoon_vehicle_id` or `substituted_from_vehicle_id`. **Fixed & verified.** |
| **UX-01** | **HIGH** | Parent Portal (`ParentPortalPage.tsx`) | Duplicate `loadData` re-fetch loop on initial mount fixed (`[]` dependency array). **Fixed & verified.** |
| **OPT-01** | **MEDIUM** | Route Optimization (`route_optimization_service.py`) | Added explicit rejection of `(0.0, 0.0)` and out-of-range stop coordinates. **Fixed & verified.** |
| **SEC-03** | **LOW** | WebSocket Auth (`ws.py`) | Legacy `?token=` query parameter fallback remains on backend; recommend disabling in production reverse-proxy configs. |
| **GPS-01** | **INFORMATIONAL** | Routing Timeout (`config.py`) | `ROUTING_TIMEOUT_SECONDS` tuned to `3.5s` for responsive Parent/Admin dashboards. |

---

## 3. Final Post-Fix Verification Results

| Suite | Command | Observed Result |
| :--- | :--- | :--- |
| **Backend `pytest` Suite** (`28/28`) | `backend\.venv\Scripts\python.exe -m pytest backend\tests` | **28 passed, 6 warnings in 20.32s** |
| **Playwright Chromium E2E UI Suite** (`10/10`) | `cd frontend; npm run test:e2e` | **10 passed (2.1m)** (`PW_SEED_OK`, `PW_CLEANUP_OK`) |
| **Frontend TypeScript & Vite Build** | `cd frontend; npm run build` | **Passed** (`✓ 1697 modules transformed`, `0` TS errors) |

---

## 4. Pilot Restrictions & Production Prerequisites

1. **Routing Infrastructure**: Public OSRM/Valhalla demo servers are rate-limited and unsuitable for commercial SLAs; deploy self-hosted OSRM or Valhalla for production routing and optimization.
2. **Physical GPS Hardware & Mobile Background GPS**: Hardware GPS (`X-Device-Key`) and mobile GPS were verified via API/simulations and browser tests; physical tracker hardware and iOS/Android background browser GPS throttling require on-vehicle pilot verification.
3. **External Notifications**: `InAppOnlyProvider` is active by default; SMS/Email/FCM push remain disabled unless explicitly configured.
4. **Redis / Valkey**: Development and tests ran gracefully with Redis fallback; production multi-instance deployments should run a dedicated Redis/Valkey instance for rate-limiting and live cache performance.

---

## 5. Validation Reports Index

- [SCHOOLRIDE_SECURITY_ACCEPTANCE_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_SECURITY_ACCEPTANCE_REPORT.md)
- [SCHOOLRIDE_ROUTE_OPTIMIZATION_VALIDATION.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_ROUTE_OPTIMIZATION_VALIDATION.md)
- [SCHOOLRIDE_DISPATCH_RELIABILITY_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_DISPATCH_RELIABILITY_REPORT.md)
- [SCHOOLRIDE_GPS_AND_ETA_VALIDATION.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_GPS_AND_ETA_VALIDATION.md)
- [SCHOOLRIDE_REAL_WORLD_WORKFLOW_TESTS.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_REAL_WORLD_WORKFLOW_TESTS.md)

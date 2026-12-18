# SchoolRide — Real-World Operational & Regression Test Report

**Date:** 2026-12-19  
**Project Directory:** `C:\Users\Jitesh\Desktop\SchoolRide`

---

## 1. Test Execution Summary (Post-Final Edit)

| Suite | Command | Total | Passed | Failed | Skipped | Verification Category |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| **Backend `pytest` Suite** | `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` | 23 | 23 | 0 | 0 | Automated-test verified (`22.18s`) |
| **Playwright Chromium UI Suite** | `cd frontend; npm run test:e2e` | 10 | 10 | 0 | 0 | Browser verified across Desktop (`1280x800`), Tablet (`768x1024`), & Mobile (`390x844`), `PW_SEED_OK run_id=7db652be`, `PW_CLEANUP_OK` (`1.8m`) |
| **Live Phase 3 E2E (Proxy + Atlas)** | `$env:BACKEND_URL='http://localhost:5173'; backend\.venv\Scripts\python.exe scripts\phase3_e2e_test.py` | 15 | 15 | 0 | 0 | Live MongoDB Atlas & WebSocket verified (`run_id=5c24f9bd`, `57s`) |
| **Frontend TypeScript & Vite Build** | `cd frontend; npm run build` | 1 | 1 | 0 | 0 | Automated-test verified (`1693` modules, `0` TS errors, `10.54s`) |

---

## 2. Real-World Scenarios A–L Verification Matrix

Verified in [test_part10_real_world_scenarios.py](file:///c:/Users/Jitesh/Desktop/SchoolRide/backend/tests/test_part10_real_world_scenarios.py):

| Scenario | Description | Result |
| :--- | :--- | :---: |
| **A: Normal School Week** | Multiple students grouped into 1 vehicle+route trip per direction on Mon–Fri; holidays excluded | **PASS** |
| **B: Saturday Working Day** | `SPECIAL_WORKING_DAY` generates trips on Saturday; ordinary Sunday remains excluded | **PASS** |
| **C: Parent Cancellation** | Morning-only cancellation excludes student from morning roster (`NOT_EXPECTED`, not `NOT_BOARDED`); afternoon stays `EXPECTED` | **PASS** |
| **D: Transport Suspension** | `SUSPENDED` assignment excluded from preview/generation; `ACTIVE` restores inclusion | **PASS** |
| **E: Vehicle Breakdown & Substitution** | `MAINTENANCE` vehicle flagged `VEHICLE_UNAVAILABLE`; temporary substitution generates trip while preserving permanent allocation | **PASS** |
| **F: Driver Absence & Replacement** | Expired license driver rejected (`400`); qualified active replacement assigned (`200`) | **PASS** |
| **G: Capacity Exceeded** | Over-capacity assignment rejected (`409 Conflict`) | **PASS** |
| **H & I: Downtime Recovery & Distributed Lock** | Active `scheduler_locks` lease blocks overlapping worker (`skipped_lock=True`); subsequent ticks recover cleanly with `0` duplicates | **PASS** |
| **J: Calendar Change Impact** | Converting working day with existing `READY` trips into `CLOSURE` returns `409` until `confirm_cancel_trips=True` | **PASS** |
| **K: Morning & Afternoon Separation** | Independent trip instances, rosters, and attendance states | **PASS** |
| **L: Multi-School Isolation** | School 2 sees `0` School 1 trips, assignments, or emergencies | **PASS** |

---

## 3. Honest Verification Boundaries

- **Implemented & Automated-Test Verified:** All 23 backend tests, 10 Playwright UI tests (Desktop/Tablet/Mobile), and TypeScript/Vite build.
- **Live Database & WebSocket Verified:** Live MongoDB Atlas index creation (`29` collections/indexes), Playwright seeded UI runs, and 15/15 Phase 3 E2E API/WS suite.
- **Not Physically Tested / Requires External Infrastructure:** Physical GPS hardware trackers, real Android/iOS mobile background GPS behavior, external SMS/Email/FCM push delivery, and multi-day real-school pilot operation.

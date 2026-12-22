# SchoolRide — Dispatch Reliability Report

**Date:** 2026-12-19

---

## 1. Findings

| ID | Severity | Finding | Status |
| :--- | :---: | :--- | :--- |
| **DSP-01** | **INFORMATIONAL** | In-process `asyncio.gather` on `run_scheduler_tick_once` completes a single-school no-op tick before the second coroutine starts, releasing the lock cleanly between sequential runs; atomic exclusion while held is enforced by `_acquire_distributed_lock`. | **Verified** (`got1=True`, `got2=False` while held; `got3=True` after release). |

---

## 2. Verified Scenarios

- **Duplicate Prevention**: Unique partial index `idx_trips_unique_daily_instance` + `DuplicateKeyError` handling prevent duplicate active daily trips.
- **Conflict Detection & Recommendations**: `VEHICLE_DOUBLE_BOOKED`, `DRIVER_DOUBLE_BOOKED`, `CAPACITY_EXCEEDED`, `VEHICLE_UNAVAILABLE`, `DRIVER_UNAVAILABLE`, `DRIVER_LICENSE_EXPIRED`, and `MISSING_ROUTE_STOPS` are detected in `preview_trips_for_date` with unbooked alternative vehicle/driver suggestions.
- **Hard vs Soft Blockers**: `VEHICLE_UNAVAILABLE`, `DRIVER_UNAVAILABLE`, and `DRIVER_LICENSE_EXPIRED` cannot be bypassed even with `allow_override=True`.
- **2-Week 100-Student Simulation**: Verified in `test_stage6_simulation.py` (`40` Wk1 trips, working Saturday included, Sunday & holiday excluded, breakdown/leave flagged).

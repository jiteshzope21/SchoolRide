# SchoolRide — GPS Health & Predictive ETA Validation Report

**Date:** 2026-12-19

---

## 1. Findings

| ID | Severity | Finding | Status |
| :--- | :---: | :--- | :--- |
| **GPS-01** | **INFORMATIONAL** | `ROUTING_TIMEOUT_SECONDS` reduced from `8.0s` to `3.5s` so slow/unreachable external routing servers do not stall `/parent/dashboard` beyond UI loading thresholds. | **Fixed & Verified** (`parent-portal.spec.ts` passes). |
| **GPS-02** | **INFORMATIONAL** | Missing battery metadata is preserved as `null` (`None`), never coerced to `0%`. | **Verified** (`test_intelligent_operations.py`). |

---

## 2. GPS Health & ETA Verification

- **Health Classification**: `classify_vehicle_health` accurately distinguishes `HEALTHY`, `STALE` (`> GPS_STALE_LIVE_SECONDS`), `OFFLINE` (`> GPS_OFFLINE_THRESHOLD_SECONDS`), `DEGRADED` (`accuracy > GPS_DEGRADED_ACCURACY_METERS`), and `UNKNOWN`.
- **Historical ETA Filtering**: Verified in `test_dispatch_concurrency_scheduler_locking_and_eta_mae` that `CANCELLED` trips (`9999s`) and corrupted short trips (`15s < 60s`) are excluded, leaving `historical_sample_count=5` and `historical_avg_duration_seconds=1200.0`.
- **Confidence Calibration**: Verified `MODERATE_CONFIDENCE` when historical samples `>= 2` and `APPROXIMATE_ONLY` fallback when routing/GPS data is unavailable.
- **Limitation**: Real-world MAE across multi-week school routes requires live pilot trip completion data; current validation uses controlled historical trip fixtures.

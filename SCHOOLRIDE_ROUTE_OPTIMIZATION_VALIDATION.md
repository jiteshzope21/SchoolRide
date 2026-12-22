# SchoolRide — Route Optimization Validation Report

**Date:** 2026-12-19

---

## 1. Findings & Fixes

| ID | Severity | Finding | Status |
| :--- | :---: | :--- | :--- |
| **OPT-01** | **MEDIUM** | `route_optimization_service.py` did not reject `(0.0, 0.0)` or out-of-range stop coordinates prior to optimization. | **Fixed & Verified** (added explicit coordinate validation raising `400 BadRequestException`). |
| **OPT-02** | **INFORMATIONAL** | Public OSRM/Valhalla demo servers are unavailable in offline/sandbox environments and rate-limited in production. | **Mitigated** (`is_road_network_verified=False` and `"Approximate geographic calculation only"` warning displayed). |

---

## 2. Algorithm & Workflow Verification

- **Nearest-Neighbour + 2-Opt Improvement**: Verified in `test_route_optimization_2opt_improvement_and_invalid_coords` that zig-zag stop ordering (`cost=29`) is reduced to optimal sweep order (`cost=12`).
- **Honest Fallback Rule**: When OSRM is unreachable, `is_road_network_verified` is `False` and the UI displays an amber `"Approximate Only"` warning.
- **Human-in-the-Loop Governance**: Suggestions remain `PROPOSED` until Admin clicks **Accept & Apply** (with optional manual `custom_stop_ids` reordering) or **Reject**, both recorded in `audit_logs`.

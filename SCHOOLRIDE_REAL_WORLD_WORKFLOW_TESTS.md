# SchoolRide — Real-World Workflow Tests Report

**Date:** 2026-12-19

---

## 1. Scenario Coverage Matrix

| Scenario | Description | Verification Source | Result |
| :--- | :--- | :--- | :---: |
| **A** | Parent cancels morning transport before cutoff | `test_stage_b_parent_self_service.py`, `test_stage6_simulation.py` | **PASS** |
| **B** | Parent cancels after configured cutoff | `test_stage_b_parent_self_service.py` | **PASS** |
| **C** | Parent cancels after child has boarded | `test_stage_b_parent_self_service.py` | **PASS** |
| **D / E** | Driver marks student boarded & dropped off | `test_phase2_trips_attendance.py`, `driver-portal.spec.ts` | **PASS** |
| **F / H** | Bus delayed / breakdown reported by driver | `test_intelligent_operations.py` (`POST /driver/report-issue`) | **PASS** |
| **G** | GPS becomes stale while bus continues journey | `test_adversarial_validation.py`, `ParentPortalPage.tsx` (`STALE LOCATION`) | **PASS** |
| **I** | Emergency SOS raised & escalated | `test_stage_c_emergencies.py`, `driver-portal.spec.ts`, `admin-emergencies.spec.ts` | **PASS** |
| **J** | Multiple children on different buses (incl. AM/PM) | `parent-portal.spec.ts`, `ws.py`, `portal_service.py` | **PASS** |

---

## 2. Frontend Performance Finding & Fix

- **UX-01 (HIGH)**: `ParentPortalPage.tsx` had `selectedChildId` in `loadData`'s `useCallback` dependency array, causing a duplicate `/parent/dashboard` fetch on initial mount. Fixed to `setSelectedChildId((prev) => prev || ...)` with `[]` dependencies; verified with `parent-portal.spec.ts`.

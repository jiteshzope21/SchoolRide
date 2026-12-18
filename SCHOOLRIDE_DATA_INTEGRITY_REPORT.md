# SchoolRide — Data Integrity & Immutability Report

**Date:** 2026-12-19

---

## 1. Assignment & Trip Mutation Rules

| Event | Effect on Future Unstarted Trips (`SCHEDULED` / `READY`) | Effect on Started / Completed Trips |
| :--- | :--- | :--- |
| **Student changes vehicle / route / stop** | Future generated trips use updated assignment; active allocations remain unique per student (`idx_alloc_active_student_unique`). | **Immutable** — existing `IN_PROGRESS` / `COMPLETED` trips and attendance are never rewritten. |
| **Student temporarily suspended (`SUSPENDED`)** | Future `SCHEDULED`/`READY` `trip_attendance` rows marked `NOT_EXPECTED`; excluded from new trip generation. | **Immutable** — historical attendance preserved. |
| **Student permanently deactivated (`INACTIVE`)** | Allocation deactivated; future `SCHEDULED`/`READY` rows marked `NOT_EXPECTED`. | **Immutable** — historical records preserved. |
| **Parent changes intention (`>= today`)** | Updates `SCHEDULED`/`READY` `trip_attendance` between `EXPECTED` and `NOT_EXPECTED` (never `NOT_BOARDED`). | **Blocked (`400`)** once student is `BOARDED`/`DROPPED_OFF`/`ABSENT` or past school cutoff. |
| **Admin converts working day to holiday** | Returns `409 Conflict` if `SCHEDULED`/`READY` trips exist unless `confirm_cancel_trips=True`. | **Immutable** — `IN_PROGRESS`/`COMPLETED` trips are never cancelled by calendar edits. |
| **Temporary vehicle substitution** | Applies to `SCHEDULED`/`READY` trips in `[start_date, end_date]` and new generation; permanent allocation unchanged. | **Immutable** — completed trips retain actual vehicle used. |

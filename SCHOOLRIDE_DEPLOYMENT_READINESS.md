# SchoolRide — Production Deployment Readiness Assessment

**Date:** 2026-12-19

---

## 1. Readiness Matrix

| Capability | Status | Notes |
| :--- | :--- | :--- |
| **Auth, RBAC, Tenant & Ownership Isolation** | **Automated & Live Verified** | Argon2id, HttpOnly refresh rotation, first-message WS JWT, `school_id` & parent-child checks |
| **Unified Student-Parent Registration & Bulk CSV** | **Automated & Browser Verified** | Normalized mobile reuse, `PENDING_ACTIVATION` single-use tokens, rollback on insert failure |
| **Recurring Assignments, Calendar & Trip Generation** | **Automated & Browser Verified** | Grouped vehicle-route trips, `NOT_EXPECTED` intentions, holiday confirmation, distributed lock |
| **Vehicle Substitution & Driver Replacement** | **Automated & Browser Verified** | Date-scoped substitutions preserving permanent allocations; license expiry enforcement |
| **Emergency SOS & Autonomous Escalation** | **Automated & Browser Verified** | Depot/pre-trip SOS, GPS-unavailable fallback, 5-min autonomous escalation, WS alerts |
| **Live MongoDB Atlas Persistence & Indexes** | **Live Verified** | All 29 collections/indexes ensured on Atlas; `phase3_e2e_test.py` & Playwright seeded runs passed |
| **External SMS / Email / FCM Push** | **Requires External Config** | `InAppOnlyProvider` active by default; configure SMTP/FCM/SMS credentials before enabling |
| **Physical GPS Hardware & Mobile Background GPS** | **Requires Physical Testing** | API/simulated GPS verified; vendor hardware bench test & real mobile field trial required |
| **Real-School Pilot Rollout** | **Requires Pilot Validation** | Multi-day operational pilot with school transport coordinators, drivers, and parents |

---

## 2. Production Configuration Checklist

1. **HTTPS & WSS Mandatory:** Set `COOKIE_SECURE=true` and terminate TLS at Nginx/Caddy with WebSocket `Upgrade` headers.
2. **Secrets & Simulation Flag:** Set strong unique 32+ char `APP_SECRET_KEY` and `JWT_SECRET_KEY`; set `SIMULATED_GPS_ENABLED=false`.
3. **CORS:** Restrict `FRONTEND_URL` to exact production origin(s).
4. **Scheduler & Scaling:** For single-worker Uvicorn, keep `SCHEDULER_ENABLED=true`. For multi-worker deployments, `scheduler_locks` prevents duplicate execution, or run a dedicated single-scheduler worker with `SCHEDULER_ENABLED=false` on API replicas.
5. **Maps & Routing:** Self-host OSRM/Nominatim for production SLAs; public demo servers are rate-limited.
6. **Backups & Retention:** `gps_events` uses a 30-day TTL (`GPS_HISTORY_RETENTION_DAYS`); schedule daily `mongodump` backups for core collections.

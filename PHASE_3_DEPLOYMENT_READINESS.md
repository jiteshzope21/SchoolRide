# SchoolRide — Phase 3 Production Readiness & Deployment Guide

---

## 1. Security & Data Minimization Summary

- **Authentication:** Argon2id password hashing, short-lived JWT access tokens, HttpOnly refresh token rotation with reuse family revocation, login rate limiting, and mandatory initial password change.
- **RBAC & Resource Ownership:** Backend-enforced `SCHOOL_ADMIN`, `DRIVER`, and `PARENT` roles, `school_id` tenant isolation on every query, parent `linked_student_ids` verification, and driver `assigned_vehicle_id` / `trip_id` verification.
- **Child Location Minimization:** Parents receive live vehicle coordinates **only** for their linked child's assigned vehicle **only** during active (`IN_PROGRESS`/`PAUSED`) trips.
- **WebSocket Security:** First-message JWT authentication (`{"type": "auth", "token": ...}`) keeps tokens out of URLs and access logs; broadcasts are filtered per `school_id`, `role`, and `allowed_vehicle_ids`.
- **Hardware GPS Security:** Per-device `X-Device-Key` stored as SHA-256 hash (`api_key_hash`), device active-status enforcement, and rate limiting.
- **Data Retention:** `gps_events` uses a MongoDB TTL index (`GPS_HISTORY_RETENTION_DAYS`, default 30 days) and `GPS_HISTORY_SAMPLE_SECONDS` (default 15s) to protect MongoDB Atlas Free Tier storage.

---

## 2. Deployment Architecture & Requirements

| Component | Recommended Free / Low-Cost Option | Requirements |
| :--- | :--- | :--- |
| **Frontend** | Vercel / Netlify / Cloudflare Pages / Nginx | Static build (`npm run build` → `frontend/dist`), `VITE_API_BASE_URL` & `VITE_WS_BASE_URL` pointing to HTTPS/WSS backend. |
| **Backend** | Single Linux VPS (e.g. \$5–\$10/mo) or Render/Fly/Railway | Python 3.11+, `uvicorn app.main:app --host 0.0.0.0 --port 8000` behind Nginx/Caddy TLS reverse proxy with WebSocket `Upgrade` headers. |
| **Database** | MongoDB Atlas Free Tier (M0, 512 MB) | IP allowlist or VPC peering, TLS connection string in `MONGODB_URI`, automated snapshots (Atlas M2+ or `mongodump` cron for M0). |
| **Cache (Optional)** | Self-hosted Valkey/Redis via `docker-compose.yml` | Set `REDIS_ENABLED=true` and `REDIS_URL=redis://localhost:6379/0`. Required for multi-worker horizontal scaling. |
| **Routing / Maps** | OSM + Self-hosted OSRM/Valhalla (for production) | Public OSRM/Nominatim demo servers are rate-limited; self-host for production SLA. |

---

## 3. Production Environment Checklist

1. **HTTPS & WSS Mandatory:** Set `COOKIE_SECURE=true`, serve frontend & backend over `https://` and `wss://` (required for mobile browser `navigator.geolocation` and `Secure` HttpOnly cookies).
2. **Secrets:** Generate strong unique 32+ char random values for `APP_SECRET_KEY` and `JWT_SECRET_KEY`. Set `SIMULATED_GPS_ENABLED=false` in production.
3. **CORS:** Set `FRONTEND_URL` to your exact production frontend origin(s) (no `*` wildcard).
4. **Workers & Background Tasks:** FastAPI runs async notification dispatchers in-process; for high volume, run a single Uvicorn worker with Valkey/Redis or extract notifications to a dedicated worker.
5. **Backups:** Schedule daily `mongodump` backups of `schools`, `users`, `students`, `parents`, `drivers`, `vehicles`, `routes`, `student_transport_allocations`, `trips`, `trip_attendance`, `emergency_events`, and `audit_logs`.

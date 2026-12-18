# SchoolRide — Intelligent School Transportation Management Platform

**Complete Phase 1, Phase 2 & Phase 3 Implementation**

---

## 1. Platform Capabilities

- **Phase 1 — Foundation & Core Management:** Role-based portals (`SCHOOL_ADMIN`, `DRIVER`, `PARENT`), Argon2id + JWT + HttpOnly refresh token rotation, Students/Parents/Drivers/Vehicles/Routes/Stops/Allocations CRUD, Leaflet + OpenStreetMap integration, and audit logging.
- **Phase 2 — Real-Time Operations:** Normalized GPS ingestion (`DRIVER_MOBILE`, `HARDWARE_DEVICE`, `SIMULATED`), role-aware WebSockets with first-message JWT auth, Trip scheduling & lifecycle, Student boarding/drop-off attendance, Stop geofencing with hysteresis, Route deviation detection, Hybrid ETA, Admin Live Fleet, and Driver mobile trip workflow.
- **Phase 3 — Parent Experience, Notifications, SOS & Analytics:**
  - **Parent Live Tracking:** Child-scoped live bus map, WebSocket updates, GPS freshness, ETA, and boarding/drop-off attendance status.
  - **Intelligent Notifications:** Persistent in-app + WebSocket notifications with deduplication, unread counts, and per-user preferences.
  - **Emergency & SOS:** Driver trip SOS, Parent safety concerns, and Admin incident management with audit trails.
  - **Analytics & Reports:** Date-filtered operational KPIs, vehicle utilization, route performance, and CSV exports.

---

## 2. Quick Start

1. Copy `.env.example` to `.env` and configure `MONGODB_URI`, `APP_SECRET_KEY`, `JWT_SECRET_KEY`, and `ADMIN_*`.
2. Bootstrap initial school & admin (one-time):
   ```powershell
   backend\.venv\Scripts\python.exe scripts\bootstrap_admin.py
   ```
3. Start Backend:
   ```powershell
   backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
   ```
4. Start Frontend:
   ```powershell
   cd frontend; npm run dev
   ```

---

## 3. Testing

```powershell
# Backend unit & integration tests (Phase 1 + 2 + 3)
backend\.venv\Scripts\python.exe -m pytest backend\tests -v

# Live Phase 2 E2E runner (against running backend)
backend\.venv\Scripts\python.exe scripts\phase2_e2e_test.py

# Live Phase 3 E2E runner (against running backend & frontend proxy)
$env:BACKEND_URL='http://localhost:5173'; backend\.venv\Scripts\python.exe scripts\phase3_e2e_test.py

# Automated Playwright Browser UI tests (against running backend & frontend)
cd frontend; npm run test:e2e

# View Playwright HTML report
cd frontend; npm run test:e2e:report

# Frontend TypeScript check & production build
cd frontend; npm run build
```

---

## 4. Documentation & Reports

- [PHASE_2_FINAL_VERIFICATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_2_FINAL_VERIFICATION_REPORT.md)
- [PHASE_2_LIVE_FLEET_UI_VERIFICATION.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_2_LIVE_FLEET_UI_VERIFICATION.md)
- [PHASE_3_IMPLEMENTATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_IMPLEMENTATION_REPORT.md)
- [PHASE_3_TEST_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_TEST_REPORT.md)
- [PHASE_3_LIVE_VERIFICATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_LIVE_VERIFICATION_REPORT.md)
- [PHASE_3_AUTOMATED_UI_TEST_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_AUTOMATED_UI_TEST_REPORT.md)
- [PHASE_3_OFFICIAL_CLOSURE_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_OFFICIAL_CLOSURE_REPORT.md)
- [PHASE_3_DEPLOYMENT_READINESS.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_DEPLOYMENT_READINESS.md)

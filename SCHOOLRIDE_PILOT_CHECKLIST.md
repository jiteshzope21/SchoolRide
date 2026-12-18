# SchoolRide — Real-School Pilot Preparation Checklist

**Date:** 2026-12-19

---

## 1. Pre-Pilot Infrastructure & Security
- [ ] Deploy backend behind HTTPS/WSS reverse proxy (`COOKIE_SECURE=true`, `SIMULATED_GPS_ENABLED=false`).
- [ ] Configure unique 32+ char `APP_SECRET_KEY` and `JWT_SECRET_KEY` in production `.env`.
- [ ] Restrict MongoDB Atlas Network Access to production server IP(s) and schedule daily `mongodump` backups.
- [ ] *(Optional)* Configure SMTP/SMS/FCM credentials if automated external delivery is desired; otherwise use admin-shared activation links and in-app/WebSocket notifications.

## 2. School Onboarding & Data Setup
- [ ] Run `scripts/bootstrap_admin.py` once to create the school and initial `SCHOOL_ADMIN` account.
- [ ] Set `school.configuration.timezone`, `working_days`, and optional `morning_intention_cutoff_hhmm` / `afternoon_intention_cutoff_hhmm` in School Settings.
- [ ] Import holidays and special working Saturdays in **School Calendar**.
- [ ] Register Vehicles (with compliance document expiry dates), Drivers (with license expiry dates), and Routes/Stops.
- [ ] Register Students & Parents via **Unified Registration** or **Bulk CSV Import** and share activation links.
- [ ] Configure recurring student assignments and run **Auto-Generate Preview** for Day 1 before enabling unattended daily generation.

## 3. Physical & Field Trial Checks
- [ ] Conduct a 1-bus dry run with a real driver phone (testing GPS permission, moving/stationary intervals, and network drop recovery).
- [ ] Bench-test any vendor GPS hardware device against `POST /api/v1/gps/hardware` with `X-Device-Key`.
- [ ] Verify parent portal notifications, morning/afternoon travel intention toggles, and SOS acknowledgement workflow with school staff.

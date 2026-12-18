# SchoolRide — School Transportation Management & Real-Time Student Safety Platform

SchoolRide is a full-stack school transportation management and student safety platform built for **School Administrators**, **Bus Drivers**, and **Parents / Guardians**. It centralizes student transport allocations, dual-source GPS tracking, trip execution, boarding and drop-off attendance, stop geofencing, route deviation alerts, in-app notifications, emergency/SOS workflows, and operational analytics.

---

## Table of Contents

- [Quick Start (Already Configured)](#quick-start-already-configured)
- [1. Project Overview](#1-project-overview)
- [2. Key Features](#2-key-features)
- [3. Technology Stack](#3-technology-stack)
- [4. System Architecture](#4-system-architecture)
- [5. Project Directory Structure](#5-project-directory-structure)
- [6. System Requirements](#6-system-requirements)
- [7. Initial Setup — Step-by-Step Windows Guide (FIRST-TIME SETUP)](#7-initial-setup--step-by-step-windows-guide-first-time-setup)
- [8. How to Start SchoolRide](#8-how-to-start-schoolride)
- [9. Start SchoolRide on Subsequent Days (NORMAL DAILY STARTUP)](#9-start-schoolride-on-subsequent-days-normal-daily-startup)
- [10. Stopping and Restarting SchoolRide](#10-stopping-and-restarting-schoolride)
- [11. Application Portals and User Workflows](#11-application-portals-and-user-workflows)
- [12. API Documentation](#12-api-documentation)
- [13. Testing and Quality Assurance (TESTING)](#13-testing-and-quality-assurance-testing)
- [14. Configuration Reference](#14-configuration-reference)
- [15. Troubleshooting Guide (TROUBLESHOOTING)](#15-troubleshooting-guide-troubleshooting)
- [16. Security and Data Privacy](#16-security-and-data-privacy)
- [17. Deployment Information (PRODUCTION DEPLOYMENT)](#17-deployment-information-production-deployment)
- [18. Project Status and Documentation](#18-project-status-and-documentation)
- [19. Contribution Guidelines](#19-contribution-guidelines)
- [20. License and Acknowledgements](#20-license-and-acknowledgements)

---

## Quick Start (Already Configured)

> **Prerequisites:** Use this section only if you have already completed [Section 7 (Initial Setup)](#7-initial-setup--step-by-step-windows-guide-first-time-setup), configured `.env`, and run the one-time database bootstrap.  
> **Note:** Docker is **not required** if `REDIS_ENABLED=false` in your `.env` file.

Open **two separate Windows PowerShell terminals**:

**Terminal 1 — Start the Backend API:**
```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 — Start the Frontend Web App:**
```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
npm run dev
```

**Open in your browser:** `http://localhost:5173`

*(Replace `C:\Users\Jitesh\Desktop\SchoolRide` with your actual project folder path if different.)*

---

## 1. Project Overview

### What SchoolRide Is and the Problem It Solves
Schools operating daily bus fleets often rely on manual spreadsheets, phone calls, and informal messaging to coordinate routes and student pickups. Parents lack reliable visibility into whether a bus has departed, where it is, whether their child has boarded or been dropped off, or whether a route is delayed.

SchoolRide provides a centralized web platform with three role-specific portals backed by a single authenticated API and database:
- **School Administrator Portal:** Manage students, parents, drivers, vehicles, routes, stops, transport allocations, trip schedules, live fleet monitoring, emergency incidents, notifications, and analytics.
- **Parent Portal:** View linked children, assigned morning/afternoon transport details, live bus location (during active trips), ETA, boarding/drop-off attendance, notifications, and safety concern reporting.
- **Driver Portal:** View assigned vehicle, route, stops, and scheduled trips; start/pause/resume/complete trips; transmit browser-based mobile GPS coordinates; mark student attendance; and raise emergency SOS alerts.

### Implemented Capabilities vs. Future Possibilities
- **Implemented (Phases 1–3):** Role-based authentication and isolation, full master-data CRUD and shift allocations, trip lifecycle management, dual GPS ingestion (`DRIVER_MOBILE`, `HARDWARE_DEVICE`, `SIMULATED`), WebSocket live tracking, stop geofencing, route deviation detection, ETA calculation, persistent in-app & WebSocket notifications, SOS & parent concern workflows, and operational CSV analytics.
- **Future Possibilities (Not Yet Enabled):** External SMS/Email/FCM push notification delivery (`InAppOnlyProvider` is active by default), automated background scheduler for `GPS_UNAVAILABLE` alerts, native mobile background GPS apps, and self-hosted production OSRM/Valkey deployment.

---

## 2. Key Features

### Authentication and Access Control
- Role-based login entry points for **School Administrator** (email + password), **Parent / Guardian** (email or mobile + password), and **Bus Driver** (mobile + password).
- Strict backend-enforced Role-Based Access Control (`SCHOOL_ADMIN`, `DRIVER`, `PARENT`) with `school_id` tenant isolation and resource-level ownership checks.
- Argon2id password hashing, short-lived JWT access tokens, HttpOnly refresh token rotation with reuse detection, login rate limiting, audit logging, and forced password change for newly provisioned accounts.

### School Administration
- Student, parent, driver (with license expiry tracking), vehicle, route, and ordered route-stop management.
- Independent Morning Pickup (`MORNING_PICKUP`) and Afternoon Drop-off (`AFTERNOON_DROP`) student transport allocations with vehicle capacity enforcement and duplicate prevention.

### Live Fleet Tracking
- Driver mobile browser GPS reporting with configurable moving/stationary intervals and offline retry buffering.
- Hardware GPS device registration (`X-Device-Key` authentication) and simulated GPS ingestion (`SIMULATED_GPS_ENABLED=true`).
- Live fleet map showing `LIVE`, `STALE`, and `GPS_UNAVAILABLE` states, speed, heading, route progress, and WebSocket updates.

### Trip Management
- Full trip state machine (`SCHEDULED` → `READY` → `IN_PROGRESS` → `PAUSED` / `COMPLETED` / `CANCELLED` / `INTERRUPTED`).
- Independent morning and afternoon trip operations, conflict prevention for active drivers/vehicles, and stop-sequence monitoring.

### Student Safety and Attendance
- Idempotent student attendance marking (`EXPECTED`, `BOARDED`, `DROPPED_OFF`, `ABSENT`, `NOT_BOARDED`, `EXCEPTION`), enforcing that drop-off requires prior boarding.
- Audit-logged manual attendance corrections by administrators.
- Stop geofencing with entry/exit hysteresis and consecutive-reading route deviation detection.

### Parent Portal
- Child-scoped transport overview for one or multiple linked children.
- Live vehicle map, ETA, next stop, and GPS freshness exposed strictly for linked children during active (`IN_PROGRESS` or `PAUSED`) trips.
- Real-time attendance updates, notification history, preferences, and safety concern submission.

### Notifications and Emergency Management
- Persistent in-app and WebSocket notifications with deduplication (`dedup_key`), unread counters, mark-read, and mark-all-read actions.
- Driver trip SOS (with active trip and last known GPS attachment plus 60-second duplicate cooldown) and Parent safety concerns.
- Admin emergency dashboard for incident acknowledgement, admin assignment, investigation notes, status updates, and closure.

### Reports and Analytics
- Date-filtered operational KPIs, trip completion/cancellation counts, attendance summaries, vehicle utilization, route performance, and incident statistics.
- School-scoped CSV exports (`trips`, `vehicles`, `routes`, `incidents`).

---

## 3. Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| Frontend UI | React 18, TypeScript, Vite, Tailwind CSS | Responsive web portals for Admin, Driver, and Parent roles |
| Frontend Routing & Forms | React Router, React Hook Form, Zod, Axios, Lucide React | Client routing, schema validation, HTTP client, and icons |
| Maps & Geospatial | Leaflet, OpenStreetMap, Nominatim, OSRM | Interactive fleet/child maps, geocoding, and route geometry (with approximate fallback) |
| Backend API | Python 3.11+, FastAPI, Pydantic, Uvicorn | REST endpoints (`/api/v1`) and WebSocket endpoints (`/api/v1/ws`) |
| Security | Argon2id (`argon2-cffi`), PyJWT | Password hashing, JWT access tokens, and refresh token rotation |
| Database | MongoDB Atlas (PyMongo / Motor) | Persistent system of record, `2dsphere` geospatial indexes, unique indexes, TTL history |
| Optional Cache | Redis / Valkey (`redis`, `docker-compose.yml`) | Optional live location caching and pub/sub; falls back to MongoDB when disabled |
| Testing | Pytest, `mongomock-motor`, `fakeredis`, Playwright (`@playwright/test`) | Backend unit/integration tests, live E2E scripts, and Chromium browser UI tests |

---

## 4. System Architecture

In plain English:
- **Frontend (Browser / React):** Runs in the user's browser and renders the Admin, Driver, and Parent interfaces. During local development, Vite serves it on port `5173` and forwards `/api` requests and WebSocket connections to the backend.
- **Backend (FastAPI):** Runs on port `8000`, validates every login and permission rule, processes GPS pings, executes trip and attendance rules, generates notifications/emergencies, and broadcasts authorized WebSocket updates.
- **Database (MongoDB Atlas):** Cloud database storing schools, users, students, vehicles, routes, allocations, trips, attendance, GPS history, notifications, emergencies, and audit logs.
- **Optional Cache (Redis / Valkey):** Speeds up live location caching when enabled. If disabled (`REDIS_ENABLED=false`), the backend operates directly against MongoDB without crashing.

```mermaid
flowchart LR
    subgraph Client["Browser (React + TypeScript + Leaflet)"]
        AdminUI["Admin Portal"]
        DriverUI["Driver Portal (Mobile GPS & SOS)"]
        ParentUI["Parent Portal (Child-Scoped Live Map)"]
    end

    subgraph Backend["FastAPI Backend (Port 8000)"]
        Auth["Auth & RBAC (Argon2id / JWT / Refresh Rotation)"]
        WS["WebSocket Manager (/api/v1/ws)"]
        GPS["GPS Ingestion & Validation"]
        Core["Trip, Attendance, Geofence, Deviation & ETA Services"]
        Notify["Notification, Emergency & Analytics Services"]
    end

    subgraph Data["Persistence & External Services"]
        Mongo["MongoDB Atlas (Primary System of Record)"]
        Redis["Redis / Valkey (Optional Cache)"]
        OSM["OpenStreetMap / OSRM / Nominatim"]
    end

    Client -- "REST API (/api/v1)" --> Auth
    Auth --> Core
    Auth --> Notify
    DriverUI -- "Mobile GPS" --> GPS
    GPS --> Core
    Core --> WS
    Notify --> WS
    WS -- "Authorized Live Updates" --> Client
    Core --> Mongo
    Notify --> Mongo
    GPS -. "Optional" .-> Redis
    WS -. "Optional" .-> Redis
    Client -. "Map Tiles" .-> OSM
    Core -. "Routing / Geocoding" .-> OSM
```

---

## 5. Project Directory Structure

```text
SchoolRide/
├── backend/
│   ├── app/
│   │   ├── api/v1/              # REST & WebSocket endpoints (auth, admin, students, parents,
│   │   │                        # drivers, vehicles, routes, allocations, trips, attendance,
│   │   │                        # gps, geofences, monitoring, parent_portal, driver_portal,
│   │   │                        # notifications, emergencies, reports, ws)
│   │   ├── core/                # Environment config (config.py), security, rate limiting, logging
│   │   ├── database/            # MongoDB client & index definitions (indexes.py)
│   │   ├── integrations/        # Abstracted cache (Redis/Valkey) & maps (OSRM/Nominatim) adapters
│   │   ├── models/              # Domain enums & constants
│   │   ├── schemas/             # Pydantic validation schemas
│   │   ├── services/            # Core business logic (trip, attendance, gps, geofence,
│   │   │                        # deviation, eta, notification, emergency, analytics, audit)
│   │   └── main.py              # FastAPI application entrypoint & /health endpoint
│   ├── tests/                   # Automated pytest suites
│   └── requirements.txt         # Pinned Python dependencies
├── frontend/
│   ├── src/
│   │   ├── app/                 # Application router & route guards
│   │   ├── components/          # Reusable UI (SchoolMap, NotificationBell, etc.)
│   │   ├── contexts/            # AuthContext (session & refresh handling)
│   │   ├── layouts/             # AdminLayout
│   │   ├── pages/               # Login, Admin pages, DriverPortalPage, ParentPortalPage
│   │   └── services/            # Axios HTTP client & API modules
│   ├── tests/                   # Playwright browser UI tests & setup/teardown helpers
│   ├── playwright.config.ts     # Playwright configuration
│   ├── vite.config.ts           # Vite dev server (port 5173) & /api proxy to :8000
│   └── package.json             # Frontend scripts & dependencies
├── scripts/
│   ├── bootstrap_admin.py       # ONE-TIME script to create initial school & admin
│   ├── simulate_gps.py          # Simulated GPS sender for testing
│   ├── phase2_e2e_test.py       # Live Phase 2 E2E test runner
│   ├── phase3_e2e_test.py       # Live Phase 3 E2E test runner
│   └── pw_seed_and_cleanup.py   # Isolated Playwright test data seeder/cleaner
├── docker-compose.yml           # OPTIONAL local Valkey (Redis-compatible) container
├── .env.example                 # Template for environment variables
├── .gitignore                   # Excludes .env, .venv, node_modules, test artifacts
└── README.md                    # This handbook
```

---

## 6. System Requirements

### Supported Local Environment (Windows-First)
- **Operating System:** Windows 10 or Windows 11.
- **Python:** Python 3.11 (recommended).
- **Node.js & npm:** Node.js 18+ or 20.x LTS and npm.
- **Git:** Optional for local run, recommended for version control.
- **MongoDB Atlas Account:** Free Tier (`M0`) or higher cluster for the database.
- **Web Browser:** Modern Chromium-based browser (Chrome, Edge) or Firefox.
- **Internet Connection:** Required to install packages, connect to MongoDB Atlas, and load OpenStreetMap tiles.
- **Docker Desktop:** **OPTIONAL.** Only needed if you want to run Valkey/Redis locally (`REDIS_ENABLED=true`). If `REDIS_ENABLED=false`, you do not need Docker.

### Check Installed Versions
Open Windows PowerShell and run:

```powershell
python --version
node --version
npm --version
git --version
```

Expected result: version numbers print for Python (`3.11.x`), Node (`v18.x` or `v20.x`), npm, and Git.

### Why a Python Virtual Environment (`backend\.venv`) Is Used
A virtual environment keeps SchoolRide's Python packages isolated from other Python projects on your computer so package versions never conflict. You do not even have to "activate" it if you call `backend\.venv\Scripts\python.exe` or `backend\.venv\Scripts\uvicorn.exe` directly, as shown throughout this guide.

---

## 7. Initial Setup — Step-by-Step Windows Guide (`FIRST-TIME SETUP`)

Follow these steps once when setting up SchoolRide on a new computer.

> **Path Note:** This guide assumes your project folder is `C:\Users\Jitesh\Desktop\SchoolRide`. If you placed the project elsewhere, replace that path with your own folder path.

### Step 1: Open PowerShell and Navigate to the Project
A **terminal** (PowerShell) is a text window where you type commands to start programs.
1. Press the **Windows Key**, type `PowerShell`, and press **Enter** (or open the integrated terminal in VS Code).
2. Move into the SchoolRide project folder:

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide
```

3. Confirm you are in the right folder:

```powershell
Get-Location
```

Expected result: prints `C:\Users\Jitesh\Desktop\SchoolRide`.

### Step 2: Verify Project Files
Confirm that the core folders and template files exist:

```powershell
Get-ChildItem -Name
```

Expected result: you should see `backend`, `frontend`, `scripts`, `.env.example`, `.gitignore`, `docker-compose.yml`, and `README.md`.

### Step 3: Configure Environment Variables (`.env`)
**What `.env` is:** A private text file that stores settings such as your database connection string and secret keys. Because it contains sensitive passwords, `.env` is listed in `.gitignore` so it is never accidentally uploaded to Git. `.env.example` is a safe template showing which settings are needed.

1. Create `.env` from `.env.example` **only if `.env` does not already exist**:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

2. Open `.env` in Notepad to edit your settings:

```powershell
notepad .env
```

3. **Configure MongoDB Atlas** (your cloud database):
   1. Sign in to [MongoDB Atlas](https://www.mongodb.com/atlas) and create (or open) a free `M0` cluster.
   2. Under **Database Access**, create a database user with a username and strong password (read/write access).
   3. Under **Network Access**, add your current IP address. *(Allowing `0.0.0.0/0` is convenient for temporary local development, but **not recommended for production**.)*
   4. Click **Connect** → **Drivers** (Python) and copy the connection string (`mongodb+srv://...`).
   5. Paste it into `MONGODB_URI=` in `.env`, replacing `<username>` and `<password>` with your database user credentials.
   6. Confirm `MONGODB_DATABASE=schoolride`.

4. **Set Required Secrets & Local Settings in `.env`:**
   - Replace `APP_SECRET_KEY` and `JWT_SECRET_KEY` with two different random strings (at least 32 characters each). You can generate a random hex secret in PowerShell using:
     ```powershell
     backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
     ```
     *(Or run `python -c "import secrets; print(secrets.token_hex(32))"` before creating `.venv`.)*
   - Set `ADMIN_NAME`, `ADMIN_EMAIL`, and a strong `ADMIN_PASSWORD` for the initial school administrator account.
   - Set `REDIS_ENABLED=false` unless you plan to run Docker Valkey in Step 6.
   - Keep `COOKIE_SECURE=false` for local `http://localhost` development.
   - Save and close Notepad (`Ctrl + S`).

### Step 4: Set Up the Python Virtual Environment (`backend\.venv`)
Check whether `backend\.venv` already exists:

```powershell
Test-Path backend\.venv
```

- If it returns **`False`**, create the virtual environment:
  ```powershell
  py -3.11 -m venv backend\.venv
  ```
  *(If `py` is not recognized, run `python -m venv backend\.venv` using your Python 3.11 executable.)*

- Install backend Python dependencies from `backend\requirements.txt`:
  ```powershell
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  ```

- Verify installation:
  ```powershell
  backend\.venv\Scripts\python.exe -c "import fastapi, pymongo, jwt, argon2; print('Backend dependencies OK')"
  ```
  Expected result: prints `Backend dependencies OK`.

### Step 5: Install Frontend Dependencies
Move into the `frontend` folder and install JavaScript packages defined in `frontend\package.json`:

```powershell
cd frontend
npm install
cd ..
```

> **Note:** Retain `frontend\package-lock.json` so everyone installs the exact same tested package versions.

### Step 6: Optional Redis / Valkey Setup (`OPTIONAL SERVICES`)
- **MongoDB Atlas** is the **persistent database** (always required).
- **Redis / Valkey** is an **optional cache** for live GPS reads and pub/sub. If `REDIS_ENABLED=false` in `.env`, SchoolRide's built-in fallback works automatically and **you can skip Docker completely**.

If you choose to enable Redis (`REDIS_ENABLED=true` in `.env`):
1. Ensure **Docker Desktop** is installed and running.
2. Start the Valkey container defined in `docker-compose.yml`:
   ```powershell
   docker compose up -d
   ```
3. Verify the container (`schoolride-valkey` on port `6379`) is running:
   ```powershell
   docker compose ps
   ```

### Step 7: Bootstrap Initial School and Administrator (`ONE-TIME DATABASE BOOTSTRAP`)
The bootstrap script reads `SCHOOL_*` and `ADMIN_*` from `.env`, ensures MongoDB indexes exist, and creates the initial **School** and **School Administrator** account. The backend server **never** creates default admin credentials automatically on startup.

Run this command **once** during initial setup:

```powershell
backend\.venv\Scripts\python.exe scripts\bootstrap_admin.py
```

Expected result:
- First run: `[OK] Created school '...'` and `[OK] Created initial School Administrator '...'`.
- Safe to rerun? Yes—it is idempotent (`[INFO] ... already exists. Skipping duplicate creation.`), **but you should NOT run it during normal daily startup.**

---

## 8. How to Start SchoolRide

To run SchoolRide locally, **both** the Backend API and Frontend Web App must run at the same time in **two separate PowerShell windows**. Ensure you have completed [Section 7](#7-initial-setup--step-by-step-windows-guide-first-time-setup) and configured `.env` first.

### Terminal 1 — Backend API

Open your **first PowerShell window** and run:

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

**What this command does:**
- `uvicorn.exe`: The ASGI web server that runs the FastAPI Python backend.
- `app.main:app --app-dir backend`: Loads the FastAPI application from `backend/app/main.py`.
- `--reload`: Automatically restarts the backend when Python code changes (development only).
- `--host 0.0.0.0 --port 8000`: Listens on port `8000`.

**Leave this terminal open.** Expected output includes `Starting SchoolRide backend in development mode...`, MongoDB index initialization, and `Uvicorn running on http://0.0.0.0:8000` (exact log lines may vary).

| Service | Local URL |
| :--- | :--- |
| Backend API Base | `http://localhost:8000` |
| Backend Health Check | `http://localhost:8000/health` |
| Swagger API Docs | `http://localhost:8000/docs` |

### Terminal 2 — Frontend Web Application

Open a **second PowerShell window** and run:

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
npm run dev
```

**Leave this terminal open.** Expected output shows Vite running at `http://localhost:5173`.

### Step 3 — Open SchoolRide

Open your browser and go to:

```text
http://localhost:5173
```

Select the portal matching your account role (**School Administrator**, **Parent / Guardian**, or **Bus Driver**) and sign in with an account configured in the database (for the first admin login, use the `ADMIN_EMAIL` and `ADMIN_PASSWORD` you placed in `.env` during bootstrap).

### Step 4 — Verify the Application

- [ ] Terminal 1 shows no fatal startup errors.
- [ ] Opening `http://localhost:8000/health` returns JSON with `"mongodb": "connected"`.
- [ ] Terminal 2 shows Vite serving `http://localhost:5173`.
- [ ] The SchoolRide landing/login page loads in your browser.
- [ ] Logging in redirects you to the portal for your role.
- [ ] On live tracking pages (e.g., Admin Live Fleet or Parent Portal during an active trip), the WebSocket connects automatically.

> **Important Note on `GPS_UNAVAILABLE`:** Seeing `GPS_UNAVAILABLE` for a vehicle is **normal** when no trip is active or no GPS coordinates have been sent yet. Live GPS updates require an active trip and either driver browser geolocation or an API/simulated GPS sender.

---

## 9. Start SchoolRide on Subsequent Days (`NORMAL DAILY STARTUP`)

Once initial setup is done, use these commands every day:

**Terminal 1 (Backend):**
```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

**Terminal 2 (Frontend):**
```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
npm run dev
```

Open **`http://localhost:5173`** in your browser.

> **Warning:** Do **not** rerun `scripts\bootstrap_admin.py`, recreate `backend\.venv`, reinstall all dependencies, or overwrite `.env` during normal daily startup.

---

## 10. Stopping and Restarting SchoolRide

1. To stop the Backend and Frontend servers safely, click inside each PowerShell terminal and press:
   ```text
   Ctrl + C
   ```
2. To restart them later, run the two commands in [Section 9](#9-start-schoolride-on-subsequent-days-normal-daily-startup).
3. *(Optional)* Only if you started Valkey with Docker Compose and want to stop the container:
   ```powershell
   docker compose down
   ```
   *(Do not pass `-v` / delete Docker volumes during normal shutdown.)*

---

## 11. Application Portals and User Workflows

| Portal | Route(s) | Core Capabilities |
| :--- | :--- | :--- |
| **Administrator Portal** | `/admin/*` (`dashboard`, `live-fleet`, `students`, `parents`, `drivers`, `vehicles`, `routes`, `allocations`, `trips`, `emergencies`, `notifications`, `reports`, `settings`) | Manage all school transport resources, assign morning/afternoon allocations, schedule trips, monitor live fleet & attendance, handle SOS/concerns, and export CSV reports. |
| **Parent Portal** | `/parent` | View linked children, separate morning/afternoon allocations, live bus map (active trips only), ETA, boarding/drop-off status, notification bell/history/preferences, and safety concern submission. |
| **Driver Portal** | `/driver` | View assigned vehicle, route, and trip; start/pause/resume/complete trip; send mobile browser GPS; mark `BOARDED`, `DROPPED_OFF`, and `ABSENT`; and submit trip SOS alerts. |

*(Newly created Driver and Parent accounts with temporary passwords are prompted to change their password on first login.)*

---

## 12. API Documentation

When the backend is running, interactive Swagger UI documentation is available at:

```text
http://localhost:8000/docs
```

- **Explore & Inspect:** Expand any endpoint group under `/api/v1` (`auth`, `admin`, `students`, `parents`, `drivers`, `vehicles`, `routes`, `allocations`, `driver`, `parent`, `trips`, `attendance`, `gps`, `geofences`, `monitoring`, `notifications`, `emergencies`, `reports`, `ws`) to view request/response schemas.
- **Authenticate in Swagger:** Call `POST /api/v1/auth/login`, copy the `access_token`, click **Authorize** at the top of Swagger UI, and paste `Bearer <access_token>` (or just the token depending on the Bearer prompt) to test protected endpoints safely.
- **Production Note:** Restrict or disable public Swagger docs in production deployments if required by your security policy.

---

## 13. Testing and Quality Assurance (`TESTING`)

### Backend Unit & Integration Tests (`pytest`)
Runs isolated tests using `mongomock-motor` and `fakeredis` (no running server required):

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

### Frontend TypeScript Check & Production Build
Verifies TypeScript compilation (`tsc`) and builds the production bundle in `frontend\dist`:

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
npm run build
```

### Live End-to-End API & WebSocket Tests
Requires the **Backend** (`:8000`), **Frontend proxy** (`:5173` for Phase 3 proxy run), valid `.env` Atlas credentials, and bootstrapped admin credentials:

```powershell
# Phase 2 E2E runner
backend\.venv\Scripts\python.exe scripts\phase2_e2e_test.py

# Phase 3 E2E runner (against Vite proxy + live backend + MongoDB Atlas)
$env:BACKEND_URL='http://localhost:5173'; backend\.venv\Scripts\python.exe scripts\phase3_e2e_test.py
```

### Playwright Browser UI E2E Tests
Requires the **Backend** (`:8000`), **Frontend** (`:5173`), MongoDB Atlas access in `.env`, and Chromium installed (`npx playwright install chromium`):

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
npm run test:e2e
```

View the generated HTML report:

```powershell
cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
npm run test:e2e:report
```

### Documented Historical Verification Results
In the documented Phase 3 closure runs:
- Backend `pytest` suite: **15/15 passed**
- Live Phase 3 E2E runner: **15/15 passed**
- Playwright Chromium UI suite: **8/8 passed**
- Frontend TypeScript & Vite production build: **passed** (`1692` modules)

See [Section 18](#18-project-status-and-documentation) for links to all test and verification reports.

---

## 14. Configuration Reference

All settings are read by `backend/app/core/config.py` from `.env` (or `backend/.env`). **Never commit `.env` or share real secrets.**

| Variable | Purpose | Required? | Example / Default |
| :--- | :--- | :--- | :--- |
| `APP_NAME` | Application display name | No | `SchoolRide` |
| `APP_ENV` | Environment mode (`development`, `production`) | No | `development` |
| `APP_SECRET_KEY` | Application secret key (min 16 chars, recommend 32+) | **Yes** | `replace-with-secure-random-key` |
| `JWT_SECRET_KEY` | JWT signing secret (min 16 chars, recommend 32+) | **Yes** | `replace-with-different-random-key` |
| `JWT_ALGORITHM` | JWT signing algorithm | No | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime in minutes | No | `30` |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh token lifetime in days | No | `7` |
| `FRONTEND_URL` | Allowed CORS origin(s), comma-separated | No | `http://localhost:5173` |
| `BACKEND_URL` | Backend base URL | No | `http://localhost:8000` |
| `COOKIE_SECURE` | Set `true` over HTTPS; `false` for local HTTP | No | `false` |
| `MONGODB_URI` | MongoDB Atlas / MongoDB connection string | **Yes** | `mongodb+srv://<user>:<pass>@<cluster>.mongodb.net/` |
| `MONGODB_DATABASE` | Target MongoDB database name | No | `schoolride` |
| `REDIS_ENABLED` | Enable Redis/Valkey cache (`true`/`false`) | No | `true` (set `false` to skip Docker) |
| `REDIS_URL` | Redis/Valkey connection URL | No | `redis://localhost:6379/0` |
| `SCHOOL_NAME`, `SCHOOL_ADDRESS`, `SCHOOL_CONTACT`, `SCHOOL_TRANSPORT_CONTACT`, `SCHOOL_LAT`, `SCHOOL_LNG` | Initial school profile for `bootstrap_admin.py` | Bootstrap only | `Greenwood International School`, `28.6139`, `77.2090` |
| `ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Initial admin account for `bootstrap_admin.py` | Bootstrap only | *(set your own strong credentials)* |
| `MAP_TILE_URL` | OpenStreetMap tile URL template | No | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` |
| `GEOCODING_PROVIDER`, `NOMINATIM_BASE_URL`, `NOMINATIM_USER_AGENT` | Geocoding adapter configuration | No | `nominatim`, `https://nominatim.openstreetmap.org` |
| `ROUTING_PROVIDER`, `OSRM_BASE_URL` | Routing adapter configuration | No | `osrm`, `https://router.project-osrm.org` |
| `FIREBASE_CREDENTIALS_PATH` | Optional FCM service account JSON path | No | *(empty)* |
| `GPS_MAX_AGE_SECONDS`, `GPS_STALE_LIVE_SECONDS`, `GPS_MIN_ACCURACY_METERS` | GPS freshness & accuracy thresholds | No | `300`, `60`, `150.0` |
| `GPS_HISTORY_RETENTION_DAYS`, `GPS_HISTORY_SAMPLE_SECONDS` | `gps_events` TTL & sampling interval | No | `30`, `15` |
| `GPS_MOVING_INTERVAL_SECONDS`, `GPS_STATIONARY_INTERVAL_SECONDS` | Driver GPS reporting intervals | No | `7`, `25` |
| `GEOFENCE_DEFAULT_RADIUS_METERS`, `GEOFENCE_EXIT_HYSTERESIS_METERS` | Stop geofence radius & exit hysteresis | No | `100`, `35` |
| `ROUTE_DEVIATION_THRESHOLD_METERS`, `ROUTE_DEVIATION_CONSECUTIVE_READINGS` | Route deviation detection thresholds | No | `250.0`, `3` |
| `SIMULATED_GPS_ENABLED` | Enable `SIMULATED` GPS source (`false` in prod) | No | `true` |
| `SCHEDULER_ENABLED`, `SCHEDULER_INTERVAL_SECONDS` | Autonomous background scheduler toggle & tick interval | No | `true`, `60` |
| `EMERGENCY_ESCALATION_MINUTES`, `RECURRING_TRIP_LOOKAHEAD_DAYS` | Unacknowledged SOS escalation threshold & recurring trip lookahead | No | `5`, `1` |

**Regenerating Secrets Safely:** To rotate `APP_SECRET_KEY` or `JWT_SECRET_KEY`, generate new 64-character hex strings with `backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"`, update `.env`, and restart the backend (existing JWT sessions will be invalidated and users will re-authenticate).

---

## 15. Troubleshooting Guide (`TROUBLESHOOTING`)

### Problem 1: `docker : The term 'docker' is not recognized...`
- **Cause:** Docker Desktop is not installed, not running, or not on your system `PATH`.
- **Solution:** If `REDIS_ENABLED=false` in `.env`, **skip Docker completely**—SchoolRide runs normally using MongoDB. If you want Valkey/Redis caching, install and start Docker Desktop, then verify with `docker --version`.

### Problem 2: `python` is not recognized
- **Cause:** Python 3.11 is not installed or was not added to `PATH`.
- **Solution:** Try `py -3.11 --version`. If neither `python` nor `py` works, install Python 3.11 from python.org and check **"Add Python to PATH"** during installation, then open a new PowerShell window.

### Problem 3: Virtual environment (`backend\.venv`) does not exist
- **Cause:** Initial setup Step 4 was skipped or failed.
- **Solution:** Create it from the project root and install dependencies:
  ```powershell
  py -3.11 -m venv backend\.venv
  backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
  ```

### Problem 4: `ModuleNotFoundError` (e.g., `No module named 'fastapi'`)
- **Cause:** Running system `python`/`uvicorn` instead of the project's virtual environment, or dependencies were not installed.
- **Solution:** Always invoke `backend\.venv\Scripts\python.exe` and `backend\.venv\Scripts\uvicorn.exe`, and ensure `pip install -r backend\requirements.txt` completed without errors.

### Problem 5: MongoDB connection failed
- **Cause:** Incorrect `MONGODB_URI`, wrong database username/password, Atlas IP allowlist blocking your current IP, or missing network access.
- **Solution:** Verify `MONGODB_URI` in `.env`, confirm your Atlas database user has read/write permissions, and add your current IP under MongoDB Atlas **Network Access**. *(Never share your `.env` or connection string in screenshots or chat.)*

### Problem 6: Port `8000` already in use
- **Cause:** Another backend instance or application is already listening on port `8000`.
- **Solution:** Find the Process ID (PID) using port `8000` and stop only that process if it is an old Uvicorn instance:
  ```powershell
  netstat -ano | findstr :8000
  Stop-Process -Id <PID>
  ```

### Problem 7: Port `5173` already in use
- **Cause:** Another Vite dev server is already running.
- **Solution:** Either stop the existing Vite terminal (`Ctrl + C`), or check Terminal 2 output—Vite automatically picks the next free port (such as `5174`) and prints the exact local URL to open.

### Problem 8: Frontend cannot connect to backend
- **Cause:** Backend is not running on port `8000`, `FRONTEND_URL` CORS setting mismatches, or `.env` configuration failed.
- **Solution:** Confirm Terminal 1 is running and `http://localhost:8000/health` responds. Check `FRONTEND_URL=http://localhost:5173` in `.env` and inspect the browser Developer Tools **Network** tab (`F12`).

### Problem 9: WebSocket `DISCONNECTED`
- **Cause:** Backend is stopped, Vite proxy (`/api/v1/ws`) cannot reach `:8000`, access token expired, or user role lacks permission for the requested vehicle/page.
- **Solution:** Confirm the backend is running, check `frontend/vite.config.ts` has `ws: true` on `/api`, refresh your session (log out and back in), and inspect the browser Console/Network WS frame messages.

### Problem 10: `GPS_UNAVAILABLE` displayed on Live Fleet or Parent Portal
- **Cause:** This is usually **not a bug**. It means no trip is currently `IN_PROGRESS`, no GPS readings have been sent yet, the driver denied browser location permission, phone GPS is off, or the last GPS reading exceeded `GPS_STALE_LIVE_SECONDS`.
- **Solution:** Start an active trip as the driver and enable browser location permission (or send test coordinates via `scripts\simulate_gps.py`).

### Problem 11: Parent cannot see a child
- **Cause:** The student is not linked to that parent account (`linked_student_ids`), belongs to a different school, or has no active transport allocation.
- **Solution:** Sign in as `SCHOOL_ADMIN`, verify the parent-student link under **Parents** / **Students**, and confirm Morning/Afternoon allocations under **Allocations**.

### Problem 12: Frontend dependency or build errors
- **Cause:** Missing or out-of-date packages in `frontend/node_modules`.
- **Solution:** Run:
  ```powershell
  cd C:\Users\Jitesh\Desktop\SchoolRide\frontend
  npm install
  ```
  *(Do not delete `package-lock.json` or `node_modules` unless `npm install` reports a corrupted cache.)*

---

## 16. Security and Data Privacy

Student identity and real-time location data are sensitive. SchoolRide enforces the following safeguards:
- **Password Hashing:** Argon2id (`argon2-cffi`).
- **Session & Token Management:** Short-lived JWT access tokens stored in memory; HttpOnly refresh token rotation with reuse revocation.
- **Role & Resource Isolation:** Every sensitive endpoint validates authentication, `SCHOOL_ADMIN`/`DRIVER`/`PARENT` role, `school_id` tenant ownership, parent-child `linked_student_ids`, and driver `assigned_vehicle_id` / `trip_id`.
- **GPS Privacy:** Parents only see live bus coordinates for their linked children during active trips (`IN_PROGRESS`/`PAUSED`); hardware `X-Device-Key` tokens are stored as SHA-256 hashes.
- **Audit Logging:** Security-critical actions (bootstrap, attendance corrections, incident updates, etc.) are recorded in `audit_logs`.
- **Secret Hygiene:** All credentials stay in `.env` (gitignored); secrets are never exposed via `VITE_` frontend variables.

*(Note: SchoolRide is not represented as legally certified under a specific regional compliance framework without an independent audit.)*

---

## 17. Deployment Information (`PRODUCTION DEPLOYMENT`)

The local development commands in Sections 8–9 (`uvicorn --reload`, `npm run dev`, `COOKIE_SECURE=false`) are **for local development only** and must not be used in production.

- **Local Development:** HTTP on `localhost`, `--reload`, `COOKIE_SECURE=false`, `SIMULATED_GPS_ENABLED=true` allowed.
- **Testing / Staging:** Dedicated MongoDB database, isolated test accounts, `SIMULATED_GPS_ENABLED` controlled for QA.
- **Production Deployment Requirements:**
  - Mandatory HTTPS/WSS termination (required for `COOKIE_SECURE=true` and browser `navigator.geolocation`) with WebSocket `Upgrade` headers at the reverse proxy.
  - Strong unique `APP_SECRET_KEY` and `JWT_SECRET_KEY`, `SIMULATED_GPS_ENABLED=false`, and exact `FRONTEND_URL` CORS origins.
  - MongoDB Atlas IP allowlisting/VPC peering, automated backups, and `gps_events` TTL retention.
  - Managed process supervision (e.g., systemd/container) and Valkey/Redis enabled for multi-worker scaling.
  - Self-hosted OSRM/Nominatim instances instead of public demo servers, and awareness of mobile browser background GPS limitations.

For full infrastructure details, see [PHASE_3_DEPLOYMENT_READINESS.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_DEPLOYMENT_READINESS.md).

---

## 18. Project Status and Documentation

| Phase | Scope | Status |
| :--- | :--- | :--- |
| **Phase 1** | Core platform, authentication, RBAC, master data CRUD, and allocations | Completed |
| **Phase 2** | Dual GPS ingestion, WebSockets, trip execution, attendance, geofencing, deviation, and ETA | Completed |
| **Phase 3** | Parent live tracking, intelligent notifications, SOS/emergencies, analytics, and CSV reports | Completed |

> **Important Note:** Completed implementation and automated verification do not replace physical GPS hardware bench testing or live school pilot validation.

### Existing Project Reports
- [SCHOOLRIDE_FULL_SYSTEM_AUDIT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_FULL_SYSTEM_AUDIT.md)
- [SCHOOLRIDE_RECURRING_TRANSPORT_DESIGN.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_RECURRING_TRANSPORT_DESIGN.md)
- [SCHOOLRIDE_OPTIMIZATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_OPTIMIZATION_REPORT.md)
- [SCHOOLRIDE_REAL_WORLD_TEST_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_REAL_WORLD_TEST_REPORT.md)
- [SCHOOLRIDE_DEPLOYMENT_READINESS.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_DEPLOYMENT_READINESS.md)
- [SCHOOLRIDE_OPERATIONAL_VALIDATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_OPERATIONAL_VALIDATION_REPORT.md)
- [SCHOOLRIDE_DATA_INTEGRITY_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_DATA_INTEGRITY_REPORT.md)
- [SCHOOLRIDE_SCHEDULER_RELIABILITY_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_SCHEDULER_RELIABILITY_REPORT.md)
- [SCHOOLRIDE_PILOT_CHECKLIST.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/SCHOOLRIDE_PILOT_CHECKLIST.md)
- [PHASE_4_FINAL_AUDIT_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_4_FINAL_AUDIT_REPORT.md)
- [PHASE_4_FINAL_TEST_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_4_FINAL_TEST_REPORT.md)
- [PHASE_4_AUTOMATION_UPGRADE_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_4_AUTOMATION_UPGRADE_REPORT.md)
- [PHASE_3_OFFICIAL_CLOSURE_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_OFFICIAL_CLOSURE_REPORT.md)
- [PHASE_3_IMPLEMENTATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_IMPLEMENTATION_REPORT.md)
- [PHASE_3_AUTOMATED_UI_TEST_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_AUTOMATED_UI_TEST_REPORT.md)
- [PHASE_3_LIVE_VERIFICATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_LIVE_VERIFICATION_REPORT.md)
- [PHASE_3_TEST_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_TEST_REPORT.md)
- [PHASE_3_UI_VERIFICATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_UI_VERIFICATION_REPORT.md)
- [PHASE_3_DEPLOYMENT_READINESS.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_3_DEPLOYMENT_READINESS.md)
- [PHASE_2_FINAL_VERIFICATION_REPORT.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_2_FINAL_VERIFICATION_REPORT.md)
- [PHASE_2_LIVE_FLEET_UI_VERIFICATION.md](file:///c:/Users/Jitesh/Desktop/SchoolRide/PHASE_2_LIVE_FLEET_UI_VERIFICATION.md)

---

## 19. Contribution Guidelines

1. Create a feature branch from your baseline.
2. Implement changes while preserving RBAC, tenant isolation, and existing API conventions.
3. Run backend tests (`backend\.venv\Scripts\python.exe -m pytest backend\tests -v`).
4. Run frontend TypeScript/production build (`cd frontend; npm run build`).
5. Run relevant E2E/Playwright tests (`cd frontend; npm run test:e2e`).
6. Review changes to ensure `.env` and test artifacts are not staged.
7. Commit with a clear, descriptive message and open a pull request.

---

## 20. License and Acknowledgements

- **License:** No `LICENSE` file currently exists in the repository; licensing status is **not yet specified**.
- **Open-Source Acknowledgements:** Built with FastAPI, Pydantic, PyMongo, Motor, PyJWT, Argon2id, React, TypeScript, Vite, Tailwind CSS, Leaflet, OpenStreetMap, OSRM, Nominatim, Valkey/Redis, Pytest, and Playwright.

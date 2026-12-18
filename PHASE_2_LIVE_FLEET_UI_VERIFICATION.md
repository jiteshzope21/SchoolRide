# SchoolRide Phase 2 — Live Fleet Frontend WebSocket Diagnosis & Verification

**Date:** 2026-12-18  
**Target:** `http://localhost:5173/admin/live-fleet` (Vite dev server proxying to FastAPI `http://localhost:8000`)

---

## 1. Exact Root Cause of `WS: disconnected`

1. **Missing `ws: true` in Vite Dev Proxy ([vite.config.ts](file:///c:/Users/Jitesh/Desktop/SchoolRide/frontend/vite.config.ts)):**
   `useTrackingSocket.ts` connects to `ws://localhost:5173/api/v1/ws/tracking` (same origin as the frontend). Vite's `/api` proxy had `target: 'http://localhost:8000'` and `changeOrigin: true`, **without `ws: true`**. Testing `ws://localhost:5173/api/v1/ws/tracking` directly confirmed `TimeoutError: timed out during opening handshake`, causing the frontend socket to fail immediately and stay `DISCONNECTED`.
2. **Premature `connected` & Token-Refresh Gaps in [useTrackingSocket.ts](file:///c:/Users/Jitesh/Desktop/SchoolRide/frontend/src/hooks/useTrackingSocket.ts):**
   - `setStatus('connected')` previously fired on `socket.onopen` before the backend confirmed `{"type": "auth_ok"}`.
   - `4001` (expired/invalid JWT) triggered blind reconnects instead of refreshing via `/api/v1/auth/refresh`, and `4003` (forbidden) was not short-circuited.
   - `LiveFleetPage.tsx` passed `true` instead of `Boolean(user)`, allowing a connection attempt before `AuthContext` finished initializing.

---

## 2. Files Modified

- [vite.config.ts](file:///c:/Users/Jitesh/Desktop/SchoolRide/frontend/vite.config.ts): Added `ws: true` to the `/api` proxy configuration.
- [useTrackingSocket.ts](file:///c:/Users/Jitesh/Desktop/SchoolRide/frontend/src/hooks/useTrackingSocket.ts): Waits for `{"type": "auth_ok"}` before setting `connected`; refreshes access token via `/api/v1/auth/refresh` on `4001`; stops reconnecting on `4003`; guards cleanup on `OPEN`/`CONNECTING`.
- [LiveFleetPage.tsx](file:///c:/Users/Jitesh/Desktop/SchoolRide/frontend/src/pages/admin/LiveFleetPage.tsx): Passes `Boolean(user)` to `useTrackingSocket`.

---

## 3. Verification Results

| Check | Status | Observed Result |
| :--- | :---: | :--- |
| **Vite Proxy WebSocket Upgrade (`ws://localhost:5173/api/v1/ws/tracking`)** | **PASS** | Connected through Vite dev server (`localhost:5173`) and received `{"type": "auth_ok"}` (`VITE_WS_PROXY_AUTH=OK`). |
| **First-Message JWT Auth (No Token in URL)** | **PASS** | Token sent in first JSON frame (`{"type": "auth", "token": ...}`); zero tokens in URL query strings. |
| **Live Simulated Trip & GPS Updates via Vite Proxy** | **PASS** | Created temporary student, driver, vehicle, route, stop, allocation, GPS device, and `IN_PROGRESS` trip; sent 3 GPS updates `(28.602, 77.202)`, `(28.608, 77.208)`, `(28.615, 77.215)` and received all 3 `VEHICLE_LOCATION_UPDATE` broadcasts over `ws://localhost:5173/api/v1/ws/tracking`. |
| **Live Fleet State & ETA** | **PASS** | `/api/v1/monitoring/live-fleet` reported `LIVE`, `MOVING`, `IN_PROGRESS`, `ROUTING_PROVIDER` ETA; temporary records cleaned up (`CLEANUP=OK`). |
| **Backend Regression Suite (`pytest`)** | **PASS** | **12/12 passed, 0 failed, 0 skipped** in `3.93s`. |
| **Frontend Build (`tsc && vite build`)** | **PASS** | **0 TypeScript errors**, built in `4.15s`. |
| **Interactive Chrome Browser Inspection** | **NOT VERIFIED** | Chrome DevTools MCP (`DevToolsActivePort`) is not enabled on this machine; please refresh `http://localhost:5173/admin/live-fleet` in your browser to see `WS: connected`. |

# SchoolRide — Route Optimization & Predictive ETA Design

**Date:** 2026-12-19

---

## 1. Provider-Independent Routing Architecture

`backend/app/integrations/maps/routing.py` is extended while keeping `RoutingProvider` as the single abstraction:

- **`OSRMRoutingProvider`**: Calls configurable `OSRM_BASE_URL` (`/route/v1/driving/...` and `/table/v1/driving/...` when needed) with `ROUTING_TIMEOUT_SECONDS` (default `8.0s`).
- **`ValhallaRoutingProvider`**: Calls configurable `VALHALLA_BASE_URL` (`/route`) using Valhalla JSON format (`locations`, `costing: "auto"`) and decodes polyline6 geometry.
- **Caching & Rate Limiting**:
  - Waypoint-hashed route geometry cache in Redis (`route_cache:{hash}`, TTL `1800s`) with graceful fallback when Redis is disabled.
  - Per-school routing call rate guard so repeated GPS updates never hammer external OSRM/Valhalla servers.
- **Honest Fallback Rule**:
  - If the configured routing provider fails or times out, `compute_straight_line_fallback` is returned with `is_approximate=True`.
  - Route optimization **never** claims a route is road-network optimized when `is_approximate=True`; it explicitly marks the result `APPROXIMATE_GEOGRAPHIC_ONLY` and warns the administrator.

---

## 2. Explainable Route Optimization Algorithm

1. **Inputs**:
   - Existing route (`route_id`), direction (`MORNING_PICKUP` / `AFTERNOON_DROP`), school coordinates, existing stops (`route_stops`), and active student allocations assigned to the route/vehicle.
   - Vehicle capacity (`capacity`) vs assigned student count.
2. **Stop Ordering**:
   - Start anchor: for `MORNING_PICKUP`, start from the furthest stop from school and end at school; for `AFTERNOON_DROP`, start at school and visit stops ending at the furthest stop.
   - **Nearest-Neighbour** construction followed by **2-Opt** local improvement using road-network distance/duration (or Haversine only for pre-ranking when routing is unavailable, clearly labeled).
3. **Output (`route_optimization_recommendations`)**:
   - `existing_distance_meters`, `proposed_distance_meters`, `distance_saved_meters`
   - `existing_duration_seconds`, `proposed_duration_seconds`, `time_saved_seconds`
   - `student_count`, `vehicle_capacity`, `capacity_utilization_pct`
   - `existing_sequence` vs `proposed_sequence`
   - `is_road_network_verified` (`True` only if routing provider succeeded)
   - `status`: `PROPOSED` → `ACCEPTED` | `REJECTED`
4. **Human-in-the-Loop Governance**:
   - Suggestions never silently alter active routes or running trips.
   - Admin previews existing vs proposed polylines on the Leaflet map, optionally adjusts stop order manually, and clicks **Accept & Apply** (which updates `route_stops.sequence_number`, refreshes route polyline, and writes an `audit_logs` entry).

---

## 3. Predictive ETA with Historical Calibration

- **Historical Source**: Completed, non-cancelled trips (`status == COMPLETED`) with valid `actual_start_time` and `actual_end_time` (`duration_seconds > 60` and `< 14400`) stored/aggregated per `(school_id, route_id, trip_type, day_of_week)`.
- **Weighted Blend**:
  - When `sample_count >= 3`: blend remaining road/GPS estimate (`w_live = 0.65`) with historical route-duration ratio (`w_hist = 0.35`).
  - **Confidence Levels**:
    - `HIGH_CONFIDENCE`: Road-network routing + `sample_count >= 5` + fresh live GPS.
    - `MODERATE_CONFIDENCE`: Live GPS + (`sample_count >= 2` or road-network routing).
    - `LOW_CONFIDENCE`: Live GPS without historical calibration or low speed fallback.
    - `APPROXIMATE_ONLY`: Straight-line fallback or stale/no historical data.
- **Prediction Tracking**: Record initial/periodic `eta_predictions` and compare with `actual_end_time` on trip completion for accuracy evaluation.

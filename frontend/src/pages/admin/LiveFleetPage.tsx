import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Wifi, WifiOff, AlertTriangle, Navigation, Clock, Bus } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { useTrackingSocket } from '../../hooks/useTrackingSocket';
import { LiveFleetVehicle, RouteDeviationStatus, TripETA } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, StatusBadge } from '../../components/UI';
import { MapMarkerItem, SchoolMap } from '../../components/maps/SchoolMap';

function mapMarkerType(state: LiveFleetVehicle['marker_state']): MapMarkerItem['type'] {
  switch (state) {
    case 'MOVING':
      return 'bus_moving';
    case 'STATIONARY':
      return 'bus_stationary';
    case 'ROUTE_DEVIATION':
      return 'bus_deviation';
    case 'TRIP_COMPLETED':
      return 'bus_completed';
    default:
      return 'bus_stale';
  }
}

export const LiveFleetPage: React.FC = () => {
  const { user } = useAuth();
  const [fleet, setFleet] = useState<LiveFleetVehicle[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadFleet = useCallback(async () => {
    setError(null);
    try {
      const res = await api.get<LiveFleetVehicle[]>('/monitoring/live-fleet');
      setFleet(res.data);
      if (res.data.length > 0) {
        setSelectedId((prev) => (res.data.some((v) => v.vehicle_id === prev) ? prev : res.data[0].vehicle_id));
      }
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFleet();
  }, [loadFleet]);

  // Periodically mark vehicles STALE if >60s pass without a new GPS update
  useEffect(() => {
    const timer = window.setInterval(() => {
      const nowMs = Date.now();
      setFleet((prev) =>
        prev.map((v) => {
          if (!v.live_location || v.gps_connection_status !== 'LIVE') return v;
          const ageMs = nowMs - Date.parse(v.live_location.recorded_at);
          if (ageMs > 60000) {
            return {
              ...v,
              gps_connection_status: 'STALE',
              marker_state: v.deviation_status === 'DEVIATED' ? 'ROUTE_DEVIATION' : 'GPS_UNAVAILABLE',
              live_location: { ...v.live_location, is_stale: true },
            };
          }
          return v;
        })
      );
    }, 15000);
    return () => clearInterval(timer);
  }, []);

  const wsStatus = useTrackingSocket(Boolean(user), (msg) => {
    if (msg.type === 'VEHICLE_LOCATION_UPDATE' && typeof msg.vehicle_id === 'string') {
      const loc = msg.location as LiveFleetVehicle['live_location'];
      const dev = msg.deviation_status as RouteDeviationStatus | undefined;
      const eta = msg.eta as TripETA | undefined;

      setFleet((prev) =>
        prev.map((v) => {
          if (v.vehicle_id !== msg.vehicle_id) return v;
          const nextDev = dev || v.deviation_status;
          const nextState: LiveFleetVehicle['marker_state'] =
            nextDev === 'DEVIATED'
              ? 'ROUTE_DEVIATION'
              : loc && loc.speed >= 5
              ? 'MOVING'
              : 'STATIONARY';
          return {
            ...v,
            live_location: loc,
            gps_connection_status: 'LIVE',
            deviation_status: nextDev,
            marker_state: nextState,
            eta: eta || v.eta,
          };
        })
      );
    }
  });

  if (loading) return <LoadingSkeleton rows={6} />;
  if (error) return <ErrorState message={error} onRetry={loadFleet} />;

  const selected = fleet.find((v) => v.vehicle_id === selectedId) || fleet[0];

  const markers: MapMarkerItem[] = fleet
    .filter((v) => v.live_location)
    .map((v) => ({
      id: v.vehicle_id,
      lat: v.live_location!.latitude,
      lng: v.live_location!.longitude,
      label: `${v.registration_number} (${v.marker_state})`,
      sublabel: `${v.live_location!.speed.toFixed(1)} km/h • ${v.gps_connection_status}`,
      type: mapMarkerType(v.marker_state),
    }));

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Live Fleet Monitor</h1>
          <p className="text-sm text-slate-500">
            Real-time vehicle locations, trip status, route deviation, and ETA updates over WebSockets.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold border ${
              wsStatus === 'connected'
                ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                : wsStatus === 'reconnecting'
                ? 'bg-amber-50 text-amber-700 border-amber-200'
                : 'bg-red-50 text-red-700 border-red-200'
            }`}
          >
            {wsStatus === 'connected' ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
            WS: {wsStatus}
          </span>
          <button
            onClick={loadFleet}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
      </div>

      {fleet.length === 0 ? (
        <EmptyState title="No active vehicles" description="Register active vehicles to monitor them on the Live Fleet map." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-3 max-h-[620px] overflow-y-auto pr-1">
            {fleet.map((v) => (
              <button
                key={v.vehicle_id}
                onClick={() => setSelectedId(v.vehicle_id)}
                className={`w-full text-left rounded-xl border p-4 transition-colors ${
                  selected?.vehicle_id === v.vehicle_id
                    ? 'border-blue-600 bg-blue-50/50 shadow-sm'
                    : 'border-slate-200 bg-white hover:border-slate-300'
                }`}
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="font-bold text-slate-900 text-sm flex items-center gap-1.5">
                    <Bus className="h-4 w-4 text-blue-600" /> {v.registration_number}
                  </span>
                  <StatusBadge status={v.gps_connection_status} />
                </div>
                <div className="text-xs text-slate-600">
                  Driver: {v.assigned_driver?.full_name || 'Unassigned'}
                </div>
                {v.active_trip ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    <StatusBadge status={v.active_trip.status} />
                    {v.deviation_status === 'DEVIATED' && <StatusBadge status="DEVIATED" />}
                  </div>
                ) : (
                  <div className="mt-1 text-xs text-slate-400">No active trip</div>
                )}
              </button>
            ))}
          </div>

          <div className="lg:col-span-8 space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <SchoolMap
                markers={markers}
                polyline={selected?.route_polyline || []}
                isApproximateRoute={selected?.is_approximate_route ?? true}
                heightClass="h-96"
              />
            </div>

            {selected && (
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900">{selected.registration_number}</h2>
                    <p className="text-xs text-slate-500">
                      Driver: {selected.assigned_driver?.full_name || 'Unassigned'}{' '}
                      {selected.assigned_driver?.mobile_number ? `(${selected.assigned_driver.mobile_number})` : ''}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={selected.marker_state} />
                    <StatusBadge status={selected.deviation_status} />
                  </div>
                </div>

                {selected.gps_connection_status === 'STALE' && (
                  <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                    <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                    <span>
                      GPS location is stale (last update:{' '}
                      {selected.live_location ? new Date(selected.live_location.recorded_at).toLocaleTimeString() : '—'}).
                    </span>
                  </div>
                )}

                {selected.live_location?.is_simulated && (
                  <div className="rounded-lg border border-purple-200 bg-purple-50 px-3 py-2 text-xs text-purple-900 font-medium">
                    Simulated GPS data (development/testing only)
                  </div>
                )}

                <div className="grid gap-4 sm:grid-cols-3 text-sm">
                  <div className="rounded-lg bg-slate-50 p-3 border border-slate-100">
                    <div className="text-xs text-slate-500 flex items-center gap-1">
                      <Navigation className="h-3.5 w-3.5" /> GPS Telemetry
                    </div>
                    {selected.live_location ? (
                      <div className="mt-1 text-xs space-y-0.5">
                        <div className="font-mono font-semibold">
                          {selected.live_location.latitude.toFixed(5)}, {selected.live_location.longitude.toFixed(5)}
                        </div>
                        <div>Speed: {selected.live_location.speed.toFixed(1)} km/h</div>
                        <div>Source: {selected.live_location.source_type}</div>
                      </div>
                    ) : (
                      <div className="mt-1 text-xs text-slate-400">No GPS coordinates received</div>
                    )}
                  </div>

                  <div className="rounded-lg bg-slate-50 p-3 border border-slate-100">
                    <div className="text-xs text-slate-500">Active Trip &amp; Next Stop</div>
                    {selected.active_trip ? (
                      <div className="mt-1 text-xs space-y-0.5">
                        <div className="font-semibold text-slate-900">{selected.active_trip.route_name}</div>
                        <div>Type: {selected.active_trip.trip_type}</div>
                        <div>Next Stop: {selected.next_stop?.stop_name || 'Final / Completed'}</div>
                      </div>
                    ) : (
                      <div className="mt-1 text-xs text-slate-400">No active trip</div>
                    )}
                  </div>

                  <div className="rounded-lg bg-slate-50 p-3 border border-slate-100">
                    <div className="text-xs text-slate-500 flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5" /> ETA
                    </div>
                    {selected.eta && selected.eta.eta_mode !== 'UNAVAILABLE' ? (
                      <div className="mt-1 text-xs space-y-0.5">
                        <div className="font-semibold text-blue-700">
                          Next Stop:{' '}
                          {selected.eta.next_stop_eta_seconds !== undefined && selected.eta.next_stop_eta_seconds !== null
                            ? `${Math.ceil(selected.eta.next_stop_eta_seconds / 60)} min`
                            : '—'}
                        </div>
                        <div>Mode: {selected.eta.eta_mode}</div>
                        <div className="text-[11px] text-slate-400">{selected.eta.note}</div>
                      </div>
                    ) : (
                      <div className="mt-1 text-xs text-slate-400">ETA unavailable</div>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

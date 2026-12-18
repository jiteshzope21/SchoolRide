import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Trash2, ArrowUp, ArrowDown, MapPin } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { Driver, PaginatedResponse, RouteItem, RouteType, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, StatusBadge } from '../../components/UI';
import { MapMarkerItem, SchoolMap } from '../../components/maps/SchoolMap';

export const RoutesPage: React.FC = () => {
  const { showToast } = useToast();
  const [routes, setRoutes] = useState<RouteItem[]>([]);
  const [selectedRoute, setSelectedRoute] = useState<RouteItem | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [stopOpen, setStopOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [routeForm, setRouteForm] = useState({
    route_name: '',
    route_type: 'MORNING_PICKUP' as RouteType,
    starting_location_name: '',
    lat: 28.625,
    lng: 77.22,
    assigned_vehicle_id: '',
    assigned_driver_id: '',
  });

  const [stopForm, setStopForm] = useState({
    stop_name: '',
    address: '',
    lat: 28.62,
    lng: 77.21,
    geofence_radius_meters: 150,
    stop_type: 'BOTH',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rRes, vRes, dRes] = await Promise.all([
        api.get<PaginatedResponse<RouteItem>>('/routes', { params: { page: 1, page_size: 50 } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100 } }),
        api.get<PaginatedResponse<Driver>>('/drivers', { params: { page: 1, page_size: 100 } }),
      ]);
      setRoutes(rRes.data.items);
      setVehicles(vRes.data.items);
      setDrivers(dRes.data.items);
      if (rRes.data.items.length > 0) {
        setSelectedRoute((prev) => rRes.data.items.find((r) => r.id === prev?.id) || rRes.data.items[0]);
      } else {
        setSelectedRoute(null);
      }
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreateRoute = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await api.post<RouteItem>('/routes', {
        route_name: routeForm.route_name,
        route_type: routeForm.route_type,
        starting_location_name: routeForm.starting_location_name,
        starting_location: { lat: Number(routeForm.lat), lng: Number(routeForm.lng) },
        assigned_vehicle_id: routeForm.assigned_vehicle_id || null,
        assigned_driver_id: routeForm.assigned_driver_id || null,
      });
      showToast('Route created');
      setCreateOpen(false);
      setSelectedRoute(res.data);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleAddStop = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedRoute) return;
    setSaving(true);
    try {
      const res = await api.post<RouteItem>(`/routes/${selectedRoute.id}/stops`, {
        stop_name: stopForm.stop_name,
        address: stopForm.address,
        location: { lat: Number(stopForm.lat), lng: Number(stopForm.lng) },
        geofence_radius_meters: Number(stopForm.geofence_radius_meters),
        stop_type: stopForm.stop_type,
      });
      showToast('Stop added to route');
      setStopOpen(false);
      setSelectedRoute(res.data);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleRemoveStop = async (stopId: string) => {
    if (!selectedRoute) return;
    try {
      const res = await api.delete<RouteItem>(`/routes/${selectedRoute.id}/stops/${stopId}`);
      showToast('Stop removed');
      setSelectedRoute(res.data);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleMoveStop = async (idx: number, direction: -1 | 1) => {
    if (!selectedRoute) return;
    const stops = [...selectedRoute.stops];
    const targetIdx = idx + direction;
    if (targetIdx < 0 || targetIdx >= stops.length) return;
    const [moved] = stops.splice(idx, 1);
    stops.splice(targetIdx, 0, moved);
    try {
      const res = await api.put<RouteItem>(`/routes/${selectedRoute.id}/stops/reorder`, {
        ordered_stop_ids: stops.map((s) => s.id),
      });
      setSelectedRoute(res.data);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const mapMarkers: MapMarkerItem[] = selectedRoute
    ? [
        {
          id: 'start',
          lat: selectedRoute.starting_location.lat,
          lng: selectedRoute.starting_location.lng,
          label: `Start: ${selectedRoute.starting_location_name}`,
          type: 'start',
        },
        ...(selectedRoute.school_destination
          ? [
              {
                id: 'school',
                lat: selectedRoute.school_destination.lat,
                lng: selectedRoute.school_destination.lng,
                label: 'School Campus',
                type: 'school' as const,
              },
            ]
          : []),
        ...selectedRoute.stops.map((s) => ({
          id: s.id,
          lat: s.location.lat,
          lng: s.location.lng,
          label: `${s.sequence_number}. ${s.stop_name}`,
          sublabel: `${s.address} (Geofence: ${s.geofence_radius_meters}m)`,
          type: 'stop' as const,
          sequence: s.sequence_number,
        })),
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Routes &amp; Stops</h1>
          <p className="text-sm text-slate-500">Define morning/afternoon routes, ordered stops, and inspect paths on OpenStreetMap.</p>
        </div>
        <button
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Create Route
        </button>
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : routes.length === 0 ? (
        <EmptyState title="No routes created" description="Create a morning pickup or afternoon drop route to add stops." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-3">
            {routes.map((r) => (
              <button
                key={r.id}
                onClick={() => setSelectedRoute(r)}
                className={`w-full text-left rounded-xl border p-4 transition-colors ${
                  selectedRoute?.id === r.id
                    ? 'border-blue-600 bg-blue-50/50 shadow-sm'
                    : 'border-slate-200 bg-white hover:border-slate-300'
                }`}
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="font-semibold text-slate-900 text-sm">{r.route_name}</span>
                  <StatusBadge status={r.route_type} />
                </div>
                <div className="text-xs text-slate-500">
                  {r.stops.length} stops &bull; {(r.estimated_distance_meters / 1000).toFixed(1)} km &bull;{' '}
                  {Math.round(r.estimated_duration_seconds / 60)} min
                </div>
                {r.assigned_vehicle_summary && (
                  <div className="mt-1 text-xs font-medium text-blue-700">
                    Vehicle: {r.assigned_vehicle_summary.registration_number}
                  </div>
                )}
              </button>
            ))}
          </div>

          {selectedRoute && (
            <div className="lg:col-span-8 space-y-4">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900">{selectedRoute.route_name}</h2>
                    <p className="text-xs text-slate-500">
                      Est. {(selectedRoute.estimated_distance_meters / 1000).toFixed(2)} km &bull;{' '}
                      {Math.round(selectedRoute.estimated_duration_seconds / 60)} mins
                    </p>
                  </div>
                  <button
                    onClick={() => setStopOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                  >
                    <MapPin className="h-3.5 w-3.5" /> Add Stop
                  </button>
                </div>

                <SchoolMap
                  markers={mapMarkers}
                  polyline={selectedRoute.polyline_coordinates}
                  isApproximateRoute={selectedRoute.is_approximate_route}
                  heightClass="h-80"
                />
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h3 className="text-sm font-semibold text-slate-900 mb-3">Ordered Stops ({selectedRoute.stops.length})</h3>
                {selectedRoute.stops.length === 0 ? (
                  <p className="text-xs text-slate-500">No stops added yet. Click &ldquo;Add Stop&rdquo; above.</p>
                ) : (
                  <div className="divide-y divide-slate-100">
                    {selectedRoute.stops.map((s, idx) => (
                      <div key={s.id} className="flex items-center justify-between py-2.5">
                        <div className="flex items-center gap-3">
                          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-blue-600 text-xs font-bold text-white">
                            {s.sequence_number}
                          </span>
                          <div>
                            <div className="text-sm font-medium text-slate-900">{s.stop_name}</div>
                            <div className="text-xs text-slate-500">{s.address}</div>
                          </div>
                        </div>
                        <div className="flex items-center gap-1">
                          <button
                            disabled={idx === 0}
                            onClick={() => handleMoveStop(idx, -1)}
                            className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                          >
                            <ArrowUp className="h-4 w-4" />
                          </button>
                          <button
                            disabled={idx === selectedRoute.stops.length - 1}
                            onClick={() => handleMoveStop(idx, 1)}
                            className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                          >
                            <ArrowDown className="h-4 w-4" />
                          </button>
                          <button
                            onClick={() => handleRemoveStop(s.id)}
                            className="rounded p-1 text-red-600 hover:bg-red-50"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create Route" maxWidth="max-w-2xl">
        <form onSubmit={handleCreateRoute} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Route Name *</label>
              <input required value={routeForm.route_name} onChange={(e) => setRouteForm({ ...routeForm, route_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Route Type *</label>
              <select value={routeForm.route_type} onChange={(e) => setRouteForm({ ...routeForm, route_type: e.target.value as RouteType })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="MORNING_PICKUP">MORNING_PICKUP</option>
                <option value="AFTERNOON_DROP">AFTERNOON_DROP</option>
                <option value="SPECIAL_ROUTE">SPECIAL_ROUTE</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Starting Location Name *</label>
              <input required value={routeForm.starting_location_name} onChange={(e) => setRouteForm({ ...routeForm, starting_location_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Assigned Vehicle</label>
              <select value={routeForm.assigned_vehicle_id} onChange={(e) => setRouteForm({ ...routeForm, assigned_vehicle_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Optional --</option>
                {vehicles.map((v) => (
                  <option key={v.id} value={v.id}>{v.registration_number}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Assigned Driver</label>
              <select value={routeForm.assigned_driver_id} onChange={(e) => setRouteForm({ ...routeForm, assigned_driver_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Optional --</option>
                {drivers.map((d) => (
                  <option key={d.id} value={d.id}>{d.full_name}</option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Click Map to Set Starting Point ({routeForm.lat}, {routeForm.lng})</label>
            <SchoolMap
              center={[routeForm.lat, routeForm.lng]}
              heightClass="h-52"
              interactivePick
              onPickLocation={(lat, lng) => setRouteForm((f) => ({ ...f, lat, lng }))}
              markers={[{ id: 'start-pick', lat: routeForm.lat, lng: routeForm.lng, label: 'Start Point', type: 'start' }]}
            />
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setCreateOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">Create Route</button>
          </div>
        </form>
      </Modal>

      <Modal open={stopOpen} onClose={() => setStopOpen(false)} title="Add Stop to Route" maxWidth="max-w-2xl">
        <form onSubmit={handleAddStop} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Stop Name *</label>
              <input required value={stopForm.stop_name} onChange={(e) => setStopForm({ ...stopForm, stop_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Address *</label>
              <input required value={stopForm.address} onChange={(e) => setStopForm({ ...stopForm, address: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Geofence Radius (meters)</label>
              <input type="number" min={30} max={1000} value={stopForm.geofence_radius_meters} onChange={(e) => setStopForm({ ...stopForm, geofence_radius_meters: Number(e.target.value) })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Stop Type</label>
              <select value={stopForm.stop_type} onChange={(e) => setStopForm({ ...stopForm, stop_type: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="BOTH">BOTH</option>
                <option value="PICKUP">PICKUP</option>
                <option value="DROP">DROP</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Click Map to Set Stop Coordinates ({stopForm.lat}, {stopForm.lng})</label>
            <SchoolMap
              center={[stopForm.lat, stopForm.lng]}
              heightClass="h-52"
              interactivePick
              onPickLocation={(lat, lng) => setStopForm((f) => ({ ...f, lat, lng }))}
              markers={[{ id: 'stop-pick', lat: stopForm.lat, lng: stopForm.lng, label: 'New Stop', type: 'stop' }]}
            />
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setStopOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">Add Stop</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

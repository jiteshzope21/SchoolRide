import React, { useCallback, useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, Check, Route as RouteIcon, Sparkles, X } from 'lucide-react';
import { api } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { SchoolMap, MapMarkerItem } from '../../components/maps/SchoolMap';

interface RouteSummary {
  id: string;
  route_name: string;
  route_type: string;
}

interface StopItem {
  stop_id: string;
  stop_name: string;
  sequence_number: number;
  latitude: number;
  longitude: number;
}

interface OptimizationRec {
  id: string;
  route_id: string;
  route_name?: string;
  route_type?: string;
  status: string;
  provider?: string;
  is_road_network_verified: boolean;
  verification_note?: string;
  student_count: number;
  vehicle_capacity: number;
  capacity_utilization_pct: number;
  existing_distance_meters: number;
  proposed_distance_meters: number;
  distance_saved_meters: number;
  existing_duration_seconds: number;
  proposed_duration_seconds: number;
  time_saved_seconds: number;
  existing_sequence: StopItem[];
  proposed_sequence: StopItem[];
  existing_polyline: [number, number][];
  proposed_polyline: [number, number][];
  created_at: string;
}

export const RouteOptimizationPage: React.FC = () => {
  const { showToast } = useToast();
  const [routes, setRoutes] = useState<RouteSummary[]>([]);
  const [selectedRouteId, setSelectedRouteId] = useState('');
  const [recommendations, setRecommendations] = useState<OptimizationRec[]>([]);
  const [activeRec, setActiveRec] = useState<OptimizationRec | null>(null);
  const [editableStops, setEditableStops] = useState<StopItem[]>([]);
  const [loading, setLoading] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [rRes, oRes] = await Promise.all([
        api.get<{ items: RouteSummary[] }>('/routes', { params: { page: 1, page_size: 100 } }),
        api.get<OptimizationRec[]>('/route-optimization'),
      ]);
      const rItems = rRes.data.items || [];
      setRoutes(rItems);
      if (!selectedRouteId && rItems.length > 0) setSelectedRouteId(rItems[0].id);
      setRecommendations(oRes.data);
      if (oRes.data.length > 0 && !activeRec) {
        setActiveRec(oRes.data[0]);
        setEditableStops(oRes.data[0].proposed_sequence || []);
      }
    } catch {
      showToast('Failed to load route optimization data', 'error');
    }
  }, [selectedRouteId, activeRec, showToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleGenerate = async () => {
    if (!selectedRouteId) return;
    setLoading(true);
    try {
      const res = await api.post<OptimizationRec>('/route-optimization/generate', {
        route_id: selectedRouteId,
      });
      showToast('Route optimization suggestion generated', 'success');
      setActiveRec(res.data);
      setEditableStops(res.data.proposed_sequence || []);
      await loadData();
    } catch (err: any) {
      showToast(err?.response?.data?.detail || 'Failed to optimize route', 'error');
    } finally {
      setLoading(false);
    }
  };

  const moveStop = (index: number, delta: number) => {
    const nextIdx = index + delta;
    if (nextIdx < 0 || nextIdx >= editableStops.length) return;
    const copy = [...editableStops];
    const [moved] = copy.splice(index, 1);
    copy.splice(nextIdx, 0, moved);
    setEditableStops(copy.map((s, i) => ({ ...s, sequence_number: i + 1 })));
  };

  const handleApply = async () => {
    if (!activeRec) return;
    try {
      const res = await api.post<OptimizationRec>(`/route-optimization/${activeRec.id}/apply`, {
        custom_stop_ids: editableStops.map((s) => s.stop_id),
      });
      showToast('Optimized route sequence applied', 'success');
      setActiveRec(res.data);
      await loadData();
    } catch (err: any) {
      showToast(err?.response?.data?.detail || 'Failed to apply route', 'error');
    }
  };

  const handleReject = async () => {
    if (!activeRec) return;
    try {
      const res = await api.post<OptimizationRec>(`/route-optimization/${activeRec.id}/reject`);
      showToast('Suggestion rejected', 'warning');
      setActiveRec(res.data);
      await loadData();
    } catch {
      showToast('Failed to reject suggestion', 'error');
    }
  };

  const markers: MapMarkerItem[] = editableStops.map((s, i) => ({
    id: s.stop_id,
    lat: s.latitude,
    lng: s.longitude,
    label: `${i + 1}. ${s.stop_name}`,
    type: i === 0 ? 'start' : 'stop',
    sequence: i + 1,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Route Optimization Centre</h1>
          <p className="text-sm text-slate-500">
            Compare existing vs suggested stop sequences using OpenStreetMap road-network routing
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedRouteId}
            onChange={(e) => setSelectedRouteId(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
          >
            {routes.map((r) => (
              <option key={r.id} value={r.id}>
                {r.route_name} ({r.route_type})
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={loading || !selectedRouteId}
            onClick={handleGenerate}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            <Sparkles className="h-4 w-4" /> {loading ? 'Analyzing...' : 'Optimize Route'}
          </button>
        </div>
      </div>

      {activeRec ? (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2 space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                <div className="text-xs text-slate-500">Distance Saved</div>
                <div className="text-xl font-bold text-emerald-600">
                  {(activeRec.distance_saved_meters / 1000).toFixed(2)} km
                </div>
                <div className="text-[11px] text-slate-400">
                  {(activeRec.existing_distance_meters / 1000).toFixed(2)} →{' '}
                  {(activeRec.proposed_distance_meters / 1000).toFixed(2)} km
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                <div className="text-xs text-slate-500">Time Saved</div>
                <div className="text-xl font-bold text-blue-600">
                  {Math.round(activeRec.time_saved_seconds / 60)} min
                </div>
                <div className="text-[11px] text-slate-400">
                  {Math.round(activeRec.existing_duration_seconds / 60)} →{' '}
                  {Math.round(activeRec.proposed_duration_seconds / 60)} min
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                <div className="text-xs text-slate-500">Capacity Utilization</div>
                <div className="text-xl font-bold text-slate-900">{activeRec.capacity_utilization_pct}%</div>
                <div className="text-[11px] text-slate-400">
                  {activeRec.student_count} / {activeRec.vehicle_capacity || '—'} seats
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-3.5">
                <div className="text-xs text-slate-500">Routing Source</div>
                <div className="text-sm font-bold text-slate-900 mt-1">
                  {activeRec.is_road_network_verified ? 'Road-Network Verified' : 'Approximate Only'}
                </div>
                <div className="text-[11px] text-slate-500">{activeRec.provider}</div>
              </div>
            </div>

            {!activeRec.is_road_network_verified && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-800">
                {activeRec.verification_note}
              </div>
            )}

            <SchoolMap
              heightClass="h-[400px]"
              markers={markers}
              polyline={activeRec.proposed_polyline}
              secondaryPolyline={activeRec.existing_polyline}
              isApproximateRoute={!activeRec.is_road_network_verified}
            />
            <div className="flex items-center gap-4 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-1 w-5 bg-blue-600 inline-block" /> Proposed Route
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-1 w-5 border-t-2 border-dashed border-slate-400 inline-block" /> Existing Route
              </span>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-slate-900 flex items-center gap-1.5">
                <RouteIcon className="h-4 w-4 text-blue-600" /> Proposed Stop Order
              </h2>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">
                {activeRec.status}
              </span>
            </div>
            <div className="space-y-2 max-h-80 overflow-y-auto">
              {editableStops.map((s, idx) => (
                <div key={s.stop_id} className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-sm">
                  <span className="truncate font-medium text-slate-800">
                    {idx + 1}. {s.stop_name}
                  </span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => moveStop(idx, -1)}
                      disabled={idx === 0}
                      className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                    >
                      <ArrowUp className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveStop(idx, 1)}
                      disabled={idx === editableStops.length - 1}
                      className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
            {activeRec.status === 'PROPOSED' && (
              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  onClick={handleApply}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold text-white hover:bg-emerald-700"
                >
                  <Check className="h-4 w-4" /> Accept &amp; Apply
                </button>
                <button
                  type="button"
                  onClick={handleReject}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                >
                  <X className="h-4 w-4" /> Reject
                </button>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">
          Select a route and click &ldquo;Optimize Route&rdquo; to generate a stop sequence recommendation.
        </div>
      )}

      {recommendations.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="border-b border-slate-200 px-4 py-3 font-semibold text-slate-900">
            Optimization History
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Route</th>
                  <th className="px-4 py-2.5">Distance Saved</th>
                  <th className="px-4 py-2.5">Verification</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">View</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {recommendations.map((rec) => (
                  <tr key={rec.id}>
                    <td className="px-4 py-2.5 font-medium text-slate-800">{rec.route_name || rec.route_id}</td>
                    <td className="px-4 py-2.5 text-emerald-700">{(rec.distance_saved_meters / 1000).toFixed(2)} km</td>
                    <td className="px-4 py-2.5 text-xs text-slate-600">
                      {rec.is_road_network_verified ? 'Road-network' : 'Approximate'}
                    </td>
                    <td className="px-4 py-2.5 text-xs font-semibold">{rec.status}</td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          setActiveRec(rec);
                          setEditableStops(rec.proposed_sequence || []);
                        }}
                        className="text-xs font-semibold text-blue-600 hover:underline"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

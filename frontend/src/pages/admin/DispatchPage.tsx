import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Play,
  Pause,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Truck,
} from 'lucide-react';
import { api } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';

interface ConflictDetail {
  code: string;
  severity: string;
  message: string;
  suggested_resolution: string;
}

interface ProposedTrip {
  vehicle_id: string;
  vehicle_registration?: string;
  vehicle_capacity: number;
  driver_id?: string | null;
  driver_name?: string | null;
  route_id: string;
  route_name?: string;
  trip_type: string;
  eligible_count: number;
  excluded_count: number;
  already_generated: boolean;
  existing_trip_status?: string | null;
  issues: string[];
  conflict_details?: ConflictDetail[];
  recommended_vehicles?: { id: string; registration_number: string; capacity: number }[];
  recommended_drivers?: { id: string; full_name: string; license_expiry?: string }[];
  can_generate: boolean;
}

interface DispatchOverview {
  date: string;
  is_working_day: boolean;
  day_reason: string;
  summary: {
    total_trips: number;
    scheduled: number;
    ready: number;
    in_progress: number;
    completed: number;
    blocked_or_cancelled: number;
    conflicts_count: number;
  };
  trips: Array<{
    id: string;
    trip_type: string;
    status: string;
    scheduled_start_time?: string;
    vehicle_registration?: string;
    driver_name?: string;
    route_name?: string;
    deviation_status?: string;
  }>;
  proposed_trips: ProposedTrip[];
  conflicts: ProposedTrip[];
  unassigned_vehicles: Array<{ id: string; registration_number: string; capacity: number }>;
  unassigned_drivers: Array<{ id: string; full_name: string; license_expiry?: string }>;
  last_scheduler_run: { finished_at?: string | null; trips_created: number };
}

export const DispatchPage: React.FC = () => {
  const { showToast } = useToast();
  const [targetDate, setTargetDate] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [data, setData] = useState<DispatchOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<DispatchOverview>('/dispatch/overview', { params: { target_date: targetDate } });
      setData(res.data);
    } catch {
      showToast('Failed to load dispatch overview', 'error');
    } finally {
      setLoading(false);
    }
  }, [targetDate, showToast]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleGenerate = async (allowOverride = false) => {
    setGenerating(true);
    try {
      const res = await api.post<{ created_count: number; skipped_duplicate: number }>('/dispatch/generate', {
        date: targetDate,
        force: false,
        allow_override: allowOverride,
        override_reason: allowOverride ? 'Admin dispatch override' : undefined,
      });
      showToast(`Generated ${res.data.created_count} trip(s) (${res.data.skipped_duplicate} already existed)`, 'success');
      await loadOverview();
    } catch {
      showToast('Trip generation failed', 'error');
    } finally {
      setGenerating(false);
    }
  };

  const handleTripAction = async (tripId: string, action: 'start' | 'pause' | 'resume' | 'complete') => {
    try {
      await api.post(`/trips/${tripId}/${action}`);
      showToast(`Trip ${action}ed`, 'success');
      await loadOverview();
    } catch (err: any) {
      showToast(err?.response?.data?.detail || `Failed to ${action} trip`, 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Dispatch Centre</h1>
          <p className="text-sm text-slate-500">
            Unified daily trip generation, conflict detection, and live dispatch execution
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="date"
            value={targetDate}
            onChange={(e) => setTargetDate(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
          />
          <button
            type="button"
            onClick={loadOverview}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
          <button
            type="button"
            disabled={generating}
            onClick={() => handleGenerate(false)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            <Sparkles className="h-4 w-4" /> {generating ? 'Generating...' : 'Generate Trips'}
          </button>
        </div>
      </div>

      {loading && !data ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading dispatch overview...
        </div>
      ) : data ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm">
            <div className="flex items-center gap-2">
              <CalendarCheck className={`h-4 w-4 ${data.is_working_day ? 'text-emerald-600' : 'text-amber-600'}`} />
              <span className="font-semibold text-slate-800">
                {data.is_working_day ? 'School Working Day' : 'Non-Working Day'}
              </span>
              <span className="text-slate-500">— {data.day_reason}</span>
            </div>
            <div className="text-xs text-slate-500">
              Last scheduler tick:{' '}
              {data.last_scheduler_run?.finished_at
                ? new Date(data.last_scheduler_run.finished_at).toLocaleString()
                : 'Not recorded yet'}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: 'Total Trips', value: data.summary.total_trips, color: 'text-slate-900' },
              { label: 'Ready', value: data.summary.ready, color: 'text-blue-600' },
              { label: 'In Progress', value: data.summary.in_progress, color: 'text-emerald-600' },
              { label: 'Completed', value: data.summary.completed, color: 'text-teal-600' },
              { label: 'Blocked/Cancelled', value: data.summary.blocked_or_cancelled, color: 'text-slate-500' },
              { label: 'Conflicts', value: data.summary.conflicts_count, color: data.summary.conflicts_count > 0 ? 'text-red-600' : 'text-emerald-600' },
            ].map((card) => (
              <div key={card.label} className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="text-xs font-medium text-slate-500">{card.label}</div>
                <div className={`mt-1 text-2xl font-bold ${card.color}`}>{card.value}</div>
              </div>
            ))}
          </div>

          {data.conflicts.length > 0 && (
            <div className="rounded-xl border border-red-200 bg-red-50/70 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-red-800 font-semibold">
                  <AlertTriangle className="h-5 w-5" />
                  Scheduling Conflicts Detected ({data.conflicts.length})
                </div>
                <button
                  type="button"
                  onClick={() => handleGenerate(true)}
                  className="rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100"
                >
                  Generate Soft Conflicts with Audit Override
                </button>
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                {data.conflicts.map((c) => (
                  <div key={`${c.vehicle_id}-${c.route_id}-${c.trip_type}`} className="rounded-lg border border-red-200 bg-white p-3.5 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sm text-slate-900">
                        {c.route_name || c.route_id} ({c.trip_type.replace('_', ' ')})
                      </span>
                      <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-700">
                        {c.eligible_count} / {c.vehicle_capacity} seats
                      </span>
                    </div>
                    <div className="text-xs text-slate-600">
                      Vehicle: <strong>{c.vehicle_registration || 'Unassigned'}</strong> · Driver:{' '}
                      <strong>{c.driver_name || 'Unassigned'}</strong>
                    </div>
                    <ul className="space-y-1 text-xs text-red-700">
                      {(c.conflict_details || []).map((d, i) => (
                        <li key={i}>
                          <strong>{d.code}:</strong> {d.message} <span className="text-slate-600">({d.suggested_resolution})</span>
                        </li>
                      ))}
                    </ul>
                    {((c.recommended_vehicles?.length || 0) > 0 || (c.recommended_drivers?.length || 0) > 0) && (
                      <div className="rounded bg-slate-50 p-2 text-xs text-slate-700">
                        {c.recommended_vehicles && c.recommended_vehicles.length > 0 && (
                          <div>
                            Suggested Vehicles:{' '}
                            {c.recommended_vehicles.map((v) => `${v.registration_number} (${v.capacity}s)`).join(', ')}
                          </div>
                        )}
                        {c.recommended_drivers && c.recommended_drivers.length > 0 && (
                          <div>
                            Suggested Drivers: {c.recommended_drivers.map((d) => d.full_name).join(', ')}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
            <div className="border-b border-slate-200 px-4 py-3 flex items-center justify-between">
              <h2 className="font-semibold text-slate-900">Today&apos;s Scheduled &amp; Active Trips</h2>
              <span className="text-xs text-slate-500">
                Standby: {data.unassigned_vehicles.length} vehicles, {data.unassigned_drivers.length} drivers
              </span>
            </div>
            {data.trips.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                No trips generated for {data.date} yet. Click &ldquo;Generate Trips&rdquo; to schedule eligible routes.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Route &amp; Session</th>
                      <th className="px-4 py-3">Vehicle</th>
                      <th className="px-4 py-3">Driver</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.trips.map((t) => (
                      <tr key={t.id} className="hover:bg-slate-50/60">
                        <td className="px-4 py-3">
                          <div className="font-medium text-slate-900">{t.route_name || 'Route'}</div>
                          <div className="text-xs text-slate-500">
                            {t.trip_type.replace('_', ' ')} · {t.scheduled_start_time || '--:--'}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-700">
                          <span className="inline-flex items-center gap-1">
                            <Truck className="h-3.5 w-3.5 text-slate-400" />
                            {t.vehicle_registration || 'Unassigned'}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-slate-700">{t.driver_name || 'Unassigned'}</td>
                        <td className="px-4 py-3">
                          <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                            {t.status === 'IN_PROGRESS' && <Clock className="h-3 w-3 text-emerald-600" />}
                            {t.status === 'COMPLETED' && <CheckCircle2 className="h-3 w-3 text-teal-600" />}
                            {t.deviation_status === 'DEVIATED' && <ShieldAlert className="h-3 w-3 text-red-600" />}
                            {t.status}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-right space-x-1.5">
                          {(t.status === 'SCHEDULED' || t.status === 'READY') && (
                            <button
                              type="button"
                              onClick={() => handleTripAction(t.id, 'start')}
                              className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700"
                            >
                              <Play className="h-3 w-3" /> Start
                            </button>
                          )}
                          {t.status === 'IN_PROGRESS' && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleTripAction(t.id, 'pause')}
                                className="inline-flex items-center gap-1 rounded bg-amber-500 px-2.5 py-1 text-xs font-semibold text-white hover:bg-amber-600"
                              >
                                <Pause className="h-3 w-3" /> Pause
                              </button>
                              <button
                                type="button"
                                onClick={() => handleTripAction(t.id, 'complete')}
                                className="inline-flex items-center gap-1 rounded bg-blue-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-700"
                              >
                                Complete
                              </button>
                            </>
                          )}
                          {t.status === 'PAUSED' && (
                            <button
                              type="button"
                              onClick={() => handleTripAction(t.id, 'resume')}
                              className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700"
                            >
                              <Play className="h-3 w-3" /> Resume
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
};

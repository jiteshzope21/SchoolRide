import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw, ShieldAlert } from 'lucide-react';
import { api } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';

interface SafetyEventItem {
  id: string;
  vehicle_id: string;
  trip_id?: string | null;
  event_type: string;
  severity: string;
  status: string;
  title: string;
  explanation: string;
  max_observed_speed_kmh?: number | null;
  duration_seconds?: number | null;
  reading_count: number;
  last_observed_at: string;
}

interface SafetyEventsResponse {
  summary: {
    total: number;
    open_or_acknowledged: number;
    resolved: number;
    speeding: number;
    excessive_idling: number;
    out_of_hours: number;
    route_deviation: number;
  };
  items: SafetyEventItem[];
}

export const SafetyEventsPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<SafetyEventsResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [loading, setLoading] = useState(true);

  const loadEvents = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<SafetyEventsResponse>('/safety-events', {
        params: {
          status: statusFilter || undefined,
          event_type: typeFilter || undefined,
        },
      });
      setData(res.data);
    } catch {
      showToast('Failed to load safety events', 'error');
    } finally {
      setLoading(false);
    }
  }, [statusFilter, typeFilter, showToast]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  const handleReview = async (eventId: string, status: 'ACKNOWLEDGED' | 'RESOLVED' | 'DISMISSED') => {
    try {
      await api.patch(`/safety-events/${eventId}`, { status });
      showToast(`Event marked ${status}`, 'success');
      await loadEvents();
    } catch {
      showToast('Failed to update safety event', 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Driving Safety Events</h1>
          <p className="text-sm text-slate-500">
            Explainable, rule-based potential safety events requiring administrative review
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Statuses</option>
            <option value="OPEN">Open</option>
            <option value="ACKNOWLEDGED">Acknowledged</option>
            <option value="RESOLVED">Resolved</option>
            <option value="DISMISSED">Dismissed</option>
          </select>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All Event Types</option>
            <option value="SPEEDING">Speeding</option>
            <option value="EXCESSIVE_IDLING">Excessive Idling</option>
            <option value="ROUTE_DEVIATION">Route Deviation</option>
            <option value="OUT_OF_HOURS_MOVEMENT">Out-of-Hours Movement</option>
          </select>
          <button
            type="button"
            onClick={loadEvents}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" /> Refresh
          </button>
        </div>
      </div>

      {data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {[
            { label: 'Total Events', val: data.summary.total },
            { label: 'Awaiting Review', val: data.summary.open_or_acknowledged },
            { label: 'Resolved', val: data.summary.resolved },
            { label: 'Speeding', val: data.summary.speeding },
            { label: 'Excessive Idling', val: data.summary.excessive_idling },
            { label: 'Route Deviations', val: data.summary.route_deviation },
          ].map((c) => (
            <div key={c.label} className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-xs font-medium text-slate-500">{c.label}</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">{c.val}</div>
            </div>
          ))}
        </div>
      )}

      <div className="space-y-3">
        {loading && !data ? (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading safety events...
          </div>
        ) : data && data.items.length === 0 ? (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            <CheckCircle2 className="mx-auto mb-2 h-6 w-6 text-emerald-600" />
            No potential safety events match the current filter.
          </div>
        ) : (
          data?.items.map((ev) => (
            <div key={ev.id} className="rounded-xl border border-slate-200 bg-white p-4 flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1 max-w-2xl">
                <div className="flex items-center gap-2">
                  <ShieldAlert className={`h-4 w-4 ${ev.severity === 'HIGH' ? 'text-red-600' : 'text-amber-600'}`} />
                  <span className="font-semibold text-slate-900">{ev.title}</span>
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">
                    {ev.status}
                  </span>
                </div>
                <p className="text-sm text-slate-600">{ev.explanation}</p>
                <div className="text-xs text-slate-400">
                  Last observed: {new Date(ev.last_observed_at).toLocaleString()} · Readings: {ev.reading_count}
                  {ev.max_observed_speed_kmh != null ? ` · Max speed: ${ev.max_observed_speed_kmh} km/h` : ''}
                </div>
              </div>
              <div className="flex items-center gap-2">
                {ev.status === 'OPEN' && (
                  <button
                    type="button"
                    onClick={() => handleReview(ev.id, 'ACKNOWLEDGED')}
                    className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Acknowledge
                  </button>
                )}
                {(ev.status === 'OPEN' || ev.status === 'ACKNOWLEDGED') && (
                  <>
                    <button
                      type="button"
                      onClick={() => handleReview(ev.id, 'RESOLVED')}
                      className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      Resolve
                    </button>
                    <button
                      type="button"
                      onClick={() => handleReview(ev.id, 'DISMISSED')}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-50"
                    >
                      Dismiss
                    </button>
                  </>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

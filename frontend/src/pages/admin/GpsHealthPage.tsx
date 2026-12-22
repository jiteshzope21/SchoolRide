import React, { useCallback, useEffect, useState } from 'react';
import { Activity, AlertCircle, Battery, Radio, RefreshCw } from 'lucide-react';
import { api } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';

interface GpsHealthResponse {
  summary: {
    total_vehicles: number;
    healthy: number;
    degraded: number;
    stale: number;
    offline: number;
    unknown: number;
    open_incidents: number;
  };
  vehicles: Array<{
    vehicle_id: string;
    registration_number: string;
    operational_status: string;
    device_identifier?: string | null;
    gps_source: string;
    health_status: string;
    health_reason: string;
    accuracy_meters?: number | null;
    battery_level?: number | null;
    last_gps_at?: string | null;
    last_accepted_at?: string | null;
    failed_update_count: number;
    invalid_reading_count: number;
    duplicate_reading_count: number;
    auth_failure_count: number;
    rate_limit_count: number;
  }>;
}

const badgeClass = (status: string) => {
  switch (status) {
    case 'HEALTHY':
      return 'bg-emerald-100 text-emerald-800';
    case 'DEGRADED':
      return 'bg-amber-100 text-amber-800';
    case 'STALE':
      return 'bg-orange-100 text-orange-800';
    case 'OFFLINE':
      return 'bg-red-100 text-red-800';
    default:
      return 'bg-slate-100 text-slate-700';
  }
};

export const GpsHealthPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<GpsHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get<GpsHealthResponse>('/gps-health');
      setData(res.data);
    } catch {
      showToast('Failed to load GPS health diagnostics', 'error');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">GPS Reliability &amp; Device Health</h1>
          <p className="text-sm text-slate-500">
            Real-time telemetry diagnostics, accuracy monitoring, and device connectivity across all vehicles
          </p>
        </div>
        <button
          type="button"
          onClick={loadHealth}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-4 w-4" /> Refresh
        </button>
      </div>

      {loading && !data ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading device diagnostics...
        </div>
      ) : data ? (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: 'Healthy', val: data.summary.healthy, cls: 'text-emerald-600' },
              { label: 'Degraded', val: data.summary.degraded, cls: 'text-amber-600' },
              { label: 'Stale', val: data.summary.stale, cls: 'text-orange-600' },
              { label: 'Offline', val: data.summary.offline, cls: 'text-red-600' },
              { label: 'Unknown', val: data.summary.unknown, cls: 'text-slate-600' },
              { label: 'Open Incidents', val: data.summary.open_incidents, cls: 'text-red-700' },
            ].map((c) => (
              <div key={c.label} className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="text-xs font-medium text-slate-500">{c.label}</div>
                <div className={`mt-1 text-2xl font-bold ${c.cls}`}>{c.val}</div>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
            <div className="border-b border-slate-200 px-4 py-3 font-semibold text-slate-900 flex items-center gap-2">
              <Radio className="h-4 w-4 text-blue-600" /> Vehicle Telemetry Diagnostics
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Vehicle &amp; Device</th>
                    <th className="px-4 py-3">Source</th>
                    <th className="px-4 py-3">Health</th>
                    <th className="px-4 py-3">Accuracy / Battery</th>
                    <th className="px-4 py-3">Last Accepted GPS</th>
                    <th className="px-4 py-3">Diagnostics (Inv / Dup / Auth / RL)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.vehicles.map((v) => (
                    <tr key={v.vehicle_id} className="hover:bg-slate-50/60">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">{v.registration_number}</div>
                        <div className="text-xs text-slate-500">{v.device_identifier || 'No hardware ID'}</div>
                      </td>
                      <td className="px-4 py-3 text-xs font-medium text-slate-700">{v.gps_source}</td>
                      <td className="px-4 py-3">
                        <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${badgeClass(v.health_status)}`}>
                          <Activity className="h-3 w-3" /> {v.health_status}
                        </span>
                        <div className="text-[11px] text-slate-500 mt-0.5">{v.health_reason}</div>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        <div>Acc: {v.accuracy_meters != null ? `${Math.round(v.accuracy_meters)}m` : 'N/A'}</div>
                        <div className="inline-flex items-center gap-1 text-slate-500">
                          <Battery className="h-3 w-3" />
                          {v.battery_level != null ? `${Math.round(v.battery_level)}%` : 'Not supplied'}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {v.last_accepted_at ? new Date(v.last_accepted_at).toLocaleString() : 'Never'}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-700">
                        {v.invalid_reading_count} / {v.duplicate_reading_count} / {v.auth_failure_count} / {v.rate_limit_count}
                        {v.failed_update_count > 0 && (
                          <span className="ml-1.5 inline-flex items-center text-amber-600">
                            <AlertCircle className="h-3.5 w-3.5" />
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
};

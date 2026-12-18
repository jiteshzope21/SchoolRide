import React, { useCallback, useEffect, useState } from 'react';
import { BarChart3, Download } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { ErrorState, LoadingSkeleton } from '../../components/UI';

interface OverviewData {
  date_range: { start_date: string; end_date: string };
  fleet: { total_allocated_students: number; total_vehicles: number; active_vehicles: number; active_drivers: number };
  trips: { total: number; completed: number; cancelled: number; in_progress: number; deviated: number; delayed: number };
  attendance: { boarded: number; dropped_off: number; absent: number; expected: number; exception: number; total: number };
  gps_reliability: { active_vehicles: number; vehicles_live: number; vehicles_stale_or_offline: number };
  emergencies: { total: number; open: number; resolved: number };
}

interface VehicleReportRow {
  vehicle_id: string;
  registration_number: string;
  vehicle_type: string;
  capacity: number;
  allocated_students: number;
  utilization_percent: number;
  trips_scheduled: number;
  trips_completed: number;
}

interface RouteReportRow {
  route_id: string;
  route_name: string;
  route_type: string;
  stop_count: number;
  trips_total: number;
  trips_completed: number;
  deviations: number;
}

export const AnalyticsReportsPage: React.FC = () => {
  const { showToast } = useToast();
  const today = new Date().toISOString().slice(0, 10);
  const thirtyAgo = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);

  const [startDate, setStartDate] = useState(thirtyAgo);
  const [endDate, setEndDate] = useState(today);
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [vehicles, setVehicles] = useState<VehicleReportRow[]>([]);
  const [routes, setRoutes] = useState<RouteReportRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadReports = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { start_date: startDate, end_date: endDate };
      const [ov, vr, rr] = await Promise.all([
        api.get<OverviewData>('/reports/overview', { params }),
        api.get<{ items: VehicleReportRow[] }>('/reports/vehicles', { params }),
        api.get<{ items: RouteReportRow[] }>('/reports/routes', { params }),
      ]);
      setOverview(ov.data);
      setVehicles(vr.data.items);
      setRoutes(rr.data.items);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleExport = async (type: 'trips' | 'vehicles' | 'routes' | 'incidents') => {
    try {
      const res = await api.get('/reports/export.csv', {
        params: { report_type: type, start_date: startDate, end_date: endDate },
        responseType: 'blob',
      });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement('a');
      a.href = url;
      a.download = `schoolride_${type}_${startDate}_to_${endDate}.csv`;
      a.click();
      window.URL.revokeObjectURL(url);
      showToast(`Exported ${type} CSV report`);
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <BarChart3 className="h-6 w-6 text-blue-600" /> Transport Analytics &amp; Reports
          </h1>
          <p className="text-sm text-slate-500">Operational metrics, fleet utilization, attendance trends, and CSV exports.</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs" />
          <span className="text-xs text-slate-500">to</span>
          <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs" />
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {(['trips', 'vehicles', 'routes', 'incidents'] as const).map((t) => (
          <button
            key={t}
            onClick={() => handleExport(t)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" /> Export {t.toUpperCase()} CSV
          </button>
        ))}
      </div>

      {loading ? (
        <LoadingSkeleton rows={6} />
      ) : error || !overview ? (
        <ErrorState message={error || 'Failed to load analytics'} onRetry={loadReports} />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs text-slate-500">Trips (Completed / Total)</div>
              <div className="mt-1 text-2xl font-bold text-slate-900">
                {overview.trips.completed} / {overview.trips.total}
              </div>
              <div className="text-xs text-slate-500 mt-1">
                Cancelled: {overview.trips.cancelled} &bull; Delayed: {overview.trips.delayed} &bull; Deviated: {overview.trips.deviated}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs text-slate-500">Attendance Events</div>
              <div className="mt-1 text-2xl font-bold text-emerald-700">{overview.attendance.total}</div>
              <div className="text-xs text-slate-500 mt-1">
                Boarded: {overview.attendance.boarded} &bull; Dropped: {overview.attendance.dropped_off} &bull; Absent: {overview.attendance.absent}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs text-slate-500">GPS Reliability</div>
              <div className="mt-1 text-2xl font-bold text-blue-700">
                {overview.gps_reliability.vehicles_live} / {overview.gps_reliability.active_vehicles} Live
              </div>
              <div className="text-xs text-slate-500 mt-1">
                Stale/Offline: {overview.gps_reliability.vehicles_stale_or_offline}
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs text-slate-500">Emergency Incidents</div>
              <div className="mt-1 text-2xl font-bold text-red-700">{overview.emergencies.open} Open</div>
              <div className="text-xs text-slate-500 mt-1">
                Total: {overview.emergencies.total} &bull; Resolved: {overview.emergencies.resolved}
              </div>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white overflow-hidden shadow-sm">
              <div className="px-5 py-3.5 border-b border-slate-200 font-semibold text-sm text-slate-900">Vehicle Utilization</div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-500 uppercase">
                    <tr>
                      <th className="px-4 py-2.5">Vehicle</th>
                      <th className="px-4 py-2.5">Occupancy</th>
                      <th className="px-4 py-2.5">Trips (Comp/Sched)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {vehicles.map((v) => (
                      <tr key={v.vehicle_id}>
                        <td className="px-4 py-2.5 font-semibold text-slate-900">{v.registration_number}</td>
                        <td className="px-4 py-2.5">{v.allocated_students}/{v.capacity} ({v.utilization_percent}%)</td>
                        <td className="px-4 py-2.5">{v.trips_completed} / {v.trips_scheduled}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white overflow-hidden shadow-sm">
              <div className="px-5 py-3.5 border-b border-slate-200 font-semibold text-sm text-slate-900">Route Performance</div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-500 uppercase">
                    <tr>
                      <th className="px-4 py-2.5">Route</th>
                      <th className="px-4 py-2.5">Trips (Comp/Total)</th>
                      <th className="px-4 py-2.5">Deviations</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {routes.map((r) => (
                      <tr key={r.route_id}>
                        <td className="px-4 py-2.5 font-semibold text-slate-900">{r.route_name}</td>
                        <td className="px-4 py-2.5">{r.trips_completed} / {r.trips_total}</td>
                        <td className="px-4 py-2.5">{r.deviations}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

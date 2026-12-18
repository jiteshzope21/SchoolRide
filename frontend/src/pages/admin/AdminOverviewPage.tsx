import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  GraduationCap,
  Users,
  IdCard,
  Bus,
  Route,
  Link2,
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  ShieldAlert,
  FileWarning,
  CheckCircle2,
} from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { DashboardStats } from '../../types';
import { ErrorState, LoadingSkeleton } from '../../components/UI';

interface OperationsSummary {
  date: string;
  trips_scheduled_today: number;
  trips_not_started: number;
  trips_active: number;
  trips_completed: number;
  trips_delayed_or_deviated: number;
  vehicles_maintenance: number;
  open_emergencies: number;
  pending_parent_requests: number;
  pending_authorized_pickups: number;
  students_marked_not_travelling_today: number;
  expiring_documents_count: number;
}

export const AdminOverviewPage: React.FC = () => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [ops, setOps] = useState<OperationsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadStats = async () => {
    setLoading(true);
    setError(null);
    try {
      const [statsRes, opsRes] = await Promise.all([
        api.get<DashboardStats>('/admin/dashboard/stats'),
        api.get<OperationsSummary>('/admin/operations-summary'),
      ]);
      setStats(statsRes.data);
      setOps(opsRes.data);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStats();
  }, []);

  if (loading) return <LoadingSkeleton rows={6} />;
  if (error || !stats) return <ErrorState message={error || 'Failed to load dashboard'} onRetry={loadStats} />;

  const cards = [
    { label: 'Active Students', value: stats.total_students, icon: GraduationCap, to: '/admin/students', color: 'text-blue-600 bg-blue-50' },
    { label: 'Active Parents', value: stats.total_parents, icon: Users, to: '/admin/parents', color: 'text-indigo-600 bg-indigo-50' },
    { label: 'Active Drivers', value: stats.total_drivers, icon: IdCard, to: '/admin/drivers', color: 'text-emerald-600 bg-emerald-50' },
    { label: 'Active / Total Vehicles', value: `${stats.active_vehicles} / ${stats.total_vehicles}`, icon: Bus, to: '/admin/vehicles', color: 'text-slate-700 bg-slate-100' },
    { label: 'Active Routes', value: stats.total_routes, icon: Route, to: '/admin/routes', color: 'text-violet-600 bg-violet-50' },
    { label: 'Students Allocated', value: stats.students_allocated, icon: Link2, to: '/admin/allocations', color: 'text-emerald-600 bg-emerald-50' },
  ];

  const attentionItems = [
    { label: 'Open emergency / SOS incidents', count: ops?.open_emergencies ?? 0, to: '/admin/emergencies', urgent: true },
    { label: 'Expiring vehicle documents & driver licenses', count: ops?.expiring_documents_count ?? 0, to: '/admin/maintenance', urgent: false },
    { label: 'Pending parent transport requests', count: ops?.pending_parent_requests ?? 0, to: '/admin/parents', urgent: false },
    { label: 'Pending authorized pickup approvals', count: ops?.pending_authorized_pickups ?? 0, to: '/admin/parents', urgent: false },
    { label: 'Students without transport allocation', count: stats.students_unallocated, to: '/admin/allocations', urgent: false },
    { label: 'Drivers without vehicle assignment', count: stats.drivers_unassigned, to: '/admin/drivers', urgent: false },
    { label: 'Active vehicles without driver assignment', count: stats.vehicles_unassigned, to: '/admin/vehicles', urgent: false },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Daily Transport Operations</h1>
        <p className="text-sm text-slate-500 mt-1">
          Actionable exceptions, today&apos;s trip execution, fleet readiness, and master data summary.
        </p>
      </div>

      {ops && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Link to="/admin/trip-planning" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-blue-300">
            <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
              <span>Today&apos;s Trips</span>
              <CalendarClock className="h-4 w-4 text-blue-600" />
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">{ops.trips_scheduled_today}</p>
            <p className="text-xs text-slate-500 mt-1">
              {ops.trips_active} active · {ops.trips_not_started} pending · {ops.trips_completed} done
            </p>
          </Link>

          <Link to="/admin/emergencies" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-red-300">
            <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
              <span>Open Emergencies</span>
              <ShieldAlert className={`h-4 w-4 ${ops.open_emergencies > 0 ? 'text-red-600' : 'text-emerald-600'}`} />
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">{ops.open_emergencies}</p>
            <p className="text-xs text-slate-500 mt-1">{ops.trips_delayed_or_deviated} deviated trips today</p>
          </Link>

          <Link to="/admin/maintenance" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-amber-300">
            <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
              <span>Compliance Alerts</span>
              <FileWarning className={`h-4 w-4 ${ops.expiring_documents_count > 0 ? 'text-amber-600' : 'text-emerald-600'}`} />
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">{ops.expiring_documents_count}</p>
            <p className="text-xs text-slate-500 mt-1">{ops.vehicles_maintenance} vehicles in maintenance</p>
          </Link>

          <Link to="/admin/parents" className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-indigo-300">
            <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
              <span>Parent Self-Service</span>
              <CheckCircle2 className="h-4 w-4 text-indigo-600" />
            </div>
            <p className="mt-2 text-2xl font-bold text-slate-900">
              {ops.pending_parent_requests + ops.pending_authorized_pickups}
            </p>
            <p className="text-xs text-slate-500 mt-1">
              {ops.students_marked_not_travelling_today} marked not travelling today
            </p>
          </Link>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <Link
              key={c.label}
              to={c.to}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-blue-300 transition-colors flex items-center justify-between"
            >
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-slate-500">{c.label}</p>
                <p className="mt-2 text-2xl font-bold text-slate-900">{c.value}</p>
              </div>
              <div className={`rounded-xl p-3 ${c.color}`}>
                <Icon className="h-6 w-6" />
              </div>
            </Link>
          );
        })}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900 mb-4 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-amber-500" /> Operational Attention
        </h2>
        <div className="divide-y divide-slate-100">
          {attentionItems.map((item) => (
            <div key={item.label} className="flex items-center justify-between py-3">
              <span className="text-sm text-slate-700">{item.label}</span>
              <div className="flex items-center gap-3">
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    item.count > 0
                      ? item.urgent
                        ? 'bg-red-100 text-red-800'
                        : 'bg-amber-100 text-amber-800'
                      : 'bg-emerald-100 text-emerald-800'
                  }`}
                >
                  {item.count}
                </span>
                <Link to={item.to} className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-800">
                  Review <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

import React, { useCallback, useEffect, useState } from 'react';
import { Plus, Play, Pause, CheckCircle2, XCircle, Users, Edit2 } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import {
  AttendanceStatus,
  Driver,
  PaginatedResponse,
  RouteItem,
  Trip,
  TripAttendance,
  TripType,
  Vehicle,
} from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';

export const TripPlanningPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Trip> | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [routes, setRoutes] = useState<RouteItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);

  const [createOpen, setCreateOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    vehicle_id: '',
    driver_id: '',
    route_id: '',
    trip_type: 'MORNING_PICKUP' as TripType,
    scheduled_date: new Date().toISOString().slice(0, 10),
    scheduled_start_time: '07:30',
  });

  const [attendanceTrip, setAttendanceTrip] = useState<Trip | null>(null);
  const [attendanceList, setAttendanceList] = useState<TripAttendance[]>([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [tRes, vRes, dRes, rRes] = await Promise.all([
        api.get<PaginatedResponse<Trip>>('/trips', { params: { page, page_size: 15 } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100, operational_status: 'ACTIVE' } }),
        api.get<PaginatedResponse<Driver>>('/drivers', { params: { page: 1, page_size: 100, account_status: 'ACTIVE' } }),
        api.get<PaginatedResponse<RouteItem>>('/routes', { params: { page: 1, page_size: 100, status: 'ACTIVE' } }),
      ]);
      setData(tRes.data);
      setVehicles(vRes.data.items);
      setDrivers(dRes.data.items);
      setRoutes(rRes.data.items);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.post('/trips', { ...form, mark_ready: true });
      showToast('Trip scheduled successfully');
      setCreateOpen(false);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleTripAction = async (tripId: string, action: 'start' | 'pause' | 'resume' | 'complete' | 'cancel') => {
    try {
      await api.post(`/trips/${tripId}/${action}`);
      showToast(`Trip ${action}ed`);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const openAttendance = async (trip: Trip) => {
    setAttendanceTrip(trip);
    try {
      const res = await api.get<TripAttendance[]>(`/attendance/trips/${trip.id}`);
      setAttendanceList(res.data);
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleCorrectAttendance = async (studentId: string) => {
    if (!attendanceTrip) return;
    const statusInput = prompt('Enter corrected status (EXPECTED, BOARDED, DROPPED_OFF, ABSENT, NOT_BOARDED, EXCEPTION):');
    if (!statusInput) return;
    const note = prompt('Enter reason for manual attendance correction (min 3 chars):');
    if (!note || note.length < 3) return;
    try {
      await api.put(`/attendance/trips/${attendanceTrip.id}/students/${studentId}/correct`, {
        status: statusInput.trim().toUpperCase() as AttendanceStatus,
        note,
      });
      showToast('Attendance corrected and audited');
      openAttendance(attendanceTrip);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Trip Planning &amp; Execution</h1>
          <p className="text-sm text-slate-500">Schedule daily morning/afternoon trips, control lifecycle, and audit student attendance.</p>
        </div>
        <button
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Schedule Trip
        </button>
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No trips scheduled" description="Schedule a morning pickup or afternoon drop trip for an active vehicle and route." />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Date &amp; Time</th>
                  <th className="px-4 py-3">Route &amp; Type</th>
                  <th className="px-4 py-3">Vehicle &amp; Driver</th>
                  <th className="px-4 py-3">Attendance</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 text-xs">
                      <div className="font-semibold text-slate-900">{t.scheduled_date}</div>
                      <div className="text-slate-500">{t.scheduled_start_time}</div>
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <div className="font-medium text-slate-900">{t.route_summary?.route_name}</div>
                      <StatusBadge status={t.trip_type} />
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <div className="font-semibold text-blue-700">{t.vehicle_summary?.registration_number}</div>
                      <div className="text-slate-500">{t.driver_summary?.full_name}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {t.attendance_summary
                        ? `${t.attendance_summary.boarded} boarded / ${t.attendance_summary.dropped_off} dropped / ${t.attendance_summary.total} total`
                        : '—'}
                    </td>
                    <td className="px-4 py-3 space-x-1">
                      <StatusBadge status={t.status} />
                      {t.deviation_status === 'DEVIATED' && <StatusBadge status="DEVIATED" />}
                    </td>
                    <td className="px-4 py-3 text-right space-x-1.5 whitespace-nowrap">
                      {(t.status === 'SCHEDULED' || t.status === 'READY') && (
                        <button onClick={() => handleTripAction(t.id, 'start')} className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-700">
                          <Play className="h-3 w-3" /> Start
                        </button>
                      )}
                      {t.status === 'IN_PROGRESS' && (
                        <>
                          <button onClick={() => handleTripAction(t.id, 'pause')} className="inline-flex items-center gap-1 rounded-lg border border-amber-300 px-2.5 py-1 text-xs font-medium text-amber-800 hover:bg-amber-50">
                            <Pause className="h-3 w-3" /> Pause
                          </button>
                          <button onClick={() => handleTripAction(t.id, 'complete')} className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-700">
                            <CheckCircle2 className="h-3 w-3" /> Complete
                          </button>
                        </>
                      )}
                      {t.status === 'PAUSED' && (
                        <button onClick={() => handleTripAction(t.id, 'resume')} className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white">
                          <Play className="h-3 w-3" /> Resume
                        </button>
                      )}
                      {['SCHEDULED', 'READY', 'IN_PROGRESS', 'PAUSED'].includes(t.status) && (
                        <button onClick={() => handleTripAction(t.id, 'cancel')} className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50">
                          <XCircle className="h-3 w-3" /> Cancel
                        </button>
                      )}
                      <button onClick={() => openAttendance(t)} className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-100">
                        <Users className="h-3 w-3" /> Roster
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} totalPages={data.total_pages} total={data.total} onPageChange={setPage} />
        </div>
      )}

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Schedule Trip">
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Trip Type *</label>
              <select value={form.trip_type} onChange={(e) => setForm({ ...form, trip_type: e.target.value as TripType })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="MORNING_PICKUP">MORNING_PICKUP</option>
                <option value="AFTERNOON_DROP">AFTERNOON_DROP</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Scheduled Date *</label>
              <input required type="date" value={form.scheduled_date} onChange={(e) => setForm({ ...form, scheduled_date: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Start Time *</label>
              <input required type="time" value={form.scheduled_start_time} onChange={(e) => setForm({ ...form, scheduled_start_time: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Route *</label>
              <select required value={form.route_id} onChange={(e) => setForm({ ...form, route_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Select Route --</option>
                {routes.map((r) => (
                  <option key={r.id} value={r.id}>{r.route_name} ({r.route_type})</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Vehicle *</label>
              <select required value={form.vehicle_id} onChange={(e) => setForm({ ...form, vehicle_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Select Vehicle --</option>
                {vehicles.map((v) => (
                  <option key={v.id} value={v.id}>{v.registration_number} ({v.allocated_student_count}/{v.capacity})</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Driver *</label>
              <select required value={form.driver_id} onChange={(e) => setForm({ ...form, driver_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Select Driver --</option>
                {drivers.map((d) => (
                  <option key={d.id} value={d.id}>{d.full_name}</option>
                ))}
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setCreateOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Scheduling...' : 'Schedule Trip'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(attendanceTrip)} onClose={() => setAttendanceTrip(null)} title={`Trip Attendance — ${attendanceTrip?.route_summary?.route_name || ''}`} maxWidth="max-w-3xl">
        {attendanceList.length === 0 ? (
          <p className="text-sm text-slate-500">No attendance records initialized for this trip yet.</p>
        ) : (
          <div className="divide-y divide-slate-100">
            {attendanceList.map((a) => (
              <div key={a.id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <div className="font-semibold text-slate-900">{a.student_name}</div>
                  <div className="text-xs text-slate-500">
                    Stop: {a.stop_name || '—'} {a.note ? `• Note: ${a.note}` : ''}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={a.status} />
                  <button
                    onClick={() => handleCorrectAttendance(a.student_id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-100"
                  >
                    <Edit2 className="h-3 w-3" /> Correct
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Modal>
    </div>
  );
};

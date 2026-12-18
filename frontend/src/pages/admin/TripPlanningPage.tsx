import React, { useCallback, useEffect, useState } from 'react';
import { Plus, Play, Pause, CheckCircle2, XCircle, Users, Edit2, CalendarClock, Trash2 } from 'lucide-react';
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

  // Assignment-driven trip preview, school calendar, and vehicle substitutions
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewDate, setPreviewDate] = useState(new Date().toISOString().slice(0, 10));
  const [previewData, setPreviewData] = useState<{
    date: string;
    is_working_day: boolean;
    day_reason: string;
    proposed_trips: Array<{
      vehicle_id: string;
      vehicle_registration: string;
      vehicle_capacity: number;
      driver_name?: string;
      route_name?: string;
      trip_type: string;
      eligible_count: number;
      excluded_count: number;
      already_generated: boolean;
      issues: string[];
      can_generate: boolean;
    }>;
  } | null>(null);

  const [calOpen, setCalOpen] = useState(false);
  const [calEvents, setCalEvents] = useState<Array<{ id: string; date: string; title: string; event_type: string }>>([]);
  const [calForm, setCalForm] = useState({ date: new Date().toISOString().slice(0, 10), title: '', event_type: 'HOLIDAY' });

  const [subOpen, setSubOpen] = useState(false);
  const [subs, setSubs] = useState<Array<{ id: string; original_registration?: string; substitute_registration?: string; start_date: string; end_date: string; reason: string }>>([]);
  const [subForm, setSubForm] = useState({
    original_vehicle_id: '',
    substitute_vehicle_id: '',
    start_date: new Date().toISOString().slice(0, 10),
    end_date: new Date().toISOString().slice(0, 10),
    reason: 'Scheduled maintenance',
  });
  const [schedOpen, setSchedOpen] = useState(false);
  const [schedules, setSchedules] = useState<Array<{ id: string; name: string; trip_type: string; vehicle_registration?: string; route_name?: string; scheduled_start_time: string; days_of_week: string[] }>>([]);
  const [schedForm, setSchedForm] = useState({
    name: '',
    trip_type: 'MORNING_PICKUP' as TripType,
    vehicle_id: '',
    driver_id: '',
    route_id: '',
    scheduled_start_time: '07:30',
    effective_from: new Date().toISOString().slice(0, 10),
  });
  const [generating, setGenerating] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [tRes, vRes, dRes, rRes, sRes] = await Promise.all([
        api.get<PaginatedResponse<Trip>>('/trips', { params: { page, page_size: 15 } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100, operational_status: 'ACTIVE' } }),
        api.get<PaginatedResponse<Driver>>('/drivers', { params: { page: 1, page_size: 100, account_status: 'ACTIVE' } }),
        api.get<PaginatedResponse<RouteItem>>('/routes', { params: { page: 1, page_size: 100, status: 'ACTIVE' } }),
        api.get('/trips/schedules'),
      ]);
      setData(tRes.data);
      setVehicles(vRes.data.items);
      setDrivers(dRes.data.items);
      setRoutes(rRes.data.items);
      setSchedules(sRes.data || []);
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
        <div className="flex flex-wrap gap-2">
          <button
            onClick={async () => {
              setPreviewOpen(true);
              try {
                const res = await api.post('/trips/generate/preview', { date: previewDate });
                setPreviewData(res.data);
              } catch (err) {
                showToast(extractErrorMessage(err), 'error');
              }
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-blue-300 bg-blue-50 px-3.5 py-2.5 text-xs font-semibold text-blue-800 hover:bg-blue-100"
          >
            Auto-Generate Preview
          </button>
          <button
            onClick={async () => {
              setCalOpen(true);
              try {
                const res = await api.get('/admin/calendar');
                setCalEvents(res.data || []);
              } catch {
                // ignore
              }
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            School Calendar
          </button>
          <button
            onClick={async () => {
              setSubOpen(true);
              try {
                const res = await api.get('/vehicles/substitutions');
                setSubs(res.data || []);
              } catch {
                // ignore
              }
            }}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Vehicle Substitutions
          </button>
          <button
            onClick={() => setSchedOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <CalendarClock className="h-4 w-4" /> Schedules ({schedules.length})
          </button>
          <button
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-white hover:bg-navy-800"
          >
            <Plus className="h-4 w-4" /> Schedule Trip
          </button>
        </div>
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
      <Modal open={schedOpen} onClose={() => setSchedOpen(false)} title="Recurring Trip Schedules & Auto-Generation" maxWidth="max-w-3xl">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-50 p-3 rounded-lg border border-slate-200">
            <span className="text-xs text-slate-600">
              Automatically generate daily trips while skipping school holidays and duplicate schedules.
            </span>
            <button
              type="button"
              disabled={generating || schedules.length === 0}
              onClick={async () => {
                setGenerating(true);
                try {
                  const res = await api.post('/trips/schedules/generate', { days_ahead: 7 });
                  showToast(`Generated ${res.data.created_count} trips (skipped ${res.data.skipped_duplicate} duplicates, ${res.data.skipped_holiday} holidays)`);
                  loadData();
                } catch (err) {
                  showToast(extractErrorMessage(err), 'error');
                } finally {
                  setGenerating(false);
                }
              }}
              className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              {generating ? 'Generating...' : 'Generate Next 7 Days'}
            </button>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await api.post('/trips/schedules', schedForm);
                showToast('Recurring schedule created');
                setSchedForm({ ...schedForm, name: '' });
                loadData();
              } catch (err) {
                showToast(extractErrorMessage(err), 'error');
              }
            }}
            className="grid gap-2 sm:grid-cols-3 border border-slate-200 p-3 rounded-lg text-xs"
          >
            <input
              required
              placeholder="Schedule Name (e.g. Route A Morning)"
              value={schedForm.name}
              onChange={(e) => setSchedForm({ ...schedForm, name: e.target.value })}
              className="rounded border border-slate-300 px-2.5 py-1.5"
            />
            <select
              value={schedForm.trip_type}
              onChange={(e) => setSchedForm({ ...schedForm, trip_type: e.target.value as TripType })}
              className="rounded border border-slate-300 px-2.5 py-1.5"
            >
              <option value="MORNING_PICKUP">MORNING_PICKUP</option>
              <option value="AFTERNOON_DROP">AFTERNOON_DROP</option>
            </select>
            <input
              type="time"
              value={schedForm.scheduled_start_time}
              onChange={(e) => setSchedForm({ ...schedForm, scheduled_start_time: e.target.value })}
              className="rounded border border-slate-300 px-2.5 py-1.5"
            />
            <select
              required
              value={schedForm.route_id}
              onChange={(e) => setSchedForm({ ...schedForm, route_id: e.target.value })}
              className="rounded border border-slate-300 px-2.5 py-1.5"
            >
              <option value="">Select Route...</option>
              {routes.map((r) => <option key={r.id} value={r.id}>{r.route_name}</option>)}
            </select>
            <select
              required
              value={schedForm.vehicle_id}
              onChange={(e) => setSchedForm({ ...schedForm, vehicle_id: e.target.value })}
              className="rounded border border-slate-300 px-2.5 py-1.5"
            >
              <option value="">Select Vehicle...</option>
              {vehicles.map((v) => <option key={v.id} value={v.id}>{v.registration_number}</option>)}
            </select>
            <select
              required
              value={schedForm.driver_id}
              onChange={(e) => setSchedForm({ ...schedForm, driver_id: e.target.value })}
              className="rounded border border-slate-300 px-2.5 py-1.5"
            >
              <option value="">Select Driver...</option>
              {drivers.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
            </select>
            <button type="submit" className="sm:col-span-3 rounded-lg bg-navy-900 py-2 font-semibold text-white">
              Add Recurring Schedule (Mon–Fri)
            </button>
          </form>

          {schedules.length > 0 && (
            <div className="divide-y divide-slate-100 text-xs border border-slate-200 rounded-lg">
              {schedules.map((sc) => (
                <div key={sc.id} className="px-3 py-2 flex items-center justify-between">
                  <div>
                    <div className="font-semibold text-slate-900">{sc.name} ({sc.trip_type})</div>
                    <div className="text-slate-500">
                      {sc.route_name} · {sc.vehicle_registration} · {sc.scheduled_start_time}
                    </div>
                  </div>
                  <button
                    onClick={async () => {
                      await api.delete(`/trips/schedules/${sc.id}`);
                      loadData();
                    }}
                    className="text-rose-600 hover:text-rose-800"
                    title="Deactivate"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>

      {/* Assignment-Driven Trip Generation Preview Modal */}
      <Modal open={previewOpen} onClose={() => setPreviewOpen(false)} title="Assignment-Driven Trip Generation Preview" maxWidth="max-w-3xl">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="date"
              value={previewDate}
              onChange={(e) => setPreviewDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={async () => {
                const res = await api.post('/trips/generate/preview', { date: previewDate });
                setPreviewData(res.data);
              }}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold hover:bg-slate-50"
            >
              Refresh Preview
            </button>
            <button
              type="button"
              onClick={async () => {
                try {
                  const res = await api.post('/trips/generate/confirm', { date: previewDate });
                  showToast(`Generated ${res.data.created_count} trips (${res.data.skipped_duplicate} already existed)`);
                  setPreviewOpen(false);
                  loadData();
                } catch (err) {
                  showToast(extractErrorMessage(err), 'error');
                }
              }}
              className="rounded-lg bg-navy-900 px-4 py-1.5 text-xs font-semibold text-white"
            >
              Generate Trips for Date
            </button>
          </div>
          {previewData && (
            <div className="space-y-3 text-xs">
              <div className={`p-3 rounded-lg border ${previewData.is_working_day ? 'bg-emerald-50 border-emerald-200 text-emerald-900' : 'bg-amber-50 border-amber-200 text-amber-900'}`}>
                <strong>{previewData.date}:</strong> {previewData.day_reason} ({previewData.proposed_trips.length} vehicle-route trips)
              </div>
              {previewData.proposed_trips.length > 0 && (
                <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg max-h-64 overflow-y-auto">
                  {previewData.proposed_trips.map((pt, i) => (
                    <div key={i} className="p-3 flex items-center justify-between">
                      <div>
                        <div className="font-semibold text-slate-900">
                          {pt.vehicle_registration} · {pt.route_name} ({pt.trip_type})
                        </div>
                        <div className="text-slate-500">
                          Driver: {pt.driver_name || 'Unassigned'} · Eligible: {pt.eligible_count}/{pt.vehicle_capacity} · Excluded (Parent): {pt.excluded_count}
                        </div>
                      </div>
                      <span className={`px-2 py-0.5 rounded font-semibold ${pt.issues.length ? 'bg-rose-100 text-rose-800' : pt.already_generated ? 'bg-slate-100 text-slate-700' : 'bg-emerald-100 text-emerald-800'}`}>
                        {pt.issues.length ? pt.issues.join(', ') : pt.already_generated ? 'Generated' : 'Ready'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </Modal>

      {/* School Academic Calendar Modal */}
      <Modal open={calOpen} onClose={() => setCalOpen(false)} title="School Academic Calendar" maxWidth="max-w-2xl">
        <div className="space-y-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await api.post('/admin/calendar', calForm);
                showToast('Calendar event saved');
                setCalForm({ ...calForm, title: '' });
                const res = await api.get('/admin/calendar');
                setCalEvents(res.data || []);
              } catch (err) {
                showToast(extractErrorMessage(err), 'error');
              }
            }}
            className="grid gap-2 sm:grid-cols-4 text-xs"
          >
            <input type="date" required value={calForm.date} onChange={(e) => setCalForm({ ...calForm, date: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
            <input required placeholder="Event Title" value={calForm.title} onChange={(e) => setCalForm({ ...calForm, title: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
            <select value={calForm.event_type} onChange={(e) => setCalForm({ ...calForm, event_type: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5">
              <option value="HOLIDAY">HOLIDAY</option>
              <option value="VACATION">VACATION</option>
              <option value="CLOSURE">CLOSURE</option>
              <option value="SPECIAL_WORKING_DAY">SPECIAL_WORKING_DAY</option>
            </select>
            <button type="submit" className="rounded-lg bg-navy-900 text-white font-semibold py-1.5">Save Event</button>
          </form>
          <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg max-h-60 overflow-y-auto text-xs">
            {calEvents.length === 0 ? (
              <p className="p-3 text-slate-400">No calendar overrides recorded.</p>
            ) : (
              calEvents.map((ev) => (
                <div key={ev.id} className="px-3 py-2 flex items-center justify-between">
                  <div>
                    <span className="font-mono font-semibold">{ev.date}</span> — {ev.title} ({ev.event_type})
                  </div>
                  <button
                    onClick={async () => {
                      await api.delete(`/admin/calendar/${ev.date}`);
                      const res = await api.get('/admin/calendar');
                      setCalEvents(res.data || []);
                    }}
                    className="text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      </Modal>

      {/* Vehicle Substitution Modal */}
      <Modal open={subOpen} onClose={() => setSubOpen(false)} title="Temporary Vehicle Substitutions" maxWidth="max-w-2xl">
        <div className="space-y-4">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await api.post('/vehicles/substitutions', subForm);
                showToast('Vehicle substitution active');
                const res = await api.get('/vehicles/substitutions');
                setSubs(res.data || []);
              } catch (err) {
                showToast(extractErrorMessage(err), 'error');
              }
            }}
            className="grid gap-2 sm:grid-cols-2 text-xs"
          >
            <select required value={subForm.original_vehicle_id} onChange={(e) => setSubForm({ ...subForm, original_vehicle_id: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5">
              <option value="">Original Vehicle...</option>
              {vehicles.map((v) => <option key={v.id} value={v.id}>{v.registration_number}</option>)}
            </select>
            <select required value={subForm.substitute_vehicle_id} onChange={(e) => setSubForm({ ...subForm, substitute_vehicle_id: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5">
              <option value="">Substitute Vehicle...</option>
              {vehicles.map((v) => <option key={v.id} value={v.id}>{v.registration_number} (Cap {v.capacity})</option>)}
            </select>
            <input type="date" required value={subForm.start_date} onChange={(e) => setSubForm({ ...subForm, start_date: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
            <input type="date" required value={subForm.end_date} onChange={(e) => setSubForm({ ...subForm, end_date: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
            <input required placeholder="Reason" value={subForm.reason} onChange={(e) => setSubForm({ ...subForm, reason: e.target.value })} className="sm:col-span-2 rounded border border-slate-300 px-2.5 py-1.5" />
            <button type="submit" className="sm:col-span-2 rounded-lg bg-navy-900 text-white font-semibold py-2">Create Temporary Substitution</button>
          </form>
          {subs.length > 0 && (
            <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg text-xs">
              {subs.map((s) => (
                <div key={s.id} className="px-3 py-2 flex items-center justify-between">
                  <span><strong>{s.original_registration}</strong> → <strong>{s.substitute_registration}</strong> ({s.start_date} to {s.end_date})</span>
                  <button onClick={async () => { await api.delete(`/vehicles/substitutions/${s.id}`); setSubs(subs.filter((x) => x.id !== s.id)); }} className="text-rose-600">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
};

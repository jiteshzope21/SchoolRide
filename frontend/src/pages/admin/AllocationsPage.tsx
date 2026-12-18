import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { Allocation, PaginatedResponse, RouteItem, Student, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';

export const AllocationsPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Allocation> | null>(null);
  const [unallocatedStudents, setUnallocatedStudents] = useState<Student[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [routes, setRoutes] = useState<RouteItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);

  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    student_id: '',
    vehicle_id: '',
    morning_route_id: '',
    morning_stop_id: '',
    afternoon_route_id: '',
    afternoon_stop_id: '',
    recurrence_pattern: 'SCHOOL_WORKING_DAY',
    morning_enabled: true,
    afternoon_enabled: true,
    effective_start_date: new Date().toISOString().slice(0, 10),
    effective_end_date: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [alRes, unRes, vRes, rRes] = await Promise.all([
        api.get<PaginatedResponse<Allocation>>('/allocations', { params: { page, page_size: 15 } }),
        api.get<PaginatedResponse<Student>>('/students', { params: { page: 1, page_size: 100, allocation_status: 'UNALLOCATED', account_status: 'ACTIVE' } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100, operational_status: 'ACTIVE' } }),
        api.get<PaginatedResponse<RouteItem>>('/routes', { params: { page: 1, page_size: 100 } }),
      ]);
      setData(alRes.data);
      setUnallocatedStudents(unRes.data.items);
      setVehicles(vRes.data.items);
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

  const morningStops = routes.find((r) => r.id === form.morning_route_id)?.stops || [];
  const afternoonStops = routes.find((r) => r.id === form.afternoon_route_id)?.stops || [];

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.post('/allocations', {
        student_id: form.student_id,
        vehicle_id: form.vehicle_id,
        morning_route_id: form.morning_route_id || null,
        morning_stop_id: form.morning_stop_id || null,
        afternoon_route_id: form.afternoon_route_id || null,
        afternoon_stop_id: form.afternoon_stop_id || null,
        recurrence_pattern: form.recurrence_pattern,
        morning_enabled: form.morning_enabled,
        afternoon_enabled: form.afternoon_enabled,
        effective_start_date: form.effective_start_date || null,
        effective_end_date: form.effective_end_date || null,
      });
      showToast('Student transport allocation created');
      setModalOpen(false);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDeactivate = async (id: string) => {
    if (!confirm('Deactivate this transport allocation?')) return;
    try {
      await api.delete(`/allocations/${id}`);
      showToast('Allocation deactivated');
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Student Transport Allocations</h1>
          <p className="text-sm text-slate-500">
            Assign students to vehicles, morning pickup stops, and afternoon drop stops with capacity enforcement.
          </p>
        </div>
        <button
          onClick={() => {
            setForm({
              student_id: '',
              vehicle_id: '',
              morning_route_id: '',
              morning_stop_id: '',
              afternoon_route_id: '',
              afternoon_stop_id: '',
              recurrence_pattern: 'SCHOOL_WORKING_DAY',
              morning_enabled: true,
              afternoon_enabled: true,
              effective_start_date: new Date().toISOString().slice(0, 10),
              effective_end_date: '',
            });
            setModalOpen(true);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Allocate Student
        </button>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {vehicles.map((v) => (
          <div key={v.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-sm text-slate-900">{v.registration_number}</span>
              <span className="text-xs font-medium text-slate-600">
                {v.allocated_student_count} / {v.capacity} seats
              </span>
            </div>
            <div className="mt-2 h-2 w-full rounded-full bg-slate-100 overflow-hidden">
              <div
                className={`h-full ${v.allocated_student_count >= v.capacity ? 'bg-red-500' : 'bg-blue-600'}`}
                style={{ width: `${Math.min(100, Math.round((v.allocated_student_count / v.capacity) * 100))}%` }}
              />
            </div>
          </div>
        ))}
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No active allocations" description="Allocate students to active vehicles and route stops." />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Student</th>
                  <th className="px-4 py-3">Vehicle</th>
                  <th className="px-4 py-3">Morning Pickup</th>
                  <th className="px-4 py-3">Afternoon Drop</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((al) => (
                  <tr key={al.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{al.student_summary?.full_name}</div>
                      <div className="text-xs text-slate-500">
                        {al.student_summary?.admission_number} &bull; Class {al.student_summary?.class_name}-{al.student_summary?.division}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-semibold text-blue-700 text-xs">
                      {al.vehicle_summary?.registration_number}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <div>{al.morning_route_summary?.route_name || '—'}</div>
                      <div className="text-slate-400">{al.morning_stop_summary?.stop_name || ''}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      <div>{al.afternoon_route_summary?.route_name || '—'}</div>
                      <div className="text-slate-400">{al.afternoon_stop_summary?.stop_name || ''}</div>
                    </td>
                    <td className="px-4 py-3"><StatusBadge status={al.allocation_status} /></td>
                    <td className="px-4 py-3 text-right space-x-1.5">
                      {al.allocation_status !== 'INACTIVE' && (
                        <button
                          onClick={async () => {
                            const next = al.allocation_status === 'ACTIVE' ? 'SUSPENDED' : 'ACTIVE';
                            await api.put(`/allocations/${al.id}`, { allocation_status: next });
                            showToast(`Assignment ${next.toLowerCase()}`);
                            loadData();
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-amber-200 px-2.5 py-1 text-xs font-medium text-amber-800 hover:bg-amber-50"
                        >
                          {al.allocation_status === 'ACTIVE' ? 'Suspend' : 'Reactivate'}
                        </button>
                      )}
                      <button
                        onClick={() => handleDeactivate(al.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Remove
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="Allocate Student to Transport">
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Unallocated Student *</label>
            <select required value={form.student_id} onChange={(e) => setForm({ ...form, student_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="">-- Select Student --</option>
              {unallocatedStudents.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.full_name} ({s.admission_number}, Class {s.class_name}-{s.division})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Vehicle *</label>
            <select required value={form.vehicle_id} onChange={(e) => setForm({ ...form, vehicle_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="">-- Select Vehicle --</option>
              {vehicles.map((v) => (
                <option key={v.id} value={v.id} disabled={v.allocated_student_count >= v.capacity}>
                  {v.registration_number} ({v.allocated_student_count}/{v.capacity} seats)
                </option>
              ))}
            </select>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Morning Route</label>
              <select value={form.morning_route_id} onChange={(e) => setForm({ ...form, morning_route_id: e.target.value, morning_stop_id: '' })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Optional --</option>
                {routes.map((r) => (
                  <option key={r.id} value={r.id}>{r.route_name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Morning Stop</label>
              <select value={form.morning_stop_id} onChange={(e) => setForm({ ...form, morning_stop_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" disabled={!form.morning_route_id}>
                <option value="">-- Select Stop --</option>
                {morningStops.map((s) => (
                  <option key={s.id} value={s.id}>{s.sequence_number}. {s.stop_name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Afternoon Route</label>
              <select value={form.afternoon_route_id} onChange={(e) => setForm({ ...form, afternoon_route_id: e.target.value, afternoon_stop_id: '' })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">-- Optional --</option>
                {routes.map((r) => (
                  <option key={r.id} value={r.id}>{r.route_name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Afternoon Stop</label>
              <select value={form.afternoon_stop_id} onChange={(e) => setForm({ ...form, afternoon_stop_id: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" disabled={!form.afternoon_route_id}>
                <option value="">-- Select Stop --</option>
                {afternoonStops.map((s) => (
                  <option key={s.id} value={s.id}>{s.sequence_number}. {s.stop_name}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3 bg-slate-50 p-3 rounded-lg border border-slate-200">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Recurrence Pattern</label>
              <select
                value={form.recurrence_pattern}
                onChange={(e) => setForm({ ...form, recurrence_pattern: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
              >
                <option value="SCHOOL_WORKING_DAY">Every School Working Day</option>
                <option value="MON_FRI">Monday to Friday</option>
                <option value="MON_SAT">Monday to Saturday</option>
                <option value="EVERY_DAY">Every Day</option>
                <option value="WEEKENDS">Weekends Only</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Effective Start</label>
              <input type="date" value={form.effective_start_date} onChange={(e) => setForm({ ...form, effective_start_date: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Effective End (Optional)</label>
              <input type="date" value={form.effective_end_date} onChange={(e) => setForm({ ...form, effective_end_date: e.target.value })} className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs" />
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Allocating...' : 'Confirm Allocation'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

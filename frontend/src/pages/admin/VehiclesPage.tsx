import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Search, Edit2, UserCheck } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { Driver, GPSSourceType, OperationalStatus, PaginatedResponse, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';

export const VehiclesPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Vehicle> | null>(null);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Vehicle | null>(null);
  const [assignTarget, setAssignTarget] = useState<Vehicle | null>(null);
  const [selectedDriverId, setSelectedDriverId] = useState('');
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    registration_number: '',
    vehicle_type: 'BUS',
    capacity: 40,
    manufacturer: '',
    model: '',
    gps_tracking_source: 'HARDWARE' as GPSSourceType,
    device_identifier: '',
    device_manufacturer: '',
    device_model: '',
    operational_status: 'ACTIVE' as OperationalStatus,
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [vRes, dRes] = await Promise.all([
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page, page_size: 15, search: search || undefined } }),
        api.get<PaginatedResponse<Driver>>('/drivers', { params: { page: 1, page_size: 100 } }),
      ]);
      setData(vRes.data);
      setDrivers(dRes.data.items);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, search]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        registration_number: form.registration_number,
        vehicle_type: form.vehicle_type,
        capacity: Number(form.capacity),
        manufacturer: form.manufacturer || null,
        model: form.model || null,
        gps_tracking_source: form.gps_tracking_source,
        operational_status: form.operational_status,
        gps_device: form.device_identifier
          ? {
              device_identifier: form.device_identifier,
              manufacturer: form.device_manufacturer || null,
              model: form.device_model || null,
            }
          : null,
      };
      if (editing) {
        await api.put(`/vehicles/${editing.id}`, payload);
        showToast('Vehicle updated');
      } else {
        await api.post('/vehicles', payload);
        showToast('Vehicle registered');
      }
      setModalOpen(false);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleAssignDriver = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTarget) return;
    setSaving(true);
    try {
      await api.post(`/vehicles/${assignTarget.id}/assign-driver`, {
        driver_id: selectedDriverId || null,
      });
      showToast('Driver assignment updated');
      setAssignTarget(null);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Vehicles</h1>
          <p className="text-sm text-slate-500">Manage fleet capacity, GPS source configuration, and driver assignments.</p>
        </div>
        <button
          onClick={() => {
            setEditing(null);
            setForm({
              registration_number: '',
              vehicle_type: 'BUS',
              capacity: 40,
              manufacturer: '',
              model: '',
              gps_tracking_source: 'HARDWARE',
              device_identifier: '',
              device_manufacturer: '',
              device_model: '',
              operational_status: 'ACTIVE',
            });
            setModalOpen(true);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Register Vehicle
        </button>
      </div>

      <div className="bg-white p-4 rounded-xl border border-slate-200">
        <div className="relative max-w-sm">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
          <input
            type="text"
            placeholder="Search registration, make, or model..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
          />
        </div>
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No vehicles registered" description="Register school buses or vans to build routes and allocate students." />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Vehicle</th>
                  <th className="px-4 py-3">Capacity Occupancy</th>
                  <th className="px-4 py-3">Assigned Driver</th>
                  <th className="px-4 py-3">GPS Config (Phase 1)</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((v) => {
                  const pct = Math.min(100, Math.round((v.allocated_student_count / v.capacity) * 100));
                  return (
                    <tr key={v.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">{v.registration_number}</div>
                        <div className="text-xs text-slate-500">
                          {v.vehicle_type} {v.manufacturer ? `• ${v.manufacturer} ${v.model || ''}` : ''}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="text-xs font-medium text-slate-700 mb-1">
                          {v.allocated_student_count} / {v.capacity} seats ({pct}%)
                        </div>
                        <div className="h-1.5 w-28 rounded-full bg-slate-200 overflow-hidden">
                          <div className={`h-full ${pct >= 95 ? 'bg-red-500' : 'bg-blue-600'}`} style={{ width: `${pct}%` }} />
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {v.assigned_driver_summary ? (
                          <div>
                            <div className="font-medium text-slate-900">{v.assigned_driver_summary.full_name}</div>
                            <div className="text-slate-500">{v.assigned_driver_summary.mobile_number}</div>
                          </div>
                        ) : (
                          <span className="text-slate-400">Unassigned</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <StatusBadge status={v.gps_tracking_source} />
                        {v.gps_device_summary && (
                          <div className="mt-1 font-mono text-[11px] text-slate-500">{v.gps_device_summary.device_identifier}</div>
                        )}
                      </td>
                      <td className="px-4 py-3"><StatusBadge status={v.operational_status} /></td>
                      <td className="px-4 py-3 text-right space-x-2">
                        <button
                          onClick={() => {
                            setEditing(v);
                            setForm({
                              registration_number: v.registration_number,
                              vehicle_type: v.vehicle_type,
                              capacity: v.capacity,
                              manufacturer: v.manufacturer || '',
                              model: v.model || '',
                              gps_tracking_source: v.gps_tracking_source,
                              device_identifier: v.gps_device_summary?.device_identifier || '',
                              device_manufacturer: v.gps_device_summary?.manufacturer || '',
                              device_model: v.gps_device_summary?.model || '',
                              operational_status: v.operational_status,
                            });
                            setModalOpen(true);
                          }}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-100"
                        >
                          <Edit2 className="h-3.5 w-3.5" /> Edit
                        </button>
                        <button
                          onClick={() => { setAssignTarget(v); setSelectedDriverId(v.assigned_driver_id || ''); }}
                          className="inline-flex items-center gap-1 rounded-lg border border-blue-200 px-2.5 py-1 text-xs font-medium text-blue-700 hover:bg-blue-50"
                        >
                          <UserCheck className="h-3.5 w-3.5" /> Driver
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} totalPages={data.total_pages} total={data.total} onPageChange={setPage} />
        </div>
      )}

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editing ? 'Edit Vehicle' : 'Register Vehicle'}>
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Registration Number *</label>
              <input required value={form.registration_number} onChange={(e) => setForm({ ...form, registration_number: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Vehicle Type *</label>
              <select value={form.vehicle_type} onChange={(e) => setForm({ ...form, vehicle_type: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="BUS">BUS</option>
                <option value="MINI_BUS">MINI_BUS</option>
                <option value="VAN">VAN</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Capacity (Seats) *</label>
              <input required type="number" min={1} max={120} value={form.capacity} onChange={(e) => setForm({ ...form, capacity: Number(e.target.value) })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Operational Status</label>
              <select value={form.operational_status} onChange={(e) => setForm({ ...form, operational_status: e.target.value as OperationalStatus })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="ACTIVE">ACTIVE</option>
                <option value="MAINTENANCE">MAINTENANCE</option>
                <option value="INACTIVE">INACTIVE</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Manufacturer</label>
              <input value={form.manufacturer} onChange={(e) => setForm({ ...form, manufacturer: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Model</label>
              <input value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
          </div>

          <div className="border-t border-slate-200 pt-4">
            <h4 className="text-xs font-semibold uppercase text-slate-500 mb-3">GPS Tracking Configuration (Active in Phase 2)</h4>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Primary GPS Source</label>
                <select value={form.gps_tracking_source} onChange={(e) => setForm({ ...form, gps_tracking_source: e.target.value as GPSSourceType })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                  <option value="HARDWARE">HARDWARE</option>
                  <option value="DRIVER_MOBILE">DRIVER_MOBILE</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Hardware Device ID / IMEI</label>
                <input value={form.device_identifier} onChange={(e) => setForm({ ...form, device_identifier: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              </div>
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Register Vehicle'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(assignTarget)} onClose={() => setAssignTarget(null)} title={`Assign Driver — ${assignTarget?.registration_number}`}>
        <form onSubmit={handleAssignDriver} className="space-y-4">
          <select value={selectedDriverId} onChange={(e) => setSelectedDriverId(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <option value="">-- Unassigned --</option>
            {drivers.filter((d) => d.account_status === 'ACTIVE').map((d) => (
              <option key={d.id} value={d.id}>{d.full_name} ({d.mobile_number})</option>
            ))}
          </select>
          <div className="flex justify-end gap-3">
            <button type="button" onClick={() => setAssignTarget(null)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">Save Assignment</button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

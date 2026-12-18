import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Search, Edit2, KeyRound, Bus } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { Driver, PaginatedResponse, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';

export const DriversPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Driver> | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Driver | null>(null);
  const [assignTarget, setAssignTarget] = useState<Driver | null>(null);
  const [selectedVehicleId, setSelectedVehicleId] = useState('');
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    full_name: '',
    mobile_number: '',
    email: '',
    emergency_contact: '',
    license_number: '',
    license_expiry: '',
    address: '',
    initial_password: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dRes, vRes] = await Promise.all([
        api.get<PaginatedResponse<Driver>>('/drivers', { params: { page, page_size: 15, search: search || undefined } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100 } }),
      ]);
      setData(dRes.data);
      setVehicles(vRes.data.items);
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
      if (editing) {
        await api.put(`/drivers/${editing.id}`, {
          full_name: form.full_name,
          mobile_number: form.mobile_number,
          email: form.email || null,
          emergency_contact: form.emergency_contact,
          license_number: form.license_number,
          license_expiry: form.license_expiry,
          address: form.address || null,
        });
        showToast('Driver updated');
      } else {
        await api.post('/drivers', {
          ...form,
          email: form.email || null,
          address: form.address || null,
        });
        showToast('Driver registered (password change required on first login)');
      }
      setModalOpen(false);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleAssignVehicle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTarget) return;
    setSaving(true);
    try {
      await api.post(`/drivers/${assignTarget.id}/assign-vehicle`, {
        vehicle_id: selectedVehicleId || null,
      });
      showToast('Vehicle assignment updated');
      setAssignTarget(null);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleResetPassword = async (d: Driver) => {
    const pwd = prompt(`Enter temporary password (min 8 chars) for ${d.full_name}:`);
    if (!pwd || pwd.length < 8) {
      if (pwd !== null) showToast('Password must be at least 8 characters', 'warning');
      return;
    }
    try {
      await api.post(`/drivers/${d.id}/reset-password`, { new_password: pwd });
      showToast('Driver password reset');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Drivers</h1>
          <p className="text-sm text-slate-500">Manage bus drivers, licenses, credentials, and vehicle assignments.</p>
        </div>
        <button
          onClick={() => {
            setEditing(null);
            setForm({ full_name: '', mobile_number: '', email: '', emergency_contact: '', license_number: '', license_expiry: '', address: '', initial_password: '' });
            setModalOpen(true);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Register Driver
        </button>
      </div>

      <div className="bg-white p-4 rounded-xl border border-slate-200">
        <div className="relative max-w-sm">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
          <input
            type="text"
            placeholder="Search name, mobile, or license..."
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
        <EmptyState title="No drivers registered" description="Add bus drivers to assign them to school vehicles and routes." />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Driver</th>
                  <th className="px-4 py-3">License &amp; Expiry</th>
                  <th className="px-4 py-3">Assigned Vehicle</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((d) => (
                  <tr key={d.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{d.full_name}</div>
                      <div className="text-xs text-slate-500">{d.mobile_number} &bull; Emergency: {d.emergency_contact}</div>
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <div className="font-mono text-slate-800">{d.license_number}</div>
                      <div className="text-slate-500">Exp: {d.license_expiry}</div>
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {d.assigned_vehicle_summary ? (
                        <span className="font-semibold text-blue-700">{d.assigned_vehicle_summary.registration_number}</span>
                      ) : (
                        <span className="text-slate-400">Unassigned</span>
                      )}
                    </td>
                    <td className="px-4 py-3 space-x-1">
                      <StatusBadge status={d.availability_status} />
                      <StatusBadge status={d.account_status} />
                    </td>
                    <td className="px-4 py-3 text-right space-x-2">
                      <button
                        onClick={() => {
                          setEditing(d);
                          setForm({
                            full_name: d.full_name,
                            mobile_number: d.mobile_number,
                            email: d.email || '',
                            emergency_contact: d.emergency_contact,
                            license_number: d.license_number,
                            license_expiry: d.license_expiry,
                            address: d.address || '',
                            initial_password: '',
                          });
                          setModalOpen(true);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-100"
                      >
                        <Edit2 className="h-3.5 w-3.5" /> Edit
                      </button>
                      <button
                        onClick={() => { setAssignTarget(d); setSelectedVehicleId(d.assigned_vehicle_id || ''); }}
                        className="inline-flex items-center gap-1 rounded-lg border border-blue-200 px-2.5 py-1 text-xs font-medium text-blue-700 hover:bg-blue-50"
                      >
                        <Bus className="h-3.5 w-3.5" /> Vehicle
                      </button>
                      <button
                        onClick={() => handleResetPassword(d)}
                        className="inline-flex items-center gap-1 rounded-lg border border-amber-200 px-2.5 py-1 text-xs font-medium text-amber-800 hover:bg-amber-50"
                      >
                        <KeyRound className="h-3.5 w-3.5" /> Reset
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

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editing ? 'Edit Driver' : 'Register Driver'}>
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Full Name *</label>
              <input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Mobile Number *</label>
              <input required value={form.mobile_number} onChange={(e) => setForm({ ...form, mobile_number: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Emergency Contact *</label>
              <input required value={form.emergency_contact} onChange={(e) => setForm({ ...form, emergency_contact: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
              <input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">License Number *</label>
              <input required value={form.license_number} onChange={(e) => setForm({ ...form, license_number: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">License Expiry *</label>
              <input required type="date" value={form.license_expiry} onChange={(e) => setForm({ ...form, license_expiry: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
          </div>
          {!editing && (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Initial Password (min 8 chars) *</label>
              <input required type="password" minLength={8} value={form.initial_password} onChange={(e) => setForm({ ...form, initial_password: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
          )}
          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Register Driver'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(assignTarget)} onClose={() => setAssignTarget(null)} title={`Assign Vehicle — ${assignTarget?.full_name}`}>
        <form onSubmit={handleAssignVehicle} className="space-y-4">
          <select
            value={selectedVehicleId}
            onChange={(e) => setSelectedVehicleId(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">-- Unassigned --</option>
            {vehicles.filter((v) => v.operational_status === 'ACTIVE').map((v) => (
              <option key={v.id} value={v.id}>
                {v.registration_number} ({v.vehicle_type}, {v.capacity} seats)
              </option>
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

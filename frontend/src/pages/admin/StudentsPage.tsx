import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Search, Edit2, UserX, MapPin } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { PaginatedResponse, Parent, Student, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';
import { SchoolMap } from '../../components/maps/SchoolMap';

export const StudentsPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Student> | null>(null);
  const [parents, setParents] = useState<Parent[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [className, setClassName] = useState('');
  const [division, setDivision] = useState('');
  const [vehicleId, setVehicleId] = useState('');
  const [allocFilter, setAllocFilter] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Student | null>(null);
  const [saving, setSaving] = useState(false);
  const [geocoding, setGeocoding] = useState(false);

  const [form, setForm] = useState({
    admission_number: '',
    full_name: '',
    class_name: '',
    division: '',
    residential_address: '',
    lat: 28.6139,
    lng: 77.209,
    hasCoords: false,
    transportation_status: 'REQUIRED' as 'REQUIRED' | 'NOT_REQUIRED',
    parent_ids: [] as string[],
    preferred_pickup_note: '',
    preferred_drop_note: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params: Record<string, string | number> = { page, page_size: 15 };
      if (search) params.search = search;
      if (className) params.class_name = className;
      if (division) params.division = division;
      if (vehicleId) params.vehicle_id = vehicleId;
      if (allocFilter) params.allocation_status = allocFilter;

      const [stRes, pRes, vRes] = await Promise.all([
        api.get<PaginatedResponse<Student>>('/students', { params }),
        api.get<PaginatedResponse<Parent>>('/parents', { params: { page: 1, page_size: 100 } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100 } }),
      ]);
      setData(stRes.data);
      setParents(pRes.data.items);
      setVehicles(vRes.data.items);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, search, className, division, vehicleId, allocFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openCreate = () => {
    setEditing(null);
    setForm({
      admission_number: '',
      full_name: '',
      class_name: '',
      division: '',
      residential_address: '',
      lat: 28.6139,
      lng: 77.209,
      hasCoords: false,
      transportation_status: 'REQUIRED',
      parent_ids: [],
      preferred_pickup_note: '',
      preferred_drop_note: '',
    });
    setModalOpen(true);
  };

  const openEdit = (st: Student) => {
    setEditing(st);
    setForm({
      admission_number: st.admission_number,
      full_name: st.full_name,
      class_name: st.class_name,
      division: st.division,
      residential_address: st.residential_address,
      lat: st.home_location?.lat ?? 28.6139,
      lng: st.home_location?.lng ?? 77.209,
      hasCoords: Boolean(st.home_location),
      transportation_status: st.transportation_status,
      parent_ids: st.parent_ids,
      preferred_pickup_note: st.preferred_pickup_note || '',
      preferred_drop_note: st.preferred_drop_note || '',
    });
    setModalOpen(true);
  };

  const handleGeocode = async () => {
    if (!form.residential_address.trim()) return;
    setGeocoding(true);
    try {
      const res = await api.get('/admin/geocode', { params: { address: form.residential_address } });
      if (res.data.found && res.data.result) {
        setForm((f) => ({
          ...f,
          lat: res.data.result.lat,
          lng: res.data.result.lng,
          hasCoords: true,
        }));
        showToast('Address geocoded! You can refine the pin on the map.', 'success');
      } else {
        showToast('Geocoding did not find a match. Please click on the map to set coordinates.', 'warning');
      }
    } catch {
      showToast('Geocoding unavailable. Click on the map to set coordinates manually.', 'warning');
    } finally {
      setGeocoding(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        admission_number: form.admission_number,
        full_name: form.full_name,
        class_name: form.class_name,
        division: form.division,
        residential_address: form.residential_address,
        home_location: form.hasCoords ? { lat: Number(form.lat), lng: Number(form.lng) } : null,
        transportation_status: form.transportation_status,
        parent_ids: form.parent_ids,
        preferred_pickup_note: form.preferred_pickup_note || null,
        preferred_drop_note: form.preferred_drop_note || null,
      };
      if (editing) {
        await api.put(`/students/${editing.id}`, payload);
        showToast('Student updated successfully');
      } else {
        await api.post('/students', payload);
        showToast('Student registered successfully');
      }
      setModalOpen(false);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDeactivate = async (st: Student) => {
    if (!confirm(`Deactivate student ${st.full_name}? Their active transport allocation will also be deactivated.`)) return;
    try {
      await api.delete(`/students/${st.id}`);
      showToast('Student deactivated');
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Students</h1>
          <p className="text-sm text-slate-500">Manage student profiles, parent links, and residential coordinates.</p>
        </div>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Register Student
        </button>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 bg-white p-4 rounded-xl border border-slate-200">
        <div className="relative">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
          <input
            type="text"
            placeholder="Search name or admission #..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm"
          />
        </div>
        <input
          type="text"
          placeholder="Class (e.g. 5)"
          value={className}
          onChange={(e) => { setClassName(e.target.value); setPage(1); }}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        <input
          type="text"
          placeholder="Division (e.g. A)"
          value={division}
          onChange={(e) => { setDivision(e.target.value); setPage(1); }}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        <select
          value={vehicleId}
          onChange={(e) => { setVehicleId(e.target.value); setPage(1); }}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">All Vehicles</option>
          {vehicles.map((v) => (
            <option key={v.id} value={v.id}>{v.registration_number}</option>
          ))}
        </select>
        <select
          value={allocFilter}
          onChange={(e) => { setAllocFilter(e.target.value); setPage(1); }}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">All Allocation Status</option>
          <option value="ALLOCATED">Allocated</option>
          <option value="UNALLOCATED">Unallocated</option>
        </select>
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No students found"
          description="Register students to link them with parents and allocate school transport."
          action={
            <button onClick={openCreate} className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white">
              Register First Student
            </button>
          }
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Admission #</th>
                  <th className="px-4 py-3">Student</th>
                  <th className="px-4 py-3">Class</th>
                  <th className="px-4 py-3">Parents</th>
                  <th className="px-4 py-3">Transport</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((st) => (
                  <tr key={st.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-mono text-xs text-slate-700">{st.admission_number}</td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{st.full_name}</div>
                      <div className="text-xs text-slate-500 truncate max-w-xs">{st.residential_address}</div>
                    </td>
                    <td className="px-4 py-3">{st.class_name} - {st.division}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {st.parents_summary.length > 0
                        ? st.parents_summary.map((p) => p.full_name).join(', ')
                        : <span className="text-slate-400">None linked</span>}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {st.allocation_summary ? (
                        <span className="font-medium text-blue-700">{st.allocation_summary.vehicle_registration}</span>
                      ) : (
                        <StatusBadge status="UNALLOCATED" />
                      )}
                    </td>
                    <td className="px-4 py-3"><StatusBadge status={st.account_status} /></td>
                    <td className="px-4 py-3 text-right space-x-2">
                      <button onClick={() => openEdit(st)} className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-100">
                        <Edit2 className="h-3.5 w-3.5" /> Edit
                      </button>
                      {st.account_status === 'ACTIVE' && (
                        <button onClick={() => handleDeactivate(st)} className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50">
                          <UserX className="h-3.5 w-3.5" /> Deactivate
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} totalPages={data.total_pages} total={data.total} onPageChange={setPage} />
        </div>
      )}

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editing ? 'Edit Student' : 'Register Student'} maxWidth="max-w-3xl">
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Admission Number *</label>
              <input required value={form.admission_number} onChange={(e) => setForm({ ...form, admission_number: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Full Name *</label>
              <input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Class *</label>
              <input required value={form.class_name} onChange={(e) => setForm({ ...form, class_name: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Division *</label>
              <input required value={form.division} onChange={(e) => setForm({ ...form, division: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Residential Address *</label>
            <div className="flex gap-2">
              <input required value={form.residential_address} onChange={(e) => setForm({ ...form, residential_address: e.target.value })} className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
              <button type="button" onClick={handleGeocode} disabled={geocoding} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium hover:bg-slate-50">
                <MapPin className="h-3.5 w-3.5" /> {geocoding ? 'Locating...' : 'Geocode'}
              </button>
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-slate-700">Home Coordinates (Click map to set/adjust)</label>
              {form.hasCoords && (
                <span className="text-xs font-mono text-slate-500">{form.lat}, {form.lng}</span>
              )}
            </div>
            <SchoolMap
              center={[form.lat, form.lng]}
              heightClass="h-56"
              interactivePick
              onPickLocation={(lat, lng) => setForm((f) => ({ ...f, lat, lng, hasCoords: true }))}
              markers={form.hasCoords ? [{ id: 'home', lat: form.lat, lng: form.lng, label: 'Student Home', type: 'student' }] : []}
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Transportation Status</label>
              <select
                value={form.transportation_status}
                onChange={(e) => setForm({ ...form, transportation_status: e.target.value as 'REQUIRED' | 'NOT_REQUIRED' })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="REQUIRED">REQUIRED</option>
                <option value="NOT_REQUIRED">NOT_REQUIRED</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Link Parents / Guardians</label>
              <select
                multiple
                value={form.parent_ids}
                onChange={(e) => setForm({ ...form, parent_ids: Array.from(e.target.selectedOptions, (o) => o.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm h-24"
              >
                {parents.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.full_name} ({p.mobile_number})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-50">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-800 disabled:opacity-60">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Register Student'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

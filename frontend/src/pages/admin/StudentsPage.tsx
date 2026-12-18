import React, { useEffect, useState, useCallback } from 'react';
import { Plus, Search, Edit2, UserX, MapPin, Upload, Download, Copy, CheckCircle2, AlertTriangle } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { PaginatedResponse, Parent, RouteItem, RouteStop, Student, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';
import { SchoolMap } from '../../components/maps/SchoolMap';

interface BulkPreviewRow {
  row_number: number;
  admission_number: string;
  full_name: string;
  class_name: string;
  division: string;
  residential_address: string;
  transportation_status: string;
  parent_full_name: string;
  parent_mobile_number: string;
  parent_email?: string;
  parent_relationship: string;
  valid: boolean;
  parent_match_status: string;
  errors: string[];
  warnings: string[];
}

export const StudentsPage: React.FC = () => {
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<Student> | null>(null);
  const [parents, setParents] = useState<Parent[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [routes, setRoutes] = useState<RouteItem[]>([]);
  const [stopsByRoute, setStopsByRoute] = useState<Record<string, RouteStop[]>>({});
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

  const [activationBanner, setActivationBanner] = useState<{ parentName: string; url: string; warnings: string[] } | null>(null);

  // Unified registration + edit form
  const [form, setForm] = useState({
    admission_number: '',
    full_name: '',
    class_name: '',
    division: '',
    date_of_birth: '',
    residential_address: '',
    lat: 28.6139,
    lng: 77.209,
    hasCoords: false,
    transportation_status: 'REQUIRED' as 'REQUIRED' | 'NOT_REQUIRED',
    parent_ids: [] as string[],
    preferred_pickup_note: '',
    preferred_drop_note: '',
    // Unified parent fields (create mode)
    parent_full_name: '',
    parent_mobile_number: '',
    parent_email: '',
    parent_relationship: 'Parent',
    emergency_contact: '',
    confirm_name_mismatch: false,
    // Optional auto-allocation
    auto_allocate: false,
    alloc_vehicle_id: '',
    morning_route_id: '',
    morning_stop_id: '',
    afternoon_route_id: '',
    afternoon_stop_id: '',
  });

  const [parentLookup, setParentLookup] = useState<{
    found: boolean;
    full_name?: string;
    linked_children_count?: number;
  } | null>(null);

  // Bulk import state
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkPreview, setBulkPreview] = useState<{
    total_rows: number;
    valid_count: number;
    invalid_count: number;
    rows: BulkPreviewRow[];
  } | null>(null);
  const [bulkResult, setBulkResult] = useState<{
    imported_count: number;
    failed_count: number;
    new_parents_created: number;
    existing_parents_reused: number;
  } | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);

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

      const [stRes, pRes, vRes, rRes] = await Promise.all([
        api.get<PaginatedResponse<Student>>('/students', { params }),
        api.get<PaginatedResponse<Parent>>('/parents', { params: { page: 1, page_size: 100 } }),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100 } }),
        api.get<PaginatedResponse<RouteItem>>('/routes', { params: { page: 1, page_size: 100 } }),
      ]);
      setData(stRes.data);
      setParents(pRes.data.items);
      setVehicles(vRes.data.items);
      setRoutes(rRes.data.items);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, search, className, division, vehicleId, allocFilter]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const loadRouteStops = async (routeId: string) => {
    if (!routeId || stopsByRoute[routeId]) return;
    try {
      const res = await api.get<RouteStop[]>(`/routes/${routeId}/stops`);
      setStopsByRoute((prev) => ({ ...prev, [routeId]: res.data }));
    } catch {
      // ignore
    }
  };

  const handleLookupParent = async (mobile: string) => {
    if (mobile.replace(/\D/g, '').length < 7) {
      setParentLookup(null);
      return;
    }
    try {
      const res = await api.get('/students/parent-lookup', { params: { mobile } });
      setParentLookup(res.data);
      if (res.data.found && !form.parent_full_name.trim() && res.data.full_name) {
        setForm((f) => ({ ...f, parent_full_name: res.data.full_name }));
      }
    } catch {
      setParentLookup(null);
    }
  };

  const openCreate = () => {
    setEditing(null);
    setParentLookup(null);
    setForm({
      admission_number: '',
      full_name: '',
      class_name: '',
      division: '',
      date_of_birth: '',
      residential_address: '',
      lat: 28.6139,
      lng: 77.209,
      hasCoords: false,
      transportation_status: 'REQUIRED',
      parent_ids: [],
      preferred_pickup_note: '',
      preferred_drop_note: '',
      parent_full_name: '',
      parent_mobile_number: '',
      parent_email: '',
      parent_relationship: 'Parent',
      emergency_contact: '',
      confirm_name_mismatch: false,
      auto_allocate: false,
      alloc_vehicle_id: '',
      morning_route_id: '',
      morning_stop_id: '',
      afternoon_route_id: '',
      afternoon_stop_id: '',
    });
    setModalOpen(true);
  };

  const openEdit = (st: Student) => {
    setEditing(st);
    setForm((f) => ({
      ...f,
      admission_number: st.admission_number,
      full_name: st.full_name,
      class_name: st.class_name,
      division: st.division,
      date_of_birth: st.date_of_birth || '',
      residential_address: st.residential_address,
      lat: st.home_location?.lat ?? 28.6139,
      lng: st.home_location?.lng ?? 77.209,
      hasCoords: Boolean(st.home_location),
      transportation_status: st.transportation_status,
      parent_ids: st.parent_ids,
      preferred_pickup_note: st.preferred_pickup_note || '',
      preferred_drop_note: st.preferred_drop_note || '',
    }));
    setModalOpen(true);
  };

  const handleGeocode = async () => {
    if (!form.residential_address.trim()) return;
    setGeocoding(true);
    try {
      const res = await api.get('/admin/geocode', { params: { address: form.residential_address } });
      if (res.data.found && res.data.result) {
        setForm((f) => ({ ...f, lat: res.data.result.lat, lng: res.data.result.lng, hasCoords: true }));
        showToast('Address geocoded! You can refine the pin on the map.', 'success');
      } else {
        showToast('Geocoding did not find a match. Click on the map to set coordinates.', 'warning');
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
      if (editing) {
        await api.put(`/students/${editing.id}`, {
          admission_number: form.admission_number,
          full_name: form.full_name,
          class_name: form.class_name,
          division: form.division,
          date_of_birth: form.date_of_birth || null,
          residential_address: form.residential_address,
          home_location: form.hasCoords ? { lat: Number(form.lat), lng: Number(form.lng) } : null,
          transportation_status: form.transportation_status,
          parent_ids: form.parent_ids,
          preferred_pickup_note: form.preferred_pickup_note || null,
          preferred_drop_note: form.preferred_drop_note || null,
        });
        showToast('Student updated successfully');
      } else {
        const res = await api.post('/students/unified', {
          admission_number: form.admission_number,
          full_name: form.full_name,
          class_name: form.class_name,
          division: form.division,
          date_of_birth: form.date_of_birth || null,
          residential_address: form.residential_address,
          home_location: form.hasCoords ? { lat: Number(form.lat), lng: Number(form.lng) } : null,
          transportation_status: form.transportation_status,
          preferred_pickup_note: form.preferred_pickup_note || null,
          preferred_drop_note: form.preferred_drop_note || null,
          parent_full_name: form.parent_full_name,
          parent_mobile_number: form.parent_mobile_number,
          parent_email: form.parent_email || null,
          parent_relationship: form.parent_relationship,
          emergency_contact: form.emergency_contact || null,
          confirm_name_mismatch: form.confirm_name_mismatch,
          auto_allocate: form.auto_allocate,
          vehicle_id: form.alloc_vehicle_id || null,
          morning_route_id: form.morning_route_id || null,
          morning_stop_id: form.morning_stop_id || null,
          afternoon_route_id: form.afternoon_route_id || null,
          afternoon_stop_id: form.afternoon_stop_id || null,
        });
        const d = res.data;
        showToast(
          d.parent_action === 'REUSED_EXISTING'
            ? 'Student registered and linked to existing parent account'
            : 'Student registered and parent invitation created',
        );
        if (d.activation_url) {
          setActivationBanner({
            parentName: d.parent.full_name,
            url: d.activation_url,
            warnings: d.allocation_warnings || [],
          });
        } else if (d.allocation_warnings?.length) {
          showToast(d.allocation_warnings.join(' '), 'warning');
        }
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

  const handleDownloadTemplate = async () => {
    try {
      const res = await api.get('/students/bulk-import/template', { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'schoolride_student_import_template.csv';
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleBulkFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBulkBusy(true);
    setBulkResult(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await api.post('/students/bulk-import/preview', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setBulkPreview(res.data);
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setBulkBusy(false);
    }
  };

  const handleConfirmBulk = async () => {
    if (!bulkPreview) return;
    const validRows = bulkPreview.rows
      .filter((r) => r.valid)
      .map((r) => ({
        admission_number: r.admission_number,
        full_name: r.full_name,
        class_name: r.class_name,
        division: r.division,
        residential_address: r.residential_address,
        transportation_status: r.transportation_status,
        parent_full_name: r.parent_full_name,
        parent_mobile_number: r.parent_mobile_number,
        parent_email: r.parent_email || null,
        parent_relationship: r.parent_relationship || 'Parent',
      }));
    if (!validRows.length) {
      showToast('No valid rows to import', 'warning');
      return;
    }
    setBulkBusy(true);
    try {
      const res = await api.post('/students/bulk-import/confirm', { rows: validRows });
      setBulkResult(res.data);
      showToast(`Imported ${res.data.imported_count} students`);
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setBulkBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Students</h1>
          <p className="text-sm text-slate-500">Unified student-parent onboarding, bulk CSV import, and transport status.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => { setBulkPreview(null); setBulkResult(null); setBulkOpen(true); }}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Upload className="h-4 w-4" /> Bulk CSV Import
          </button>
          <button
            onClick={openCreate}
            className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
          >
            <Plus className="h-4 w-4" /> Register Student
          </button>
        </div>
      </div>

      {activationBanner && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="text-sm text-emerald-900">
            <div className="font-semibold flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              Parent Invitation Created for {activationBanner.parentName}
            </div>
            <p className="text-xs mt-1">Share this single-use activation link with the parent so they can set their own password:</p>
            <code className="block mt-1 text-xs bg-white px-2.5 py-1 rounded border border-emerald-200 break-all">
              {activationBanner.url}
            </code>
            {activationBanner.warnings.length > 0 && (
              <p className="text-xs text-amber-800 mt-1">Note: {activationBanner.warnings.join(' ')}</p>
            )}
          </div>
          <div className="flex gap-2 shrink-0">
            <button
              onClick={() => { navigator.clipboard.writeText(activationBanner.url); showToast('Activation link copied'); }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 text-white px-3 py-1.5 text-xs font-medium hover:bg-emerald-800"
            >
              <Copy className="h-3.5 w-3.5" /> Copy Link
            </button>
            <button
              onClick={() => setActivationBanner(null)}
              className="rounded-lg border border-emerald-300 px-3 py-1.5 text-xs font-medium text-emerald-900"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 bg-white p-4 rounded-xl border border-slate-200">
        <div className="relative">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-3" />
          <input
            type="text"
            placeholder="Search name or admission #..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm"
          />
        </div>
        <input
          type="text"
          placeholder="Class (e.g. 5)"
          value={className}
          onChange={(e) => { setClassName(e.target.value); setPage(1); }}
          className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
        />
        <input
          type="text"
          placeholder="Division (e.g. A)"
          value={division}
          onChange={(e) => { setDivision(e.target.value); setPage(1); }}
          className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
        />
        <select
          value={vehicleId}
          onChange={(e) => { setVehicleId(e.target.value); setPage(1); }}
          className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
        >
          <option value="">All Vehicles</option>
          {vehicles.map((v) => (
            <option key={v.id} value={v.id}>{v.registration_number}</option>
          ))}
        </select>
        <select
          value={allocFilter}
          onChange={(e) => { setAllocFilter(e.target.value); setPage(1); }}
          className="px-3 py-2 rounded-lg border border-slate-300 text-sm"
        >
          <option value="">All Allocations</option>
          <option value="ALLOCATED">Allocated</option>
          <option value="UNALLOCATED">Unallocated</option>
        </select>
      </div>

      {loading ? (
        <LoadingSkeleton rows={6} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data?.items.length ? (
        <EmptyState title="No students found" description="Register a student or adjust your search filters." />
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 text-slate-600 text-xs uppercase border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Student</th>
                  <th className="px-4 py-3">Class</th>
                  <th className="px-4 py-3">Parents</th>
                  <th className="px-4 py-3">Allocation</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((st) => (
                  <tr key={st.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{st.full_name}</div>
                      <div className="text-xs text-slate-500">Adm #{st.admission_number}</div>
                    </td>
                    <td className="px-4 py-3">{st.class_name} - {st.division}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {st.parents_summary?.length
                        ? st.parents_summary.map((p) => `${p.full_name} (${p.mobile_number})`).join(', ')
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

      {/* Unified Registration / Edit Modal */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? 'Edit Student' : 'Unified Student & Parent Registration'}
        maxWidth="max-w-3xl"
      >
        <form onSubmit={handleSave} className="space-y-5">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">1. Student Information</h3>
            <div className="grid gap-3 sm:grid-cols-2">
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
            <div className="mt-3">
              <label className="block text-xs font-medium text-slate-700 mb-1">Residential Address *</label>
              <div className="flex gap-2">
                <input required value={form.residential_address} onChange={(e) => setForm({ ...form, residential_address: e.target.value })} className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
                <button type="button" onClick={handleGeocode} disabled={geocoding} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium hover:bg-slate-50">
                  <MapPin className="h-3.5 w-3.5" /> {geocoding ? 'Locating...' : 'Geocode'}
                </button>
              </div>
            </div>
            <div className="mt-3">
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs font-medium text-slate-700">Home Coordinates (Click map to set/adjust)</label>
                {form.hasCoords && <span className="text-xs font-mono text-slate-500">{form.lat}, {form.lng}</span>}
              </div>
              <SchoolMap
                center={[form.lat, form.lng]}
                heightClass="h-44"
                interactivePick
                onPickLocation={(lat, lng) => setForm((f) => ({ ...f, lat, lng, hasCoords: true }))}
                markers={form.hasCoords ? [{ id: 'home', lat: form.lat, lng: form.lng, label: 'Student Home', type: 'student' }] : []}
              />
            </div>
          </div>

          {!editing ? (
            <div className="border-t border-slate-200 pt-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                2. Parent / Guardian Information (Auto-Creates or Reuses Account)
              </h3>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Parent Mobile Number *</label>
                  <input
                    required
                    value={form.parent_mobile_number}
                    onChange={(e) => {
                      const val = e.target.value;
                      setForm({ ...form, parent_mobile_number: val });
                      handleLookupParent(val);
                    }}
                    placeholder="+91 9876543210"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Parent Full Name *</label>
                  <input
                    required
                    value={form.parent_full_name}
                    onChange={(e) => setForm({ ...form, parent_full_name: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Parent Email (Optional)</label>
                  <input
                    type="email"
                    value={form.parent_email}
                    onChange={(e) => setForm({ ...form, parent_email: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Relationship</label>
                  <input
                    value={form.parent_relationship}
                    onChange={(e) => setForm({ ...form, parent_relationship: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              {parentLookup?.found && (
                <div className="mt-2 p-3 rounded-lg bg-blue-50 border border-blue-200 text-xs text-blue-900 space-y-1">
                  <p className="font-semibold">
                    Existing parent found: {parentLookup.full_name} ({parentLookup.linked_children_count} child/children linked).
                  </p>
                  <p>This student will automatically be linked to the existing parent account.</p>
                  {form.parent_full_name.trim() &&
                    parentLookup.full_name &&
                    form.parent_full_name.trim().toLowerCase() !== parentLookup.full_name.trim().toLowerCase() && (
                      <label className="flex items-center gap-2 text-amber-800 font-medium pt-1">
                        <input
                          type="checkbox"
                          checked={form.confirm_name_mismatch}
                          onChange={(e) => setForm({ ...form, confirm_name_mismatch: e.target.checked })}
                        />
                        Confirm linking even though entered name differs from "{parentLookup.full_name}"
                      </label>
                    )}
                </div>
              )}
            </div>
          ) : (
            <div className="border-t border-slate-200 pt-4">
              <label className="block text-xs font-medium text-slate-700 mb-1">Linked Parents / Guardians</label>
              <select
                multiple
                value={form.parent_ids}
                onChange={(e) => setForm({ ...form, parent_ids: Array.from(e.target.selectedOptions, (o) => o.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm h-24"
              >
                {parents.map((p) => (
                  <option key={p.id} value={p.id}>{p.full_name} ({p.mobile_number})</option>
                ))}
              </select>
            </div>
          )}

          <div className="border-t border-slate-200 pt-4 space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">3. Transport Configuration</h3>
            <div className="grid gap-3 sm:grid-cols-2">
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
              {!editing && form.transportation_status === 'REQUIRED' && (
                <label className="flex items-center gap-2 text-xs font-medium text-slate-700 pt-6">
                  <input
                    type="checkbox"
                    checked={form.auto_allocate}
                    onChange={(e) => setForm({ ...form, auto_allocate: e.target.checked })}
                  />
                  Auto-assign vehicle & route stop now
                </label>
              )}
            </div>

            {!editing && form.transportation_status === 'REQUIRED' && form.auto_allocate && (
              <div className="grid gap-3 sm:grid-cols-3 bg-slate-50 p-3 rounded-lg border border-slate-200">
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Vehicle</label>
                  <select
                    value={form.alloc_vehicle_id}
                    onChange={(e) => setForm({ ...form, alloc_vehicle_id: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  >
                    <option value="">Select vehicle...</option>
                    {vehicles.filter((v) => v.operational_status === 'ACTIVE').map((v) => (
                      <option key={v.id} value={v.id}>{v.registration_number} (Cap {v.capacity})</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Morning Route</label>
                  <select
                    value={form.morning_route_id}
                    onChange={(e) => {
                      const rid = e.target.value;
                      setForm({ ...form, morning_route_id: rid, morning_stop_id: '' });
                      loadRouteStops(rid);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  >
                    <option value="">Optional...</option>
                    {routes.filter((r) => r.route_type === 'MORNING_PICKUP').map((r) => (
                      <option key={r.id} value={r.id}>{r.route_name}</option>
                    ))}
                  </select>
                  {form.morning_route_id && (
                    <select
                      value={form.morning_stop_id}
                      onChange={(e) => setForm({ ...form, morning_stop_id: e.target.value })}
                      className="w-full mt-1.5 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    >
                      <option value="">Select morning stop...</option>
                      {(stopsByRoute[form.morning_route_id] || []).map((s) => (
                        <option key={s.id} value={s.id}>{s.sequence_number}. {s.stop_name}</option>
                      ))}
                    </select>
                  )}
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Afternoon Route</label>
                  <select
                    value={form.afternoon_route_id}
                    onChange={(e) => {
                      const rid = e.target.value;
                      setForm({ ...form, afternoon_route_id: rid, afternoon_stop_id: '' });
                      loadRouteStops(rid);
                    }}
                    className="w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  >
                    <option value="">Optional...</option>
                    {routes.filter((r) => r.route_type === 'AFTERNOON_DROP').map((r) => (
                      <option key={r.id} value={r.id}>{r.route_name}</option>
                    ))}
                  </select>
                  {form.afternoon_route_id && (
                    <select
                      value={form.afternoon_stop_id}
                      onChange={(e) => setForm({ ...form, afternoon_stop_id: e.target.value })}
                      className="w-full mt-1.5 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    >
                      <option value="">Select afternoon stop...</option>
                      {(stopsByRoute[form.afternoon_route_id] || []).map((s) => (
                        <option key={s.id} value={s.id}>{s.sequence_number}. {s.stop_name}</option>
                      ))}
                    </select>
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-50">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-800 disabled:opacity-60">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Register Student & Parent'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Bulk CSV Import Modal */}
      <Modal open={bulkOpen} onClose={() => setBulkOpen(false)} title="Bulk Student & Parent CSV Import" maxWidth="max-w-4xl">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-50 p-3 rounded-lg border border-slate-200">
            <p className="text-xs text-slate-600">
              Upload a CSV spreadsheet. Existing parent mobile numbers are automatically reused without creating duplicate accounts.
            </p>
            <button
              type="button"
              onClick={handleDownloadTemplate}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-100"
            >
              <Download className="h-3.5 w-3.5" /> Download Sample CSV
            </button>
          </div>

          <div>
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={handleBulkFileChange}
              disabled={bulkBusy}
              className="block w-full text-sm text-slate-600 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-navy-900 file:text-white hover:file:bg-navy-800"
            />
          </div>

          {bulkPreview && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-3 text-xs font-medium">
                <span className="px-2.5 py-1 rounded bg-slate-100">Total: {bulkPreview.total_rows}</span>
                <span className="px-2.5 py-1 rounded bg-emerald-100 text-emerald-800">Valid: {bulkPreview.valid_count}</span>
                <span className="px-2.5 py-1 rounded bg-rose-100 text-rose-800">Needs Correction: {bulkPreview.invalid_count}</span>
              </div>
              <div className="max-h-64 overflow-auto border border-slate-200 rounded-lg">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-600 uppercase border-b border-slate-200">
                    <tr>
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2">Adm #</th>
                      <th className="px-3 py-2">Student</th>
                      <th className="px-3 py-2">Parent</th>
                      <th className="px-3 py-2">Parent Match</th>
                      <th className="px-3 py-2">Validation</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {bulkPreview.rows.map((r) => (
                      <tr key={r.row_number} className={r.valid ? '' : 'bg-rose-50/50'}>
                        <td className="px-3 py-2">{r.row_number}</td>
                        <td className="px-3 py-2 font-mono">{r.admission_number}</td>
                        <td className="px-3 py-2">{r.full_name} ({r.class_name}-{r.division})</td>
                        <td className="px-3 py-2">{r.parent_full_name} ({r.parent_mobile_number})</td>
                        <td className="px-3 py-2">{r.parent_match_status}</td>
                        <td className="px-3 py-2">
                          {r.valid ? (
                            <span className="text-emerald-700 font-medium">Ready</span>
                          ) : (
                            <span className="text-rose-700 flex items-center gap-1">
                              <AlertTriangle className="h-3 w-3 shrink-0" /> {r.errors.join('; ')}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={handleConfirmBulk}
                  disabled={bulkBusy || bulkPreview.valid_count === 0}
                  className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
                >
                  {bulkBusy ? 'Importing...' : `Confirm Import (${bulkPreview.valid_count} Valid Rows)`}
                </button>
              </div>
            </div>
          )}

          {bulkResult && (
            <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
              Imported <strong>{bulkResult.imported_count}</strong> students · New Parents Invited: <strong>{bulkResult.new_parents_created}</strong> · Existing Parents Reused: <strong>{bulkResult.existing_parents_reused}</strong> · Failed: <strong>{bulkResult.failed_count}</strong>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
};

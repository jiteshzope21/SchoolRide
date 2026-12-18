import React, { useCallback, useEffect, useState } from 'react';
import { Plus, AlertTriangle, FileCheck2 } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { PaginatedResponse, Vehicle } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, StatusBadge } from '../../components/UI';

interface VehicleDoc {
  id: string;
  vehicle_id: string;
  vehicle_registration?: string;
  doc_type: string;
  document_number: string;
  expiry_date: string;
  days_remaining: number;
  status: 'VALID' | 'EXPIRING_SOON' | 'EXPIRED';
  notes?: string;
}

interface ComplianceAlerts {
  expiring_vehicle_documents: VehicleDoc[];
  expiring_driver_licenses: Array<{
    driver_id: string;
    full_name: string;
    license_number: string;
    expiry_date: string;
    days_remaining: number;
    status: string;
  }>;
}

export const MaintenancePage: React.FC = () => {
  const { showToast } = useToast();
  const [docs, setDocs] = useState<VehicleDoc[]>([]);
  const [alerts, setAlerts] = useState<ComplianceAlerts | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    vehicle_id: '',
    doc_type: 'INSURANCE',
    document_number: '',
    expiry_date: '',
    notes: '',
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [docRes, alertRes, vehRes] = await Promise.all([
        api.get<VehicleDoc[]>('/vehicles/documents/all'),
        api.get<ComplianceAlerts>('/vehicles/compliance/alerts'),
        api.get<PaginatedResponse<Vehicle>>('/vehicles', { params: { page: 1, page_size: 100 } }),
      ]);
      setDocs(docRes.data);
      setAlerts(alertRes.data);
      setVehicles(vehRes.data.items);
      if (vehRes.data.items.length > 0) {
        setForm((f) => (f.vehicle_id ? f : { ...f, vehicle_id: vehRes.data.items[0].id }));
      }
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetVehicleId = form.vehicle_id || vehicles[0]?.id;
    if (!targetVehicleId) return;
    setSaving(true);
    try {
      await api.post(`/vehicles/${targetVehicleId}/documents`, {
        doc_type: form.doc_type,
        document_number: form.document_number,
        expiry_date: form.expiry_date,
        notes: form.notes || null,
      });
      showToast('Vehicle compliance document recorded');
      setModalOpen(false);
      setForm((f) => ({ ...f, document_number: '', expiry_date: '', notes: '' }));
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
          <h1 className="text-2xl font-bold text-slate-900">Vehicle Compliance &amp; Document Alerts</h1>
          <p className="text-sm text-slate-500">Track vehicle registration, insurance, fitness, permit, PUC, and driver license expiries.</p>
        </div>
        <button
          onClick={() => setModalOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
        >
          <Plus className="h-4 w-4" /> Add Vehicle Document
        </button>
      </div>

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : (
        <>
          {alerts && (alerts.expiring_vehicle_documents.length > 0 || alerts.expiring_driver_licenses.length > 0) && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 space-y-2">
              <div className="flex items-center gap-2 text-sm font-bold text-amber-900">
                <AlertTriangle className="h-4 w-4 text-amber-600" />
                Compliance Expiry Alerts (Expired or Within 30 Days)
              </div>
              <div className="grid gap-2 sm:grid-cols-2 text-xs text-amber-900">
                {alerts.expiring_vehicle_documents.map((d) => (
                  <div key={d.id} className="bg-white/80 rounded-lg px-3 py-2 border border-amber-200 flex justify-between">
                    <span>
                      <strong>{d.vehicle_registration}</strong> · {d.doc_type} (#{d.document_number})
                    </span>
                    <span className="font-semibold">
                      {d.days_remaining < 0 ? `Expired ${Math.abs(d.days_remaining)}d ago` : `${d.days_remaining}d left`}
                    </span>
                  </div>
                ))}
                {alerts.expiring_driver_licenses.map((l) => (
                  <div key={l.driver_id} className="bg-white/80 rounded-lg px-3 py-2 border border-amber-200 flex justify-between">
                    <span>
                      <strong>Driver: {l.full_name}</strong> · License #{l.license_number}
                    </span>
                    <span className="font-semibold">
                      {l.days_remaining < 0 ? `Expired ${Math.abs(l.days_remaining)}d ago` : `${l.days_remaining}d left`}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {docs.length === 0 ? (
            <EmptyState
              title="No vehicle documents recorded"
              description="Add registration, insurance, fitness, permit, or PUC expiry records to enable automated alerts."
            />
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-slate-50 text-slate-600 text-xs uppercase border-b border-slate-200">
                    <tr>
                      <th className="px-4 py-3">Vehicle</th>
                      <th className="px-4 py-3">Document Type</th>
                      <th className="px-4 py-3">Document #</th>
                      <th className="px-4 py-3">Expiry Date</th>
                      <th className="px-4 py-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {docs.map((d) => (
                      <tr key={d.id} className="hover:bg-slate-50">
                        <td className="px-4 py-3 font-semibold text-slate-900">{d.vehicle_registration || d.vehicle_id}</td>
                        <td className="px-4 py-3 flex items-center gap-1.5">
                          <FileCheck2 className="h-4 w-4 text-slate-400" /> {d.doc_type}
                        </td>
                        <td className="px-4 py-3 font-mono text-xs">{d.document_number}</td>
                        <td className="px-4 py-3 text-xs">{d.expiry_date} ({d.days_remaining}d)</td>
                        <td className="px-4 py-3"><StatusBadge status={d.status} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="Add Vehicle Compliance Document">
        <form onSubmit={handleAdd} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Vehicle *</label>
            <select
              required
              value={form.vehicle_id}
              onChange={(e) => setForm({ ...form, vehicle_id: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {vehicles.map((v) => (
                <option key={v.id} value={v.id}>{v.registration_number}</option>
              ))}
            </select>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Document Type *</label>
              <select
                value={form.doc_type}
                onChange={(e) => setForm({ ...form, doc_type: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="REGISTRATION">REGISTRATION</option>
                <option value="INSURANCE">INSURANCE</option>
                <option value="FITNESS">FITNESS</option>
                <option value="PERMIT">PERMIT</option>
                <option value="PUC">PUC</option>
                <option value="OTHER">OTHER</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Expiry Date *</label>
              <input
                type="date"
                required
                value={form.expiry_date}
                onChange={(e) => setForm({ ...form, expiry_date: e.target.value })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Document Number *</label>
            <input
              required
              value={form.document_number}
              onChange={(e) => setForm({ ...form, document_number: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Notes</label>
            <input
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setModalOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Saving...' : 'Save Document'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

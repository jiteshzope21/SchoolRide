import React, { useCallback, useEffect, useState } from 'react';
import { AlertOctagon, CheckCircle2, MapPin, ShieldAlert } from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useToast } from '../../contexts/ToastContext';
import { useAuth } from '../../contexts/AuthContext';
import { useTrackingSocket } from '../../hooks/useTrackingSocket';
import { PaginatedResponse } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, Pagination, StatusBadge } from '../../components/UI';
import { SchoolMap } from '../../components/maps/SchoolMap';

interface EmergencyItem {
  id: string;
  source_role: string;
  reported_by_name: string;
  vehicle_registration?: string;
  student_name?: string;
  category: string;
  severity: string;
  status: string;
  description?: string;
  last_known_location?: { latitude: number; longitude: number; recorded_at?: string };
  assigned_admin_id?: string;
  assigned_admin_name?: string;
  escalated?: boolean;
  resolution_notes?: string;
  notes_history: Array<{ author_name: string; note: string; timestamp: string }>;
  created_at: string;
}

interface ResponderItem {
  id: string;
  full_name: string;
  email?: string;
}

export const EmergenciesPage: React.FC = () => {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [data, setData] = useState<PaginatedResponse<EmergencyItem> | null>(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [responders, setResponders] = useState<ResponderItem[]>([]);
  const [selected, setSelected] = useState<EmergencyItem | null>(null);
  const [note, setNote] = useState('');
  const [resolutionNotes, setResolutionNotes] = useState('');
  const [nextStatus, setNextStatus] = useState('');
  const [assignedAdminId, setAssignedAdminId] = useState('');
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, respRes] = await Promise.all([
        api.get<PaginatedResponse<EmergencyItem>>('/emergencies', {
          params: { page, page_size: 15, status: statusFilter || undefined },
        }),
        api.get<ResponderItem[]>('/emergencies/responders/list'),
      ]);
      setData(res.data);
      setResponders(respRes.data);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [page, statusFilter]);

  useEffect(() => {
    loadData();
    const timer = window.setInterval(loadData, 15000);
    return () => window.clearInterval(timer);
  }, [loadData]);

  useTrackingSocket(Boolean(user), (msg) => {
    if (msg.type === 'EMERGENCY_UPDATE') {
      loadData();
    }
  });

  const handleQuickAcknowledge = async (item: EmergencyItem) => {
    try {
      await api.put(`/emergencies/${item.id}`, { status: 'ACKNOWLEDGED' });
      showToast('Incident acknowledged');
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setSaving(true);
    try {
      await api.put(`/emergencies/${selected.id}`, {
        status: nextStatus || undefined,
        assigned_admin_id: assignedAdminId || null,
        investigation_note: note || undefined,
        resolution_notes: resolutionNotes || undefined,
      });
      showToast('Incident updated');
      setSelected(null);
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
          <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
            <ShieldAlert className="h-6 w-6 text-red-600" /> Emergency &amp; SOS Management
          </h1>
          <p className="text-sm text-slate-500">Monitor driver SOS alerts and parent concerns with audit trails.</p>
        </div>
        <select
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
        >
          <option value="">All Statuses</option>
          <option value="OPEN">OPEN</option>
          <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
          <option value="INVESTIGATING">INVESTIGATING</option>
          <option value="RESOLVED">RESOLVED</option>
          <option value="CLOSED">CLOSED</option>
        </select>
      </div>

      <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-900">
        <strong>Safety Notice:</strong> SchoolRide is a monitoring platform, not an emergency dispatch service. Always contact local emergency services directly if immediate physical assistance is required.
      </div>

      {loading ? (
        <LoadingSkeleton />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No emergency incidents" description="Driver SOS alerts and parent concerns will appear here." />
      ) : (
        <div className="space-y-3">
          {data.items.map((item) => (
            <div key={item.id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <AlertOctagon className={`h-4 w-4 ${item.status === 'OPEN' ? 'text-red-600' : 'text-slate-500'}`} />
                  <span className="font-bold text-slate-900">{item.category}</span>
                  <StatusBadge status={item.severity} />
                  <StatusBadge status={item.status} />
                </div>
                <div className="text-xs text-slate-600">
                  Reported by <strong>{item.reported_by_name}</strong> ({item.source_role})
                  {item.vehicle_registration ? ` • Vehicle: ${item.vehicle_registration}` : ''}
                  {item.student_name ? ` • Student: ${item.student_name}` : ''}
                </div>
                {item.description && <p className="text-sm text-slate-700 mt-1">{item.description}</p>}
                {item.last_known_location && (
                  <div className="text-xs font-mono text-slate-500 flex items-center gap-1 mt-1">
                    <MapPin className="h-3.5 w-3.5 text-red-500" />
                    Last GPS: {item.last_known_location.latitude.toFixed(5)}, {item.last_known_location.longitude.toFixed(5)}
                  </div>
                )}
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {item.status === 'OPEN' && (
                  <button
                    onClick={() => handleQuickAcknowledge(item)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-xs font-semibold text-white hover:bg-amber-700"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" /> Acknowledge
                  </button>
                )}
                <button
                  onClick={() => {
                    setSelected(item);
                    setNextStatus(item.status);
                    setAssignedAdminId(item.assigned_admin_id || '');
                    setNote('');
                    setResolutionNotes(item.resolution_notes || '');
                  }}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold hover:bg-slate-50"
                >
                  Manage
                </button>
              </div>
            </div>
          ))}
          <Pagination page={data.page} totalPages={data.total_pages} total={data.total} onPageChange={setPage} />
        </div>
      )}

      <Modal open={Boolean(selected)} onClose={() => setSelected(null)} title={`Manage Incident — ${selected?.category}`} maxWidth="max-w-2xl">
        <form onSubmit={handleUpdate} className="space-y-4">
          {selected?.last_known_location && (
            <div>
              <div className="text-xs font-medium text-slate-700 mb-1">Last Known GPS Location</div>
              <SchoolMap
                center={[selected.last_known_location.latitude, selected.last_known_location.longitude]}
                heightClass="h-44"
                markers={[
                  {
                    id: 'sos',
                    lat: selected.last_known_location.latitude,
                    lng: selected.last_known_location.longitude,
                    label: `${selected.vehicle_registration || 'Incident'} (${selected.category})`,
                    type: 'bus_deviation',
                  },
                ]}
              />
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Status</label>
              <select aria-label="Incident Status" value={nextStatus} onChange={(e) => setNextStatus(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="OPEN">OPEN (Reported)</option>
                <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
                <option value="INVESTIGATING">INVESTIGATING</option>
                <option value="RESOLVED">RESOLVED</option>
                <option value="CLOSED">CLOSED</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Assign Responder</label>
              <select value={assignedAdminId} onChange={(e) => setAssignedAdminId(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
                <option value="">Unassigned</option>
                {responders.map((r) => (
                  <option key={r.id} value={r.id}>{r.full_name}</option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Add Investigation Note</label>
            <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Resolution Notes</label>
            <textarea rows={2} value={resolutionNotes} onChange={(e) => setResolutionNotes(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" />
          </div>
          {selected && selected.notes_history.length > 0 && (
            <div className="rounded-lg bg-slate-50 p-3 text-xs space-y-1.5">
              <div className="font-semibold text-slate-700">Investigation Log</div>
              {selected.notes_history.map((n, i) => (
                <div key={i} className="text-slate-600">
                  <strong>{n.author_name}:</strong> {n.note}
                </div>
              ))}
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
            <button type="button" onClick={() => setSelected(null)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={saving} className="rounded-lg bg-navy-900 px-4 py-2 text-sm font-semibold text-white">
              {saving ? 'Saving...' : 'Update Incident'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

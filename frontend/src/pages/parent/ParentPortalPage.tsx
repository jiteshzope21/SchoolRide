import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Bus,
  Phone,
  LogOut,
  MapPin,
  GraduationCap,
  Clock,
  AlertTriangle,
  ShieldAlert,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { useTrackingSocket } from '../../hooks/useTrackingSocket';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, StatusBadge } from '../../components/UI';
import { MapMarkerItem, SchoolMap } from '../../components/maps/SchoolMap';
import { NotificationBell } from '../../components/NotificationBell';
import { TripETA } from '../../types';

interface ChildTransport {
  allocation_id: string;
  allocation_status: string;
  vehicle: { id: string; registration_number: string; vehicle_type: string } | null;
  driver: { full_name: string; mobile_number: string | null } | null;
  school_location: { lat: number; lng: number; name?: string };
  morning_route: { id: string; route_name: string; polyline_coordinates: [number, number][]; is_approximate_route: boolean } | null;
  morning_stop: { id: string; stop_name: string; address: string; lat: number; lng: number } | null;
  afternoon_route: { id: string; route_name: string; polyline_coordinates: [number, number][]; is_approximate_route: boolean } | null;
  afternoon_stop: { id: string; stop_name: string; address: string; lat: number; lng: number } | null;
  active_trip?: {
    id: string;
    trip_type: string;
    status: string;
    deviation_status: string;
    next_stop?: { id: string; stop_name: string; sequence_number: number } | null;
  } | null;
  live_location?: {
    latitude: number;
    longitude: number;
    speed: number;
    recorded_at: string;
    is_stale: boolean;
  } | null;
  eta?: TripETA | null;
  attendance?: {
    status: string;
    boarded_at?: string;
    dropped_off_at?: string;
    stop_name?: string;
  } | null;
}

interface ChildItem {
  student_id: string;
  admission_number: string;
  full_name: string;
  class_name: string;
  division: string;
  transportation_status: string;
  transport: ChildTransport | null;
}

interface ParentDashboardData {
  parent: { id: string; full_name: string; mobile_number: string; email?: string; verified: boolean };
  school_transport_contact: string | null;
  children: ChildItem[];
}

interface ConcernItem {
  id: string;
  category: string;
  status: string;
  description?: string;
  student_name?: string;
  created_at: string;
}

export const ParentPortalPage: React.FC = () => {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [data, setData] = useState<ParentDashboardData | null>(null);
  const [concerns, setConcerns] = useState<ConcernItem[]>([]);
  const [selectedChildId, setSelectedChildId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notifTick, setNotifTick] = useState(0);

  const [concernOpen, setConcernOpen] = useState(false);
  const [concernCategory, setConcernCategory] = useState('DELAY_CONCERN');
  const [concernDesc, setConcernDesc] = useState('');
  const [submittingConcern, setSubmittingConcern] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, emRes] = await Promise.all([
        api.get<ParentDashboardData>('/parent/dashboard'),
        api.get<{ items: ConcernItem[] }>('/emergencies', { params: { page: 1, page_size: 10 } }),
      ]);
      setData(res.data);
      setConcerns(emRes.data.items);
      if (res.data.children.length > 0) {
        setSelectedChildId((prev) =>
          res.data.children.some((c) => c.student_id === prev) ? prev : res.data.children[0].student_id
        );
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

  const wsStatus = useTrackingSocket(Boolean(user), (msg) => {
    if (msg.type === 'NOTIFICATION_CREATED') {
      setNotifTick((t) => t + 1);
      loadData();
      return;
    }
    if (msg.type === 'EMERGENCY_UPDATE') {
      loadData();
      return;
    }
    if (msg.type === 'VEHICLE_LOCATION_UPDATE' && typeof msg.vehicle_id === 'string') {
      const loc = msg.location as ChildTransport['live_location'];
      const eta = msg.eta as TripETA | undefined;
      setData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          children: prev.children.map((c) => {
            if (!c.transport || c.transport.vehicle?.id !== msg.vehicle_id) return c;
            return {
              ...c,
              transport: {
                ...c.transport,
                live_location: loc,
                eta: eta || c.transport.eta,
              },
            };
          }),
        };
      });
    }
  });

  const handleSubmitConcern = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChildId) return;
    setSubmittingConcern(true);
    try {
      await api.post('/emergencies/concern', {
        student_id: selectedChildId,
        category: concernCategory,
        severity: 'HIGH',
        description: concernDesc,
        idempotency_key: `concern:${selectedChildId}:${Date.now()}`,
      });
      showToast('Emergency concern submitted to school administration');
      setConcernOpen(false);
      setConcernDesc('');
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSubmittingConcern(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/', { replace: true });
  };

  if (loading) return <div className="p-6 max-w-2xl mx-auto"><LoadingSkeleton rows={5} /></div>;
  if (error || !data) return <div className="p-6 max-w-2xl mx-auto"><ErrorState message={error || 'Failed to load parent portal'} onRetry={loadData} /></div>;

  const activeChild = data.children.find((c) => c.student_id === selectedChildId) || data.children[0];
  const t = activeChild?.transport;
  const isTripActive = t?.active_trip && ['IN_PROGRESS', 'PAUSED'].includes(t.active_trip.status);

  const markers: MapMarkerItem[] = [];
  if (t?.school_location) {
    markers.push({
      id: 'school',
      lat: t.school_location.lat,
      lng: t.school_location.lng,
      label: t.school_location.name || 'School',
      type: 'school',
    });
  }
  if (t?.morning_stop) {
    markers.push({
      id: 'm-stop',
      lat: t.morning_stop.lat,
      lng: t.morning_stop.lng,
      label: `Morning Pickup: ${t.morning_stop.stop_name}`,
      sublabel: t.morning_stop.address,
      type: 'stop',
    });
  }
  if (t?.afternoon_stop && t.afternoon_stop.id !== t.morning_stop?.id) {
    markers.push({
      id: 'a-stop',
      lat: t.afternoon_stop.lat,
      lng: t.afternoon_stop.lng,
      label: `Afternoon Drop: ${t.afternoon_stop.stop_name}`,
      sublabel: t.afternoon_stop.address,
      type: 'stop',
    });
  }
  if (t?.live_location) {
    markers.push({
      id: 'live-bus',
      lat: t.live_location.latitude,
      lng: t.live_location.longitude,
      label: `Bus ${t.vehicle?.registration_number || ''}`,
      sublabel: `${t.live_location.speed.toFixed(1)} km/h • ${t.live_location.is_stale ? 'Stale GPS' : 'Live'}`,
      type: t.live_location.is_stale ? 'bus_stale' : t.live_location.speed >= 5 ? 'bus_moving' : 'bus_stationary',
    });
  }

  return (
    <div className="min-h-screen bg-slate-50 pb-12">
      <header className="bg-white border-b border-slate-200 px-5 py-4 sticky top-0 z-30">
        <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-600 text-white">
              <Bus className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-900">SchoolRide Parent</div>
              <div className="text-xs text-slate-500">Welcome, {data.parent.full_name}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`hidden sm:inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold border ${
                wsStatus === 'connected' ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-slate-100 text-slate-600 border-slate-200'
              }`}
            >
              {wsStatus === 'connected' ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {wsStatus}
            </span>
            <NotificationBell externalTick={notifTick} />
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              <LogOut className="h-3.5 w-3.5" /> Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-3xl mx-auto p-4 sm:p-6 space-y-5">
        {data.children.length === 0 ? (
          <EmptyState
            title="No children linked to your account"
            description="Please contact your school administrator to link your child's student record."
          />
        ) : (
          <>
            {data.children.length > 1 && (
              <div className="flex gap-2 overflow-x-auto pb-1">
                {data.children.map((c) => (
                  <button
                    key={c.student_id}
                    onClick={() => setSelectedChildId(c.student_id)}
                    className={`flex items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-semibold whitespace-nowrap ${
                      activeChild?.student_id === c.student_id
                        ? 'border-blue-600 bg-blue-600 text-white'
                        : 'border-slate-200 bg-white text-slate-700'
                    }`}
                  >
                    <GraduationCap className="h-4 w-4" />
                    {c.full_name}
                  </button>
                ))}
              </div>
            )}

            {activeChild && (
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h1 className="text-xl font-bold text-slate-900">{activeChild.full_name}</h1>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Class {activeChild.class_name}-{activeChild.division} &bull; Admission #{activeChild.admission_number}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {t?.attendance && <StatusBadge status={t.attendance.status} />}
                    <StatusBadge status={t?.active_trip ? t.active_trip.status : t ? 'SCHEDULED' : 'UNALLOCATED'} />
                  </div>
                </div>

                {!t ? (
                  <EmptyState
                    title="No Transport Allocation Yet"
                    description="Your child does not have an assigned school bus or route yet. Contact the school transport office for assistance."
                  />
                ) : (
                  <>
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-1">
                        <div className="text-xs font-semibold uppercase text-slate-400">Assigned Vehicle</div>
                        <div className="text-base font-bold text-slate-900">{t.vehicle?.registration_number || '—'}</div>
                        <div className="text-xs text-slate-500">{t.vehicle?.vehicle_type}</div>
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-1">
                        <div className="text-xs font-semibold uppercase text-slate-400">Driver</div>
                        <div className="text-base font-bold text-slate-900">{t.driver?.full_name || 'Unassigned'}</div>
                        {t.driver?.mobile_number && (
                          <a href={`tel:${t.driver.mobile_number}`} className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:underline">
                            <Phone className="h-3 w-3" /> {t.driver.mobile_number}
                          </a>
                        )}
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-1">
                        <div className="text-xs font-semibold uppercase text-slate-400 flex items-center gap-1">
                          <Clock className="h-3 w-3" /> Live ETA
                        </div>
                        {isTripActive && t.eta && t.eta.eta_mode !== 'UNAVAILABLE' ? (
                          <>
                            <div className="text-base font-bold text-blue-700">
                              {t.eta.next_stop_eta_seconds !== undefined && t.eta.next_stop_eta_seconds !== null
                                ? `${Math.ceil(t.eta.next_stop_eta_seconds / 60)} min`
                                : '—'}
                            </div>
                            <div className="text-[11px] text-slate-500">
                              Next: {t.active_trip?.next_stop?.stop_name || t.eta.next_stop_name || 'Destination'}
                            </div>
                          </>
                        ) : (
                          <div className="text-xs text-slate-500 mt-1">
                            {t.active_trip?.status === 'COMPLETED' ? 'Trip completed' : 'Trip not active'}
                          </div>
                        )}
                      </div>
                    </div>

                    {isTripActive && t.live_location?.is_stale && (
                      <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                        <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                        <span>GPS signal is currently stale (last update: {new Date(t.live_location.recorded_at).toLocaleTimeString()}).</span>
                      </div>
                    )}

                    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                      <div className="flex items-center justify-between">
                        <h2 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                          <MapPin className="h-4 w-4 text-blue-600" /> Live Bus Map &amp; Assigned Stops
                        </h2>
                        {isTripActive && (
                          <span className="text-xs font-medium text-slate-500">
                            {t.live_location
                              ? t.live_location.is_stale
                                ? 'GPS Stale'
                                : `Live • ${t.live_location.speed.toFixed(0)} km/h`
                              : 'Waiting for GPS'}
                          </span>
                        )}
                      </div>

                      <div className="grid gap-3 sm:grid-cols-2 text-xs">
                        <div className="rounded-xl bg-slate-50 p-3 border border-slate-100">
                          <div className="font-semibold text-slate-700">Morning Pickup</div>
                          <div className="text-slate-900 font-medium mt-1">{t.morning_route?.route_name || '—'}</div>
                          <div className="text-slate-500">{t.morning_stop?.stop_name || 'No stop assigned'}</div>
                        </div>
                        <div className="rounded-xl bg-slate-50 p-3 border border-slate-100">
                          <div className="font-semibold text-slate-700">Afternoon Drop-off</div>
                          <div className="text-slate-900 font-medium mt-1">{t.afternoon_route?.route_name || '—'}</div>
                          <div className="text-slate-500">{t.afternoon_stop?.stop_name || 'No stop assigned'}</div>
                        </div>
                      </div>

                      <SchoolMap
                        markers={markers}
                        polyline={t.morning_route?.polyline_coordinates || t.afternoon_route?.polyline_coordinates || []}
                        isApproximateRoute={t.morning_route?.is_approximate_route ?? true}
                        heightClass="h-72"
                      />
                    </div>
                  </>
                )}

                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                      <ShieldAlert className="h-4 w-4 text-red-600" /> Safety &amp; Emergency Support
                    </h2>
                    <button
                      onClick={() => setConcernOpen(true)}
                      className="rounded-lg bg-red-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-700"
                    >
                      Report Concern
                    </button>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    SchoolRide is a monitoring platform, not an emergency service. Call local emergency services directly if immediate physical assistance is required.
                  </p>
                  {concerns.length > 0 && (
                    <div className="divide-y divide-slate-100 text-xs pt-2">
                      {concerns.map((c) => (
                        <div key={c.id} className="py-2 flex items-center justify-between">
                          <div>
                            <span className="font-semibold text-slate-900">{c.category}</span>
                            {c.description && <span className="text-slate-500"> — {c.description}</span>}
                          </div>
                          <StatusBadge status={c.status} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}

        {data.school_transport_contact && (
          <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-600 flex items-center justify-between">
            <span>School Transport Desk</span>
            <a href={`tel:${data.school_transport_contact}`} className="font-semibold text-blue-600 inline-flex items-center gap-1">
              <Phone className="h-3.5 w-3.5" /> {data.school_transport_contact}
            </a>
          </div>
        )}
      </main>

      <Modal open={concernOpen} onClose={() => setConcernOpen(false)} title="Submit Emergency / Safety Concern">
        <form onSubmit={handleSubmitConcern} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Category</label>
            <select value={concernCategory} onChange={(e) => setConcernCategory(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="DELAY_CONCERN">DELAY_CONCERN</option>
              <option value="SECURITY">SECURITY</option>
              <option value="MEDICAL">MEDICAL</option>
              <option value="OTHER">OTHER</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Description *</label>
            <textarea required minLength={3} rows={3} value={concernDesc} onChange={(e) => setConcernDesc(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" placeholder="Describe your concern..." />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setConcernOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={submittingConcern} className="rounded-lg bg-red-600 px-4 py-2 text-sm font-semibold text-white">
              {submittingConcern ? 'Submitting...' : 'Submit Concern'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

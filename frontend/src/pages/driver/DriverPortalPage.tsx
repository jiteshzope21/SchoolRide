import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Bus,
  Users,
  Route as RouteIcon,
  User,
  LogOut,
  LayoutDashboard,
  Play,
  Pause,
  CheckCircle2,
  Navigation,
  Wifi,
  WifiOff,
  AlertTriangle,
  ShieldAlert,
  ClipboardCheck,
  UserCheck,
} from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { useTrackingSocket } from '../../hooks/useTrackingSocket';
import { PaginatedResponse, RouteItem, Trip, TripAttendance } from '../../types';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, StatusBadge } from '../../components/UI';
import { MapMarkerItem, SchoolMap } from '../../components/maps/SchoolMap';
import { NotificationBell } from '../../components/NotificationBell';

interface DriverDashboardData {
  driver: {
    id: string;
    full_name: string;
    mobile_number: string;
    emergency_contact: string;
    license_number: string;
    license_expiry: string;
    availability_status: string;
  };
  assigned_vehicle: {
    id: string;
    registration_number: string;
    vehicle_type: string;
    capacity: number;
    gps_tracking_source: string;
    operational_status: string;
  } | null;
  assigned_student_count: number;
  assigned_routes: RouteItem[];
}

type DriverTab = 'dashboard' | 'attendance' | 'route' | 'vehicle' | 'profile';
const GPS_BUFFER_KEY = 'schoolride_driver_gps_buffer';
const MOVING_INTERVAL_MS = 7000;
const STATIONARY_INTERVAL_MS = 25000;

export const DriverPortalPage: React.FC = () => {
  const { logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [tab, setTab] = useState<DriverTab>('dashboard');
  const [data, setData] = useState<DriverDashboardData | null>(null);
  const [trips, setTrips] = useState<Trip[]>([]);
  const [activeTrip, setActiveTrip] = useState<Trip | null>(null);
  const [attendance, setAttendance] = useState<TripAttendance[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [gpsEnabled, setGpsEnabled] = useState(false);
  const [gpsStatus, setGpsStatus] = useState<'IDLE' | 'TRACKING' | 'PERMISSION_DENIED' | 'ERROR' | 'OFFLINE_BUFFERED'>('IDLE');
  const [lastSentAt, setLastSentAt] = useState<string | null>(null);
  const [bufferedCount, setBufferedCount] = useState<number>(0);
  const lastPushRef = useRef<number>(0);
  const [sosOpen, setSosOpen] = useState(false);
  const [sosCategory, setSosCategory] = useState('BREAKDOWN');
  const [sosDesc, setSosDesc] = useState('');
  const [sosStatus, setSosStatus] = useState<string | null>(null);
  const [submittingSos, setSubmittingSos] = useState(false);
  const [myEmergencies, setMyEmergencies] = useState<Array<{ id: string; category: string; status: string; resolution_notes?: string; created_at: string }>>([]);
  const [studentPickups, setStudentPickups] = useState<Record<string, Array<{ id: string; full_name: string; relationship: string; contact_number: string }>>>({});
  const [checklistOpen, setChecklistOpen] = useState(false);
  const [checklist, setChecklist] = useState({
    brakes_ok: true,
    lights_ok: true,
    tires_ok: true,
    first_aid_kit_ok: true,
    fire_extinguisher_ok: true,
    gps_device_ok: true,
    notes: '',
  });
  const [savingChecklist, setSavingChecklist] = useState(false);

  const loadTripsAndAttendance = useCallback(async () => {
    const tRes = await api.get<PaginatedResponse<Trip>>('/trips', { params: { page: 1, page_size: 20 } });
    setTrips(tRes.data.items);
    const current =
      tRes.data.items.find((t) => t.status === 'IN_PROGRESS' || t.status === 'PAUSED') ||
      tRes.data.items.find((t) => t.status === 'READY' || t.status === 'SCHEDULED') ||
      null;
    setActiveTrip(current);
    if (current) {
      const aRes = await api.get<TripAttendance[]>(`/attendance/trips/${current.id}`);
      setAttendance(aRes.data);
    } else {
      setAttendance([]);
    }
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dRes, emRes, stRes] = await Promise.all([
        api.get<DriverDashboardData>('/driver/dashboard'),
        api.get<PaginatedResponse<{ id: string; category: string; status: string; resolution_notes?: string; created_at: string }>>('/emergencies'),
        api.get<{ items: Array<{ student_id: string; authorized_pickups?: Array<{ id: string; full_name: string; relationship: string; contact_number: string }> }> }>('/driver/my-students'),
        loadTripsAndAttendance(),
      ]);
      setData(dRes.data);
      setMyEmergencies(emRes.data.items || []);
      const pkMap: Record<string, Array<{ id: string; full_name: string; relationship: string; contact_number: string }>> = {};
      (stRes.data.items || []).forEach((s) => {
        if (s.authorized_pickups?.length) pkMap[s.student_id] = s.authorized_pickups;
      });
      setStudentPickups(pkMap);
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [loadTripsAndAttendance]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const flushBufferedGPS = useCallback(async () => {
    const raw = localStorage.getItem(GPS_BUFFER_KEY);
    if (!raw) return;
    try {
      const queue: Array<Record<string, unknown>> = JSON.parse(raw);
      if (queue.length === 0) return;
      const remaining: Array<Record<string, unknown>> = [];
      for (const item of queue) {
        try {
          await api.post('/gps/ingest', item);
        } catch (err: unknown) {
          const status = (err as { response?: { status?: number } })?.response?.status;
          // Discard permanently rejected points (stale, duplicate, invalid); only retry network/5xx
          if (!status || status >= 500) {
            remaining.push(item);
          }
        }
      }
      localStorage.setItem(GPS_BUFFER_KEY, JSON.stringify(remaining));
      setBufferedCount(remaining.length);
    } catch {
      localStorage.removeItem(GPS_BUFFER_KEY);
    }
  }, []);

  useEffect(() => {
    if (!gpsEnabled || !activeTrip || activeTrip.status !== 'IN_PROGRESS' || !data?.assigned_vehicle) {
      if (!gpsEnabled) setGpsStatus('IDLE');
      return;
    }

    if (!('geolocation' in navigator)) {
      setGpsStatus('ERROR');
      return;
    }

    setGpsStatus('TRACKING');
    const watchId = navigator.geolocation.watchPosition(
      async (pos) => {
        const speedKmh = pos.coords.speed !== null && pos.coords.speed >= 0 ? pos.coords.speed * 3.6 : 0;
        const minInterval = speedKmh >= 5 ? MOVING_INTERVAL_MS : STATIONARY_INTERVAL_MS;
        const nowMs = Date.now();
        if (nowMs - lastPushRef.current < minInterval) return;
        lastPushRef.current = nowMs;

        const payload = {
          vehicle_id: data.assigned_vehicle!.id,
          trip_id: activeTrip.id,
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          speed: Number(speedKmh.toFixed(1)),
          heading: pos.coords.heading !== null && !Number.isNaN(pos.coords.heading) ? pos.coords.heading : null,
          accuracy: pos.coords.accuracy,
          recorded_at: new Date(pos.timestamp || nowMs).toISOString(),
          source_type: 'DRIVER_MOBILE',
        };

        try {
          await flushBufferedGPS();
          await api.post('/gps/ingest', payload);
          setGpsStatus('TRACKING');
          setLastSentAt(new Date().toLocaleTimeString());
        } catch {
          const existing: Array<Record<string, unknown>> = JSON.parse(localStorage.getItem(GPS_BUFFER_KEY) || '[]');
          existing.push(payload);
          const trimmed = existing.slice(-30);
          localStorage.setItem(GPS_BUFFER_KEY, JSON.stringify(trimmed));
          setBufferedCount(trimmed.length);
          setGpsStatus('OFFLINE_BUFFERED');
        }
      },
      (err) => {
        if (err.code === err.PERMISSION_DENIED) setGpsStatus('PERMISSION_DENIED');
        else setGpsStatus('ERROR');
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 }
    );

    return () => {
      navigator.geolocation.clearWatch(watchId);
    };
  }, [gpsEnabled, activeTrip, data?.assigned_vehicle, flushBufferedGPS]);

  const handleTripAction = async (tripId: string, action: 'start' | 'pause' | 'resume' | 'complete') => {
    try {
      await api.post(`/trips/${tripId}/${action}`);
      if (action === 'start' || action === 'resume') setGpsEnabled(true);
      if (action === 'complete') setGpsEnabled(false);
      showToast(`Trip ${action}ed`);
      await loadTripsAndAttendance();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleAttendance = async (
    studentId: string,
    endpoint: 'board' | 'drop-off' | 'absent' | 'exception',
    stopId?: string
  ) => {
    if (!activeTrip) return;
    let note: string | undefined;
    if (endpoint === 'exception') {
      const reason = prompt('Enter exception reason:');
      if (!reason) return;
      note = reason;
    }
    try {
      await api.post(`/attendance/${endpoint}`, {
        trip_id: activeTrip.id,
        student_id: studentId,
        stop_id: stopId || null,
        note: note || null,
        idempotency_key: `${activeTrip.id}:${studentId}:${endpoint}`,
      });
      showToast('Attendance updated');
      const aRes = await api.get<TripAttendance[]>(`/attendance/trips/${activeTrip.id}`);
      setAttendance(aRes.data);
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleRaiseSOS = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTrip) return;
    setSubmittingSos(true);
    try {
      const res = await api.post('/emergencies/sos', {
        trip_id: activeTrip.id,
        category: sosCategory,
        severity: 'CRITICAL',
        description: sosDesc || null,
        idempotency_key: `sos:${activeTrip.id}:${Math.floor(Date.now() / 60000)}`,
      });
      setSosStatus(res.data.status);
      setSosOpen(false);
      setSosDesc('');
      showToast('Emergency SOS sent to school administration', 'warning');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSubmittingSos(false);
    }
  };

  useTrackingSocket(Boolean(data), (msg) => {
    if (msg.type === 'EMERGENCY_UPDATE' || msg.type === 'TRIP_EVENT') {
      loadData();
    }
  });

  const handleSubmitChecklist = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTrip) return;
    setSavingChecklist(true);
    try {
      await api.post(`/trips/${activeTrip.id}/checklist`, {
        ...checklist,
        notes: checklist.notes || null,
      });
      showToast('Pre-trip safety checklist completed');
      setChecklistOpen(false);
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingChecklist(false);
    }
  };

  const handleLogout = async () => {
    setGpsEnabled(false);
    await logout();
    navigate('/', { replace: true });
  };

  if (loading) return <div className="p-6 max-w-2xl mx-auto"><LoadingSkeleton rows={5} /></div>;
  if (error || !data) return <div className="p-6 max-w-2xl mx-auto"><ErrorState message={error || 'Failed to load driver portal'} onRetry={loadData} /></div>;

  const primaryRoute = data.assigned_routes.find((r) => r.id === activeTrip?.route_id) || data.assigned_routes[0];
  const routeMarkers: MapMarkerItem[] = primaryRoute
    ? [
        { id: 'start', lat: primaryRoute.starting_location.lat, lng: primaryRoute.starting_location.lng, label: primaryRoute.starting_location_name, type: 'start' },
        ...(primaryRoute.school_destination ? [{ id: 'school', lat: primaryRoute.school_destination.lat, lng: primaryRoute.school_destination.lng, label: 'School Campus', type: 'school' as const }] : []),
        ...primaryRoute.stops.map((s) => ({
          id: s.id,
          lat: s.location.lat,
          lng: s.location.lng,
          label: `${s.sequence_number}. ${s.stop_name}`,
          sublabel: s.address,
          type: 'stop' as const,
          sequence: s.sequence_number,
        })),
      ]
    : [];

  return (
    <div className="min-h-screen bg-slate-100 pb-24">
      <header className="bg-navy-900 text-white px-5 py-4 sticky top-0 z-30 shadow">
        <div className="max-w-3xl mx-auto flex items-center justify-between">
          <div>
            <div className="text-xs text-slate-300 uppercase tracking-wider font-semibold">SchoolRide Driver</div>
            <div className="text-lg font-bold">{data.driver.full_name}</div>
          </div>
          <div className="flex items-center gap-2">
            <NotificationBell />
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-3.5 py-2 text-xs font-semibold hover:bg-white/20"
            >
              <LogOut className="h-4 w-4" /> Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-3xl mx-auto p-4 space-y-4">
        {tab === 'dashboard' && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm">
                <div className="text-xs text-slate-500 font-medium">Assigned Vehicle</div>
                <div className="mt-1 text-lg font-bold text-slate-900">
                  {data.assigned_vehicle?.registration_number || 'Unassigned'}
                </div>
              </div>
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm">
                <div className="text-xs text-slate-500 font-medium">GPS Status</div>
                <div className="mt-1 flex items-center gap-1.5 text-sm font-bold">
                  {gpsStatus === 'TRACKING' ? (
                    <span className="text-emerald-600 flex items-center gap-1"><Wifi className="h-4 w-4" /> Live</span>
                  ) : gpsStatus === 'OFFLINE_BUFFERED' ? (
                    <span className="text-amber-600 flex items-center gap-1"><WifiOff className="h-4 w-4" /> Buffered ({bufferedCount})</span>
                  ) : (
                    <span className="text-slate-600">{gpsStatus}</span>
                  )}
                </div>
              </div>
            </div>

            {activeTrip ? (
              <div className="rounded-2xl bg-white p-5 border border-slate-200 shadow-sm space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-xs font-semibold uppercase text-slate-400">{activeTrip.trip_type}</div>
                    <h2 className="text-lg font-bold text-slate-900">{activeTrip.route_summary?.route_name}</h2>
                    <div className="text-xs text-slate-500">
                      {activeTrip.scheduled_date} &bull; {activeTrip.scheduled_start_time}
                    </div>
                  </div>
                  <StatusBadge status={activeTrip.status} />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  {(activeTrip.status === 'READY' || activeTrip.status === 'SCHEDULED') && (
                    <button
                      onClick={() => handleTripAction(activeTrip.id, 'start')}
                      className="col-span-2 flex items-center justify-center gap-2 rounded-2xl bg-emerald-600 py-4 text-base font-bold text-white hover:bg-emerald-700"
                    >
                      <Play className="h-5 w-5" /> Start Trip &amp; GPS
                    </button>
                  )}
                  {activeTrip.status === 'IN_PROGRESS' && (
                    <>
                      <button
                        onClick={() => handleTripAction(activeTrip.id, 'pause')}
                        className="flex items-center justify-center gap-2 rounded-2xl bg-amber-500 py-4 text-sm font-bold text-white hover:bg-amber-600"
                      >
                        <Pause className="h-5 w-5" /> Pause
                      </button>
                      <button
                        onClick={() => handleTripAction(activeTrip.id, 'complete')}
                        className="flex items-center justify-center gap-2 rounded-2xl bg-blue-600 py-4 text-sm font-bold text-white hover:bg-blue-700"
                      >
                        <CheckCircle2 className="h-5 w-5" /> Complete Trip
                      </button>
                    </>
                  )}
                  {activeTrip.status === 'PAUSED' && (
                    <button
                      onClick={() => handleTripAction(activeTrip.id, 'resume')}
                      className="col-span-2 flex items-center justify-center gap-2 rounded-2xl bg-emerald-600 py-4 text-base font-bold text-white"
                    >
                      <Play className="h-5 w-5" /> Resume Trip
                    </button>
                  )}
                </div>

                {activeTrip.status === 'IN_PROGRESS' && (
                  <>
                    <div className="rounded-xl bg-slate-50 p-3 border border-slate-200 flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <Navigation className="h-4 w-4 text-blue-600" />
                        <span>Mobile GPS: {gpsEnabled ? 'Enabled' : 'Paused'} {lastSentAt ? `(Last: ${lastSentAt})` : ''}</span>
                      </div>
                      <button
                        onClick={() => setGpsEnabled((v) => !v)}
                        className="rounded-lg bg-white border border-slate-300 px-3 py-1.5 font-semibold"
                      >
                        {gpsEnabled ? 'Stop GPS' : 'Enable GPS'}
                      </button>
                    </div>
                    <button
                      onClick={() => setSosOpen(true)}
                      className="w-full flex items-center justify-center gap-2 rounded-2xl bg-red-600 py-3.5 text-sm font-bold text-white hover:bg-red-700"
                    >
                      <ShieldAlert className="h-5 w-5" /> Emergency SOS {sosStatus ? `(${sosStatus})` : ''}
                    </button>
                  </>
                )}

                <div className="flex items-start gap-2 rounded-xl bg-amber-50 border border-amber-200 p-3 text-[11px] text-amber-900">
                  <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
                  <span>Keep this screen open during the trip. Mobile web browsers may pause GPS if the screen is locked or minimized.</span>
                </div>
              </div>
            ) : (
              <EmptyState title="No active or upcoming trips" description="Trips scheduled for you by school administration will appear here." />
            )}

            {activeTrip && (activeTrip.status === 'SCHEDULED' || activeTrip.status === 'READY') && (
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm flex items-center justify-between gap-3">
                <div>
                  <div className="text-sm font-bold text-slate-900">Pre-Trip Safety Checklist</div>
                  <div className="text-xs text-slate-500">Complete vehicle safety inspection before starting trip (stationary only).</div>
                </div>
                <button
                  onClick={() => setChecklistOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-blue-700 shrink-0"
                >
                  <ClipboardCheck className="h-4 w-4" /> Checklist
                </button>
              </div>
            )}

            {myEmergencies.length > 0 && (
              <div className="rounded-2xl bg-white p-4 border border-red-200 shadow-sm space-y-2">
                <h3 className="text-sm font-bold text-red-900 flex items-center gap-1.5">
                  <ShieldAlert className="h-4 w-4 text-red-600" /> My SOS Incidents
                </h3>
                {myEmergencies.slice(0, 3).map((em) => (
                  <div key={em.id} className="text-xs flex items-center justify-between py-1.5 border-b last:border-0 border-slate-100">
                    <div>
                      <span className="font-semibold text-slate-900">{em.category}</span>
                      {em.resolution_notes && <span className="text-emerald-700"> — {em.resolution_notes}</span>}
                    </div>
                    <StatusBadge status={em.status} />
                  </div>
                ))}
              </div>
            )}

            {trips.length > 0 && (
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm space-y-2">
                <h3 className="text-sm font-bold text-slate-900">Recent / Scheduled Trips</h3>
                {trips.map((t) => (
                  <div key={t.id} className="flex items-center justify-between py-2 border-b last:border-0 border-slate-100 text-xs">
                    <div>
                      <div className="font-semibold text-slate-900">{t.route_summary?.route_name}</div>
                      <div className="text-slate-500">{t.scheduled_date} &bull; {t.scheduled_start_time}</div>
                    </div>
                    <StatusBadge status={t.status} />
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === 'attendance' && (
          <div className="space-y-3">
            <h2 className="text-base font-bold text-slate-900">Trip Attendance ({attendance.length})</h2>
            {!activeTrip ? (
              <EmptyState title="No active trip" description="Select or start a trip to manage student boarding and drop-off." />
            ) : attendance.length === 0 ? (
              <EmptyState title="No students on roster" description="No allocated students found for this trip." />
            ) : (
              attendance.map((a) => (
                <div key={a.id} className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="font-bold text-slate-900 text-base">{a.student_name}</div>
                      <div className="text-xs text-slate-500">
                        Class {a.class_name}-{a.division} &bull; Stop: {a.stop_name || '—'}
                      </div>
                    </div>
                    <StatusBadge status={a.status} />
                  </div>

                  {studentPickups[a.student_id]?.length ? (
                    <div className="rounded-lg bg-blue-50 border border-blue-200 px-3 py-2 text-xs text-blue-900 space-y-0.5">
                      <div className="font-semibold flex items-center gap-1">
                        <UserCheck className="h-3.5 w-3.5" /> Authorized Pickups (Verify Govt ID):
                      </div>
                      {studentPickups[a.student_id].map((pk) => (
                        <div key={pk.id}>
                          {pk.full_name} ({pk.relationship}) · {pk.contact_number}
                        </div>
                      ))}
                    </div>
                  ) : null}

                  {activeTrip.status === 'IN_PROGRESS' && (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {a.status === 'EXPECTED' && (
                        <>
                          <button onClick={() => handleAttendance(a.student_id, 'board', a.stop_id)} className="rounded-xl bg-emerald-600 py-3 text-xs font-bold text-white">
                            Boarded
                          </button>
                          <button onClick={() => handleAttendance(a.student_id, 'absent', a.stop_id)} className="rounded-xl bg-slate-200 py-3 text-xs font-bold text-slate-800">
                            Absent
                          </button>
                          <button onClick={() => handleAttendance(a.student_id, 'exception', a.stop_id)} className="rounded-xl bg-amber-100 py-3 text-xs font-bold text-amber-900">
                            Exception
                          </button>
                        </>
                      )}
                      {a.status === 'BOARDED' && (
                        <button onClick={() => handleAttendance(a.student_id, 'drop-off', a.stop_id)} className="col-span-2 rounded-xl bg-blue-600 py-3 text-xs font-bold text-white">
                          Confirm Drop-Off
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'route' && (
          <div className="space-y-4">
            {primaryRoute ? (
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-bold text-slate-900">{primaryRoute.route_name}</h2>
                  <StatusBadge status={primaryRoute.route_type} />
                </div>
                <SchoolMap
                  markers={routeMarkers}
                  polyline={primaryRoute.polyline_coordinates}
                  isApproximateRoute={primaryRoute.is_approximate_route}
                  heightClass="h-80"
                />
              </div>
            ) : (
              <EmptyState title="No route assigned" description="Your assigned route map will appear here." />
            )}
          </div>
        )}

        {tab === 'vehicle' && (
          <div className="rounded-2xl bg-white p-5 border border-slate-200 shadow-sm">
            <h2 className="text-base font-bold text-slate-900 mb-3">My Vehicle</h2>
            {data.assigned_vehicle ? (
              <dl className="grid grid-cols-2 gap-4 text-sm">
                <div><dt className="text-xs text-slate-500">Registration</dt><dd className="font-semibold">{data.assigned_vehicle.registration_number}</dd></div>
                <div><dt className="text-xs text-slate-500">Type</dt><dd className="font-semibold">{data.assigned_vehicle.vehicle_type}</dd></div>
                <div><dt className="text-xs text-slate-500">Capacity</dt><dd className="font-semibold">{data.assigned_vehicle.capacity} seats</dd></div>
                <div><dt className="text-xs text-slate-500">Allocated Students</dt><dd className="font-semibold">{data.assigned_student_count}</dd></div>
                <div><dt className="text-xs text-slate-500">GPS Source</dt><dd><StatusBadge status={data.assigned_vehicle.gps_tracking_source} /></dd></div>
                <div><dt className="text-xs text-slate-500">Status</dt><dd><StatusBadge status={data.assigned_vehicle.operational_status} /></dd></div>
              </dl>
            ) : (
              <EmptyState title="No vehicle assigned" description="Contact your school administrator for vehicle assignment." />
            )}
          </div>
        )}

        {tab === 'profile' && (
          <div className="rounded-2xl bg-white p-5 border border-slate-200 shadow-sm space-y-3 text-sm">
            <h2 className="text-base font-bold text-slate-900">Driver Profile</h2>
            <div><span className="text-slate-500">Name:</span> <strong>{data.driver.full_name}</strong></div>
            <div><span className="text-slate-500">Mobile:</span> <strong>{data.driver.mobile_number}</strong></div>
            <div><span className="text-slate-500">Emergency Contact:</span> <strong>{data.driver.emergency_contact}</strong></div>
            <div><span className="text-slate-500">License Number:</span> <strong className="font-mono">{data.driver.license_number}</strong></div>
            <div><span className="text-slate-500">License Expiry:</span> <strong>{data.driver.license_expiry}</strong></div>
          </div>
        )}
      </main>

      <Modal open={checklistOpen} onClose={() => setChecklistOpen(false)} title="Pre-Trip Safety Checklist">
        <form onSubmit={handleSubmitChecklist} className="space-y-3 text-sm">
          {[
            { key: 'brakes_ok', label: 'Brakes & Steering OK' },
            { key: 'lights_ok', label: 'Headlights & Indicators OK' },
            { key: 'tires_ok', label: 'Tires & Pressure OK' },
            { key: 'first_aid_kit_ok', label: 'First Aid Kit Available' },
            { key: 'fire_extinguisher_ok', label: 'Fire Extinguisher Available' },
            { key: 'gps_device_ok', label: 'GPS / Mobile Location Active' },
          ].map((item) => (
            <label key={item.key} className="flex items-center justify-between p-2.5 rounded-lg border border-slate-200">
              <span>{item.label}</span>
              <input
                type="checkbox"
                checked={Boolean(checklist[item.key as keyof typeof checklist])}
                onChange={(e) => setChecklist((c) => ({ ...c, [item.key]: e.target.checked }))}
              />
            </label>
          ))}
          <input
            placeholder="Optional inspection notes..."
            value={checklist.notes}
            onChange={(e) => setChecklist((c) => ({ ...c, notes: e.target.value }))}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setChecklistOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-xs">Cancel</button>
            <button type="submit" disabled={savingChecklist} className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-bold text-white">
              {savingChecklist ? 'Saving...' : 'Complete Checklist'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={sosOpen} onClose={() => setSosOpen(false)} title="Raise Emergency SOS">
        <form onSubmit={handleRaiseSOS} className="space-y-4">
          <div className="rounded-lg bg-red-50 border border-red-200 p-3 text-xs text-red-900">
            SchoolRide is not an emergency dispatch service. Call local emergency services immediately if physical assistance is needed.
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Category</label>
            <select value={sosCategory} onChange={(e) => setSosCategory(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="BREAKDOWN">BREAKDOWN</option>
              <option value="ACCIDENT">ACCIDENT</option>
              <option value="MEDICAL">MEDICAL</option>
              <option value="SECURITY">SECURITY</option>
              <option value="OTHER">OTHER</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Optional Note</label>
            <textarea rows={2} value={sosDesc} onChange={(e) => setSosDesc(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" placeholder="Brief details..." />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setSosOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={submittingSos} className="rounded-lg bg-red-600 px-4 py-2 text-sm font-bold text-white">
              {submittingSos ? 'Sending SOS...' : 'Confirm SOS'}
            </button>
          </div>
        </form>
      </Modal>

      <nav className="fixed bottom-0 inset-x-0 z-30 border-t border-slate-200 bg-white">
        <div className="max-w-3xl mx-auto grid grid-cols-5">
          {[
            { id: 'dashboard', label: 'Trip', icon: LayoutDashboard },
            { id: 'attendance', label: 'Roster', icon: Users },
            { id: 'route', label: 'Route', icon: RouteIcon },
            { id: 'vehicle', label: 'Vehicle', icon: Bus },
            { id: 'profile', label: 'Profile', icon: User },
          ].map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id as DriverTab)}
                className={`flex flex-col items-center justify-center py-3 text-xs font-semibold ${
                  active ? 'text-blue-600 bg-blue-50/50' : 'text-slate-500'
                }`}
              >
                <Icon className="h-5 w-5 mb-1" />
                {item.label}
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
};

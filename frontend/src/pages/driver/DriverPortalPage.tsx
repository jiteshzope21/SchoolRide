import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Bus,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Navigation,
  Pause,
  Play,
  Route as RouteIcon,
  ShieldAlert,
  User,
  UserCheck,
  Users,
  Wifi,
  WifiOff,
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

type DriverTab = 'dashboard' | 'attendance' | 'route' | 'issues' | 'profile';
const GPS_BUFFER_KEY = 'schoolride_driver_gps_buffer';
const MOVING_INTERVAL_MS = 7000;
const STATIONARY_INTERVAL_MS = 25000;

export const DriverPortalPage: React.FC = () => {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const mountedRef = useRef(true);

  const [tab, setTab] = useState<DriverTab>('dashboard');
  const [data, setData] = useState<DriverDashboardData | null>(null);
  const [trips, setTrips] = useState<Trip[]>([]);
  const [activeTrip, setActiveTrip] = useState<Trip | null>(null);
  const [attendance, setAttendance] = useState<TripAttendance[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [gpsEnabled, setGpsEnabled] = useState(false);
  const [gpsStatus, setGpsStatus] = useState<'IDLE' | 'TRACKING' | 'POOR_ACCURACY' | 'PERMISSION_DENIED' | 'ERROR' | 'OFFLINE_BUFFERED'>('IDLE');
  const [lastAccuracy, setLastAccuracy] = useState<number | null>(null);
  const [lastSentAt, setLastSentAt] = useState<string | null>(null);
  const [bufferedCount, setBufferedCount] = useState<number>(0);
  const [lastGpsCoords, setLastGpsCoords] = useState<{ lat: number; lng: number } | null>(null);
  const lastPushRef = useRef<number>(0);
  const [elapsedLabel, setElapsedLabel] = useState<string>('00:00');

  const [pendingStudentIds, setPendingStudentIds] = useState<Record<string, boolean>>({});
  const [tripActionPending, setTripActionPending] = useState(false);

  const [sosOpen, setSosOpen] = useState(false);
  const [sosCategory, setSosCategory] = useState('BREAKDOWN');
  const [sosDesc, setSosDesc] = useState('');
  const [sosStatus, setSosStatus] = useState<string | null>(null);
  const [submittingSos, setSubmittingSos] = useState(false);

  const [issueOpen, setIssueOpen] = useState(false);
  const [issueType, setIssueType] = useState('DELAY');
  const [issueDesc, setIssueDesc] = useState('');
  const [submittingIssue, setSubmittingIssue] = useState(false);
  const [reportedIssues, setReportedIssues] = useState<Array<{ type: string; description: string; at: string }>>([]);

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

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadTripsAndAttendance = useCallback(async () => {
    const tRes = await api.get<PaginatedResponse<Trip>>('/trips', { params: { page: 1, page_size: 20 } });
    if (!mountedRef.current) return;
    setTrips(tRes.data.items);
    const current =
      tRes.data.items.find((t) => t.status === 'IN_PROGRESS' || t.status === 'PAUSED') ||
      tRes.data.items.find((t) => t.status === 'READY' || t.status === 'SCHEDULED') ||
      null;
    setActiveTrip(current);
    if (current) {
      const aRes = await api.get<TripAttendance[]>(`/attendance/trips/${current.id}`);
      if (mountedRef.current) setAttendance(aRes.data);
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
      if (!mountedRef.current) return;
      setData(dRes.data);
      setMyEmergencies(emRes.data.items || []);
      const pkMap: Record<string, Array<{ id: string; full_name: string; relationship: string; contact_number: string }>> = {};
      (stRes.data.items || []).forEach((s) => {
        if (s.authorized_pickups?.length) pkMap[s.student_id] = s.authorized_pickups;
      });
      setStudentPickups(pkMap);
    } catch (err) {
      if (mountedRef.current) setError(extractErrorMessage(err));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [loadTripsAndAttendance]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Trip duration timer
  useEffect(() => {
    if (!activeTrip || activeTrip.status !== 'IN_PROGRESS' || !activeTrip.actual_start_time) {
      setElapsedLabel('00:00');
      return;
    }
    const startMs = new Date(activeTrip.actual_start_time).getTime();
    const update = () => {
      const diffSec = Math.max(0, Math.floor((Date.now() - startMs) / 1000));
      const mins = Math.floor(diffSec / 60);
      const secs = diffSec % 60;
      setElapsedLabel(`${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`);
    };
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [activeTrip]);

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
          if (!status || status >= 500) {
            remaining.push(item);
          }
        }
      }
      localStorage.setItem(GPS_BUFFER_KEY, JSON.stringify(remaining));
      if (mountedRef.current) setBufferedCount(remaining.length);
    } catch {
      localStorage.removeItem(GPS_BUFFER_KEY);
    }
  }, []);

  // Automatically flush queued GPS updates when network reconnects
  useEffect(() => {
    const onOnline = () => {
      flushBufferedGPS().then(() => {
        if (mountedRef.current && bufferedCount > 0) {
          showToast('Network restored — queued GPS updates synced', 'success');
        }
      });
    };
    window.addEventListener('online', onOnline);
    return () => window.removeEventListener('online', onOnline);
  }, [flushBufferedGPS, bufferedCount, showToast]);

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
        if (!mountedRef.current) return;
        setLastGpsCoords({ lat: pos.coords.latitude, lng: pos.coords.longitude });
        setLastAccuracy(Math.round(pos.coords.accuracy));

        if (pos.coords.accuracy > 150) {
          setGpsStatus('POOR_ACCURACY');
          return;
        }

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
          if (mountedRef.current) {
            setGpsStatus('TRACKING');
            setLastSentAt(new Date().toLocaleTimeString());
          }
        } catch {
          const existing: Array<Record<string, unknown>> = JSON.parse(localStorage.getItem(GPS_BUFFER_KEY) || '[]');
          existing.push(payload);
          const trimmed = existing.slice(-30);
          localStorage.setItem(GPS_BUFFER_KEY, JSON.stringify(trimmed));
          if (mountedRef.current) {
            setBufferedCount(trimmed.length);
            setGpsStatus('OFFLINE_BUFFERED');
          }
        }
      },
      (err) => {
        if (!mountedRef.current) return;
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
    if (tripActionPending) return;
    setTripActionPending(true);
    try {
      await api.post(`/trips/${tripId}/${action}`);
      if (action === 'start' || action === 'resume') setGpsEnabled(true);
      if (action === 'complete') setGpsEnabled(false);
      showToast(`Trip ${action}ed`);
      await loadTripsAndAttendance();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      if (mountedRef.current) setTripActionPending(false);
    }
  };

  const handleAttendance = async (
    studentId: string,
    endpoint: 'board' | 'drop-off' | 'absent' | 'exception',
    stopId?: string
  ) => {
    if (!activeTrip || pendingStudentIds[studentId]) return;
    let note: string | undefined;
    if (endpoint === 'exception') {
      const reason = prompt('Enter exception reason:');
      if (!reason) return;
      note = reason;
    }
    setPendingStudentIds((p) => ({ ...p, [studentId]: true }));
    try {
      await api.post(`/attendance/${endpoint}`, {
        trip_id: activeTrip.id,
        student_id: studentId,
        stop_id: stopId || null,
        note: note || null,
      });
      showToast(`Updated: ${endpoint.replace('-', ' ').toUpperCase()}`);
      await loadTripsAndAttendance();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      if (mountedRef.current) {
        setPendingStudentIds((p) => ({ ...p, [studentId]: false }));
      }
    }
  };

  const handleRaiseSOS = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTrip || submittingSos) return;
    setSubmittingSos(true);
    try {
      const res = await api.post('/emergencies/sos', {
        trip_id: activeTrip.id,
        category: sosCategory,
        description: sosDesc || null,
        idempotency_key: `sos:${activeTrip.id}:${Math.floor(Date.now() / 60000)}`,
      });
      setSosStatus(res.data.status);
      setSosOpen(false);
      setSosDesc('');
      showToast('Emergency SOS sent to school administration', 'warning');
      await loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      if (mountedRef.current) setSubmittingSos(false);
    }
  };

  const handleReportIssue = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTrip || !issueDesc.trim() || submittingIssue) return;
    setSubmittingIssue(true);
    try {
      await api.post('/driver/report-issue', {
        trip_id: activeTrip.id,
        issue_type: issueType,
        description: issueDesc.trim(),
      });
      setReportedIssues((prev) => [{ type: issueType, description: issueDesc.trim(), at: new Date().toLocaleTimeString() }, ...prev]);
      setIssueOpen(false);
      setIssueDesc('');
      showToast('Issue reported to school administration', 'success');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      if (mountedRef.current) setSubmittingIssue(false);
    }
  };

  const handleSubmitChecklist = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTrip || savingChecklist) return;
    setSavingChecklist(true);
    try {
      await api.post('/operations/checklists', {
        trip_id: activeTrip.id,
        ...checklist,
        notes: checklist.notes || null,
      });
      showToast('Pre-trip safety checklist recorded');
      setChecklistOpen(false);
      await loadTripsAndAttendance();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      if (mountedRef.current) setSavingChecklist(false);
    }
  };

  const wsStatus = useTrackingSocket(Boolean(user), (msg) => {
    if (msg.type === 'EMERGENCY_UPDATE') {
      api.get<PaginatedResponse<{ id: string; category: string; status: string; resolution_notes?: string; created_at: string }>>('/emergencies').then((r) => {
        if (mountedRef.current) {
          setMyEmergencies(r.data.items || []);
          const latest = (r.data.items || [])[0];
          if (latest) setSosStatus(latest.status);
        }
      }).catch(() => {});
    }
  });

  const handleLogout = async () => {
    await logout();
    navigate('/', { replace: true });
  };

  // Group attendance stop-by-stop for fast driver scanning
  const groupedAttendance = useMemo(() => {
    const map = new Map<string, { stopName: string; items: TripAttendance[] }>();
    attendance.forEach((a) => {
      const key = a.stop_name || 'Unassigned Stop';
      if (!map.has(key)) map.set(key, { stopName: key, items: [] });
      map.get(key)!.items.push(a);
    });
    return Array.from(map.values());
  }, [attendance]);

  const gpsMessage = useMemo(() => {
    switch (gpsStatus) {
      case 'TRACKING':
        return lastSentAt
          ? `Live GPS active · Last sent ${lastSentAt}${lastAccuracy ? ` (±${lastAccuracy}m)` : ''}`
          : 'GPS active — waiting for first location lock';
      case 'POOR_ACCURACY':
        return `Waiting for a more accurate location (±${lastAccuracy}m)`;
      case 'PERMISSION_DENIED':
        return 'Location permission is disabled — enable GPS in browser settings';
      case 'OFFLINE_BUFFERED':
        return `Network connection lost — ${bufferedCount} location update(s) queued`;
      case 'ERROR':
        return 'GPS signal unavailable';
      default:
        return 'GPS standby — enables automatically when trip starts';
    }
  }, [gpsStatus, lastSentAt, lastAccuracy, bufferedCount]);

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 p-4 max-w-3xl mx-auto">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="min-h-screen bg-slate-50 p-4 max-w-3xl mx-auto">
        <ErrorState message={error || 'Unable to load driver portal'} onRetry={loadData} />
      </div>
    );
  }

  const primaryRoute = data.assigned_routes[0];
  const routeMarkers: MapMarkerItem[] = (primaryRoute?.stops || []).map((s, idx) => ({
    id: s.id,
    lat: s.location.lat,
    lng: s.location.lng,
    label: s.stop_name,
    sublabel: s.address,
    type: idx === 0 ? 'start' : 'stop',
    sequence: s.sequence_number,
  }));
  if (lastGpsCoords) {
    routeMarkers.push({
      id: 'my-bus',
      lat: lastGpsCoords.lat,
      lng: lastGpsCoords.lng,
      label: `Your Vehicle (${data.assigned_vehicle?.registration_number || 'Bus'})`,
      type: 'bus_moving',
    });
  }

  const expectedCount = attendance.filter((a) => a.status === 'EXPECTED').length;
  const boardedCount = attendance.filter((a) => a.status === 'BOARDED').length;
  const droppedCount = attendance.filter((a) => a.status === 'DROPPED_OFF').length;
  const notExpectedCount = attendance.filter((a) => a.status === 'NOT_EXPECTED' || a.status === 'ABSENT').length;

  const isVehicleBlocked = data.assigned_vehicle && data.assigned_vehicle.operational_status !== 'ACTIVE';
  const isLicenseExpired = data.driver.license_expiry && data.driver.license_expiry.slice(0, 10) < new Date().toISOString().slice(0, 10);

  return (
    <div className="min-h-screen bg-slate-100 pb-24">
      <header className="sticky top-0 z-30 bg-navy-900 text-white px-4 py-3 shadow-sm">
        <div className="max-w-3xl mx-auto flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="h-9 w-9 rounded-xl bg-emerald-600 flex items-center justify-center shrink-0">
              <Bus className="h-5 w-5 text-white" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-bold leading-tight truncate">{data.driver.full_name}</div>
              <div className="text-[11px] text-slate-300 truncate">
                {data.assigned_vehicle ? data.assigned_vehicle.registration_number : 'No Vehicle Assigned'}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                wsStatus === 'connected' ? 'bg-emerald-500/20 text-emerald-200' : 'bg-amber-500/20 text-amber-200'
              }`}
            >
              {wsStatus === 'connected' ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {wsStatus === 'connected' ? 'Online' : 'Offline'}
            </span>
            <NotificationBell />
            <button onClick={handleLogout} className="hidden sm:inline-flex items-center gap-1 rounded-lg bg-navy-800 px-3 py-1.5 text-xs font-medium hover:bg-navy-700">
              <LogOut className="h-3.5 w-3.5" /> Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-3xl mx-auto p-4 space-y-4">
        {activeTrip?.status === 'IN_PROGRESS' && (
          <div className="rounded-xl bg-blue-900 text-white px-4 py-2.5 text-xs font-medium flex items-center justify-between gap-2">
            <span>Trip Active ({elapsedLabel}) — Operate controls only when safely stopped.</span>
            <span className="font-bold uppercase tracking-wide">{activeTrip.trip_type.replace('_', ' ')}</span>
          </div>
        )}

        {(isVehicleBlocked || isLicenseExpired) && (
          <div className="rounded-xl border border-red-300 bg-red-50 p-3.5 text-xs text-red-900 flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 text-red-600 shrink-0 mt-0.5" />
            <div>
              <strong>Trip Start Blocked:</strong>{' '}
              {isVehicleBlocked ? `Vehicle is marked ${data.assigned_vehicle?.operational_status}. ` : ''}
              {isLicenseExpired ? `Driver license expired on ${data.driver.license_expiry}.` : ''}
              Contact school transport administration.
            </div>
          </div>
        )}

        {/* TRIP / HOME TAB */}
        {tab === 'dashboard' && (
          <div className="space-y-4">
            {activeTrip ? (
              <div className="rounded-2xl bg-white p-5 border border-slate-200 shadow-sm space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      {activeTrip.trip_type.replace('_', ' ')} · {activeTrip.scheduled_date}
                    </div>
                    <h2 className="text-lg font-bold text-slate-900 mt-0.5">{activeTrip.route_summary?.route_name || 'Assigned Route'}</h2>
                    {primaryRoute?.stops?.find((s) => s.id === activeTrip.upcoming_stop_id)?.stop_name && (
                      <div className="text-xs font-medium text-blue-700 mt-1 flex items-center gap-1">
                        <Navigation className="h-3.5 w-3.5" /> Next Stop: {primaryRoute.stops.find((s) => s.id === activeTrip.upcoming_stop_id)?.stop_name}
                      </div>
                    )}
                  </div>
                  <StatusBadge status={activeTrip.status} />
                </div>

                <div className="grid grid-cols-4 gap-2 text-center">
                  <div className="rounded-xl bg-slate-50 p-2.5">
                    <div className="text-lg font-bold text-slate-900">{expectedCount}</div>
                    <div className="text-[11px] text-slate-500">Waiting</div>
                  </div>
                  <div className="rounded-xl bg-blue-50 p-2.5">
                    <div className="text-lg font-bold text-blue-700">{boardedCount}</div>
                    <div className="text-[11px] text-blue-700">Boarded</div>
                  </div>
                  <div className="rounded-xl bg-emerald-50 p-2.5">
                    <div className="text-lg font-bold text-emerald-700">{droppedCount}</div>
                    <div className="text-[11px] text-emerald-700">Dropped</div>
                  </div>
                  <div className="rounded-xl bg-amber-50 p-2.5">
                    <div className="text-lg font-bold text-amber-700">{notExpectedCount}</div>
                    <div className="text-[11px] text-amber-700">Not Riding</div>
                  </div>
                </div>

                {(activeTrip.status === 'SCHEDULED' || activeTrip.status === 'READY') && (
                  <button
                    disabled={tripActionPending || Boolean(isVehicleBlocked || isLicenseExpired)}
                    onClick={() => handleTripAction(activeTrip.id, 'start')}
                    className="w-full min-h-[52px] flex items-center justify-center gap-2 rounded-2xl bg-emerald-600 py-3.5 text-base font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <Play className="h-5 w-5" /> Start Trip &amp; Enable GPS
                  </button>
                )}

                {activeTrip.status === 'IN_PROGRESS' && (
                  <div className="grid grid-cols-2 gap-3">
                    <button
                      disabled={tripActionPending}
                      onClick={() => handleTripAction(activeTrip.id, 'pause')}
                      className="min-h-[52px] flex items-center justify-center gap-2 rounded-2xl bg-amber-500 py-3.5 text-sm font-bold text-white hover:bg-amber-600 disabled:opacity-50"
                    >
                      <Pause className="h-5 w-5" /> Pause
                    </button>
                    <button
                      disabled={tripActionPending}
                      onClick={() => handleTripAction(activeTrip.id, 'complete')}
                      className="min-h-[52px] flex items-center justify-center gap-2 rounded-2xl bg-blue-600 py-3.5 text-sm font-bold text-white hover:bg-blue-700 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-5 w-5" /> Complete Trip
                    </button>
                  </div>
                )}

                {activeTrip.status === 'PAUSED' && (
                  <button
                    disabled={tripActionPending}
                    onClick={() => handleTripAction(activeTrip.id, 'resume')}
                    className="w-full min-h-[52px] flex items-center justify-center gap-2 rounded-2xl bg-emerald-600 py-3.5 text-base font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <Play className="h-5 w-5" /> Resume Trip
                  </button>
                )}

                {(activeTrip.status === 'IN_PROGRESS' || activeTrip.status === 'PAUSED') && (
                  <>
                    <div className="rounded-xl bg-slate-50 p-3 flex items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <Navigation className={`h-4 w-4 shrink-0 ${gpsStatus === 'TRACKING' ? 'text-emerald-600' : 'text-amber-600'}`} />
                        <span className="font-medium text-slate-700 truncate">{gpsMessage}</span>
                      </div>
                      <button
                        onClick={() => setGpsEnabled((g) => !g)}
                        className="rounded-lg bg-white border border-slate-300 px-3 py-1.5 font-semibold shrink-0"
                      >
                        {gpsEnabled ? 'Stop GPS' : 'Enable GPS'}
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2.5">
                      <button
                        onClick={() => setIssueOpen(true)}
                        className="min-h-[48px] w-full flex items-center justify-center gap-2 rounded-2xl border border-amber-300 bg-amber-50 py-3 text-sm font-bold text-amber-900 hover:bg-amber-100"
                      >
                        <AlertTriangle className="h-5 w-5 text-amber-600" /> Report Issue
                      </button>
                      <button
                        onClick={() => setSosOpen(true)}
                        className="min-h-[48px] w-full flex items-center justify-center gap-2 rounded-2xl bg-red-600 py-3 text-sm font-bold text-white hover:bg-red-700"
                      >
                        <ShieldAlert className="h-5 w-5" /> Emergency SOS {sosStatus ? `(${sosStatus})` : ''}
                      </button>
                    </div>
                  </>
                )}

                <div className="flex items-start gap-2 rounded-xl bg-amber-50 border border-amber-200 p-3 text-[11px] text-amber-900">
                  <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
                  <span>Keep this screen open during the trip. Mobile web browsers pause GPS if locked or minimized.</span>
                </div>
              </div>
            ) : (
              <EmptyState title="No active or upcoming trips" description="Trips scheduled for you by school administration will appear here." />
            )}

            {activeTrip && (activeTrip.status === 'SCHEDULED' || activeTrip.status === 'READY') && (
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm flex items-center justify-between gap-3">
                <div>
                  <div className="text-sm font-bold text-slate-900">Pre-Trip Safety Checklist</div>
                  <div className="text-xs text-slate-500">Verify brakes, lights, tires, and safety kit before departure.</div>
                </div>
                <button
                  onClick={() => setChecklistOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-3.5 py-2.5 text-xs font-bold text-white hover:bg-navy-800 shrink-0"
                >
                  <ClipboardCheck className="h-4 w-4" /> Complete Checklist
                </button>
              </div>
            )}

            {trips.length > 0 && (
              <div className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm space-y-2">
                <h3 className="text-xs font-semibold uppercase text-slate-500">Recent &amp; Scheduled Trips</h3>
                {trips.slice(0, 5).map((t) => (
                  <div key={t.id} className="flex items-center justify-between py-2 border-b last:border-b-0 border-slate-100 text-sm">
                    <div>
                      <div className="font-semibold text-slate-800">{t.route_summary?.route_name || t.trip_type}</div>
                      <div className="text-xs text-slate-500">{t.scheduled_date} · {t.trip_type.replace('_', ' ')}</div>
                    </div>
                    <StatusBadge status={t.status} />
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* STOP-BY-STOP ROSTER / ATTENDANCE TAB */}
        {tab === 'attendance' && (
          <div className="space-y-4">
            {!activeTrip ? (
              <EmptyState title="No active trip roster" description="Start or select an assigned trip to manage stop-by-stop student boarding." />
            ) : attendance.length === 0 ? (
              <EmptyState title="No students on this trip" description="No student allocations match this route and vehicle." />
            ) : (
              groupedAttendance.map((grp) => (
                <div key={grp.stopName} className="space-y-2.5">
                  <div className="flex items-center justify-between px-1">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                      Stop: {grp.stopName} ({grp.items.length})
                    </h3>
                  </div>
                  {grp.items.map((a) => {
                    const isPending = Boolean(pendingStudentIds[a.student_id]);
                    return (
                      <div key={a.id} className="rounded-2xl bg-white p-4 border border-slate-200 shadow-sm space-y-3">
                        <div className="flex items-center justify-between gap-2">
                          <div>
                            <div className="text-base font-bold text-slate-900">{a.student_name}</div>
                            <div className="text-xs text-slate-500">
                              Class {a.class_name}-{a.division} · {a.stop_name || 'No stop'}
                            </div>
                          </div>
                          <StatusBadge status={a.status} />
                        </div>

                        {studentPickups[a.student_id]?.length ? (
                          <div className="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-[11px] text-slate-700 flex items-start gap-1.5">
                            <UserCheck className="h-3.5 w-3.5 text-emerald-600 shrink-0 mt-0.5" />
                            <span>
                              Authorized Pickups:{' '}
                              {studentPickups[a.student_id].map((p) => `${p.full_name} (${p.relationship})`).join(', ')}
                            </span>
                          </div>
                        ) : null}

                        {a.status === 'NOT_EXPECTED' ? (
                          <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900">
                            Parent marked student not travelling today.
                          </div>
                        ) : activeTrip.status === 'IN_PROGRESS' ? (
                          <div className="grid grid-cols-3 gap-2">
                            {(a.status === 'EXPECTED' || a.status === 'ABSENT') && (
                              <button
                                disabled={isPending}
                                onClick={() => handleAttendance(a.student_id, 'board', a.stop_id)}
                                className="min-h-[48px] rounded-xl bg-emerald-600 py-3 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                              >
                                {isPending ? 'Saving...' : 'Boarded'}
                              </button>
                            )}
                            {a.status === 'BOARDED' && (
                              <button
                                disabled={isPending}
                                onClick={() => handleAttendance(a.student_id, 'drop-off', a.stop_id)}
                                className="col-span-2 min-h-[48px] rounded-xl bg-blue-600 py-3 text-xs font-bold text-white hover:bg-blue-700 disabled:opacity-50"
                              >
                                {isPending ? 'Saving...' : 'Confirm Drop-Off'}
                              </button>
                            )}
                            {a.status === 'EXPECTED' && (
                              <button
                                disabled={isPending}
                                onClick={() => handleAttendance(a.student_id, 'absent', a.stop_id)}
                                className="min-h-[48px] rounded-xl bg-amber-500 py-3 text-xs font-bold text-white hover:bg-amber-600 disabled:opacity-50"
                              >
                                Absent
                              </button>
                            )}
                            {a.status !== 'DROPPED_OFF' && (
                              <button
                                disabled={isPending}
                                onClick={() => handleAttendance(a.student_id, 'exception', a.stop_id)}
                                className="min-h-[48px] rounded-xl bg-slate-200 py-3 text-xs font-bold text-slate-700 hover:bg-slate-300 disabled:opacity-50"
                              >
                                Exception
                              </button>
                            )}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              ))
            )}
          </div>
        )}

        {/* ROUTE & STOPS TAB */}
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
                  ariaLabel="Driver assigned route map"
                />
                {routeMarkers.length > 0 && (
                  <a
                    href={`https://www.openstreetmap.org/directions?to=${routeMarkers[0].lat},${routeMarkers[0].lng}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center justify-center rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-bold text-white hover:bg-blue-700"
                  >
                    Open External Map Directions ({routeMarkers[0].label})
                  </a>
                )}
                <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
                  {(primaryRoute.stops || []).map((st) => (
                    <div key={st.id} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                      <span className="font-semibold text-slate-800">{st.sequence_number}. {st.stop_name}</span>
                      <span className="text-slate-500">{st.address}</span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <EmptyState title="No route assigned" description="Your assigned route map will appear here." />
            )}
          </div>
        )}

        {/* ISSUES & SOS TAB */}
        {tab === 'issues' && (
          <div className="space-y-4">
            <div className="rounded-2xl bg-white p-5 border border-slate-200 shadow-sm space-y-3">
              <h2 className="text-base font-bold text-slate-900">Operational Issue Reporting</h2>
              <p className="text-xs text-slate-500">Report delays, vehicle issues, or stop obstructions to school administration.</p>
              <button
                disabled={!activeTrip}
                onClick={() => setIssueOpen(true)}
                className="w-full min-h-[48px] rounded-xl bg-amber-600 py-3 text-sm font-bold text-white hover:bg-amber-700 disabled:opacity-50"
              >
                Report Operational Issue
              </button>
              {reportedIssues.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  {reportedIssues.map((iss, idx) => (
                    <div key={idx} className="rounded-xl border border-slate-200 p-3 text-xs">
                      <div className="font-bold text-slate-900">{iss.type} · {iss.at}</div>
                      <div className="text-slate-600 mt-0.5">{iss.description}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-2xl bg-white p-5 border border-red-200 shadow-sm space-y-3">
              <h2 className="text-base font-bold text-red-900 flex items-center gap-2">
                <ShieldAlert className="h-5 w-5 text-red-600" /> Emergency SOS
              </h2>
              <p className="text-xs text-slate-600">
                For genuine emergencies (accident, medical emergency, or security threat). Requires confirmation before alerting school administrators.
              </p>
              <button
                disabled={!activeTrip}
                onClick={() => setSosOpen(true)}
                className="w-full min-h-[48px] rounded-xl bg-red-600 py-3 text-sm font-bold text-white hover:bg-red-700 disabled:opacity-50"
              >
                Trigger Emergency SOS
              </button>
              {myEmergencies.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  {myEmergencies.slice(0, 5).map((em) => (
                    <div key={em.id} className="flex items-center justify-between text-xs border-b last:border-b-0 border-slate-100 pb-2">
                      <div>
                        <span className="font-bold text-slate-800">{em.category}</span>
                        <span className="text-slate-400 ml-2">{new Date(em.created_at).toLocaleString()}</span>
                      </div>
                      <StatusBadge status={em.status} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* PROFILE TAB */}
        {tab === 'profile' && (
          <div className="space-y-4">
            <div className="rounded-2xl bg-white p-5 border border-slate-200 shadow-sm space-y-3 text-sm">
              <h2 className="text-base font-bold text-slate-900">Driver Profile &amp; Vehicle</h2>
              <dl className="grid grid-cols-2 gap-3">
                <div><dt className="text-xs text-slate-500">Name</dt><dd className="font-semibold">{data.driver.full_name}</dd></div>
                <div><dt className="text-xs text-slate-500">Mobile</dt><dd className="font-semibold">{data.driver.mobile_number}</dd></div>
                <div><dt className="text-xs text-slate-500">Emergency Contact</dt><dd className="font-semibold">{data.driver.emergency_contact}</dd></div>
                <div><dt className="text-xs text-slate-500">License</dt><dd className="font-semibold">{data.driver.license_number}</dd></div>
                <div><dt className="text-xs text-slate-500">License Expiry</dt><dd className="font-semibold">{data.driver.license_expiry}</dd></div>
                <div><dt className="text-xs text-slate-500">Availability</dt><dd><StatusBadge status={data.driver.availability_status} /></dd></div>
              </dl>
              {data.assigned_vehicle && (
                <div className="pt-3 border-t border-slate-100">
                  <div className="text-xs font-semibold uppercase text-slate-400 mb-2">Assigned Vehicle</div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="font-bold text-slate-900">{data.assigned_vehicle.registration_number} ({data.assigned_vehicle.vehicle_type})</span>
                    <span className="text-xs text-slate-600">{data.assigned_student_count} / {data.assigned_vehicle.capacity} students</span>
                  </div>
                </div>
              )}
              <div className="flex flex-wrap gap-2 pt-3">
                <Link
                  to="/change-password"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <KeyRound className="h-3.5 w-3.5" /> Change Password
                </Link>
                <button
                  onClick={handleLogout}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-semibold text-red-700 hover:bg-red-100"
                >
                  <LogOut className="h-3.5 w-3.5" /> Logout
                </button>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Modals */}
      <Modal open={checklistOpen} onClose={() => setChecklistOpen(false)} title="Pre-Trip Safety Inspection">
        <form onSubmit={handleSubmitChecklist} className="space-y-3">
          {[
            { key: 'brakes_ok', label: 'Brakes & Steering OK' },
            { key: 'lights_ok', label: 'Headlights, Indicators & Brake Lights OK' },
            { key: 'tires_ok', label: 'Tires & Pressure OK' },
            { key: 'first_aid_kit_ok', label: 'First Aid Kit Present' },
            { key: 'fire_extinguisher_ok', label: 'Fire Extinguisher Present' },
            { key: 'gps_device_ok', label: 'GPS / Mobile Tracking Ready' },
          ].map((item) => (
            <label key={item.key} className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm">
              <span className="font-medium text-slate-800">{item.label}</span>
              <input
                type="checkbox"
                checked={Boolean(checklist[item.key as keyof typeof checklist])}
                onChange={(e) => setChecklist((c) => ({ ...c, [item.key]: e.target.checked }))}
                className="h-5 w-5 rounded text-emerald-600"
              />
            </label>
          ))}
          <textarea
            rows={2}
            placeholder="Optional inspection notes..."
            value={checklist.notes}
            onChange={(e) => setChecklist((c) => ({ ...c, notes: e.target.value }))}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setChecklistOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={savingChecklist} className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-bold text-white">
              {savingChecklist ? 'Saving...' : 'Submit Checklist'}
            </button>
          </div>
        </form>
      </Modal>

      <Modal open={sosOpen} onClose={() => setSosOpen(false)} title="Raise Emergency SOS">
        <form onSubmit={handleRaiseSOS} className="space-y-4">
          <div className="rounded-lg bg-red-50 border border-red-200 p-3 text-xs text-red-800">
            This immediately alerts school administrators with your trip and latest GPS location.
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Emergency Category</label>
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

      <Modal open={issueOpen} onClose={() => setIssueOpen(false)} title="Report Trip Issue">
        <form onSubmit={handleReportIssue} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Issue Type</label>
            <select value={issueType} onChange={(e) => setIssueType(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="DELAY">Traffic Delay</option>
              <option value="BREAKDOWN">Vehicle Breakdown</option>
              <option value="ROUTE_OBSTRUCTION">Route Obstruction</option>
              <option value="GPS_ISSUE">GPS Signal Issue</option>
              <option value="STUDENT_ISSUE">Student-Related Issue</option>
              <option value="OTHER">Other Operational Concern</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Details</label>
            <textarea
              required
              rows={3}
              value={issueDesc}
              onChange={(e) => setIssueDesc(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="Describe the delay or issue..."
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setIssueOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={submittingIssue} className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-bold text-white">
              {submittingIssue ? 'Reporting...' : 'Submit Issue'}
            </button>
          </div>
        </form>
      </Modal>

      <nav className="fixed bottom-0 inset-x-0 z-30 border-t border-slate-200 bg-white" aria-label="Driver mobile navigation">
        <div className="max-w-3xl mx-auto grid grid-cols-5">
          {[
            { id: 'dashboard', label: 'Trip', icon: LayoutDashboard },
            { id: 'attendance', label: 'Roster', icon: Users },
            { id: 'route', label: 'Route', icon: RouteIcon },
            { id: 'issues', label: 'Issues', icon: AlertTriangle },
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
                <Icon className="h-5 w-5 mb-0.5" />
                {item.label}
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
};

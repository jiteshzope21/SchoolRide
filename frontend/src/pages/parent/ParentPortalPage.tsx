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
  Calendar,
  FileText,
  UserCheck,
  Sliders,
  CheckCircle2,
  Trash2,
} from 'lucide-react';
import { api, extractErrorMessage } from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { useTrackingSocket } from '../../hooks/useTrackingSocket';
import { EmptyState, ErrorState, LoadingSkeleton, Modal, StatusBadge } from '../../components/UI';
import { MapMarkerItem, SchoolMap } from '../../components/maps/SchoolMap';
import { NotificationBell } from '../../components/NotificationBell';
import { PaginatedResponse, TripETA } from '../../types';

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
    note?: string;
  } | null;
  today_intention?: {
    date: string;
    intention: 'BOTH' | 'NONE' | 'MORNING_ONLY' | 'AFTERNOON_ONLY';
    reason?: string | null;
  };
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
  resolution_notes?: string;
  student_name?: string;
  created_at: string;
}

interface ParentRequestItem {
  id: string;
  student_id: string;
  student_name?: string;
  request_type: string;
  subject: string;
  details: string;
  effective_date?: string;
  status: string;
  admin_notes?: string;
  created_at: string;
}

interface AuthorizedPickupItem {
  id: string;
  student_id: string;
  full_name: string;
  relationship: string;
  contact_number: string;
  is_permanent: boolean;
  valid_from?: string;
  valid_until?: string;
  status: string;
  admin_notes?: string;
}

interface CalendarData {
  month: string;
  intentions: Array<{ date: string; intention: string; reason?: string }>;
  holidays: Array<{ date: string; title: string; is_holiday: boolean }>;
  attendance_history: Array<{ date: string; trip_type: string; status: string; stop_name?: string }>;
}

const INTENTION_LABELS: Record<string, string> = {
  BOTH: 'Using School Transport (Both Shifts)',
  MORNING_ONLY: 'Morning Pickup Only',
  AFTERNOON_ONLY: 'Afternoon Drop-off Only',
  NONE: 'Not Using Transport Today',
};

function getReadableTransportStatus(t: ChildTransport | null): string {
  if (!t) return 'Not Allocated';
  if (t.today_intention?.intention === 'NONE') return 'Not Travelling Today';
  if (t.attendance?.status === 'ABSENT' || t.attendance?.status === 'NOT_BOARDED') return 'Absent Today';
  if (t.attendance?.status === 'DROPPED_OFF') return 'Dropped Off';
  if (t.attendance?.status === 'BOARDED') return 'Boarded';
  if (t.active_trip?.status === 'COMPLETED') return 'Trip Completed';
  if (t.active_trip?.status === 'IN_PROGRESS' || t.active_trip?.status === 'PAUSED') {
    if (t.eta?.next_stop_eta_seconds !== null && t.eta?.next_stop_eta_seconds !== undefined && t.eta.next_stop_eta_seconds <= 300) {
      return 'Bus Approaching';
    }
    return t.active_trip.trip_type === 'AFTERNOON_DROP' ? 'Drop-off En Route' : 'Pickup En Route';
  }
  if (!t.live_location && !t.active_trip) return 'Expected Today';
  return 'Tracking Unavailable';
}

export const ParentPortalPage: React.FC = () => {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();

  const [activeTab, setActiveTab] = useState<'today' | 'calendar' | 'requests' | 'preferences'>('today');
  const [data, setData] = useState<ParentDashboardData | null>(null);
  const [concerns, setConcerns] = useState<ConcernItem[]>([]);
  const [requests, setRequests] = useState<ParentRequestItem[]>([]);
  const [pickups, setPickups] = useState<AuthorizedPickupItem[]>([]);
  const [calendarData, setCalendarData] = useState<CalendarData | null>(null);
  const [calendarMonth, setCalendarMonth] = useState(() => new Date().toISOString().slice(0, 7));

  const [selectedChildId, setSelectedChildId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [intentionDate, setIntentionDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [savingIntention, setSavingIntention] = useState(false);

  const [concernOpen, setConcernOpen] = useState(false);
  const [concernCategory, setConcernCategory] = useState('DELAY_CONCERN');
  const [concernDesc, setConcernDesc] = useState('');
  const [submittingConcern, setSubmittingConcern] = useState(false);

  const [reqForm, setReqForm] = useState({
    request_type: 'TEMP_PICKUP_CHANGE',
    subject: '',
    details: '',
    effective_date: new Date().toISOString().slice(0, 10),
  });
  const [savingReq, setSavingReq] = useState(false);

  const [pkForm, setPkForm] = useState({
    full_name: '',
    relationship: '',
    contact_number: '',
    is_permanent: true,
    valid_from: '',
    valid_until: '',
  });
  const [savingPk, setSavingPk] = useState(false);

  const [prefs, setPrefs] = useState<{ in_app_enabled: boolean; muted_types: string[] }>({
    in_app_enabled: true,
    muted_types: [],
  });
  const [savingPrefs, setSavingPrefs] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dashRes, emRes, reqRes, pkRes, prefRes] = await Promise.all([
        api.get<ParentDashboardData>('/parent/dashboard'),
        api.get<PaginatedResponse<ConcernItem>>('/emergencies'),
        api.get<ParentRequestItem[]>('/parent/requests'),
        api.get<AuthorizedPickupItem[]>('/parent/authorized-pickups'),
        api.get<{ in_app_enabled: boolean; muted_types: string[] }>('/notifications/preferences'),
      ]);
      setData(dashRes.data);
      setConcerns(emRes.data.items || []);
      setRequests(reqRes.data);
      setPickups(pkRes.data);
      setPrefs(prefRes.data);
      if (dashRes.data.children.length > 0 && !selectedChildId) {
        setSelectedChildId(dashRes.data.children[0].student_id);
      }
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [selectedChildId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const loadCalendar = useCallback(async () => {
    if (!selectedChildId) return;
    try {
      const res = await api.get<CalendarData>(`/parent/children/${selectedChildId}/calendar`, {
        params: { month: calendarMonth },
      });
      setCalendarData(res.data);
    } catch {
      // ignore
    }
  }, [selectedChildId, calendarMonth]);

  useEffect(() => {
    if (activeTab === 'calendar' && selectedChildId) {
      loadCalendar();
    }
  }, [activeTab, selectedChildId, loadCalendar]);

  const handleWsEvent = useCallback(
    (msg: Record<string, unknown>) => {
      if (msg.type === 'VEHICLE_LOCATION_UPDATE' && typeof msg.vehicle_id === 'string') {
        const vehId = msg.vehicle_id;
        setData((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            children: prev.children.map((ch) => {
              if (!ch.transport || ch.transport.vehicle?.id !== vehId) return ch;
              return {
                ...ch,
                transport: {
                  ...ch.transport,
                  live_location: {
                    latitude: Number(msg.latitude ?? 0),
                    longitude: Number(msg.longitude ?? 0),
                    speed: Number(msg.speed ?? 0),
                    recorded_at: String(msg.recorded_at ?? new Date().toISOString()),
                    is_stale: false,
                  },
                },
              };
            }),
          };
        });
      } else if (msg.type === 'TRIP_EVENT' || msg.type === 'ATTENDANCE_EVENT' || msg.type === 'EMERGENCY_UPDATE') {
        loadData();
      }
    },
    [loadData],
  );

  const wsStatus = useTrackingSocket(Boolean(data), handleWsEvent);
  const wsConnected = wsStatus === 'connected';

  const handleSetIntention = async (intention: 'BOTH' | 'NONE' | 'MORNING_ONLY' | 'AFTERNOON_ONLY') => {
    if (!selectedChildId) return;
    setSavingIntention(true);
    try {
      await api.put(`/parent/children/${selectedChildId}/intention`, {
        date: intentionDate,
        intention,
      });
      showToast(`Saved travel plan for ${intentionDate}: ${INTENTION_LABELS[intention]}`);
      loadData();
      if (activeTab === 'calendar') loadCalendar();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingIntention(false);
    }
  };

  const handleSubmitConcern = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChildId) return;
    setSubmittingConcern(true);
    try {
      await api.post('/emergencies/concern', {
        student_id: selectedChildId,
        category: concernCategory,
        description: concernDesc,
      });
      showToast('Safety concern submitted to School Administration.');
      setConcernOpen(false);
      setConcernDesc('');
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSubmittingConcern(false);
    }
  };

  const handleCreateRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChildId) return;
    setSavingReq(true);
    try {
      await api.post('/parent/requests', {
        student_id: selectedChildId,
        request_type: reqForm.request_type,
        subject: reqForm.subject,
        details: reqForm.details,
        effective_date: reqForm.effective_date || null,
      });
      showToast('Transport request submitted');
      setReqForm({ ...reqForm, subject: '', details: '' });
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingReq(false);
    }
  };

  const handleCreatePickup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChildId) return;
    setSavingPk(true);
    try {
      await api.post('/parent/authorized-pickups', {
        student_id: selectedChildId,
        ...pkForm,
        valid_from: pkForm.is_permanent ? null : pkForm.valid_from || null,
        valid_until: pkForm.is_permanent ? null : pkForm.valid_until || null,
      });
      showToast('Authorized pickup person submitted for admin approval');
      setPkForm({ full_name: '', relationship: '', contact_number: '', is_permanent: true, valid_from: '', valid_until: '' });
      loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingPk(false);
    }
  };

  const handleSavePrefs = async (nextMuted: string[]) => {
    setSavingPrefs(true);
    try {
      await api.put('/notifications/preferences', {
        in_app_enabled: prefs.in_app_enabled,
        muted_types: nextMuted,
      });
      setPrefs((p) => ({ ...p, muted_types: nextMuted }));
      showToast('Notification preferences updated');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingPrefs(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/');
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 p-4 max-w-4xl mx-auto">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="min-h-screen bg-slate-50 p-4 max-w-4xl mx-auto">
        <ErrorState message={error || 'Failed to load parent portal'} onRetry={loadData} />
      </div>
    );
  }

  const selectedChild = data.children.find((c) => c.student_id === selectedChildId) || data.children[0];
  const t = selectedChild?.transport || null;
  const isAfternoon = t?.active_trip?.trip_type === 'AFTERNOON_DROP';
  const activeRoute = isAfternoon ? t?.afternoon_route || t?.morning_route : t?.morning_route || t?.afternoon_route;

  const markers: MapMarkerItem[] = [];
  if (t) {
    markers.push({
      id: 'school',
      lat: t.school_location.lat,
      lng: t.school_location.lng,
      label: t.school_location.name || 'School',
      type: 'school',
    });
    if (t.morning_stop) {
      markers.push({
        id: 'mstop',
        lat: t.morning_stop.lat,
        lng: t.morning_stop.lng,
        label: `Morning Pickup: ${t.morning_stop.stop_name}`,
        type: 'stop',
      });
    }
    if (t.afternoon_stop && t.afternoon_stop.id !== t.morning_stop?.id) {
      markers.push({
        id: 'astop',
        lat: t.afternoon_stop.lat,
        lng: t.afternoon_stop.lng,
        label: `Afternoon Drop: ${t.afternoon_stop.stop_name}`,
        type: 'stop',
      });
    }
    if (t.live_location) {
      markers.push({
        id: 'bus',
        lat: t.live_location.latitude,
        lng: t.live_location.longitude,
        label: `${t.vehicle?.registration_number || 'Bus'} (${t.live_location.is_stale ? 'STALE' : 'LIVE'})`,
        type: t.live_location.is_stale ? 'bus_stale' : 'bus_moving',
      });
    }
  }

  const childPickups = pickups.filter((p) => p.student_id === selectedChild?.student_id);
  const readableStatus = getReadableTransportStatus(t);

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-navy-950 text-white px-4 py-4 shadow">
        <div className="max-w-4xl mx-auto flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-blue-600 flex items-center justify-center">
              <Bus className="h-5 w-5" />
            </div>
            <div>
              <h1 className="font-bold text-base">SchoolRide Parent</h1>
              <p className="text-xs text-slate-300">{user?.full_name}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                wsConnected ? 'bg-emerald-900/60 text-emerald-300' : 'bg-slate-800 text-slate-300'
              }`}
            >
              {wsConnected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {wsConnected ? 'Live' : 'Offline'}
            </span>
            <NotificationBell />
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-800 px-3 py-1.5 text-xs font-medium hover:bg-navy-700"
            >
              <LogOut className="h-3.5 w-3.5" /> Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto p-4 space-y-5">
        {data.children.length === 0 ? (
          <EmptyState title="No children linked" description="Please contact your school administrator to link your child's record." />
        ) : (
          <>
            {/* Child selector */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex gap-2 overflow-x-auto pb-1">
                {data.children.map((ch) => (
                  <button
                    key={ch.student_id}
                    onClick={() => setSelectedChildId(ch.student_id)}
                    className={`flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold border whitespace-nowrap ${
                      ch.student_id === selectedChild?.student_id
                        ? 'bg-navy-900 text-white border-navy-900 shadow-sm'
                        : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                    }`}
                  >
                    <GraduationCap className="h-4 w-4" />
                    {ch.full_name} ({ch.class_name}-{ch.division})
                  </button>
                ))}
              </div>
            </div>

            {/* Self-service navigation tabs */}
            <div className="flex gap-1.5 overflow-x-auto bg-white p-1.5 rounded-xl border border-slate-200">
              {[
                { id: 'today', label: 'Today & Live', icon: Bus },
                { id: 'calendar', label: 'Calendar & History', icon: Calendar },
                { id: 'requests', label: 'Requests & Pickups', icon: FileText },
                { id: 'preferences', label: 'Preferences', icon: Sliders },
              ].map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    onClick={() => setActiveTab(tab.id as typeof activeTab)}
                    className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold whitespace-nowrap ${
                      active ? 'bg-navy-900 text-white' : 'text-slate-600 hover:bg-slate-100'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" /> {tab.label}
                  </button>
                );
              })}
            </div>

            {activeTab === 'today' && selectedChild && (
              <div className="space-y-4">
                {/* Today's Transport Summary Card */}
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Today&apos;s Transport Status</p>
                      <h2 className="text-lg font-bold text-slate-900 mt-0.5">{selectedChild.full_name}</h2>
                    </div>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 border border-blue-200 px-3 py-1 text-xs font-bold text-blue-800">
                      <CheckCircle2 className="h-3.5 w-3.5" /> {readableStatus}
                    </span>
                  </div>

                  {/* Will Your Child Travel Today? */}
                  <div className="mt-4 pt-4 border-t border-slate-100 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-700">
                        Will {selectedChild.full_name.split(' ')[0]} travel by school bus?
                      </span>
                      <input
                        type="date"
                        min={new Date().toISOString().slice(0, 10)}
                        value={intentionDate}
                        onChange={(e) => setIntentionDate(e.target.value)}
                        className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs"
                      />
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {(
                        [
                          { key: 'BOTH', label: 'Using Both Shifts' },
                          { key: 'MORNING_ONLY', label: 'Morning Only' },
                          { key: 'AFTERNOON_ONLY', label: 'Afternoon Only' },
                          { key: 'NONE', label: 'Not Travelling' },
                        ] as const
                      ).map((opt) => {
                        const isSelected =
                          intentionDate === t?.today_intention?.date && t?.today_intention?.intention === opt.key;
                        return (
                          <button
                            key={opt.key}
                            type="button"
                            disabled={savingIntention}
                            onClick={() => handleSetIntention(opt.key)}
                            className={`rounded-lg border px-2.5 py-2 text-xs font-semibold transition ${
                              isSelected
                                ? 'bg-navy-900 text-white border-navy-900'
                                : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                            }`}
                          >
                            {opt.label}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>

                {!t ? (
                  <EmptyState
                    title="No Transport Allocation Yet"
                    description={`Transportation status: ${selectedChild.transportation_status}. Contact school admin for route assignment.`}
                  />
                ) : (
                  <>
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                        <p className="text-xs text-slate-500">Assigned Vehicle</p>
                        <p className="text-lg font-bold text-slate-900 mt-1">{t.vehicle?.registration_number || 'Unassigned'}</p>
                        <p className="text-xs text-slate-500">{t.vehicle?.vehicle_type}</p>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <StatusBadge status={t.active_trip?.status || 'NO_ACTIVE_TRIP'} />
                          {t.attendance && <StatusBadge status={t.attendance.status} />}
                        </div>
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                        <p className="text-xs text-slate-500">Assigned Driver</p>
                        <p className="text-lg font-bold text-slate-900 mt-1">{t.driver?.full_name || 'Unassigned'}</p>
                        {t.driver?.mobile_number && (
                          <a href={`tel:${t.driver.mobile_number}`} className="inline-flex items-center gap-1.5 text-xs font-medium text-blue-600 mt-2">
                            <Phone className="h-3.5 w-3.5" /> {t.driver.mobile_number}
                          </a>
                        )}
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                        <p className="text-xs text-slate-500 flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" /> Live ETA &amp; Next Stop
                        </p>
                        {t.active_trip && (t.active_trip.status === 'IN_PROGRESS' || t.active_trip.status === 'PAUSED') ? (
                          <div className="mt-1 space-y-1">
                            <p className="text-lg font-bold text-slate-900">
                              {t.eta?.next_stop_eta_seconds !== null && t.eta?.next_stop_eta_seconds !== undefined
                                ? `${Math.max(1, Math.round(t.eta.next_stop_eta_seconds / 60))} min`
                                : 'Calculating...'}
                            </p>
                            <p className="text-xs text-slate-600">{t.active_trip.next_stop?.stop_name || 'En route'}</p>
                            {t.live_location?.is_stale && (
                              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-700">
                                <AlertTriangle className="h-3 w-3" /> Stale GPS
                              </span>
                            )}
                          </div>
                        ) : (
                          <p className="text-xs text-slate-500 mt-2">
                            {t.active_trip?.status === 'COMPLETED' ? 'Trip completed' : 'No active trip right now'}
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                      <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                        <MapPin className="h-4 w-4 text-blue-600" /> Live Bus &amp; Stop Map
                      </h2>
                      <SchoolMap
                        center={
                          t.live_location
                            ? [t.live_location.latitude, t.live_location.longitude]
                            : [t.school_location.lat, t.school_location.lng]
                        }
                        heightClass="h-72"
                        markers={markers}
                        polyline={activeRoute?.polyline_coordinates || []}
                        isApproximateRoute={activeRoute?.is_approximate_route}
                      />
                      {!t.live_location && (
                        <p className="text-xs text-slate-500">
                          Live vehicle coordinates are shown only while the bus is on an active trip.
                        </p>
                      )}
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-2">
                        <h3 className="text-sm font-bold text-slate-900">Morning Pickup</h3>
                        <p className="text-xs text-slate-600">Route: <span className="font-medium text-slate-900">{t.morning_route?.route_name || 'Not assigned'}</span></p>
                        <p className="text-xs text-slate-600">Stop: <span className="font-medium text-slate-900">{t.morning_stop?.stop_name || 'Not assigned'}</span></p>
                      </div>
                      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-2">
                        <h3 className="text-sm font-bold text-slate-900">Afternoon Drop-off</h3>
                        <p className="text-xs text-slate-600">Route: <span className="font-medium text-slate-900">{t.afternoon_route?.route_name || 'Not assigned'}</span></p>
                        <p className="text-xs text-slate-600">Stop: <span className="font-medium text-slate-900">{t.afternoon_stop?.stop_name || 'Not assigned'}</span></p>
                      </div>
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
                    SchoolRide is an operational monitoring platform, not an emergency service. Contact local emergency services directly if immediate physical assistance is required.
                  </p>
                  {concerns.length > 0 && (
                    <div className="divide-y divide-slate-100 text-xs pt-2">
                      {concerns.map((c) => (
                        <div key={c.id} className="py-2 space-y-1">
                          <div className="flex items-center justify-between">
                            <div>
                              <span className="font-semibold text-slate-900">{c.category}</span>
                              {c.description && <span className="text-slate-500"> — {c.description}</span>}
                            </div>
                            <StatusBadge status={c.status} />
                          </div>
                          {c.resolution_notes && (
                            <p className="text-[11px] text-emerald-700">Admin Note: {c.resolution_notes}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {activeTab === 'calendar' && selectedChild && (
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                  <div className="flex items-center justify-between">
                    <h2 className="text-base font-bold text-slate-900">Transport Calendar &amp; Attendance History</h2>
                    <input
                      type="month"
                      value={calendarMonth}
                      onChange={(e) => setCalendarMonth(e.target.value)}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                    />
                  </div>
                  {calendarData ? (
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div>
                        <h3 className="text-xs font-bold uppercase text-slate-500 mb-2">Submitted Travel Intentions</h3>
                        {calendarData.intentions.length === 0 ? (
                          <p className="text-xs text-slate-400">No overrides submitted for this month.</p>
                        ) : (
                          <div className="divide-y divide-slate-100 text-xs">
                            {calendarData.intentions.map((it) => (
                              <div key={it.date} className="py-2 flex items-center justify-between">
                                <span className="font-mono">{it.date}</span>
                                <span className="font-medium text-slate-800">{INTENTION_LABELS[it.intention] || it.intention}</span>
                              </div>
                            ))}
                          </div>
                        )}
                        {calendarData.holidays.length > 0 && (
                          <div className="mt-4">
                            <h3 className="text-xs font-bold uppercase text-slate-500 mb-2">School Holidays</h3>
                            {calendarData.holidays.map((h) => (
                              <div key={h.date} className="text-xs py-1 text-amber-800">
                                {h.date} — {h.title}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                      <div>
                        <h3 className="text-xs font-bold uppercase text-slate-500 mb-2">Attendance History</h3>
                        {calendarData.attendance_history.length === 0 ? (
                          <p className="text-xs text-slate-400">No trip attendance recorded in {calendarMonth}.</p>
                        ) : (
                          <div className="divide-y divide-slate-100 text-xs">
                            {calendarData.attendance_history.map((att, idx) => (
                              <div key={idx} className="py-2 flex items-center justify-between">
                                <div>
                                  <span className="font-mono">{att.date}</span> · {att.trip_type}
                                </div>
                                <StatusBadge status={att.status} />
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">Loading calendar...</p>
                  )}
                </div>
              </div>
            )}

            {activeTab === 'requests' && selectedChild && (
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                  <h2 className="text-base font-bold text-slate-900">Transport Requests &amp; Feedback</h2>
                  <form onSubmit={handleCreateRequest} className="space-y-3">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <select
                        value={reqForm.request_type}
                        onChange={(e) => setReqForm({ ...reqForm, request_type: e.target.value })}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      >
                        <option value="TEMP_PICKUP_CHANGE">Temporary Pickup Change</option>
                        <option value="TEMP_DROP_CHANGE">Temporary Drop-off Change</option>
                        <option value="TRANSPORT_REQUIREMENT_CHANGE">Transport Requirement Change</option>
                        <option value="CONTACT_CORRECTION">Contact Correction</option>
                        <option value="DELAY_ISSUE">Report Delay Issue</option>
                        <option value="ATTENDANCE_DISPUTE">Report Incorrect Attendance</option>
                        <option value="FEEDBACK_SUPPORT">General Support / Feedback</option>
                      </select>
                      <input
                        type="date"
                        value={reqForm.effective_date}
                        onChange={(e) => setReqForm({ ...reqForm, effective_date: e.target.value })}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                    <input
                      required
                      minLength={3}
                      placeholder="Subject"
                      value={reqForm.subject}
                      onChange={(e) => setReqForm({ ...reqForm, subject: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                    <textarea
                      required
                      minLength={5}
                      rows={2}
                      placeholder="Describe your request..."
                      value={reqForm.details}
                      onChange={(e) => setReqForm({ ...reqForm, details: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                    <button
                      type="submit"
                      disabled={savingReq}
                      className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white"
                    >
                      {savingReq ? 'Submitting...' : 'Submit Request'}
                    </button>
                  </form>

                  <div className="divide-y divide-slate-100 text-xs pt-2">
                    {requests.map((r) => (
                      <div key={r.id} className="py-2.5 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-slate-900">{r.subject}</span>
                          <StatusBadge status={r.status} />
                        </div>
                        <p className="text-slate-600">{r.details}</p>
                        {r.admin_notes && <p className="text-blue-700">Admin: {r.admin_notes}</p>}
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                  <h2 className="text-base font-bold text-slate-900 flex items-center gap-1.5">
                    <UserCheck className="h-4 w-4 text-blue-600" /> Authorized Pickup Persons
                  </h2>
                  <p className="text-[11px] text-slate-500">
                    Registered persons require school admin approval. Drivers verify government ID and contact number in person.
                  </p>
                  <form onSubmit={handleCreatePickup} className="space-y-3">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <input
                        required
                        placeholder="Full Name *"
                        value={pkForm.full_name}
                        onChange={(e) => setPkForm({ ...pkForm, full_name: e.target.value })}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                      <input
                        required
                        placeholder="Relationship (e.g. Uncle) *"
                        value={pkForm.relationship}
                        onChange={(e) => setPkForm({ ...pkForm, relationship: e.target.value })}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                      <input
                        required
                        placeholder="Contact Number *"
                        value={pkForm.contact_number}
                        onChange={(e) => setPkForm({ ...pkForm, contact_number: e.target.value })}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                      <label className="flex items-center gap-2 text-xs text-slate-700 px-2">
                        <input
                          type="checkbox"
                          checked={pkForm.is_permanent}
                          onChange={(e) => setPkForm({ ...pkForm, is_permanent: e.target.checked })}
                        />
                        Permanent Authorization
                      </label>
                    </div>
                    {!pkForm.is_permanent && (
                      <div className="grid gap-2 sm:grid-cols-2">
                        <input type="date" value={pkForm.valid_from} onChange={(e) => setPkForm({ ...pkForm, valid_from: e.target.value })} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs" />
                        <input type="date" value={pkForm.valid_until} onChange={(e) => setPkForm({ ...pkForm, valid_until: e.target.value })} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs" />
                      </div>
                    )}
                    <button
                      type="submit"
                      disabled={savingPk}
                      className="rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white"
                    >
                      {savingPk ? 'Adding...' : 'Add Authorized Person'}
                    </button>
                  </form>

                  <div className="divide-y divide-slate-100 text-xs pt-2">
                    {childPickups.map((pk) => (
                      <div key={pk.id} className="py-2 flex items-center justify-between gap-2">
                        <div>
                          <div className="font-semibold text-slate-900">
                            {pk.full_name} ({pk.relationship})
                          </div>
                          <div className="text-slate-500">{pk.contact_number}</div>
                        </div>
                        <div className="flex items-center gap-2">
                          <StatusBadge status={pk.status} />
                          <button
                            onClick={async () => {
                              await api.delete(`/parent/authorized-pickups/${pk.id}`);
                              loadData();
                            }}
                            className="text-rose-600 hover:text-rose-800"
                            title="Remove"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {activeTab === 'preferences' && (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                <h2 className="text-base font-bold text-slate-900">Notification Preferences</h2>
                <p className="text-xs text-slate-500">
                  Critical safety and emergency alerts (SOS, route deviation, emergencies) are always delivered and cannot be muted.
                </p>
                <div className="space-y-2 text-xs">
                  {['TRIP_STARTED', 'BUS_APPROACHING', 'STUDENT_BOARDED', 'STUDENT_DROPPED_OFF', 'TRIP_COMPLETED'].map((tKey) => {
                    const muted = prefs.muted_types.includes(tKey);
                    return (
                      <label key={tKey} className="flex items-center justify-between p-2.5 rounded-lg border border-slate-200">
                        <span className="font-medium text-slate-800">{tKey.replace(/_/g, ' ')}</span>
                        <input
                          type="checkbox"
                          disabled={savingPrefs}
                          checked={!muted}
                          onChange={() => {
                            const nextMuted = muted
                              ? prefs.muted_types.filter((m) => m !== tKey)
                              : [...prefs.muted_types, tKey];
                            handleSavePrefs(nextMuted);
                          }}
                        />
                      </label>
                    );
                  })}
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

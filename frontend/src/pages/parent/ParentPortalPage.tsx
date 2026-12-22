import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Bell,
  Bus,
  Calendar,
  CheckCircle2,
  Clock,
  FileText,
  GraduationCap,
  Home,
  KeyRound,
  LogOut,
  MapPin,
  Navigation,
  Phone,
  ShieldAlert,
  Sliders,
  Trash2,
  User,
  UserCheck,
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
import { PaginatedResponse, TripETA } from '../../types';

interface ChildTransport {
  vehicle: { id: string; registration_number: string; vehicle_type: string } | null;
  driver: { id: string; full_name: string; mobile_number?: string } | null;
  morning_route: { id: string; route_name: string; polyline_coordinates?: [number, number][]; is_approximate_route?: boolean } | null;
  afternoon_route: { id: string; route_name: string; polyline_coordinates?: [number, number][]; is_approximate_route?: boolean } | null;
  morning_stop: { id: string; stop_name: string; address: string; lat: number; lng: number } | null;
  afternoon_stop: { id: string; stop_name: string; address: string; lat: number; lng: number } | null;
  school_location: { lat: number; lng: number; name?: string };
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
  created_at: string;
}

interface ParentRequestItem {
  id: string;
  student_id: string;
  request_type: string;
  subject: string;
  details: string;
  effective_date?: string;
  status: string;
  admin_note?: string;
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
  admin_note?: string;
}

interface CalendarData {
  month: string;
  intentions: Array<{ id: string; date: string; intention: string; reason?: string | null }>;
  holidays: Array<{ date: string; title: string; is_holiday: boolean }>;
  attendance_history: Array<{ date: string; trip_type: string; status: string; stop_name?: string | null }>;
}

interface NotificationItem {
  id: string;
  notification_type: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

type ParentTab = 'home' | 'tracking' | 'attendance' | 'notifications' | 'profile';

function humanAttendanceStatus(status?: string, tripStatus?: string): string {
  switch (status) {
    case 'NOT_EXPECTED':
      return 'Not expected today';
    case 'EXPECTED':
      return tripStatus === 'IN_PROGRESS' ? 'Waiting for boarding' : 'Expected to travel';
    case 'BOARDED':
      return 'Boarded';
    case 'DROPPED_OFF':
      return 'Reached destination';
    case 'NOT_BOARDED':
      return 'Not boarded (bus departed)';
    case 'ABSENT':
      return 'Marked not travelling';
    case 'EXCEPTION':
      return 'Attendance corrected by school';
    default:
      return tripStatus === 'COMPLETED' ? 'Trip completed' : 'Expected to travel';
  }
}

function getFreshnessInfo(liveLoc?: ChildTransport['live_location']) {
  if (!liveLoc) {
    return {
      label: 'GPS UNAVAILABLE',
      cls: 'bg-slate-100 text-slate-700 border-slate-200',
      detail: 'Live bus coordinates are unavailable right now.',
    };
  }
  const recMs = new Date(liveLoc.recorded_at).getTime();
  const ageSec = Number.isFinite(recMs) ? Math.max(0, Math.round((Date.now() - recMs) / 1000)) : 999;
  if (liveLoc.is_stale || ageSec > 120) {
    return {
      label: 'STALE LOCATION',
      cls: 'bg-amber-100 text-amber-800 border-amber-200',
      detail: `Last GPS update was ${Math.max(1, Math.round(ageSec / 60))} min ago. Location may not reflect current position.`,
    };
  }
  if (ageSec > 60) {
    return {
      label: 'RECENT UPDATE',
      cls: 'bg-blue-50 text-blue-800 border-blue-200',
      detail: `Updated ${ageSec}s ago.`,
    };
  }
  return {
    label: 'LIVE',
    cls: 'bg-emerald-100 text-emerald-800 border-emerald-200',
    detail: `Live GPS updated ${ageSec}s ago.`,
  };
}

export const ParentPortalPage: React.FC = () => {
  const { user, logout } = useAuth();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const mountedRef = useRef(true);

  const [activeTab, setActiveTab] = useState<ParentTab>('home');
  const [data, setData] = useState<ParentDashboardData | null>(null);
  const [concerns, setConcerns] = useState<ConcernItem[]>([]);
  const [requests, setRequests] = useState<ParentRequestItem[]>([]);
  const [pickups, setPickups] = useState<AuthorizedPickupItem[]>([]);
  const [announcements, setAnnouncements] = useState<Array<{ id: string; title: string; message: string; category: string; created_at: string }>>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [calendarData, setCalendarData] = useState<CalendarData | null>(null);
  const [calendarMonth, setCalendarMonth] = useState(() => new Date().toISOString().slice(0, 7));

  const [selectedChildId, setSelectedChildId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [intentionDate, setIntentionDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [intentionFeedback, setIntentionFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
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

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadNotifications = useCallback(async () => {
    try {
      const nRes = await api.get<PaginatedResponse<NotificationItem>>('/notifications', { params: { page: 1, page_size: 30 } });
      if (mountedRef.current) setNotifications(nRes.data.items || []);
    } catch {
      // ignore transient notification errors
    }
  }, []);

  const loadData = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const [dashRes, emRes, reqRes, pkRes, prefRes, annRes, notifRes] = await Promise.all([
        api.get<ParentDashboardData>('/parent/dashboard'),
        api.get<PaginatedResponse<ConcernItem>>('/emergencies'),
        api.get<ParentRequestItem[]>('/parent/requests'),
        api.get<AuthorizedPickupItem[]>('/parent/authorized-pickups'),
        api.get<{ in_app_enabled: boolean; muted_types: string[] }>('/notifications/preferences'),
        api.get<{ items: Array<{ id: string; title: string; message: string; category: string; created_at: string }> }>('/announcements').catch(() => ({ data: { items: [] } })),
        api.get<PaginatedResponse<NotificationItem>>('/notifications', { params: { page: 1, page_size: 30 } }).catch(() => ({ data: { items: [] } })),
      ]);
      if (!mountedRef.current) return;
      setData(dashRes.data);
      setConcerns(emRes.data.items || []);
      setRequests(reqRes.data);
      setPickups(pkRes.data);
      setPrefs(prefRes.data);
      setAnnouncements(annRes.data.items || []);
      setNotifications(notifRes.data.items || []);
      if (dashRes.data.children.length > 0) {
        setSelectedChildId((prev) => prev || dashRes.data.children[0].student_id);
      }
    } catch (err) {
      if (mountedRef.current) setError(extractErrorMessage(err));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  const loadCalendar = useCallback(async (studentId: string, month: string) => {
    if (!studentId) return;
    try {
      const res = await api.get<CalendarData>(`/parent/children/${studentId}/calendar`, { params: { month } });
      if (mountedRef.current) setCalendarData(res.data);
    } catch {
      // ignore calendar load failures
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (activeTab === 'attendance' && selectedChildId) {
      loadCalendar(selectedChildId, calendarMonth);
    }
  }, [activeTab, selectedChildId, calendarMonth, loadCalendar]);

  const wsStatus = useTrackingSocket(Boolean(user), (msg) => {
    if (msg.type === 'VEHICLE_LOCATION_UPDATE') {
      const vId = String(msg.vehicle_id || '');
      const loc = msg.location as Record<string, unknown> | undefined;
      const eta = msg.eta as TripETA | undefined;
      if (!loc) return;
      setData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          children: prev.children.map((ch) => {
            if (ch.transport?.vehicle?.id !== vId) return ch;
            return {
              ...ch,
              transport: {
                ...ch.transport,
                live_location: {
                  latitude: Number(loc.latitude),
                  longitude: Number(loc.longitude),
                  speed: Number(loc.speed || 0),
                  recorded_at: String(loc.recorded_at ?? new Date().toISOString()),
                  is_stale: false,
                },
                eta: eta || ch.transport.eta,
              },
            };
          }),
        };
      });
    } else if (msg.type === 'NOTIFICATION_CREATED') {
      loadNotifications();
      // Refresh dashboard silently on attendance/trip lifecycle updates, not on every GPS frame
      loadData(true);
    } else if (msg.type === 'EMERGENCY_UPDATE') {
      api.get<PaginatedResponse<ConcernItem>>('/emergencies').then((r) => {
        if (mountedRef.current) setConcerns(r.data.items || []);
      }).catch(() => {});
    }
  });

  const selectedChild = useMemo(
    () => data?.children.find((c) => c.student_id === selectedChildId) || data?.children[0] || null,
    [data, selectedChildId]
  );

  const handleSetIntention = async (intention: 'BOTH' | 'NONE' | 'MORNING_ONLY' | 'AFTERNOON_ONLY') => {
    if (!selectedChild || savingIntention) return;
    setSavingIntention(true);
    setIntentionFeedback(null);
    try {
      await api.put(`/parent/children/${selectedChild.student_id}/intention`, {
        date: intentionDate,
        intention,
      });
      const msg = `Travel preference updated for ${intentionDate}`;
      setIntentionFeedback({ type: 'success', text: msg });
      showToast(msg, 'success');
      await loadData(true);
      if (activeTab === 'attendance') loadCalendar(selectedChild.student_id, calendarMonth);
    } catch (err) {
      const msg = extractErrorMessage(err);
      setIntentionFeedback({ type: 'error', text: msg });
      showToast(msg, 'error');
    } finally {
      setSavingIntention(false);
    }
  };

  const handleCreateRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChild || savingReq) return;
    setSavingReq(true);
    try {
      await api.post('/parent/requests', {
        student_id: selectedChild.student_id,
        ...reqForm,
      });
      showToast('Request submitted to school administration');
      setReqForm({ request_type: 'TEMP_PICKUP_CHANGE', subject: '', details: '', effective_date: new Date().toISOString().slice(0, 10) });
      await loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingReq(false);
    }
  };

  const handleCancelRequest = async (reqId: string) => {
    try {
      await api.post(`/parent/requests/${reqId}/cancel`);
      showToast('Request cancelled');
      await loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleAddPickup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChild || savingPk) return;
    setSavingPk(true);
    try {
      await api.post('/parent/authorized-pickups', {
        student_id: selectedChild.student_id,
        full_name: pkForm.full_name,
        relationship: pkForm.relationship,
        contact_number: pkForm.contact_number,
        is_permanent: pkForm.is_permanent,
        valid_from: pkForm.is_permanent ? null : pkForm.valid_from || null,
        valid_until: pkForm.is_permanent ? null : pkForm.valid_until || null,
      });
      showToast('Authorized pickup submitted for school approval');
      setPkForm({ full_name: '', relationship: '', contact_number: '', is_permanent: true, valid_from: '', valid_until: '' });
      await loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingPk(false);
    }
  };

  const handleDeletePickup = async (id: string) => {
    try {
      await api.delete(`/parent/authorized-pickups/${id}`);
      showToast('Authorized pickup removed');
      await loadData();
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    }
  };

  const handleMarkNotifRead = async (id: string) => {
    try {
      await api.post(`/notifications/${id}/read`);
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    } catch {
      // ignore
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await api.post('/notifications/read-all');
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      showToast('All notifications marked as read');
    } catch {
      showToast('Failed to mark notifications read', 'error');
    }
  };

  const handleToggleMute = async (type: string) => {
    setSavingPrefs(true);
    try {
      const nextMuted = prefs.muted_types.includes(type)
        ? prefs.muted_types.filter((x) => x !== type)
        : [...prefs.muted_types, type];
      const res = await api.put('/notifications/preferences', { muted_types: nextMuted });
      setPrefs(res.data);
      showToast('Notification preferences updated');
    } catch (err) {
      showToast(extractErrorMessage(err), 'error');
    } finally {
      setSavingPrefs(false);
    }
  };

  const handleSubmitConcern = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedChild || submittingConcern) return;
    setSubmittingConcern(true);
    try {
      await api.post('/emergencies/concern', {
        student_id: selectedChild.student_id,
        category: concernCategory,
        description: concernDesc || null,
      });
      setConcernOpen(false);
      setConcernDesc('');
      showToast('Your concern has been sent to the school transport team', 'warning');
      await loadData();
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

  const t = selectedChild?.transport;
  const activeRoute = t?.active_trip?.trip_type === 'AFTERNOON_DROP' ? t?.afternoon_route : t?.morning_route || t?.afternoon_route;
  const freshness = getFreshnessInfo(t?.live_location);
  const unreadNotifCount = notifications.filter((n) => !n.is_read).length;

  const markers: MapMarkerItem[] = useMemo(() => {
    if (!t) return [];
    const list: MapMarkerItem[] = [
      { id: 'school', lat: t.school_location.lat, lng: t.school_location.lng, label: t.school_location.name || 'School', type: 'school' },
    ];
    if (t.morning_stop) {
      list.push({ id: 'mstop', lat: t.morning_stop.lat, lng: t.morning_stop.lng, label: `Morning Stop: ${t.morning_stop.stop_name}`, type: 'stop' });
    }
    if (t.afternoon_stop && t.afternoon_stop.id !== t.morning_stop?.id) {
      list.push({ id: 'astop', lat: t.afternoon_stop.lat, lng: t.afternoon_stop.lng, label: `Afternoon Stop: ${t.afternoon_stop.stop_name}`, type: 'stop' });
    }
    if (t.live_location) {
      list.push({
        id: 'bus',
        lat: t.live_location.latitude,
        lng: t.live_location.longitude,
        label: `Bus ${t.vehicle?.registration_number || ''}`,
        sublabel: t.live_location.is_stale ? 'Stale GPS' : `${Math.round(t.live_location.speed)} km/h`,
        type: t.live_location.is_stale ? 'bus_stale' : t.live_location.speed >= 5 ? 'bus_moving' : 'bus_stationary',
      });
    }
    return list;
  }, [t]);

  const readableStatus = humanAttendanceStatus(t?.attendance?.status, t?.active_trip?.status);
  const etaMinutes = t?.eta?.next_stop_eta_seconds != null ? Math.max(1, Math.round(t.eta.next_stop_eta_seconds / 60)) : null;

  const journeyHeadline = !t
    ? 'No school bus assigned yet'
    : t.today_intention?.intention === 'NONE' || t.attendance?.status === 'NOT_EXPECTED'
    ? 'Not scheduled to travel by bus today'
    : t.attendance?.status === 'BOARDED'
    ? 'Your child is safely on the bus'
    : t.attendance?.status === 'DROPPED_OFF'
    ? 'Your child has reached their destination'
    : t.active_trip?.status === 'COMPLETED'
    ? 'Today’s trip is completed'
    : t.active_trip?.status === 'IN_PROGRESS' && etaMinutes != null
    ? `Estimated arrival at ${t.eta?.next_stop_name || 'your stop'} in ${etaMinutes} min`
    : t.active_trip?.status === 'IN_PROGRESS'
    ? 'Bus is on the way'
    : 'Bus trip has not started yet';

  const childRequests = requests.filter((r) => r.student_id === selectedChild?.student_id);
  const childPickups = pickups.filter((p) => p.student_id === selectedChild?.student_id);

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 p-6 max-w-4xl mx-auto">
        <LoadingSkeleton rows={6} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="min-h-screen bg-slate-50 p-6 max-w-4xl mx-auto">
        <ErrorState message={error || 'Unable to load parent portal'} onRetry={loadData} />
      </div>
    );
  }

  const navItems: Array<{ id: ParentTab; label: string; icon: React.ComponentType<{ className?: string }>; badge?: number }> = [
    { id: 'home', label: 'Home', icon: Home },
    { id: 'tracking', label: 'Live Map', icon: Navigation },
    { id: 'attendance', label: 'Attendance', icon: Calendar },
    { id: 'notifications', label: 'Alerts', icon: Bell, badge: unreadNotifCount },
    { id: 'profile', label: 'Profile', icon: User },
  ];

  return (
    <div className="min-h-screen bg-slate-50 pb-24 sm:pb-8">
      <header className="sticky top-0 z-30 bg-navy-900 text-white px-4 py-3 shadow-sm">
        <div className="max-w-4xl mx-auto flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="h-9 w-9 rounded-xl bg-blue-600 flex items-center justify-center shrink-0">
              <Bus className="h-5 w-5 text-white" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-bold leading-tight truncate">SchoolRide Parent</div>
              <div className="text-[11px] text-slate-300 truncate">
                {user?.school_name || 'School Transport'} · {data.parent.full_name}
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
              {wsStatus === 'connected' ? 'Live' : 'Offline'}
            </span>
            <NotificationBell />
            <button
              onClick={handleLogout}
              className="hidden sm:inline-flex items-center gap-1.5 rounded-lg bg-navy-800 px-3 py-1.5 text-xs font-medium hover:bg-navy-700"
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
            {/* Child switcher */}
            <div className="flex gap-2 overflow-x-auto pb-1" role="tablist" aria-label="Select child">
              {data.children.map((ch) => (
                <button
                  key={ch.student_id}
                  onClick={() => setSelectedChildId(ch.student_id)}
                  className={`flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold border whitespace-nowrap transition-colors ${
                    ch.student_id === selectedChild?.student_id
                      ? 'bg-navy-900 text-white border-navy-900 shadow-sm'
                      : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-100'
                  }`}
                >
                  <GraduationCap className="h-4 w-4 shrink-0" />
                  {ch.full_name} ({ch.class_name}-{ch.division})
                </button>
              ))}
            </div>

            {/* Desktop tab bar */}
            <div className="hidden sm:flex gap-1.5 bg-white p-1.5 rounded-xl border border-slate-200">
              {navItems.map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    onClick={() => setActiveTab(tab.id)}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold whitespace-nowrap ${
                      active ? 'bg-navy-900 text-white' : 'text-slate-600 hover:bg-slate-100'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" /> {tab.label}
                    {tab.badge ? (
                      <span className="rounded-full bg-red-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        {tab.badge}
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </div>

            {/* HOME TAB */}
            {activeTab === 'home' && selectedChild && (
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Today&apos;s Journey</p>
                      <h2 className="text-xl font-bold text-slate-900 mt-0.5">{selectedChild.full_name}</h2>
                    </div>
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 border border-blue-200 px-3 py-1 text-xs font-bold text-blue-800">
                      <CheckCircle2 className="h-3.5 w-3.5" /> {readableStatus}
                    </span>
                  </div>

                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="text-base font-bold text-slate-900">{journeyHeadline}</div>
                      <div className="text-xs text-slate-600">{freshness.detail}</div>
                    </div>
                    <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${freshness.cls}`}>
                      {freshness.label}
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <button
                      onClick={() => setActiveTab('tracking')}
                      className="inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold text-white hover:bg-blue-700"
                    >
                      <Navigation className="h-4 w-4" /> Track Live Bus
                    </button>
                    <button
                      onClick={() => setActiveTab('attendance')}
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-slate-800 hover:bg-slate-50"
                    >
                      <Calendar className="h-4 w-4" /> Travel &amp; Absence
                    </button>
                    <button
                      onClick={() => setConcernOpen(true)}
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-900 hover:bg-amber-100"
                    >
                      <ShieldAlert className="h-4 w-4 text-amber-600" /> Report Concern
                    </button>
                  </div>
                </div>

                {t ? (
                  <div className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
                        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">Assigned Bus &amp; Driver</div>
                        <div className="text-base font-bold text-slate-900">{t.vehicle?.registration_number || 'Unassigned'}</div>
                        <div className="text-sm text-slate-700">Driver: {t.driver?.full_name || 'Pending'}</div>
                        {t.driver?.mobile_number && (
                          <a href={`tel:${t.driver.mobile_number}`} className="inline-flex items-center gap-1.5 text-xs font-semibold text-blue-600 hover:underline">
                            <Phone className="h-3.5 w-3.5" /> {t.driver.mobile_number}
                          </a>
                        )}
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">Active Trip</span>
                          {t.active_trip && <StatusBadge status={t.active_trip.status} />}
                        </div>
                        {t.active_trip ? (
                          <div className="space-y-1 text-sm">
                            <div className="font-semibold text-slate-900">
                              {t.active_trip.trip_type === 'MORNING_PICKUP' ? 'Morning Pickup' : 'Afternoon Drop-off'}
                            </div>
                            {t.eta?.next_stop_name && (
                              <div className="text-xs text-slate-600 flex items-center gap-1">
                                <Clock className="h-3.5 w-3.5 text-blue-600" />
                                Next Stop: {t.eta.next_stop_name}
                                {etaMinutes != null ? ` (~${etaMinutes} min)` : ''}
                              </div>
                            )}
                          </div>
                        ) : (
                          <p className="text-sm text-slate-500">No active trip right now</p>
                        )}
                      </div>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                        <div className="text-xs font-semibold uppercase text-slate-400">Morning Pickup</div>
                        <div className="font-semibold text-slate-900 mt-1">{t.morning_route?.route_name || 'Not assigned'}</div>
                        <div className="text-xs text-slate-600 mt-0.5">{t.morning_stop?.stop_name || 'No stop selected'}</div>
                      </div>
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                        <div className="text-xs font-semibold uppercase text-slate-400">Afternoon Drop-off</div>
                        <div className="font-semibold text-slate-900 mt-1">{t.afternoon_route?.route_name || 'Not assigned'}</div>
                        <div className="text-xs text-slate-600 mt-0.5">{t.afternoon_stop?.stop_name || 'No stop selected'}</div>
                      </div>
                    </div>

                    {/* Preview map right on Home for immediate parent confidence */}
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm space-y-2.5">
                      <div className="flex items-center justify-between">
                        <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                          <MapPin className="h-4 w-4 text-blue-600" /> Live Bus Location
                        </h3>
                        <button onClick={() => setActiveTab('tracking')} className="text-xs font-semibold text-blue-600 hover:underline">
                          Full Map &amp; Stops →
                        </button>
                      </div>
                      <SchoolMap
                        center={t.live_location ? [t.live_location.latitude, t.live_location.longitude] : [t.school_location.lat, t.school_location.lng]}
                        heightClass="h-64"
                        markers={markers}
                        polyline={activeRoute?.polyline_coordinates || []}
                        isApproximateRoute={activeRoute?.is_approximate_route}
                        ariaLabel="Child school bus live location map"
                      />
                    </div>
                  </div>
                ) : (
                  <EmptyState title="No school bus assigned" description="Your child is currently marked as not requiring school transport." />
                )}
              </div>
            )}

            {/* LIVE TRACKING TAB */}
            {activeTab === 'tracking' && selectedChild && (
              <div className="space-y-4">
                {t ? (
                  <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                          <Navigation className="h-4 w-4 text-blue-600" /> Live Tracking — {selectedChild.full_name}
                        </h2>
                        <p className="text-xs text-slate-500">
                          Bus {t.vehicle?.registration_number || 'Unassigned'} · Driver {t.driver?.full_name || 'Pending'}
                        </p>
                      </div>
                      <span className={`rounded-full border px-3 py-1 text-xs font-bold ${freshness.cls}`}>
                        {freshness.label}
                      </span>
                    </div>

                    <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 text-sm text-slate-800 space-y-1">
                      <div className="font-semibold">{journeyHeadline}</div>
                      <div className="text-xs text-slate-600">
                        {freshness.detail}
                        {t.live_location?.recorded_at ? ` (${new Date(t.live_location.recorded_at).toLocaleTimeString()})` : ''}
                      </div>
                    </div>

                    <SchoolMap
                      center={t.live_location ? [t.live_location.latitude, t.live_location.longitude] : [t.school_location.lat, t.school_location.lng]}
                      heightClass="h-80 sm:h-96"
                      markers={markers}
                      polyline={activeRoute?.polyline_coordinates || []}
                      isApproximateRoute={activeRoute?.is_approximate_route}
                      ariaLabel="Live bus tracking map"
                    />

                    {t.eta?.stops && t.eta.stops.length > 0 && (
                      <div className="space-y-2">
                        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Route Stop Progress</h3>
                        <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
                          {t.eta.stops.map((st) => (
                            <div key={st.stop_id} className="flex items-center justify-between px-3.5 py-2.5 text-sm">
                              <span className="font-medium text-slate-800">{st.sequence_number}. {st.stop_name}</span>
                              <span className="text-xs text-slate-500">
                                {st.status === 'COMPLETED'
                                  ? 'Passed'
                                  : st.eta_seconds != null
                                  ? `~${Math.max(1, Math.round(st.eta_seconds / 60))} min`
                                  : st.status}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <EmptyState title="No active route" description="Live tracking will appear once your child is assigned to a school bus route." />
                )}
              </div>
            )}

            {/* ATTENDANCE & REQUESTS TAB */}
            {activeTab === 'attendance' && selectedChild && (
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-base font-bold text-slate-900">Daily Travel Intention</h2>
                      <p className="text-xs text-slate-500">Let the driver know if your child will not ride the bus. Changes are locked after boarding or cutoff.</p>
                    </div>
                    <input
                      type="date"
                      value={intentionDate}
                      min={new Date().toISOString().slice(0, 10)}
                      onChange={(e) => setIntentionDate(e.target.value)}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    {[
                      { val: 'BOTH' as const, label: 'Both Trips' },
                      { val: 'MORNING_ONLY' as const, label: 'Morning Only' },
                      { val: 'AFTERNOON_ONLY' as const, label: 'Afternoon Only' },
                      { val: 'NONE' as const, label: 'Not Travelling Today' },
                    ].map((opt) => {
                      const isSelected = t?.today_intention?.date === intentionDate && t?.today_intention?.intention === opt.val;
                      return (
                        <button
                          key={opt.val}
                          disabled={savingIntention}
                          onClick={() => handleSetIntention(opt.val)}
                          className={`rounded-xl border px-3 py-2.5 text-xs font-semibold transition-colors ${
                            isSelected
                              ? opt.val === 'NONE'
                                ? 'bg-amber-600 text-white border-amber-600'
                                : 'bg-blue-600 text-white border-blue-600'
                              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>
                  {intentionFeedback && (
                    <div
                      className={`rounded-xl px-3 py-2 text-xs font-medium ${
                        intentionFeedback.type === 'success' ? 'bg-emerald-50 text-emerald-800 border border-emerald-200' : 'bg-red-50 text-red-800 border border-red-200'
                      }`}
                    >
                      {intentionFeedback.text}
                    </div>
                  )}
                </div>

                {/* Calendar */}
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-base font-bold text-slate-900">Transport Calendar &amp; History</h2>
                      <p className="text-xs text-slate-500">School working days, holidays, and trip attendance records</p>
                    </div>
                    <input
                      type="month"
                      value={calendarMonth}
                      onChange={(e) => setCalendarMonth(e.target.value)}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                    />
                  </div>
                  {calendarData ? (
                    <div className="grid gap-4 md:grid-cols-3">
                      <div className="rounded-xl border border-slate-200 p-3.5 space-y-2">
                        <h3 className="text-xs font-bold uppercase text-slate-500">Submitted Travel Intentions</h3>
                        {(calendarData.intentions || []).length === 0 ? (
                          <p className="text-xs text-slate-400">No overrides submitted this month.</p>
                        ) : (
                          (calendarData.intentions || []).map((it) => (
                            <div key={it.id} className="flex items-center justify-between text-xs border-b last:border-b-0 border-slate-100 pb-1.5">
                              <span className="font-semibold text-slate-800">{it.date}</span>
                              <StatusBadge status={it.intention} />
                            </div>
                          ))
                        )}
                      </div>
                      <div className="rounded-xl border border-slate-200 p-3.5 space-y-2">
                        <h3 className="text-xs font-bold uppercase text-slate-500">School Calendar Events</h3>
                        {(calendarData.holidays || []).length === 0 ? (
                          <p className="text-xs text-slate-400">No holidays recorded this month.</p>
                        ) : (
                          (calendarData.holidays || []).map((h, i) => (
                            <div key={i} className="flex items-center justify-between text-xs border-b last:border-b-0 border-slate-100 pb-1.5">
                              <span className="font-semibold text-slate-800">{h.date}</span>
                              <span className="text-slate-600 truncate max-w-[140px]">{h.title}</span>
                            </div>
                          ))
                        )}
                      </div>
                      <div className="rounded-xl border border-slate-200 p-3.5 space-y-2">
                        <h3 className="text-xs font-bold uppercase text-slate-500">Attendance History</h3>
                        {(calendarData.attendance_history || []).length === 0 ? (
                          <p className="text-xs text-slate-400">No trip attendance recorded this month.</p>
                        ) : (
                          (calendarData.attendance_history || []).map((att, i) => (
                            <div key={i} className="flex items-center justify-between text-xs border-b last:border-b-0 border-slate-100 pb-1.5">
                              <span className="font-semibold text-slate-800">
                                {att.date} ({att.trip_type === 'MORNING_PICKUP' ? 'AM' : 'PM'})
                              </span>
                              <StatusBadge status={att.status} />
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  ) : (
                    <LoadingSkeleton rows={3} />
                  )}
                </div>

                {/* Requests & Authorized Pickups */}
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                    <h2 className="text-base font-bold text-slate-900">Transport Change Request</h2>
                    <form onSubmit={handleCreateRequest} className="space-y-3">
                      <select
                        value={reqForm.request_type}
                        onChange={(e) => setReqForm((f) => ({ ...f, request_type: e.target.value }))}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      >
                        <option value="TEMP_PICKUP_CHANGE">Temporary Pickup / Stop Change</option>
                        <option value="STOP_CHANGE">Permanent Stop Change</option>
                        <option value="PAUSE_TRANSPORT">Temporary Transport Pause</option>
                        <option value="GENERAL_SUPPORT">General Transport Inquiry</option>
                      </select>
                      <input
                        required
                        placeholder="Short subject..."
                        value={reqForm.subject}
                        onChange={(e) => setReqForm((f) => ({ ...f, subject: e.target.value }))}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                      <textarea
                        required
                        rows={2}
                        placeholder="Details for school transport admin..."
                        value={reqForm.details}
                        onChange={(e) => setReqForm((f) => ({ ...f, details: e.target.value }))}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                      <button
                        type="submit"
                        disabled={savingReq}
                        className="w-full rounded-xl bg-navy-900 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
                      >
                        {savingReq ? 'Submitting...' : 'Submit Request'}
                      </button>
                    </form>
                    <div className="space-y-2 pt-2 border-t border-slate-100">
                      {childRequests.map((r) => (
                        <div key={r.id} className="rounded-xl border border-slate-200 p-3 text-xs space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-bold text-slate-800">{r.subject}</span>
                            <StatusBadge status={r.status} />
                          </div>
                          <div className="text-slate-600">{r.details}</div>
                          {r.status === 'PENDING' && (
                            <button onClick={() => handleCancelRequest(r.id)} className="text-red-600 font-semibold hover:underline">
                              Cancel Request
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                    <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                      <UserCheck className="h-4 w-4 text-blue-600" /> Authorized Pickups
                    </h2>
                    <form onSubmit={handleAddPickup} className="space-y-3">
                      <input
                        required
                        placeholder="Full name of authorized person"
                        value={pkForm.full_name}
                        onChange={(e) => setPkForm((f) => ({ ...f, full_name: e.target.value }))}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                      <div className="grid grid-cols-2 gap-2">
                        <input
                          required
                          placeholder="Relationship (e.g. Uncle)"
                          value={pkForm.relationship}
                          onChange={(e) => setPkForm((f) => ({ ...f, relationship: e.target.value }))}
                          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                        />
                        <input
                          required
                          placeholder="Mobile (+91...)"
                          value={pkForm.contact_number}
                          onChange={(e) => setPkForm((f) => ({ ...f, contact_number: e.target.value }))}
                          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                        />
                      </div>
                      <button
                        type="submit"
                        disabled={savingPk}
                        className="w-full rounded-xl bg-blue-600 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                      >
                        {savingPk ? 'Saving...' : 'Save Pick-up'}
                      </button>
                    </form>
                    <div className="space-y-2 pt-2 border-t border-slate-100">
                      {childPickups.map((p) => (
                        <div key={p.id} className="rounded-xl border border-slate-200 p-3 text-xs flex items-center justify-between gap-2">
                          <div>
                            <div className="font-bold text-slate-800">{p.full_name} ({p.relationship})</div>
                            <div className="text-slate-500">{p.contact_number}</div>
                          </div>
                          <div className="flex items-center gap-2">
                            <StatusBadge status={p.status} />
                            <button onClick={() => handleDeletePickup(p.id)} className="text-slate-400 hover:text-red-600" aria-label="Delete pickup">
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* NOTIFICATIONS & ANNOUNCEMENTS TAB */}
            {activeTab === 'notifications' && (
              <div className="space-y-4">
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <h2 className="text-base font-bold text-slate-900">Child &amp; Trip Alerts</h2>
                        <p className="text-xs text-slate-500">Delivered in-app (SMS/Email/Push only when configured by school)</p>
                      </div>
                      {unreadNotifCount > 0 && (
                        <button onClick={handleMarkAllRead} className="text-xs font-semibold text-blue-600 hover:underline">
                          Mark all read
                        </button>
                      )}
                    </div>
                    {notifications.length === 0 ? (
                      <p className="text-xs text-slate-400">No alerts yet.</p>
                    ) : (
                      <div className="space-y-2 max-h-96 overflow-y-auto">
                        {notifications.map((n) => (
                          <div
                            key={n.id}
                            onClick={() => !n.is_read && handleMarkNotifRead(n.id)}
                            className={`rounded-xl border p-3 cursor-pointer transition-colors ${
                              n.is_read ? 'bg-white border-slate-200' : 'bg-blue-50/70 border-blue-200'
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-bold text-slate-900">{n.title}</span>
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">In-App</span>
                            </div>
                            <p className="text-xs text-slate-600 mt-1">{n.message}</p>
                            <div className="text-[10px] text-slate-400 mt-1">{new Date(n.created_at).toLocaleString()}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                    <div>
                      <h2 className="text-base font-bold text-slate-900">School Transport Announcements</h2>
                      <p className="text-xs text-slate-500">General holidays, closures, route updates, and policies</p>
                    </div>
                    {announcements.length === 0 ? (
                      <p className="text-xs text-slate-400">No school transport announcements right now.</p>
                    ) : (
                      <div className="space-y-2.5">
                        {announcements.map((a) => (
                          <div key={a.id} className="rounded-xl border border-slate-200 p-3 space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-sm font-semibold text-slate-900">{a.title}</span>
                              <span className="rounded bg-blue-50 px-2 py-0.5 text-[10px] font-bold text-blue-700">{a.category}</span>
                            </div>
                            <p className="text-xs text-slate-600">{a.message}</p>
                            <div className="text-[11px] text-slate-400">{new Date(a.created_at).toLocaleString()}</div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                  <div className="flex items-center gap-2">
                    <Sliders className="h-4 w-4 text-slate-600" />
                    <h2 className="text-base font-bold text-slate-900">Notification Preferences</h2>
                  </div>
                  <p className="text-xs text-slate-500">
                    Critical safety and emergency alerts (SOS, route deviation, emergencies) are always delivered and cannot be muted.
                  </p>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {[
                      { type: 'TRIP_STARTED', label: 'Bus Trip Started' },
                      { type: 'BUS_APPROACHING', label: 'Bus Approaching Stop' },
                      { type: 'STUDENT_BOARDED', label: 'Student Boarded' },
                      { type: 'STUDENT_DROPPED_OFF', label: 'Student Dropped Off' },
                      { type: 'TRIP_COMPLETED', label: 'Trip Completed' },
                      { type: 'BUS_DELAYED', label: 'Bus Delayed' },
                    ].map((item) => {
                      const muted = prefs.muted_types.includes(item.type);
                      return (
                        <label key={item.type} className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-sm cursor-pointer">
                          <span className="font-medium text-slate-800">{item.label}</span>
                          <input
                            type="checkbox"
                            checked={!muted}
                            disabled={savingPrefs}
                            onChange={() => handleToggleMute(item.type)}
                            className="h-4 w-4 rounded text-blue-600"
                          />
                        </label>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {/* PROFILE & HELP TAB */}
            {activeTab === 'profile' && (
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                  <h2 className="text-base font-bold text-slate-900">Parent Account &amp; School Contact</h2>
                  <dl className="grid gap-3 sm:grid-cols-2 text-sm">
                    <div><dt className="text-xs text-slate-500">Name</dt><dd className="font-semibold text-slate-900">{data.parent.full_name}</dd></div>
                    <div><dt className="text-xs text-slate-500">Mobile</dt><dd className="font-semibold text-slate-900">{data.parent.mobile_number}</dd></div>
                    {data.parent.email && <div><dt className="text-xs text-slate-500">Email</dt><dd className="font-semibold text-slate-900">{data.parent.email}</dd></div>}
                    <div>
                      <dt className="text-xs text-slate-500">School Transport Helpdesk</dt>
                      <dd className="font-semibold text-blue-600">{data.school_transport_contact || 'Not configured'}</dd>
                    </div>
                  </dl>
                  <div className="flex flex-wrap gap-2 pt-2">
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

                <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="text-base font-bold text-slate-900">Submitted Concerns &amp; Emergency Updates</h2>
                    <button
                      onClick={() => setConcernOpen(true)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
                    >
                      <AlertTriangle className="h-3.5 w-3.5" /> Report Concern
                    </button>
                  </div>
                  {concerns.length === 0 ? (
                    <p className="text-xs text-slate-400">No concerns submitted.</p>
                  ) : (
                    <div className="space-y-2">
                      {concerns.map((c) => (
                        <div key={c.id} className="rounded-xl border border-slate-200 p-3 text-xs space-y-1">
                          <div className="flex items-center justify-between">
                            <span className="font-bold text-slate-900">{c.category}</span>
                            <StatusBadge status={c.status} />
                          </div>
                          {c.description && <p className="text-slate-600">{c.description}</p>}
                          {c.resolution_notes && <p className="text-emerald-700 font-medium">Resolution: {c.resolution_notes}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </main>

      {/* Mobile bottom navigation */}
      <nav className="sm:hidden fixed bottom-0 inset-x-0 z-30 border-t border-slate-200 bg-white" aria-label="Parent mobile navigation">
        <div className="grid grid-cols-5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`relative flex flex-col items-center justify-center py-2.5 text-[11px] font-semibold ${
                  active ? 'text-blue-600 bg-blue-50/50' : 'text-slate-500'
                }`}
              >
                <Icon className="h-5 w-5 mb-0.5" />
                {item.label}
                {item.badge ? (
                  <span className="absolute top-1.5 right-3 rounded-full bg-red-600 px-1.5 text-[9px] font-bold text-white">
                    {item.badge}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      </nav>

      <Modal open={concernOpen} onClose={() => setConcernOpen(false)} title="Report Transport Concern">
        <form onSubmit={handleSubmitConcern} className="space-y-4">
          <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 text-xs text-amber-900">
            This sends an immediate alert to the school transport administrator for <strong>{selectedChild?.full_name}</strong>.
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Category</label>
            <select value={concernCategory} onChange={(e) => setConcernCategory(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm">
              <option value="DELAY_CONCERN">Delay Concern</option>
              <option value="SECURITY">Safety / Security Concern</option>
              <option value="OTHER">Other Transport Concern</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Details</label>
            <textarea
              required
              rows={3}
              value={concernDesc}
              onChange={(e) => setConcernDesc(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              placeholder="Describe your concern..."
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setConcernOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm">Cancel</button>
            <button type="submit" disabled={submittingConcern} className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white">
              {submittingConcern ? 'Submitting...' : 'Submit Concern'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
};

import React, { useCallback, useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  Map,
  GraduationCap,
  Users,
  IdCard,
  Bus,
  Route,
  Link2,
  CalendarClock,
  FileText,
  Bell,
  Wrench,
  Settings,
  ShieldAlert,
  Radio,
  Sparkles,
  Activity,
  Send,
  LogOut,
  Menu,
  X,
} from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { useTrackingSocket } from '../hooks/useTrackingSocket';

const navItems = [
  { to: '/admin', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/admin/live-fleet', label: 'Live Fleet', icon: Map },
  { to: '/admin/dispatch', label: 'Dispatch Centre', icon: Send },
  { to: '/admin/trip-planning', label: 'Trip Planning', icon: CalendarClock },
  { to: '/admin/routes', label: 'Routes & Stops', icon: Route },
  { to: '/admin/route-optimization', label: 'Route Optimization', icon: Sparkles },
  { to: '/admin/students', label: 'Students', icon: GraduationCap },
  { to: '/admin/parents', label: 'Parents', icon: Users },
  { to: '/admin/drivers', label: 'Drivers', icon: IdCard },
  { to: '/admin/vehicles', label: 'Vehicles', icon: Bus },
  { to: '/admin/allocations', label: 'Allocations', icon: Link2 },
  { to: '/admin/gps-health', label: 'GPS Health', icon: Radio },
  { to: '/admin/safety-events', label: 'Safety Events', icon: Activity },
  { to: '/admin/emergencies', label: 'Emergencies & SOS', icon: ShieldAlert },
  { to: '/admin/daily-logs', label: 'Analytics & Reports', icon: FileText },
  { to: '/admin/notifications', label: 'Notifications', icon: Bell },
  { to: '/admin/maintenance', label: 'Compliance & Docs', icon: Wrench },
  { to: '/admin/settings', label: 'School Settings', icon: Settings },
];

export const AdminLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [openSosCount, setOpenSosCount] = useState(0);

  const checkOpenSos = useCallback(async () => {
    try {
      const res = await api.get<{ total: number }>('/emergencies', {
        params: { page: 1, page_size: 1, status: 'OPEN' },
      });
      setOpenSosCount(res.data.total || 0);
    } catch {
      // ignore transient errors
    }
  }, []);

  useEffect(() => {
    checkOpenSos();
    const t = window.setInterval(checkOpenSos, 20000);
    return () => window.clearInterval(t);
  }, [checkOpenSos]);

  useTrackingSocket(Boolean(user), (msg) => {
    if (msg.type === 'EMERGENCY_UPDATE') {
      checkOpenSos();
    }
  });

  const handleLogout = async () => {
    await logout();
    navigate('/', { replace: true });
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-navy-900 text-slate-200">
      <div className="flex items-center justify-between px-5 py-5 border-b border-white/10">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white">
            <Bus className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold text-white leading-tight">SchoolRide</div>
            <div className="text-[11px] text-slate-400 truncate max-w-[140px]">
              {user?.school_name || 'Admin Console'}
            </div>
          </div>
        </div>
        <button onClick={() => setMobileOpen(false)} className="lg:hidden text-slate-400 hover:text-white">
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  isActive ? 'bg-blue-600 text-white' : 'text-slate-300 hover:bg-white/10 hover:text-white'
                }`
              }
            >
              <span className="flex items-center gap-2.5">
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </span>
              {item.to === '/admin/emergencies' && openSosCount > 0 && (
                <span className="rounded-full bg-red-600 px-2 py-0.5 text-[10px] font-bold text-white">
                  {openSosCount}
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-white/10 p-4">
        <div className="mb-3">
          <div className="text-xs font-semibold text-white truncate">{user?.full_name}</div>
          <div className="text-[11px] text-slate-400 truncate">{user?.email}</div>
        </div>
        <button
          onClick={handleLogout}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-white/10 px-3 py-2 text-xs font-medium text-white hover:bg-white/20"
        >
          <LogOut className="h-3.5 w-3.5" /> Sign Out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-slate-50">
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-screen">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64 h-full">{sidebarContent}</div>
          <div className="flex-1 bg-slate-900/50" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6 py-3 lg:hidden">
          <button onClick={() => setMobileOpen(true)} className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100">
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-bold text-slate-900">SchoolRide Admin</span>
          <div className="w-8" />
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          {openSosCount > 0 && (
            <div className="mb-4 rounded-xl bg-red-600 text-white px-4 py-3 flex items-center justify-between gap-3 shadow-sm">
              <div className="flex items-center gap-2 text-sm font-semibold">
                <ShieldAlert className="h-5 w-5 shrink-0" />
                <span>
                  {openSosCount} open emergency / SOS incident{openSosCount > 1 ? 's' : ''} requiring acknowledgement.
                </span>
              </div>
              <Link
                to="/admin/emergencies"
                className="rounded-lg bg-white text-red-700 px-3 py-1.5 text-xs font-bold hover:bg-red-50 shrink-0"
              >
                Open Control Center
              </Link>
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
};

import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { ToastProvider } from '../contexts/ToastContext';
import { ProtectedRoute } from '../components/ProtectedRoute';
import { AdminLayout } from '../layouts/AdminLayout';
import { LandingPage } from '../pages/auth/LandingPage';
import { RoleLoginPage } from '../pages/auth/RoleLoginPage';
import { ChangePasswordPage } from '../pages/auth/ChangePasswordPage';
import { ActivateAccountPage } from '../pages/auth/ActivateAccountPage';

const AdminOverviewPage = lazy(() => import('../pages/admin/AdminOverviewPage').then((m) => ({ default: m.AdminOverviewPage })));
const StudentsPage = lazy(() => import('../pages/admin/StudentsPage').then((m) => ({ default: m.StudentsPage })));
const ParentsPage = lazy(() => import('../pages/admin/ParentsPage').then((m) => ({ default: m.ParentsPage })));
const DriversPage = lazy(() => import('../pages/admin/DriversPage').then((m) => ({ default: m.DriversPage })));
const VehiclesPage = lazy(() => import('../pages/admin/VehiclesPage').then((m) => ({ default: m.VehiclesPage })));
const RoutesPage = lazy(() => import('../pages/admin/RoutesPage').then((m) => ({ default: m.RoutesPage })));
const AllocationsPage = lazy(() => import('../pages/admin/AllocationsPage').then((m) => ({ default: m.AllocationsPage })));
const SchoolSettingsPage = lazy(() => import('../pages/admin/SchoolSettingsPage').then((m) => ({ default: m.SchoolSettingsPage })));
const LiveFleetPage = lazy(() => import('../pages/admin/LiveFleetPage').then((m) => ({ default: m.LiveFleetPage })));
const TripPlanningPage = lazy(() => import('../pages/admin/TripPlanningPage').then((m) => ({ default: m.TripPlanningPage })));
const EmergenciesPage = lazy(() => import('../pages/admin/EmergenciesPage').then((m) => ({ default: m.EmergenciesPage })));
const AnalyticsReportsPage = lazy(() => import('../pages/admin/AnalyticsReportsPage').then((m) => ({ default: m.AnalyticsReportsPage })));
const NotificationsPage = lazy(() => import('../pages/admin/NotificationsPage').then((m) => ({ default: m.NotificationsPage })));
const MaintenancePage = lazy(() => import('../pages/admin/MaintenancePage').then((m) => ({ default: m.MaintenancePage })));
const DispatchPage = lazy(() => import('../pages/admin/DispatchPage').then((m) => ({ default: m.DispatchPage })));
const RouteOptimizationPage = lazy(() => import('../pages/admin/RouteOptimizationPage').then((m) => ({ default: m.RouteOptimizationPage })));
const GpsHealthPage = lazy(() => import('../pages/admin/GpsHealthPage').then((m) => ({ default: m.GpsHealthPage })));
const SafetyEventsPage = lazy(() => import('../pages/admin/SafetyEventsPage').then((m) => ({ default: m.SafetyEventsPage })));
const DriverPortalPage = lazy(() => import('../pages/driver/DriverPortalPage').then((m) => ({ default: m.DriverPortalPage })));
const ParentPortalPage = lazy(() => import('../pages/parent/ParentPortalPage').then((m) => ({ default: m.ParentPortalPage })));

const PageLoader: React.FC = () => (
  <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
    Loading SchoolRide...
  </div>
);

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <Suspense fallback={<PageLoader />}>
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route path="/login/admin" element={<RoleLoginPage role="SCHOOL_ADMIN" />} />
              <Route path="/login/parent" element={<RoleLoginPage role="PARENT" />} />
              <Route path="/login/driver" element={<RoleLoginPage role="DRIVER" />} />
              <Route path="/activate-account" element={<ActivateAccountPage />} />
              <Route path="/change-password" element={<ChangePasswordPage />} />

              <Route
                path="/admin"
                element={
                  <ProtectedRoute allowedRoles={['SCHOOL_ADMIN']}>
                    <AdminLayout />
                  </ProtectedRoute>
                }
              >
                <Route index element={<AdminOverviewPage />} />
                <Route path="live-fleet" element={<LiveFleetPage />} />
                <Route path="dispatch" element={<DispatchPage />} />
                <Route path="route-optimization" element={<RouteOptimizationPage />} />
                <Route path="gps-health" element={<GpsHealthPage />} />
                <Route path="safety-events" element={<SafetyEventsPage />} />
                <Route path="students" element={<StudentsPage />} />
                <Route path="parents" element={<ParentsPage />} />
                <Route path="drivers" element={<DriversPage />} />
                <Route path="vehicles" element={<VehiclesPage />} />
                <Route path="routes" element={<RoutesPage />} />
                <Route path="allocations" element={<AllocationsPage />} />
                <Route path="trip-planning" element={<TripPlanningPage />} />
                <Route path="emergencies" element={<EmergenciesPage />} />
                <Route path="daily-logs" element={<AnalyticsReportsPage />} />
                <Route path="notifications" element={<NotificationsPage />} />
                <Route path="maintenance" element={<MaintenancePage />} />
                <Route path="settings" element={<SchoolSettingsPage />} />
              </Route>

              <Route
                path="/driver"
                element={
                  <ProtectedRoute allowedRoles={['DRIVER']}>
                    <DriverPortalPage />
                  </ProtectedRoute>
                }
              />

              <Route
                path="/parent"
                element={
                  <ProtectedRoute allowedRoles={['PARENT']}>
                    <ParentPortalPage />
                  </ProtectedRoute>
                }
              />

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  );
};

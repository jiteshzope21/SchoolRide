import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from '../contexts/AuthContext';
import { ToastProvider } from '../contexts/ToastContext';
import { ProtectedRoute } from '../components/ProtectedRoute';
import { AdminLayout } from '../layouts/AdminLayout';
import { LandingPage } from '../pages/auth/LandingPage';
import { RoleLoginPage } from '../pages/auth/RoleLoginPage';
import { ChangePasswordPage } from '../pages/auth/ChangePasswordPage';
import { AdminOverviewPage } from '../pages/admin/AdminOverviewPage';
import { StudentsPage } from '../pages/admin/StudentsPage';
import { ParentsPage } from '../pages/admin/ParentsPage';
import { DriversPage } from '../pages/admin/DriversPage';
import { VehiclesPage } from '../pages/admin/VehiclesPage';
import { RoutesPage } from '../pages/admin/RoutesPage';
import { AllocationsPage } from '../pages/admin/AllocationsPage';
import { SchoolSettingsPage } from '../pages/admin/SchoolSettingsPage';
import { LiveFleetPage } from '../pages/admin/LiveFleetPage';
import { TripPlanningPage } from '../pages/admin/TripPlanningPage';
import { EmergenciesPage } from '../pages/admin/EmergenciesPage';
import { AnalyticsReportsPage } from '../pages/admin/AnalyticsReportsPage';
import { NotificationsPage } from '../pages/admin/NotificationsPage';
import { PhasePlaceholderPage } from '../pages/admin/PhasePlaceholderPage';
import { DriverPortalPage } from '../pages/driver/DriverPortalPage';
import { ParentPortalPage } from '../pages/parent/ParentPortalPage';

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login/admin" element={<RoleLoginPage role="SCHOOL_ADMIN" />} />
            <Route path="/login/parent" element={<RoleLoginPage role="PARENT" />} />
            <Route path="/login/driver" element={<RoleLoginPage role="DRIVER" />} />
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
              <Route
                path="maintenance"
                element={
                  <PhasePlaceholderPage
                    title="Vehicle Maintenance & Document Alerts"
                    phase="Phase 3"
                    description="Extended preventive maintenance scheduling can be enabled in a future operational release."
                  />
                }
              />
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
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  );
};

import { Navigate, Route, Routes } from 'react-router';
import { AuthProvider } from '../lib/auth/AuthContext';
import { AuthLayout } from '../components/layout/AuthLayout';
import { AppShell } from '../components/layout/AppShell';
import { MobileShell } from '../components/layout/MobileShell';
import { DesktopOnlyRoute, PendingApprovalRoute, ProtectedRoute, PublicOnlyRoute } from './routing';
import { DashboardPage, ExecutionsPage, JobsWorkspacePage, RobotControlPage, RobotsListPage, WaypointsPage } from '../pages/OperationsPages';
import { LoginPage, PasswordResetPage, PendingApprovalPage } from '../pages/AuthPages';
import { MfaPage, ProfilePage, SessionsPage } from '../pages/AccountPages';
import { ClientDevicesPage, SiteManagementPage, ToolIoPage } from '../pages/AdminPages';
import { AlertsPage } from '../pages/AlertsPage';
import { MobilePage } from '../pages/MobilePage';
import { DesktopOnlyPage } from '../pages/DesktopOnlyPage';

export function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route element={<PublicOnlyRoute />}>
          <Route element={<AuthLayout />}>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/auth/password/reset" element={<PasswordResetPage />} />
          </Route>
        </Route>
        <Route element={<PendingApprovalRoute />}>
          <Route element={<AuthLayout />}>
            <Route path="/pending-approval" element={<PendingApprovalPage />} />
          </Route>
        </Route>
        <Route element={<ProtectedRoute roles={['operator']} />}>
          <Route element={<MobileShell />}>
            <Route path="/mobile" element={<MobilePage />} />
          </Route>
        </Route>
        <Route element={<ProtectedRoute desktopOnly roles={['admin', 'manager']} />}>
          <Route element={<AppShell />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/robots/control" element={<RobotControlPage />} />
            <Route path="/robots" element={<RobotsListPage />} />
            <Route path="/waypoints" element={<WaypointsPage />} />
            <Route path="/recipes/workspace" element={<JobsWorkspacePage />} />
            <Route path="/executions" element={<ExecutionsPage />} />
            <Route path="/alerts" element={<AlertsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/admin/tool-io" element={<ToolIoPage />} />
          </Route>
        </Route>
        <Route element={<ProtectedRoute desktopOnly adminOnly />}>
          <Route element={<AppShell />}>
            <Route path="/admin/sessions" element={<SessionsPage />} />
            <Route path="/admin/client-devices" element={<ClientDevicesPage />} />
            <Route path="/admin/mfa" element={<MfaPage />} />
            <Route path="/admin/site" element={<SiteManagementPage />} />
          </Route>
        </Route>
        <Route element={<DesktopOnlyRoute />}>
          <Route path="/use-desktop" element={<DesktopOnlyPage />} />
        </Route>
        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    </AuthProvider>
  );
}

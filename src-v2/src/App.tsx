import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { RequireModule, RequireSchemaView } from './components/ModuleGate'
import { useAuth } from './auth/AuthProvider'
import { RequireAuth, RequirePermission } from './auth/guards'
import { AssetDeepLink } from './pages/AssetDeepLink'
import { AuditPage } from './pages/AuditPage'
import { DefectsPage } from './pages/DefectsPage'
import { DashboardPage } from './pages/DashboardPage'
import { EmployeesPage } from './pages/EmployeesPage'
import { HomePage } from './pages/HomePage'
import { InspectionPage } from './pages/InspectionPage'
import { LoginPage } from './pages/LoginPage'
import { MapPage } from './pages/MapPage'
import { MfaPage } from './pages/MfaPage'
import { ProfilePage } from './pages/ProfilePage'
import { RegisterPage } from './pages/RegisterPage'
import { CablesPage } from './pages/CablesPage'
import { RegistryPage } from './pages/RegistryPage'
import { SyncPage } from './pages/SyncPage'
import { TypesPage } from './pages/TypesPage'
import { SiteProvider } from './lib/site'

export default function App() {
  const { user } = useAuth()

  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to="/" replace /> : <LoginPage />} />
      <Route path="/mfa" element={<MfaPage />} />
      <Route path="/register" element={user ? <Navigate to="/" replace /> : <RegisterPage />} />

      <Route
        element={
          <RequireAuth>
            <SiteProvider>
              <AppShell />
            </SiteProvider>
          </RequireAuth>
        }
      >
        <Route path="/" element={<DashboardPage />} />
        <Route
          path="/map"
          element={
            <RequireSchemaView>
              <MapPage />
            </RequireSchemaView>
          }
        />
        <Route path="/asset/:id" element={<AssetDeepLink />} />
        <Route path="/registry" element={<RegistryPage />} />
        <Route
          path="/cables"
          element={
            <RequireModule module="cables">
              <CablesPage />
            </RequireModule>
          }
        />
        <Route
          path="/inspections"
          element={
            <RequireModule module="inspections">
              <InspectionPage />
            </RequireModule>
          }
        />
        <Route
          path="/defects"
          element={
            <RequireModule module="defects">
              <DefectsPage />
            </RequireModule>
          }
        />
        <Route path="/sync" element={<SyncPage />} />
        <Route path="/status" element={<HomePage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route
          path="/types"
          element={
            <RequirePermission permission="settings.edit">
              <TypesPage />
            </RequirePermission>
          }
        />
        <Route
          path="/employees"
          element={
            <RequirePermission permission="employee.manage">
              <EmployeesPage />
            </RequirePermission>
          }
        />
        <Route
          path="/audit"
          element={
            <RequirePermission permission="audit.view">
              <AuditPage />
            </RequirePermission>
          }
        />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

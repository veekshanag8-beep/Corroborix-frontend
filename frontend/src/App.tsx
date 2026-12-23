import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { RefreshProvider } from './hooks/refresh';
import { SelectionProvider } from './hooks/selection';
import { AppLayout } from './components/layout/AppLayout';
import { OverviewPage } from './pages/OverviewPage';
import { MonitoringPage } from './pages/MonitoringPage';
import { IncidentsPage } from './pages/IncidentsPage';
import { InvestigationPage } from './pages/InvestigationPage';
import { DiagnosisPage } from './pages/DiagnosisPage';
import { IntegrityPage } from './pages/IntegrityPage';
import { AuditPage } from './pages/AuditPage';
import { SettingsPage } from './pages/SettingsPage';
import { NotFoundPage } from './pages/NotFoundPage';

export default function App() {
  return (
    <BrowserRouter>
      <RefreshProvider>
        <SelectionProvider>
          <Routes>
            <Route element={<AppLayout />}>
              <Route index element={<OverviewPage />} />
              <Route path="monitoring" element={<MonitoringPage />} />
              <Route path="incidents" element={<IncidentsPage />} />
              <Route path="investigation/:incidentId?" element={<InvestigationPage />} />
              <Route path="diagnosis/:incidentId?" element={<DiagnosisPage />} />
              <Route path="integrity/:incidentId?" element={<IntegrityPage />} />
              <Route path="audit" element={<AuditPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Routes>
        </SelectionProvider>
      </RefreshProvider>
    </BrowserRouter>
  );
}

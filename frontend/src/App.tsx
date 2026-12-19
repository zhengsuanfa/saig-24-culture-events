import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ToastProvider } from './components/Toast';
import { STATIC_DEMO, STATIC_DEMO_NOTE } from './api/client';
import { Loading } from './components/ui';
import { RequireAuth } from './pages/ops/RequireAuth';
import { EventLayout } from './pages/ops/EventLayout';
import { OpsShell } from './pages/ops/OpsShell';
import { NotFoundPage } from './pages/NotFoundPage';

const LoginPage = lazy(() => import('./pages/ops/LoginPage').then((m) => ({ default: m.LoginPage })));
const EventsPage = lazy(() => import('./pages/ops/EventsPage').then((m) => ({ default: m.EventsPage })));
const PlanPage = lazy(() => import('./pages/ops/PlanPage').then((m) => ({ default: m.PlanPage })));
const MaterialsPage = lazy(() => import('./pages/ops/MaterialsPage').then((m) => ({ default: m.MaterialsPage })));
const RegistrationsPage = lazy(() => import('./pages/ops/RegistrationsPage').then((m) => ({ default: m.RegistrationsPage })));
const CheckinPage = lazy(() => import('./pages/ops/CheckinPage').then((m) => ({ default: m.CheckinPage })));
const ReportPage = lazy(() => import('./pages/ops/ReportPage').then((m) => ({ default: m.ReportPage })));
const RegisterPage = lazy(() => import('./pages/public/RegisterPage').then((m) => ({ default: m.RegisterPage })));
const PublicSummaryPage = lazy(() => import('./pages/public/PublicSummaryPage').then((m) => ({ default: m.PublicSummaryPage })));
const JudgePage = lazy(() => import('./pages/judge/JudgePage').then((m) => ({ default: m.JudgePage })));

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <a className="skip-link" href="#main">
          跳到主要内容
        </a>
        {STATIC_DEMO ? (
          <div role="note" data-testid="static-demo-banner" className="static-demo-banner">
            {STATIC_DEMO_NOTE}
          </div>
        ) : null}
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/judge" element={<JudgePage />} />
            <Route path="/events/:slug/register" element={<RegisterPage />} />
            <Route path="/events/:slug/summary" element={<PublicSummaryPage />} />
            <Route element={<RequireAuth />}>
              <Route
                path="/"
                element={
                  <OpsShell>
                    <EventsPage />
                  </OpsShell>
                }
              />
              <Route path="/manage/:eventId" element={<EventLayout />}>
                <Route index element={<Navigate to="plan" replace />} />
                <Route path="plan" element={<PlanPage />} />
                <Route path="materials" element={<MaterialsPage />} />
                <Route path="registrations" element={<RegistrationsPage />} />
                <Route path="checkin" element={<CheckinPage />} />
                <Route path="report" element={<ReportPage />} />
              </Route>
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </Suspense>
      </ToastProvider>
    </BrowserRouter>
  );
}

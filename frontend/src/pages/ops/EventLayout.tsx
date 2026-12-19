import { useCallback, useEffect, useMemo, useState } from 'react';
import { Navigate, Outlet, useLocation, useParams } from 'react-router-dom';
import { api, auth } from '../../api/client';
import type { EventT } from '../../api/types';
import { LoadFailed, Loading } from '../../components/ui';
import { EventContext, LAST_EVENT_KEY } from '../../lib/context';
import type { EventCtx } from '../../lib/context';
import { useInterval, useLoad } from '../../lib/hooks';
import { OpsShell } from './OpsShell';

/** Loads the event once for all /manage/:eventId/* pages and shares it via context. */
export function EventLayout() {
  const { eventId = '' } = useParams();
  const loc = useLocation();
  const st = useLoad(() => api.getEvent(eventId), [eventId]);
  const [failed, setFailed] = useState(0);

  useEffect(() => {
    if (st.data) localStorage.setItem(LAST_EVENT_KEY, st.data.id);
  }, [st.data]);

  const refreshAlerts = useCallback(() => {
    if (!eventId) return;
    api
      .notifications(eventId)
      .then((n) => {
        const s = n.stats;
        setFailed((s.confirmation.dead || 0) + (s.confirmation.failed || 0) + (s.reminder.dead || 0) + (s.reminder.failed || 0));
      })
      .catch(() => {
        /* the bell is advisory; page-level errors are shown by each page */
      });
  }, [eventId]);

  useEffect(() => refreshAlerts(), [refreshAlerts]);
  useInterval(refreshAlerts, 30000);

  const { setData } = st;
  const reload = useCallback(async () => {
    try {
      const e = await api.getEvent(eventId);
      setData(e);
      return e;
    } catch {
      return null;
    }
  }, [eventId, setData]);

  const ctx = useMemo<EventCtx | null>(
    () => (st.data ? { event: st.data, reload, setEvent: (e: EventT) => setData(e), alerts: { failed, refresh: refreshAlerts } } : null),
    [st.data, reload, setData, failed, refreshAlerts],
  );

  if (st.error) {
    if (st.error.status === 401) {
      auth.clear();
      return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
    }
    return (
      <OpsShell>
        <LoadFailed error={st.error} onRetry={st.reload} />
      </OpsShell>
    );
  }
  if (!ctx) {
    return (
      <OpsShell>
        <Loading label="正在加载活动…" />
      </OpsShell>
    );
  }
  return (
    <EventContext.Provider value={ctx}>
      <OpsShell event={ctx.event} failed={failed}>
        <Outlet />
      </OpsShell>
    </EventContext.Provider>
  );
}

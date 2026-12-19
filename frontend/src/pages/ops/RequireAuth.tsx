import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { api, auth } from '../../api/client';
import { LoadFailed, Loading } from '../../components/ui';
import { MeContext } from '../../lib/context';
import { useLoad } from '../../lib/hooks';

/** Organizer-only area: validates the bearer token via /auth/me. */
export function RequireAuth() {
  const loc = useLocation();
  const token = auth.get();
  const st = useLoad(() => (token ? api.me() : Promise.resolve(null)), [token]);
  if (!token) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (st.error) {
    if (st.error.status === 401) {
      auth.clear();
      return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
    }
    return <LoadFailed error={st.error} onRetry={st.reload} />;
  }
  if (!st.data) return <Loading label="正在验证登录…" />;
  return (
    <MeContext.Provider value={{ me: st.data, refresh: st.reload }}>
      <Outlet />
    </MeContext.Provider>
  );
}

import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError, auth } from '../../api/client';
import heroArt from '../../assets/illustrations/hero-street.png';
import { Brush, Logo } from '../../components/Logo';
import { Button, ErrorBanner, Loading } from '../../components/ui';
import { toApiError } from '../../lib/hooks';

/** Only allow same-origin relative redirects. */
function safeNext(next: string | null): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.startsWith('/\\')) return '/';
  return next;
}

export function LoginPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const next = safeNext(params.get('next'));
  const adoptToken = params.get('token');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [adopting, setAdopting] = useState(!!adoptToken);

  // /login?token=…&next=… : adopt a demo-scoped token issued by /judge.
  useEffect(() => {
    if (!adoptToken) return;
    let alive = true;
    auth.set(adoptToken);
    api
      .me()
      .then(() => {
        if (alive) navigate(next, { replace: true });
      })
      .catch((e) => {
        if (!alive) return;
        auth.clear();
        setError(toApiError(e));
        setAdopting(false);
      });
    return () => {
      alive = false;
    };
  }, [adoptToken, next, navigate]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError(new ApiError(0, 'VALIDATION', '请输入账号和密码', ''));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const me = await api.login(username.trim(), password);
      auth.set(me.token);
      navigate(next, { replace: true });
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  if (adopting) return <Loading label="正在进入演示空间…" />;

  return (
    <div className="login">
      <div className="login__art" aria-hidden="true">
        <div className="hero__title">
          听见黎黄陂路
          <div className="hero__sub" style={{ marginTop: 10 }}>
            街巷声音采集工作坊
          </div>
          <Brush width={160} />
        </div>
        <img src={heroArt} alt="" />
      </div>
      <main id="main" className="login__panel">
        <div className="card login__card">
          <Logo size={44} sub="文化活动策划与报名助手" />
          <h1 style={{ fontSize: 26, marginTop: 24 }}>组织者登录</h1>
          <p className="muted mt-8">登录后可策划活动、制作素材、管理报名与提醒、生成活动小结。</p>
          <form className="stack mt-16" onSubmit={submit} noValidate>
            <label className="field">
              <span className="field__label">账号</span>
              <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} data-testid="login-username" />
            </label>
            <label className="field">
              <span className="field__label">密码</span>
              <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} data-testid="login-password" />
            </label>
            <div aria-live="polite">
              {error ? (
                error.status === 401 || error.code === 'VALIDATION' ? (
                  <div className="banner banner--error" role="alert" data-testid="login-error">
                    <div className="banner__body">
                      {error.status === 401 ? (adoptToken ? '演示令牌无效或已过期，请回到评委专页重新载入。' : '账号或密码不正确。') : error.message}
                      {error.requestId ? <div className="rid">requestId: {error.requestId}</div> : null}
                    </div>
                  </div>
                ) : (
                  <ErrorBanner error={error} />
                )
              ) : null}
            </div>
            <Button type="submit" variant="primary" size="lg" block busy={busy} data-testid="login-submit">
              登录
            </Button>
          </form>
          <div className="banner mt-16">
            <div className="banner__body" style={{ fontSize: 13.5 }}>
              运营账号见后端 <code>.env</code>（<code>ORGANIZER_USERNAME</code> / <code>ORGANIZER_PASSWORD</code>）。评委无需账号：从{' '}
              <Link to="/judge">评委专页</Link> 一键载入虚构活动，即可获得仅限本次演示空间的令牌。
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}

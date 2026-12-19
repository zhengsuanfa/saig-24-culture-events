import { Link } from 'react-router-dom';
import { Logo } from '../components/Logo';
import { Empty } from '../components/ui';

export function NotFoundPage() {
  return (
    <main id="main" className="state-page" style={{ minHeight: '100vh' }}>
      <div className="card" style={{ maxWidth: 520, width: '100%' }}>
        <div className="row" style={{ justifyContent: 'center' }}>
          <Logo size={40} />
        </div>
        <Empty icon="search" title="页面不存在（404）">
          <p>请检查地址是否正确。公开报名页地址形如 /events/活动标识/register。</p>
          <div className="row" style={{ justifyContent: 'center', marginTop: 14 }}>
            <Link className="btn btn--primary" to="/">
              进入活动工作台
            </Link>
            <Link className="btn btn--outline" to="/judge">
              评委专页
            </Link>
          </div>
        </Empty>
      </div>
    </main>
  );
}

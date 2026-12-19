import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { auth } from '../../api/client';
import type { EventT } from '../../api/types';
import cassette from '../../assets/illustrations/sidebar-cassette.png';
import { Icon } from '../../components/Icon';
import type { IconName } from '../../components/Icon';
import { Logo } from '../../components/Logo';
import { useRouteTransition } from '../../components/motion/useRouteTransition';
import { Avatar, Menu, Modal } from '../../components/ui';
import { useMe } from '../../lib/context';
import { shortTitle } from '../../lib/format';

type NavItem = { to: string; label: string; icon: IconName; match: string[] };

export function OpsShell({ event, failed, children }: { event?: EventT; failed?: number; children: ReactNode }) {
  const { me } = useMe();
  const loc = useLocation();
  const navigate = useNavigate();
  const [navOpen, setNavOpen] = useState(false);
  const [help, setHelp] = useState(false);
  const mainRef = useRef<HTMLElement>(null);
  const routeMotion = useRouteTransition(mainRef, loc.pathname);

  useEffect(() => setNavOpen(false), [loc.pathname]);

  const items: NavItem[] = event
    ? [
        { to: `/manage/${event.id}/plan`, label: '活动策划', icon: 'calendarCheck', match: ['/plan'] },
        { to: `/manage/${event.id}/materials`, label: '宣传素材', icon: 'image', match: ['/materials'] },
        { to: `/manage/${event.id}/registrations`, label: '报名管理', icon: 'users', match: ['/registrations', '/checkin'] },
        { to: `/manage/${event.id}/report`, label: '活动小结', icon: 'chart', match: ['/report'] },
      ]
    : [];

  const logout = () => {
    auth.clear();
    navigate('/login', { replace: true });
  };

  return (
    <div className={`ops ${navOpen ? 'ops--nav-open' : ''}`}>
      <aside className="sidebar" aria-label="主导航">
        <Link to="/" className="sidebar__logo" aria-label="墨以文化 · 我的活动">
          <Logo size={46} />
        </Link>
        <div className="sidebar__label">活动工作台</div>
        <nav className="sidebar__nav">
          {items.map((it) => {
            const active = it.match.some((m) => loc.pathname.endsWith(m) || loc.pathname.includes(`${m}/`));
            return (
              <Link key={it.to} to={it.to} className={`nav-item ${active ? 'nav-item--active' : ''}`} aria-current={active ? 'page' : undefined}>
                <Icon name={it.icon} size={24} />
                <span>{it.label}</span>
              </Link>
            );
          })}
          <Link to="/" className={`nav-item nav-item--minor ${loc.pathname === '/' ? 'nav-item--active' : ''}`} aria-current={loc.pathname === '/' ? 'page' : undefined}>
            <Icon name="layers" size={22} />
            <span>我的活动</span>
          </Link>
          {!event ? <p className="sidebar__hint">打开或新建一个活动后，这里会出现「策划 / 素材 / 报名 / 小结」四个工作区。</p> : null}
        </nav>
        <img className="sidebar__art" src={cassette} alt="" />
        <div className="sidebar__user">
          <Menu
            up
            align="left"
            trigger={({ open, toggle, id }) => (
              <button type="button" className="user-chip" aria-haspopup="menu" aria-expanded={open} aria-controls={id} onClick={toggle}>
                <Avatar name={me.user.name} size={46} />
                <span className="user-chip__name truncate" title={me.user.name}>
                  {me.user.name}
                </span>
                <Icon name="chevronDown" size={18} />
              </button>
            )}
          >
            {(close) => (
              <>
                <div className="menu__note">
                  {me.user.role === 'demo' ? '评委演示账号' : '组织者'} · {me.space.name}
                  {me.space.kind === 'demo' ? '（隔离演示空间）' : ''}
                </div>
                {me.space.kind === 'demo' ? (
                  <Link to="/judge" role="menuitem" onClick={close}>
                    <Icon name="flag" size={18} /> 返回评委专页
                  </Link>
                ) : null}
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    close();
                    logout();
                  }}
                >
                  <Icon name="logout" size={18} /> 退出登录
                </button>
              </>
            )}
          </Menu>
        </div>
      </aside>
      <div className="sidebar-scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />

      <div className="ops__main">
        <header className="topbar">
          <button type="button" className="icon-btn topbar__menu" aria-label="打开导航" onClick={() => setNavOpen((o) => !o)}>
            <Icon name="menu" size={22} />
          </button>
          <nav className="crumbs" aria-label="面包屑">
            <Link to="/">我的活动</Link>
            {event ? (
              <>
                <span aria-hidden="true">/</span>
                <Link to={`/manage/${event.id}/plan`} className="crumbs__current truncate" title={event.title} aria-current="page">
                  {shortTitle(event.title)}
                </Link>
              </>
            ) : null}
          </nav>
          <div className="topbar__right">
            {me.space.kind === 'demo' ? (
              <span className="tag tag--orange" title="评委演示令牌只能访问本次演示空间的数据">
                演示空间 · 隔离数据
              </span>
            ) : null}
            {event ? (
              <Link
                to={`/manage/${event.id}/registrations?outbox=${failed ? 'failed' : 'all'}`}
                className="icon-btn"
                aria-label={failed ? `有 ${failed} 条通知发送失败，查看发送记录` : '查看通知发送记录（无失败）'}
                title={failed ? `${failed} 条通知失败` : '通知发送记录'}
                data-testid="topbar-bell"
              >
                <Icon name="bell" size={24} />
                {failed ? <span className="badge-dot">{failed > 99 ? '99+' : failed}</span> : null}
              </Link>
            ) : null}
            <button type="button" className="help-btn" onClick={() => setHelp(true)}>
              <Icon name="help" size={22} />
              <span>帮助</span>
            </button>
          </div>
        </header>
        <main id="main" className="ops__content" ref={mainRef} data-route-motion={routeMotion}>
          {children}
        </main>
      </div>
      <HelpDrawer open={help} onClose={() => setHelp(false)} />
    </div>
  );
}

function HelpDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Modal open={open} onClose={onClose} title="使用帮助" drawer>
      <div className="stack help">
        <section>
          <h3>一条链路，同一个活动</h3>
          <ol>
            <li>
              <b>活动策划</b>：填主题、时间、地点、费用、人数与预算，生成可执行策划案（负责人、节点、设备、预算、雨天与安全预案），可编辑并保存版本。
            </li>
            <li>
              <b>宣传素材</b>：公众号 / 朋友圈文案与海报（PNG / PDF），海报二维码指向本活动的公开报名页。
            </li>
            <li>
              <b>发布</b>：发布后公开报名页生效；改时间或地点需重新发布，旧版提醒自动作废。
            </li>
            <li>
              <b>报名管理</b>：名单脱敏显示，报名成功通知与「活动前一天 14:00」行前提醒自动排程。
            </li>
            <li>
              <b>现场签到</b>：按名单或回执码签到，重复签到不会重复计数；上传声音归档。
            </li>
            <li>
              <b>活动小结</b>：报名、到场、未到、到场率、提醒送达和声音档案自动汇总，可导出 PDF。
            </li>
          </ol>
        </section>
        <section>
          <h3>通知状态怎么看</h3>
          <ul>
            <li>已排队：已写入发件箱，等待 worker 发送。</li>
            <li>提供商已接受：发送通道已收下，但尚无送达回执。</li>
            <li>已送达：取得送达回执。</li>
            <li>失败队列：多次退避重试仍失败，可在发送记录里手动重试。</li>
            <li>已作废：活动改期后旧版本提醒不再发送。</li>
          </ul>
          <p className="muted mt-8">标记为「本地收件器 / 沙箱」的记录只在本机测试收件器内可查，不代表真实手机或邮箱已收到。</p>
        </section>
        <section>
          <h3>隐私红线</h3>
          <p>报名信息只用于本活动的签到与通知：名单只显示脱敏联系方式；导出需填写原因并记入审计；超过保留期的数据可一键清理；公开页面看不到任何名单。</p>
        </section>
        <section>
          <h3>评委</h3>
          <p>
            评委可在 <Link to="/judge">/judge</Link> 一键载入虚构活动，使用隔离演示空间操作，不会影响正式数据。
          </p>
        </section>
      </div>
    </Modal>
  );
}

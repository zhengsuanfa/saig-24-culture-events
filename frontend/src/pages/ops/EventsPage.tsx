import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../../api/client';
import type { EventInput } from '../../api/types';
import { Icon } from '../../components/Icon';
import { Button, Empty, ErrorBanner, Pill, Skeleton } from '../../components/ui';
import { useToast } from '../../components/Toast';
import { useMe } from '../../lib/context';
import { EVENT_STATUS, fmtFee, fmtRange, shortTitle, subtitleOf } from '../../lib/format';
import { useLoad } from '../../lib/hooks';
import { EventForm } from './EventForm';

export function EventsPage() {
  const { me } = useMe();
  const st = useLoad(() => api.listEvents(), []);
  const [creating, setCreating] = useState(false);
  const navigate = useNavigate();
  const toast = useToast();

  const create = async (input: Partial<EventInput>) => {
    const ev = await api.createEvent(input as EventInput);
    toast.ok('活动已创建，下一步生成策划案');
    navigate(`/manage/${ev.id}/plan?new=1`);
  };

  return (
    <div>
      <div className="page-head">
        <h1 className="page-title">我的活动</h1>
        {me.space.kind === 'demo' ? <span className="tag tag--orange">评委演示空间</span> : null}
        <div className="page-head__actions">
          <Button variant="primary" icon="plus" size="lg" onClick={() => setCreating((c) => !c)} aria-expanded={creating} data-testid="new-event">
            新建活动
          </Button>
        </div>
      </div>

      {creating ? (
        <section className="card" style={{ marginBottom: 16 }} aria-labelledby="new-event-title">
          <div className="card__head">
            <h2 className="card__title" id="new-event-title">
              新建活动
            </h2>
            <span className="card__sub">输入主题与约束，下一步即可生成策划案、文案和海报</span>
          </div>
          <EventForm submitLabel="创建活动" onSubmit={create} onCancel={() => setCreating(false)} />
        </section>
      ) : null}

      {st.error ? <ErrorBanner error={st.error} onRetry={st.reload} title="活动列表加载失败" /> : null}

      {st.loading && !st.data ? (
        <div className="events-grid" aria-busy="true">
          {[0, 1, 2].map((i) => (
            <div className="card stack" key={i}>
              <Skeleton h={22} w="60%" />
              <Skeleton h={14} />
              <Skeleton h={14} w="80%" />
            </div>
          ))}
        </div>
      ) : null}

      {st.data && st.data.length === 0 ? (
        <div className="card">
          <Empty icon="calendar" title="还没有活动" action={!creating ? <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>新建第一个活动</Button> : undefined}>
            输入一个江岸本地文化主题，系统会生成策划案、宣传文案、海报和报名页。
          </Empty>
        </div>
      ) : null}

      {st.data && st.data.length > 0 ? (
        <ul className="events-grid" style={{ listStyle: 'none', margin: 0, padding: 0 }} data-testid="event-list">
          {st.data.map((ev) => {
            const s = EVENT_STATUS[ev.status] || { label: ev.status, tone: 'gray' };
            return (
              <li key={ev.id} className="card event-card">
                <div className="row row--between">
                  <Pill tone={s.tone}>{s.label}</Pill>
                  {ev.needs_republish ? <span className="tag tag--orange">有未发布修改</span> : null}
                </div>
                <Link to={`/manage/${ev.id}/plan`} className="event-card__title" title={ev.title}>
                  {shortTitle(ev.title)}
                </Link>
                {subtitleOf(ev.title, ev.subtitle) ? <div className="muted">{subtitleOf(ev.title, ev.subtitle)}</div> : null}
                <div className="stack" style={{ gap: 4, fontSize: 14 }}>
                  <span className="row">
                    <Icon name="calendar" size={16} /> {fmtRange(ev.start_at, ev.end_at, ev.timezone)}
                  </span>
                  <span className="row truncate" title={ev.location}>
                    <Icon name="pin" size={16} /> {ev.location}
                  </span>
                  <span className="row">
                    <Icon name="users" size={16} /> 已报名 {ev.seats_taken}/{ev.capacity} · 余 {ev.remaining} · {fmtFee(ev.fee_cents)}
                  </span>
                </div>
                <div className="event-card__links">
                  <Link className="btn btn--sm btn--soft" to={`/manage/${ev.id}/plan`}>
                    策划
                  </Link>
                  <Link className="btn btn--sm btn--outline" to={`/manage/${ev.id}/materials`}>
                    素材
                  </Link>
                  <Link className="btn btn--sm btn--outline" to={`/manage/${ev.id}/registrations`}>
                    报名
                  </Link>
                  <Link className="btn btn--sm btn--outline" to={`/manage/${ev.id}/report`}>
                    小结
                  </Link>
                  {ev.status !== 'draft' ? (
                    <a className="btn btn--sm btn--ghost" href={`/events/${ev.slug}/register`} target="_blank" rel="noreferrer">
                      公开报名页 <Icon name="external" size={14} />
                    </a>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

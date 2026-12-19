import { useParams } from 'react-router-dom';
import { api } from '../../api/client';
import summaryArt from '../../assets/illustrations/summary-hero.png';
import { Icon } from '../../components/Icon';
import { Brush, Logo } from '../../components/Logo';
import { ReportStats, SoundBars } from '../../components/ReportBits';
import { Empty, ErrorBanner, Loading } from '../../components/ui';
import { fmtDateTime, fmtRange, shortTitle, subtitleOf } from '../../lib/format';
import { useLoad } from '../../lib/hooks';

/** Public, aggregated summary: counts only, never names or contacts. */
export function PublicSummaryPage() {
  const { slug = '' } = useParams();
  const st = useLoad(() => api.publicSummary(slug), [slug]);
  const r = st.data;
  return (
    <div className="pub-page">
      <header className="pub-head">
        <Logo size={38} />
        <span className="muted">活动小结 · 公开版</span>
      </header>
      <main id="main" className="pub-main">
        {st.error && !r ? (
          st.error.status === 404 ? (
            <div className="card">
              <Empty icon="search" title="小结尚未公开或活动不存在">
                请确认链接是否正确。
              </Empty>
            </div>
          ) : (
            <ErrorBanner error={st.error} onRetry={st.reload} title="小结加载失败" />
          )
        ) : !r ? (
          <Loading />
        ) : (
          <>
            <section className="hero" style={{ minHeight: 220 }} aria-label="活动概要">
              <img className="hero__art" src={summaryArt} alt="" />
              <div className="hero__text">
                <h1 className="hero__title">{shortTitle(r.event.title)}</h1>
                {subtitleOf(r.event.title, r.event.subtitle) ? <div className="hero__sub">{subtitleOf(r.event.title, r.event.subtitle)}</div> : null}
                <Brush width={130} />
                <div className="hero__meta">
                  {fmtRange(r.event.start_at, r.event.end_at)} · {r.event.location}
                </div>
              </div>
            </section>
            <div className="banner mt-16">
              <Icon name="shield" size={20} />
              <div className="banner__body">本页只展示汇总数字，不包含任何报名人的称呼、联系方式或名单；报名信息只用于本次活动。</div>
            </div>
            <ReportStats stats={r.stats} />
            <div className="report-grid">
              <section className="card" aria-labelledby="pub-sound">
                <div className="card__head">
                  <h2 className="card__title card__title--sm" id="pub-sound">
                    声音档案
                  </h2>
                  <span className="card__sub">
                    共 <span data-testid="report-sounds">{r.stats.sounds.total}</span> 段
                  </span>
                </div>
                <SoundBars sounds={r.stats.sounds} />
              </section>
              <section className="card" aria-labelledby="pub-review">
                <h2 className="card__title card__title--sm" id="pub-review">
                  现场回顾
                </h2>
                <p className="mt-12" style={{ whiteSpace: 'pre-wrap', lineHeight: 1.85 }}>
                  {r.review_text || <span className="muted">主办方尚未填写现场回顾。</span>}
                </p>
              </section>
            </div>
            <div className="row row--wrap mt-16" style={{ justifyContent: 'space-between' }}>
              <span className="muted" style={{ fontSize: 13 }}>
                统计生成于 {fmtDateTime(r.generated_at)}
              </span>
              <a className="btn btn--primary" href={api.publicSummaryPdfUrl(slug)} download data-testid="public-summary-pdf">
                <Icon name="download" size={18} /> 下载小结 PDF
              </a>
            </div>
          </>
        )}
      </main>
    </div>
  );
}

import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../../api/client';
import type { DemoSession, ReadyCheck } from '../../api/types';
import heroArt from '../../assets/illustrations/hero-street.png';
import { Icon } from '../../components/Icon';
import { LlmPingButton, LlmStatusTag } from '../../components/Llm';
import { Brush, Logo } from '../../components/Logo';
import { useToast } from '../../components/Toast';
import { Button, ErrorBanner, Skeleton } from '../../components/ui';
import { useInterval, useLoad } from '../../lib/hooks';
import { CasesPanel } from './CasesPanel';
import { DemoPanel } from './DemoPanel';
import { useDemoSession } from './useDemo';

const QUESTIONS: Record<string, string> = {
  策划案可执行: '输入任意江岸本地主题与日期、地点、费用、人数、预算后，能否得到含负责人、任务节点、设备清单、预算、雨天与安全预案的方案，并可编辑、留版本、导出？',
  报名和提醒跑通: '手机报名是否校验必填、格式、容量、截止与重复，并在事务内排程「报名确认」与「活动前一天 14:00」两类提醒；改期、取消、失败重试后回执可查？',
  海报可用: '海报的标题、日期、地点与二维码是否与活动数据一致、无错字，可下载 PNG / PDF，扫码能到达有效报名页？',
  说明完整: '老师能否不读代码就完成 5 分钟演示、逐题实测、查看证据并导出结果？',
};

const SCOPE = [
  '活动策划：大模型（SAIG）生成结构化方案，服务端校验并发回修复；模型失败或未配置时退回规则引擎并标注；编辑、版本与恢复、导出 PDF',
  '宣传素材：大模型写公众号 / 朋友圈文案和海报标语（发布后自动生成，事实逐项核对），可编辑保存；海报标题、日期、地点、费用与二维码按活动数据确定性排版',
  '公开手机报名：用途告知与明确同意、校验、容量、截止、重复、幂等键、取消与重新报名',
  '报名管理：脱敏名单、搜索分页、取消 / 删除、带原因的导出审计、到期清理',
  '自动提醒：事务内 outbox、worker 调度、去重、改期作废、退避重试、失败队列、本地收件器回执',
  '现场签到（幂等）、按活动配置的归档分类上传、一页小结（大模型只拿汇总数字写回顾与建议，数字逐项核对）与 PDF、公开汇总页（不含个人信息）',
  '评委专页：隔离演示空间、可注入时钟、8 个演示动作、逐题实测与 JSON / CSV / 报告导出',
];

const CHECK_LABEL: Record<string, string> = {
  database: '数据库',
  migrations: '迁移',
  worker: '任务 worker',
  mailbox: '本地收件器',
  llm: '大模型',
  sms: '短信',
  fonts: '中文字体',
  storage: '文件存储',
};

function dotClass(s: ReadyCheck['status']) {
  if (s === 'ok') return 'jdot--ok';
  if (s === 'local' || s === 'sandbox') return 'jdot--sandbox';
  if (s === 'unconfigured') return 'jdot--off';
  return 'jdot--bad';
}

const STATUS_TEXT: Record<string, string> = { ok: '正常', local: '本地', sandbox: '沙箱', unconfigured: '未配置', error: '异常', stale: '过期' };

export function JudgePage() {
  const toast = useToast();
  const navigate = useNavigate();
  const { demo, setDemo, create } = useDemoSession();
  const ready = useLoad(() => api.ready(), []);
  const cases = useLoad(() => api.judgeCases(), []);
  const state = useLoad(() => (demo ? api.demoState(demo.demo_id) : Promise.resolve(undefined)), [demo?.demo_id, demo?.token]);
  const [starting, setStarting] = useState<string | null>(null);

  useInterval(ready.reload, 20000);
  useEffect(() => {
    document.title = '评委专页 · #24 文化活动策划和报名助手';
  }, []);

  // Demo session expired or reset elsewhere → forget it.
  useEffect(() => {
    if (state.error && (state.error.status === 401 || state.error.status === 404)) {
      setDemo(null);
      toast.push('warn', '之前的演示空间已过期或已清理，请重新载入虚构活动');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.error]);

  const ensureDemo = async (): Promise<DemoSession | null> => {
    if (demo) return demo;
    try {
      const d = await create();
      toast.ok(`已载入虚构活动（${d.demo_id}）`);
      return d;
    } catch (e) {
      toast.err(e, '载入虚构活动');
      return null;
    }
  };

  const enter = (d: DemoSession, path = 'plan') => `/login?token=${encodeURIComponent(d.token)}&next=${encodeURIComponent(`/manage/${d.event_id}/${path}`)}`;

  const enterProduct = async () => {
    setStarting('enter');
    const d = await ensureDemo();
    setStarting(null);
    if (d) navigate(enter(d));
  };

  const startScript = async () => {
    setStarting('script');
    await ensureDemo();
    setStarting(null);
    document.getElementById('script')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const scores = cases.data?.scores || [];
  const total = scores.reduce((s, [, v]) => s + v, 0);

  return (
    <div className="judge">
      <header className="jhead">
        <div className="jhead__inner">
          <Link to="/judge" className="jhead__brand" aria-label="评委专页">
            <Logo size={36} sub="评委专页 · 与日常产品分开" />
          </Link>
          <nav className="jhead__nav" aria-label="评委页导航">
            <a href="#overview">题目</a>
            <a href="#demo">演示空间</a>
            <a href="#script">5 分钟剧本</a>
            <a href="#cases">逐题实测</a>
            <a href="#export">导出</a>
          </nav>
          <span className="tag tag--orange">#24</span>
        </div>
      </header>

      <main id="main" className="jmain">
        <section id="overview" className="jhero" aria-labelledby="j-title">
          <img className="jhero__art" src={heroArt} alt="" />
          <div className="jhero__text">
            <div className="row row--wrap" style={{ gap: 8 }}>
              <span className="tag tag--teal">题号 #24</span>
              <span className="tag">发单方 江岸区墨以文化</span>
              <span className="tag">验收导师席 T04 文化创意与内容</span>
              <span className="tag tag--orange">难度 B · 60 分</span>
            </div>
            <h1 id="j-title" className="jhero__title">
              文化活动策划和报名助手
            </h1>
            <div className="hero__sub" style={{ fontSize: 20 }}>
              样例活动：听见黎黄陂路｜街巷声音采集工作坊
            </div>
            <Brush width={140} />
            <p className="jhero__pain">
              <b>业务痛点：</b>小型文化活动多，每次策划、做海报、收报名都要从头来。
              <br />
              本工具输入主题即出策划案、宣传文案与海报，生成报名表和自动提醒，活动后出一页小结——全部围绕同一个活动数据。
            </p>
            <div className="row row--wrap" style={{ gap: 12 }}>
              <a
                className="btn btn--primary btn--lg"
                href={demo ? enter(demo) : '/login'}
                aria-busy={starting === 'enter' || undefined}
                onClick={(ev) => {
                  if (ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
                  ev.preventDefault();
                  void enterProduct();
                }}
                data-testid="judge-enter-product"
              >
                {starting === 'enter' ? <span className="spinner" aria-hidden="true" /> : null}
                进入产品 <Icon name="arrowRight" size={20} />
              </a>
              <Button size="lg" icon="play2" busy={starting === 'script'} onClick={startScript} data-testid="judge-start-script">
                开始 5 分钟演示
              </Button>
              <a className="btn btn--outline btn--lg" href={api.kitUrl} download="saig24-kit.zip" data-testid="judge-kit">
                <Icon name="download" size={20} /> 下载测试材料
              </a>
            </div>
            <p className="field__hint">「进入产品」使用仅限本次演示空间的令牌，无需账号，看不到正式数据和管理入口。无写权限也可浏览本页全部公开材料。</p>
          </div>
        </section>

        <div className="jgrid-3">
          <section className="card" aria-labelledby="j-status">
            <div className="card__head">
              <h2 className="section-title" id="j-status">
                <Icon name="server" size={20} /> 当前服务状态
              </h2>
              <Button size="sm" variant="ghost" icon="refresh" onClick={ready.reload} aria-label="刷新服务状态">
                刷新
              </Button>
            </div>
            {ready.error ? <ErrorBanner error={ready.error} onRetry={ready.reload} title="后端未连接" compact /> : null}
            {ready.loading && !ready.data ? <Skeleton h={160} /> : null}
            {ready.data ? (
              <>
                <ul className="jstatus" data-testid="judge-status">
                  {Object.entries(ready.data.checks).map(([k, v]) => (
                    <li key={k}>
                      <span className={`jdot ${dotClass(v.status)}`} aria-hidden="true" />
                      <b>{CHECK_LABEL[k] || k}</b>
                      {k === 'llm' ? <LlmStatusTag st={ready.data!.checks.llm} /> : <span className="tag">{STATUS_TEXT[v.status] || v.status}</span>}
                      <span className="jstatus__detail" title={v.detail}>
                        {k === 'llm' && ready.data!.checks.llm.model ? `${ready.data!.checks.llm.model} · ` : ''}
                        {v.detail}
                        {k === 'llm' && ready.data!.checks.llm.usage_24h
                          ? ` · 24 小时 ${ready.data!.checks.llm.usage_24h.calls} 次调用 / ${ready.data!.checks.llm.usage_24h.prompt_tokens + ready.data!.checks.llm.usage_24h.completion_tokens} tokens`
                          : ''}
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="field__hint mt-8">
                  环境 {ready.data.env} · 版本 {ready.data.version} · {ready.data.ready ? '就绪' : '未就绪'}。绿=真实可用，琥珀=本地收件器/沙箱（非真实送达），灰=未配置。
                  方案、文案、海报标语与小结的来源（AI 生成 / 规则模板）在产品内逐项标注。
                </p>
                {demo && ready.data.checks.llm.status !== 'unconfigured' ? (
                  <div className="mt-8" data-testid="judge-llm-ping">
                    <LlmPingButton />
                  </div>
                ) : null}
              </>
            ) : null}
          </section>

          <section className="card" aria-labelledby="j-score">
            <h2 className="section-title" id="j-score">
              <Icon name="clipboardList" size={20} /> 评分表与需回答的问题
            </h2>
            {cases.error ? <ErrorBanner error={cases.error} onRetry={cases.reload} compact /> : null}
            <ol className="jscore mt-12">
              {scores.map(([name, pts]) => (
                <li key={name}>
                  <div className="row row--between">
                    <b>{name}</b>
                    <span className="jscore__pts">{pts} 分</span>
                  </div>
                  <p>{QUESTIONS[name] || '请对照题面核验。'}</p>
                </li>
              ))}
            </ol>
            {scores.length ? <p className="field__hint">合计 {total} 分 · 以上为验收标准，不是本页给出的分数。</p> : null}
          </section>

          <section className="card" aria-labelledby="j-red">
            <h2 className="section-title" id="j-red" style={{ color: 'var(--red)' }}>
              <Icon name="alert" size={20} /> 红线（触碰即 0 分）
            </h2>
            <ul className="plan-list mt-8" data-testid="judge-redline">
              {(cases.data?.redline || []).map((r) => (
                <li key={r}>
                  <b>{r}</b>
                </li>
              ))}
            </ul>
            <p className="field__hint mt-8">落实：只收称呼与联系方式、明确同意、名单脱敏、导出需原因并审计、到期清理与删除、公开页无名单、演示样本只发往本地收件器。</p>
            <h2 className="section-title mt-24">
              <Icon name="checkCircle" size={20} /> 开发完成范围
            </h2>
            <ul className="plan-list mt-8" style={{ fontSize: 14 }}>
              {SCOPE.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          </section>
        </div>

        <DemoPanel
          demo={demo}
          state={state.data}
          onCreate={async () => {
            const d = await create();
            return d;
          }}
          onReset={async () => {
            if (!demo) return;
            const d = await api.resetDemo(demo.demo_id);
            setDemo(d);
            state.reload();
            toast.ok('本次演示空间已重置');
          }}
          onChanged={state.reload}
        />

        <ScriptSection demo={demo} enter={enter} />

        <CasesPanel demo={demo} cases={cases.data?.cases || []} loading={cases.loading} error={cases.error} onRetry={cases.reload} />
      </main>
      <footer className="jfoot">墨以文化 · 听见黎黄陂路 · 本页所有动作只作用于隔离演示空间；活动、人员与联系方式均为虚构。</footer>
    </div>
  );
}

function ScriptSection({ demo, enter }: { demo: DemoSession | null; enter: (d: DemoSession, path?: string) => string }) {
  const L = (path: string, label: ReactNode, testId?: string) =>
    demo ? (
      <Link className="btn btn--sm btn--soft" to={enter(demo, path)} data-testid={testId}>
        {label} <Icon name="arrowRight" size={14} />
      </Link>
    ) : null;
  const pub = demo ? (
    <a className="btn btn--sm btn--soft" href={`/events/${demo.slug}/register`} target="_blank" rel="noreferrer">
      手机报名页 <Icon name="external" size={14} />
    </a>
  ) : null;
  const steps: { t: string; title: string; body: ReactNode; links: ReactNode }[] = [
    {
      t: '0:00–1:00',
      title: '业务问题与素材',
      body: '读首屏的痛点、评分表与红线；说明样例为虚构活动（.invalid 邮箱、测试时钟），下载测试材料备查。',
      links: (
        <>
          <a className="btn btn--sm btn--soft" href="#overview">
            题目与评分
          </a>
          <a className="btn btn--sm btn--soft" href={api.kitUrl} download="saig24-kit.zip">
            测试材料 ZIP
          </a>
        </>
      ),
    },
    {
      t: '1:00–2:00',
      title: '主功能：策划 → 素材 → 报名',
      body: '看策划案的负责人、节点、设备、预算与雨天/安全预案；切到宣传素材看文案与海报（下载 PNG/PDF）；打开手机报名页核对用途告知与剩余名额。',
      links: (
        <>
          {L('plan', '活动策划', 'script-plan')}
          {L('materials', '宣传素材')}
          {pub}
        </>
      ),
    },
    {
      t: '2:00–3:00',
      title: '新输入或分支：改期 15:00 / 新主题',
      body: '在活动策划点「编辑基本信息」把开始时间改为 15:00（结束时间同步调整），出现「需重新发布」提示→重新发布：旧提醒作废、海报二维码与报名页同步；或在「我的活动」新建一个江岸本地主题。',
      links: (
        <>
          {L('plan', '改期（活动策划）')}
          {demo ? (
            <Link className="btn btn--sm btn--soft" to={`/login?token=${encodeURIComponent(demo.token)}&next=${encodeURIComponent('/')}`}>
              新建活动 <Icon name="arrowRight" size={14} />
            </Link>
          ) : null}
          <a className="btn btn--sm btn--soft" href="#case-24-02">
            用例 24-02
          </a>
        </>
      ),
    },
    {
      t: '3:00–4:00',
      title: '异常与红线：重复 / 未同意 / 满员 / 越权 / 隐私',
      body: '在报名页用已报名邮箱再报一次（拒绝重复）、不勾选同意（拒绝）；运行 24-03 / 24-04 看满员与并发；报名管理只显示脱敏联系方式，导出需填原因并进审计；公开小结页看不到名单。',
      links: (
        <>
          {pub}
          {L('registrations', '报名管理')}
          <a className="btn btn--sm btn--soft" href="#case-24-03">
            用例 24-03
          </a>
          <a className="btn btn--sm btn--soft" href="#case-24-04">
            用例 24-04
          </a>
          <a className="btn btn--sm btn--soft" href="#case-24-08">
            用例 24-08
          </a>
        </>
      ),
    },
    {
      t: '4:00–5:00',
      title: '下载成果与对照验收',
      body: '推进演示时钟到行前提醒与活动结束，签到后打开活动小结核对报名 / 到场 / 未到 / 到场率 / 声音段数，导出 PDF；批量重测并导出 JSON / CSV / 可打印报告对照预期。',
      links: (
        <>
          {L('report', '活动小结')}
          <a className="btn btn--sm btn--soft" href="#demo">
            演示动作
          </a>
          <a className="btn btn--sm btn--soft" href="#export">
            导出结果
          </a>
        </>
      ),
    },
  ];
  return (
    <section id="script" className="jsection" aria-labelledby="script-title">
      <div className="jsection__head">
        <h2 id="script-title">5 分钟演示剧本</h2>
        <p className="muted">每一步的直达入口都携带本次演示空间的令牌，打开即是同一个活动。{!demo ? '（先载入虚构活动，直达入口才会出现）' : ''}</p>
      </div>
      <ol className="jscript">
        {steps.map((s) => (
          <li key={s.t} className="card">
            <div className="jscript__time">{s.t}</div>
            <div className="grow">
              <h3>{s.title}</h3>
              <p>{s.body}</p>
              <div className="row row--wrap mt-8" style={{ gap: 8 }}>
                {s.links}
              </div>
            </div>
          </li>
        ))}
      </ol>
      <div className="banner banner--warn mt-16" data-testid="judge-fallback">
        <Icon name="alert" size={20} />
        <div className="banner__body">
          <div className="banner__title">现场失败备用方案（备用：静态材料，非实时执行）</div>
          若现场网络或服务异常：打开仓库中的 <code>docs/index.html</code>（可离线双击打开的原评审页）与 <code>docs/design/01.png–05.png</code>（设计参考图）讲解流程，并明确告知老师这些是静态材料、不是实时执行结果；恢复后回到本页用「重置本次演示」重新实测。
        </div>
      </div>
    </section>
  );
}

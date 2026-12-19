# 前端 · SAIG #24 听见黎黄陂路

React 19 + TypeScript + Vite。运营端（`/`、`/manage/:eventId/*`）、公众手机报名页（`/events/:slug/register`、`/events/:slug/summary`）与评委页（`/judge`）同在一个应用，统一经 `src/api/client.ts` 访问后端 `/api/v1`（`VITE_API_BASE` 可配置；开发时 Vite 把 `/api` 代理到 `BACKEND_URL`）。前端不复制任何业务规则：名额、校验、通知状态、统计均来自后端。

- 启动 / 测试命令见仓库根 README（`scripts/start.sh`、`scripts/test-all.sh`）。
- 端到端测试：`e2e/*.spec.ts`（Playwright，使用本机 Google Chrome），针对已启动的 test 配置栈：`E2E_BASE=http://127.0.0.1:6124 E2E_API=http://127.0.0.1:9124 npx playwright test`。
- 插画 `src/assets/illustrations/` 裁切自本仓库设计交接图 `docs/design/*.png`；字体为 @fontsource Noto Serif SC / Noto Sans SC（SIL OFL 1.1）。

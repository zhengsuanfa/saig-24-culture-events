# 静态演示版验收证据

- `local-preview/`：2026-12-19 本地验收。用 `vite preview` 托管与线上完全相同的 `frontend/.dist-static`，由 `scripts/static-demo/verify-online.mjs http://127.0.0.1:6164` 生成，共 13 项、11 项通过。未通过的 2 项都是本地环境下的预期结果，不是缺陷：
  - 海报二维码：编码的是正式站 `https://saig-24-culture-events.netlify.app/events/<slug>/register`，在本地自然对不上本地地址。
  - 请求主机：当时的检查把页面内的 `blob:` 图片地址也算成主机，现已修正。
- 线上验收：Netlify 部署后，运行 `CHECK_LABEL=online node scripts/static-demo/verify-online.mjs`，结果写到 `online/`。截至本次提交，部署这一步尚未执行，原因是部署动作还需要用户在本会话里确认，所以线上结果仍是空的。

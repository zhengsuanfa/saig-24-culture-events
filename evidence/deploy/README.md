# 静态演示版验收证据

- `local-preview/`：2026-12-19 本地验收。用 `vite preview` 托管与线上完全相同的 `frontend/.dist-static`，由 `scripts/static-demo/verify-online.mjs http://127.0.0.1:6164` 生成，共 13 项、11 项通过。未通过的 2 项都是本地环境下的预期结果，不是缺陷：
  - 海报二维码：编码的是正式站 `https://saig-24-culture-events.netlify.app/events/<slug>/register`，在本地自然对不上本地地址。
  - 请求主机：当时的检查把页面内的 `blob:` 图片地址也算成主机，现已修正。
- `online/`：2026-12-19 线上验收，地址 https://saig-24-culture-events.netlify.app ，站点 ID e3518b70-868a-424a-9af6-ffec2f75a1d6，部署 6b2640f2513920f776c8680a。上传的构建来自提交 7cd5fa7（`bash scripts/static-demo/build.sh`），上传前扫描命中全为 0。验收命令 `CHECK_LABEL=online node scripts/static-demo/verify-online.mjs`，用系统 Chrome 真实打开，13/13 通过：
  - 8 个页面（7 个 1440 宽，报名页 456 宽）内容可见、横幅可见，控制台和 HTTP 错误均为 0；
  - 没有发往 127.0.0.1、localhost 或模型网关的请求，浏览器只请求了本站；
  - 报名按钮写着「演示版不接收报名」且已禁用；
  - 导出小结 PDF 等写操作提示「请本地运行」；
  - 海报二维码解码出本站的演示报名页。

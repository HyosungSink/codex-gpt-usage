# Changelog

## [1.0.0] - 2026-12-24

### Added
- 首个正式版本：免网关代理、纯只读 **Magpie 页面插件**（默认端口 `3499`，支持通过 Magpie 插件选项自定义端口）；
- **双数据源毫秒级 TTFT 还原引擎（`scripts/codex_usage.py`）**：
  - 主读 `~/.codex/sessions/**/*.jsonl`（可选包含 `archived_sessions`），解析 Token、模型、推理档位、`item_completed.started_at_ms` 近似首字时间及内嵌官方 `rate_limits` 剩余额度；
  - 可选开启 WAL 安全只读增量读取 `~/.codex/logs_2.sqlite`，按唯一 `item_id` / `response_id` / `(thread_id, ts)` 关联请求发出时刻与首输出到达时刻，实现包括纯工具调用在内的毫秒级 TTFT、正文首字耗时、思考时长与真实解码速度观测；
  - 支持在设置页一键关闭 SQLite 切入「纯文本零 SQLite 模式」；
- **安全加固本地服务（`index.mjs` / `service.mjs` / `page/boot.js`）**：
  - 严格 `127.0.0.1` 绑定、Host 白名单、Origin / `Sec-Fetch-Site` / 精确 MIME CSRF 防护、8 KB 请求体限流（413）、严格 CSP、SSR 内联转义缓存、并发停启串行锁与安全 `boot.js` 回环校验；
- **交互式观测前端（`ui/` → `static/`）**：
  - 概览 Bento（TTFT 均值/P50/P95/正文首字/思考均值、真实解码速度、Token 环形图与官方额度、12 周热力图）、双轴 Canvas 趋势图、服务端分页明细表与设置安全面板，支持浅色/深色主题与中英双语；
- **自动化验证套件（`tests/test_codex_usage.py`）**：覆盖隐私零正文校验、Clean-Closed `immutable=1` 无 `-shm` 创建、Active WAL 立即释放支持 `wal_checkpoint(TRUNCATE)`、纯文本模式回退、4,000+ 样本分桶精确求和以及全套 HTTP/CSRF/Host/CSP/Boot 端到端测试。

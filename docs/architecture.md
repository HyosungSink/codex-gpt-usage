# 架构与安全设计（Architecture & Security）

## 目录结构

```text
codex-gpt-usage/
├── package.json              # Magpie 页面插件清单（port: 3499）与 npm 脚本
├── index.mjs                 # Magpie 插件入口（并发 stop/start 串行锁）
├── service.mjs               # 本地只读 HTTP 服务与常驻异步 Python Worker 管理
├── page/
│   ├── index.html            # Magpie WebView 引导页
│   ├── boot.js               # 桥接握手与回环地址校验跳转脚本
│   └── icon.svg              # 侧栏图标
├── scripts/
│   ├── codex_usage.py        # 单源只读解析引擎（rollout JSONL + WAL 安全增量 SQLite）
│   └── build_ui.mjs          # 零依赖原子静态资源构建脚本
├── ui/
│   ├── app.js                # 仪表盘前端源码
│   └── style.css             # 浅色/深色双主题样式源码
├── static/                   # 预构建静态产物（无需 npm install 即可运行）
├── tests/
│   └── test_codex_usage.py   # 隐私、WAL 安全、解析精度与服务 E2E 安全测试
└── docs/
    └── architecture.md       # 本文档
```

## 数据流与关联算法

1. **会话扫描（`~/.codex/sessions/**/*.jsonl`）**：
   - 按 `(size, mtime_ns)` 做增量文件缓存（存于 `~/.cache/codex-gpt-usage/rollout-cache-v1.json`）；
   - 仅提取数值与元数据字段（时间戳、模型、推理档位、Token 计数、`item_id`、`response_id`、`item_completed.started_at_ms`、`rate_limits`），立即丢弃全部对话正文与工具输入输出。
2. **WAL 安全增量日志关联（`~/.codex/logs_2.sqlite`，可选）**：
   - 增量读取 `WHERE id > last_id AND target IN ('feedback_tags', 'codex_core::stream_events_utils')`，将每次 `endpoint="/responses"` 到各 `Output item`（`reasoning` / `message` / `custom_tool_call`）及 `exec` / `last_model_response_id` 的时间跨度缓存至 `~/.cache/codex-gpt-usage/sqlite-timing-cache-v1.json`（保留 14 天 / 上限 30,000 条）；
   - 关联优先级：`item_id` 精确匹配 → `response_id` 精确匹配 → `(thread_id, ±3.5s)` 时间戳兜底；
   - 未启用 SQLite 或超出保留窗口的历史会话自动回退至 `rollout-*.jsonl` 的 `started_at_ms` 近似首字耗时，并在界面区分标注「精确」与「估算」。

## 安全威胁模型与缓解措施

| 风险面 | 缓解措施 |
| :--- | :--- |
| **损坏 Codex SQLite WAL / 阻塞回收** | 无 `-wal`/`-shm` 时强制 `mode=ro&immutable=1` 纯 `pread()`；有活跃 WAL 时仅以 `mode=ro` + `PRAGMA query_only=ON` 毫秒级增量查询并在 `finally` 立即 `close()`；设置页提供一键零 SQLite 纯文本模式。 |
| **凭据与对话隐私泄露** | 绝不读取 `auth.json`、`config.toml` 或 API Key；绝不将任何 prompt/reply/tool 内容写入缓存或响应 JSON；缓存与设置目录使用 `0700`、文件使用 `0600` 权限。 |
| **DNS Rebinding / 跨站 CSRF** | 仅监听 `127.0.0.1`；强制校验回环 `Host`；`POST /api/settings` 强制校验同源回环 `Origin`、`Sec-Fetch-Site !== cross-site`、精确 MIME essence `application/json` 与 8 KB 请求体上限。 |
| **XSS / 闭合标签注入 / 恶意跳转** | 前端所有动态文本经 `esc()` 转义；SSR 内联数据转义 `</`、`<!--`、`\u2028`、`\u2029` 并启用严格 CSP（`object-src 'none'; base-uri 'none'`）；`page/boot.js` 仅允许跳转至回环主机（`127.0.0.1` / `localhost` / `[::1]`）。 |
| **子进程泄漏与重启竞态** | `index.mjs` 同步清理 `starting` 并串行化 `stopping`；`service.mjs` 按 `activeServerGen` 隔离实例生命周期，关闭时 `SIGTERM` → 1.5s `SIGKILL` 清理 Python Worker。 |

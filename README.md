# Codex GPT 观测（codex-gpt-usage）

一个**免网关代理、纯只读、零凭据接触**的 **Magpie 页面插件**，用于精准观测本机官方直连 Codex（GPT-6 / GPT-5 / o3 等模型）的**首字耗时（TTFT）**、**正文首字耗时**、**思考时长**、**真实解码速度**、**缓存命中率**、**参考费用**与**官方剩余额度**。

---

## 为什么做这个插件？

当 Codex 保持**官方直连**（不经 Magpie 网关代理）时，Magpie 原生「观测 / 用量」页面通过扫描 Codex 会话日志仅能算出总耗时（`≈耗时`）与端到端速度下限（`≥速度`），无法看到首字耗时（TTFT）。

本插件无需修改 `~/.codex/config.toml`，也无需把官方订阅流量切入任何本地代理，直接通过只读解析本机 Codex 落盘的两份本地遥测文件还原毫秒级首字耗时：

1. **`~/.codex/sessions/**/*.jsonl` 与 `*.jsonl.zst`**（纯文本与 Codex 自动压缩的历史 Zstandard 归档）：提取 Token 用量、模型、推理档位、服务档位、`item_completed.started_at_ms` 近似首字时间以及内嵌的官方 `rate_limits` 剩余额度与重置时间；`.jsonl.zst` 采用进程内 `libzstd` 流式解压 + 按月分片缓存 + 单后台低负载节流索引，绝不阻塞前台查询且永不写入 `~/.codex/`；
2. **`~/.codex/logs_<N>.sqlite`**（自动识别最高编号，如 `logs_2.sqlite`，默认开启且可在设置页一键关闭为「纯文本零 SQLite 模式」）：采用 **WAL 安全只读短连接增量查询** 提取精确请求发出时刻（`endpoint="/responses"`）与首个流式输出项到达时刻，连**纯工具调用回合**（含 `custom_tool_call`、`web_search_call`、`mcp_tool_call` 等）也能精准测出毫秒级 TTFT 与真实解码速度。

---

## 核心特性

- **首字耗时（TTFT）全维剖析**：概览页直接呈现平均 TTFT、中位 `P50` / 慢尾 `P95`、正文首字均值、思考时长均值与数据来源覆盖率（精确日志 vs 会话估算）；
- **真实解码速度**：按 `输出 Token ÷（总耗时 − 首字耗时）` 计算净解码速度，避免被首字等待拉低；短尾或无首字回合以 `≈`（端到端）与 `≥`（端到端下界）清晰标注；
- **高精度双轴趋势图与柱状图**：与 Gemini 观测插件同源的 Canvas 高性能图表引擎，支持「曲线 / 柱状（按槽聚合）」切换、跨空闲时段自动断段、像素列保峰抽稀与密集态自动降噪、Fritsch-Carlson 单调平滑曲线、规整刻度（`computeNiceYAxis`）、压缩空闲断轴缝、水平均值参考线与顶部 P95 裁顶提示，一键切换「双轴 / 仅首字 / 正文首字 / 思考时长 / 仅总耗时 / 解码速度 / Token / 估算费用 / 缓存命中率（90%+ 展开）/ 请求数」；
- **请求明细与展开诊断**：支持前端即时筛选与服务端分页、模型胶囊筛选、IME 安全中文搜索与键盘无障碍展开；点击单行可查看会话 ID、Response ID、首到达项类型、推理/正文 Token 拆分、净解码耗时与服务档位（`default` / `priority` / `fast` / `ultrafast` / `flex` / `batch`）；
- **零外部 CLI 展示官方剩余额度**：直接读取会话中内嵌的 `rate_limits` 展示主/次窗口剩余比例、重置时间与过期状态（过期窗口自动弱化为「已重置」，不误报红）；
- **高性能历史 `.jsonl.zst` 归档回溯**：自动只读流式解析 Codex 历史压缩会话（覆盖近数月完整历史），采用字节级快筛跳过数 MB 工具输出、按 `YYYY-MM` 分片持久化缓存与单线程低 CPU 后台由新到旧索引，零前台卡顿、零磁盘写放大；
- **双模式安全开关与无障碍双主题**：在「设置」页可随时切换「WAL 安全精确模式」、「解析历史压缩归档（`*.jsonl.zst`）」与「纯文本零 SQLite 模式」，支持浅色 / 深色（WCAG AA 对比度 + 跟随系统实时重绘）与中英双语。

---

## 环境要求

- **Python**: `python3`（3.9 及以上，仅使用标准库，零第三方依赖）
- **Node.js / Bun**: Node.js `>= 18.18.0` 或 Magpie 内置 Bun 运行时（仓库已预构建 `static/`，无需 `npm install`）

---

## 快速安装

```sh
# 方式 1：直接通过 GitHub 安装到 Magpie
magpie plugin add github:HyosungSink/codex-gpt-usage

# 方式 2：从本地克隆路径安装
git clone https://github.com/HyosungSink/codex-gpt-usage.git
magpie plugin add ./codex-gpt-usage
```

也可在终端直接运行独立 CLI 查看统计：

```sh
python3 scripts/codex_usage.py --period today
python3 scripts/codex_usage.py --period 7d --json
python3 scripts/codex_usage.py --period all --index-zst --index-zst-budget 15  # 可选：离线预热 .jsonl.zst 历史分片缓存
```

---

## 环境变量与本地路径

| 环境变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `CODEX_HOME` | `~/.codex` | Codex 数据目录（**严格只读**，绝不写入任何文件） |
| `CODEX_USAGE_CACHE_DIR` | `~/.cache/codex-gpt-usage` | 插件增量解析与 SQLite 计时缓存目录（`0700` / 文件 `0600`） |
| `CODEX_USAGE_SETTINGS_PATH` | `~/.config/codex-gpt-usage/settings.json` | 插件用户配置文件路径（`0600`） |
| `PORT` | `3499` | `npm run dev` 本地预览服务端口（`1–65535`） |

---

## 本地 HTTP API

服务仅监听 `127.0.0.1`（受回环 `Host` 白名单、每启 `X-Page-Token` 与 `Origin` / `Sec-Fetch-Site` 保护）：

| 端点 | 方法 | 说明 |
| :--- | :--- | :--- |
| `/`、`/index.html` | `GET` / `HEAD` / `OPTIONS` | 服务端水合 HTML 页面（每请求随机 CSP `nonce`） |
| `/api/data` | `GET` / `HEAD` / `OPTIONS` | 查询统计与分页明细，支持 `period` / `start` / `end` / `model` / `q` / `limit` / `offset` / `fresh` / `bypass_cache` |
| `/api/settings` | `GET` / `HEAD` / `POST` / `OPTIONS` | 读取或保存用户设置（`POST` 需精确 `application/json` 且体长 ≤ 8 KB，`{"reset": true}` 恢复默认） |
| `/api/health` | `GET` / `HEAD` / `OPTIONS` | 服务健康探针 |
| `/app.js`、`/style.css`、`/icon.svg` | `GET` / `HEAD` / `OPTIONS` | 静态资源与侧栏/页面 SVG 图标（`/icon.svg` 附加 `Content-Security-Policy: default-src 'none'`） |

---

## 安全与隐私保证

- **绝不接触凭据**：从不打开或读取 `~/.codex/auth.json`、`~/.codex/config.toml` 或任何环境变量密钥；
- **零对话正文留存**：解析阶段立即丢弃提示词、模型回复、思考摘要、工具参数与工具输出，仅保留计量数字与时间戳；缓存键采用相对路径，异常文本自动脱敏绝对路径；
- **SQLite WAL 零干扰**：
  - 绝不向 `~/.codex/` 目录写入任何文件；
  - 当 Codex 未运行（不存在 `-wal`/`-shm`/`-journal`）时，严格使用 `mode=ro&immutable=1` 纯 `pread()` 并做读后 TOCTOU 复核，**绝不新建 `-shm`/`-wal` 或触发 checkpoint**；
  - 当 Codex 运行中存在活跃 WAL 时，仅使用 `mode=ro` + `PRAGMA query_only = ON` 执行限窗单次增量查询并在读完后立即关闭连接，绝不阻塞 Codex 回收 WAL；
- **Magpie 沙箱与本地服务加固**：支持 Magpie `<iframe sandbox="allow-scripts">` 的 `Origin: null` + 每启 `X-Page-Token` 鉴权与 `OPTIONS` 预检，每请求生成随机 CSP `nonce`（禁用 `script-src 'unsafe-inline'`），并限制 `object-src 'none'; base-uri 'none'; form-action 'none'`。

更多架构与安全细节请见 [docs/architecture.md](docs/architecture.md)。

---

## 常见问题排查

- **页面仅显示「会话估算模式」而未显示「WAL 安全精确」**：请检查设置页中是否开启了 `logs_<N>.sqlite` 精确增强，以及 `~/.codex/` 目录下是否存在 `logs_2.sqlite`（或其他 `logs_<N>.sqlite`）。若 SQLite 读取出现异常，顶栏会自动提示「SQLite 回退纯文本」并在设置页显示脱敏后的原因。
- **在 Magpie 桌面端更新插件后页面仍是旧版**：可执行热重载命令刷新服务与静态资源：
  ```sh
  magpie plugin off <插件路径或ID> && magpie plugin on <插件路径或ID>
  ```
- **端口 `3499` 被占用**：可在 Magpie 插件选项中设置自定义 `port`，或在本地开发时通过 `PORT=3500 npm run dev` 启动。

---

## 本地开发与校验

```sh
npm run check   # JS/Python 语法检查 + 原子重建 static/ + 运行全量单测、WAL 安全测试与服务 E2E 安全测试
npm run dev     # 在 http://127.0.0.1:3499/ 启动本地预览服务
```

## License

[MIT](LICENSE)

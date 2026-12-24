# Codex GPT 观测（codex-gpt-usage）

一个**免网关代理、纯只读、零凭据接触**的 **Magpie 页面插件**，用于精准观测本机官方直连 Codex（GPT-6 / GPT-5 / o3 等模型）的**首字耗时（TTFT）**、**正文首字耗时**、**思考时长**、**真实解码速度**、**缓存命中率**、**参考费用**与**官方剩余额度**。

---

## 为什么做这个插件？

当 Codex 保持**官方直连**（不经 Magpie 网关代理）时，Magpie 原生「观测 / 用量」页面通过扫描 Codex 会话日志仅能算出总耗时（`≈耗时`）与端到端速度下限（`≥速度`），无法看到首字耗时（TTFT）。

本插件无需修改 `~/.codex/config.toml`，也无需把官方订阅流量切入任何本地代理，直接通过只读解析本机 Codex 落盘的两份本地遥测文件还原毫秒级首字耗时：

1. **`~/.codex/sessions/**/*.jsonl`**（纯文本追加日志）：提取 Token 用量、模型、推理档位、`item_completed.started_at_ms` 近似首字时间以及内嵌的官方 `rate_limits` 剩余额度与重置时间；
2. **`~/.codex/logs_2.sqlite`**（可选，默认开启且可在设置页一键关闭为「纯文本零 SQLite 模式」）：采用 **WAL 安全只读短连接增量查询** 提取精确请求发出时刻（`endpoint="/responses"`）与首个流式输出项（`reasoning` / `message` / `custom_tool_call`）到达时刻，连**纯工具调用回合**也能精准测出毫秒级 TTFT 与真实解码速度。

---

## 核心特性

- **首字耗时（TTFT）全维剖析**：概览页直接呈现平均 TTFT、中位 `P50` / 慢尾 `P95`、正文首字均值、思考时长均值与数据来源覆盖率（精确日志 vs 会话估算）；
- **真实解码速度**：按 `输出 Token ÷（总耗时 − 首字耗时）` 计算净解码速度，避免被首字等待拉低；
- **高精度双轴趋势图**：默认展示「首字耗时 + 总耗时」双轴对照，支持一键切换「仅首字 / 正文首字 / 思考时长 / 仅总耗时 / 解码速度 / Token / 估算费用 / 缓存命中率（90%+ 展开）/ 请求数」，支持「压缩空闲 / 真实时间」横轴与大样本自动按槽聚合；
- **请求明细与展开诊断**：服务端分页、模型胶囊筛选、IME 安全中文搜索与 `←`/`→` 翻页；点击单行可展开会话 ID、Response ID、首到达项类型、推理/正文 Token 拆分、净解码耗时与服务档位（`default` / `priority`）；
- **零外部 CLI 展示官方剩余额度**：直接读取会话中内嵌的 `rate_limits` 展示主/次窗口剩余比例与重置倒计时；
- **双模式安全开关**：在「设置」页可随时切换「WAL 安全精确模式」与「纯文本零 SQLite 模式」。

---

## 安全与隐私保证

- **绝不接触凭据**：从不打开或读取 `~/.codex/auth.json`、`~/.codex/config.toml` 或任何环境变量密钥；
- **零对话正文留存**：解析阶段立即丢弃提示词、模型回复、思考摘要、工具参数与工具输出，仅保留计量数字与时间戳；
- **SQLite WAL 零干扰**：
  - 绝不向 `~/.codex/` 目录写入任何文件（插件自身缓存与配置独立存于 `~/.cache/codex-gpt-usage` 与 `~/.config/codex-gpt-usage`，目录权限 `0700`、文件权限 `0600`）；
  - 当 Codex 未运行（不存在 `-wal`/`-shm`）时，严格使用 `mode=ro&immutable=1` 纯 `pread()`，**绝不新建 `-shm`/`-wal` 或触发 checkpoint**；
  - 当 Codex 运行中存在活跃 WAL 时，仅使用 `mode=ro` + `PRAGMA query_only = ON` 执行单次增量查询（`WHERE id > last_id`），毫秒级读完立即关闭连接，绝不阻塞 Codex 回收 WAL；
- **本地服务安全加固**：仅绑定 `127.0.0.1`，启用 Host 白名单（防 DNS Rebinding）、Origin + `Sec-Fetch-Site` + 精确 `application/json` MIME 校验（防 CSRF）、请求体上限（8 KB / HTTP 413）与严格 `Content-Security-Policy`。

更多架构与安全细节请见 [docs/architecture.md](docs/architecture.md)。

---

## 快速安装

仓库已预构建 `static/` 产物，**无需 `npm install`**：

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
```

---

## 本地开发与校验

```sh
npm run check   # JS 语法检查 + 原子重建 static/ + 运行全量单测、WAL 安全测试与服务 E2E 安全测试
npm run dev     # 在 http://127.0.0.1:3499/ 启动本地预览服务
```

## License

[MIT](LICENSE)

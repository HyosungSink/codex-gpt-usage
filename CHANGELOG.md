# Changelog

## [1.3.0] - 2026-12-24

### Added & Performance
- **高性能、无损伤 `.jsonl.zst` 历史压缩会话索引引擎（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - **多后端零依赖流式解压**：自动探测并优先选择 `Python 3.14+ compression.zstd` → `zstandard` → **进程内 `ctypes` `libzstd` 流式解压（128 KB 输入 / 256 KB 输出定长缓冲区，200–330 MB/s 且零子进程开销）** → `zstd -dc --` 只读管道回退；单行严格限制 `64 MiB` 防超长行 OOM；
  - **字节级头部快筛与零大对象解析**：在字节流阶段即用预编译正则识别事件 `type`（兼容可选 `"ordinal"` 字段），直接跳过无关事件，并对 `>4 KB` 的 `response_item` 与 `>8 KB` 的 `item_completed` 仅从首尾边界提取时间戳/类型/ID，绝不反序列化数 MB 工具输出或 base64 图片；
  - **按月分片紧凑压缩缓存与零阻塞后台节流索引（`ZstRolloutCache`）**：缓存采用无损位置数组 + `gzip` 按 `YYYY-MM` 分片原子写入 `~/.cache/codex-gpt-usage/zst-cache-v2/<YYYY-MM>.json.gz`（`0600` 权限，相比冗长 JSON 体积缩小 ~15–25×、仅刷脏分片无写放大）；前台查询 0ms 阻塞、立即返回已缓存历史；`--worker` 模式下单后台守护线程按**由新到旧**顺序以温和协作式节流（每文件让出 ~20% CPU，不调用进程级 `nice`）增量完成历史补全，对损坏归档记录失败签名自动跳过；
  - **分层关联与 `O(log N)` 窗口切片**：将超出 SQLite 保留期的不可变历史 `.zst` 记录与近期活跃会话拆分富化并独立缓存（日常 `today`/`7d` 轮询无需重扫数万条历史），查询与 12 周热力图改用 `bisect.bisect_left` 二分切片；CLI 新增 `--index-zst` 与 `--index-zst-budget` 离线预热参数；
- **前端设置开关与实时索引反馈（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 设置页「数据源与 WAL 只读安全」新增 **「解析历史压缩归档（`*.jsonl.zst`）」** 开关（默认开启）及后端/进度实时状态胶囊；
  - 后台增量索引期间顶栏展示轻量脉冲进度徽章，自动静默刷新临时平滑加速至 `≤3s`，索引完成后自动恢复默认间隔并在页脚展示已纳入的 `.zst` 归档数。

## [1.2.0] - 2026-12-24

### Added & Improved
- **移植 Gemini 插件完整高性能图表引擎（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - **跨空闲时段自动断段**：瞬时曲线（首字 / 正文首字 / 思考 / 总耗时 / 解码速度 / 缓存命中）按空闲阈值 `gapBreakMs` 自动分断，彻底消除多模型在长时间空白区间拉出斜线与色块遮挡的问题；
  - **像素列保峰抽稀与密集态降噪（`decimatePixelColumns`）**：高密度样本按像素列保留首/最小/最大/尾四特征点，自动关闭面积填充、压细线宽（`1.15–1.25px`）并降低右轴次曲线透明度；稀疏态使用 Fritsch-Carlson 单调三次样条平滑曲线（`traceMonotoneCanvas`）与数据圆点；
  - **规整坐标轴与视觉辅助**：引入 `computeNiceYAxis` 生成整洁步长刻度（如 `0 / 2s / 4s / 6s / 8s`），增加压缩空闲轴竖条与底部 `//` 断轴记号、缓存命中 `90%+` 6 档分段缩放与 `//` 纵轴断口、水平均值参考虚线（均首字 / 均耗时 / 均值）及顶部 P95 裁顶小三角；多模型双轴时左右轴图例自动切为中性色避免与分模型曲线冲突；
  - **新增「曲线 / 柱状」视图切换**：柱状图支持按像素槽（`20–72` 槽）自动聚合堆叠（Token / 费用 / 请求数）或分组均值对比（首字 + 总耗时双柱），悬浮提示采用 `rAF` 节流与 `O(log N)` 二分查找，直接展示 TTFT、总耗时、净解码耗时与 Token 数。

## [1.1.0] - 2026-12-24

### Security
- **DOM XSS 与 CSP Nonce 加固**：前后端对 `effort` / `service_tier` 执行严格白名单校验，消除请求明细 `class` 属性注入风险；SSR 响应为每次请求生成随机 `nonce` 并移除 `script-src` 中的 `'unsafe-inline'`，同时补充 `form-action 'none'` 与 `/icon.svg` 的 `default-src 'none'`；
- **Magpie 桌面端与 `magpie web` 沙箱兼容**：移除阻断 `wails://localhost` 嵌入的 `frame-ancestors` 限制，引入每启 192-bit `X-Page-Token` + `Origin: null` 鉴权、`OPTIONS` CORS 预检、显式回环 `connect-src`、前端相对 `api/` 路径与 `page/boot.js` 同源 `/_magpie/service/` 反代放行；
- **HTTP 边界与隐私脱敏**：强制 RFC 9112 HTTP/1.1 `Host` 校验、拒绝协议相对路径 `//evil`、支持 80 端口省略端口校验、收紧无 `Origin` 的 `Sec-Fetch-Site` 检查、严格要求 `body.reset === true`；缓存键改用相对路径（不落盘 `$HOME`）、异常文本脱敏绝对路径、白名单裁剪 `rate_limits` 缓存、原子写文件改用 `os.fchmod(0o600)` 且仅对应用专用目录执行 `0700`。

### Fixed
- **后端遥测与 SQLite WAL（27 项）**：
  - 彻底分离 `token_usage_record` 与旧版 `event_msg:token_count` 累加器，消除混序/空 `response_id` 2× 重复计数与首轮时间轴破坏；支持 `token_count` 压缩回滚与差分计算，优先扫描 `sessions/` 防止旧 `archived_sessions/` 覆盖活跃记录；
  - SQLite 自动发现最高编号 `logs_<N>.sqlite`；先 `resolve()` 符号链接再检测 `-wal`/`-shm`/`-journal`；`immutable=1` 增加读前/读后 `(st_dev, st_ino, st_size, st_mtime_ns)` 与边车 TOCTOU 复核及 `mode=ro` 回退；冷启动通过 `idx_logs_ts` 跳扫并用 `200,000` 行窗 + `450ms` 预算增量推进，**读完立即关闭连接**，0 命中行同样持久化游标与轮转重置；
  - 清洗 `NaN`/`Infinity`/孤立 UTF-16 代理与 `bool` 浮点，`--worker` 改用有界 `stdin.buffer.readline(65537)` + `ensure_ascii=True`，损坏缓存可自动自愈；
  - 修复 Span 独占消费、互斥来源防混源拼接、`0 <= ttft_ms <= tt_answer_ms <= duration_ms`、`2000 tok/s` 上限、新增 `web_search_call`/`mcp_tool_call`/`local_shell_call`/`computer_call`/`CommandExecution` 解析、严格前缀定价（`o3-pro`/`gpt-5-pro`/`flex`/拒绝未知未来型号错算）、rollout 直接提取 `service_tier`、按日精确 DST 与 Py3.9 `parse_iso_ms` 兼容、过期额度判定与多 `limit_id` 隔离，以及 `>4,000` 样本分桶加权均速；
- **Magpie 服务与构建（22 项）**：
  - 将 Worker stdout 替换为带 `16 MiB` 上限的手动 `StringDecoder` `\n` 拆帧，严格校验 JSON 对象防止 `"null"` 打崩宿主；修复 `stdin`/`proc` 报错孤儿进程、超时并发脑裂、`saveSettings` 串行化与缓存围栏（禁超时盲重试）、`readJsonBody` 中断泄漏与硬截断、监听后持久化 `server.on("error")`、`HEAD /` 短路与 `(mtimeMs, size, ino)` 静态缓存校验；
  - `index.mjs` 拒绝布尔端口并在运行中端口变化时自动回收重启；`package.json` 补齐 `engines`、`docs/architecture.md` 打包条目与 Python/构建产物语法校验；
- **前端面板、图表、主题与无障碍（18 项）**：
  - 补全 `≤250` 笔请求的客户端模型与关键词筛选；修复 `#req-page-size` 回车不刷新、改每页条数未重置偏移与 `rows_per_page > 250` 静默截断；串行化设置保存队列并支持失败回滚、重载标志累积与焦点/滚动保持；修复中文 IME `compositionend` 丢搜索、静默轮询冲掉设置页、`cancelObsoleteInflight` 误杀周期切换与冷启动双查询瀑布；
  - Canvas 图表支持单点/孤立点圆点标注、`NaN` 断线、活跃轴防溢出、全零 TTFT 双轴、`ResizeObserver` 自适应、同槽多模型悬停、分桶单次均值、P95 裁顶提示与触摸交互；Token 环形图纳入 `cache_write` 并精确归一化至 360°；`money(null)` 显示 `—`；修复 12 周热力图列优先 12×7 布局与 12 周计数、过期额度中性弱化、顶栏 SQLite 缺失/报错徽章、快捷键修饰键守卫、深浅主题 WCAG AA 对比度与系统切换重绘、全套无障碍 ARIA/键盘焦点支持、窄屏响应式与完整中文本地化。

## [1.0.0] - 2026-12-24

### Added
- 首个正式版本：免网关代理、纯只读 **Magpie 页面插件**（默认端口 `3499`，支持通过 Magpie 插件选项自定义端口）；
- **双数据源毫秒级 TTFT 还原引擎（`scripts/codex_usage.py`）**：主读 `~/.codex/sessions/**/*.jsonl`，可选开启 WAL 安全只读增量读取 `~/.codex/logs_2.sqlite`，支持设置页一键切换纯文本零 SQLite 模式；
- **安全加固本地服务（`index.mjs` / `service.mjs` / `page/boot.js`）**与 **交互式观测前端（`ui/` → `static/`）**；
- **自动化验证套件（`tests/test_codex_usage.py`）**。

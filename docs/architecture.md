# 架构与安全设计（Architecture & Security）

## 目录结构

```text
codex-gpt-usage/
├── package.json              # Magpie 页面插件清单（port: 3499）、engines 与 npm 脚本
├── index.mjs                 # Magpie 插件入口（并发 stop/start 串行锁与端口变更回收）
├── service.mjs               # 本地只读 HTTP 服务、每启沙箱 Token 与有界异步 Python Worker 管理
├── page/
│   ├── index.html            # Magpie WebView 引导页（含本地化加载态与重试按钮）
│   ├── boot.js               # 桥接握手、回环与 magpie web 同源反代校验跳转脚本
│   └── icon.svg              # 侧栏与 favicon 图标
├── scripts/
│   ├── codex_usage.py        # 单源只读解析引擎（rollout JSONL / .jsonl.zst 流式分片 + WAL 安全增量 logs_<N>.sqlite）
│   └── build_ui.mjs          # 零依赖原子静态资源构建脚本（随机独占临时文件）
├── ui/
│   ├── app.js                # 仪表盘前端源码（Canvas 图表、客户端/服务端筛选分页与设置队列）
│   └── style.css             # 浅色/深色双主题（WCAG AA 对比度 + 无障碍焦点环）样式源码
├── static/                   # 预构建静态产物（app.js / style.css / icon.svg / index.html）
├── tests/
│   └── test_codex_usage.py   # 全栈安全、WAL 零干扰、精度不变量与前后端回归测试套件
└── docs/
    └── architecture.md       # 本文档
```

## 数据流与关联算法

1. **会话扫描（`~/.codex/sessions/**/*.jsonl` 与 `*.jsonl.zst`，可选 `archived_sessions`）**：
   - 活跃 `.jsonl` 按相对路径键（绝不把 `$HOME` 或 OS 用户名写入磁盘缓存）与 `(size, mtime_ns)` 做增量文件缓存（`~/.cache/codex-gpt-usage/rollout-cache-v3.json`，损坏自动自愈）；
   - 历史压缩 `.jsonl.zst` 由 `ZstRolloutCache` 管理：自动选用 `stdlib compression.zstd` / `zstandard`（开启 `read_across_frames=True`）/ 进程内 `ctypes libzstd` 流式解压（128 KB 输入 / 256 KB 输出定长块，严格校验 EOF 帧完整性 `ret == 0`，无临时解压文件，单行上限 `64 MiB` 并保留首尾边界）或 `zstd -dc --` 管道回退；采用字节级头部正则快筛跳过无关事件（保留 `thread_settings_applied` 完整还原 `service_tier`），对超大 `response_item`（含 `encrypted_content` 回退保护）与 `item_completed`（仅从尾部提取时间戳）免反序列化大对象；
   - 缓存采用紧凑无损位置元组（内存态同样以元组 + `sys.intern()` 存放，显著降低 20 万级记录常驻内存）+ `gzip(level=1)` 按 `YYYY-MM` 分片原子落盘至 `~/.cache/codex-gpt-usage/zst-cache-v3/<YYYY-MM>.json.gz`（`0600` 权限、64 MiB 解压上限、`zlib.error` 损坏自动删片自愈、仅刷脏分片、已删除 `.zst` 自动淘汰）；前台查询永不阻塞，单后台守护线程按**由新到旧**顺序以温和协作式节流增量补全（空闲零唤醒，关闭 `include_zst` 立即中断解码并释放内存；永久损坏归档签名持久化至分片防重复失败，瞬时 `OSError` 支持退避重试）；
   - 扫描顺序严格优先 `sessions/`、再 `archived_sessions/`，并在关闭归档开关时保留归档缓存条目避免重复全量解析；
   - 分层关联与多级记忆化：按 UTC 日界量化 15 天 SQLite 保留截断防止跨日漂移，不可变历史 `.zst` 记录按单文件富化缓存一次，近期会话单独执行 SQLite 两阶段关联后归并；时间范围筛选与 12 周热力图使用 `bisect.bisect_left` 二分切片，并对同数据切片的聚合/序列/热力图做记忆化缓存与 `O(limit)` 无拷贝翻页；
   - 单文件内将 `token_usage_record` 与旧版兜底 `event_msg:token_count` 独立收集、互不污染轮次累加器，仅当整文件无 `token_usage_record` 时才启用 `token_count`（支持上下文压缩回滚与 `total_token_usage` 差分）；
   - 覆盖 `custom_tool_call` / `function_call` / `web_search_call` / `mcp_tool_call` / `local_shell_call` / `computer_call` 及其 `*_output` 与 `CommandExecution` 事件，提取 `service_tier`、推理档位与内嵌 `rate_limits`（按 `limit_id` 分桶并标注是否已过期），同时立即丢弃所有对话正文、思考摘要与工具内容。

2. **WAL 安全增量日志关联（自动发现最高编号 `~/.codex/logs_<N>.sqlite`，可选）**：
   - 符号链接先 `resolve()` 后同时检测目标同目录 `-wal` / `-shm` / `-journal` 边车文件；
   - 无活跃边车时使用 `mode=ro&immutable=1` 纯 `pread()`，并在**读前与读后双检** `(st_dev, st_ino, st_size, st_mtime_ns)` 与边车状态，遇竞态变更或 `DatabaseError` 自动丢弃并单次回退 `mode=ro` 重读；
   - 活跃 WAL 时在单个 `BEGIN DEFERRED` 只读事务中利用 `idx_logs_ts` 索引冷启动跳扫至 14 天内最小 `id`，以 `200,000` 原始行窗和 `450ms` 时间预算分批增量读取，`fetchall()` 结束后**立即关闭 SQLite 连接**，随后在连接外做正则解析、裁剪与缓存落盘（`~/.cache/codex-gpt-usage/sqlite-timing-cache-v3.json`），即使命中 0 行也会持久化游标与轮转重置；
   - 两阶段独占关联（`consumed_spans` 防重复绑定）：先按唯一 `item_id` / `response_id` 精确匹配，再按 `(thread_id, ±3.5s)` 时间窗口兜底（同时校验 `send_ms <= end_ms` 且 `response_id` 不矛盾）；
   - `enrich_record` 严格互斥 SQLite 与 rollout 来源（杜绝混源拼接时间），并强制 `0 <= ttft_ms <= tt_answer_ms <= duration_ms`、`thinking_ms <= duration_ms` 与 `2000 tok/s` 异常速度上限。

## 安全威胁模型与缓解措施

| 风险面 | 缓解措施 |
| :--- | :--- |
| **损坏 Codex SQLite WAL / 阻塞回收** | 先 `resolve()` 再检查 `-wal`/`-shm`/`-journal`；空闲期 `immutable=1` + 读后 TOCTOU 复核；活跃期 `mode=ro` + `PRAGMA query_only=ON` 限窗读完立即 `conn.close()`；设置页支持一键零 SQLite 纯文本模式。 |
| **凭据与对话隐私泄露** | 绝不读取 `auth.json`、`config.toml` 或 API Key；绝不将 prompt/reply/tool 内容写入缓存或响应 JSON；缓存键使用相对路径、错误文本脱敏绝对路径；`rate_limits` 仅保留白名单标量字段；应用专用目录 `0700`、原子临时文件 `fchmod(0600)` 且不改动通用父目录权限。 |
| **Magpie 沙箱隔离与跨站 CSRF** | 仅绑定 `127.0.0.1`；强制校验 RFC 9112 回环 `Host`（兼容 80 端口省略）与严格 origin-form URL（拒绝 `//evil` 与 `/\evil`）；Magpie 桌面端与 `magpie web` 在 `<iframe sandbox="allow-scripts">`（不透明 `Origin: null`）或同源反代下嵌入页面，因此服务端有意**省略 `frame-ancestors`**，改为每次启动生成 192-bit `X-Page-Token` 并通过 `timingSafeEqual` 验证，支持 fail-closed 校验的回环反代同族 `X-Forwarded-Proto/Host` 或引号感知 RFC 7239 `Forwarded` 注入 CSP，兼容局域网纯 HTTP 无 `Sec-Fetch-Site` 的 Token 鉴权（且不绕过已知 `forwardedOrigin` 校验），结合 `OPTIONS` 预检、精确 MIME `application/json`、`8 KB` 请求体拒收（`413`）与 `128 KB` 套接字硬断流防御 CSRF 与跨站读取。 |
| **DOM XSS / 脚本注入 / 恶意跳转** | 前后端对 `effort`/`service_tier` 执行白名单校验且所有动态文本经 `esc()` 转义；SSR 响应为每次请求生成随机 CSP `nonce`（禁用 `script-src 'unsafe-inline'`），显式放行本机回环与经校验的反代 `connect-src` 并启用 `object-src 'none'; base-uri 'none'; form-action 'none'`；转义 `</script`、`<!--`、`<`/`>`/`&`/`\u2028`/`\u2029`；`/icon.svg` 附加严格 `default-src 'none'`；`page/boot.js` 仅允许跳转至无凭据 `http:` 回环地址或同源 `/_magpie/service/` 前缀反代路径。 |
| **历史压缩会话解压 CPU / 内存与磁盘损伤** | 绝不在 `~/.codex/` 内解压或写入临时文件；采用定长流式解压（`128 KB / 256 KB`）+ EOF 帧完整校验 + `64 MiB` 单行上限保留首尾边界防 OOM + 字节级快筛跳过数 MB 工具输出；内存态使用紧凑元组 + `sys.intern()` 控内存、关闭开关即释放；按 `YYYY-MM` 分片仅刷脏月避免写放大；`SIGTERM` / `stdin EOF` 平滑落盘且原子写以 `BaseException` 清理临时文件，单后台线程空闲零唤醒。 |
| **Worker 崩溃、OOM 与进程泄漏** | Python `--worker` 采用有界 `stdin.buffer.readline(65537)`、`ensure_ascii=True`、有限数/孤立代理清洗；Node `service.mjs` 采用带 `16 MiB` 上限的手动 `StringDecoder` `\n` 拆帧，拒绝 `null`/非对象帧并立即回收异常子进程；`saveSettings` 串行化并加缓存围栏（禁超时盲重试）；`index.mjs` 串行化停启并在端口变更时自动回收旧实例，监听后挂载持久 `server.on("error")` 防宿主崩溃。 |

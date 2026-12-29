# Changelog

## [1.8.4] - 2026-12-29

### Round 8 全栈审查修复（27 项：崩溃修复、断流重试防污染、Fast/标准速度拆分、零损伤 SQLite 与对账性能加固）
- **P0 崩溃与测速精准度（`scripts/codex_usage.py`）**：
  - 修复先查「全部」再切回「今天/近 7 天」时 `hist_summary_is_stale` 未初始化触发的 `UnboundLocalError`；
  - 重构断流重试防护链：`SqliteTimingStore.lookup_with_id` 改为优先匹配精确 `response_id`、逆序遍历 `item_ids` 并强制 OpenAI 16 位十六进制前缀一致性且优先选择已绑定 `resp_id` 的 span；`_parse_rollout_bytes_iter` 在同轮 OpenAI ID 前缀切换或 `token_usage_record` 前缀不一致时自动清理废弃 Attempt 1 边界与 item；4 条富化路径统一拦截 `reasoning_tokens == 0 && first_item_type == "reasoning"` 物理不可能组合，并限制 `_ingest_rows` 跨前缀错误合并；
  - 将稳态测速最低输出门槛 `MIN_STEADY_DECODE_TOKENS` 从 `30` 提升至 `150`（隐含上限 `187.5 tok/s`），彻底消除标准档与 Fast（`priority`）档的短输出幸存者偏差，并递增 `PARSER_REV = 7` 与 `SQLITE_TIMING_INGEST_REV = 2` 自动增量重建受影响缓存。
- **Fast vs 标准速度拆分 & 异常耗时隔离（`scripts/codex_usage.py` / `ui/app.js`）**：
  - 概览总计与分模型指标新增 `avg_speed_fast` / `speed_count_fast` / `avg_speed_std` / `speed_count_std` 拆分统计（兼容保留 `avg_speed`），并在概览 KPI、模型迷你榜与右侧分布榜直观展示 `标准 / Fast` 双速；
  - 四条富化路径为 Rollout Candidate 2 补齐 `not is_compaction` 护栏，避免系统压缩污染 `avg_duration_ms` 与耗时曲线；
  - `turn_aborted` 始终清理残留轮次并标记刚落盘的异常中止回合（`is_aborted` 写入打包位标志 bit 4 / 列存 bit 6），在「请求明细」保留完整耗时，同时从均首字、均耗时、均速与趋势曲线中排除，并新增 `>=60s & <5 tok/s` 极端挂死流降级护栏。
- **对账引擎、多账号隔离、零损伤安全与高性能（`scripts/codex_usage.py` / `service.mjs` / `ui/app.js` / `ui/style.css`）**：
  - 修复多账号并发对账：`windows` 按时间排序，仅在 `win_first_ts >= prev_win_end_ts` 时记录重置（零负时长伪重置），`current_rem_pct`/`last_ts_ms` 严格取最晚 `win_tail_ts`，`step_points` 保证时间单调不倒流，跨账号分歧 `credits_ledger` 按源独立核算；
  - `query_reconcile` 的 `ReconHistStore` 内存缓存键与活跃 `_cache_gen` 解耦，彻底消除存在跨 15 天会话时每次新对话触发 9.4s / 400 MB 重建；
  - UTC 零点冷热切换前保留已在 `_file_entries` 中的未索引冷 `.jsonl`，防止零点瞬间数据缺口；`_file_could_overlap_quota_range` 前置窗扩展至 35 天支撑 `30d`/老 Credits 回溯；`_downsample_recon_points` 严格保证输出 `<= max_points`；`_resolve_price_mult` 按记录历史时间戳判断 `ULTRAFAST_PROMO_END_TS`；`ZstRolloutCache` 发现缓存支持 4 槽隔离并清理已停用额外目录 SQLite store；
  - SQLite 零损伤最后边界加固：可写目录仅存在 `-wal` 无 `-shm` 时强制走 `immutable=1` 纯只读，绝不在 `~/.codex/` 中创建 `-shm`；`.jsonl.zst` 解压新增 512 MiB 单文件总量上限；`_ForkReplayGuard` 容忍祖先倒序时间戳且仅在 `ts_tracker.is_flattened` 确认后关闭；
  - `service.mjs` 报错路径脱敏改为先全量脱敏再截断并同步扩展 `/Volumes/`、`/Library/`、含空格与 Windows `/` 路径覆盖，同时拆分 `lastZstIndexing` 与 `lastQuotaIndexing` 防止额度索引被误杀；
  - `ui/app.js` / `ui/style.css`：切 Tab 重武装 `scheduleAutoRefresh()`、`<select>` 展开 400ms 内防 `pointermove` 误关与 `blur` 清理、对账 `//` 按真实 `dt` 排序、消除概览 `#chart-meta-pill` 首帧文字闪烁、`fetchReconcile` 归一化后再写入 `state.reconcileKey`、修复窄容器下饼图 + 图例边缘裁切。

## [1.8.3] - 2026-12-29

### Round 7 全栈审查加固（30 项：SQLite/解析/四路一致、离线与后台缓存、对账引擎抗抖动、服务 IPC 与前端图表）
- **SQLite 时序、解析器与四路一致性（`scripts/codex_usage.py`）**：
  - 修复跨用户只读 WAL 的 `immutable=1` 安全回退因恒检测侧车而永远返回 `trust_snapshot=False` 的失效缺陷；
  - 将 `trailing_reasoning` 持久化写入打包 `flags`（bit 3）并在 4 条富化路径与 SQLite 路径同步生效，修复 >15 天 `strip_old_item_ids=True`、长回合 `item_ids>=24` 及「先工具调用后中断」场景下 `done_ms` 恢复失效的问题；
  - `SqliteTimingStore._ingest_rows` 禁止匿名或重复 `last_model_response_id` 劫持未吐首字的活跃 span，HTTP 重试保留 `pending_meta`，`_resp_index` 按质量优先级防残缺 span 覆写；
  - `lookup_with_id` Step 1 校验 `thread_id`/`response_id`、Step 4 校验 OpenAI ID 前缀，多源重复 rollout 支持回退查已同步源的精确 SQLite 时序；
  - `_ForkReplayGuard` 为无祖先 `session_meta` 的 `forked_from_id` 会话补齐 `token_usage_record` 开场回放剥离；
  - 增量尾读解析器 `_parse_rollout_file_incremental` 增加 `_tainted` 标记与 `OSError` 清理，杜绝中途 I/O 失败留下半修改状态导致重复计数，并收紧半行偏移校验；
  - Rollout 快路径正则 `_extract_pref_id_b` 严格优先提取 `"id"` 再回退 `"call_id"`，对齐 `json.loads`。
- **缓存保活、后台索引与对账引擎（`scripts/codex_usage.py`）**：
  - 扩展 `.codex` 目录暂时离线/未挂载及对账关闭 `include_zst` 时不再误删既有磁盘分片与时间线缓存；
  - `QuotaTimelineCache._index_one_file` 捕获 `ZstdError` 等全部解压异常并隔离坏文件；`collect_events` 在后台索引运行中不再同步阻塞 IPC worker 3 秒并采用队列合并；
  - `ZstRolloutCache` 新增 `_evict_gen` 使 `_zst_meta_val` 及时释放已驱逐的历史 `rows` 内存；后台索引期间不复用旧 `hist_summary_hash` 加载过期 `ReconHistStore`；
  - 对账引擎支持按 `resets_at` 聚类防止多账号同套餐假重置与成本混算、`credits_ledger` 过滤 30 分钟瞬时回弹并采用前序 LWM 锚点、超 400 点折叠求和且按计价类别隔离、`query_reconcile` 生效 `source` 过滤、裁剪周期锚点视觉钳位并动态扩展 `30d`/老 Credit 用量回溯窗口；
  - `_safe_error_text` 扩展覆盖无引号含空格路径与更多根目录，`_format_quota` 正确标注 `30d` 窗口。
- **Node 服务与前端 UI（`service.mjs` / `ui/app.js`）**：
  - `service.mjs` 写入 stdin 前校验 64 KB 上限（超限即时返回 HTTP 413）、处理 `id: null` worker 错误帧不再挂死 60s，并补齐 `POST /api/settings` `readJsonBody` 错误脱敏；
  - `ui/app.js` 切断对账页对 `state.data.zst` 的 3 秒无限轮询（恢复空闲休眠）、对齐 Credits 累计曲线与缩放 KPI 纯计价口径、过期缩放自动清 `state.reconZoom`、保存设置时中止在途对账请求、修复「请求明细」Tab 重拉与单点底部曲线/折叠标记重叠及倒置自定义日期归一化。

---

## [1.8.2] - 2026-12-28

### 解码测速三大根因加固（缓冲突发护栏 + 跨线程 SQLite 防串线 + 中断流耗时恢复）
- **四条富化路径 100% 同步新增 `is_buffered_burst` 护栏（`scripts/codex_usage.py`）**：
  - 首字占比 `ttft / duration >= 90%`（解码窗口不足 10%）；或
  - 首字占比 `ttft / duration >= 78%` 且解码尾段 `< 2500ms`（服务端/网络憋包后的短尾集中吐出）；或
  - 首项为 `reasoning` 伴随 `<= 100ms` 瞬时刷出、`ttft / duration >= 70%` 且（解码尾段 `< 2500ms` 或长停顿 `ttft >= 10s`）；
  - 命中护栏的样本自动降级为 `e2e`（端到端速度），过滤 125–231 tok/s 憋包假尖峰，同时完整保留 Fast（`priority`）档正常首字占比与长解码段的真实 100–116 tok/s 样本。
- **修复多会话并发下的 SQLite `last_model_response_id` 跨线程串线（`SqliteTimingStore` + `enrich_record`）**：
  - 按 OpenAI 16 位十六进制 ID 前缀校验 `resp_*` 与 `rs_`/`msg_`/`ctc_*` 的归属，禁止将无 `thread_id` 日志中的 `last_model_response_id` 错绑到其他并发会话；
  - `lookup_with_id` 与 `enrich_record` 同步拒绝跨线程或前缀冲突的 SQLite span，彻底消除并发会话互借耗时导致的 168–218 tok/s 假尖峰。
- **修复流式中途被打断（`response.output_item.interrupted`）导致的旧 `done_ms` 截断（四条富化路径 + SQLite 路径）**：
  - 当无已完成工具调用且最后一个已完成 item 为 `rs_*`（或 SQLite span 存在未落盘的流式中断项）且 `ts_ms` 在其后 `> 500ms` 到达并含实质正文/工具输出时，自动恢复为 `ts_ms`，将误算为 324 tok/s 的中断流精确还原为真实 50 tok/s 稳态速度。

---

## [1.8.1] - 2026-12-27

### 深度稳定性、性能与对账图表加固
- **服务层修复（`service.mjs`）**
  - 将 `sanitizeErrorPaths()` 提升至模块顶层作用域，彻底修复 `/api/settings` 与全局异常捕获中触发 `ReferenceError` 的严重缺陷，并同步应用于 `/api/data` 与 `/api/reconcile` 的 HTTP 500 路径脱敏。
- **后端引擎、并发缓存与对账修复（`scripts/codex_usage.py`）**
  - 修复 `QuotaTimelineCache` 后台线程退出清标志竞态（仅当 `self._bg_thread is threading.current_thread()` 时复位）、落盘写锁与失败恢复 `_dirty = True`、锁内复核 `cancel_event`、队列改用 `deque`、磁盘 gzip 加载移出 `_lock`、权限修复自动重检 `os.access` 与已删会话条目裁剪；
  - 清理过往遗留的旧版本缓存文件（`quota-timeline-v<old>` / `rollout-cache-v<old>` / `sqlite-timing-cache-v<old>`）与孤立 `.tmp-recon-hist-*.bin`；
  - 修复 `query_reconcile(period="1h")` 缓存键按 30 秒时间桶滚动防永久陈旧、复用内存 `_recon_hist_mem_store` 与稳定 `data_memo` 避免重复解压历史分片；CLI 模式下 `--index-zst` 先于 `--reconcile` 执行，且同步模式下超 32 个冷 `.jsonl` 首次查询自动同步落分片不丢数据；
  - 修复多源并行不同订阅套餐误切连续订阅周期（按 `(limit_id, source_id)` 检查插入套餐）、`credits_ledger.latest_balance` 与曲线末尾 `lwm_bal` 对齐及 >400 点降采样始终保留首尾基线与充值点；
  - 补齐 SQLite Candidate 1 与全部 4 条 Rollout 富化路径的 `done_ms` 截断恢复（校验 `sq_exec_ms` / `done_ms` 范围、`thinking_ms = max(sq, rl)`、`done_ms <= first_item_ms` 与多思考块 `done_ms < first_msg_ms`），以及 `PARSER_REV = 6` 在 `rollout-cache` / 分片流中的一致性迁移与损坏分片同月条目联动驱逐；
  - 增量解析器持久化 `speculative_q_lids` 并将未换行尾部的增量扫描改为 64KB 逆向块扫 + 256KB 流式读取（O(1) 内存）；`_denoise_quota_series_points` 改为 O(N) 分桶聚类；跨用户只读 WAL 回退 `immutable` 时校验 `trust` 且不清空已有跨度缓存。
- **前端交互、对账缩放与样式修复（`ui/app.js` / `ui/style.css`）**
  - 彻底修复 macOS 原生 `<select>` 取消关闭后 `selectInteracting` / `pointerDownInMount` 永久卡死自动刷新的问题（不置 `pointerDownInMount`，并在 `pointermove` / 外部 `pointerdown` / `change` / `blur` / 超时兜底释放）；
  - 修复 `reconBrushDragging` 在丢捕获/切后台/失焦/重绘下的状态复位，以及 `syncZoomUi()` 先于 `renderMain()` 更新缩放后虚线与均值参考线、同步刷新明细徽章数；
  - 缩放视图下 `xOf` 配合 `ctx.clip()` 消除边缘伪折线，Credits 纵轴、底图曲线与悬浮吸附严格限定在 `[domStart, domEnd]`；
  - 对账页已有数据时发生刷新失败同样展示内联错误横幅并支持重试，切换 Tab 消除重复请求与三次重绘、切离对账页立即反馈加载态，顶栏更新时间随当前页同步；
  - 对账明细表改用已定义的 `.table-scroll` 并补齐列对齐、行悬停/展开/键盘焦点反馈及 `.recon-subnav` 方向键导航，替换硬编码色值并清理死样式。

---

## [1.8.0] - 2026-12-27

### 全面审计修复：压缩位解包、拍平 Fork 保全、写栅栏与前端下拉/刷新可靠性加固
- **后端解析、缓存与对账修复（`scripts/codex_usage.py`）**
  - `_unpack_raw_record_one()` 补全 `"is_compaction": bool(flags & 4)` 解包，确保近 15 天 `.jsonl.zst` 与冷 `.jsonl` 的服务端压缩记录不再绕过排速保护；
  - `_ForkReplayGuard` 在 `_FlattenedTsTracker.cand` 命中（拍平时间戳历史文件）时自动停用，避免拍平 Fork 会话被误清空（`PARSER_REV` 升至 `6` 精准重扫空记录缓存，`QUOTA_TIMELINE_CACHE_VERSION` 升至 `4`）；
  - `_handle_compacted_event` 改用 copy-on-write 替换 `rec_list[-1]`，防止增量续读原地修改污染 `_recent_enrich_cache`；`token_usage_record` 补齐 `prev_boundary_kind == "compacted"` 标记，Pass-1/Pass-2 SQLite 关联跳过压缩记录防止误抢相邻正常请求跨度；
  - `last_item_done_ms` 改为单调取 `max`，`sq_done` / Rollout `done_ms` 恢复补齐 `AgentMessage` 缺 `completed_at_ms` 及多项工具调用 `OutputItemAdded` 漏网边界（四条富化路径 100% 同步）；
  - 修复 `credits_ledger.avg_usd_per_credit` 仅使用全定价区间费用 `total_cred_priced_cost` 作为分子；
  - `_extract_quota_transitions_from_file()` 移除死分支、覆盖第 3 行起的祖先 `session_meta` 检测，并改用有界 `_iter_plain_jsonl_lines()` 防止超大单行撑爆内存；
  - 修复 `QuotaTimelineCache` 后台线程退出与重入队竞态，确保队列永不滞留。
- **服务层安全与并发屏障（`service.mjs`）**
  - `saveSettings()` 在入口同步递增 `settingsWritesInFlight` 并清理查询缓存，`queryReport()` / `queryReconcile()` / `getSettings()` 统一通过 `while (settingsWritesInFlight > 0)` 等待写入完成；
  - 新增 `sanitizeErrorPaths()` 统一脱敏 Worker 异常 `stderr` 与 HTTP 500 错误中的本机绝对路径。
- **前端交互与样式修复（`ui/app.js` / `ui/style.css`）**
  - `bindEvents()` 改为 `querySelectorAll("[data-action='refresh']")` 并按 `data-refresh-scope` 区分数据刷新与对账刷新，解决错误横幅导致工具栏刷新失灵以及 `?tab=reconcile` 初始报错死锁；
  - `isEditableFocused()` 对 `<select>` 改为仅在实际交互展开下拉期间暂停静默轮询，选完来源或 TTFT 子维度后立即恢复 10 秒自动刷新；
  - `#source-select` 改绑 `state.selectedSource` 消除刷新中回弹；Reconcile 页全部控件补入 `captureFocusTarget()` 且表格行补齐键盘展开；
  - 环形图 `.token-pie-wrap` 独立建 `container-type: size` 按自身尺寸缩放中心字号（杜绝小环撞框）并扩大英文图例预留与断点防裁切；悬停环形图/热力图纳入 `isChartHovered` 保护且隐藏 tooltip 时同步复位 `.is-active`/`.is-dim`；修复未定义 `--surface-soft`、IME 期间 `.spinning` 残留与旧移除控件死代码。

---

## [1.7.17] - 2026-12-27

### 将「刷新」按钮从顶栏移入下方主内容卡片工具栏
- 移除顶栏右侧的 `刷新` 按钮，进一步精简顶栏；
- 在「概览」图表卡片工具栏（`.analytics-toolbar` 右侧，紧邻样本状态胶囊）以及「请求明细」「额度对账」页各自工具栏内就近放置 `刷新` 按钮，视觉更紧凑顺手（`ui/app.js` / `ui/style.css`）。

---

## [1.7.16] - 2026-12-27

### 移除顶栏明暗主题切换图标按钮
- 去掉顶栏右侧的月亮/太阳主题手动切换按钮（`data-action="theme"`），保持顶栏更精简并继续自动跟随系统外观（`ui/app.js`）。

---

## [1.7.15] - 2026-12-27

### 图表「首字 / 耗时」子维度切换改为紧凑下拉列表
- 将图表工具栏原先横向铺开的 5 个子维度按钮（`双轴（首字 + 总耗时）` / `仅首字 TTFT` / `正文首字` / `思考时长` / `仅总耗时`）收拢为统一的紧凑下拉选择器（`<select class="source-select ttft-mode-select">`），大幅节省工具栏横向空间并减少换行（`ui/app.js` / `ui/style.css`）。

---

## [1.7.14] - 2026-12-27

### 顶栏更新时间改为绿色胶囊徽章样式
- 将顶栏 `更新于 HH:MM:SS`（`.brand-sub`）改为带绿色圆点的主题绿胶囊徽章样式（`--accent-soft` / `--accent-strong`，等宽数字防跳动），视觉更醒目且兼顾亮/暗色主题（`ui/style.css`）。

---

## [1.7.13] - 2026-12-27

### 移除概览左卡 TTFT 与真实解码速度右上角重复的纯百分比胶囊
- 去掉 `平均首字耗时 (TTFT)` 与 `真实解码速度` 标题右侧无标签的纯百分比胶囊（相关覆盖率与缓存命中率已在下方明细行完整展示），减少视觉歧义并为标题留出更宽裕空间（`ui/app.js`）。

---

## [1.7.12] - 2026-12-27

### 精简顶栏状态区，仅保留更新时间
- 移除顶栏 `.brand-inline` 中的 `WAL 安全精确` 模式徽章与请求耗时后缀（`· XXms`），仅展示简洁的 `更新于 HH:MM:SS`（`Updated HH:MM:SS`）（`ui/app.js`）。

---

## [1.7.11] - 2026-12-27

### 顶栏多目录来源切换统一改为紧凑下拉列表
- 取消多目录来源数量 `<= 4` 时的分段按钮组，统一渲染为带自定义下拉箭头的 `<select class="source-select">` 下拉选择器（`全部 (N)` / `本机` / 其余设备目录），大幅节省顶栏横向空间并与额度对账档位下拉框风格一致（`ui/app.js` / `ui/style.css`）。

---

## [1.7.10] - 2026-12-27

### 概览左卡 TTFT 与真实解码速度副指标改为逐项分行展示
- 将原先以 `·` 拼接在同一段中的副指标（`精确日志 / 会话估算 / 覆盖` 与 `平均总耗时 / 缓存命中 / 稳态测速次数`）改为每项独立一行（`.kpi-sub-list` / `.kpi-sub-item`），彻底消除窄列下词中断行（如「缓 / 存命中」），左右两栏各 3 行视觉对齐更整洁（`ui/app.js` / `ui/style.css`）。

---

## [1.7.9] - 2026-12-27

### 右卡活跃热力图收敛为近 24 周并彻底消除中间卡片图例越界重叠
- **近 24 周热力图与三列均衡比例（`scripts/codex_usage.py` / `ui/app.js` / `ui/style.css`）**
  - 将概览右卡活跃热力图由 `32 周（224 天）` 缩减为 `24 周（168 天）`（前端同步取近 168 天确保刷新立即生效），`.overview-bento` 三列权重调整为 `1.06fr : 1.14fr : 1fr`，显著放大中间「Token 构成与费用」卡片可用空间，同时改善左卡标题留白；
  - 修正 `.token-pie-wrap` 预留图例宽度（`calc(100cqw - 184px)`）、居中对齐并增加 `.kpi-cell` / `.token-pie-body` 裁剪保护，彻底避免百分比列越界覆盖右卡边界。

---

## [1.7.8] - 2026-12-27

### 升级概览「Token 构成与费用」环形图：放大尺寸并移植 Gemini 插件的双向悬停交互
- **放大自适应环形图（`ui/app.js` / `ui/style.css`）**
  - 将原 `78×78` 静态小圆环升级为响应式容器自适应大环形图（`118px–196px`），采用 `describeDonutSlice` 独立扇区路径（扇区间留白分隔、小占比最小可见角 `10°` 保障、单扇区无缝整环），中央展示加粗总计与「总计 / Total」副标签；
  - 右侧图例升级为圆点 + 名称 + 紧凑数值 + 百分比列，窄容器下自动隐藏百分比列防裁切，同时微调三列 Bento 比例为 `1.02fr : 1fr : 1.38fr`。
- **双向悬停高亮与精确悬浮提示**
  - 悬停（或键盘聚焦）任意环形扇区或右侧图例行时，对应扇区平滑放大（`scale(1.045)` + 微提亮）、其余扇区柔和降暗（`opacity: 0.42`）、对应图例行点亮圆角底色；
  - 同步弹出跟随光标的悬浮提示卡，展示分类色块、精确两位小数占比与千分位完整 Token 数。

---

## [1.7.7] - 2026-12-27

### 收窄概览左卡（TTFT + 真实解码速度）宽度，让 32 周热力图与 Token 构成更舒展
- 调整 `.overview-bento` 三列宽度比例由 `1.35fr : 0.9fr : 1.15fr` 优化为 `1.05fr : 0.95fr : 1.4fr`（中屏双列由 `1.35fr : 1fr` 调为 `1.1fr : 1fr`），同时微调左卡内部列宽比（`1.08fr : 0.92fr`）、字号与内边距，消除模型测速列表中间的多余留白并保持指标单行紧凑不折行（`ui/style.css`）。

---

## [1.7.6] - 2026-12-27

### 修复服务端上下文压缩、截断结束时间与短尾缓冲思考导致的 `100+ tps` 虚假解码测速尖峰
- **服务端上下文压缩（`compacted` / `context_compacted`）跳过测速（`scripts/codex_usage.py`）**
  - 在零 JSON 解析快路径及回退路径中识别 `type="compacted"` 与 `event_msg.context_compacted`，将紧邻的压缩摘要记录标记为 `is_compaction=True`（打包入 23 元组 `flags` bit `4`，保持缓存格式向后兼容）；
  - 完整保留压缩请求的 token、费用与总耗时，但跳过解码速度计算与 SQLite 跨度误匹配，消除如 `6,246 tok / 12.5s = 498.6 tps` 类服务端压缩尖峰。
- **修复无显式结束时间时的 `sq_done` / Rollout `done_ms` 提前截断（`scripts/codex_usage.py`）**
  - 当请求既无 `exec_ms` / `last_model_response_id`，又无已落盘的 `message` / `*_call` 完成项，而 `ans_t >= 20` 且 `done_ms` 明显早于 `ts_ms`（`> 500ms`）时，不再把解码结束时刻截断在 `Reasoning` 完成或下一项 `OutputItemAdded` 起点，改为采用 `token_usage_record` 真实完成时间戳 `ts_ms`（如 `269.0 tps` 恢复为真实 `72.0 tps`）。
- **收紧稳态解码阈值与短尾加密思考缓冲防护，四条富化路径 100% 对齐**
  - 将稳态 `decode` 测速准入门槛由 `decode_ms >= 400 && output >= 12` 收紧为 `decode_ms >= 800 && output >= 30`；
  - 对 `< 1.5s` 短解码且首项为 `reasoning`、思考占比 `>= 15%`、加密思考在 `<= 100ms` 或 `> 150 tok/s` 突发刷出的请求，自动降级为 `e2e`（仅在明细保留端到端速度，不污染解码速度曲线与均值）；
  - 在 `enrich_record`、`HistColumnStore.ingest_packed_rows`、`_enrich_packed_hist_rows`、`_enrich_packed_hist_row` 四处保持逐位一致，并将 `PARSER_REV` 升级至 `5` 仅对含疑似压缩记录的缓存文件做精准增量重解析（零损伤、高性能）。

---

## [1.7.5] - 2026-12-27

### 调整右卡内部顺序：「周窗口 / 5h 窗口额度」置顶于「近 32 周活跃」上方
- 将概览右卡内的官方额度进度条（`.quota-box`）移至「近 32 周活跃」日历热力图上方，并以底部虚线自然分隔（`ui/app.js` / `ui/style.css`）。

---

## [1.7.4] - 2026-12-27

### 概览顶部 Bento 改为左右横排（「TTFT+解码速度」与「Token 构成与费用」左右相邻）
- **横向 3 列紧凑布局（`ui/app.js` / `ui/style.css`）**
  - 将原先上下叠放的「TTFT + 真实解码速度」与「Token 构成与费用」改为**左右相邻**，与右侧「近 32 周活跃 + 周窗口额度」组成紧凑单行横条（宽屏 3 列并排，中屏 `≤ 1080px` 保持「测速 | Token 构成」首行左右相邻、次行通栏展示 32 周活跃与周窗口额度，窄屏单列折叠）。

---

## [1.7.3] - 2026-12-27

### 概览顶部 Bento 收敛为紧凑 2 大卡布局
- **重构概览顶部卡片排布（`ui/app.js` / `ui/style.css`）**
  - 左卡统一合并「平均首字耗时 (TTFT)」+「真实解码速度」（顶部双列并排 + 中段按模型测速列表）+「Token 构成与费用」（底部环形图与明细），彻底消除原 TTFT 卡片下方的多余空白；
  - 右卡统一呈现「近 32 周活跃」日历热力图，并将「周窗口 / 5h 窗口官方额度」进度条移入右卡底部，左右两张卡片视觉高度均衡紧凑（窄屏自动单列折叠）。

---

## [1.7.2] - 2026-12-27

### 精简概览页首字耗时（TTFT）卡片
- 移除概览页 `平均首字耗时 (TTFT)` 卡片底部的 4 个次级小卡片（`中位数 P50`、`P95 慢尾`、`正文首字均值`、`思考均值`）及其冗余样式（`ui/app.js` / `ui/style.css`），仅保留核心均值、覆盖率与来源说明。

---

## [1.7.1] - 2026-12-27

### 滤除额度对账中的瞬态 `0%` 空快照毛刺与陈旧过期快照
- **对账轨迹去噪 `_denoise_quota_series_points()`（`scripts/codex_usage.py`）**
  - **过期快照兜底**：丢弃写入时间晚于自身 `resets_at` 超过 1 小时（`ts > resets_at + 1h`）的陈旧残留快照；
  - **单点 `0%` 假脉冲过滤**：自动识别并剔除 `A → 0% (now+7d) → 马上弹回 A（同 resets_at）` 以及从未产生真实消耗却夹在更早活跃窗口之前的幻影 `0%` 毛刺，并顺带清理已被新窗口取代后偶尔回吐的旧窗口尾部残影；
  - 完整保留所有真实的官方手动重置（重置后继续留在新窗口内消耗）与时间线末尾刚重置的 `0%` 当前窗口，不伤及真实数据，同时消除中段密集竖线条形码与虚假重置/消耗计数。

---

## [1.7.0] - 2026-12-27

### 彻底剥离 Fork / 多 Agent 子线程开场重放祖先历史（消除数十万条重复请求与假重置）
- **统一 Fork / Subagent 开场重放剥离器 `_ForkReplayGuard`（`scripts/codex_usage.py`）**
  - 针对 Codex Fork 会话与 `subagent/thread_spawn` 子线程在新建文件开场数百毫秒内同步重放整条祖先链历史（含祖先 `session_meta`、历史 `response_item`、`token_count` 与旧 `rate_limits`）的行为，在 `parse_rollout_file` 与 `_extract_quota_transitions_from_file` 中统一识别并跳过开场连续重放突发段：
    - 自动保留重放末尾的累积 Token 基线（`tc_prev_total_tokens` / `tc_prev_totals`）与继承的模型/档位上下文（`cur_model` / `cur_effort` / `cur_tier`），确保子线程首轮真实请求仅计入其自身增量且不漏不重、紧随的 `thread_rolled_back` 重复快照不误计；
    - 修复重放祖先 `session_meta` 覆盖子线程自身 `thread_id` 的问题；
    - 同步过滤重放突发段内携带的陈旧祖先 `rate_limits`，消除因 Fork/Subagent 导致的跨周旧额度回插、密集假重置与反推周额度离谱尖峰；
  - 升级 `PARSER_REV`（`3 → 4`）与 `QUOTA_TIMELINE_CACHE_VERSION`（`2 → 3`），重启/刷新后自动选择性重解析历史旧版缓存并显著降低常驻内存与缓存体积。

---

## [1.6.9] - 2026-12-27

### 只读恢复被压平时间戳的历史会话时间线 & 支持旧版 `resets_in_seconds` 额度字段
- **历史压平时间戳自动按文件名纠偏（`scripts/codex_usage.py`）**
  - 针对早期迁移/导出导致整份 `.jsonl` 所有行 `"timestamp"` 被锁死在同一秒且与文件名 `rollout-YYYY-MM-DDTHH-MM-SS` 偏差 `≥ 48h` 的历史文件，解析器（`parse_rollout_file`）与额度轨迹提取器（`_extract_quota_transitions_from_file`）在内存中自动回退至文件名基准时间（全程纯只读，绝不改动磁盘原文件）；
  - 同时兼容早期 Codex 的 `resets_in_seconds` 相对倒计时字段，利用会话内倒计时递减还原出精确到秒的会话内时间推进与真实 `resets_at` 重置时间，并清理压平文件内失真的 `0ms` 耗时锚点，让 2025 年历史会话在概览、请求明细与额度对账中全部归位至真实日期；
  - 升级 `PARSER_REV`（`2 → 3`）与 `QUOTA_TIMELINE_CACHE_VERSION`（`1 → 2`），自动选择性重解析受影响的旧版 `token_count` 缓存并重建对账轨迹。
- **跨年对账档位下拉项显示年份前缀（`ui/app.js`）**
  - 当对账档位列表跨多个日历年（如 2025 与 2026）时，非当前参考年份的订阅期自动以 `YY-MM-DD` 格式展示（如 `未知档位 · 25-09-28~25-10-25`），避免与次年同月日期混淆。

---

## [1.6.8] - 2026-12-27

### 按实际连续订阅期拆分对账档位下拉项（不混算跨期额度标准）
- **连续订阅期自动分段（`scripts/codex_usage.py`）**
  - 在 `build_codex_reconciliation()` 中，若同一订阅档位（如 `prolite` / `pro`）中间存在超过 **14 天**的无记录空档，或间隔 `≥ 2 天` 且期间切换过其他已知订阅档位（如先 `prolite` → 切 `pro` / `plus` → 再续 `prolite`），自动将其拆分为独立的连续订阅期（如 `prolite · 12-23~12-27`、`prolite · 10-14~12-12`、`prolite · 05-05~06-05`），按最新活跃倒序排列；
  - 彻底消除下拉框把不连续历史拼接成虚假连续区间（如 `prolite · 05-05~12-27`）的问题，同时避免将半年前旧版额度标准与当前最新额度标准混算均值；单段连续档位仍保持原有 `pool_key` 向下兼容。

---

## [1.6.7] - 2026-12-27

### 精简「额度对账」顶栏：移除易误导的静态设备徽章
- 移除「额度对账」顶栏标题旁的静态设备文件数徽章（`本机` / `Mac Mini` 及其 `.recon-dev-chip` 样式），避免绿色主目录边框让人误以为对账仅统计了单台设备（多设备统一合并信息继续在页脚展示）。

---

## [1.6.6] - 2026-12-27

### 「额度对账」曲线图支持「压缩空闲 / 真实时间」折叠无变动空白区间
- **对账双面板与底部窗帘滑块支持自适应空闲折叠（`ui/app.js` / `ui/style.css`）**
  - 新增严格守恒且双向可逆的分段线性压缩时间轴 `buildReconXScale()`（默认跟随全局 `默认时间轴` 开启 **「压缩空闲」**，并在对账二级导航右侧提供一键切换 `压缩空闲 / 真实时间`）：
    - 自动折叠长时间无额度变动的平直空白期（跨多周视图折叠 `> 6h` 空白、跨多天折叠 `> 2h`、短窗折叠 `> 10m–30m`），折叠带总宽度严控在绘图区 `24%` 以内并以淡灰竖带 + `//` 折痕清晰标识，让活跃扣费与阶跃区间充分展开；
    - 底部拉窗帘缩略图同步复用同一可逆时间轴，在活跃高密区拖动窗帘把手的像素精度提升数倍；
    - 为下栏 `均值` 参考线标签增加半透明底衬，避免与右侧密集单段菱形点重叠。

---

## [1.6.5] - 2026-12-27

### 合并 `Codex` 与 `Codex Spark` 对账口径、隐藏冗余配额池按钮
- **统一 Codex 对账配额池（`scripts/codex_usage.py` / `ui/app.js`）**
  - 不再将 `Codex` 与 `Codex Spark`（`codex_bengalfox`）拆分为两个独立配额池按钮：当主 `codex` 额度轨迹存在时，自动过滤不相关的辅助配额池（同时保留全量 `credits` 扣费流水），并将全部 Codex 模型（含 Spark）统一计入主对账用量匹配（不污染主 `codex` 剩余百分比曲线）；
  - 当仅存在单一配额池时前端自动隐藏冗余的配额池药丸组，顶栏仅保留紧凑的「订阅档位下拉 + 窗口/Credits 切换」。

---

## [1.6.4] - 2026-12-27

### 修复 Magpie 桌面端沙箱 iframe `Load failed`（WKWebView `Origin: null` + `Sec-Fetch-Site: cross-site`）
- **修复回环鉴权误杀合法沙箱 iframe 请求（`service.mjs`）**
  - Magpie 桌面端使用 `<iframe sandbox="allow-scripts">` 承载插件页，其不透明源为 `Origin: null`，macOS WKWebView / Safari 与 Chromium 按 Fetch Metadata 规范会对同机回环请求发送 `Sec-Fetch-Site: cross-site`；
  - `v1.6.1` 收紧 `/api/*` 校验时未对「已携带合法每启动 192-bit `X-Page-Token` 的 `Origin: null` 沙箱客户端」放行 `Sec-Fetch-Site: cross-site`，导致服务器返回不含 `Access-Control-Allow-Origin` 的 `403`，进而在 WKWebView 中表现为 `TypeError: Load failed`；
  - 现明确仅对同时满足 `Origin: null` 且通过 `timingSafeEqual(X-Page-Token)` 鉴权的合法沙箱页面放行 `Sec-Fetch-Site` 并回传 `Access-Control-Allow-Origin: null`，对无 Token 的沙箱页、恶意跨站 Origin 及无 `Origin` 本机探测继续一律返回 `403`。

---

## [1.6.3] - 2026-12-27

### 「额度对账」二进制列式前缀和磁盘缓存（切「全部」提速 15×、休眠冷启动提速 6×+、低内存驻留）
- **新增 `ReconHistStore` 二进制列式前缀和缓存（`scripts/codex_usage.py`）**
  - 按互斥配额池（`codex` / `codex_bengalfox`）零重复地将不可变历史用量预聚合为紧凑 C 数组前缀和（`ts_ms`、`p_cost`、`p_priced`、`p_toks`、`p_out`、`p_fast`、`mod_i`、`src_i`），以 `zlib` 压缩、原子写入且 `0600` 权限落盘至 `zst-cache-v3/reconcile-hist-v3.bin`（绑定 `summary_hash` 精确防漂移，不含任何路径或对话内容，损坏/失配自动自愈重建）；
  - `query_reconcile()` 优先走 `load(need_hist=False)` + `ReconHistStore.load()` 快路径：无需反序列化数十个历史 JSON 分片、无需构建全量 `HistColumnStore` 及 `build_indices()`（省去 ~400 MB 内存与 ~9.4 秒冷加载），直接对 C `array('q')` 执行 `O(log N)` 二分前缀和查询，并将首次冷构建后临时的全量列存立即归还操作系统；
  - 从「概览 7 天」切入「额度对账 → 全部」耗时由 ~10 秒降至 **~0.66 秒（15× 提速）**，3 分钟休眠唤醒冷查「全部」由 ~12 秒降至 **~1.9 秒（6×+ 提速）**，热切 30 天 / 7 天仅 **20–30 ms**，与全量路径逐字段精确一致；
  - 同步优化 `_validate_quota_cache_events()` 原始类型快路径与 `credits_ledger` 延迟切片汇总。

---

## [1.6.2] - 2026-12-27

### 额度对账选择器精简、`unknown` 归并、单点去噪与切页无闪烁缓存
- **智能去噪与 `unknown` 档位自动归并（`scripts/codex_usage.py`）**
  - 自动过滤仅有 1 条快照且无扣减/校准段的孤立噪声池（如偶发的 `base_model_inference`）；
  - 新增三层保守归并 `_resolve_codex_unknown_plans()`：对旧版缺失 `plan_type` 的快照，依次按「同 `(limit_id, resets_at ±60s)` 窗口匹配 → 同日单义档位匹配 → `±48h` 双侧同档位夹逼」精准回填真实档位，无法确认的极早期历史数据仍诚实保留在 `未知档位`；
  - 修正 `free` 档 43,200 分钟（30 天）窗口标识为 `30d`（不再误标 `weekly`），并在 `pools` / `series` 中补充 `limit_label`、`first_ts_ms` 与 `snapshot_count`；
  - 性能优化：`_get_pool_index()` 按唯一模型名记忆化避免数百万次重复匹配，并将 `_summarize_slice()` 延后至截取最新 200 条区间之后执行。
- **双选择器布局与无闪烁前端缓存（`ui/app.js` / `ui/style.css`）**
  - 将原先平铺两行的 `限额池 × 订阅档位` 按钮重构为单行双控件：**限额池药丸（`Codex` / `Codex Spark`）+ 紧凑订阅档位下拉菜单**（默认聚焦最新活跃档位，历史档位附带日期跨度收纳其中；单档位时仅展示轻量徽章）；
  - 新增前端按周期缓存 `reconcileCache`（同周期来回切换 0ms 秒开）与无清屏加载态：切换周期时保留当前图表并在顶栏显示「正在计算区间对账…」，彻底消除每次切换都整屏白屏并误报「正在只读回溯…」的体验问题。

---

## [1.6.1] - 2026-12-27

### Security & Privacy
- **本地回环接口全量令牌鉴权加固（[`service.mjs`](service.mjs)）**：对 `/api/data`、`/api/reconcile` 与 `/api/settings`（含 `GET`/`HEAD`/`POST`）统一强制校验每启动随机生成的 192-bit `X-Page-Token`（并拒绝跨站 `Sec-Fetch-Site`），阻断无 `Origin` 的同机盲探与跨站/本地未授权设置篡改（仅 `/api/health` 保持轻量健康检查）。
- **测试固件与日志隐私脱敏（[`tests/test_codex_usage.py`](tests/test_codex_usage.py) / [`CHANGELOG.md`](CHANGELOG.md)）**：将测试会话 ID 替换为纯合成 UUID，并泛化历史更新日志中的个人实测记录体量描述。

## [1.6.0] - 2026-12-27

### Added
- **只读历史「额度对账」与 Credits 账本（[`scripts/codex_usage.py`](scripts/codex_usage.py) / [`service.mjs`](service.mjs) / [`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - **严格零损伤、零写盘、零干扰缓存命中**：新增按需只读历史额度提取引擎 `QuotaTimelineCache`（缓存于 `~/.cache/codex-gpt-usage/quota-timeline-v1.json.gz`，`0600` 权限、零路径与零对话内容隐私），仅通过纯只读流式读取 `.jsonl` / `.jsonl.zst` 会话内嵌的 `rate_limits` 变化跃迁，绝不写入、锁定或触碰 `~/.codex/` 及额外目录任何文件，也绝不打开 SQLite；
  - **零前台负担设计**：概览 / 明细 / 设置页及 10 秒常规轮询完全不加载或计算额度对账；仅当切换到「额度对账」标签页时才按需请求 `GET /api/reconcile`（复用同等级 `Host` / `Origin` / `X-Page-Token` 401 自动自愈安全防护），支持 `7d`/`30d` 同步即刻出图与 `all` 超长历史后台低负载渐进补齐；
  - **多维度精准对账算法（`build_codex_reconciliation`）**：按 `(limit_id, plan_type, window)` 拆分 `Codex · prolite`、`Codex · plus`、`Codex · pro`、`Codex Spark` 等配额池与周/5h 窗口，自动吸收 OpenAI 服务端 `resets_at` ±1–35 秒时钟漂移、用窗口内单调高水位线过滤多会话并发乱序回跳、自动剥离 100% 满额后的 Credits 超额计费回合，并独立构建 **Credits 扣费账本**（反推实测 `$/Credit` 单价与余额估值）；
  - **双联曲线 + 拉窗帘精确缩放 + 二级导航**：顶部单卡集成「配额池/档位」与「窗口/账本」两组精简选择器与 4 项关键指标（反推等价周/5h 额度含中位数与 P25–P75、每 1% 费用与 Fast 占比、已追踪扣费与未归因提示、匹配用量）；页内采用「趋势曲线 / 扣费区间明细」二级导航，趋势页提供上下独立双联画布（上：官方剩余 % + 费用折算参考虚线 + 重置竖线；下：窗口累计反推等价周/5h 总额度曲线 + 稳态单段反推菱形标记）与底部可拖拽「拉窗帘」区间缩放滑块（实时重算任意子区间指标），明细页支持点击展开模型/设备来源与折叠的 `1%` 步进子明细。

## [1.5.3] - 2026-12-27

### Fixed
- **校准 GPT-6 / GPT-5.6 全系列官方标准 API（≤272K 短上下文）参考价目表（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - 修复 `gpt-6.3-astra` 与 `gpt-6.2-astra` 此前误采用 50% Batch 价（`$4 / $20 / $0.20`）的问题，校正为官方 Standard API 挂牌价 **`$8.00 / $40.00 / $0.40`**（输入 / 输出 / 缓存命中，每百万 Token），配合订阅 Fast `2×` 倍率后，`prolite` 周额度折合等价 API 价值与实盘 `rate_limits` 扣费曲线吻合（约 `$1,030–$1,130` / 周）；
  - 同步校对并修正 `gpt-6.1-terra`（`$1.00 / $5.00 / $0.05`）、`gpt-6-sol`（缓存命中 `$0.20`）、`gpt-6-luna`（`$0.10 / $0.50 / $0.01`）、`gpt-5.6-sol`（`$5.00 / $30.00 / $0.50`）、`gpt-5.6-terra`（`$2.00 / $12.00 / $0.20`）与 `gpt-5.6-luna`（`$0.20 / $1.20 / $0.02`）；
  - 变更自动触发 `_PRICING_BASE_DIGEST` 变更，首次查询时无缝重建 `hist-summary-v3.json` 摘要缓存（无需手工清理缓存），并保持不对订阅额度叠加 `>272K` 长上下文 API 阶梯加价。

## [1.5.2] - 2026-12-27

### Fixed
- **深度只读审计二轮加固（[`scripts/codex_usage.py`](scripts/codex_usage.py) / [`service.mjs`](service.mjs) / [`ui/app.js`](ui/app.js)）**：
  - **嵌入 iframe 智能可见 + 活跃感知暂停策略（`BOTH-P1-1`）**：修复 Magpie 侧边栏切换标签回访时因 `windowFocused=false` 导致看板永久冻结的问题；切回可见（`mountVisible: false → true`）立即恢复并触发静默刷新，在失焦但可见期间若持续收到新请求或面板内交互自动续期 60 秒宽限，静默满 60 秒后仍干净暂停以保障后端休眠回 `0 MB`；修复 macOS 右键未聚焦窗口永久锁死 `windowFocused=true` 与左键点击前抢发并发静默请求的竞态；
  - **单帧精确 `Buffer` `0x0a` 分帧与 Worker 退出排空（`BOTH-P1-2` / `C-P1-4`）**：`service.mjs` stdout 改用原始 `Buffer` 逐帧 `indexOf(0x0a)` 校验字节上限，杜绝多帧合并 chunk 误杀健康 Worker；拉起新 Python Worker 前通过串行 `drainExitingWorkers()` 等待 `exitingWorkers` 完成 `store.stop()` 落盘退出，消除共享磁盘缓存覆写与 2× 内存峰值；
  - **分片流式防风暴自愈与按族写盘守卫（`C-P1-1` ~ `C-P1-3` / `C-P2-1` / `C-P3-1` ~ `C-P3-2`）**：`stream_entries_rows` 限制单月最多重试一次且自动驱逐坏片/缺片幽灵条目实现自愈；`_save_dirty_months` 与 `index_pending_sync` 改用分族 `_loaded_zst_disk`/`_loaded_jsonl_disk` 守卫防止跨族误删分片；`invalidate_sources_cache()` 与 `len(hist_col)==0` 清理 `_hist_summary_data` 并增加作用域匹配校验，`memo_key` 纳入 `indexing` 状态杜绝索引结束后永久命中陈旧缓存；`find_overlap_indices` 解除 `>5s` 时钟漂移回退限制；`_compute_surgical_summary_overlap` 先过滤命中再记录去重集合；`_parse_rollout_file_incremental` 收紧并发截断尾游标校验；
  - **反代自愈与前端边界修复（`C-P2-4` ~ `C-P2-6` / `C-P3-3` ~ `C-P3-4`）**：补齐同源反代（`localhost`/`127.0.0.1`/`[::1]` 任意端口、IPv6 ULA/链路本地、`Sec-Fetch-Site: same-origin`）旧令牌 `401 stale_page_token` 自动重载自愈与严格 URL 校验；修复 413/408 断连监听顺序、重置默认后 `queuedNeedsReload` 泄漏、明细页改页大小失败锁死空表、切设置页未清 `searchTimer`、`lastWindowFetchKey` 漏 `selectedSource` 及 SSR 自定义区间同步；补齐测试沙箱 `CODEX_EXTRA_HOMES` 隔离与退避回归测试。

## [1.5.1] - 2026-12-27

### Fixed
- **全栈深度审计 27 项问题彻底加固（[`scripts/codex_usage.py`](scripts/codex_usage.py) / [`service.mjs`](service.mjs) / [`ui/app.js`](ui/app.js)）**：
  - **并发驱逐与写盘零丢数（P0）**：`ZstRolloutCache._save_dirty_months` 改用写时复制（copy-on-evict）+ `sig` 校验替换字典而非原地置 `rows=None`，配合 `stream_entries_rows` 缺片重读兜底，彻底消除后台驱逐与前台流式构建并发丢行竞态；坏片/缺片重写时主动清理 `self._entries` 中缺失的已驱逐幽灵条目并递增 `_zst_gen`，确保后台自动从只读源文件自愈重索引；
  - **失焦 / 隐藏 iframe 60 秒暂停后台轮询（P1，保障空闲自动休眠生效）**：前端引入 `window` focus/blur 与 `IntersectionObserver` 可见性监控，非聚焦桌面窗口或 CSS 隐藏 iframe 满 60 秒后自动暂停常规轮询（不中断进行中的 `.zst` 索引），让后端 Python 顺利在 3 分钟后休眠至 `0 MB`；重新聚焦/切回页面 0ms 立即恢复并补拉最新数据；
  - **空闲探测竞态与 Worker 生命周期加固（P1/P2）**：`service.mjs` 新增 `workerActivitySeq` 代数守卫防止 `zst_status` 探测归来误杀刚服务完并发请求的活跃 Worker；按 `hasPendingFor(workerProc)` 独立判定空闲定时器并用 `exitingWorkers` 集合在 `stop()` / 退出时统一追踪等待所有摘除中的子进程，杜绝孤儿进程与定时器丢失；`parseIdleMs` 增加 `.trim()` 与 32 位上限钳位；
  - **统计精度、去重与缓存命中率修复（P1/P2）**：前置 `unique_recent` 去重并在释放 `hist_col` 前预计算重叠扣减（修复 `7d/today` 惰性摘要与冷释放路径重叠双计），主目录活跃/归档严格优先于额外目录且 4 秒目录缓存保持 `sessions/` 先于 `archived_sessions/`；修复无 >15 天历史时 `memo_key` 末位恒失配、关闭 `.zst` 时反复打断后台冷 `.jsonl` 索引、空 `session_id` 哨兵误归属、`tt_answer_ms > duration_ms` 反向赋值、`int64` 溢出、`manifest.json` 并发写锁、`_sanitize_extra_codex_homes` 符号链接/`/tmp/..` 根目录绕过、UTC 午夜截断不一致、后台索引期 `7d` 轮询反复全量构建、摘要价目表版本哈希与严格结构校验、`find_overlap_indices` 时间戳二分收窄；
  - **服务与前端交互细节修复（P2/P3）**：Settings 请求体上限扩至 32 KB 以容纳 16 个长路径额外目录；局域网明文 HTTP `magpie web` 支持 `401 stale_page_token` 自动重载（同时严格拦截外部恶意源返回 `403`）；修复 Reset 后排队修改被误清、`CSS?.escape` 裸引用、切换来源失败按钮死锁及多目录控件焦点恢复。

## [1.5.0] - 2026-12-26

### Performance & Memory
- **彻底解决超大规模多设备历史记录常驻内存过高问题（高规模数据集活跃态降至 `~206–241 MB`（默认 7 天）/ 实时堆 `~198 MB`，空闲 `0 MB`）**：
  - **预分配紧凑列式历史存储引擎 `HistColumnStore`（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：彻底取消将数十万条历史记录全部常驻为 33 键 Python 字典与 23 元素原始元组的做法，改用按 `manifest.json` 预估容量一次性预分配的标准库 `array.array` 连续 C 数值列 + 9 张低基数字符串驻留字典 + 扁平字节缓冲区 `rid_buf` + 排序 `uint64` 哈希去重索引，排序阶段采用 16K 分块零扩容重排（macOS `Malloc Large` 区域大幅减少）；支持零物化单遍列式聚合分桶、双指针倒序归并分页（仅对当前页 `≤250` 条按需构造字典）与紧凑 `array('I')` TTFT 分位数组；
  - **分片流式加载 + 轻量清单 `manifest.json` + 历史原始行自动驱逐（`ZstRolloutCache`）**：新增零路径隐私的 `manifest.json` 索引，历史分片按单月/半月 1 MiB 固定块解压并逐文件弹出解析入列、即时释放中间对象（不留双副本，仅保留近 15 天热文件原始行），并在同月新文件落盘时自动从磁盘回读已驱逐的同月兄弟条目防止数据丢失；仅对真实数据损坏异常执行分片自愈删除，杜绝误删健康分片；
  - **默认近 7 天 / 今天惰性摘要快路径（`hist-summary-v3.json`）**：默认进入 `7d` / `today` / `1h` 视图时直接复用 ~18 KB 摘要文件补齐 32 周热力图与各源总请求数，完全不加载数十万条历史分片——超大规模数据集冷启动可实现约 9–11× 省内存与数十倍提速；点击「全部」时再按需流式载入列存，显著降低常驻物理内存占用；
  - **空闲自动休眠至 `0 MB` + 后台索引防打断保护（[`service.mjs`](service.mjs) / [`scripts/codex_usage.py`](scripts/codex_usage.py)）**：无请求满 3 分钟（可通过 `CODEX_WORKER_IDLE_MS` 调整，`0` 关闭）自动向 Python Worker 发送优雅 EOF 休眠，操作系统 100% 回收全部内存页；休眠前通过轻量 `zst_status` 探测确保绝不打断进行中的后台 `.zst` 索引任务，下次打开插件页面时毫秒级无感自动唤醒；`/api/health` 新增 `worker_alive` 状态字段。

## [1.4.2] - 2026-12-24

### Fixed
- **修复概览图表因 `decoded` 变量名笔误抛 `ReferenceError` 导致画布一片空白（[`ui/app.js`](ui/app.js)）**：
  - 将 `drawChart()` 中 `idleThresholdMs` 计算处误写的 `decoded.bucketed` 修正为局部变量 `dec.bucketed`，修复图表面板渲染中断与右上角样本数徽章未更新的问题；
  - 在 [`tests/test_codex_usage.py`](tests/test_codex_usage.py) 补充 `drawChart()` 端到端 VM 渲染回归测试（覆盖分桶 `bucketed: true`、单模型筛选、`active/time` 双横轴及 `area/bar` 双形态），防止同类运行时未定义变量漏测。

## [1.4.1] - 2026-12-24

### Performance
- **超大规模多设备数据（数十万级记录）第三轮全链路深度加速（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - **惰性展示字段水合（`_enrich_packed_hist_rows(..., lazy_display=True)` + `_materialize_display_record()`）**：冷启动加载历史归档记录时跳过海量未展示记录的 ISO 时间字符串格式化与 `round()` 运算，仅对当前分页返回的 20–250 条明细按需水合，与急切富化逐比特一致；
  - **单遍融合历史与分源索引构建（`_build_hist_indices_fused()`）**：合并冷启动阶段对历史记录的多遍扫描为单一热循环，且在多设备模式下仅更新分源桶再于 `<1ms` 内向上汇总全局桶，同时预构建组合与各来源的暖序列分桶缓存——多设备首次切换来源视图耗时降低百倍级；
  - **历史分片校验与常驻轮询减负**：`_validate_packed_rows()` 为空字符串高频字段增加快路径并免除字符串驻留命中后的冗余长度检查；按 `zst_gen` 缓存已排序分片标签、额度汇总与近 14 天额外源集合（`_zst_meta_val`）；主目录 `.jsonl` 目录树增加 4 秒结构缓存（始终实时扫描当日目录并全量 `stat()` 已知文件），配合 `operator.itemgetter("ts_ms", "step")` C 级排序键，大规模数据集冷启动提速约 2.6×、稳态轮询降至 `<10 ms`。

## [1.4.0] - 2026-12-24

### Added
- **多设备 / 额外本地 `.codex` 目录只读汇总与来源筛选（[`scripts/codex_usage.py`](scripts/codex_usage.py) / [`service.mjs`](service.mjs) / [`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 支持在「设置 → 多设备 / 额外 .codex 目录」添加、启停、移除最多 16 个其他设备的本地 `.codex` 目录（如同步/备份到本机的 Mac Mini 目录），严格只读扫描 `sessions/` 与 `archived_sessions/`，绝不写入任何文件；
  - 超过 32 个且 3 天未变更的历史纯文本 `.jsonl` 自动路由至独立的按半月 gzip 分片后台索引（`jsonl-YYYY-MMa/b.json.gz`，单分片解压上限提升至 256 MB，与 `.jsonl.zst` 分片完全解耦、零路径隐私泄露），自动识别跨用户无读取权限（`0600`）文件并静默跳过，二次启动与日常轮询毫秒级响应；
  - 新增按来源惰性时间索引缓存（`_source_slice_cache`）与多词元组缓存搜索，大规模合并记录下切换「本机 / 别名」视图或搜索设备名仍毫秒级完成；
  - 对无近期（14 天内）活跃会话的只读额外目录自动跳过 `logs_<N>.sqlite` 打开，零 I/O、零跨用户 WAL 权限告警；活跃额外目录按源独立维护 `SqliteTimingStore` 且遇跨用户只读 `-shm` 时自动安全回退 `immutable=1`；
  - 启用多目录时，顶栏自动展示来源筛选切换器（「全部 / 本机 / 别名」），请求明细支持来源标签展示、按设备别名搜索与跨目录自动去重（主目录优先）；
  - 补齐 `gpt-5-codex`、`gpt-5.1-codex-max`、`gpt-5.2-codex` 参考价目表。

## [1.3.13] - 2026-12-24

### Performance
- **全链路二次深度性能优化（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - **冷启动与历史分片加速**：`_parse_shard_file()` 跨文件共享 `str_cache` 并内联 `_validate_packed_rows()` 字符串驻留路径（消除 ~192 万次嵌套函数调用与元组分配）；新增批量历史富化 `_enrich_packed_hist_rows()`，按文件提升价格/档位/15 分钟时区槽位本地缓存，与单条富化逐比特一致；
  - **活跃轮次更新提速 4.5×–6×**：`SqliteTimingStore._save_cache()` 升级为 15 秒节流落盘（首次与停机 `stop()` 必落盘）+ `_atomic_write_json(pre_sanitized=True)` 单次 C 级 `json.dumps` 写盘；`lookup_with_id()` 为有序线程维护 `O(log K)` `bisect` 时间戳索引；缓存近 14 天 `.zst` 解包对象与已提交近期记录富化结果（持有强引用杜绝 `id()` 复用），活跃轮次增量更新不再重算 5,000+ 未变更记录；
  - **明细筛选、搜索与自定义区间提速**：模型单选筛选直接复用 `models_out` 精确计数并在填满当前页后立即 `break`（`99ms → ~14ms`）；单词搜索改用零闭包低基数元信息 + `session_id` 缓存（消除 24 万次 f-string 分配）；大于 4,000 条的 `30d` / 自定义长区间改用单遍融合聚合分桶 `_aggregate_and_bucket_series()`；以 `os.scandir` 递归替换 `Path.rglob()` 降低每次轮询目录扫描开销。

## [1.3.12] - 2026-12-24

### Changed
- **活跃热力图扩展为近 32 周（[`scripts/codex_usage.py`](scripts/codex_usage.py) / [`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 将后端 `_build_heatmap()` 与 `_build_heatmap_merged()` 的统计窗口从 12 周（84 天）扩展至 **32 周（224 天）**（`HEATMAP_WEEKS = 32`），同步更新中英文标题为「近 32 周活跃」/「32W Activity」；
  - 将概览 4 卡片升级为统一 2×2 布局并采用响应式自适应方格网格（`repeat(32, minmax(8px, 1fr))` + `aspect-ratio: 1`），充分利用右侧卡片横向空间且在窄屏下平滑缩放不裁切。

## [1.3.11] - 2026-12-24

### Fixed
- **「压缩空闲」横轴分桶粒度感知与零溢出预算（[`ui/app.js`](ui/app.js)）**：
  - 当「全部」等超长跨度视图启用 `1200` 时间槽分桶（`decoded.bucketed`）时，将 `idleThresholdMs` 从固定 30 分钟升级为 `Math.max(baseIdleMs, (rawSpanMs / 1200) * 3.0)`，避免数月跨度下连续相邻时间桶被误判为数百个空闲断点导致瞬时曲线被切碎；同步将 `activePxBudget` 下限收紧为 `Math.max(0, innerW - totalBreakPx)` 保持严格像素守恒。

## [1.3.10] - 2026-12-24

### Fixed
- **Fork / 续写中断会话重复计数加固（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - 修复 Fork 会话（含 `session_meta.forked_from_id`）及分段续写会话在首轮尚未产出助手结果即中断（`turn_aborted`）时，Codex 刷新继承自父会话/前序分段的旧 `token_count` 快照被误计为新请求的问题：在首条继承态 `token_count` 无助手输出时仅建立累计基线不发出重复记录，并在首轮仅输出思考片段后即刻 `turn_aborted` 时回滚该条继承快照同时保留基线；
  - 将无 `response_id` 的旧版 `token_count` 跨文件兜底去重指纹从 `(session_id, ts_ms, input_total, output)` 升级为跨会话无关的 6 元组 `(ts_ms, model, input_total, cache_read, output, reasoning_tokens)`，防止跨会话拷贝的历史记录重复累计；
  - 引入局部 `PARSER_REV` 缓存迁移机制：升级后仅自动重扫含旧版无 `response_id` 记录的少量缓存条目（零成本保留 99%+ 现代 `.jsonl.zst` 归档分片缓存）。

## [1.3.9] - 2026-12-24

### Fixed
- **对齐个人订阅（Included Usage）Fast / Ultrafast 完整倍率表（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - `Fast`（`service_tier: "priority" / "fast"`）：`gpt-6.3-astra` / `gpt-6.2-astra` / `gpt-6.2-sol` 为 **`2.0×`**；补齐 `gpt-6.1-sol` / `gpt-6.1-terra` / `gpt-6-astra` / `gpt-6-sol` / `gpt-6-luna` / `gpt-5.6-sol` / `gpt-5.6-terra` / `gpt-5.6-luna` 为 **`2.5×`**；
  - `Ultrafast`：补齐 `gpt-6.1` / `gpt-6` 全系列为 **`8.0×`**，`gpt-6.2-astra` / `gpt-6.2-sol` 在 2027-02-28 前按限时优惠 **`3.0×`**（之后自动恢复 `6.0×`）。

## [1.3.8] - 2026-12-24

### Changed
- **服务档位标签精简（[`ui/app.js`](ui/app.js)）**：请求明细中的 `service_tier: "priority"` / `"fast"` 标签统一显示为更简洁直观的 **`Fast`**（悬浮 `title` 保留原始 `service_tier` 字段名便于排查）。

## [1.3.7] - 2026-12-24

### Improved
- **多模型高区分度无碰撞配色（[`ui/app.js`](ui/app.js)）**：
  - 将固定子串匹配（曾导致 `gpt-6.1-sol` / `gpt-6.2-sol` / `gpt-6-sol` / `gpt-5.6-sol` 全部撞色为相近靛紫色）升级为 **12 色高区分度定性色板 + 按视图用量排名的无碰撞槽位分配**（`getModelColorMap`）；
  - 保留 `gpt-6.3-astra`（翠绿）与 `gpt-6.2-sol`（靛蓝）的标志主色，其余同家族/跨版本模型依次独占金黄、玫红、天蓝、亮紫、橙红、青绿、橄榄绿、洋红、冷灰与深褐，彻底消除多曲线撞色，同时同步校准浅色模式下 Canvas 2D 单模型双轴文字的 WCAG AA 对比度。

## [1.3.6] - 2026-12-24

### Performance
- **深度性能优化（「全部」视图大规模历史记录从数秒降至数十毫秒，零精度损失、零 `~/.codex/` 写盘）**：
  - **历史不可变层精确预聚合 + `O(log N)` 双有序数组百分位（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：将超出 SQLite 保留期的不可变 `.jsonl.zst` 历史记录一次性预聚合为每模型 `_AggBucket`、按天计数 `_hist_by_day` 与按时钟对齐分桶的 `_hist_series_cache`；切换「全部」或活跃会话增量更新时仅归并近 14 天活跃记录，并通过 `_kth_two_sorted` / `_percentile_two_sorted` 以 `O(log N)` 零拷贝计算与全量排序逐比特一致的精确 P50 / P95（`_aggregate_records` 1,500ms → ~10ms，`_build_series` 579ms → ~6ms，`_build_heatmap` 79ms → ~1.5ms）；
  - **活跃大 `.jsonl` 会话字节偏移增量尾读（`42 MB` 重解析 409ms → ~1ms）**：新增只读 `_parse_rollout_file_incremental()`，按 `(st_ino, offset, 64B 尾部指纹)` 安全续读追加行（遇轮转/截断自动回退从 0 全量解析、半行未换行自动等待下次补全），并将 `rollout-cache` 落盘节流至 15 秒（停机时保证落盘）；
  - **热路径与冷启动加速**：`CodexUsageStore.load()` 增量更新以 `O(len(recent))` 查重合并取代 24 万条全量过滤与排序；`_clean_str` C 级 `isascii()` 快路径、15 分钟时区槽位缓存 `_format_local_ts_day`、`_resolve_price_mult` / `_sanitize_tier` 记忆化及 `_enrich_packed_hist_row` 零中间字典直出，冷启动耗时砍半；
  - **前端即时反馈与防重拉（[`ui/app.js`](ui/app.js)）**：点击周期按钮 0ms 立即切换激活态并改用 `fresh: false` 启用服务端 `inflight` 并发合流与 1 秒微缓存（快速双击/来回切不再排队重复查询）；引入 `AbortController` 立刻取消被覆盖的旧请求。

## [1.3.5] - 2026-12-24

### Improved
- **热重载 / 插件宿主重启自动无感恢复（[`service.mjs`](service.mjs) / [`ui/app.js`](ui/app.js)）**：
  - 当 Magpie 热重载插件或重启插件宿主导致本地服务生成新 `pageToken` 时，[service.mjs](service.mjs) 对携带过期 48 位十六进制 `X-Page-Token` 的合法来源请求（沙箱 `Origin: null`、同源反代或回环同源）立即短路返回 `401 {"error":"stale_page_token","reload_required":true}`（不查询数据、不降级安全边界、不放行跨站或非法 Token）；
  - [ui/app.js](ui/app.js) 收到 `reload_required` 后自动保留当前标签页（`tab`）、周期、自定义日期、模型与搜索词并执行 `location.replace()` 无感重载获取新 Token，同时内置基于 URL `_rt` 参数的 8 秒防循环守卫（兼容无 `sessionStorage` 的 `sandbox="allow-scripts"` iframe）并将瞬时网络重试窗口扩展至覆盖完整热重载周期。

## [1.3.4] - 2026-12-24

### Fixed (Round 5 Full-Stack Audit — 32 Findings Resolved)
- **后端引擎、并发缓存与 JSON 字节快筛加固（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - 修复 `ZstRolloutCache._bg_loop()` 在关闭 `include_archived` 或命中已缓存/失败签名时残留 `_transient_fails` 导致的 0.5 秒无限自旋风暴；
  - 修复 `ZstRolloutCache._load_disk_shards()` 遇瞬时 `OSError` 仍置 `_loaded_disk = True` 并在 `_save_dirty_months()` 覆写抹空未读磁盘分片（引入 `_unloaded_months` 集合，落盘前在写锁下补读合并，持续 `OSError` 则跳过写盘）；
  - 新增逆向 JSON 结构深度扫描器 `_extract_json_tail_depths()`：隔离 `response_item`（depth 2）与 `item_completed`（depth 2 时间戳 / depth 3 `item.id`），杜绝嵌套 `annotations`/`action`/`meta` 伪造 `id`/`role` 与尾随对象/长尾丢时间戳、`content` 先于 `id` 丢 `item_id`；
  - 修复 `_safe_error_text()` 先截断再脱敏导致带空格长路径、转义引号 `\'` 与 Windows `C:/` 路径泄漏；修复 `SqliteTimingStore.sync_incremental()` 0 批读取仍误清 `last_error`、HTTP 重试无匹配遗留死 span、无 `tid` 兜底受死重试 span 阻断与坏 `active_by_thread` 缓存崩溃无法自愈；限制 `parse_local_date` 年份区间 `1970..2099`；修复 `_discover_zst()` 跨目录切换竞态与 `CodexUsageStore.load()` 普通 `.jsonl` 瞬时 `OSError` 缓存为空列表。
- **Magpie 服务、反代协议与引导页安全（[`service.mjs`](service.mjs) / [`page/boot.js`](page/boot.js) / [`page/index.html`](page/index.html)）**：
  - `service.mjs` 补齐 `return await sendHydratedIndex(...)` 消除未捕获 Promise Rejection 风险；`parseRfc7239Forwarded` 对内嵌未转义引号拼接、空值覆盖、重复 `host`/`proto` 与无等号非法段全量 fail-closed；区分「无转发头」与「畸形转发头」堵住 `POST /api/settings` `sameOriginTokenAuth` fail-open 并对 `::FFFF:127.0.0.1` 忽略大小写；
  - 统一清理 `proc.stdin` `EPIPE` `150ms` 回退定时器并守卫 `shuttingDown`，在 `ensureWorker()` 与 `shouldRecycleWorker()` 主动回收 `stdin` 不可写的孤儿进程；对齐 `HEAD /` 与 `GET /` 在静态资源缺失时均返回 `503`（校验 `.isFile()`），补齐 `res.headersSent` 防护并让 `>128 KB` `hardCutoff` 平滑 `socket.end()` 冲刷完整 `413` 响应；
  - `page/boot.js` 将路径穿越与空段校验前置到回环判断之前并强制校验回环 `/_magpie/` 路径前缀，解码循环要求收敛（拦截 4×/5× 编码）；`hello.lang` 先 `.trim()` 并同步 `<html lang>`，`page/index.html` 补齐 `role="status"`、`aria-hidden` 与 `:focus-visible`。
- **前端图表引擎与无障碍交互（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 修复触摸屏点击图表后 `onpointerup` 提前清除 `isChartHovered` 致悬浮框被 0ms 延迟渲染或静默轮询抹除，改为保持锁定直至外部点击/滚动 `hideTooltip()` 后冲刷；拆分独立 `deferredSettingsRender` 标志解决设置页延迟渲染永不冲刷；
  - 修复 `saveSettingsPatch()` 先渲染后置 `settingsInFlight` 触发重复 `/api/data` 请求；请求明细上下页改用稳定 `data-page-dir` 与焦点降级并在 `refresh()` 解耦 `keepScroll` 与焦点恢复；为低速 `speed` 开启 `integerOnly`、极小 `cost` 增加 5 位小数；
  - 按 `measureText` 动态扩展 Y 轴左右留白防 6 字符刻度裁切，修复线性 X 轴跨午夜 ~24h 首尾同名与 `mdhms` 宽度守卫；分离参考线半透明线条与全不透明文字色（浅色单模型采用 `--accent-strong` 提升对比度）；补齐 `.model-pill-btn` `aria-pressed`、`tablist` 方向键/Home/End 切签与 `tabpanel` 语义、仅填截止日自定义区间生效。

## [1.3.3] - 2026-12-24

### Fixed (Round 4 Full-Stack Audit — 33 Findings Resolved)
- **后端引擎、零写盘边界与并发信号加固（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - 修复 `v1.3.2` `item_completed` 字节快筛未跳过末尾双闭合 `}}` 导致 `outer_tail` 恒为 `b"}}"` 的回归（同时扫描 `item` 前后缀并移除废弃正则）；修复 `response_item:message` 在 `id`/`role` 晚于 `content` 时的快筛补扫，并直接跳过 `system`/`developer` 大消息；
  - `SqliteTimingStore.sync_incremental()` 在回退 `mode=ro` 前二次复检 `_sqlite_sidecars_exist`（彻底杜绝无边车 WAL 库下 SQLite 在 `~/.codex/` 建 `-shm`），并捕获轮转 `OSError` 优雅降级；修复 HTTP 重试时 `active_by_thread` LIFO/FIFO 错配与 `lookup_with_id` 无冲突 `(thread_id, a_idx)` 元组键；
  - 消除 `run_worker()` `while` 到 `in_readline = True` 之间的 `SIGTERM` 挂死窗口并为超长行排空补齐信号/异常守卫；修复 `_atomic_write_json` / `_atomic_write_json_gz` 在 `os.replace()` 失败时多线程二次 `os.close(fd)`；
  - `_bg_loop` 按最小退避到期时间精准唤醒（稳态仍零空转），`_evict_deleted_keys` 补齐 `expected_epoch` 校验并清理 `_transient_fails`，`_discover_zst` 防止慢扫覆盖新扫，改用每代次独立 `_cancel_event`；`_load_disk_shards` 仅删除损坏分片（不删瞬时 `OSError`），扩展路径脱敏涵盖空格路径与 `/Volumes/` 等前缀，关闭归档时跳过普通 `.jsonl` 归档键 `stat`。
- **Magpie 服务、反代协议与引导页（[`service.mjs`](service.mjs) / [`page/boot.js`](page/boot.js) / [`docs/architecture.md`](docs/architecture.md)）**：
  - 修复 80 端口 `expectedOrigin` 含 `:80` 导致全站 400；实现引号感知 RFC 7239 `parseRfc7239Forwarded`（拦截引号内 `,`/`;` 走私与截断）并禁止跨头族混拼 `X-Forwarded-*` 与 `Forwarded`；`POST /api/settings` `sameOriginTokenAuth` 补齐 `!forwardedOrigin` 校验；
  - 修复 `proc.stdin` `EPIPE` 早于 `close`/`error` 吞掉 `stderr` 与破坏 `ENOENT` 快速失败，`stop()` 校验 `procRef.pid` 并监听 `error`/`close` 防同 tick 失败 `spawn` 空等 2100ms；`sendHydratedIndex` 缺静态资源时返回 503 并补齐 `res.headersSent` 防护；
  - `page/boot.js` 拒绝反斜杠、空字节、空白段与多重编码路径穿越，同时对无末尾 `/` 的 `/_magpie/service/<id>` 归一化补 `/`；同步更新 `docs/architecture.md`。
- **前端图表、交互状态与无障碍（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 补齐系统深色模式 `@media (prefers-color-scheme: dark)` 按钮对比度变量及浅色绿色徽章/展开行残余 WCAG AA ≥4.5:1 对比度；修正 `computeDataFingerprint()` 额度字段名（`id`/`remaining_percent`/`resets_at`/`plan_type`）；
  - 为 `pointerDownInMount` 过滤主键并在 `contextmenu`/`dragstart`/`window.blur`/`visibilitychange` 复位防永久卡死；修复触摸屏点击图表后 `isChartHovered` 钉死悬浮框；修复 `flushSettingsQueue()` 回调弹回翻页、打断 IME/编辑态、双发 `/api/data` 与队列未出队 `xScale`/`additiveMode` 漏回滚；
  - 统一 `fmtTickY()` 亚 1.5s 刻度单位（消除 `250ms / 0.5s / 1s / 1250ms` 混排），补齐线性 X 轴去重并优化多日短突发与窄屏边界刻度；修复 `.toolbar-group` 窄屏溢出、键盘焦点保持、`[data-select-model]` 选择器歧义、孤立点双绘、ARIA 活区/语义与英文报错冒号本地化。

## [1.3.2] - 2026-12-24

### Fixed (Round 3 Full-Stack Audit — 38 Findings Resolved)
- **后端 `.jsonl.zst` 并发、信号安全与解析边界（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - **彻底消除关闭开关误删磁盘分片（P0）**：引入单调递增 `_enabled_epoch` 与独立 `_shard_write_lock`；`_save_dirty_months` 持锁校验 `_loaded_disk`、`_enabled` 与代次一致才允许落盘或删除分片，`set_enabled(False)` 与 `_load_disk_shards` 绝不互冲或回灌已关闭数据；
  - **信号安全优雅停机（P0）**：`--worker` `SIGTERM`/`SIGINT` 处理函数改写为纯布尔标记（绝不在信号上下文中调用非重入 `threading.Event.set()`），仅在阻塞 `stdin.readline` 时提前退出并在进入 `finally: store.stop()` 前屏蔽重复信号，保障 `1.2s` 脏分片落盘不被打断；
  - **并发淘汰、退避风暴与解析精度**：`_evict_deleted_keys` 淘汰前逐一核验文件确已不存在，且仅在 `_discover_zst` 真正刷新扫描时触发并在关闭 `include_archived` 时跳过 `archived_sessions/` `stat`；`get_snapshot` 区分 `ready_pending_cnt` 与 `backoff_pending_cnt`（消除退避期 `rglob` 风暴与 `indexing` 假卡死）并无条件同步 `_bg_target`；修复超大溢出字节行按 `\x00` 显式拆分、`message` 截断嵌套 `payload` 后判 `role`、`item_completed` 外层 `null` 优先级、显式 `"service_tier": null` 不回退旧档位、在途 SQLite span 补算 `thinking_ms`、`libzstd` flush 规范、`zstd_cli` 区分 `OSError` 与损坏归档以及分叉文件名取末个 UUID；
- **Magpie 服务、反代鉴权与引导页（[`service.mjs`](service.mjs) / [`page/boot.js`](page/boot.js) / [`docs/architecture.md`](docs/architecture.md)）**：
  - 对齐 `terminateProc`（常规 `150ms SIGTERM / 1800ms SIGKILL`，异常/超时 `{ fast: true }` 立即 `SIGTERM / 1000ms SIGKILL`）与 `stop()` `2100ms` 等待及 `activeServerGen` 代次判断，彻底消除停机进程泄露与旧实例阻塞；
  - 修复纯 HTTP 局域网 `magpie web`（无 `Sec-Fetch-Site`）`POST /api/settings` 403 并支持 RFC 7239 `Forwarded` 头；修复 `stopWorker` 丢弃 `isFatalSpawnError` 导致 `ENOENT`/`EACCES` 死代码重试；收紧 `parseForwardedOrigin` 为 fail-closed 并校验端口/IPv4/IPv6（放行 `[::ffff:127.0.0.1]:8443`、拒绝 `:0`/`..`/整数 IP）；修复快退出丢尾帧、`stderr` `safeTailChars` 截断、SSR 兜底语言与写入检查及 HTTP/2 `Host` 版本判断；
  - `page/boot.js` 拦截 `%2f`/`%5c` 编码路径穿越与空 `/_magpie/service/`、外层 `.catch()` 复用 `inferProxyFallback()`、去重 6 秒超时提示并随 `hello.lang` 更新错误语言；修正 `docs/architecture.md` 缓存文件名 `sqlite-timing-cache-v3.json`；
- **前端图表引擎、状态同步与交互（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 修复切周期自动清模型后请求明细页未补拉空列表（`P1-7`）、旧静默轮询覆盖刚保存设置的 `settingsEpoch` 竞态（`P1-8`）、`computeDataFingerprint` 遗漏 12 周热力图与额度过期态（`P1-9`），以及 `pointerdown` 期间 `blur`/`focusout` 吞点击与破坏选区（`P1-10`）；
  - 改进双轴 `isMissingGap` 仅在连续 `>3` 个纯工具回合时断段并虚线连接（密集态缩小孤立圆点）、将柱状图 P95 裁顶三角画于 `padT` 上方防被柱体吞没、X 轴先锚定首尾标签防右端裁切并放开跨日秒级升级、修复 `P95` 索引公式与窄屏 6–8 模型双柱槽防溢出、亚 2 秒刻度更规整、空态 `#chart-meta-pill` 清理；
  - `updateZstProgressInPlace` 同步更新 `.tab-count`/`.mode-badge` 且仅在变化时写 DOM（防止脉冲动画每轮重启），`#zst-badge-slot` 使用 `display: contents` 消除双倍间距；修复 `#req-page-size > 250` 双请求与错误提示、深浅主题 WCAG AA ≥4.5:1 对比度、无障碍 `aria-label`/全控件 `CSS.escape` 焦点保持及 `visibilitychange` 尊重 `auto_refresh_sec === 0`。

## [1.3.1] - 2026-12-24

### Fixed (Round 2 Full-Stack Audit — 45 Findings Resolved)
- **后端 `.jsonl.zst` 引擎与并发/内存加固（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - **数据准确性与边界修复**：按 UTC 日界量化 15 天 SQLite 保留截断并纳入 `_hist_key`，杜绝跨日 `.zst` 会话静默消失；字节快筛放行 `event_msg:thread_settings_applied` 并升级缓存至 `v3`，完整还原历史 `.zst` 与纯文本模式下的 `service_tier`（`priority` 2.0×–2.5× 倍率）；修复 `response_item >4 KB` 在 `encrypted_content` 靠前时丢失 `item_ids` 及 `item_completed >8 KB` 误扫正文时间戳；修复旧版 `token_count` `last_token_usage` 分支遗漏 `tc_prev_totals` 更新；
  - **流式解压完整性与容错**：`libzstd` 解码器严格检查 EOF `ret == 0` 且拒绝 0 字节文件（拦截截断/残缺帧）；`zstandard` 补齐 `read_across_frames=True` 支持多帧归档；`_detect_zstd_backend` 捕获 `AttributeError`；`zstd_cli` `kill()` 后补齐 `wait()` 回收子进程；超 64 MiB 行同时保留首部 2 KB 与滚动尾部 1 KB，确保快筛不丢边界；
  - **后台索引控制、低内存与高性能**：彻底修复关闭 `include_zst` 关不停与 15s 空转唤醒缺陷（改用事件驱动空闲零唤醒、`save_settings` 立即同步暂停并中断在途大文件、释放内存）；内存态直接存储紧凑 23 元组 + `sys.intern()` 显著压缩 20 万条记录 RSS；补齐 `zlib.error` 捕获自动删除损坏分片、64 MiB 解压上限、严格 `month` 白名单、`bool` 类型排除、`item_ids` 类型校验与已删除 `.zst` 淘汰；持久化损坏签名并对瞬时 `OSError` 采用退避重试；`_save_dirty_months` 移出锁外执行并跳过冗余清洗；新增同数据切片 `(totals, models, series)` 与 `heatmap` 记忆化及 `O(limit)` 无拷贝翻页；注册 `SIGTERM` 平滑落盘，原子写以 `BaseException` 清理 `.tmp` 且绝不 `chmod` `~/.config`/`~/.cache` 等通用父目录。
- **Magpie 服务、安全边界与引导页（[`service.mjs`](service.mjs) / [`page/boot.js`](page/boot.js)）**：
  - 支持 `magpie web` 同源反代（`X-Page-Token` + `Sec-Fetch-Site: same-origin` 与严格校验后的回环 `X-Forwarded-Proto/Host` 注入 CSP）；`terminateProc` 改为先 `stdin.end()` 等待 700ms 再 `SIGTERM`、`stop()` 等待 1500ms 保证脏分片落盘；冷启动查询超时扩至 45s 且禁用超时盲重试；修复 SSR 回退丢 `__PAGE_TOKEN__`、拦截 `/\evil`、`limit=0.5` 裂分缓存与 `offset` 无上限；收紧 `/icon.svg` CSP 为严格 `default-src 'none'`；优化 worker 崩溃保留真实 `stderr` 与 `ENOENT` 快速失败；`page/boot.js` 收紧 `startsWith("/_magpie/service/")`、推断 HTTPS 反代回退并在超时/出错时隐藏 spinner 展示重试按钮。
- **前端图表引擎与 `.zst` 交互（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - **修复请求明细服务端分页 250 条边界永久丢行（P0）**；
  - **无打断 `.zst` 实时进度体验**：拆分数据指纹与进度指纹，仅索引进度变化时就地局部更新顶栏徽章、页脚与设置页状态胶囊（不再每 3 秒重建整页打断悬浮/选区/滚动，设置页与 `auto_refresh_sec=0` 期间亦可实时看到索引完成）；修复 `deferredSilentRender` 失焦丢失、概览页切周期已选模型陷死「暂无记录」、设置队列部分失败丢重载与回滚漏 `xScale`/`additiveMode`；完善 `zstStatus`/`footerNote` 全失败与乐观切换态文案；
  - **Canvas 图表精修**：双轴瞬时曲线在连续缺失（`NaN` 纯工具回合）处正确断段防虚假跨屏斜线；修复多模型分组柱溢出与堆叠极小值穿透基线；补齐双轴柱状图顶部 P95 裁顶三角；改用 `measureText` 精确防撞 X 轴刻度标签；分桶数据按 `ptRc` 加权均化并修正提示文案；补齐 `onpointercancel` 与滚动清空 `overCanvas`、消除冗余抽稀与双次重绘、补齐 ARIA 无障碍与焦点保持并释放水合后 `window.__BOOT_DATA__`。

## [1.3.0] - 2026-12-24

### Added & Performance
- **高性能、无损伤 `.jsonl.zst` 历史压缩会话索引引擎（[`scripts/codex_usage.py`](scripts/codex_usage.py)）**：
  - **多后端零依赖流式解压**：自动探测并优先选择 `Python 3.14+ compression.zstd` → `zstandard` → **进程内 `ctypes` `libzstd` 流式解压（128 KB 输入 / 256 KB 输出定长缓冲区，200–330 MB/s 且零子进程开销）** → `zstd -dc --` 只读管道回退；单行严格限制 `64 MiB` 防超长行 OOM；
  - **字节级头部快筛与零大对象解析**：在字节流阶段即用预编译正则识别事件 `type`（兼容可选 `"ordinal"` 字段），直接跳过无关事件，并对 `>4 KB` 的 `response_item`（头部）与 `>8 KB` 的 `item_completed`（首尾边界）提取时间戳/类型/ID，绝不反序列化数 MB 工具输出或 base64 图片；
  - **按月分片紧凑压缩缓存与零阻塞后台节流索引（`ZstRolloutCache`）**：缓存采用无损位置数组 + `gzip` 按 `YYYY-MM` 分片原子写入 `~/.cache/codex-gpt-usage/zst-cache-v2/<YYYY-MM>.json.gz`（`0600` 权限，相比冗长 JSON 体积缩小 ~15–25×、仅刷脏分片无写放大）；前台查询 0ms 阻塞、立即返回已缓存历史；`--worker` 模式下单后台守护线程按**由新到旧**顺序以温和协作式节流（每文件让出 ~20% CPU，不调用进程级 `nice`）增量完成历史补全，对损坏归档记录失败签名自动跳过；
  - **分层关联与 `O(log N)` 窗口切片**：将超出 SQLite 保留期的不可变历史 `.zst` 记录与近期活跃会话拆分富化并独立缓存（日常 `today`/`7d` 轮询无需重扫数万条历史），查询与 12 周热力图改用 `bisect.bisect_left` 二分切片；CLI 新增 `--index-zst` 与 `--index-zst-budget` 离线预热参数；
- **前端设置开关与实时索引反馈（[`ui/app.js`](ui/app.js) / [`ui/style.css`](ui/style.css)）**：
  - 设置页「数据源与 WAL 只读安全」新增 **「解析历史压缩归档（`*.jsonl.zst`）」** 开关（默认开启）及后端/进度实时状态胶囊；
  - 后台增量索引期间顶栏展示轻量脉冲进度徽章，自动静默刷新临时平滑加速至 `≤3s`（自动刷新开启且非设置页时），索引完成后自动恢复默认间隔并在页脚展示已纳入的 `.zst` 归档数。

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

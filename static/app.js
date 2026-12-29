(() => {
  "use strict";

  const I18N = {
    zh: {
      title: "Codex GPT 观测",
      navLabel: "主导航",
      tabOverview: "概览",
      tabRequests: "请求明细",
      tabReconcile: "额度对账",
      tabSettings: "设置",
      modeExact: "WAL 安全精确",
      modePlain: "纯文本零 SQLite",
      modeRollout: "会话估算模式",
      modeFallback: "SQLite 回退纯文本",
      zstIndexing: (done, tot) => `历史归档索引 ${done}/${tot}`,
      updatedAt: (t) => `更新于 ${t}`,
      loading: "正在只读解析本机 Codex 会话…",
      refresh: "刷新",
      retry: "重试",
      dismiss: "关闭",
      staleTokenError: "本地服务已重启，请点击窗口右上角刷新按钮重载页面",
      themeToggle: "切换浅色/深色主题",
      reqUnit: "次请求",
      ptsUnit: "个样本",
      p95Clipped: "P95 裁顶",
      bucketCalls: "桶内请求数",
      perCallAvg: "单次均值",
      chartArea: "曲线图",
      chartBar: "柱状图",
      axisTtftLeft: "首字耗时 (左轴)",
      axisTtftLeftShort: "首字(左)",
      axisTtftNone: "首字耗时 (无样本)",
      axisDurRight: "总耗时 (右轴)",
      axisDurRightShort: "耗时(右)",
      avgRef: (v) => `均值 ${v}`,
      avgRefTtft: (v) => `均首字 ${v}`,
      avgRefDur: (v) => `均耗时 ${v}`,
      tipThisCall: "本次新增",
      tipBucketAdd: "本桶新增",
      tipBucketTotal: "桶内合计",
      tipCallIndex: (n) => `累计第 ${n} 次`,
      tipCalls: "次调用",
      tipDecode: "净解码耗时",
      emptySlot: "该时段无请求",
      periods: { "1h": "近 1 小时", today: "今天", "7d": "近 7 天", "30d": "近 30 天", all: "全部", custom: "自定义" },
      rangeStart: "起始",
      rangeEnd: "截止",
      rangeApply: "应用",
      rangeToToday: "至今日",
      allModels: "全部模型",
      clearModelFilter: (m) => `清除模型筛选：${m}`,
      allSources: (n) => `全部 (${n})`,
      primarySource: "本机",
      sourceFilterAria: "筛选数据来源目录",
      kpi: {
        ttft: "平均首字耗时 (TTFT)",
        ttftSub: (exact, roll, cov) => [`精确日志 ${exact}`, `会话估算 ${roll}`, `覆盖 ${cov}`],
        speedTitle: "真实解码速度",
        speedSub: (dur, hit, n) => [`平均总耗时 ${dur}`, `缓存命中 ${hit}`, `${n} 次稳态测速`],
        mixTitle: "Token 构成与费用",
        tokenTotalSub: "总计",
        estCost: "参考费用",
        cacheRead: "缓存命中",
        cacheWrite: "缓存写入",
        uncachedIn: "新增输入",
        reasoning: "思考输出",
        answer: "正文输出",
        quotaWinWeekly: "周窗口",
        quotaWin5h: "5h 窗口",
        quotaRem: (p) => `剩余 ${p}%`,
        quotaReset: (s) => `${s} 重置`,
        quotaExpired: "已重置",
        quotaUpdated: (s) => `本地快照 ${s}`,
        heatmapTitle: "近 24 周活跃",
        less: "少",
        more: "多",
      },
      metrics: {
        ttft: "首字 / 耗时",
        speed: "解码速度",
        tokens: "Token",
        cost: "估算费用",
        cache_hit: "缓存命中",
        requests: "请求数",
      },
      ttftModes: {
        dual: "双轴（首字 + 总耗时）",
        ttft: "仅首字 TTFT",
        answer: "正文首字",
        thinking: "思考时长",
        duration: "仅总耗时",
      },
      scaleActive: "压缩空闲",
      scaleLinear: "真实时间",
      cumMode: "累计",
      perCallMode: "单次",
      cacheZoom: "90%+ 展开",
      cacheLinear: "线性",
      noData: "当前时间范围内暂无 Codex GPT 请求记录",
      noMatch: "暂无匹配的请求记录",
      searchPlaceholder: "搜索模型、档位、会话 ID 或来源…",
      searchAria: "筛选请求明细",
      pageSizeAria: "每页显示条数",
      summaryLine: (reqs, inp, cr, out, reas) =>
        `共 ${reqs} 笔请求 · 输入 ${inp}（缓存命中 ${cr}）· 输出 ${out}（思考 ${reas}）`,
      summaryMatched: (matched, total) => `已筛选 ${matched} / ${total} 笔请求`,
      cols: {
        time: "时间",
        model: "模型",
        input: "输入（含缓存）",
        output: "输出",
        cacheHit: "缓存命中",
        cost: "参考费用",
        ttft: "首字耗时",
        ansThink: "正文首字 / 思考",
        duration: "总耗时",
        speed: "解码速度",
      },
      srcExact: "精确",
      srcEst: "估算",
      detail: {
        time: "完整时间",
        source: "数据来源",
        session: "会话 ID",
        respId: "Response ID",
        timingSrc: "首字数据来源",
        firstItem: "首个到达项",
        callKind: "回合类型",
        uncachedIn: "新增输入 Token",
        cacheRead: "缓存命中 Token",
        outputSplit: "输出拆分",
        decodeTime: "净解码耗时",
        tier: "服务档位",
      },
      srcLabels: {
        sqlite_log: "logs_<N>.sqlite（纳秒级精确发出→首输出）",
        rollout: "rollout-*.jsonl（started_at_ms 近似估算）",
        rollout_dur_only: "仅总耗时（纯工具回合未匹配到精确日志）",
        none: "无计时信息",
      },
      callKinds: {
        tool: "纯工具",
        mixed: "正文+工具",
        message: "正文",
      },
      speedKinds: {
        decode: "净解码",
        e2e: "端到端",
        e2e_lower_bound: "端到端下界",
        none: "无",
      },
      tiers: {
        default: "标准",
        priority: "Fast",
        fast: "Fast",
        ultrafast: "Ultrafast",
        flex: "Flex",
        batch: "批处理 (Batch)",
      },
      pageRange: (a, b, tot) => `第 ${a}–${b} 条 · 共 ${tot} 条`,
      perPage: "条/页",
      prev: "上一页",
      next: "下一页",
      settings: {
        title: "设置与安全模式",
        subtitle: "所有配置保存在本机 ~/.config/codex-gpt-usage/settings.json，绝不修改 ~/.codex/ 任何文件",
        saving: "保存中…",
        saved: "已保存",
        saveError: "保存失败",
        reset: "恢复默认",
        secSafety: "数据源与 WAL 只读安全",
        useSqliteLabel: "启用 logs_<N>.sqlite 精确首字增强（推荐）",
        useSqliteDesc: "以只读 URI + PRAGMA query_only=ON 毫秒级增量读取 ~/.codex/logs_<N>.sqlite（Codex 退出时自动使用 immutable=1 纯 pread 并做读后复核），将纯工具调用与官方请求精确到毫秒级 TTFT；关闭后完全不触碰任何 SQLite 文件，仅读纯文本 rollout-*.jsonl。",
        sqliteStatus: (sq, cfgEnabled = true) => {
          if (!cfgEnabled || !sq || sq.mode === "disabled") return { cls: "", txt: "当前模式：纯文本零 SQLite（仅读取 rollout-*.jsonl）" };
          if (sq.last_error) return { cls: "warn", txt: `SQLite 读取异常（已自动回退纯文本）：${sq.last_error}` };
          if (sq.mode === "missing") return { cls: "", txt: "未检测到 ~/.codex/logs_<N>.sqlite，当前自动使用 rollout-*.jsonl" };
          const tag = sq.mode === "immutable_ro" ? "immutable=1 纯只读（Codex 未运行）" : "WAL 短连接只读增量（读完立即关闭不占锁）";
          return { cls: "ok", txt: `已连接 · ${tag} · 已缓存 ${sq.spans_cached || 0} 笔精确计时` };
        },
        includeZstLabel: "解析历史压缩归档（*.jsonl.zst）",
        includeZstDesc: "只读流式解压 Codex 自动压缩的历史会话（~/.codex/sessions/**/*.jsonl.zst），单后台线程按月分片增量缓存且绝不阻塞前台查询，也不修改 ~/.codex/ 任何文件。",
        zstStatus: (zst, cfgEnabled = true) => {
          if (!cfgEnabled) {
            return { cls: "", txt: "当前已关闭（仅扫描未压缩的 rollout-*.jsonl）" };
          }
          if (!zst || !zst.enabled || zst.backend === "disabled") {
            return { cls: "", txt: "正在加载历史归档索引状态…" };
          }
          const bMap = {
            stdlib_zstd: "Python zstd",
            zstandard: "zstandard",
            libzstd: "libzstd 进程内流式解压",
            zstd_cli: "zstd 管道流式解压",
            plain_jsonl: "历史 JSONL 分片",
          };
          if (zst.backend === "unavailable" && !(Number(zst.cold_jsonl_files) > 0)) {
            return { cls: "warn", txt: "未检测到 zstd 解压库（可安装 brew install zstd 或升级 Python 3.14+）" };
          }
          const bLbl = bMap[zst.backend] || zst.backend || "zstd";
          const tot = Number(zst.total_files || 0);
          const done = Number(zst.indexed_files || 0);
          const pend = Number(zst.pending_files || 0);
          const fail = Number(zst.failed_files || 0);
          const unread = Number(zst.unreadable_files || 0);
          const skipParts = [];
          if (fail > 0) skipParts.push(`${fail} 个损坏跳过`);
          if (unread > 0) skipParts.push(`${unread} 个无权限跳过`);
          const failTxt = skipParts.length ? ` · ${skipParts.join(" · ")}` : "";
          if (tot === 0) return { cls: "", txt: `未发现 .jsonl.zst 历史归档（${bLbl} 已就绪）` };
          if (zst.indexing && pend > 0) {
            return { cls: "ok", txt: `后台低负载索引中 · ${done} / ${tot} 个（${bLbl}${failTxt}）` };
          }
          if (pend > 0) {
            return { cls: "", txt: `已缓存 ${done} / ${tot} 个 · 待索引 ${pend} 个（${bLbl}${failTxt}）` };
          }
          if ((fail > 0 || unread > 0) && done === 0) {
            return { cls: "warn", txt: `0 / ${tot} 个历史归档可读（${skipParts.join(" · ")} · ${bLbl}）` };
          }
          if (fail > 0 || unread > 0) {
            return { cls: "ok", txt: `已索引 ${done} / ${tot} 个历史归档${failTxt}（${bLbl}）` };
          }
          return { cls: "ok", txt: `已全部索引 ${done} / ${tot} 个历史归档 · 按月分片缓存（${bLbl}）` };
        },
        archivedLabel: "包含已归档会话（archived_sessions）",
        archivedDesc: "同时只读扫描 ~/.codex/archived_sessions 及额外目录中的历史 JSONL 与 .jsonl.zst 记录",
        quotaLabel: "显示官方剩余额度",
        quotaDesc: "直接读取 rollout-*.jsonl 中内嵌的 rate_limits 剩余比例与重置倒计时（零网络请求、零外部 CLI）",
        secSources: "多设备 / 额外 .codex 目录",
        sourcesDesc: "可添加其他电脑同步或备份到本机的完整 .codex 目录，严格只读扫描 sessions/（绝不写入任何文件），旧历史会话自动按月分片后台缓存且不阻塞前台。",
        primaryDirLabel: "本机主目录（~/.codex）",
        primaryDirTag: "主目录 · 始终启用",
        sourceStatusOk: (files, reqs, pend) => pend > 0
          ? `已读取 ${files} 个文件 · ${reqs} 笔请求 · 后台索引中（剩余 ${pend} 个）`
          : `正常 · ${files} 个文件 · ${reqs} 笔请求`,
        sourceStatusMissing: "目录不存在或无读取权限",
        sourceStatusDisabled: "已停用（本地缓存保留）",
        addPathPlaceholder: "输入额外 .codex 目录绝对路径，如 /Users/other/.codex",
        addLabelPlaceholder: "设备别名（可选，如 Mac Mini）",
        addDirBtn: "添加目录",
        removeDirAria: (lbl) => `移除目录 ${lbl}`,
        addDirInvalid: "请输入有效的绝对路径（不能为根目录）",
        addDirDup: "该目录已在列表中",
        addDirLimit: "最多支持添加 16 个额外目录",
        secPrefs: "展示与刷新偏好",
        langLabel: "界面语言",
        langDesc: "跟随宿主/浏览器或手动指定语言",
        langAuto: "跟随系统",
        defaultPeriodLabel: "默认时间范围",
        defaultPeriodDesc: "打开插件页面时默认加载的时间窗口",
        rowsLabel: "明细每页条数",
        rowsDesc: "支持 1–500 之间任意整数（默认 20）",
        refreshLabel: "自动静默刷新间隔",
        refreshDesc: "仅在页面可见、非输入态、非设置页时静默增量更新；无变化时不重绘",
        refreshOff: "关闭",
        refreshSec: (n) => `${n} 秒`,
        xScaleLabel: "默认时间轴",
        xScaleDesc: "「压缩空闲」自动折叠长时间无调用的空白区间",
        addModeLabel: "默认累加视图",
        addModeDesc: "Token 与估算费用趋势图默认按累计曲线或单次消耗显示",
        semLabel: "表格语义着色",
        semDesc: "按阈值对首字耗时、缓存命中率、推理档位与总耗时着色",
        secAbout: "隐私与安全架构",
        about1Title: "免网关代理 · 零凭据接触",
        about1Desc: "保持 Codex 官方直连体验，不修改 ~/.codex/config.toml，不读取 auth.json、API Key 或 OAuth 凭据，且在解析时立即丢弃所有对话正文、提示词与工具输出。",
        about2Title: "SQLite WAL 零干扰规范",
        about2Desc: "绝不向 ~/.codex/ 写入任何文件；Codex 运行时采用短连接只读增量查询并在读完后立即关闭连接（绝不阻塞 WAL 回收），Codex 退出时走 immutable=1 纯 pread 并做读后 TOCTOU 复核。",
        about3Title: "首字与真实解码速度口径",
        about3Desc: "首字耗时（TTFT）= 请求发出至首个流式项到达（思考/正文/工具）；净解码速度 = 输出 Token ÷（总耗时 − 首字耗时）；短尾/无首字回合以 ≈（端到端）或 ≥（端到端下界）标注。",
        about4Title: "服务隔离与沙箱安全",
        about4Desc: "HTTP 服务仅监听 127.0.0.1，启用 Host 白名单、Origin + 每启 X-Page-Token 沙箱鉴权、单次请求 CSP Nonce 与严格 MIME 校验；缓存与配置仅存于 ~/.cache/codex-gpt-usage 与 ~/.config/codex-gpt-usage（0600 权限）。",
      },
      footerNote: (files, sq, zst, sources) => {
        const mode = sq?.mode || "disabled";
        const modeText = mode === "disabled"
          ? "纯文本零 SQLite 模式"
          : sq?.last_error
            ? "SQLite 回退纯文本模式"
            : mode === "missing"
              ? "纯文本会话估算模式"
              : "WAL 安全只读增强";
        const enabledSrcs = Array.isArray(sources) ? sources.filter((s) => s && s.enabled) : [];
        const srcPrefix = enabledSrcs.length > 1
          ? `${enabledSrcs.length} 个目录（${enabledSrcs.map((s) => (s.is_primary ? "本机" : (s.label || s.id))).join("、")}）共 `
          : "本机 ";
        let zstPart = "";
        if (zst?.enabled && Number(zst.total_files) > 0 && (zst.backend !== "unavailable" || Number(zst.cold_jsonl_files) > 0)) {
          const done = Number(zst.indexed_files || 0);
          const tot = Number(zst.total_files || 0);
          const pend = Number(zst.pending_files || 0);
          const archLbl = Number(zst.cold_jsonl_files) > 0 ? "历史归档" : ".zst 历史归档";
          if (zst.indexing && pend > 0) {
            zstPart = `（含 ${done}/${tot} 个${archLbl}，后台索引中）`;
          } else if (done > 0 && pend > 0) {
            zstPart = `（含 ${done}/${tot} 个${archLbl}）`;
          } else if (done > 0) {
            zstPart = `（含 ${done} 个${archLbl}）`;
          }
        }
        return `只读解析 ${srcPrefix}${Number(files) || 0} 个 Codex 会话文件${zstPart} · ${modeText} · 零对话内容存储 · 费用为本地参考估算`;
      },
      reconcile: {
        title: "额度对账",
        badgeReadonly: "纯只读历史轨迹 · 零修改 .codex",
        badgeIndexing: (done, tot) => `后台回溯历史额度 ${done}/${tot}`,
        badgeUpdating: "正在计算区间对账…",
        loading: "正在加载本地 Codex 额度对账…",
        limitAria: "选择配额池",
        planAria: "选择订阅档位",
        poolAria: "选择配额池与订阅档位",
        winAria: "选择额度窗口或账本",
        unknownPlan: "未知档位",
        winLabel: (w) => w === "weekly" ? "周窗口" : w === "5h" ? "5h 窗口" : w === "30d" ? "30 天窗口" : w === "credits" ? "Credits 扣费" : w,
        subTabChart: "趋势曲线",
        subTabTable: "扣费区间明细",
        subnavNote: "拖动底部滑块可像拉窗帘一样精确缩放任意区间并实时重算",
        kpiImpliedFull: (w) => w === "weekly" ? "反推等价周额度" : w === "5h" ? "反推等价 5h 额度" : w === "30d" ? "反推等价 30 天额度" : "反推等价满额",
        kpiImpliedSub: (med, p25, p75) => {
          const parts = [];
          if (med) parts.push(`中位数 ${med}`);
          if (p25 && p75) parts.push(`P25–P75 ${p25}–${p75}`);
          return parts.length ? parts.join(" · ") : "样本持续累积中";
        },
        kpiPerPct: "每 1% 等价 API 费用",
        kpiPerPctSub: (tok, fastPct) => {
          const parts = [];
          if (tok) parts.push(`约 ${tok} Token/1%`);
          if (fastPct > 0) parts.push(`Fast 费用占 ${fastPct}%`);
          return parts.join(" · ") || "按标准挂牌价折算";
        },
        kpiDrop: "已追踪额度消耗",
        kpiDropSub: (wins, resets, unacc) => {
          const base = `${wins} 个窗口${resets > 0 ? ` · ${resets} 次重置` : ""}`;
          return unacc > 0 ? `${base} · 含 ${unacc}% 未归因` : `${base} · 全部已归因`;
        },
        kpiUsage: "对账匹配用量",
        kpiUsageSub: (reqs, toks) => `${reqs} 次请求 · ${toks} Token`,
        kpiCredRate: "实测 Credits 单价",
        kpiCredRateSub: (med) => med ? `中位数 ${med} / Credit（参考 $0.04）` : "按匹配请求费用反推",
        kpiCredSpent: "区间 Credits 消耗",
        kpiCredSpentSub: (cnt) => `${cnt} 次余额扣费记录`,
        kpiCredBal: "最新 Credits 余额",
        kpiCredBalSub: (usd) => usd ? `按实测单价估值约 ${usd}` : "本地会话快照余额",
        chartTitleQuota: (w) => w === "weekly" ? "剩余周额度 (%) 与反推等价周额度趋势" : w === "5h" ? "剩余 5h 额度 (%) 与反推等价 5h 额度趋势" : w === "30d" ? "剩余 30 天额度 (%) 与反推等价 30 天额度趋势" : "剩余额度 (%) 与反推总额度趋势",
        chartTitleCredits: "Credits 余额与实测单价 ($/Credit) 趋势",
        legOfficial: "官方剩余额度 %",
        legEstRem: "费用折算剩余 %",
        legImplied: (w) => w === "weekly" ? "累计反推周额度" : w === "5h" ? "累计反推 5h 额度" : w === "30d" ? "累计反推 30 天额度" : "累计反推满额",
        legSeg: "单段反推",
        legUnacc: "未归因扣费",
        legCredBal: "Credits 余额",
        legCredRate: "累计实测 $/Credit",
        zoomSelected: (s, e) => `已选 ${s} ~ ${e}`,
        zoomReset: "重置范围",
        brushHint: "左右拖动窗帘把手或中间选区以精确缩放时间区间（双击重置）",
        panelTopQuota: "剩余额度 (%)",
        panelBotQuota: (w) => w === "weekly" ? "反推等价周额度 ($)" : w === "5h" ? "反推等价 5h 额度 ($)" : w === "30d" ? "反推等价 30 天额度 ($)" : "反推总额度 ($)",
        panelTopCred: "Credits 余额",
        panelBotCred: "实测单价 ($/Credit)",
        resetLabel: "重置",
        topupLabel: "充值",
        refAvg: (v) => `均值 ${v}`,
        refMed: (v) => `中位 ${v}`,
        tableTitle: "扣费区间与窗口重置明细",
        tableTitleCred: "Credits 扣费与充值明细",
        tableMeta: (snaps, eps) => `基于 ${snaps} 条去重快照 · ${eps} 个区间`,
        colTime: "时间区间",
        colDelta: "额度变化",
        colUsage: "匹配用量",
        colCost: "等价 API 费用",
        colImplied: "每 1% / 等价满额",
        colStatus: "状态",
        colCredDelta: "余额变化",
        colCredUpc: "单次反推 ($/Credit)",
        statusMatched: "已对账",
        statusPartial: "部分定额",
        statusUnacc: "未归因",
        statusMinorUnacc: "微量变动",
        statusReset: "窗口重置",
        statusTopup: "余额充值",
        resetDesc: (a, b) => `${a}% → ${b}% 窗口重置`,
        detailModels: "模型构成",
        detailSources: "来源设备",
        detailSteps: (n) => `折叠了 ${n} 个 1% 步进明细`,
        detailSubTime: "步进时间",
        detailSubDelta: "额度变化",
        detailSubUsage: "请求 / Token",
        detailSubCost: "参考费用",
        tipRem: "官方剩余额度",
        tipWinCost: "本窗口累计费用",
        tipWinDrop: "本窗口累计扣费",
        tipImplied: (w) => w === "weekly" ? "窗口累计反推周额度" : w === "5h" ? "窗口累计反推 5h 额度" : "窗口累计反推满额",
        tipStep: "本步新增",
        tipFast: "Fast 费用占比",
        tipBal: "Credits 余额",
        tipCredDelta: "本次扣减",
        tipCredUpc: "累计实测单价",
        emptyTitle: "当前时间范围内暂无额度变化记录",
        emptyDesc: "Codex 会话中暂未发现带有 rate_limits 的请求，或可切换至「近 30 天 / 全部」查看历史轨迹。",
        emptyNoDropTitle: "已采集到基线快照，当前区间无扣费跳变",
        emptyNoDropDesc: "该配额池在当前所选时段内剩余百分比保持不变；可切换至「近 30 天」或「全部」查看历史消耗窗口。",
      },
    },
    en: {
      title: "Codex GPT Telemetry",
      navLabel: "Main navigation",
      tabOverview: "Overview",
      tabRequests: "Requests",
      tabReconcile: "Quota Reconcile",
      tabSettings: "Settings",
      modeExact: "WAL-Safe Exact",
      modePlain: "Plaintext Only",
      modeRollout: "Rollout Estimate",
      modeFallback: "SQLite Fallback",
      zstIndexing: (done, tot) => `Indexing archives ${done}/${tot}`,
      updatedAt: (t) => `Updated ${t}`,
      loading: "Reading local Codex sessions…",
      refresh: "Refresh",
      retry: "Retry",
      dismiss: "Dismiss",
      staleTokenError: "Local service restarted; please reload the page to reconnect",
      themeToggle: "Toggle light/dark theme",
      reqUnit: "req",
      ptsUnit: "pts",
      p95Clipped: "P95 clipped",
      bucketCalls: "Calls in slot",
      perCallAvg: "Avg / call",
      chartArea: "Line chart",
      chartBar: "Bar chart",
      axisTtftLeft: "TTFT (L)",
      axisTtftLeftShort: "TTFT(L)",
      axisTtftNone: "TTFT (none)",
      axisDurRight: "Duration (R)",
      axisDurRightShort: "Dur(R)",
      avgRef: (v) => `Avg ${v}`,
      avgRefTtft: (v) => `Avg TTFT ${v}`,
      avgRefDur: (v) => `Avg Dur ${v}`,
      tipThisCall: "This call",
      tipBucketAdd: "This bucket",
      tipBucketTotal: "Bucket total",
      tipCallIndex: (n) => `Call #${n}`,
      tipCalls: "calls",
      tipDecode: "Net decode",
      emptySlot: "No calls in slot",
      periods: { "1h": "1H", today: "Today", "7d": "7D", "30d": "30D", all: "All", custom: "Custom" },
      rangeStart: "From",
      rangeEnd: "To",
      rangeApply: "Apply",
      rangeToToday: "To Today",
      allModels: "All models",
      clearModelFilter: (m) => `Clear model filter: ${m}`,
      allSources: (n) => `All (${n})`,
      primarySource: "Local",
      sourceFilterAria: "Filter by data source",
      kpi: {
        ttft: "Avg Time to First Token",
        ttftSub: (exact, roll, cov) => [`Exact log ${exact}`, `Rollout est. ${roll}`, `Coverage ${cov}`],
        speedTitle: "True Decode Speed",
        speedSub: (dur, hit, n) => [`Avg duration ${dur}`, `Cache hit ${hit}`, `${n} timed calls`],
        mixTitle: "Token Mix & Cost",
        tokenTotalSub: "Total",
        estCost: "Est. Cost",
        cacheRead: "Cache Hit",
        cacheWrite: "Cache Write",
        uncachedIn: "New Input",
        reasoning: "Reasoning",
        answer: "Answer",
        quotaWinWeekly: "Weekly",
        quotaWin5h: "5h Window",
        quotaRem: (p) => `${p}% left`,
        quotaReset: (s) => `Resets ${s}`,
        quotaExpired: "Reset",
        quotaUpdated: (s) => `Snapshot ${s}`,
        heatmapTitle: "24W Activity",
        less: "Less",
        more: "More",
      },
      metrics: {
        ttft: "TTFT / Dur",
        speed: "Speed",
        tokens: "Tokens",
        cost: "Cost",
        cache_hit: "Cache Hit",
        requests: "Requests",
      },
      ttftModes: {
        dual: "Dual (TTFT + Dur)",
        ttft: "TTFT only",
        answer: "Answer TTFT",
        thinking: "Thinking",
        duration: "Duration only",
      },
      scaleActive: "Active time",
      scaleLinear: "Wall clock",
      cumMode: "Cumulative",
      perCallMode: "Per call",
      cacheZoom: "Focus 90%+",
      cacheLinear: "Linear",
      noData: "No Codex GPT requests in this time range",
      noMatch: "No matching requests",
      searchPlaceholder: "Filter model, effort, session ID, or source…",
      searchAria: "Filter requests",
      pageSizeAria: "Rows per page",
      summaryLine: (reqs, inp, cr, out, reas) =>
        `${reqs} requests · In ${inp} (Cache ${cr}) · Out ${out} (Reasoning ${reas})`,
      summaryMatched: (matched, total) => `${matched} of ${total} matching requests`,
      cols: {
        time: "Time",
        model: "Model",
        input: "Input (incl. cache)",
        output: "Output",
        cacheHit: "Cache Hit",
        cost: "Est. Cost",
        ttft: "TTFT",
        ansThink: "Answer / Think",
        duration: "Duration",
        speed: "Decode Speed",
      },
      srcExact: "Exact",
      srcEst: "Est",
      detail: {
        time: "Timestamp",
        source: "Data Source",
        session: "Session ID",
        respId: "Response ID",
        timingSrc: "TTFT Source",
        firstItem: "First Stream Item",
        callKind: "Turn Kind",
        uncachedIn: "Uncached Input",
        cacheRead: "Cache Read",
        outputSplit: "Output Split",
        decodeTime: "Net Decode Time",
        tier: "Service Tier",
      },
      srcLabels: {
        sqlite_log: "logs_<N>.sqlite (nanosecond send → first stream item)",
        rollout: "rollout-*.jsonl (started_at_ms estimate)",
        rollout_dur_only: "Duration only (tool turn outside SQLite retention)",
        none: "No timing data",
      },
      callKinds: {
        tool: "Tool only",
        mixed: "Message + tool",
        message: "Message",
      },
      speedKinds: {
        decode: "Decode",
        e2e: "E2E",
        e2e_lower_bound: "E2E lower bound",
        none: "None",
      },
      tiers: {
        default: "Standard",
        priority: "Fast",
        fast: "Fast",
        ultrafast: "Ultrafast",
        flex: "Flex",
        batch: "Batch",
      },
      pageRange: (a, b, tot) => `${a}–${b} of ${tot}`,
      perPage: "/ page",
      prev: "Prev",
      next: "Next",
      settings: {
        title: "Settings & Safety Mode",
        subtitle: "Saved locally in ~/.config/codex-gpt-usage/settings.json — never modifies ~/.codex/",
        saving: "Saving…",
        saved: "Saved",
        saveError: "Save failed",
        reset: "Reset defaults",
        secSafety: "Data Sources & WAL Read-Only Safety",
        useSqliteLabel: "Enable logs_<N>.sqlite exact TTFT enrichment (Recommended)",
        useSqliteDesc: "Incrementally reads ~/.codex/logs_<N>.sqlite with mode=ro + PRAGMA query_only=ON and closes immediately (uses immutable=1 with post-read verification when Codex is idle). Turn off for strict zero-SQLite plaintext rollout mode.",
        sqliteStatus: (sq, cfgEnabled = true) => {
          if (!cfgEnabled || !sq || sq.mode === "disabled") return { cls: "", txt: "Mode: Strict Plaintext Only (zero SQLite access)" };
          if (sq.last_error) return { cls: "warn", txt: `SQLite read warning (fell back to plaintext): ${sq.last_error}` };
          if (sq.mode === "missing") return { cls: "", txt: "~/.codex/logs_<N>.sqlite not found — using rollout-*.jsonl" };
          const tag = sq.mode === "immutable_ro" ? "immutable=1 pread (Codex idle)" : "WAL short read-only incremental";
          return { cls: "ok", txt: `Active · ${tag} · ${sq.spans_cached || 0} exact spans cached` };
        },
        includeZstLabel: "Index compressed history archives (*.jsonl.zst)",
        includeZstDesc: "Streams Codex's Zstandard-compressed history (~/.codex/sessions/**/*.jsonl.zst) read-only in a single paced background thread with monthly sharded cache — zero foreground lag and zero writes inside ~/.codex/.",
        zstStatus: (zst, cfgEnabled = true) => {
          if (!cfgEnabled) {
            return { cls: "", txt: "Disabled (scanning uncompressed rollout-*.jsonl only)" };
          }
          if (!zst || !zst.enabled || zst.backend === "disabled") {
            return { cls: "", txt: "Loading archive index status…" };
          }
          const bMap = {
            stdlib_zstd: "Python zstd",
            zstandard: "zstandard",
            libzstd: "in-process libzstd stream",
            zstd_cli: "zstd pipe stream",
            plain_jsonl: "sharded history JSONL",
          };
          if (zst.backend === "unavailable" && !(Number(zst.cold_jsonl_files) > 0)) {
            return { cls: "warn", txt: "No zstd decoder detected (install zstd or upgrade to Python 3.14+)" };
          }
          const bLbl = bMap[zst.backend] || zst.backend || "zstd";
          const tot = Number(zst.total_files || 0);
          const done = Number(zst.indexed_files || 0);
          const pend = Number(zst.pending_files || 0);
          const fail = Number(zst.failed_files || 0);
          const unread = Number(zst.unreadable_files || 0);
          const skipParts = [];
          if (fail > 0) skipParts.push(`${fail} corrupt skipped`);
          if (unread > 0) skipParts.push(`${unread} unreadable skipped`);
          const failTxt = skipParts.length ? ` · ${skipParts.join(" · ")}` : "";
          if (tot === 0) return { cls: "", txt: `No .jsonl.zst archives found (${bLbl} ready)` };
          if (zst.indexing && pend > 0) {
            return { cls: "ok", txt: `Background indexing · ${done} / ${tot} archives (${bLbl}${failTxt})` };
          }
          if (pend > 0) {
            return { cls: "", txt: `Cached ${done} / ${tot} · ${pend} pending (${bLbl}${failTxt})` };
          }
          if ((fail > 0 || unread > 0) && done === 0) {
            return { cls: "warn", txt: `0 / ${tot} archives readable (${skipParts.join(" · ")} · ${bLbl})` };
          }
          if (fail > 0 || unread > 0) {
            return { cls: "ok", txt: `Indexed ${done} / ${tot} archives${failTxt} (${bLbl})` };
          }
          return { cls: "ok", txt: `Indexed ${done} / ${tot} archives · monthly sharded cache (${bLbl})` };
        },
        archivedLabel: "Include archived sessions (archived_sessions)",
        archivedDesc: "Also scan historical JSONL and .jsonl.zst files under ~/.codex/archived_sessions and extra directories",
        quotaLabel: "Show official quota",
        quotaDesc: "Reads rate_limits embedded inside local rollout-*.jsonl (zero network or CLI calls)",
        secSources: "Multi-Device / Extra .codex Directories",
        sourcesDesc: "Add synced or copied .codex directories from other machines (strictly read-only on sessions/; older history is indexed into monthly gzip shards in the background with zero lag).",
        primaryDirLabel: "Primary directory (~/.codex)",
        primaryDirTag: "Primary · Always on",
        sourceStatusOk: (files, reqs, pend) => pend > 0
          ? `${files} files · ${reqs} requests · indexing (${pend} pending)`
          : `Ready · ${files} files · ${reqs} requests`,
        sourceStatusMissing: "Directory not found or unreadable",
        sourceStatusDisabled: "Disabled (local cache preserved)",
        addPathPlaceholder: "Absolute path to extra .codex directory, e.g. /Users/other/.codex",
        addLabelPlaceholder: "Device label (optional, e.g. Mac Mini)",
        addDirBtn: "Add directory",
        removeDirAria: (lbl) => `Remove directory ${lbl}`,
        addDirInvalid: "Enter a valid absolute path (not filesystem root)",
        addDirDup: "This directory is already configured",
        addDirLimit: "Up to 16 extra directories are supported",
        secPrefs: "Display & Refresh Preferences",
        langLabel: "Language",
        langDesc: "Follow host/browser locale or pick explicitly",
        langAuto: "System",
        defaultPeriodLabel: "Default time range",
        defaultPeriodDesc: "Initial range loaded when opening the dashboard",
        rowsLabel: "Rows per page",
        rowsDesc: "Integer from 1 to 500 (default 20)",
        refreshLabel: "Auto-refresh interval",
        refreshDesc: "Silently updates while visible and idle; skips redraws when unchanged",
        refreshOff: "Off",
        refreshSec: (n) => `${n}s`,
        xScaleLabel: "Default X-axis scale",
        xScaleDesc: "Active time folds long idle gaps so bursts stay readable",
        addModeLabel: "Default additive mode",
        addModeDesc: "Show Tokens and Est. Cost charts as cumulative or per-call by default",
        semLabel: "Semantic table colors",
        semDesc: "Color-code TTFT, cache hit rate, reasoning effort, and duration",
        secAbout: "Privacy & Security Architecture",
        about1Title: "Zero Proxy · Zero Credentials",
        about1Desc: "Preserves official direct Codex connections; never modifies ~/.codex/config.toml, never reads auth.json or API keys, and discards all prompt/reply/tool content during parsing.",
        about2Title: "WAL-Safe Read-Only SQLite",
        about2Desc: "Never writes inside ~/.codex/. Uses short read-only incremental queries closed immediately while Codex runs, and immutable=1 pread with post-read TOCTOU verification when idle.",
        about3Title: "TTFT & True Decode Speed",
        about3Desc: "TTFT measures request dispatch to first streamed item (reasoning/message/tool). Decode speed divides output tokens by (duration − TTFT); short-tail or un-timed turns show ≈ (E2E) or ≥ (lower bound).",
        about4Title: "Local Isolation & Sandbox Hardening",
        about4Desc: "Binds strictly to 127.0.0.1 with Host whitelist, Origin + per-boot X-Page-Token sandbox auth, per-request CSP nonces, and strict MIME checks; local cache/settings use 0600 permissions.",
      },
      footerNote: (files, sq, zst, sources) => {
        const mode = sq?.mode || "disabled";
        const modeText = mode === "disabled"
          ? "Plaintext-only mode"
          : sq?.last_error
            ? "SQLite fallback mode"
            : mode === "missing"
              ? "Rollout estimate mode"
              : "WAL-safe exact mode";
        const enabledSrcs = Array.isArray(sources) ? sources.filter((s) => s && s.enabled) : [];
        const srcPrefix = enabledSrcs.length > 1
          ? `${enabledSrcs.length} directories (${enabledSrcs.map((s) => (s.is_primary ? "Local" : (s.label || s.id))).join(", ")}) · `
          : "";
        let zstPart = "";
        if (zst?.enabled && Number(zst.total_files) > 0 && (zst.backend !== "unavailable" || Number(zst.cold_jsonl_files) > 0)) {
          const done = Number(zst.indexed_files || 0);
          const tot = Number(zst.total_files || 0);
          const pend = Number(zst.pending_files || 0);
          const archLbl = Number(zst.cold_jsonl_files) > 0 ? "archived sessions" : ".zst archives";
          if (zst.indexing && pend > 0) {
            zstPart = ` (incl. ${done}/${tot} ${archLbl}, indexing…)`;
          } else if (done > 0 && pend > 0) {
            zstPart = ` (incl. ${done}/${tot} ${archLbl})`;
          } else if (done > 0) {
            zstPart = ` (incl. ${done} ${archLbl})`;
          }
        }
        return `Read-only from ${srcPrefix}${Number(files) || 0} Codex sessions${zstPart} · ${modeText} · Zero prompt content stored · Cost is estimated`;
      },
      reconcile: {
        title: "Quota Reconcile",
        badgeReadonly: "Read-Only History · Zero Writes to .codex",
        badgeIndexing: (done, tot) => `Indexing quota history ${done}/${tot}`,
        badgeUpdating: "Updating range…",
        loading: "Loading local Codex quota reconciliation…",
        limitAria: "Select quota pool",
        planAria: "Select subscription plan",
        poolAria: "Select quota pool and subscription plan",
        winAria: "Select quota window or ledger",
        unknownPlan: "Unknown",
        winLabel: (w) => w === "weekly" ? "Weekly" : w === "5h" ? "5h Window" : w === "30d" ? "30d Window" : w === "credits" ? "Credits" : w,
        subTabChart: "Trend Curves",
        subTabTable: "Intervals",
        subnavNote: "Drag the bottom curtain handles to zoom any range and recompute live",
        kpiImpliedFull: (w) => w === "weekly" ? "Implied Weekly Quota" : w === "5h" ? "Implied 5h Quota" : w === "30d" ? "Implied 30d Quota" : "Implied Full Quota",
        kpiImpliedSub: (med, p25, p75) => {
          const parts = [];
          if (med) parts.push(`Med ${med}`);
          if (p25 && p75) parts.push(`IQR ${p25}–${p75}`);
          return parts.length ? parts.join(" · ") : "Collecting settled samples";
        },
        kpiPerPct: "Equiv. API Cost / 1%",
        kpiPerPctSub: (tok, fastPct) => {
          const parts = [];
          if (tok) parts.push(`~${tok} tok/1%`);
          if (fastPct > 0) parts.push(`Fast ${fastPct}%`);
          return parts.join(" · ") || "Standard API list pricing";
        },
        kpiDrop: "Tracked Quota Used",
        kpiDropSub: (wins, resets, unacc) => {
          const base = `${wins} win${wins === 1 ? "" : "s"}${resets > 0 ? ` · ${resets} reset${resets === 1 ? "" : "s"}` : ""}`;
          return unacc > 0 ? `${base} · ${unacc}% unaccounted` : `${base} · all attributed`;
        },
        kpiUsage: "Matched Usage",
        kpiUsageSub: (reqs, toks) => `${reqs} reqs · ${toks} tok`,
        kpiCredRate: "Observed $/Credit",
        kpiCredRateSub: (med) => med ? `Median ${med}/credit (ref $0.04)` : "Derived from matched API cost",
        kpiCredSpent: "Credits Spent",
        kpiCredSpentSub: (cnt) => `${cnt} deduction events`,
        kpiCredBal: "Latest Credits Balance",
        kpiCredBalSub: (usd) => usd ? `Est. value ~${usd}` : "From latest local snapshot",
        chartTitleQuota: (w) => w === "weekly" ? "Remaining Weekly Quota (%) & Implied Full Weekly Quota" : w === "5h" ? "Remaining 5h Quota (%) & Implied Full 5h Quota" : w === "30d" ? "Remaining 30d Quota (%) & Implied Full 30d Quota" : "Remaining Quota (%) & Implied Full Quota",
        chartTitleCredits: "Credits Balance & Implied $/Credit Trend",
        legOfficial: "Official Remaining %",
        legEstRem: "Cost-Implied Remaining %",
        legImplied: (w) => w === "weekly" ? "Cum. Implied Weekly" : w === "5h" ? "Cum. Implied 5h" : w === "30d" ? "Cum. Implied 30d" : "Cum. Implied Full",
        legSeg: "Segment Implied",
        legUnacc: "Unaccounted Drop",
        legCredBal: "Credits Balance",
        legCredRate: "Cum. $/Credit",
        zoomSelected: (s, e) => `Range ${s} ~ ${e}`,
        zoomReset: "Reset zoom",
        brushHint: "Drag curtain handles or selection band to zoom (double-click to reset)",
        panelTopQuota: "Remaining (%)",
        panelBotQuota: (w) => w === "weekly" ? "Implied Weekly ($)" : w === "5h" ? "Implied 5h ($)" : w === "30d" ? "Implied 30d ($)" : "Implied Full ($)",
        panelTopCred: "Credits Balance",
        panelBotCred: "Implied $/Credit",
        resetLabel: "Reset",
        topupLabel: "Top-up",
        refAvg: (v) => `Avg ${v}`,
        refMed: (v) => `Med ${v}`,
        tableTitle: "Quota Deduction Intervals & Resets",
        tableTitleCred: "Credits Deductions & Top-ups",
        tableMeta: (snaps, eps) => `${snaps} deduplicated snapshots · ${eps} intervals`,
        colTime: "Time Span",
        colDelta: "Quota Change",
        colUsage: "Matched Usage",
        colCost: "Equiv. API Cost",
        colImplied: "Per 1% / Full",
        colStatus: "Status",
        colCredDelta: "Balance Change",
        colCredUpc: "Implied $/Credit",
        statusMatched: "Matched",
        statusPartial: "Partial",
        statusUnacc: "Unaccounted",
        statusMinorUnacc: "Minor",
        statusReset: "Reset",
        statusTopup: "Top-up",
        resetDesc: (a, b) => `Window reset ${a}% → ${b}%`,
        detailModels: "By Model",
        detailSources: "By Source",
        detailSteps: (n) => `Folded ${n} 1% step transitions`,
        detailSubTime: "Step Time",
        detailSubDelta: "Change",
        detailSubUsage: "Reqs / Tokens",
        detailSubCost: "API Cost",
        tipRem: "Official Remaining",
        tipWinCost: "Window Cum. Cost",
        tipWinDrop: "Window Cum. Used",
        tipImplied: (w) => w === "weekly" ? "Window Implied Weekly" : w === "5h" ? "Window Implied 5h" : "Window Implied Full",
        tipStep: "Step Delta",
        tipFast: "Fast Cost Share",
        tipBal: "Credits Balance",
        tipCredDelta: "Credits Deducted",
        tipCredUpc: "Cum. $/Credit",
        emptyTitle: "No quota history in this range",
        emptyDesc: "No Codex rollout events with rate_limits were found in this range. Try switching to 30d or All.",
        emptyNoDropTitle: "Baseline captured — no quota drops in this range",
        emptyNoDropDesc: "Remaining percentage stayed flat during this period. Switch to 30d or All to inspect earlier windows.",
      },
    },
  };

  const ICONS = {
    overview: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><rect x="1.75" y="1.75" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/><rect x="9" y="1.75" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/><rect x="1.75" y="9" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/><rect x="9" y="9" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/></svg>`,
    list: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M5.5 4h8.25M5.5 8h8.25M5.5 12h8.25" stroke="currentColor" stroke-width="1.45" stroke-linecap="round"/><circle cx="2.75" cy="4" r="1" fill="currentColor"/><circle cx="2.75" cy="8" r="1" fill="currentColor"/><circle cx="2.75" cy="12" r="1" fill="currentColor"/></svg>`,
    reconcile: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 2.2v11.6M4.8 13.8h6.4M2.8 5.2h10.4" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/><path d="M3.2 5.2 1.8 9.2a2.1 2.1 0 0 0 3.8 0L4.2 5.2M11.8 5.2l-1.4 4a2.1 2.1 0 0 0 3.8 0l-1.4-4" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round"/></svg>`,
    settings: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="2.2" stroke="currentColor" stroke-width="1.4"/><path d="M8 1.8v1.4M8 12.8v1.4M1.8 8h1.4M12.8 8h1.4M3.6 3.6l1 1M11.4 11.4l1 1M12.4 3.6l-1 1M4.6 11.4l-1 1" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>`,
    refresh: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M13.5 8a5.5 5.5 0 1 1-1.4-3.68" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M13.5 2.5v2.6h-2.6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    search: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="7.2" cy="7.2" r="4.8" stroke="currentColor" stroke-width="1.4"/><path d="M11 11l3 3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>`,
    cal: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><rect x="2" y="3" width="12" height="11" rx="2" stroke="currentColor" stroke-width="1.4"/><path d="M2 6.5h12M5.5 1.8v2.4M10.5 1.8v2.4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>`,
    area: `<svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 14 7.5 9.5 11.5 12 17 5.5"/></svg>`,
    bar: `<svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><line x1="5" y1="16" x2="5" y2="10"/><line x1="10" y1="16" x2="10" y2="5"/><line x1="15" y1="16" x2="15" y2="8"/></svg>`,
  };

  // 12 maximally separated, perceptually distinct hues (ordered so top-N models never collide)
  const PALETTE_LIGHT = [
    "#059669", // Emerald Green
    "#4338ca", // Indigo
    "#d97706", // Amber Gold
    "#e11d48", // Crimson Rose
    "#0284c7", // Sky Blue
    "#9333ea", // Vivid Violet
    "#ea580c", // Tangerine Orange
    "#0d9488", // Deep Teal
    "#65a30d", // Olive Lime
    "#db2777", // Magenta Pink
    "#475569", // Cool Slate
    "#92400e", // Chestnut Brown
  ];
  const PALETTE_DARK = [
    "#34d399", // Emerald Green
    "#818cf8", // Indigo
    "#fbbf24", // Amber Gold
    "#fb7185", // Coral Rose
    "#38bdf8", // Sky Blue
    "#c084fc", // Bright Violet
    "#fb923c", // Bright Orange
    "#2dd4bf", // Bright Teal
    "#a3e635", // Lime Green
    "#f472b6", // Hot Pink
    "#94a3b8", // Cool Silver
    "#d97706", // Warm Ochre
  ];
  const SAFE_EFFORT_CLASSES = new Set(["low", "medium", "high", "xhigh", "max"]);

  function esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function colorToRgba(colorStr, alpha) {
    const raw = String(colorStr || "#10a37f").trim();
    if (raw.startsWith("#")) {
      const clean = raw.slice(1);
      const hex = clean.length === 3 ? clean.split("").map((c) => c + c).join("") : clean.slice(0, 6);
      const num = parseInt(hex, 16);
      if (!Number.isNaN(num)) {
        return `rgba(${(num >> 16) & 255}, ${(num >> 8) & 255}, ${num & 255}, ${alpha})`;
      }
    }
    const m = /^rgba?\(\s*([0-9.]+)\s*[,\s]\s*([0-9.]+)\s*[,\s]\s*([0-9.]+)/i.exec(raw);
    if (m) return `rgba(${Math.round(+m[1])}, ${Math.round(+m[2])}, ${Math.round(+m[3])}, ${alpha})`;
    return `rgba(16, 163, 127, ${alpha})`;
  }

  function compact(v) {
    const n = Number(v) || 0;
    if (n >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
    if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
    if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
    return String(Math.round(n));
  }

  function money(v) {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    if (!Number.isFinite(n)) return "—";
    if (n >= 100) return `$${n.toFixed(2)}`;
    if (n >= 1) return `$${n.toFixed(2)}`;
    return `$${n.toFixed(3)}`;
  }

  function fmtAggCost(obj) {
    if (!obj) return "—";
    const known = Number(obj.cost_known || 0);
    const unknown = Number(obj.cost_unknown || 0);
    if (known === 0 && unknown > 0) return "—";
    const base = money(obj.cost);
    return base === "—" ? "—" : `${base}${unknown > 0 ? "+" : ""}`;
  }

  function pct(v, digits = 1) {
    const n = Number(v);
    if (!Number.isFinite(n)) return `${(0).toFixed(digits)}%`;
    return `${(n * 100).toFixed(digits)}%`;
  }

  function describeDonutSlice(cx, cy, rOuter, rInner, startDeg, endDeg) {
    const rad = (d) => (d * Math.PI) / 180;
    const largeArc = endDeg - startDeg > 180 ? 1 : 0;
    const x1 = cx + rOuter * Math.cos(rad(startDeg));
    const y1 = cy + rOuter * Math.sin(rad(startDeg));
    const x2 = cx + rOuter * Math.cos(rad(endDeg));
    const y2 = cy + rOuter * Math.sin(rad(endDeg));
    const x3 = cx + rInner * Math.cos(rad(endDeg));
    const y3 = cy + rInner * Math.sin(rad(endDeg));
    const x4 = cx + rInner * Math.cos(rad(startDeg));
    const y4 = cy + rInner * Math.sin(rad(startDeg));
    return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${rOuter} ${rOuter} 0 ${largeArc} 1 ${x2.toFixed(2)} ${y2.toFixed(2)} L ${x3.toFixed(2)} ${y3.toFixed(2)} A ${rInner} ${rInner} 0 ${largeArc} 0 ${x4.toFixed(2)} ${y4.toFixed(2)} Z`;
  }

  function fmtSec(ms, lang) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n <= 0) return "—";
    if (n < 999.5) return `${Math.round(n)}ms`;
    const s = n / 1000;
    const unit = lang === "zh" ? " 秒" : "s";
    if (s < 9.995) return `${s.toFixed(2)}${unit}`;
    if (s < 59.95) return `${s.toFixed(1)}${unit}`;
    const totalSec = Math.round(s);
    const mins = Math.floor(totalSec / 60);
    const rem = totalSec % 60;
    return lang === "zh" ? `${mins}分${rem}秒` : `${mins}m ${rem}s`;
  }

  function fmtSpeed(v, kind, lang) {
    const n = Number(v);
    if (!Number.isFinite(n) || n <= 0) return "—";
    const unit = lang === "zh" ? " token/秒" : " tok/s";
    const prefix = kind === "e2e_lower_bound" ? "≥" : kind === "e2e" ? "≈" : "";
    return `${prefix}${Math.round(n)}${unit}`;
  }

  function fmtModelSpeedSplit(m, lang, { compactMode = false } = {}) {
    if (!m) return "—";
    const fCnt = Number(m.speed_count_fast || 0);
    const sCnt = Number(m.speed_count_std || 0);
    const fSp = Number(m.avg_speed_fast || 0);
    const sSp = Number(m.avg_speed_std || 0);
    const unit = lang === "zh" ? (compactMode ? " tok/s" : " token/秒") : " tok/s";
    if (fCnt > 0 && sCnt > 0 && fSp > 0 && sSp > 0) {
      if (compactMode) {
        return lang === "zh"
          ? `标准 ${Math.round(sSp)} / Fast ${Math.round(fSp)}${unit}`
          : `Std ${Math.round(sSp)} / Fast ${Math.round(fSp)}${unit}`;
      }
      return lang === "zh"
        ? `标准 ${Math.round(sSp)} · Fast ${Math.round(fSp)}${unit}`
        : `Std ${Math.round(sSp)} · Fast ${Math.round(fSp)}${unit}`;
    }
    if (fCnt > 0 && fSp > 0) {
      return `Fast ${Math.round(fSp)}${unit}`;
    }
    if (sCnt > 0 && sSp > 0) {
      return `${Math.round(sSp)}${unit}`;
    }
    return fmtSpeed(m.avg_speed, "decode", lang);
  }

  function fmtUpdatedTime(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso || "").slice(11, 19);
    const p2 = (x) => String(x).padStart(2, "0");
    return `${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
  }

  function fmtReqTime(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso || "").slice(5, 19);
    const now = new Date();
    const p2 = (x) => String(x).padStart(2, "0");
    const sameDay = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
    const hm = `${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
    return sameDay ? hm : `${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${hm}`;
  }

  function fmtResetShort(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const p2 = (x) => String(x).padStart(2, "0");
    return `${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
  }

  function todayLocalIso() {
    const d = new Date();
    const p2 = (x) => String(x).padStart(2, "0");
    return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
  }

  function parseRowsInput(raw) {
    const parsed = parseInt(String(raw ?? "").trim(), 10);
    if (Number.isNaN(parsed)) return 20;
    return Math.max(1, Math.min(500, parsed));
  }

  function computeFetchWindow(sliceStart, pageSize) {
    const safeStart = Math.max(0, Math.floor(Number(sliceStart) || 0));
    const safePage = Math.max(1, Math.min(500, Math.floor(Number(pageSize) || 20)));
    const limit = Math.max(250, safePage * 2);
    let offset = Math.floor(safeStart / 250) * 250;
    if (offset + limit < safeStart + safePage) {
      offset = safeStart;
    }
    return { offset, limit };
  }

  function filterClientRequests(reqs, selectedModel, searchText, sourceNameById = null) {
    const list = Array.isArray(reqs) ? reqs : [];
    const mFilter = String(selectedModel || "").trim().toLowerCase();
    const qFilter = String(searchText || "").trim().toLowerCase();
    if (!mFilter && !qFilter) return list;
    return list.filter((r) => {
      if (!r || typeof r !== "object") return false;
      if (mFilter && String(r.model || "").toLowerCase() !== mFilter) return false;
      if (qFilter) {
        const sLbl = (sourceNameById && r.source_id && sourceNameById[r.source_id]) ? sourceNameById[r.source_id] : "";
        const hay = `${r.model || ""} ${r.raw_model || ""} ${r.effort || ""} ${r.service_tier || ""} ${r.session_id || ""} ${r.timing_source || ""} ${r.first_item_type || ""} ${r.call_kind || ""} ${sLbl}`.toLowerCase();
        if (!hay.includes(qFilter)) return false;
      }
      return true;
    });
  }

  function computeNiceYAxis(rawMax, { integerOnly = false, fixedTicks = null } = {}) {
    const defaultTicks = fixedTicks || 4;
    if (!rawMax || rawMax <= 0) return { yMax: defaultTicks, yTicks: defaultTicks };
    const target = rawMax * 1.04;
    const bases = fixedTicks ? [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8] : [1, 1.5, 2, 2.5, 5];
    const tickPrefs = fixedTicks ? [fixedTicks] : [4, 5, 3];
    const expCenter = Math.floor(Math.log10(Math.max(1e-6, target / defaultTicks)));
    const expMin = integerOnly ? Math.max(0, expCenter - 1) : expCenter - 1;
    const expMax = Math.max(expCenter + 2, integerOnly ? 1 : expCenter + 2);
    let best = null;
    for (let exp = expMin; exp <= expMax; exp++) {
      const pow = Math.pow(10, exp);
      for (const b of bases) {
        const step = b * pow;
        if (integerOnly && Math.abs(step - Math.round(step)) > 1e-6) continue;
        for (const ticks of tickPrefs) {
          const yMax = step * ticks;
          if (yMax < target - 1e-9) continue;
          const waste = (yMax - rawMax) / rawMax;
          const stepPenalty = (b === 1 || b === 2 || b === 2.5 || b === 5) ? 0 : b === 1.5 ? 0.03 : 0.045;
          const tickPenalty = ticks === 3 ? 0.02 : ticks === 5 ? 0.01 : 0;
          const score = waste + stepPenalty + tickPenalty;
          if (!best || score < best.score) {
            best = { yMax, yTicks: ticks, score };
          }
        }
      }
    }
    return best ? { yMax: best.yMax, yTicks: best.yTicks } : { yMax: target, yTicks: defaultTicks };
  }

  /** Pixel-exact min-max decimation on precomputed pixel X coords: preserves 100% of peaks/valleys. */
  function decimatePixelColumns(pxArr, ys, maxCols) {
    const n = pxArr.length;
    if (n <= maxCols * 2) {
      return { px: pxArr, val: ys, len: n, decimated: false };
    }
    const outX = [];
    const outY = [];
    let bucketCol = Math.floor(pxArr[0]);
    let firstIdx = 0;
    let minIdx = 0;
    let maxIdx = 0;
    let lastIdx = 0;

    const flush = () => {
      const chosen = [firstIdx];
      if (minIdx !== firstIdx) chosen.push(minIdx);
      if (maxIdx !== firstIdx && maxIdx !== minIdx) chosen.push(maxIdx);
      if (lastIdx !== firstIdx && lastIdx !== minIdx && lastIdx !== maxIdx) chosen.push(lastIdx);
      chosen.sort((a, b) => a - b);
      for (let k = 0; k < chosen.length; k++) {
        const idx = chosen[k];
        outX.push(pxArr[idx]);
        outY.push(ys[idx]);
      }
    };

    for (let i = 1; i < n; i++) {
      const col = Math.floor(pxArr[i]);
      if (col === bucketCol) {
        if (ys[i] < ys[minIdx]) minIdx = i;
        if (ys[i] > ys[maxIdx]) maxIdx = i;
        lastIdx = i;
      } else {
        flush();
        bucketCol = col;
        firstIdx = minIdx = maxIdx = lastIdx = i;
      }
    }
    flush();
    return { px: Float64Array.from(outX), val: Float64Array.from(outY), len: outX.length, decimated: true };
  }

  /** O(log N) binary search returning index of element in sorted array closest to target. */
  function nearestSortedIndex(arr, target) {
    let lo = 0;
    let hi = arr.length - 1;
    if (hi <= 0) return 0;
    if (target <= arr[0]) return 0;
    if (target >= arr[hi]) return hi;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      const v = arr[mid];
      if (v === target) return mid;
      if (v < target) lo = mid + 1;
      else hi = mid - 1;
    }
    return Math.abs(arr[lo] - target) < Math.abs(arr[hi] - target) ? lo : hi;
  }

  /** Fritsch-Carlson monotone cubic spline onto Canvas2D path (never overshoots below baseline). */
  function traceMonotoneCanvas(ctx, px, py, len, baseY, topY) {
    if (len === 0) return;
    ctx.moveTo(px[0], py[0]);
    if (len === 1) return;
    if (len > 420) {
      for (let i = 1; i < len; i++) ctx.lineTo(px[i], py[i]);
      return;
    }
    const dx = new Float64Array(len - 1);
    const m = new Float64Array(len - 1);
    for (let i = 0; i < len - 1; i++) {
      const d = px[i + 1] - px[i];
      dx[i] = d > 1e-6 ? d : 1e-6;
      m[i] = (py[i + 1] - py[i]) / dx[i];
    }
    const t = new Float64Array(len);
    t[0] = m[0];
    t[len - 1] = m[len - 2];
    for (let i = 1; i < len - 1; i++) {
      if (m[i - 1] * m[i] <= 0) {
        t[i] = 0;
      } else {
        const w1 = 2 * dx[i] + dx[i - 1];
        const w2 = dx[i] + 2 * dx[i - 1];
        t[i] = (w1 + w2) / (w1 / m[i - 1] + w2 / m[i]);
      }
    }
    for (let i = 0; i < len - 1; i++) {
      if (Math.abs(m[i]) < 1e-9) {
        t[i] = 0;
        t[i + 1] = 0;
      } else {
        const a = t[i] / m[i];
        const b = t[i + 1] / m[i];
        const h = Math.hypot(a, b);
        if (h > 3) {
          const s = 3 / h;
          t[i] = s * a * m[i];
          t[i + 1] = s * b * m[i];
        }
      }
    }
    const clampY = (y) => (y < topY ? topY : y > baseY ? baseY : y);
    for (let i = 0; i < len - 1; i++) {
      const h = dx[i] / 3;
      ctx.bezierCurveTo(
        px[i] + h,
        clampY(py[i] + t[i] * h),
        px[i + 1] - h,
        clampY(py[i + 1] - t[i + 1] * h),
        px[i + 1],
        py[i + 1]
      );
    }
  }

  function formatAxisTime(ms, spanMs) {
    const d = new Date(ms);
    const mo = String(d.getMonth() + 1).padStart(2, "0");
    const da = String(d.getDate()).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    const ss = String(d.getSeconds()).padStart(2, "0");
    if (spanMs <= 12 * 60 * 1000) return `${hh}:${mm}:${ss}`;
    if (spanMs <= 26 * 3600 * 1000) return `${hh}:${mm}`;
    if (spanMs <= 4 * 86400 * 1000) return `${mo}/${da} ${hh}:${mm}`;
    return `${mo}/${da}`;
  }

  function formatAxisTickLabels(tickTimes, spanMs, { allowWideSec = true } = {}) {
    const fmt = (ms, mode) => {
      const d = new Date(ms);
      const mo = String(d.getMonth() + 1).padStart(2, "0");
      const da = String(d.getDate()).padStart(2, "0");
      const hh = String(d.getHours()).padStart(2, "0");
      const mm = String(d.getMinutes()).padStart(2, "0");
      const ss = String(d.getSeconds()).padStart(2, "0");
      if (mode === "hms") return `${hh}:${mm}:${ss}`;
      if (mode === "mdhm") return `${mo}/${da} ${hh}:${mm}`;
      if (mode === "mdhms") return `${mo}/${da} ${hh}:${mm}:${ss}`;
      return formatAxisTime(ms, spanMs);
    };
    let labels = tickTimes.map((ms) => fmt(ms, "auto"));
    const hasAnyDup = (arr) => new Set(arr).size < arr.length;
    const daySet = new Set(tickTimes.map((ms) => {
      const d = new Date(ms);
      return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
    }));
    const sameDay = daySet.size <= 1;
    if (hasAnyDup(labels)) {
      const mode = sameDay ? "hms" : "mdhm";
      labels = tickTimes.map((ms) => fmt(ms, mode));
      // Only add MM/DD HH:mm:ss when ticks span multiple days, still collide, and caller confirms wide labels fit
      if (!sameDay && allowWideSec && hasAnyDup(labels)) {
        labels = tickTimes.map((ms) => fmt(ms, "mdhms"));
      }
    }
    return labels;
  }

  function formatFullTipTime(ms) {
    const d = new Date(ms);
    const mo = String(d.getMonth() + 1).padStart(2, "0");
    const da = String(d.getDate()).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    const ss = String(d.getSeconds()).padStart(2, "0");
    return `${mo}-${da} ${hh}:${mm}:${ss}`;
  }

  function formatChartMetricVal(metric, value, lang) {
    if (metric === "tokens") return compact(value);
    if (metric === "cost") return money(value);
    if (metric === "requests") return String(Math.round(Number(value) || 0));
    if (metric === "cache_hit") return `${(Number(value) || 0).toFixed(1)}%`;
    if (metric === "speed") return fmtSpeed(value, "decode", lang);
    if (metric === "ttft") return fmtSec(value, lang);
    return String(value ?? "");
  }

  function decodeSeries(raw) {
    if (!raw || !raw.count) return null;
    const n = raw.count;
    const ts = new Float64Array(n);
    const m = new Uint16Array(n);
    const tok = new Float64Array(n);
    const cost = new Float64Array(n);
    const tf = new Float64Array(n);
    const ta = new Float64Array(n);
    const th = new Float64Array(n);
    const dur = new Float64Array(n);
    const sp = new Float64Array(n);
    const ch = new Float64Array(n);
    const rc = Array.isArray(raw.rc) && raw.rc.length === n ? Uint32Array.from(raw.rc, (v) => Math.max(1, Number(v) || 1)) : null;
    let cur = Number(raw.t0) || 0;
    for (let i = 0; i < n; i++) {
      cur += Number(raw.dt?.[i]) || 0;
      ts[i] = cur;
      m[i] = Number(raw.m?.[i]) || 0;
      tok[i] = Number(raw.tok?.[i]) || 0;
      const cv = Number(raw.cost?.[i]);
      cost[i] = cv >= 0 ? cv / 100000 : NaN;
      tf[i] = Number(raw.tf?.[i]) > 0 ? Number(raw.tf[i]) : NaN;
      ta[i] = Number(raw.ta?.[i]) > 0 ? Number(raw.ta[i]) : NaN;
      th[i] = Number(raw.th?.[i]) > 0 ? Number(raw.th[i]) : NaN;
      dur[i] = Number(raw.dur?.[i]) > 0 ? Number(raw.dur[i]) : NaN;
      sp[i] = Number(raw.sp?.[i]) > 0 ? Number(raw.sp[i]) : NaN;
      const hv = raw.ch?.[i];
      ch[i] = hv != null && Number(hv) >= 0 ? Number(hv) / 100 : NaN;
    }
    return { models: raw.models || [], n, rawCount: Number(raw.raw_count) || n, bucketed: Boolean(raw.bucketed), ts, m, tok, cost, tf, ta, th, dur, sp, ch, rc };
  }

  function bootApp() {
    const mount = document.getElementById("app");
    if (!mount) return;
    const pageToken = typeof window.__PAGE_TOKEN__ === "string" ? window.__PAGE_TOKEN__ : "";
    if ("__PAGE_TOKEN__" in window) {
      try { delete window.__PAGE_TOKEN__; } catch {}
    }
    const authHeaders = (extra = {}) => (pageToken ? { ...extra, "X-Page-Token": pageToken } : extra);
    const params = new URLSearchParams(location.search);
    const hostLang = (params.get("lang") || navigator.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
    const initialTheme = params.get("theme") === "dark" || params.get("theme") === "light" ? params.get("theme") : null;
    if (initialTheme) document.documentElement.setAttribute("data-theme", initialTheme);
    const initTabRaw = params.get("tab");
    const initTab = initTabRaw === "overview" || initTabRaw === "requests" || initTabRaw === "reconcile" || initTabRaw === "settings" ? initTabRaw : "overview";

    const defaultSettings = {
      lang: "auto",
      default_period: "today",
      rows_per_page: 20,
      auto_refresh_sec: 10,
      default_x_scale: "active",
      default_additive_mode: "cumulative",
      semantic_colors: true,
      use_logs_sqlite: true,
      include_zst: true,
      include_archived: false,
      show_quota: true,
      extra_codex_homes: [],
    };

    const state = {
      lang: hostLang,
      themeOverride: initialTheme,
      activeTab: initTab,
      period: params.get("period") || "default",
      customStart: params.get("start") || "",
      customEnd: params.get("end") || "",
      rangeOpen: params.get("period") === "custom" && !params.get("start"),
      metric: "ttft",
      chartType: "area",
      ttftMode: "dual",
      xScale: "active",
      additiveMode: "cumulative",
      cacheZoom: true,
      selectedModel: (params.get("model") || "").trim() || null,
      selectedSource: (params.get("source") || "").trim(),
      search: (params.get("q") || "").trim(),
      page: 1,
      fetchOffset: 0,
      fetchLimit: 250,
      expandedRow: null,
      settings: { ...defaultSettings, extra_codex_homes: [] },
      settingsHydrated: false,
      saveState: "",
      saveError: "",
      newExtraPath: "",
      newExtraLabel: "",
      extraDirError: "",
      data: null,
      decodedRef: null,
      decoded: null,
      loading: false,
      error: null,
      latencyMs: null,
      reconcileData: null,
      reconcileLoading: false,
      reconcileError: null,
      reconcileKey: "",
      reconPoolKey: "",
      reconWindow: "",
      reconSubTab: "chart",
      reconZoom: null,
      reconExpandedEp: null,
    };

    let lastConfirmedSettings = { ...defaultSettings };
    let fetchSeq = 0;
    let reconcileFetchSeq = 0;
    let activeReconcileCtrl = null;
    let reconcileSilentInFlight = false;
    let reconBrushDragging = false;
    const reconcileCache = new Map();
    const RECONCILE_CACHE_TTL_MS = 15000;
    const RECONCILE_CACHE_MAX = 8;
    let lastReconcileFp = "";
    let activeFetchCtrl = null;
    let inFlightKind = ""; // "period" | "settings" | "filter" | "silent" | ""
    let searchTimer = null;
    let autoRefreshTimer = null;
    let savedBadgeTimer = null;
    let silentInFlight = false;
    let deferredSilentRender = false;
    let deferredSettingsRender = false;
    let lastDataFp = "";
    let searchComposing = false;
    let pendingSearchRender = false;
    let pointerDownInMount = false;
    let selectInteracting = false;
    let selectInteractAt = 0;
    let selectInteractTimer = null;
    function clearSelectInteracting(shouldFlush = true) {
      if (selectInteractTimer) {
        clearTimeout(selectInteractTimer);
        selectInteractTimer = null;
      }
      if (!selectInteracting) return;
      selectInteracting = false;
      if (shouldFlush) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
    }
    function armSelectInteractFallback(delayMs = 2500) {
      if (selectInteractTimer) clearTimeout(selectInteractTimer);
      selectInteractTimer = setTimeout(() => {
        selectInteractTimer = null;
        if (selectInteracting) {
          selectInteracting = false;
          flushDeferredSilentRenderSoon();
        }
      }, delayMs);
    }
    let tooltipEl = null;
    let chartResizeObserver = null;
    let chartDrawRafId = 0;
    let hoverRafId = 0;
    let clearChartOverlay = null;
    let clearPieActive = null;
    let isChartHovered = false;
    let settingsInFlight = false;
    let queuedPatch = null;
    let queuedReset = false;
    let queuedNeedsReload = false;
    let pendingTouchedScale = false;
    let pendingTouchedAdd = false;
    let settingsSaveId = 0;
    let settingsEpoch = 0;
    let lastWindowFetchKey = "";
    let reloadingForToken = false;

    const t = () => I18N[state.lang] || I18N.zh;

    function triggerStaleTokenReload() {
      if (reloadingForToken) return true;
      const lastRt = Number(params.get("_rt") || 0);
      if (Number.isFinite(lastRt) && lastRt > 0 && Date.now() - lastRt < 8000) {
        return false;
      }
      reloadingForToken = true;
      clearTimeout(autoRefreshTimer);
      autoRefreshTimer = null;
      try {
        const nextUrl = new URL(location.href);
        nextUrl.searchParams.set("lang", state.lang);
        if (state.themeOverride) nextUrl.searchParams.set("theme", state.themeOverride);
        if (state.activeTab && state.activeTab !== "overview") nextUrl.searchParams.set("tab", state.activeTab);
        else nextUrl.searchParams.delete("tab");
        if (state.period) nextUrl.searchParams.set("period", state.period);
        if (state.period === "custom" && state.customStart) nextUrl.searchParams.set("start", state.customStart);
        else nextUrl.searchParams.delete("start");
        if (state.period === "custom" && state.customEnd) nextUrl.searchParams.set("end", state.customEnd);
        else nextUrl.searchParams.delete("end");
        if (state.selectedModel) nextUrl.searchParams.set("model", state.selectedModel);
        else nextUrl.searchParams.delete("model");
        if (state.selectedSource) nextUrl.searchParams.set("source", state.selectedSource);
        else nextUrl.searchParams.delete("source");
        if (state.search.trim()) nextUrl.searchParams.set("q", state.search.trim());
        else nextUrl.searchParams.delete("q");
        nextUrl.searchParams.set("_rt", String(Date.now()));
        location.replace(nextUrl.href);
      } catch {
        try { location.reload(); } catch {}
      }
      return true;
    }

    function isDark() {
      if (state.themeOverride === "dark") return true;
      if (state.themeOverride === "light") return false;
      return Boolean(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    }

    let modelColorCacheRef = null;
    let modelColorCacheDark = null;
    let modelColorMap = new Map();

    function getModelColorMap(dark) {
      const modelsArr = state.data?.models || [];
      if (modelColorCacheRef === modelsArr && modelColorCacheDark === dark) {
        return modelColorMap;
      }
      const pal = dark ? PALETTE_DARK : PALETTE_LIGHT;
      const map = new Map();
      const usedSlots = new Set();

      // Reserve flagship signature colors ONLY for exact primary models present in current view
      const names = [];
      for (const m of modelsArr) {
        const k = String(m?.model || "");
        if (k && !names.includes(k)) names.push(k);
      }
      const pinIfPresent = (exactPred, slotIdx) => {
        const hit = names.find((n) => !map.has(n) && exactPred(n));
        if (hit && !usedSlots.has(slotIdx)) {
          map.set(hit, pal[slotIdx]);
          usedSlots.add(slotIdx);
        }
      };
      pinIfPresent((n) => n === "gpt-6.3-astra" || n.startsWith("gpt-6.3-astra-"), 0);
      pinIfPresent((n) => n === "gpt-6.2-sol" || n.startsWith("gpt-6.2-sol-"), 1);

      // Assign every remaining visible model (ranked by volume) the next unused maximally distinct hue
      let cursor = 0;
      for (const n of names) {
        if (map.has(n)) continue;
        while (cursor < pal.length && usedSlots.has(cursor)) cursor++;
        if (cursor < pal.length) {
          map.set(n, pal[cursor]);
          usedSlots.add(cursor);
          cursor++;
        } else {
          // Beyond 12 simultaneous models, cycle deterministically
          map.set(n, pal[map.size % pal.length]);
        }
      }

      modelColorCacheRef = modelsArr;
      modelColorCacheDark = dark;
      modelColorMap = map;
      return map;
    }

    function hashColor(name) {
      const dark = isDark();
      const s = String(name || "");
      const mapped = getModelColorMap(dark).get(s);
      if (mapped) return mapped;
      const pal = dark ? PALETTE_DARK : PALETTE_LIGHT;
      if (s === "gpt-6.3-astra" || s.startsWith("gpt-6.3-astra-")) return pal[0];
      if (s === "gpt-6.2-sol" || s.startsWith("gpt-6.2-sol-")) return pal[1];
      let h = 2166136261;
      for (let i = 0; i < s.length; i++) {
        h ^= s.charCodeAt(i);
        h = Math.imul(h, 16777619) >>> 0;
      }
      return pal[h % pal.length];
    }

    function syncDocumentMeta() {
      document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
      document.title = t().title;
    }

    function ensureTooltip() {
      if (!tooltipEl) {
        tooltipEl = document.createElement("div");
        tooltipEl.className = "chart-tip";
        document.body.appendChild(tooltipEl);
      }
      return tooltipEl;
    }

    function showTooltip(html, x, y) {
      const tip = ensureTooltip();
      tip.innerHTML = html;
      tip.style.display = "block";
      const pad = 12;
      const w = tip.offsetWidth || 210;
      const h = tip.offsetHeight || 100;
      let left = x + 14;
      let top = y - 16;
      if (left + w > window.innerWidth - pad) left = Math.max(pad, x - w - 14);
      if (top + h > window.innerHeight - pad) top = Math.max(pad, window.innerHeight - h - pad);
      if (top < pad) top = pad;
      tip.style.left = `${Math.round(left)}px`;
      tip.style.top = `${Math.round(top)}px`;
    }

    function hideTooltip() {
      const wasChartHovered = isChartHovered;
      if (tooltipEl) tooltipEl.style.display = "none";
      if (clearChartOverlay) clearChartOverlay();
      if (clearPieActive) clearPieActive();
      isChartHovered = false;
      return wasChartHovered;
    }

    function hasActiveSelection() {
      try {
        const sel = window.getSelection ? String(window.getSelection()) : "";
        return Boolean(sel && sel.trim().length > 0);
      } catch {
        return false;
      }
    }

    function scheduleChartDraw() {
      if (chartDrawRafId) return;
      chartDrawRafId = requestAnimationFrame(() => {
        chartDrawRafId = 0;
        if (state.activeTab === "overview" && state.data) drawChart();
        else if (state.activeTab === "reconcile" && state.reconcileData) drawReconcileChart();
      });
    }

    function isEditableFocused() {
      const el = document.activeElement;
      if (!el) return false;
      const tag = (el.tagName || "").toUpperCase();
      if (tag === "SELECT") return selectInteracting;
      return tag === "INPUT" || tag === "TEXTAREA" || Boolean(el.isContentEditable);
    }

    function getDecoded(data) {
      if (!data || !data.series) return null;
      if (state.decodedRef !== data.series) {
        state.decodedRef = data.series;
        state.decoded = decodeSeries(data.series);
      }
      return state.decoded;
    }

    function computeDataFingerprint(d) {
      if (!d) return "";
      const tot = d.totals || {};
      const hmDays = d.heatmap?.days || [];
      let hmReqs = 0;
      let hmToks = 0;
      for (let i = 0; i < hmDays.length; i++) {
        hmReqs += Number(hmDays[i]?.requests || 0);
        hmToks += Number(hmDays[i]?.tokens || 0);
      }
      const qBuckets = (d.quota?.buckets || []).map((b) => [
        b.id || "",
        b.remaining_percent ?? null,
        Boolean(b.expired),
        b.resets_at ?? null,
      ]);
      const srcFp = (d.sources || []).map((s) => [
        s.id || "",
        Boolean(s.enabled),
        Boolean(s.exists),
        Number(s.files || 0),
        Number(s.pending_files || 0),
        Number(s.requests || 0),
      ]);
      return JSON.stringify([
        d.period, d.start_date, d.end_date, d.source_filter || "", d.requests_total, d.requests_matched, d.requests_offset,
        d.requests_filter?.model, d.requests_filter?.q,
        tot.requests, tot.tokens, tot.avg_ttft_ms, tot.p95_ttft_ms, tot.avg_duration_ms,
        tot.avg_speed, tot.avg_speed_fast, tot.avg_speed_std, tot.speed_count_fast, tot.speed_count_std,
        tot.cache_hit, tot.cost, tot.sqlite_ttft_count,
        d.sqlite?.mode, d.sqlite?.last_id, d.sqlite?.last_error, d.sqlite?.spans_cached,
        d.data_bounds?.min_day, d.data_bounds?.max_day,
        hmDays.length, hmReqs, hmToks,
        d.quota?.updated_ms, d.quota?.plan_type || "", qBuckets, srcFp, d.settings,
      ]);
    }

    function getZstBadgeKey(zst) {
      if (!zst || !zst.indexing || !(Number(zst.pending_files) > 0)) return "";
      return `${Number(zst.indexed_files) || 0}/${Number(zst.total_files) || 0}/${Number(zst.pending_files) || 0}/${state.lang}`;
    }

    function renderZstBadgeInner(zst, tr) {
      if (!zst || !zst.indexing || !(Number(zst.pending_files) > 0)) return "";
      return `<span class="zst-badge num"><span class="zst-dot" aria-hidden="true"></span><span class="zst-badge-txt">${esc(tr.zstIndexing(zst.indexed_files || 0, zst.total_files || 0))}</span></span>`;
    }

    function updateZstProgressInPlace(payload) {
      if (!payload) return;
      const tr = t();
      const sq = payload.sqlite || {};
      const zst = payload.zst || {};
      const sub = mount.querySelector(".brand-sub");
      const nextSub = tr.updatedAt(fmtUpdatedTime(payload.generated_at));
      if (sub && sub.textContent !== nextSub) sub.textContent = nextSub;

      const tabCnt = mount.querySelector(".tab-count");
      const nextTabCnt = String(Number(payload.requests_total) || 0);
      if (tabCnt && tabCnt.textContent !== nextTabCnt) tabCnt.textContent = nextTabCnt;

      const badgeSlot = mount.querySelector("#zst-badge-slot");
      if (badgeSlot) {
        const nextKey = getZstBadgeKey(zst);
        if (badgeSlot.getAttribute("data-zst-key") !== nextKey) {
          badgeSlot.setAttribute("data-zst-key", nextKey);
          const existingTxt = badgeSlot.querySelector(".zst-badge-txt");
          if (nextKey && existingTxt) {
            existingTxt.textContent = tr.zstIndexing(zst.indexed_files || 0, zst.total_files || 0);
          } else {
            badgeSlot.innerHTML = renderZstBadgeInner(zst, tr);
          }
        }
      }
      const foot = mount.querySelector("#foot-note");
      const nextFoot = tr.footerNote(payload.files || 0, sq, zst, payload.sources);
      if (foot && foot.textContent !== nextFoot) foot.textContent = nextFoot;
      const zstPill = mount.querySelector("#zst-status-pill");
      if (zstPill) {
        const zInfo = tr.settings.zstStatus(zst, state.settings.include_zst);
        const nextCls = `status-pill ${zInfo.cls}`.trim();
        if (zstPill.className !== nextCls) zstPill.className = nextCls;
        if (zstPill.textContent !== zInfo.txt) zstPill.textContent = zInfo.txt;
      }
      const sqPill = mount.querySelector("#sqlite-status-pill");
      if (sqPill) {
        const sInfo = tr.settings.sqliteStatus(sq, state.settings.use_logs_sqlite);
        const nextCls = `status-pill ${sInfo.cls}`.trim();
        if (sqPill.className !== nextCls) sqPill.className = nextCls;
        if (sqPill.textContent !== sInfo.txt) sqPill.textContent = sInfo.txt;
      }
      for (const sm of (payload.sources || [])) {
        if (!sm || !sm.id) continue;
        const safeId = (typeof CSS !== "undefined" && typeof CSS.escape === "function") ? CSS.escape(sm.id) : sm.id;
        const sp = mount.querySelector(`#src-status-pill-${safeId}`);
        if (!sp) continue;
        let nextCls = "status-pill";
        let nextTxt = "";
        if (!sm.enabled) {
          nextTxt = tr.settings.sourceStatusDisabled;
        } else if (!sm.exists) {
          nextCls = "status-pill warn";
          nextTxt = tr.settings.sourceStatusMissing;
        } else {
          nextCls = "status-pill ok";
          nextTxt = tr.settings.sourceStatusOk(sm.files || 0, sm.requests_all ?? sm.requests ?? 0, sm.pending_files || 0);
        }
        if (sp.className !== nextCls) sp.className = nextCls;
        if (sp.textContent !== nextTxt) sp.textContent = nextTxt;
      }
    }

    function canFlushDeferredSilentRender() {
      return Boolean(
        deferredSilentRender &&
        state.activeTab !== "settings" &&
        !state.rangeOpen &&
        !isEditableFocused() &&
        !isChartHovered &&
        !reconBrushDragging &&
        !hasActiveSelection() &&
        !searchComposing &&
        !pointerDownInMount
      );
    }

    function canFlushDeferredSettingsRender() {
      return Boolean(
        deferredSettingsRender &&
        !isEditableFocused() &&
        !hasActiveSelection() &&
        !searchComposing &&
        !pointerDownInMount
      );
    }

    function flushDeferredSilentRenderSoon() {
      if (canFlushDeferredSettingsRender()) {
        deferredSettingsRender = false;
        if (state.activeTab !== "settings") deferredSilentRender = false;
        renderPreservingFocusAndScroll();
        return;
      }
      if (!canFlushDeferredSilentRender()) return;
      deferredSilentRender = false;
      renderPreservingFocusAndScroll();
    }

    function applySettings(s, isFirst = false) {
      if (!s || typeof s !== "object") return;
      const nextExtras = Array.isArray(s.extra_codex_homes)
        ? s.extra_codex_homes.map((x) => ({ path: String(x.path || ""), label: String(x.label || ""), enabled: x.enabled !== false }))
        : (Array.isArray(state.settings.extra_codex_homes) ? state.settings.extra_codex_homes : []);
      state.settings = { ...state.settings, ...s, extra_codex_homes: nextExtras };
      state.lang = state.settings.lang === "auto" ? hostLang : state.settings.lang;
      const pageSize = Math.max(1, Math.min(500, Number(state.settings.rows_per_page || 20)));
      state.fetchLimit = Math.max(250, pageSize * 2);
      if (isFirst) {
        state.xScale = state.settings.default_x_scale || "active";
        state.additiveMode = state.settings.default_additive_mode || "cumulative";
      }
      syncDocumentMeta();
      scheduleAutoRefresh();
    }

    const BG_POLL_PAUSE_MS = 60 * 1000;
    let windowFocused = typeof document.hasFocus === "function" ? document.hasFocus() : true;
    let mountVisible = true;
    let bgPaused = Boolean(document.hidden);
    let bgPauseTimer = null;
    let bgGraceUntil = !document.hidden ? Date.now() + BG_POLL_PAUSE_MS : 0;
    let pendingPointerResume = false;
    let lastActivityGraceBumpAt = 0;

    function isForegroundActive() {
      return !document.hidden && mountVisible && (windowFocused || Date.now() < bgGraceUntil);
    }

    function armBgPauseTimer(delayMs = BG_POLL_PAUSE_MS) {
      if (bgPauseTimer) {
        clearTimeout(bgPauseTimer);
        bgPauseTimer = null;
      }
      const waitMs = Math.max(500, Number(delayMs) || BG_POLL_PAUSE_MS);
      bgPauseTimer = setTimeout(() => {
        bgPauseTimer = null;
        if (!isForegroundActive()) {
          bgPaused = true;
          const isZstIndexing = Boolean(state.activeTab !== "reconcile" && state.data?.zst?.indexing && state.data.zst.pending_files > 0);
          const isReconIndexing = Boolean(state.activeTab === "reconcile" && state.reconcileData?.timeline_status?.indexing && state.reconcileData.timeline_status.pending_files > 0);
          if (!isZstIndexing && !isReconIndexing) {
            clearTimeout(autoRefreshTimer);
            autoRefreshTimer = null;
          }
        } else if (!windowFocused && !document.hidden) {
          armBgPauseTimer(Math.max(500, bgGraceUntil - Date.now()));
        }
      }, waitMs);
    }

    function extendVisibleGrace({ allowResume = false } = {}) {
      if (document.hidden || !mountVisible) return;
      bgGraceUntil = Date.now() + BG_POLL_PAUSE_MS;
      if (allowResume && bgPaused) {
        syncBackgroundPollState({ fromResume: true });
      } else if (!windowFocused && !bgPaused) {
        armBgPauseTimer(BG_POLL_PAUSE_MS);
      }
    }

    function syncBackgroundPollState({ fromResume = false, deferSilentRefresh = false } = {}) {
      if (document.hidden) {
        if (bgPauseTimer) {
          clearTimeout(bgPauseTimer);
          bgPauseTimer = null;
        }
        bgGraceUntil = 0;
        bgPaused = true;
        pointerDownInMount = false;
        pendingPointerResume = false;
        const isZstIndexing = Boolean(state.activeTab !== "reconcile" && state.data?.zst?.indexing && state.data.zst.pending_files > 0);
        const isReconIndexing = Boolean(state.activeTab === "reconcile" && state.reconcileData?.timeline_status?.indexing && state.reconcileData.timeline_status.pending_files > 0);
        if (!isZstIndexing && !isReconIndexing) {
          clearTimeout(autoRefreshTimer);
          autoRefreshTimer = null;
        }
        return;
      }
      if (!mountVisible) {
        bgGraceUntil = 0;
        if (!bgPaused && !bgPauseTimer) {
          armBgPauseTimer(BG_POLL_PAUSE_MS);
        }
        return;
      }
      // Visible panel (!document.hidden && mountVisible):
      // Grant fresh 60s grace whenever resuming (e.g. switching back via Magpie sidebar without iframe focus)
      if (fromResume && !windowFocused) {
        bgGraceUntil = Date.now() + BG_POLL_PAUSE_MS;
      }
      if (windowFocused || Date.now() < bgGraceUntil) {
        const wasPaused = bgPaused;
        bgPaused = false;
        if (windowFocused) {
          if (bgPauseTimer) {
            clearTimeout(bgPauseTimer);
            bgPauseTimer = null;
          }
        } else {
          armBgPauseTimer(Math.max(500, bgGraceUntil - Date.now()));
        }
        if (fromResume && wasPaused && !deferSilentRefresh && state.data) {
          const autoSec = Number(state.settings.auto_refresh_sec || 0);
          const isZstIndexing = Boolean(state.data?.zst?.indexing && state.data.zst.pending_files > 0);
          const isReconIndexing = Boolean(state.activeTab === "reconcile" && state.reconcileData?.timeline_status?.indexing && state.reconcileData.timeline_status.pending_files > 0);
          if (
            (autoSec > 0 || isZstIndexing || isReconIndexing) &&
            (state.activeTab !== "settings" || isZstIndexing) &&
            !state.loading &&
            !silentInFlight &&
            !state.reconcileLoading &&
            !reconcileSilentInFlight &&
            !settingsInFlight &&
            !state.rangeOpen &&
            !isEditableFocused() &&
            !searchTimer
          ) {
            if (state.activeTab === "reconcile") {
              void fetchReconcile({ silent: true, keepScroll: true });
            } else {
              void refresh({ silent: true, keepScroll: true, kind: "silent" });
            }
          }
          scheduleAutoRefresh();
        } else if (fromResume && !autoRefreshTimer) {
          scheduleAutoRefresh();
        }
        return;
      }
      // Visible but unfocused desktop/iframe window past grace window: pause after 60s of inactivity & zero new requests
      if (!bgPaused && !bgPauseTimer) {
        armBgPauseTimer(BG_POLL_PAUSE_MS);
      }
    }

    function scheduleAutoRefresh() {
      clearTimeout(autoRefreshTimer);
      autoRefreshTimer = null;
      const isZstIndexing = Boolean(state.activeTab !== "reconcile" && state.data?.zst?.indexing && state.data.zst.pending_files > 0);
      const isReconIndexing = Boolean(state.activeTab === "reconcile" && state.reconcileData?.timeline_status?.indexing && state.reconcileData.timeline_status.pending_files > 0);
      const anyIndexing = isZstIndexing || isReconIndexing;
      if ((document.hidden || bgPaused) && !anyIndexing) return;
      const sec = Number(state.settings.auto_refresh_sec || 0);
      if (!anyIndexing && sec <= 0) return;
      const effectiveSec = anyIndexing ? (sec > 0 ? Math.min(sec, 3) : 3) : sec;
      autoRefreshTimer = setTimeout(() => {
        autoRefreshTimer = null;
        const stillZst = Boolean(state.activeTab !== "reconcile" && state.data?.zst?.indexing && state.data.zst.pending_files > 0);
        const stillRecon = Boolean(state.activeTab === "reconcile" && state.reconcileData?.timeline_status?.indexing && state.reconcileData.timeline_status.pending_files > 0);
        const stillIndexing = stillZst || stillRecon;
        if ((document.hidden || bgPaused) && !stillIndexing) return;
        const allowSettingsPoll = state.activeTab !== "settings" || stillZst;
        if (
          allowSettingsPoll &&
          !state.loading &&
          !silentInFlight &&
          !state.reconcileLoading &&
          !reconcileSilentInFlight &&
          !settingsInFlight &&
          !state.rangeOpen &&
          !isEditableFocused() &&
          !searchTimer
        ) {
          if (state.activeTab === "reconcile") {
            void fetchReconcile({ silent: true, keepScroll: true });
          } else {
            void refresh({ silent: true, keepScroll: true, kind: "silent" });
          }
        } else {
          scheduleAutoRefresh();
        }
      }, effectiveSec * 1000);
    }

    function canFilterLocally(data) {
      if (!data) return false;
      const rf = data.requests_filter || { model: "", q: "" };
      const total = data.requests_total ?? 0;
      const loaded = (data.requests || []).length;
      return !rf.model && !rf.q && (data.requests_offset || 0) === 0 && loaded >= total;
    }

    function getSourceNameMap(data) {
      const tr = t();
      const map = { primary: tr.primarySource };
      for (const s of (data?.sources || [])) {
        if (!s || !s.id) continue;
        map[s.id] = s.is_primary ? tr.primarySource : (s.label || s.id);
      }
      return map;
    }

    function getRequestView(data) {
      const allReqs = data?.requests || [];
      const pageSize = Math.max(1, Math.min(500, Number(state.settings.rows_per_page || 20)));
      const wantModel = state.selectedModel || "";
      const wantQ = state.search.trim();
      const localFilter = canFilterLocally(data);
      const srcMap = localFilter ? getSourceNameMap(data) : null;
      const list = localFilter ? filterClientRequests(allReqs, wantModel, wantQ, srcMap) : allReqs;
      const totalMatched = localFilter ? list.length : (data?.requests_matched ?? list.length);
      const offset = localFilter ? 0 : (data?.requests_offset || 0);
      const totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));
      const page = Math.max(1, Math.min(state.page, totalPages));
      const sliceStart = (page - 1) * pageSize;
      const localStart = sliceStart - offset;
      const loadedEnd = offset + list.length;
      const windowMissing = !localFilter && totalMatched > 0 && (localStart < 0 || (Math.min(totalMatched, sliceStart + pageSize) > loadedEnd));
      const shown = localStart >= 0 ? list.slice(localStart, localStart + pageSize) : [];
      return {
        localFilter,
        list,
        shown,
        pageSize,
        totalMatched,
        totalPages,
        page,
        sliceStart,
        offset,
        loadedEnd,
        windowMissing,
        wantModel,
        wantQ,
      };
    }

    function needsServerRefetch(data) {
      if (!data) return true;
      if (state.loading && (inFlightKind === "period" || inFlightKind === "settings")) return true;
      const rf = data.requests_filter || { model: "", q: "" };
      const wantModel = state.selectedModel || "";
      const wantQ = state.search.trim();
      if (canFilterLocally(data)) return false;
      return rf.model !== wantModel || rf.q !== wantQ;
    }

    function cancelObsoleteInflight() {
      // Never cancel an in-flight period switch or settings reload!
      if (inFlightKind === "period" || inFlightKind === "settings") return;
      if (state.loading || silentInFlight) {
        fetchSeq++;
        if (activeFetchCtrl) {
          try { activeFetchCtrl.abort(); } catch {}
          activeFetchCtrl = null;
        }
        state.loading = false;
        silentInFlight = false;
        inFlightKind = "";
      }
    }

    async function refresh({ silent = false, keepScroll = true, fresh = false, kind = "filter" } = {}) {
      const seq = ++fetchSeq;
      const reqSettingsEpoch = settingsEpoch;
      inFlightKind = silent ? "silent" : kind;
      let abortCtrl = null;
      if (silent) {
        silentInFlight = true;
      } else {
        if (activeFetchCtrl) {
          try { activeFetchCtrl.abort(); } catch {}
          activeFetchCtrl = null;
        }
        if (typeof AbortController === "function") {
          abortCtrl = new AbortController();
          activeFetchCtrl = abortCtrl;
        }
        clearTimeout(searchTimer);
        searchTimer = null;
        silentInFlight = false;
        state.loading = true;
        state.error = null;
        if (!state.data) {
          render();
        } else {
          mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='data']").forEach((btn) => btn.classList.add("spinning"));
        }
      }
      const t0 = performance.now();
      const qs = new URLSearchParams();
      qs.set("period", state.period);
      if (state.period === "custom" && state.customStart) qs.set("start", state.customStart);
      if (state.period === "custom" && state.customEnd) qs.set("end", state.customEnd);
      if (state.selectedModel) qs.set("model", state.selectedModel);
      if (state.selectedSource) qs.set("source", state.selectedSource);
      if (state.search.trim()) qs.set("q", state.search.trim());
      qs.set("limit", String(state.fetchLimit));
      if (state.fetchOffset > 0) qs.set("offset", String(state.fetchOffset));
      if (fresh) qs.set("fresh", "1");

      try {
        const reqUrl = `api/data?${qs.toString()}`;
        const reqInit = abortCtrl
          ? { cache: "no-store", headers: authHeaders(), signal: abortCtrl.signal }
          : { cache: "no-store", headers: authHeaders() };
        let resp;
        const retryDelays = [600, 1200];
        for (let attempt = 0; ; attempt++) {
          try {
            resp = await fetch(reqUrl, reqInit);
            break;
          } catch (netErr) {
            if (seq !== fetchSeq || netErr?.name === "AbortError") return;
            const msg = String(netErr && netErr.message ? netErr.message : netErr);
            if (attempt < retryDelays.length && /load failed|failed to fetch|networkerror|fetch failed/i.test(msg)) {
              await new Promise((r) => setTimeout(r, retryDelays[attempt]));
              if (seq !== fetchSeq || abortCtrl?.signal?.aborted) return;
              continue;
            }
            throw netErr;
          }
        }
        if (activeFetchCtrl === abortCtrl) activeFetchCtrl = null;
        const payload = await resp.json().catch(() => ({}));
        if (resp.status === 401 && payload?.reload_required) {
          if (seq !== fetchSeq) return;
          if (silent && (state.activeTab === "settings" || isEditableFocused() || searchComposing || isChartHovered || pointerDownInMount)) {
            silentInFlight = false;
            inFlightKind = "";
            scheduleAutoRefresh();
            return;
          }
          if (triggerStaleTokenReload()) return;
          throw new Error(t().staleTokenError);
        }
        if (!resp.ok) throw new Error(payload.error || `HTTP ${resp.status}`);
        if (seq !== fetchSeq) return;
        const nextDataFp = computeDataFingerprint(payload);
        const dataUnchanged = silent && !deferredSilentRender && !state.error && Boolean(state.data) && nextDataFp === lastDataFp;
        state.data = payload;
        lastDataFp = nextDataFp;
        state.latencyMs = Math.max(1, Math.round(performance.now() - t0));
        state.loading = false;
        silentInFlight = false;
        inFlightKind = "";
        state.error = null;

        if (!state.settingsHydrated && payload.settings) {
          state.settingsHydrated = true;
          if (reqSettingsEpoch === settingsEpoch && !settingsInFlight) {
            lastConfirmedSettings = { ...defaultSettings, ...payload.settings };
            applySettings(payload.settings, true);
          }
        } else if (payload.settings && reqSettingsEpoch === settingsEpoch && !settingsInFlight && state.saveState !== "saving") {
          lastConfirmedSettings = { ...defaultSettings, ...payload.settings };
          applySettings(payload.settings, false);
        }
        if (payload.period && state.period === "default") state.period = payload.period;
        if (payload.period === "custom") {
          if (payload.start_date) state.customStart = payload.start_date;
          if (payload.end_date) state.customEnd = payload.end_date;
        }
        // Auto-clear selectedModel when a period switch lands on a range that does not contain that model,
        // and refetch unfiltered requests slice immediately if the server had filtered by the cleared model (and period has requests).
        if (kind === "period" && state.selectedModel) {
          const hasSelected = (payload.models || []).some((m) => m.model === state.selectedModel);
          if (!hasSelected) {
            state.selectedModel = null;
            state.page = 1;
            state.fetchOffset = 0;
            if (payload.requests_filter?.model && (Number(payload.requests_total) || 0) > 0) {
              void refresh({ keepScroll, fresh: false, kind: "filter" });
              return;
            }
          }
        }
        if (dataUnchanged) {
          // Even if .zst progress counters advanced, update pills/badge/footer in-place without tearing down DOM!
          updateZstProgressInPlace(payload);
          scheduleAutoRefresh();
          return;
        }
        // New requests arrived while panel is visible (even if unfocused in side panel) -> keep live grace window alive!
        if (!document.hidden && mountVisible && !windowFocused) {
          extendVisibleGrace();
        }
        // Guard silent poll against clobbering Settings edits, custom range picker, active input, chart hover, text selection, or active click
        if (silent && (state.activeTab === "settings" || state.rangeOpen || isEditableFocused() || isChartHovered || hasActiveSelection() || pointerDownInMount)) {
          deferredSilentRender = true;
          updateZstProgressInPlace(payload);
          scheduleAutoRefresh();
          return;
        }
        if (searchComposing && state.activeTab === "requests") {
          pendingSearchRender = true;
          mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='data']").forEach((btn) => btn.classList.remove("spinning"));
        } else if (state.activeTab === "settings" && isEditableFocused()) {
          deferredSettingsRender = true;
          mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='data']").forEach((btn) => btn.classList.remove("spinning"));
          updateZstProgressInPlace(payload);
        } else {
          deferredSilentRender = false;
          deferredSettingsRender = false;
          renderPreservingFocusAndScroll({ keepScroll });
        }
        scheduleAutoRefresh();
      } catch (err) {
        if (activeFetchCtrl === abortCtrl) activeFetchCtrl = null;
        if (seq !== fetchSeq || err?.name === "AbortError") return;
        state.loading = false;
        silentInFlight = false;
        inFlightKind = "";
        if (!silent) {
          if (state.data) {
            state.selectedSource = state.data.source_filter || "";
          }
          state.error = err?.message || String(err);
          render();
        }
        scheduleAutoRefresh();
      }
    }

    function currentReconcileReqKey() {
      return `${state.period}|${state.period === "custom" ? state.customStart : ""}|${state.period === "custom" ? state.customEnd : ""}`;
    }

    function computeReconcileFingerprint(p) {
      if (!p || typeof p !== "object") return "";
      const ts = p.timeline_status || {};
      const sSig = (p.series || []).map((s) => `${s.key}:${s.last_ts_ms}:${s.total_drop_pct}:${s.reconciled_requests}:${s.reconciled_cost}`).join(";");
      const cl = p.credits_ledger;
      const cSig = cl ? `${cl.latest_ts_ms}:${cl.total_credits_spent}:${cl.matched_cost}` : "";
      return `${p.period}|${p.start_date}|${p.end_date}|${ts.indexing ? 1 : 0}|${ts.indexed_files || 0}|${ts.total_files || 0}|${sSig}|${cSig}`;
    }

    async function fetchReconcile({ silent = false, keepScroll = true, fresh = false } = {}) {
      const seq = ++reconcileFetchSeq;
      const reqKey = currentReconcileReqKey();
      let abortCtrl = null;
      if (fresh) {
        reconcileCache.clear();
      }
      if (!fresh && !silent && reconcileCache.has(reqKey)) {
        const cached = reconcileCache.get(reqKey);
        if (cached && cached.data) {
          const keyChanged = state.reconcileKey !== reqKey;
          state.reconcileData = cached.data;
          state.reconcileKey = reqKey;
          lastReconcileFp = computeReconcileFingerprint(cached.data);
          state.reconcileLoading = false;
          state.reconcileError = null;
          if (keyChanged) {
            state.reconZoom = null;
            state.reconExpandedEp = null;
          }
          if (state.activeTab === "reconcile") {
            deferredSilentRender = false;
            renderPreservingFocusAndScroll({ keepScroll });
          }
          const ageMs = Date.now() - Number(cached.ts || 0);
          const stillIndexing = Boolean(cached.data?.timeline_status?.indexing && Number(cached.data?.timeline_status?.pending_files || 0) > 0);
          if (ageMs < RECONCILE_CACHE_TTL_MS && !stillIndexing) {
            if (activeReconcileCtrl) {
              try { activeReconcileCtrl.abort(); } catch {}
              activeReconcileCtrl = null;
            }
            mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='reconcile']").forEach((btn) => btn.classList.remove("spinning"));
            scheduleAutoRefresh();
            return;
          }
          // Silently revalidate stale cache entry without wiping UI
          silent = true;
        }
      }
      if (silent) {
        reconcileSilentInFlight = true;
      } else {
        if (activeReconcileCtrl) {
          try { activeReconcileCtrl.abort(); } catch {}
          activeReconcileCtrl = null;
        }
        if (typeof AbortController === "function") {
          abortCtrl = new AbortController();
          activeReconcileCtrl = abortCtrl;
        }
        reconcileSilentInFlight = false;
        state.reconcileLoading = true;
        state.reconcileError = null;
        mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='reconcile']").forEach((btn) => btn.classList.add("spinning"));
        if (!state.reconcileData || state.reconcileKey !== reqKey) {
          if (state.activeTab === "reconcile") renderPreservingFocusAndScroll({ keepScroll });
        }
      }

      const qs = new URLSearchParams();
      qs.set("period", state.period);
      if (state.period === "custom" && state.customStart) qs.set("start", state.customStart);
      if (state.period === "custom" && state.customEnd) qs.set("end", state.customEnd);
      if (fresh) qs.set("fresh", "1");

      try {
        const reqUrl = `api/reconcile?${qs.toString()}`;
        const reqInit = abortCtrl
          ? { cache: "no-store", headers: authHeaders(), signal: abortCtrl.signal }
          : { cache: "no-store", headers: authHeaders() };
        let resp;
        const retryDelays = [600, 1200];
        for (let attempt = 0; ; attempt++) {
          try {
            resp = await fetch(reqUrl, reqInit);
            break;
          } catch (netErr) {
            if (seq !== reconcileFetchSeq || netErr?.name === "AbortError") return;
            const msg = String(netErr && netErr.message ? netErr.message : netErr);
            if (attempt < retryDelays.length && /load failed|failed to fetch|networkerror|fetch failed/i.test(msg)) {
              await new Promise((r) => setTimeout(r, retryDelays[attempt]));
              if (seq !== reconcileFetchSeq || abortCtrl?.signal?.aborted) return;
              continue;
            }
            throw netErr;
          }
        }
        if (activeReconcileCtrl === abortCtrl) activeReconcileCtrl = null;
        const payload = await resp.json().catch(() => ({}));
        if (resp.status === 401 && payload?.reload_required) {
          if (seq !== reconcileFetchSeq) return;
          if (silent && (isChartHovered || reconBrushDragging || pointerDownInMount)) {
            reconcileSilentInFlight = false;
            scheduleAutoRefresh();
            return;
          }
          if (triggerStaleTokenReload()) return;
          throw new Error(t().staleTokenError);
        }
        if (!resp.ok) throw new Error(payload.error || `HTTP ${resp.status}`);
        if (seq !== reconcileFetchSeq) return;
        const nextFp = computeReconcileFingerprint(payload);
        const unchanged = silent && !deferredSilentRender && !state.reconcileError && Boolean(state.reconcileData) && nextFp === lastReconcileFp;
        if (payload.period) state.period = payload.period;
        if (payload.period === "custom") {
          if (payload.start_date) state.customStart = payload.start_date;
          if (payload.end_date) state.customEnd = payload.end_date;
        }
        const normKey = currentReconcileReqKey();
        const keyChanged = state.reconcileKey !== normKey;
        if (reconcileCache.has(reqKey)) reconcileCache.delete(reqKey);
        reconcileCache.set(reqKey, { data: payload, ts: Date.now() });
        if (normKey !== reqKey) {
          if (reconcileCache.has(normKey)) reconcileCache.delete(normKey);
          reconcileCache.set(normKey, { data: payload, ts: Date.now() });
        }
        while (reconcileCache.size > RECONCILE_CACHE_MAX) {
          const oldest = reconcileCache.keys().next().value;
          if (oldest === undefined) break;
          reconcileCache.delete(oldest);
        }
        state.reconcileData = payload;
        state.reconcileKey = normKey;
        lastReconcileFp = nextFp;
        state.reconcileLoading = false;
        reconcileSilentInFlight = false;
        state.reconcileError = null;
        if (keyChanged) {
          state.reconZoom = null;
          state.reconExpandedEp = null;
        }
        if (unchanged) {
          mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='reconcile']").forEach((btn) => btn.classList.remove("spinning"));
          scheduleAutoRefresh();
          return;
        }
        if (!document.hidden && mountVisible && !windowFocused) {
          extendVisibleGrace();
        }
        if (silent && (state.rangeOpen || isEditableFocused() || isChartHovered || reconBrushDragging || hasActiveSelection() || pointerDownInMount)) {
          deferredSilentRender = true;
          scheduleAutoRefresh();
          return;
        }
        if (state.activeTab === "reconcile") {
          deferredSilentRender = false;
          renderPreservingFocusAndScroll({ keepScroll });
        } else {
          mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='reconcile']").forEach((btn) => btn.classList.remove("spinning"));
        }
        scheduleAutoRefresh();
      } catch (err) {
        if (activeReconcileCtrl === abortCtrl) activeReconcileCtrl = null;
        if (seq !== reconcileFetchSeq || err?.name === "AbortError") return;
        state.reconcileLoading = false;
        reconcileSilentInFlight = false;
        mount.querySelectorAll(".icon-btn[data-action='refresh'][data-refresh-scope='reconcile']").forEach((btn) => btn.classList.remove("spinning"));
        if (!silent) {
          state.reconcileError = err?.message || String(err);
          if (state.activeTab === "reconcile") renderPreservingFocusAndScroll({ keepScroll });
        }
        scheduleAutoRefresh();
      }
    }

    function renderSaveBadgeInner() {
      const st = t().settings;
      if (state.saveState === "saving") return `<span class="saved-badge saving">${esc(st.saving)}</span>`;
      if (state.saveState === "saved") return `<span class="saved-badge saved">✓ ${esc(st.saved)}</span>`;
      if (state.saveState === "error") return `<span class="saved-badge error" title="${esc(state.saveError)}">${esc(st.saveError)}</span>`;
      return "";
    }

    function updateSaveBadgeInPlace() {
      const slot = mount.querySelector("#settings-save-badge");
      if (!slot) return false;
      slot.innerHTML = renderSaveBadgeInner();
      return true;
    }

    function captureFocusTarget() {
      const el = document.activeElement;
      if (!el || !mount.contains(el)) return null;
      const escAttr = (v) => String(v).replace(/\\/g, "\\\\").replace(/"/g, '\\"');
      if (el.id) {
        return typeof CSS !== "undefined" && typeof CSS.escape === "function"
          ? `#${CSS.escape(el.id)}`
          : `[id="${escAttr(el.id)}"]`;
      }
      const setK = el.getAttribute("data-set");
      const setV = el.getAttribute("data-val");
      if (setK && setV !== null) return `[data-set="${escAttr(setK)}"][data-val="${escAttr(setV)}"]`;
      const selMod = el.getAttribute("data-select-model");
      if (selMod !== null) {
        const slot = el.getAttribute("data-model-slot");
        return slot
          ? `[data-select-model="${escAttr(selMod)}"][data-model-slot="${escAttr(slot)}"]`
          : `[data-select-model="${escAttr(selMod)}"]`;
      }
      const singleAttrs = [
        "data-toggle", "data-action", "data-row-key", "data-tab", "data-period",
        "data-metric", "data-ttft-mode", "data-xscale", "data-add", "data-czoom",
        "data-chart-type", "data-req-model", "data-heat-day",
        "data-page-dir", "data-page", "data-clear-model",
        "data-source", "data-extra-toggle", "data-extra-remove",
        "data-recon-limit", "data-recon-plan", "data-recon-win",
        "data-recon-subtab", "data-recon-scale", "data-recon-ep", "data-pie-idx",
      ];
      for (const attr of singleAttrs) {
        const val = el.getAttribute(attr);
        if (val !== null) return `[${attr}="${escAttr(val)}"]`;
      }
      return null;
    }

    function restoreFocusTarget(focusSel) {
      if (!focusSel) return;
      const tryFocus = (sel) => {
        try {
          const el = mount.querySelector(sel);
          if (el && !el.disabled && typeof el.focus === "function") {
            el.focus({ preventScroll: true });
            return true;
          }
        } catch {}
        return false;
      };
      if (tryFocus(focusSel)) return;
      if (focusSel === '[data-page-dir="prev"]') {
        if (!tryFocus('[data-page-dir="next"]')) tryFocus("#req-page-size");
      } else if (focusSel === '[data-page-dir="next"]') {
        if (!tryFocus('[data-page-dir="prev"]')) tryFocus("#req-page-size");
      } else if (
        focusSel === '[data-action="range-apply"]' ||
        focusSel === '[data-action="range-today"]' ||
        focusSel === "#custom-start" ||
        focusSel === "#custom-end"
      ) {
        tryFocus('[data-action="toggle-custom"]');
      } else if (focusSel === '[data-clear-model="1"]') {
        if (!tryFocus('[data-req-model=""]')) tryFocus("#usage-search");
      }
    }

    function renderPreservingFocusAndScroll({ keepScroll = true } = {}) {
      const sy = keepScroll ? window.scrollY : 0;
      const tblScroll = keepScroll ? (mount.querySelector(".table-scroll")?.scrollLeft || 0) : 0;
      const bdScroll = keepScroll ? (mount.querySelector(".breakdown-list")?.scrollTop || 0) : 0;
      const focusSel = captureFocusTarget();
      render();
      if (keepScroll) {
        if (sy > 0) window.scrollTo(0, sy);
        if (tblScroll > 0) {
          const nextTbl = mount.querySelector(".table-scroll");
          if (nextTbl) nextTbl.scrollLeft = tblScroll;
        }
        if (bdScroll > 0) {
          const nextBd = mount.querySelector(".breakdown-list");
          if (nextBd) nextBd.scrollTop = bdScroll;
        }
      } else {
        window.scrollTo(0, 0);
      }
      restoreFocusTarget(focusSel);
    }

    async function flushSettingsQueue() {
      if (settingsInFlight) return;
      settingsInFlight = true;
      let batchNeedsReload = false;
      let confirmedNeedsReload = false;
      let batchHadRowsChange = false;
      try {
        while (queuedReset || queuedPatch) {
          const isReset = queuedReset;
          const patchToSend = isReset ? {} : { ...queuedPatch };
          const stepNeedsReload = queuedNeedsReload;
          if (stepNeedsReload) batchNeedsReload = true;
          if (isReset || patchToSend.rows_per_page !== undefined) batchHadRowsChange = true;
          queuedReset = false;
          queuedNeedsReload = false;
          if (!isReset) {
            queuedPatch = null;
          }

          const body = isReset ? { reset: true } : patchToSend;
          const postInit = {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json; charset=utf-8" }),
            body: JSON.stringify(body),
          };
          let resp;
          try {
            resp = await fetch("api/settings", postInit);
          } catch (netErr) {
            const msg = String(netErr && netErr.message ? netErr.message : netErr);
            if (/load failed|failed to fetch|networkerror|fetch failed/i.test(msg)) {
              await new Promise((r) => setTimeout(r, 600));
              resp = await fetch("api/settings", postInit);
            } else {
              throw netErr;
            }
          }
          const saved = await resp.json().catch(() => ({}));
          if (resp.status === 401 && saved?.reload_required) {
            if (triggerStaleTokenReload()) return;
            throw new Error(t().staleTokenError);
          }
          if (!resp.ok) throw new Error(saved.error || `HTTP ${resp.status}`);

          if (stepNeedsReload) confirmedNeedsReload = true;
          lastConfirmedSettings = { ...defaultSettings, ...saved };
          // Only overwrite state.settings when no newer optimistic edit is queued behind this request
          if (!queuedReset && !queuedPatch) {
            applySettings(saved, isReset);
          }
        }
        pendingTouchedScale = false;
        pendingTouchedAdd = false;
        const myId = ++settingsSaveId;
        state.saveState = "saved";
        state.saveError = "";
        if (batchHadRowsChange) {
          state.fetchLimit = Math.max(250, Number(state.settings.rows_per_page || 20) * 2);
        }
        const canRenderNow = !isEditableFocused() && !searchComposing && !pointerDownInMount;
        let triggeredReload = false;
        if (batchNeedsReload) {
          reconcileFetchSeq += 1;
          if (activeReconcileCtrl) {
            try { activeReconcileCtrl.abort(); } catch {}
            activeReconcileCtrl = null;
          }
          state.reconcileLoading = false;
          reconcileSilentInFlight = false;
          reconcileCache.clear();
          state.reconcileKey = "";
          state.reconcileData = null;
          lastReconcileFp = "";
          triggeredReload = true;
          if (state.activeTab === "settings") {
            if (canRenderNow) renderPreservingFocusAndScroll();
            else { updateSaveBadgeInPlace(); deferredSettingsRender = true; }
          }
          void refresh({ keepScroll: true, fresh: true, kind: "settings" });
        } else if (state.activeTab === "settings") {
          if (canRenderNow) renderPreservingFocusAndScroll();
          else { updateSaveBadgeInPlace(); deferredSettingsRender = true; }
        } else if (batchHadRowsChange && state.activeTab === "requests") {
          const view = getRequestView(state.data);
          if (view.windowMissing) {
            triggeredReload = true;
            void refresh({ keepScroll: true, kind: "settings" });
          } else if (canRenderNow) {
            renderPreservingFocusAndScroll();
          } else {
            deferredSettingsRender = true;
          }
        }
        void triggeredReload;
        clearTimeout(savedBadgeTimer);
        savedBadgeTimer = setTimeout(() => {
          if (myId === settingsSaveId && state.saveState === "saved") {
            state.saveState = "";
            if (!updateSaveBadgeInPlace() && !isEditableFocused() && !searchComposing && !pointerDownInMount && state.activeTab === "settings") {
              renderPreservingFocusAndScroll();
            }
          }
        }, 2000);
      } catch (err) {
        queuedReset = false;
        queuedPatch = null;
        queuedNeedsReload = false;
        // Rollback ALL optimistic xScale/additiveMode changes from both in-flight and aborted queued edits
        applySettings(lastConfirmedSettings, false);
        if (pendingTouchedScale) state.xScale = lastConfirmedSettings.default_x_scale || "active";
        if (pendingTouchedAdd) state.additiveMode = lastConfirmedSettings.default_additive_mode || "cumulative";
        pendingTouchedScale = false;
        pendingTouchedAdd = false;
        state.fetchLimit = Math.max(250, Number(lastConfirmedSettings.rows_per_page || 20) * 2);
        lastWindowFetchKey = "";
        state.saveState = "error";
        state.saveError = err?.message || String(err);
        settingsInFlight = false;
        if (!isEditableFocused() && !searchComposing && !pointerDownInMount) {
          renderPreservingFocusAndScroll();
        } else {
          updateSaveBadgeInPlace();
          deferredSettingsRender = true;
        }
        if (confirmedNeedsReload) {
          void refresh({ keepScroll: true, fresh: true, kind: "settings" });
        }
      } finally {
        settingsInFlight = false;
      }
    }

    function saveSettingsPatch(patch, { reset = false, forceRender = false } = {}) {
      settingsEpoch += 1;
      const needsDataReload = Boolean(
        reset ||
        (patch && (
          patch.use_logs_sqlite !== undefined ||
          patch.include_zst !== undefined ||
          patch.include_archived !== undefined ||
          patch.show_quota !== undefined ||
          patch.extra_codex_homes !== undefined
        ))
      );
      if (reset) {
        queuedReset = true;
        queuedPatch = null;
        queuedNeedsReload = true;
        pendingTouchedScale = true;
        pendingTouchedAdd = true;
        state.selectedSource = "";
        state.page = 1;
        state.fetchOffset = 0;
        applySettings(defaultSettings, true);
      } else if (patch) {
        queuedPatch = { ...(queuedPatch || {}), ...patch };
        if (needsDataReload) queuedNeedsReload = true;
        if (patch.extra_codex_homes !== undefined) {
          state.selectedSource = "";
          state.page = 1;
          state.fetchOffset = 0;
        }
        applySettings({ ...state.settings, ...patch }, false);
        if (patch.default_x_scale) {
          state.xScale = patch.default_x_scale;
          pendingTouchedScale = true;
        }
        if (patch.default_additive_mode) {
          state.additiveMode = patch.default_additive_mode;
          pendingTouchedAdd = true;
        }
        if (patch.rows_per_page !== undefined) {
          state.page = 1;
          state.fetchOffset = 0;
          state.fetchLimit = Math.max(250, Number(patch.rows_per_page) * 2);
        }
      }
      state.saveState = "saving";
      state.saveError = "";
      clearTimeout(savedBadgeTimer);
      const shouldRenderNow = !pointerDownInMount && !searchComposing && (forceRender || !isEditableFocused());
      // Start flushSettingsQueue BEFORE synchronous render so settingsInFlight=true blocks duplicate /api/data fetches
      void flushSettingsQueue();
      if (shouldRenderNow) {
        renderPreservingFocusAndScroll();
      } else {
        updateSaveBadgeInPlace();
      }
    }

    function renderOverview(data) {
      const tr = t();
      const tot = data.totals || {};
      const models = data.models || [];
      const sq = data.sqlite || {};
      const covPct = pct(tot.ttft_coverage || 0);
      const dark = isDark();

      // Left Card: Unified TTFT + Decode Speed + Model mini-list + Token Mix & Cost
      const miniModels = models.slice(0, 4).map((m) => `
        <button class="model-mini-row${state.selectedModel === m.model ? " active" : ""}" data-select-model="${esc(m.model)}" data-model-slot="card" aria-pressed="${state.selectedModel === m.model ? "true" : "false"}" type="button">
          <span class="model-name-wrap">
            <span class="model-dot" style="background:${hashColor(m.model)}"></span>
            <span class="model-name-txt">${esc(m.model)}</span>
          </span>
          <span class="model-mini-metrics num">
            <span>TTFT ${esc(fmtSec(m.avg_ttft_ms, state.lang))}</span>
            <span>${esc(fmtModelSpeedSplit(m, state.lang, { compactMode: true }))}</span>
          </span>
        </button>`).join("");

      // Token Mix Donut (Gemini-style interactive SVG wedges + bi-directional legend hover)
      const rawSlices = [
        { key: "cr", label: tr.kpi.cacheRead, val: Number(tot.cache_read || 0), color: dark ? "#34d399" : "#10b981" },
        { key: "in", label: tr.kpi.uncachedIn, val: Number(tot.input_uncached || 0), color: dark ? "#818cf8" : "#6366f1" },
      ];
      if (Number(tot.cache_write || 0) > 0) {
        rawSlices.push({ key: "cw", label: tr.kpi.cacheWrite, val: Number(tot.cache_write || 0), color: dark ? "#c084fc" : "#9333ea" });
      }
      rawSlices.push(
        { key: "re", label: tr.kpi.reasoning, val: Number(tot.reasoning_tokens || 0), color: dark ? "#fbbf24" : "#f59e0b" },
        { key: "an", label: tr.kpi.answer, val: Number(tot.answer_tokens || 0), color: dark ? "#38bdf8" : "#0284c7" }
      );
      const sumVal = rawSlices.reduce((acc, s) => acc + Math.max(0, s.val), 0);
      const totalTok = Number(tot.tokens || sumVal || 0);
      const shareDen = sumVal > 0 ? sumVal : 1;
      const slices = rawSlices.map((s, idx) => ({
        ...s,
        idx,
        share: sumVal > 0 ? Math.max(0, s.val) / shareDen : 0,
      }));
      const activeSlices = slices.filter((s) => s.val > 0);

      let piePathsHtml = "";
      if (!sumVal || !activeSlices.length) {
        piePathsHtml = `<circle cx="50" cy="50" r="36.5" fill="none" stroke="var(--surface-subtle)" stroke-width="16" />`;
      } else if (activeSlices.length === 1) {
        const only = activeSlices[0];
        const fullRing = "M 50 5.5 A 44.5 44.5 0 1 0 50 94.5 A 44.5 44.5 0 1 0 50 5.5 Z M 50 21.5 A 28.5 28.5 0 1 1 50 78.5 A 28.5 28.5 0 1 1 50 21.5 Z";
        piePathsHtml = `<path class="token-pie-slice is-full" data-pie-idx="${only.idx}" d="${fullRing}" fill="${only.color}" fill-rule="evenodd" />`;
      } else {
        const degs = activeSlices.map((s) => s.share * 360);
        const MIN_DEG = 10;
        for (let pass = 0; pass < 3; pass++) {
          let lockedSum = 0;
          let freeSum = 0;
          const locked = degs.map((d) => {
            if (d < MIN_DEG) {
              lockedSum += MIN_DEG;
              return true;
            }
            freeSum += d;
            return false;
          });
          if (lockedSum === 0 || freeSum <= 0) break;
          const budget = 360 - lockedSum;
          for (let i = 0; i < degs.length; i++) {
            degs[i] = locked[i] ? MIN_DEG : (degs[i] / freeSum) * budget;
          }
        }
        let cursor = -90;
        piePathsHtml = activeSlices
          .map((s, i) => {
            const start = cursor;
            const end = start + degs[i];
            cursor = end;
            const d = describeDonutSlice(50, 50, 44.5, 28.5, start, end);
            return `<path class="token-pie-slice" data-pie-idx="${s.idx}" d="${d}" fill="${s.color}" />`;
          })
          .join("");
      }

      const totalCompact = compact(totalTok);
      const totalSizeClass = totalCompact.length >= 5 ? " is-sm" : "";
      const legHtml = slices.map((s) => {
        const shareStr = sumVal > 0 ? pct(s.share, 1) : "0.0%";
        const exactStr = Number(s.val).toLocaleString();
        return `
        <div class="token-pie-leg-row" tabindex="0" data-pie-idx="${s.idx}" data-pie-label="${esc(s.label)}" data-pie-val="${esc(exactStr)}" data-pie-pct="${esc(pct(s.share, 2))}" data-pie-color="${s.color}">
          <span class="token-pie-leg-name"><span class="token-pie-dot" style="background:${s.color}"></span><span>${esc(s.label)}</span></span>
          <span class="token-pie-leg-vals num"><span class="token-pie-leg-num">${esc(compact(s.val))}</span><span class="token-pie-leg-pct">${esc(shareStr)}</span></span>
        </div>`;
      }).join("");

      const totFastCnt = Number(tot.speed_count_fast || 0);
      const totStdCnt = Number(tot.speed_count_std || 0);
      const totFastSp = Number(tot.avg_speed_fast || 0);
      const totStdSp = Number(tot.avg_speed_std || 0);
      const speedSubLines = tr.kpi.speedSub(fmtSec(tot.avg_duration_ms, state.lang), pct(tot.cache_hit || 0), tot.speed_count || 0);
      if (totFastCnt > 0 && totStdCnt > 0 && totFastSp > 0 && totStdSp > 0) {
        speedSubLines.unshift(
          state.lang === "zh"
            ? `标准 ${Math.round(totStdSp)} · Fast ${Math.round(totFastSp)} token/秒`
            : `Std ${Math.round(totStdSp)} · Fast ${Math.round(totFastSp)} tok/s`
        );
      } else if (totFastCnt > 0 && totFastSp > 0 && totStdCnt === 0) {
        speedSubLines.unshift(`Fast ${Math.round(totFastSp)}${state.lang === "zh" ? " token/秒" : " tok/s"}`);
      }

      const perfCard = `
        <div class="kpi-cell kpi-perf-cell">
          <div class="kpi-perf-row">
            <div class="kpi-perf-col">
              <div class="kpi-head">
                <span class="kpi-label">${esc(tr.kpi.ttft)}</span>
              </div>
              <div class="kpi-value accent num">${esc(fmtSec(tot.avg_ttft_ms, state.lang))}</div>
              <div class="kpi-sub kpi-sub-list num">${tr.kpi.ttftSub(tot.sqlite_ttft_count || 0, tot.rollout_ttft_count || 0, covPct).map((ln) => `<div class="kpi-sub-item">${esc(ln)}</div>`).join("")}</div>
            </div>
            <div class="kpi-perf-col">
              <div class="kpi-head">
                <span class="kpi-label">${esc(tr.kpi.speedTitle)}</span>
              </div>
              <div class="kpi-value num">${esc(fmtSpeed(tot.avg_speed, "decode", state.lang))}</div>
              <div class="kpi-sub kpi-sub-list num">${speedSubLines.map((ln) => `<div class="kpi-sub-item">${esc(ln)}</div>`).join("")}</div>
            </div>
          </div>
          <div class="model-mini-list">${miniModels || `<div class="kpi-sub">${esc(tr.noData)}</div>`}</div>
        </div>`;

      const mixCard = `
        <div class="kpi-cell kpi-mix-cell" id="kpi-token-cell">
          <div class="kpi-head">
            <span class="kpi-label">${esc(tr.kpi.mixTitle)}</span>
            <span class="kpi-pill num">${esc(tr.kpi.estCost)} ${esc(fmtAggCost(tot))}</span>
          </div>
          <div class="token-pie-body">
            <div class="token-pie-wrap">
              <svg class="token-pie-svg" viewBox="0 0 100 100" role="img" aria-label="${esc(`${tr.metrics.tokens}: ${totalCompact}`)}">
                ${piePathsHtml}
              </svg>
              <div class="token-pie-center">
                <span class="token-pie-total${totalSizeClass}">${esc(totalCompact)}</span>
                <span class="token-pie-sub">${esc(tr.kpi.tokenTotalSub)}</span>
              </div>
            </div>
            <div class="token-pie-legend">${legHtml}</div>
          </div>
        </div>`;

      // Right Card: 32-week column-major calendar heatmap + Official Quota
      let quotaHtml = "";
      const q = data.quota;
      if (q && Array.isArray(q.buckets) && q.buckets.length) {
        const nowMs = Date.now();
        const rows = q.buckets.map((b) => {
          const rawRem = Number(b.remaining_percent);
          const rem = Number.isFinite(rawRem) ? Math.max(0, Math.min(100, rawRem)) : 0;
          const resetsAtSec = Number(b.resets_at || 0);
          const isExpired = Boolean(b.expired) || (resetsAtSec > 0 && resetsAtSec * 1000 <= nowMs);
          const cls = isExpired ? "expired" : (rem < 15 ? "low" : rem < 35 ? "warn" : "");
          const wLbl = b.window === "weekly" ? tr.kpi.quotaWinWeekly : b.window === "5h" ? tr.kpi.quotaWin5h : b.window;
          const rst = isExpired ? tr.kpi.quotaExpired : (b.reset_time ? tr.kpi.quotaReset(fmtResetShort(b.reset_time)) : "");
          return `
            <div class="quota-row num${isExpired ? " expired" : ""}">
              <span><strong>${esc(wLbl)}</strong>${q.plan_type ? ` · ${esc(q.plan_type)}` : ""}</span>
              <span><strong>${esc(isExpired ? tr.kpi.quotaExpired : tr.kpi.quotaRem(rem.toFixed(0)))}</strong>${!isExpired && rst ? ` · ${esc(rst)}` : ""}</span>
            </div>
            <div class="quota-bar-track"><div class="quota-bar-fill ${cls}" style="width:${(isExpired ? 100 : rem).toFixed(1)}%"></div></div>`;
        }).join("");
        const updTxt = q.updated_at ? `<div class="quota-updated num">${esc(tr.kpi.quotaUpdated(fmtResetShort(q.updated_at)))}</div>` : "";
        quotaHtml = `<div class="quota-box">${rows}${updTxt}</div>`;
      }

      const hmDays = (data.heatmap?.days || []).slice(-168);
      const hmCols = Math.max(1, Math.ceil(hmDays.length / 7));
      const hmTotalReqs = hmDays.reduce((acc, d) => acc + (Number(d.requests) || 0), 0);
      const maxHm = hmDays.reduce((mx, d) => Math.max(mx, Number(d.tokens || 0)), 0);
      const hmCells = hmDays.map((d) => {
        const v = Number(d.tokens || 0);
        let lv = "";
        if (v > 0 && maxHm > 0) {
          const r = v / maxHm;
          lv = r > 0.72 ? " l4" : r > 0.42 ? " l3" : r > 0.16 ? " l2" : " l1";
        }
        return `<button class="heat-cell${lv}" type="button" data-heat-day="${esc(d.day)}" data-heat-req="${esc(d.requests)}" data-heat-tok="${esc(d.tokens)}" data-heat-cost="${esc(d.cost)}" aria-label="${esc(`${d.day}: ${d.requests} ${tr.reqUnit}`)}"></button>`;
      }).join("");
      const rightCard = `
        <div class="kpi-cell kpi-activity-cell">
          ${quotaHtml}
          <div class="heatmap-wrap">
            <div class="kpi-head">
              <span class="kpi-label">${esc(tr.kpi.heatmapTitle)}</span>
              <span class="kpi-sub num">${esc(`${hmTotalReqs} ${tr.reqUnit}`)}</span>
            </div>
            <div class="heatmap-grid" style="--hm-cols:${hmCols}">${hmCells}</div>
            <div class="heat-foot">
              <span>${esc(tr.kpi.less)}</span>
              <span class="heat-scale">
                <span class="heat-swatch" style="background:var(--heat-0)"></span>
                <span class="heat-swatch" style="background:var(--heat-1)"></span>
                <span class="heat-swatch" style="background:var(--heat-2)"></span>
                <span class="heat-swatch" style="background:var(--heat-3)"></span>
                <span class="heat-swatch" style="background:var(--heat-4)"></span>
              </span>
              <span>${esc(tr.kpi.more)}</span>
            </div>
          </div>
        </div>`;

      // Analytics Card
      const metricBtns = ["ttft", "speed", "tokens", "cost", "cache_hit", "requests"].map((mk) =>
        `<button class="seg-btn${state.metric === mk ? " active" : ""}" data-metric="${mk}" aria-pressed="${state.metric === mk ? "true" : "false"}" type="button">${esc(tr.metrics[mk])}</button>`
      ).join("");

      let subModeHtml = "";
      if (state.metric === "ttft") {
        subModeHtml = `<select class="source-select ttft-mode-select" id="ttft-mode-select" aria-label="${esc(tr.metrics.ttft)}">${["dual", "ttft", "answer", "thinking", "duration"].map((m) =>
          `<option value="${m}"${state.ttftMode === m ? " selected" : ""}>${esc(tr.ttftModes[m])}</option>`
        ).join("")}</select>`;
      } else if ((state.metric === "tokens" || state.metric === "cost") && state.chartType === "area") {
        subModeHtml = `<div class="seg">
          <button class="seg-btn${state.additiveMode === "cumulative" ? " active" : ""}" data-add="cumulative" aria-pressed="${state.additiveMode === "cumulative" ? "true" : "false"}" type="button">${esc(tr.cumMode)}</button>
          <button class="seg-btn${state.additiveMode === "per_call" ? " active" : ""}" data-add="per_call" aria-pressed="${state.additiveMode === "per_call" ? "true" : "false"}" type="button">${esc(tr.perCallMode)}</button>
        </div>`;
      } else if (state.metric === "cache_hit") {
        subModeHtml = `<div class="seg">
          <button class="seg-btn${state.cacheZoom ? " active" : ""}" data-czoom="1" aria-pressed="${state.cacheZoom ? "true" : "false"}" type="button">${esc(tr.cacheZoom)}</button>
          <button class="seg-btn${!state.cacheZoom ? " active" : ""}" data-czoom="0" aria-pressed="${!state.cacheZoom ? "true" : "false"}" type="button">${esc(tr.cacheLinear)}</button>
        </div>`;
      }

      const chartTypeSeg = `<div class="seg">
        <button class="seg-btn icon-only${state.chartType === "area" ? " active" : ""}" data-chart-type="area" aria-pressed="${state.chartType === "area" ? "true" : "false"}" title="${esc(tr.chartArea)}" aria-label="${esc(tr.chartArea)}" type="button">${ICONS.area}</button>
        <button class="seg-btn icon-only${state.chartType === "bar" ? " active" : ""}" data-chart-type="bar" aria-pressed="${state.chartType === "bar" ? "true" : "false"}" title="${esc(tr.chartBar)}" aria-label="${esc(tr.chartBar)}" type="button">${ICONS.bar}</button>
      </div>`;

      const maxModTok = models.reduce((mx, m) => Math.max(mx, m.tokens || 0), 1);
      const breakdownHtml = models.length
        ? models.map((m) => {
            const share = Math.max(2, Math.round(((m.tokens || 0) / maxModTok) * 100));
            return `
              <button class="breakdown-item${state.selectedModel === m.model ? " active" : ""}" data-select-model="${esc(m.model)}" data-model-slot="sidebar" aria-pressed="${state.selectedModel === m.model ? "true" : "false"}" type="button">
                <div class="breakdown-top">
                  <span class="model-name-wrap"><span class="model-dot" style="background:${hashColor(m.model)}"></span><span class="model-name-txt">${esc(m.model)}</span></span>
                  <span class="num">${esc(fmtSec(m.avg_ttft_ms, state.lang))}</span>
                </div>
                <div class="breakdown-bar"><div class="breakdown-bar-fill" style="width:${share}%;background:${hashColor(m.model)}"></div></div>
                <div class="breakdown-meta num">${esc(`${m.requests} ${tr.reqUnit}`)} · ${esc(compact(m.tokens))} · ${esc(fmtModelSpeedSplit(m, state.lang))} · ${esc(pct(m.cache_hit))} · ${esc(fmtAggCost(m))}</div>
              </button>`;
          }).join("")
        : `<div class="kpi-sub">${esc(tr.noData)}</div>`;

      const isInitInst = state.metric === "ttft" || state.metric === "speed" || state.metric === "cache_hit";
      const initPtsCnt = state.metric === "speed" ? Number(tot.speed_count || 0) : Number(tot.requests || 0);
      const ovFilterChip = state.selectedModel
        ? `<button class="filter-chip" data-clear-model="1" aria-label="${esc(tr.clearModelFilter(state.selectedModel))}" type="button"><span class="model-dot" style="background:${hashColor(state.selectedModel)}"></span><span>${esc(state.selectedModel)}</span><span aria-hidden="true">×</span></button>`
        : "";
      return `
        <section class="card overview-bento">${perfCard}${mixCard}${rightCard}</section>
        <section class="card analytics-card">
          <div class="analytics-toolbar">
            <div class="toolbar-group">
              <div class="seg">${metricBtns}</div>
              ${subModeHtml}
              <div class="seg">
                <button class="seg-btn${state.xScale === "active" ? " active" : ""}" data-xscale="active" aria-pressed="${state.xScale === "active" ? "true" : "false"}" type="button">${esc(tr.scaleActive)}</button>
                <button class="seg-btn${state.xScale === "linear" ? " active" : ""}" data-xscale="linear" aria-pressed="${state.xScale === "linear" ? "true" : "false"}" type="button">${esc(tr.scaleLinear)}</button>
              </div>
              ${chartTypeSeg}
              ${ovFilterChip}
            </div>
            <div class="toolbar-right">
              <span class="chart-meta-pill num" id="chart-meta-pill"><span class="chart-meta-dot${isInitInst ? " inst" : ""}" aria-hidden="true"></span>${esc(`${initPtsCnt} ${tr.ptsUnit}`)}</span>
              <button class="icon-btn${state.loading ? " spinning" : ""}" id="toolbar-refresh-btn" data-action="refresh" data-refresh-scope="data" type="button">${ICONS.refresh}<span>${esc(tr.refresh)}</span></button>
            </div>
          </div>
          <div class="analytics-body">
            <div class="chart-stage" id="chart-stage"></div>
            <div class="breakdown-list">${breakdownHtml}</div>
          </div>
        </section>`;
    }

    function drawChart() {
      if (hoverRafId) {
        cancelAnimationFrame(hoverRafId);
        hoverRafId = 0;
      }
      const stage = mount.querySelector("#chart-stage");
      if (!stage || !state.data) return;
      const rect = stage.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) return;

      const tr = t();
      const dec = getDecoded(state.data);
      const metric = state.metric;
      const isInstant = metric === "ttft" || metric === "speed" || metric === "cache_hit";
      const pill = mount.querySelector("#chart-meta-pill");
      if (!dec || !dec.n) {
        clearChartOverlay = null;
        isChartHovered = false;
        if (tooltipEl) tooltipEl.style.display = "none";
        if (pill) pill.innerHTML = `<span class="chart-meta-dot${isInstant ? " inst" : ""}" aria-hidden="true"></span>${esc(`0 ${tr.ptsUnit}`)}`;
        stage.innerHTML = `<div class="chart-empty">${esc(tr.noData)}</div>`;
        return;
      }

      const isDual = metric === "ttft" && state.ttftMode === "dual";
      const isCum = !isInstant && state.chartType === "area" && (metric === "requests" || state.additiveMode === "cumulative");
      const isPerCallAvg = dec.bucketed && state.chartType === "area" && (metric === "tokens" || metric === "cost") && state.additiveMode === "per_call";
      const isActiveScale = state.xScale === "active";

      const allowedIndices = [];
      if (state.selectedModel) {
        const selIdx = dec.models.indexOf(state.selectedModel);
        if (selIdx >= 0) allowedIndices.push(selIdx);
      } else {
        for (let i = 0; i < Math.min(dec.models.length, 8); i++) allowedIndices.push(i);
      }
      const allowedSet = new Set(allowedIndices);

      // Single O(N) pass: collect global visible points & per-model typed buckets
      const globalTsList = [];
      const bucketsByModel = new Map();
      for (const mi of allowedIndices) {
        bucketsByModel.set(mi, { gIdx: [], xs: [], incs: [], incs2: [], toks: [], rcs: [] });
      }

      let visibleReqTotal = 0;
      for (let i = 0; i < dec.n; i++) {
        const mi = dec.m[i];
        if (!allowedSet.has(mi)) continue;
        const ptRc = dec.rc ? dec.rc[i] : 1;
        let v1 = NaN;
        let v2 = NaN;
        if (metric === "ttft") {
          if (state.ttftMode === "dual") {
            v1 = Number.isFinite(dec.tf[i]) && dec.tf[i] > 0 ? dec.tf[i] : NaN;
            v2 = Number.isFinite(dec.dur[i]) && dec.dur[i] > 0 ? dec.dur[i] : NaN;
            if (Number.isNaN(v1) && Number.isNaN(v2)) continue;
          } else if (state.ttftMode === "ttft") v1 = dec.tf[i];
          else if (state.ttftMode === "answer") v1 = dec.ta[i];
          else if (state.ttftMode === "thinking") v1 = dec.th[i];
          else v1 = dec.dur[i];
        } else if (metric === "speed") v1 = dec.sp[i];
        else if (metric === "tokens") v1 = isPerCallAvg ? dec.tok[i] / ptRc : dec.tok[i];
        else if (metric === "cost") v1 = isPerCallAvg && Number.isFinite(dec.cost[i]) ? dec.cost[i] / ptRc : dec.cost[i];
        else if (metric === "cache_hit") v1 = dec.ch[i];
        else if (metric === "requests") v1 = ptRc;

        if (!isDual) {
          if (Number.isNaN(v1)) continue;
          if ((metric === "speed" || metric === "ttft") && v1 <= 0) continue;
        }

        visibleReqTotal += ptRc;
        const tMs = dec.ts[i];
        const gIdx = globalTsList.length;
        globalTsList.push(tMs);
        const b = bucketsByModel.get(mi);
        b.gIdx.push(gIdx);
        b.xs.push(tMs);
        b.incs.push(v1);
        if (isDual) b.incs2.push(v2);
        b.toks.push(dec.tok[i]);
        b.rcs.push(ptRc);
      }

      const M = globalTsList.length;
      if (!M) {
        clearChartOverlay = null;
        isChartHovered = false;
        if (tooltipEl) tooltipEl.style.display = "none";
        if (pill) pill.innerHTML = `<span class="chart-meta-dot${isInstant ? " inst" : ""}" aria-hidden="true"></span>${esc(`0 ${tr.ptsUnit}`)}`;
        stage.innerHTML = `<div class="chart-empty">${esc(tr.noData)}</div>`;
        return;
      }

      const globalTs = Float64Array.from(globalTsList);
      const minTs = globalTs[0];
      const maxTs = globalTs[M - 1];
      const rawSpanMs = Math.max(0, maxTs - minTs);

      const W = Math.max(240, Math.round(rect.width));
      const H = Math.max(220, Math.round(rect.height));
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      let padL = metric === "cost" ? 56 : 48;
      let padR = isDual ? 50 : 16;
      const padT = isDual ? 26 : 16;
      const padB = 28;
      let plotW = Math.max(60, W - padL - padR);
      const plotH = Math.max(80, H - padT - padB);
      const baseY = padT + plotH;

      // Shared X pixel coordinates (Gemini overflow-safe active compression with idle-break seams)
      const globalPx = new Float64Array(M);
      const baseIdleMs = rawSpanMs >= 6 * 3600e3 ? 30 * 60e3 : rawSpanMs >= 60 * 60e3 ? 10 * 60e3 : 3 * 60e3;
      const idleThresholdMs = dec.bucketed
        ? Math.max(baseIdleMs, (rawSpanMs / 1200) * 3.0)
        : baseIdleMs;
      const breaks = [];
      let domainStart = minTs;
      let domainEnd = maxTs;
      let spanMs = rawSpanMs;

      if (isActiveScale && M >= 2) {
        const marginPx = 6;
        const innerW = Math.max(40, plotW - marginPx * 2);
        let breakCount = 0;
        let activeWeightSum = 0;
        for (let g = 1; g < M; g++) {
          const dt = Math.max(0, globalTs[g] - globalTs[g - 1]);
          if (dt > idleThresholdMs) breakCount++;
          else activeWeightSum += 0.72 + 0.28 * Math.sqrt(dt / idleThresholdMs);
        }
        const maxTotalBreakPx = innerW * 0.35;
        const breakPx = breakCount > 0
          ? (activeWeightSum > 0
              ? Math.min(14, maxTotalBreakPx / breakCount)
              : innerW / breakCount)
          : 0;
        const totalBreakPx = breakCount * breakPx;
        const activePxBudget = Math.max(0, innerW - totalBreakPx);
        const weightScale = activeWeightSum > 0 ? activePxBudget / activeWeightSum : 0;

        let curX = padL + marginPx;
        globalPx[0] = curX;
        for (let g = 1; g < M; g++) {
          const dt = Math.max(0, globalTs[g] - globalTs[g - 1]);
          if (dt > idleThresholdMs) {
            breaks.push({ x0: curX, x1: curX + breakPx, dt, fromTs: globalTs[g - 1], toTs: globalTs[g] });
            curX += breakPx;
          } else {
            curX += (0.72 + 0.28 * Math.sqrt(dt / idleThresholdMs)) * weightScale;
          }
          globalPx[g] = curX;
        }
      } else if (M === 1) {
        globalPx[0] = padL + plotW / 2;
        domainStart = minTs - 60000;
        domainEnd = maxTs + 60000;
        spanMs = domainEnd - domainStart;
      } else {
        if (spanMs < 1000) {
          domainStart = minTs - 60000;
          domainEnd = maxTs + 60000;
          spanMs = domainEnd - domainStart;
        } else {
          const padMs = spanMs * 0.025;
          domainStart -= padMs;
          domainEnd += padMs;
          spanMs = domainEnd - domainStart;
        }
        for (let g = 0; g < M; g++) {
          globalPx[g] = padL + ((globalTs[g] - domainStart) / spanMs) * plotW;
        }
      }

      // Build per-model typed series
      const seriesList = [];
      for (const mi of allowedIndices) {
        const b = bucketsByModel.get(mi);
        const len = b.xs.length;
        if (!len) continue;
        const xs = Float64Array.from(b.xs);
        const px = new Float64Array(len);
        const incs = Float64Array.from(b.incs);
        const toks = Float64Array.from(b.toks);
        const rcs = Uint32Array.from(b.rcs);
        const ys = new Float64Array(len);
        const ys2 = isDual ? Float64Array.from(b.incs2) : null;
        for (let j = 0; j < len; j++) px[j] = globalPx[b.gIdx[j]];
        if (isCum) {
          let sum = 0;
          for (let j = 0; j < len; j++) {
            if (Number.isFinite(incs[j])) sum += incs[j];
            ys[j] = sum;
          }
        } else {
          for (let j = 0; j < len; j++) ys[j] = incs[j];
        }
        seriesList.push({
          key: dec.models[mi] || "unknown",
          color: hashColor(dec.models[mi] || "unknown"),
          xs,
          px,
          ys,
          ys2,
          incs,
          toks,
          rcs,
          len,
        });
      }

      const dark = isDark();
      const rightAccentDefault = dark ? "#fbbf24" : "#b45309";
      const getDurColor = (s) => {
        if (seriesList.length === 1) {
          const c = String(s.color || "").toLowerCase();
          if (c === "#b45309" || c === "#d97706" || c === "#fbbf24" || c === "#c2410c" || c === "#ea580c" || c === "#fb923c" || c === "#92400e") {
            return dark ? "#818cf8" : "#4338ca";
          }
          return rightAccentDefault;
        }
        return s.color;
      };

      // Bar-slot aggregation when Bar mode is dense or metric === "requests"
      let barSlots = null;
      let rawMax = 0;
      let rawMaxR = 0;
      let leftValCount = 0;

      if (state.chartType === "bar" && (metric === "requests" || M > 110)) {
        const slotCount = Math.max(20, Math.min(72, Math.floor(plotW / 10)));
        const slotPx = plotW / slotCount;
        const slots = Array.from({ length: slotCount }, (_, si) => ({
          cx: padL + (si + 0.5) * slotPx,
          tStart: Infinity,
          tEnd: -Infinity,
          perSeries: seriesList.map(() => ({ sum: 0, cnt: 0, sum2: 0, cnt2: 0, reqCnt: 0 })),
        }));
        seriesList.forEach((s, si) => {
          for (let j = 0; j < s.len; j++) {
            let idx = Math.floor(((s.px[j] - padL) / plotW) * slotCount);
            if (idx < 0) idx = 0;
            if (idx >= slotCount) idx = slotCount - 1;
            const slot = slots[idx];
            if (s.xs[j] < slot.tStart) slot.tStart = s.xs[j];
            if (s.xs[j] > slot.tEnd) slot.tEnd = s.xs[j];
            const cell = slot.perSeries[si];
            const w = Math.max(1, s.rcs[j] || 1);
            cell.reqCnt += w;
            const v1 = s.incs[j];
            if (!Number.isNaN(v1)) {
              if (isInstant) {
                cell.sum += v1 * w;
                cell.cnt += w;
              } else {
                cell.sum += v1;
                cell.cnt += 1;
              }
              leftValCount++;
            }
            if (isDual && s.ys2) {
              const v2 = s.ys2[j];
              if (!Number.isNaN(v2)) {
                cell.sum2 += v2 * w;
                cell.cnt2 += w;
              }
            }
          }
        });
        for (const slot of slots) {
          if (!isInstant) {
            let stackSum = 0;
            for (const c of slot.perSeries) stackSum += c.sum;
            if (stackSum > rawMax) rawMax = stackSum;
          } else {
            for (const c of slot.perSeries) {
              if (c.cnt > 0) {
                const avg = c.sum / c.cnt;
                if (avg > rawMax) rawMax = avg;
              }
              if (isDual && c.cnt2 > 0) {
                const avg2 = c.sum2 / c.cnt2;
                if (avg2 > rawMaxR) rawMaxR = avg2;
              }
            }
          }
        }
        barSlots = { slots, slotCount, slotPx };
      } else {
        for (const s of seriesList) {
          for (let j = 0; j < s.len; j++) {
            const v1 = s.ys[j];
            if (!Number.isNaN(v1)) {
              leftValCount++;
              if (v1 > rawMax) rawMax = v1;
            }
            if (isDual && s.ys2) {
              const v2 = s.ys2[j];
              if (!Number.isNaN(v2) && v2 > rawMaxR) rawMaxR = v2;
            }
          }
        }
      }
      const hasVals1 = leftValCount > 0 && rawMax > 0;

      // Reference averages for instantaneous metrics (matching Gemini plugin)
      let refAvg = 0;
      let refAvgR = 0;
      if (isInstant) {
        const mInfo = state.selectedModel
          ? (state.data.models || []).find((m) => m.model === state.selectedModel)
          : null;
        const refSrc = state.selectedModel ? mInfo : state.data.totals;
        if (metric === "speed") refAvg = refSrc?.avg_speed || 0;
        else if (metric === "cache_hit") refAvg = (refSrc?.cache_hit || 0) * 100;
        else if (isDual) {
          refAvg = refSrc?.avg_ttft_ms || 0;
          refAvgR = refSrc?.avg_duration_ms || 0;
        } else if (state.ttftMode === "ttft") refAvg = refSrc?.avg_ttft_ms || 0;
        else if (state.ttftMode === "answer") refAvg = refSrc?.avg_tt_answer_ms || 0;
        else if (state.ttftMode === "thinking") refAvg = refSrc?.avg_thinking_ms || 0;
        else refAvg = refSrc?.avg_duration_ms || 0;

        if (refAvg > rawMax) rawMax = refAvg;
        if (isDual && refAvgR > rawMaxR) rawMaxR = refAvgR;
      }

      const computeClippedCeiling = (maxVal, refVal, vals) => {
        if (vals.length >= 10 && maxVal > 0) {
          vals.sort((a, b) => a - b);
          const p95 = vals[Math.min(vals.length - 1, Math.floor((vals.length - 1) * 0.95))] || maxVal;
          if (maxVal > p95 * 2.2) {
            return { ceiling: Math.max(p95 * 1.35, refVal * 1.8), clipped: true };
          }
        }
        return { ceiling: maxVal, clipped: false };
      };

      let yCeilingRaw = rawMax;
      let yClipped = false;
      let yCeilingRawR = rawMaxR;
      let yClippedR = false;
      if (isInstant && metric !== "cache_hit" && M >= 20) {
        const allVals = [];
        const allValsR = [];
        if (barSlots) {
          for (const slot of barSlots.slots) {
            for (const c of slot.perSeries) {
              if (c.cnt > 0) allVals.push(c.sum / c.cnt);
              if (isDual && c.cnt2 > 0) allValsR.push(c.sum2 / c.cnt2);
            }
          }
        } else {
          for (const s of seriesList) {
            for (let j = 0; j < s.len; j++) {
              if (!Number.isNaN(s.ys[j])) allVals.push(s.ys[j]);
              if (isDual && s.ys2 && !Number.isNaN(s.ys2[j])) allValsR.push(s.ys2[j]);
            }
          }
        }
        const leftRes = computeClippedCeiling(rawMax, refAvg, allVals);
        yCeilingRaw = leftRes.ceiling;
        yClipped = leftRes.clipped;
        if (isDual) {
          const rightRes = computeClippedCeiling(rawMaxR, refAvgR, allValsR);
          yCeilingRawR = rightRes.ceiling;
          yClippedR = rightRes.clipped;
        }
      }

      const isCacheZoom = metric === "cache_hit" && state.cacheZoom;
      const CACHE_ZOOM_STOPS = [
        { v: 0, p: 0.0 },
        { v: 90, p: 0.2 },
        { v: 95, p: 0.4 },
        { v: 98, p: 0.6 },
        { v: 99, p: 0.8 },
        { v: 100, p: 1.0 },
      ];
      const primaryCeiling = isDual && yCeilingRaw <= 0 ? yCeilingRawR : yCeilingRaw;
      const { yMax, yTicks } = metric === "cache_hit"
        ? { yMax: 100, yTicks: isCacheZoom ? 5 : 4 }
        : computeNiceYAxis(primaryCeiling, { integerOnly: metric === "requests" || metric === "speed" });
      const yMaxR = isDual
        ? computeNiceYAxis(yCeilingRawR > 0 ? yCeilingRawR : yMax, { fixedTicks: yTicks }).yMax
        : 0;
      const yTickValues = isCacheZoom
        ? CACHE_ZOOM_STOPS.map((s) => s.v)
        : Array.from({ length: yTicks + 1 }, (_, i) => (yMax / yTicks) * i);

      const clippedAny = (yClipped && rawMax > yMax) || (yClippedR && rawMaxR > yMaxR);
      if (pill) {
        const baseCount = `${metric === "requests" || dec.bucketed ? visibleReqTotal : M} ${tr.ptsUnit}`;
        const pillText = clippedAny ? `${baseCount} · ${tr.p95Clipped}` : baseCount;
        pill.innerHTML = `<span class="chart-meta-dot${isInstant ? " inst" : ""}" aria-hidden="true"></span>${esc(pillText)}`;
      }

      const yFor = (v) => {
        const clamped = Math.min(yMax, Math.max(0, v));
        if (isCacheZoom) {
          let p = 0;
          for (let k = 1; k < CACHE_ZOOM_STOPS.length; k++) {
            const a = CACHE_ZOOM_STOPS[k - 1];
            const b = CACHE_ZOOM_STOPS[k];
            if (clamped <= b.v) {
              p = a.p + ((clamped - a.v) / (b.v - a.v)) * (b.p - a.p);
              break;
            }
          }
          return baseY - p * plotH;
        }
        return baseY - (clamped / yMax) * plotH;
      };
      const yForR = (v) => baseY - (Math.min(yMaxR, Math.max(0, v)) / yMaxR) * plotH;

      let baseCanvas = stage.querySelector("#c-base");
      let overCanvas = stage.querySelector("#c-over");
      const chartAria = `${tr.metrics[metric] || tr.title} (${state.chartType === "bar" ? tr.chartBar : tr.chartArea})`;
      if (!baseCanvas || !overCanvas) {
        stage.innerHTML = `<canvas class="chart-canvas" id="c-base" role="img" aria-label="${esc(chartAria)}"></canvas><canvas class="chart-canvas chart-overlay" id="c-over" aria-hidden="true"></canvas>`;
        baseCanvas = stage.querySelector("#c-base");
        overCanvas = stage.querySelector("#c-over");
      } else {
        baseCanvas.setAttribute("aria-label", chartAria);
      }
      const pxW = Math.round(W * dpr);
      const pxH = Math.round(H * dpr);
      if (baseCanvas.width !== pxW || baseCanvas.height !== pxH) {
        baseCanvas.width = pxW; baseCanvas.height = pxH;
        overCanvas.width = pxW; overCanvas.height = pxH;
      }

      const cs = getComputedStyle(document.documentElement);
      const cGrid = cs.getPropertyValue("--grid-line").trim() || "rgba(100,116,139,0.16)";
      const cMuted = cs.getPropertyValue("--text-muted").trim() || "#556275";
      const cSurface = cs.getPropertyValue("--surface").trim() || "#ffffff";
      const cFont = cs.getPropertyValue("--font-sans").trim() || "-apple-system, BlinkMacSystemFont, sans-serif";

      const ctx = baseCanvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);

      const fmtTickY = (v, axisMax = yMax) => {
        if (metric === "cache_hit") return `${Math.round(v)}%`;
        if (v === 0) return "0";
        if (metric === "tokens" || metric === "requests") return compact(v);
        if (metric === "cost") {
          if (axisMax < 0.0001) return `$${v.toFixed(6)}`;
          if (axisMax < 0.001) return `$${v.toFixed(5)}`;
          if (axisMax < 0.05) return `$${v.toFixed(4)}`;
          if (axisMax < 1) return `$${v.toFixed(3)}`;
          if (axisMax >= 100) return `$${Math.round(v)}`;
          if (Math.abs(v - Math.round(v)) < 1e-6) return `$${Math.round(v)}`;
          return `$${v.toFixed(axisMax < 10 ? 2 : 1)}`;
        }
        if (metric === "speed") return `${Math.round(v)}`;
        if (metric === "ttft") {
          if (axisMax < 1500) return `${Math.round(v)}ms`;
          const sec = v / 1000;
          if (Math.abs(sec - Math.round(sec)) < 1e-6) return `${Math.round(sec)}s`;
          if (Math.abs(sec * 10 - Math.round(sec * 10)) < 1e-6) return `${sec.toFixed(1)}s`;
          return `${sec.toFixed(2)}s`;
        }
        return String(v);
      };

      // Dynamically expand padL/padR via measureText so 6+ char ticks (e.g. 1250ms, 250.0M, $0.00025) never clip
      ctx.font = `11px ${cFont}`;
      let maxLeftTickW = 0;
      if (!isDual || hasVals1) {
        for (const val of yTickValues) {
          const tw = ctx.measureText(fmtTickY(val, yMax)).width;
          if (tw > maxLeftTickW) maxLeftTickW = tw;
        }
      }
      let maxRightTickW = 0;
      if (isDual) {
        for (let i = 0; i < yTickValues.length; i++) {
          const tw = ctx.measureText(fmtTickY((yMaxR / yTicks) * i, yMaxR)).width;
          if (tw > maxRightTickW) maxRightTickW = tw;
        }
      }
      const nextPadL = Math.min(Math.floor(W * 0.28), Math.max(padL, Math.ceil(maxLeftTickW) + 14));
      const nextPadR = isDual
        ? Math.min(Math.floor(W * 0.28), Math.max(padR, Math.ceil(maxRightTickW) + 14))
        : padR;
      if (nextPadL !== padL || nextPadR !== padR) {
        const oldPadL = padL;
        const oldPlotW = plotW;
        padL = nextPadL;
        padR = nextPadR;
        plotW = Math.max(60, W - padL - padR);
        const remapX = (x) => padL + ((x - oldPadL) / oldPlotW) * plotW;
        for (let g = 0; g < M; g++) globalPx[g] = remapX(globalPx[g]);
        for (const br of breaks) {
          br.x0 = remapX(br.x0);
          br.x1 = remapX(br.x1);
        }
        for (const s of seriesList) {
          for (let j = 0; j < s.len; j++) s.px[j] = remapX(s.px[j]);
        }
        if (barSlots) {
          barSlots.slotPx = plotW / barSlots.slotCount;
          for (let si = 0; si < barSlots.slotCount; si++) {
            barSlots.slots[si].cx = padL + (si + 0.5) * barSlots.slotPx;
          }
        }
      }

      const canvasTextColor = (col) => {
        if (dark) return col;
        const low = String(col || "").toLowerCase();
        if (low === "#059669") return cs.getPropertyValue("--accent-strong").trim() || "#065f46";
        if (low === "#d97706") return "#b45309";
        if (low === "#0284c7") return "#0369a1";
        if (low === "#0891b2") return "#0e7490";
        if (low === "#ea580c") return "#c2410c";
        if (low === "#0d9488") return "#0f766e";
        if (low === "#65a30d") return "#4d7c0f";
        return col;
      };

      // 1. Subtle Idle-Break Seam Bands + '//' baseline notches (compressed active-time axis)
      if (isActiveScale && breaks.length > 0) {
        const topBreaks = [...breaks]
          .sort((a, b) => b.dt - a.dt)
          .slice(0, 10)
          .sort((a, b) => a.x0 - b.x0);
        let lastDrawnX = -100;
        for (const br of topBreaks) {
          const midX = (br.x0 + br.x1) / 2;
          if (midX - lastDrawnX < 28) continue;
          lastDrawnX = midX;
          const seamW = Math.max(4, br.x1 - br.x0);
          ctx.save();
          ctx.fillStyle = "rgba(128, 138, 160, 0.065)";
          ctx.fillRect(midX - seamW / 2, padT, seamW, plotH);
          ctx.strokeStyle = colorToRgba(cMuted, 0.45);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(midX - 2.5, baseY + 3);
          ctx.lineTo(midX - 0.5, baseY - 3);
          ctx.moveTo(midX + 0.5, baseY + 3);
          ctx.lineTo(midX + 2.5, baseY - 3);
          ctx.stroke();
          ctx.restore();
        }
      }

      // 2. Horizontal gridlines + nice Y ticks + Cache Hit 90% scale-break shading
      if (isCacheZoom) {
        const y90 = Math.round(yFor(90)) + 0.5;
        ctx.save();
        ctx.fillStyle = "rgba(128, 138, 160, 0.048)";
        ctx.fillRect(padL, y90, plotW, baseY - y90);
        const midBreakY = (y90 + baseY) / 2;
        ctx.strokeStyle = colorToRgba(cMuted, 0.5);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(padL - 5, midBreakY - 0.5);
        ctx.lineTo(padL + 1, midBreakY - 3.5);
        ctx.moveTo(padL - 5, midBreakY + 3.5);
        ctx.lineTo(padL + 1, midBreakY + 0.5);
        ctx.stroke();
        ctx.restore();
      }
      ctx.font = `11px ${cFont}`;
      ctx.textBaseline = "middle";
      const rightHeaderColor = seriesList.length === 1 ? getDurColor(seriesList[0]) : cMuted;
      const leftHeaderColor = seriesList.length === 1 && isDual ? seriesList[0].color : cMuted;
      const rightTextColor = seriesList.length === 1 ? canvasTextColor(rightHeaderColor) : cMuted;
      const leftTextColor = seriesList.length === 1 && isDual ? canvasTextColor(leftHeaderColor) : cMuted;

      for (let i = 0; i < yTickValues.length; i++) {
        const val = yTickValues[i];
        const y = Math.round(yFor(val)) + 0.5;
        ctx.save();
        ctx.beginPath();
        ctx.strokeStyle = isCacheZoom && i === 1 ? colorToRgba(cMuted, 0.32) : cGrid;
        ctx.lineWidth = 1;
        if (i > 0) ctx.setLineDash(isCacheZoom && i === 1 ? [4, 3] : [3, 3]);
        ctx.moveTo(padL, y);
        ctx.lineTo(W - padR, y);
        ctx.stroke();
        ctx.restore();

        if (!isDual || hasVals1) {
          ctx.fillStyle = cMuted;
          ctx.textAlign = "right";
          ctx.fillText(fmtTickY(val, yMax), padL - 8, y);
        } else if (i === 0) {
          ctx.fillStyle = cMuted;
          ctx.textAlign = "right";
          ctx.fillText("—", padL - 8, y);
        }
        if (isDual) {
          const valR = (yMaxR / yTicks) * i;
          ctx.fillStyle = seriesList.length === 1 ? rightTextColor : cMuted;
          ctx.textAlign = "left";
          ctx.fillText(fmtTickY(valR, yMaxR), W - padR + 8, y);
        }
      }

      if (isDual) {
        const shortDual = plotW < 280;
        ctx.save();
        ctx.font = `600 10.5px ${cFont}`;
        ctx.textBaseline = "middle";
        const headerY = 10;
        ctx.strokeStyle = leftHeaderColor;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(padL, headerY);
        ctx.lineTo(padL + 12, headerY);
        ctx.stroke();
        ctx.fillStyle = leftTextColor;
        ctx.textAlign = "left";
        const leftLbl = !hasVals1 ? tr.axisTtftNone : (shortDual ? tr.axisTtftLeftShort : tr.axisTtftLeft);
        ctx.fillText(leftLbl, padL + 16, headerY);

        ctx.fillStyle = rightTextColor;
        ctx.textAlign = "right";
        const rightLbl = shortDual ? tr.axisDurRightShort : tr.axisDurRight;
        ctx.fillText(rightLbl, W - padR - 17, headerY);
        ctx.strokeStyle = rightHeaderColor;
        ctx.lineWidth = 1.8;
        ctx.setLineDash([4, 2.5]);
        ctx.beginPath();
        ctx.moveTo(W - padR - 13, headerY);
        ctx.lineTo(W - padR, headerY);
        ctx.stroke();
        ctx.restore();
      }

      // 3. Smart deduplicated X-Axis Ticks
      const xTickCount = Math.max(2, Math.min(7, Math.floor(plotW / 115)));
      ctx.textBaseline = "top";
      ctx.fillStyle = cMuted;
      if (isActiveScale && M >= 2) {
        const tickItems = [];
        for (let i = 0; i <= xTickCount; i++) {
          const targetX = padL + 6 + (i / xTickCount) * (plotW - 12);
          const gIdx = nearestSortedIndex(globalPx, targetX);
          tickItems.push({ i, x: globalPx[gIdx], ts: globalTs[gIdx] });
        }
        const dayKeys = tickItems.map((it) => {
          const d = new Date(it.ts);
          return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
        });
        const uniqueDays = new Set(dayKeys);
        const sameSingleDay = uniqueDays.size === 1;
        const hasRepeatedDay = uniqueDays.size < tickItems.length;

        const fmtCompressedTick = (ms, withSec = false) => {
          const d = new Date(ms);
          const mo = String(d.getMonth() + 1).padStart(2, "0");
          const da = String(d.getDate()).padStart(2, "0");
          const hh = String(d.getHours()).padStart(2, "0");
          const mm = String(d.getMinutes()).padStart(2, "0");
          const ss = String(d.getSeconds()).padStart(2, "0");
          if (sameSingleDay) return (withSec || rawSpanMs <= 12 * 60e3) ? `${hh}:${mm}:${ss}` : `${hh}:${mm}`;
          if (hasRepeatedDay || rawSpanMs <= 4 * 86400e3) return withSec ? `${mo}/${da} ${hh}:${mm}:${ss}` : `${mo}/${da} ${hh}:${mm}`;
          return `${mo}/${da}`;
        };

        let compLabels = tickItems.map((it) => fmtCompressedTick(it.ts, false));
        if (new Set(compLabels).size < compLabels.length) {
          const secLabels = tickItems.map((it) => fmtCompressedTick(it.ts, true));
          const secFirstW = ctx.measureText(secLabels[0]).width;
          const secLastW = ctx.measureText(secLabels[secLabels.length - 1]).width;
          // Only promote to wide MM/DD HH:mm:ss when both boundary labels still fit comfortably without dropping the right edge
          if (sameSingleDay || secFirstW + secLastW + 10 <= plotW) {
            compLabels = secLabels;
          }
        }

        // Anchor leftmost and rightmost boundary labels first so the right end is never dropped
        const lastIdx = tickItems.length - 1;
        const firstLbl = compLabels[0];
        const lastLbl = compLabels[lastIdx];
        const firstW = ctx.measureText(firstLbl).width;
        const lastW = ctx.measureText(lastLbl).width;
        const firstRightEdge = padL + firstW;
        const lastLeftEdge = (W - padR) - lastW;
        const canDrawLast = lastIdx > 0 && lastLbl !== firstLbl && lastLeftEdge >= firstRightEdge + 10;

        ctx.textAlign = "left";
        ctx.fillText(firstLbl, padL, baseY + 9);
        if (canDrawLast) {
          ctx.textAlign = "right";
          ctx.fillText(lastLbl, W - padR, baseY + 9);
        }

        let prevLabel = firstLbl;
        let prevRightEdge = firstRightEdge;
        const rightLimit = canDrawLast ? lastLeftEdge - 10 : (W - padR);
        for (let k = 1; k < lastIdx; k++) {
          const it = tickItems[k];
          const lbl = compLabels[k];
          if (lbl === prevLabel || (canDrawLast && lbl === lastLbl)) continue;
          const tw = ctx.measureText(lbl).width;
          const leftEdge = it.x - tw / 2;
          const rightEdge = leftEdge + tw;
          if (leftEdge < prevRightEdge + 10 || rightEdge > rightLimit) continue;
          ctx.textAlign = "center";
          ctx.fillText(lbl, it.x, baseY + 9);
          prevLabel = lbl;
          prevRightEdge = rightEdge;
        }
      } else if (M === 1) {
        ctx.textAlign = "center";
        ctx.fillText(formatAxisTime(globalTs[0], 60000), globalPx[0], baseY + 9);
      } else {
        const linTimes = [];
        for (let i = 0; i <= xTickCount; i++) {
          linTimes.push(domainStart + (i / xTickCount) * spanMs);
        }
        let linLabels = formatAxisTickLabels(linTimes, spanMs, { allowWideSec: true });
        if (
          xTickCount > 0 &&
          linLabels[0].length > 11 &&
          ctx.measureText(linLabels[0]).width + ctx.measureText(linLabels[xTickCount]).width + 10 > plotW
        ) {
          linLabels = formatAxisTickLabels(linTimes, spanMs, { allowWideSec: false });
        }
        const firstLbl = linLabels[0];
        const lastLbl = linLabels[xTickCount];
        const firstRightEdge = padL + ctx.measureText(firstLbl).width;
        const lastLeftEdge = (W - padR) - ctx.measureText(lastLbl).width;
        const canDrawLast = xTickCount > 0 && lastLbl !== firstLbl && lastLeftEdge >= firstRightEdge + 10;

        ctx.textAlign = "left";
        ctx.fillText(firstLbl, padL, baseY + 9);
        if (canDrawLast) {
          ctx.textAlign = "right";
          ctx.fillText(lastLbl, W - padR, baseY + 9);
        }

        let prevLabel = firstLbl;
        let prevRightEdge = firstRightEdge;
        const rightLimit = canDrawLast ? lastLeftEdge - 10 : (W - padR);
        for (let i = 1; i < xTickCount; i++) {
          const x = padL + (i / xTickCount) * plotW;
          const lbl = linLabels[i];
          if (lbl === prevLabel || (canDrawLast && lbl === lastLbl)) continue;
          const tw = ctx.measureText(lbl).width;
          const leftEdge = x - tw / 2;
          const rightEdge = leftEdge + tw;
          if (leftEdge < prevRightEdge + 10 || rightEdge > rightLimit) continue;
          ctx.textAlign = "center";
          ctx.fillText(lbl, x, baseY + 9);
          prevLabel = lbl;
          prevRightEdge = rightEdge;
        }
      }

      // 4. Series Geometry (Gemini Area/Monotone/Decimated/Gap-Break + Bar-Slot Modes)
      ctx.save();
      ctx.beginPath();
      ctx.rect(padL - 2, padT - 9, plotW + 4, plotH + 11);
      ctx.clip();

      const drawTopClipTriangle = (ox, fillColor, aboveTop = false) => {
        const oy = aboveTop ? (padT - 3.5) : (padT + 4);
        ctx.fillStyle = fillColor;
        ctx.beginPath();
        ctx.moveTo(ox, oy - 3.5);
        ctx.lineTo(ox + 3, oy + 2);
        ctx.lineTo(ox - 3, oy + 2);
        ctx.closePath();
        ctx.fill();
        if (!aboveTop) {
          ctx.strokeStyle = cSurface;
          ctx.lineWidth = 0.8;
          ctx.stroke();
        }
      };

      if (state.chartType === "area") {
        const drawOrder = [...seriesList].reverse();
        const gapBreakMs = isActiveScale ? idleThresholdMs : Math.max(60000, spanMs * 0.22);

        const drawInstantCurve = (xsRaw, pxRaw, ysRaw, rawLen, yFn, yMaxVal, clippedFlag, color, opts = {}) => {
          const { dashed = false, hollowDots = false, areaFill = true, alpha = 1, denseAlpha = 0.78 } = opts;
          let validCount = 0;
          for (let j = 0; j < rawLen; j++) {
            if (!Number.isNaN(ysRaw[j])) validCount++;
          }
          if (!validCount) return;
          let xs = xsRaw;
          let px = pxRaw;
          let ys = ysRaw;
          let origIdx = null;
          let len = rawLen;
          if (validCount < rawLen) {
            xs = new Float64Array(validCount);
            px = new Float64Array(validCount);
            ys = new Float64Array(validCount);
            origIdx = new Int32Array(validCount);
            let w = 0;
            for (let j = 0; j < rawLen; j++) {
              if (!Number.isNaN(ysRaw[j])) {
                xs[w] = xsRaw[j];
                px[w] = pxRaw[j];
                ys[w] = ysRaw[j];
                origIdx[w] = j;
                w++;
              }
            }
            len = validCount;
          }

          const drawDot = (ox, oy, r) => {
            ctx.beginPath();
            ctx.arc(ox, oy, r, 0, Math.PI * 2);
            if (hollowDots) {
              ctx.fillStyle = cSurface;
              ctx.fill();
              ctx.strokeStyle = colorToRgba(color, alpha);
              ctx.lineWidth = Math.max(1.3, r * 0.55);
              ctx.stroke();
            } else {
              ctx.fillStyle = colorToRgba(color, alpha);
              ctx.fill();
              if (r >= 2.4) {
                ctx.strokeStyle = cSurface;
                ctx.lineWidth = 1.2;
                ctx.stroke();
              }
            }
          };

          if (len === 1) {
            drawDot(px[0], yFn(ys[0]), hollowDots ? 3.6 : 4);
            if (clippedFlag && ys[0] > yMaxVal) {
              drawTopClipTriangle(px[0], colorToRgba(color, alpha));
            }
            return;
          }

          const maxColsTotal = Math.max(300, Math.round(plotW));
          const overallDense = len > maxColsTotal * 2;

          let segStart = 0;
          const drawSeg = (from, to) => {
            if (to < from) return;
            if (to === from) {
              const ox = px[from];
              const oy = yFn(ys[from]);
              // When len <= 200, the full dot pass below draws every point once (avoid bullseye double-ring overlap)
              if (len > 200) {
                const isoR = overallDense ? (hollowDots ? 1.5 : 1.7) : (hollowDots ? 1.6 : 1.8);
                drawDot(ox, oy, isoR);
              }
              if (clippedFlag && ys[from] > yMaxVal) {
                drawTopClipTriangle(ox, colorToRgba(color, alpha));
              }
              return;
            }
            const segPxRaw = px.subarray(from, to + 1);
            const segYsRaw = ys.subarray(from, to + 1);
            const segWidthCols = Math.max(16, Math.round(segPxRaw[segPxRaw.length - 1] - segPxRaw[0]));
            const segDec = decimatePixelColumns(segPxRaw, segYsRaw, Math.min(maxColsTotal, segWidthCols));
            const spx = segDec.px;
            const spy = new Float64Array(segDec.len);
            for (let k = 0; k < segDec.len; k++) spy[k] = yFn(segDec.val[k]);

            if (!segDec.decimated && !overallDense) {
              if (areaFill) {
                const grad = ctx.createLinearGradient(0, padT, 0, baseY);
                grad.addColorStop(0, colorToRgba(color, 0.14));
                grad.addColorStop(1, colorToRgba(color, 0.0));
                ctx.beginPath();
                traceMonotoneCanvas(ctx, spx, spy, segDec.len, baseY, padT);
                ctx.lineTo(spx[segDec.len - 1], baseY);
                ctx.lineTo(spx[0], baseY);
                ctx.closePath();
                ctx.fillStyle = grad;
                ctx.fill();
              }

              ctx.save();
              ctx.beginPath();
              traceMonotoneCanvas(ctx, spx, spy, segDec.len, baseY, padT);
              ctx.strokeStyle = colorToRgba(color, alpha);
              ctx.lineWidth = dashed ? 1.65 : 1.8;
              ctx.lineJoin = "round";
              ctx.lineCap = "round";
              if (dashed) ctx.setLineDash([5, 3.5]);
              ctx.stroke();
              ctx.restore();
            } else {
              // Dense mode: crisp thin decimated strokes, NO area fill wash
              ctx.save();
              ctx.beginPath();
              ctx.moveTo(spx[0], spy[0]);
              for (let k = 1; k < segDec.len; k++) ctx.lineTo(spx[k], spy[k]);
              ctx.strokeStyle = colorToRgba(color, denseAlpha);
              ctx.lineWidth = dashed ? 1.15 : 1.25;
              ctx.lineJoin = "round";
              if (dashed) ctx.setLineDash([4, 3]);
              ctx.stroke();
              ctx.restore();
            }

            if (clippedFlag) {
              const clipColor = colorToRgba(color, alpha);
              for (let k = 0; k < segDec.len; k++) {
                if (segDec.val[k] > yMaxVal) drawTopClipTriangle(spx[k], clipColor);
              }
            }
          };

          for (let j = 1; j < len; j++) {
            const isTimeGap = xs[j] - xs[j - 1] > gapBreakMs;
            // Only break when >3 consecutive turns are missing TTFT (origIdx delta > 4) so brief tool turns stay smooth
            const isMissingGap = origIdx !== null && (origIdx[j] - origIdx[j - 1] > 4);
            if (isTimeGap || isMissingGap) {
              drawSeg(segStart, j - 1);
              if ((isTimeGap && !isActiveScale && !isMissingGap) || (isMissingGap && !isTimeGap)) {
                ctx.save();
                ctx.beginPath();
                ctx.setLineDash(isMissingGap ? [2, 3] : [3, 4]);
                ctx.strokeStyle = colorToRgba(color, isMissingGap ? 0.25 : 0.28);
                ctx.lineWidth = 1.1;
                ctx.moveTo(px[j - 1], yFn(ys[j - 1]));
                ctx.lineTo(px[j], yFn(ys[j]));
                ctx.stroke();
                ctx.restore();
              }
              segStart = j;
            }
          }
          drawSeg(segStart, len - 1);

          if (len <= 200) {
            const r = len <= 45 ? 3.1 : len <= 110 ? 2.4 : 1.8;
            for (let j = 0; j < len; j++) {
              drawDot(px[j], yFn(ys[j]), hollowDots ? Math.max(1.8, r - 0.3) : r);
            }
          }
        };

        if (isDual) {
          // Pass 1: Right-axis Total Duration curves underneath (dashed + hollow dots)
          for (const s of drawOrder) {
            const durColor = getDurColor(s);
            const isSolo = seriesList.length === 1;
            drawInstantCurve(s.xs, s.px, s.ys2, s.len, yForR, yMaxR, yClippedR, durColor, {
              dashed: true,
              hollowDots: true,
              areaFill: false,
              alpha: isSolo ? 0.92 : 0.62,
              denseAlpha: isSolo ? 0.8 : 0.48,
            });
          }
          // Pass 2: Left-axis TTFT curves on top (solid + filled dots; area fill ONLY when solo)
          for (const s of drawOrder) {
            drawInstantCurve(s.xs, s.px, s.ys, s.len, yFor, yMax, yClipped, s.color, {
              dashed: false,
              hollowDots: false,
              areaFill: seriesList.length === 1,
              alpha: 1,
              denseAlpha: 0.85,
            });
          }
        } else {
          for (const s of drawOrder) {
            if (isCum) {
              const decCum = decimatePixelColumns(s.px, s.ys, Math.max(300, Math.round(plotW)));
              const px = decCum.px;
              const py = new Float64Array(decCum.len);
              for (let j = 0; j < decCum.len; j++) py[j] = yFor(decCum.val[j]);
              if (decCum.len >= 2) {
                const grad = ctx.createLinearGradient(0, padT, 0, baseY);
                grad.addColorStop(0, colorToRgba(s.color, 0.22));
                grad.addColorStop(1, colorToRgba(s.color, 0.01));
                ctx.beginPath();
                traceMonotoneCanvas(ctx, px, py, decCum.len, baseY, padT);
                ctx.lineTo(px[decCum.len - 1], baseY);
                ctx.lineTo(px[0], baseY);
                ctx.closePath();
                ctx.fillStyle = grad;
                ctx.fill();

                ctx.beginPath();
                traceMonotoneCanvas(ctx, px, py, decCum.len, baseY, padT);
                ctx.strokeStyle = s.color;
                ctx.lineWidth = 2;
                ctx.lineJoin = "round";
                ctx.lineCap = "round";
                ctx.stroke();
              } else if (decCum.len === 1) {
                ctx.beginPath();
                ctx.arc(px[0], py[0], 3.5, 0, Math.PI * 2);
                ctx.fillStyle = s.color;
                ctx.fill();
              }
              if (s.len <= 90) {
                for (let j = 0; j < s.len; j++) {
                  ctx.beginPath();
                  ctx.arc(s.px[j], yFor(s.ys[j]), s.len <= 25 ? 3 : 2.1, 0, Math.PI * 2);
                  ctx.fillStyle = s.color;
                  ctx.fill();
                }
              }
            } else {
              drawInstantCurve(s.xs, s.px, s.ys, s.len, yFor, yMax, yClipped, s.color, {
                areaFill: seriesList.length === 1,
                alpha: 1,
                denseAlpha: 0.82,
              });
            }
          }
        }
      } else if (barSlots) {
        const { slots, slotCount, slotPx } = barSlots;
        const barW = Math.max(2.5, Math.min(18, slotPx * 0.72));
        const maxSlotW = Math.max(4, Math.min(20, slotPx * 0.88));
        for (let i = 0; i < slotCount; i++) {
          const slot = slots[i];
          const cx = slot.cx;
          if (!isInstant) {
            let stack = 0;
            for (let si = seriesList.length - 1; si >= 0; si--) {
              const val = slot.perSeries[si].sum;
              if (val <= 0) continue;
              const yTop = yFor(stack + val);
              const yBot = yFor(stack);
              const h = Math.max(1.5, yBot - yTop);
              const drawY = Math.max(padT, yBot - h);
              ctx.fillStyle = colorToRgba(seriesList[si].color, 0.88);
              ctx.fillRect(cx - barW / 2, drawY, barW, h);
              stack += val;
            }
          } else if (isDual) {
            const active = [];
            for (let si = 0; si < seriesList.length; si++) {
              const c = slot.perSeries[si];
              if (c.cnt > 0 || c.cnt2 > 0) {
                active.push({
                  si,
                  valL: c.cnt > 0 ? c.sum / c.cnt : NaN,
                  valR: c.cnt2 > 0 ? c.sum2 / c.cnt2 : NaN,
                });
              }
            }
            if (active.length) {
              const slotCap = Math.min(maxSlotW, slotPx * 0.94);
              const gap = active.length > 1 && slotCap / active.length >= 6 ? 1 : 0;
              const groupBudget = Math.max(1.5, (slotCap - gap * (active.length - 1)) / active.length);
              const innerGap = groupBudget >= 5 ? 1 : 0;
              const halfW = Math.max(0.75, (groupBudget - innerGap) / 2);
              const actualGroupW = halfW * 2 + innerGap;
              const totalW = active.length * actualGroupW + gap * (active.length - 1);
              const startX = cx - totalW / 2;
              active.forEach((item, ai) => {
                const s = seriesList[item.si];
                const gx = startX + ai * (actualGroupW + gap);
                if (!Number.isNaN(item.valL)) {
                  const yTop = yFor(item.valL);
                  const h = Math.max(2, baseY - yTop);
                  ctx.fillStyle = colorToRgba(s.color, 0.88);
                  ctx.fillRect(gx, baseY - h, halfW, h);
                  if (yClipped && item.valL > yMax) {
                    drawTopClipTriangle(gx + halfW / 2, s.color, true);
                  }
                }
                if (!Number.isNaN(item.valR)) {
                  const durCol = getDurColor(s);
                  const rx = gx + halfW + innerGap;
                  const yTopR = yForR(item.valR);
                  const hR = Math.max(2, baseY - yTopR);
                  ctx.fillStyle = colorToRgba(durCol, 0.34);
                  ctx.fillRect(rx, baseY - hR, halfW, hR);
                  ctx.strokeStyle = colorToRgba(durCol, 0.85);
                  ctx.lineWidth = 0.8;
                  ctx.strokeRect(rx + 0.4, baseY - hR + 0.4, Math.max(0.5, halfW - 0.8), Math.max(0.5, hR - 0.8));
                  if (yClippedR && item.valR > yMaxR) {
                    drawTopClipTriangle(rx + halfW / 2, durCol, true);
                  }
                }
              });
            }
          } else {
            const active = [];
            for (let si = 0; si < seriesList.length; si++) {
              const c = slot.perSeries[si];
              if (c.cnt > 0) active.push({ si, val: c.sum / c.cnt });
            }
            if (active.length) {
              const slotCap = Math.min(maxSlotW, slotPx * 0.94);
              const gap = active.length > 1 && slotCap / active.length >= 4 ? 1 : 0;
              const subW = Math.max(1, (slotCap - gap * (active.length - 1)) / active.length);
              const totalW = active.length * subW + gap * (active.length - 1);
              const startX = cx - totalW / 2;
              active.forEach((item, ai) => {
                const yTop = yFor(item.val);
                const h = Math.max(2, baseY - yTop);
                const x = startX + ai * (subW + gap);
                ctx.fillStyle = colorToRgba(seriesList[item.si].color, 0.88);
                ctx.fillRect(x, baseY - h, subW, h);
                if (yClipped && item.val > yMax) {
                  drawTopClipTriangle(x + subW / 2, seriesList[item.si].color, true);
                }
              });
            }
          }
        }
      } else {
        const barW = Math.max(3, Math.min(10, (plotW / Math.max(12, M)) * 0.65));
        for (const s of [...seriesList].reverse()) {
          const durCol = isDual ? getDurColor(s) : s.color;
          for (let j = 0; j < s.len; j++) {
            if (isDual) {
              const hw = Math.max(2, barW / 2);
              if (!Number.isNaN(s.ys[j])) {
                const yTop = yFor(s.ys[j]);
                const h = Math.max(2, baseY - yTop);
                ctx.fillStyle = colorToRgba(s.color, 0.86);
                ctx.fillRect(s.px[j] - hw - 0.5, baseY - h, hw, h);
                if (yClipped && s.ys[j] > yMax) {
                  drawTopClipTriangle(s.px[j] - hw / 2 - 0.5, s.color, true);
                }
              }
              if (s.ys2 && !Number.isNaN(s.ys2[j])) {
                const yTopR = yForR(s.ys2[j]);
                const hR = Math.max(2, baseY - yTopR);
                ctx.fillStyle = colorToRgba(durCol, 0.34);
                ctx.fillRect(s.px[j] + 0.5, baseY - hR, hw, hR);
                ctx.strokeStyle = colorToRgba(durCol, 0.85);
                ctx.lineWidth = 0.8;
                ctx.strokeRect(s.px[j] + 0.9, baseY - hR + 0.4, Math.max(0.5, hw - 0.8), Math.max(0.5, hR - 0.8));
                if (yClippedR && s.ys2[j] > yMaxR) {
                  drawTopClipTriangle(s.px[j] + hw / 2 + 0.5, durCol, true);
                }
              }
            } else if (!Number.isNaN(s.ys[j])) {
              ctx.fillStyle = colorToRgba(s.color, 0.86);
              const x = s.px[j] - barW / 2;
              const yTop = yFor(s.ys[j]);
              const h = Math.max(2, baseY - yTop);
              ctx.fillRect(x, baseY - h, barW, h);
              if (yClipped && s.ys[j] > yMax) {
                drawTopClipTriangle(s.px[j], s.color, true);
              }
            }
          }
        }
      }

      // 5. Average Reference Line(s) for instantaneous metrics (separate translucent stroke from full-opacity WCAG AA label text)
      const drawRefLine = (yPos, label, align, strokeColor, textColor, dash) => {
        const refY = Math.round(yPos) + 0.5;
        ctx.save();
        ctx.beginPath();
        ctx.setLineDash(dash);
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = 1.2;
        ctx.moveTo(padL, refY);
        ctx.lineTo(W - padR, refY);
        ctx.stroke();
        ctx.font = `600 10.5px ${cFont}`;
        const tw = ctx.measureText(label).width;
        const bx = align === "left" ? padL + 6 : W - padR - tw - 12;
        const by = refY - 19 >= padT + 2 ? refY - 19 : Math.min(baseY - 18, refY + 4);
        ctx.fillStyle = colorToRgba(cSurface, 0.94);
        ctx.fillRect(bx, by, tw + 10, 16);
        ctx.fillStyle = textColor;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(label, bx + 5, by + 8);
        ctx.restore();
      };

      if (isDual) {
        if (refAvg > 0 && hasVals1) {
          drawRefLine(
            yFor(refAvg),
            tr.avgRefTtft(fmtSec(refAvg, state.lang)),
            "left",
            seriesList.length === 1 ? colorToRgba(leftHeaderColor, 0.82) : colorToRgba(cMuted, 0.72),
            seriesList.length === 1 ? leftTextColor : cMuted,
            [5, 4]
          );
        }
        if (refAvgR > 0) {
          drawRefLine(
            yForR(refAvgR),
            tr.avgRefDur(fmtSec(refAvgR, state.lang)),
            "right",
            seriesList.length === 1 ? colorToRgba(rightHeaderColor, 0.85) : colorToRgba(cMuted, 0.65),
            seriesList.length === 1 ? rightTextColor : cMuted,
            [2, 3]
          );
        }
      } else if (isInstant && (refAvg > 0 || metric === "cache_hit")) {
        const refText = metric === "speed"
          ? fmtSpeed(refAvg, "decode", state.lang)
          : metric === "cache_hit"
            ? `${refAvg.toFixed(1)}%`
            : fmtSec(refAvg, state.lang);
        drawRefLine(yFor(refAvg), tr.avgRef(refText), "right", colorToRgba(cMuted, 0.68), cMuted, [5, 4]);
      }

      ctx.restore();

      // 6. O(log N) Overlay Hover Layer (rAF throttled, bar-slot & 2D nearest-point support)
      const octx = overCanvas.getContext("2d");
      octx.setTransform(dpr, 0, 0, dpr, 0, 0);
      octx.clearRect(0, 0, W, H);

      const drawHover = (clientX, clientY) => {
        if (!overCanvas.isConnected) return;
        const box = overCanvas.getBoundingClientRect();
        if (!box.width || !box.height) return;
        const mx = (clientX - box.left) * (W / box.width);
        const my = (clientY - box.top) * (H / box.height);
        if (mx < padL - 6 || mx > W - padR + 6 || my < padT - 6 || my > baseY + 6) {
          octx.clearRect(0, 0, W, H);
          if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
          return;
        }

        octx.clearRect(0, 0, W, H);

        if (barSlots) {
          const { slots, slotCount } = barSlots;
          let idx = Math.floor(((mx - padL) / plotW) * slotCount);
          if (idx < 0) idx = 0;
          if (idx >= slotCount) idx = slotCount - 1;
          const slot = slots[idx];
          const cx = slot.cx;
          octx.save();
          octx.beginPath();
          octx.setLineDash([3, 3]);
          octx.strokeStyle = cMuted;
          octx.lineWidth = 1;
          octx.moveTo(cx, padT);
          octx.lineTo(cx, baseY);
          octx.stroke();
          octx.restore();

          const rows = [];
          let sum = 0;
          let totalCnt = 0;
          seriesList.forEach((s, si) => {
            const cell = slot.perSeries[si];
            if (isDual) {
              if (!cell.cnt && !cell.cnt2) return;
              const valL = cell.cnt > 0 ? cell.sum / cell.cnt : 0;
              const valR = cell.cnt2 > 0 ? cell.sum2 / cell.cnt2 : 0;
              totalCnt += cell.reqCnt;
              rows.push({ key: s.key, color: s.color, val: valR || valL, valL, valR });
              return;
            }
            if (!cell.cnt) return;
            const val = isInstant ? cell.sum / cell.cnt : cell.sum;
            sum += val;
            totalCnt += cell.reqCnt;
            rows.push({ key: s.key, color: s.color, val });
          });
          rows.sort((a, b) => b.val - a.val);
          let title = "—";
          if (Number.isFinite(slot.tStart)) {
            if (slot.tStart === slot.tEnd) {
              title = formatFullTipTime(slot.tStart);
            } else {
              const tS = formatAxisTime(slot.tStart, rawSpanMs);
              const tE = formatAxisTime(slot.tEnd, rawSpanMs);
              title = tS === tE
                ? `${formatFullTipTime(slot.tStart)} – ${formatFullTipTime(slot.tEnd)}`
                : `${tS} – ${tE}`;
            }
          }
          const totalTag = !isInstant && rows.length > 1
            ? `<span class="tip-val num">${esc(formatChartMetricVal(metric, sum, state.lang))}</span>`
            : (totalCnt ? `<span class="tip-val num">${totalCnt} ${esc(tr.tipCalls)}</span>` : "");
          const rowsHtml = rows.length
            ? rows
                .map((r) => {
                  if (isDual) {
                    const lTxt = r.valL > 0 ? fmtSec(r.valL, state.lang) : "—";
                    const rTxt = r.valR > 0 ? fmtSec(r.valR, state.lang) : "—";
                    return `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${r.color}"></span>${esc(r.key)}</span><span class="tip-val num">${esc(`${lTxt} / ${rTxt}`)}</span></div>`;
                  }
                  return `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${r.color}"></span>${esc(r.key)}</span><span class="tip-val num">${esc(formatChartMetricVal(metric, r.val, state.lang))}</span></div>`;
                })
                .join("")
            : `<div class="tip-row"><span class="tip-name">${esc(tr.emptySlot)}</span></div>`;
          showTooltip(`<div class="tip-title"><span>${esc(title)}</span>${totalTag}</div>${rowsHtml}`, clientX, clientY);
          return;
        }

        // Per-request O(log N) binary search directly on pixel X coordinates s.px
        let best = null;
        let bestScore = Infinity;
        for (const s of seriesList) {
          const idx = nearestSortedIndex(s.px, mx);
          const px = s.px[idx];
          const py1 = !Number.isNaN(s.ys[idx]) ? yFor(s.ys[idx]) : NaN;
          const py2 = isDual && s.ys2 && !Number.isNaN(s.ys2[idx]) ? yForR(s.ys2[idx]) : NaN;
          const dxPx = Math.abs(px - mx);
          let dyPx = 0;
          if (!Number.isNaN(py1) && !Number.isNaN(py2)) dyPx = Math.min(Math.abs(py1 - my), Math.abs(py2 - my));
          else if (!Number.isNaN(py1)) dyPx = Math.abs(py1 - my);
          else if (!Number.isNaN(py2)) dyPx = Math.abs(py2 - my);
          const score = dxPx * 2.2 + dyPx * 0.45;
          if (score < bestScore) {
            bestScore = score;
            best = { s, idx, px, py1, py2 };
          }
        }
        if (!best) {
          hideTooltip();
          return;
        }

        const { s, idx, px, py1, py2 } = best;
        octx.save();
        octx.beginPath();
        octx.setLineDash([3, 3]);
        octx.strokeStyle = cMuted;
        octx.lineWidth = 1;
        octx.moveTo(Math.round(px) + 0.5, padT);
        octx.lineTo(Math.round(px) + 0.5, baseY);
        octx.stroke();

        if (isDual && !Number.isNaN(py2)) {
          const durCol = getDurColor(s);
          octx.beginPath();
          octx.arc(px, py2, 7.5, 0, Math.PI * 2);
          octx.fillStyle = colorToRgba(durCol, 0.2);
          octx.fill();
          octx.beginPath();
          octx.arc(px, py2, 4.2, 0, Math.PI * 2);
          octx.fillStyle = cSurface;
          octx.fill();
          octx.strokeStyle = durCol;
          octx.lineWidth = 2.2;
          octx.stroke();
        }
        if (!Number.isNaN(py1)) {
          octx.beginPath();
          octx.arc(px, py1, 7.5, 0, Math.PI * 2);
          octx.fillStyle = colorToRgba(s.color, 0.22);
          octx.fill();
          octx.beginPath();
          octx.arc(px, py1, 4.2, 0, Math.PI * 2);
          octx.fillStyle = s.color;
          octx.fill();
          octx.strokeStyle = cSurface;
          octx.lineWidth = 2;
          octx.stroke();
        }
        octx.restore();

        const timeStr = formatFullTipTime(s.xs[idx]);
        const ptRc = s.rcs[idx] || 1;
        let detailRows = "";
        if (isDual) {
          const tfMs = s.ys[idx];
          const durMs = s.ys2 ? s.ys2[idx] : NaN;
          const durCol = getDurColor(s);
          const tfStr = !Number.isNaN(tfMs) && tfMs > 0 ? fmtSec(tfMs, state.lang) : "—";
          const durStr = !Number.isNaN(durMs) && durMs > 0 ? fmtSec(durMs, state.lang) : "—";
          const decMs = !Number.isNaN(tfMs) && !Number.isNaN(durMs) && durMs > tfMs ? durMs - tfMs : 0;
          detailRows =
            `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${s.color}"></span>${esc(s.key)}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(tr.cols.ttft)}</span><span class="tip-val num">${esc(tfStr)}</span></div>` +
            `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${durCol};opacity:0.85"></span>${esc(tr.cols.duration)}</span><span class="tip-val num">${esc(durStr)}</span></div>` +
            (decMs > 0 ? `<div class="tip-row"><span class="tip-name">${esc(tr.tipDecode)}</span><span class="tip-val num">${esc(fmtSec(decMs, state.lang))}</span></div>` : "") +
            `<div class="tip-row"><span class="tip-name">${esc(tr.metrics.tokens)}</span><span class="tip-val num">${esc(compact(s.toks[idx]))}</span></div>`;
        } else if (isInstant) {
          const mainVal = metric === "speed"
            ? fmtSpeed(s.ys[idx], "decode", state.lang)
            : metric === "cache_hit"
              ? `${s.ys[idx].toFixed(2)}%`
              : fmtSec(s.ys[idx], state.lang);
          detailRows =
            `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${s.color}"></span>${esc(s.key)}</span><span class="tip-val num">${esc(mainVal)}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(tr.metrics.tokens)}</span><span class="tip-val num">${esc(compact(s.toks[idx]))}</span></div>`;
        } else if (metric === "requests") {
          detailRows =
            `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${s.color}"></span>${esc(s.key)}</span><span class="tip-val num">${esc(tr.tipCallIndex(Math.round(s.ys[idx])))}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(tr.metrics.tokens)}</span><span class="tip-val num">${esc(compact(s.toks[idx]))}</span></div>`;
        } else if (isCum) {
          const cumText = formatChartMetricVal(metric, s.ys[idx], state.lang);
          const incText = `+${formatChartMetricVal(metric, s.incs[idx], state.lang)}`;
          const incLbl = dec.bucketed && ptRc > 1 ? tr.tipBucketAdd : tr.tipThisCall;
          detailRows =
            `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${s.color}"></span>${esc(s.key)}</span><span class="tip-val num">${esc(cumText)}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(incLbl)}</span><span class="tip-val num">${esc(incText)}</span></div>`;
        } else {
          const modeTag = isPerCallAvg ? tr.perCallAvg : (dec.bucketed && ptRc > 1 ? tr.tipBucketTotal : tr.perCallMode);
          const singleText = formatChartMetricVal(metric, s.ys[idx], state.lang);
          detailRows =
            `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${s.color}"></span>${esc(`${s.key} (${modeTag})`)}</span><span class="tip-val num">${esc(singleText)}</span></div>`;
        }
        if (dec.bucketed && ptRc > 1) {
          detailRows += `<div class="tip-row"><span class="tip-name">${esc(tr.bucketCalls)}</span><span class="tip-val num">${ptRc}</span></div>`;
        }
        showTooltip(`<div class="tip-title"><span>${esc(timeStr)}</span></div>${detailRows}`, clientX, clientY);
      };

      let hoverPendingX = 0;
      let hoverPendingY = 0;
      const clearHover = () => {
        isChartHovered = false;
        if (hoverRafId) {
          cancelAnimationFrame(hoverRafId);
          hoverRafId = 0;
        }
        octx.clearRect(0, 0, W, H);
        if (tooltipEl) tooltipEl.style.display = "none";
        flushDeferredSilentRenderSoon();
      };
      clearChartOverlay = () => {
        isChartHovered = false;
        if (hoverRafId) {
          cancelAnimationFrame(hoverRafId);
          hoverRafId = 0;
        }
        octx.clearRect(0, 0, W, H);
      };
      const scheduleHover = (ev) => {
        isChartHovered = true;
        hoverPendingX = ev.clientX;
        hoverPendingY = ev.clientY;
        if (hoverRafId) return;
        hoverRafId = requestAnimationFrame(() => {
          hoverRafId = 0;
          drawHover(hoverPendingX, hoverPendingY);
        });
      };
      overCanvas.onpointermove = scheduleHover;
      overCanvas.onpointerdown = scheduleHover;
      overCanvas.onpointerleave = clearHover;
      overCanvas.onpointercancel = clearHover;
    }

    function observeChartStage() {
      if (chartResizeObserver) {
        chartResizeObserver.disconnect();
        chartResizeObserver = null;
      }
      if ((state.activeTab !== "overview" && state.activeTab !== "reconcile") || typeof ResizeObserver !== "function") return;
      const stage = state.activeTab === "reconcile"
        ? mount.querySelector("#reconcile-chart-stage")
        : mount.querySelector("#chart-stage");
      if (!stage) return;
      chartResizeObserver = new ResizeObserver(() => {
        if ((state.activeTab === "overview" && state.data) || (state.activeTab === "reconcile" && state.reconcileData)) {
          scheduleChartDraw();
        }
      });
      chartResizeObserver.observe(stage);
    }

    function fmtReconTime(ms, includeSec = false) {
      const d = new Date(Number(ms) || 0);
      if (Number.isNaN(d.getTime())) return "";
      const p2 = (x) => String(x).padStart(2, "0");
      const md = `${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
      const hm = `${p2(d.getHours())}:${p2(d.getMinutes())}${includeSec ? `:${p2(d.getSeconds())}` : ""}`;
      return `${md} ${hm}`;
    }

    function fmtReconMoney(v) {
      if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
      const n = Number(v);
      if (n >= 1000) return `$${n.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
      if (n >= 100) return `$${n.toFixed(1)}`;
      if (n >= 1) return `$${n.toFixed(2)}`;
      return `$${n.toFixed(3)}`;
    }

    function fmtReconUpc(v) {
      if (v === null || v === undefined || !Number.isFinite(Number(v))) return "—";
      return `$${Number(v).toFixed(4)}`;
    }

    function fmtReconDayShort(ms, includeYear = false) {
      const d = new Date(Number(ms) || 0);
      if (Number.isNaN(d.getTime())) return "";
      const p2 = (x) => String(x).padStart(2, "0");
      const md = `${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
      return includeYear ? `${String(d.getFullYear()).slice(-2)}-${md}` : md;
    }

    function fmtReconPlanName(planType, tr) {
      const p = String(planType || "").trim();
      if (!p || p === "unknown") return tr?.reconcile?.unknownPlan || "Unknown";
      return p;
    }

    function fmtReconPlanOption(pool, tr, refYear = null) {
      const name = fmtReconPlanName(pool.plan_type, tr);
      const y0 = pool.first_ts_ms ? new Date(Number(pool.first_ts_ms)).getFullYear() : null;
      const y1 = pool.last_ts_ms ? new Date(Number(pool.last_ts_ms)).getFullYear() : null;
      const showYr = Boolean(
        (y0 && y1 && y0 !== y1)
        || (refYear && ((y0 && y0 !== refYear) || (y1 && y1 !== refYear)))
      );
      const d0 = pool.first_ts_ms ? fmtReconDayShort(pool.first_ts_ms, showYr) : "";
      const d1 = pool.last_ts_ms ? fmtReconDayShort(pool.last_ts_ms, showYr) : "";
      const range = d0 && d1 ? (d0 === d1 ? d1 : `${d0}~${d1}`) : (d1 || d0);
      return range ? `${name} · ${range}` : name;
    }

    function resolveActiveReconcileSelection(recon) {
      const pools = Array.isArray(recon?.pools) ? recon.pools : [];
      const series = Array.isArray(recon?.series) ? recon.series : [];
      const credits = recon?.credits_ledger || null;
      const hasCredits = Boolean(credits && (Number(credits.total_credits_spent) > 0 || (credits.episodes || []).length > 0));

      // Group pools by limit_id (e.g. Codex / Codex Spark), preserving recency order
      const limitGroupMap = new Map();
      const limitGroups = [];
      for (const p of pools) {
        const lid = String(p.limit_id || "codex");
        let grp = limitGroupMap.get(lid);
        if (!grp) {
          const fallbackLabel = lid === "codex" ? "Codex" : (/bengalfox|spark/i.test(lid) ? "Codex Spark" : lid);
          grp = {
            limit_id: lid,
            label: String(p.limit_label || fallbackLabel),
            plans: [],
            has_unaccounted: false,
          };
          limitGroupMap.set(lid, grp);
          limitGroups.push(grp);
        }
        grp.plans.push(p);
        if (p.has_unaccounted) grp.has_unaccounted = true;
      }

      let selPool = pools.find((p) => p.key === state.reconPoolKey) || pools[0] || null;
      if (selPool) state.reconPoolKey = selPool.key;
      else state.reconPoolKey = "";

      const availWindows = selPool ? [...(selPool.windows || [])] : [];
      if (hasCredits) availWindows.push("credits");

      let selWin = availWindows.includes(state.reconWindow) ? state.reconWindow : (availWindows[0] || "");
      state.reconWindow = selWin;

      const activeSeries = selWin === "credits"
        ? null
        : (series.find((s) => s.pool_key === (selPool?.key || "") && s.window === selWin) || series[0] || null);
      if (activeSeries && selWin !== "credits") {
        state.reconPoolKey = activeSeries.pool_key;
        state.reconWindow = activeSeries.window;
        selPool = pools.find((p) => p.key === activeSeries.pool_key) || selPool;
        selWin = activeSeries.window;
      }
      const selLimitGroup = selPool
        ? (limitGroupMap.get(String(selPool.limit_id || "codex")) || limitGroups[0] || null)
        : (limitGroups[0] || null);
      return { pools, limitGroups, selLimitGroup, selPool, availWindows, selWin, activeSeries, credits, hasCredits };
    }

    function computeReconRangeStats(activeSeries, credits, selWin, zoom) {
      if (selWin === "credits" && credits) {
        const pts = credits.points || [];
        if (!zoom) {
          return {
            isCredits: true,
            spent: Number(credits.total_credits_spent || 0),
            reqs: Number(credits.matched_requests || 0),
            toks: Number(credits.matched_tokens || 0),
            cost: Number(credits.matched_cost || 0),
            avgUpc: credits.avg_usd_per_credit,
            medUpc: credits.median_usd_per_credit,
            latestBal: credits.latest_balance,
            estBalUsd: credits.est_balance_usd,
            deductCnt: Number(credits.deduction_count || 0),
          };
        }
        let spent = 0, cost = 0, pricedSpent = 0, pricedCost = 0, reqs = 0, toks = 0, deductCnt = 0;
        const upcs = [];
        for (const p of pts) {
          const ts = p[0];
          if (ts < zoom.start || ts > zoom.end) continue;
          const dc = Number(p[2] || 0);
          if (dc > 0) {
            spent += dc;
            deductCnt += 1;
            const c = Number(p[3] || 0);
            cost += c;
            reqs += Number(p[5] || 0);
            toks += Number(p[6] || 0);
            if (p[4] != null && c > 0) {
              pricedSpent += dc;
              pricedCost += c;
              if (dc >= 0.05) upcs.push(Number(p[4]));
            }
          }
        }
        upcs.sort((a, b) => a - b);
        const avgUpc = pricedSpent > 1e-4 && pricedCost > 0 ? pricedCost / pricedSpent : null;
        const medUpc = upcs.length ? upcs[Math.floor(upcs.length / 2)] : avgUpc;
        const effUpc = medUpc || avgUpc;
        return {
          isCredits: true,
          spent,
          reqs,
          toks,
          cost,
          avgUpc,
          medUpc,
          latestBal: credits.latest_balance,
          estBalUsd: effUpc != null && credits.latest_balance != null ? credits.latest_balance * effUpc : null,
          deductCnt,
        };
      }

      if (!activeSeries) return null;
      if (!zoom) {
        return {
          isCredits: false,
          window: activeSeries.window,
          dropPct: Number(activeSeries.total_drop_pct || 0),
          unaccDropPct: Number(activeSeries.unaccounted_drop_pct || 0),
          reqs: Number(activeSeries.reconciled_requests || 0),
          toks: Number(activeSeries.reconciled_tokens || 0),
          cost: Number(activeSeries.reconciled_cost || 0),
          fastRatio: Number(activeSeries.fast_cost_ratio || 0),
          avgCpp: activeSeries.avg_cost_per_pct,
          estFull: activeSeries.est_full_window_cost,
          medFull: activeSeries.median_est_full_window_cost,
          p25Full: activeSeries.p25_est_full_window_cost,
          p75Full: activeSeries.p75_est_full_window_cost,
          avgTpp: activeSeries.avg_tokens_per_pct,
          winCount: Number(activeSeries.window_count || 0),
          resetCount: Number(activeSeries.reset_count || 0),
        };
      }
      const pts = activeSeries.points || [];
      let dropPct = 0, matchedDrop = 0, pricedDrop = 0, unaccDrop = 0;
      let reqs = 0, toks = 0, cost = 0, pricedCost = 0, fastCost = 0, resetCount = 0;
      const winIds = new Set();
      for (const p of pts) {
        const ts = p[0];
        if (ts < zoom.start || ts > zoom.end) continue;
        winIds.add(p[7]);
        if (p[11]) resetCount += 1;
        const dp = Number(p[2] || 0);
        if (dp <= 0) continue;
        const r = Number(p[4] || 0);
        const c = Number(p[3] || 0);
        const pr = Number(p[6] || 0);
        dropPct += dp;
        if (r > 0) {
          matchedDrop += dp;
          reqs += r;
          toks += Number(p[5] || 0);
          cost += c;
          fastCost += Number(p[12] || 0);
          if (pr === r && c > 0) {
            pricedDrop += dp;
            pricedCost += c;
          }
        } else {
          unaccDrop += dp;
        }
      }
      // Compute episode median/IQR inside zoomed window
      const eps = (activeSeries.episodes || []).filter(
        (e) => e.kind === "drop" && e.status === "matched" && e.cost_per_pct != null && e.t1 >= zoom.start && e.t0 <= zoom.end && e.drop_pct >= 2
      );
      const cpps = eps.map((e) => Number(e.cost_per_pct)).sort((a, b) => a - b);
      const medCpp = cpps.length ? cpps[Math.floor(cpps.length / 2)] : null;
      const p25Cpp = cpps.length >= 2 ? cpps[Math.floor(cpps.length * 0.25)] : null;
      const p75Cpp = cpps.length >= 2 ? cpps[Math.floor(cpps.length * 0.75)] : null;
      const avgCpp = pricedDrop > 0 && pricedCost > 0 ? pricedCost / pricedDrop : null;
      return {
        isCredits: false,
        window: activeSeries.window,
        dropPct,
        unaccDropPct: unaccDrop,
        reqs,
        toks,
        cost,
        fastRatio: cost > 0 ? fastCost / cost : 0,
        avgCpp,
        estFull: avgCpp != null ? avgCpp * 100 : null,
        medFull: medCpp != null ? medCpp * 100 : null,
        p25Full: p25Cpp != null ? p25Cpp * 100 : null,
        p75Full: p75Cpp != null ? p75Cpp * 100 : null,
        avgTpp: matchedDrop > 0 && toks > 0 ? Math.round(toks / matchedDrop) : null,
        winCount: winIds.size,
        resetCount,
      };
    }

    function renderReconKpiStripInner(stats, tr) {
      const r = tr.reconcile;
      if (!stats) return "";
      if (stats.isCredits) {
        const rateStr = stats.avgUpc != null ? fmtReconUpc(stats.avgUpc) : "—";
        const medStr = stats.medUpc != null ? fmtReconUpc(stats.medUpc) : "";
        return `
          <div class="recon-kpi">
            <span class="recon-kpi-label">${esc(r.kpiCredRate)}</span>
            <strong class="recon-kpi-val num money">${esc(rateStr)}</strong>
            <span class="recon-kpi-sub">${esc(r.kpiCredRateSub(medStr))}</span>
          </div>
          <div class="recon-kpi">
            <span class="recon-kpi-label">${esc(r.kpiCredSpent)}</span>
            <strong class="recon-kpi-val num">-${stats.spent.toFixed(2)}</strong>
            <span class="recon-kpi-sub">${esc(r.kpiCredSpentSub(stats.deductCnt))}</span>
          </div>
          <div class="recon-kpi">
            <span class="recon-kpi-label">${esc(r.kpiUsage)}</span>
            <strong class="recon-kpi-val num">${esc(money(stats.cost))}</strong>
            <span class="recon-kpi-sub">${esc(r.kpiUsageSub(stats.reqs, compact(stats.toks)))}</span>
          </div>
          <div class="recon-kpi">
            <span class="recon-kpi-label">${esc(r.kpiCredBal)}</span>
            <strong class="recon-kpi-val num">${stats.latestBal != null ? stats.latestBal.toFixed(2) : "—"}</strong>
            <span class="recon-kpi-sub">${esc(r.kpiCredBalSub(stats.estBalUsd != null ? fmtReconMoney(stats.estBalUsd) : ""))}</span>
          </div>`;
      }
      const fastPct = Math.round((stats.fastRatio || 0) * 100);
      return `
        <div class="recon-kpi">
          <span class="recon-kpi-label">${esc(r.kpiImpliedFull(stats.window))}</span>
          <strong class="recon-kpi-val num money">${esc(fmtReconMoney(stats.estFull))}</strong>
          <span class="recon-kpi-sub">${esc(r.kpiImpliedSub(stats.medFull != null ? fmtReconMoney(stats.medFull) : "", stats.p25Full != null ? fmtReconMoney(stats.p25Full) : "", stats.p75Full != null ? fmtReconMoney(stats.p75Full) : ""))}</span>
        </div>
        <div class="recon-kpi">
          <span class="recon-kpi-label">${esc(r.kpiPerPct)}</span>
          <strong class="recon-kpi-val num">${stats.avgCpp != null ? esc(money(stats.avgCpp)) : "—"}</strong>
          <span class="recon-kpi-sub">${esc(r.kpiPerPctSub(stats.avgTpp ? compact(stats.avgTpp) : "", fastPct))}</span>
        </div>
        <div class="recon-kpi">
          <span class="recon-kpi-label">${esc(r.kpiDrop)}</span>
          <strong class="recon-kpi-val num${stats.unaccDropPct >= 2 ? " warn" : ""}">-${Math.round(stats.dropPct)}%</strong>
          <span class="recon-kpi-sub">${esc(r.kpiDropSub(stats.winCount, stats.resetCount, Math.round(stats.unaccDropPct)))}</span>
        </div>
        <div class="recon-kpi">
          <span class="recon-kpi-label">${esc(r.kpiUsage)}</span>
          <strong class="recon-kpi-val num">${esc(money(stats.cost))}</strong>
          <span class="recon-kpi-sub">${esc(r.kpiUsageSub(stats.reqs, compact(stats.toks)))}</span>
        </div>`;
    }

    function renderReconcile() {
      const tr = t();
      const r = tr.reconcile;
      const recon = state.reconcileData;
      if (state.reconcileError && !recon) {
        return `<section class="reconcile-page"><div class="error-banner" role="alert"><span>${esc(state.reconcileError)}</span><button class="more-btn" data-action="refresh" data-refresh-scope="reconcile" type="button">${esc(tr.retry)}</button></div></section>`;
      }
      if (!recon) {
        return `<section class="reconcile-page" role="status" aria-live="polite"><div class="card recon-top-card"><div class="recon-empty"><div class="recon-empty-title">${esc(r.loading)}</div></div></div><div class="skel" style="height:360px"></div></section>`;
      }

      const isUpdatingRange = Boolean(state.reconcileLoading && state.reconcileKey !== currentReconcileReqKey());
      const ts = recon.timeline_status || {};
      const isIndexing = Boolean(ts.indexing && Number(ts.pending_files || 0) > 0);
      const pillHtml = isUpdatingRange
        ? `<span class="recon-pill loading">${esc(r.badgeUpdating)}</span>`
        : isIndexing
          ? `<span class="recon-pill warn">${esc(r.badgeIndexing(ts.indexed_files || 0, ts.total_files || 0))}</span>`
          : `<span class="recon-pill">${esc(r.badgeReadonly)}</span>`;

      const { pools, limitGroups, selLimitGroup, selPool, availWindows, selWin, activeSeries, credits, hasCredits } = resolveActiveReconcileSelection(recon);
      const isCredits = selWin === "credits";

      const limitBtns = limitGroups.map((g) => {
        const active = !isCredits && selLimitGroup && g.limit_id === selLimitGroup.limit_id;
        const primaryPlan = (active && selPool) ? selPool : g.plans[0];
        const dot = primaryPlan?.has_unaccounted ? `<span class="recon-unacc-dot" aria-hidden="true"></span>` : "";
        return `<button class="seg-btn${active ? " active" : ""}" data-recon-limit="${esc(g.limit_id)}" aria-pressed="${active ? "true" : "false"}" type="button">${esc(g.label)}${dot}</button>`;
      }).join("");

      let planControlHtml = "";
      if (selLimitGroup && selLimitGroup.plans.length === 1) {
        const onlyPlan = selLimitGroup.plans[0];
        if (onlyPlan.plan_type && onlyPlan.plan_type !== "unknown") {
          planControlHtml = `<span class="recon-plan-badge">${esc(fmtReconPlanName(onlyPlan.plan_type, tr))}</span>`;
        }
      } else if (selLimitGroup && selLimitGroup.plans.length > 1) {
        const refTs = Number(selLimitGroup.plans[0]?.last_ts_ms || selLimitGroup.plans[0]?.first_ts_ms || 0);
        const refYear = refTs > 0 ? new Date(refTs).getFullYear() : new Date().getFullYear();
        const opts = selLimitGroup.plans.map((p) => {
          const selected = selPool && p.key === selPool.key ? " selected" : "";
          const label = fmtReconPlanOption(p, tr, refYear);
          return `<option value="${esc(p.key)}"${selected}>${esc(label)}</option>`;
        }).join("");
        planControlHtml = `<div class="recon-plan-wrap"><select class="recon-plan-select" data-recon-plan aria-label="${esc(r.planAria)}">${opts}</select></div>`;
      }

      const winBtns = availWindows.map((w) => {
        const active = w === selWin;
        return `<button class="seg-btn${active ? " active" : ""}" data-recon-win="${esc(w)}" aria-pressed="${active ? "true" : "false"}" type="button">${esc(r.winLabel(w))}</button>`;
      }).join("");

      const activePts = isCredits ? (credits?.points || []) : (activeSeries?.points || []);
      if (state.reconZoom && activePts.length >= 2) {
        const fs0 = activePts[0][0];
        const fe0 = activePts[activePts.length - 1][0];
        const d0 = Math.max(fs0, state.reconZoom.start);
        const d1 = Math.min(fe0, state.reconZoom.end);
        if (d1 <= d0 + 1000) {
          state.reconZoom = null;
        }
      } else if (state.reconZoom && activePts.length < 2) {
        state.reconZoom = null;
      }

      const stats = computeReconRangeStats(activeSeries, credits, selWin, state.reconZoom);
      const kpiHtml = stats ? `<div class="recon-kpi-grid" id="recon-kpi-strip">${renderReconKpiStripInner(stats, tr)}</div>` : "";

      const topCard = `
        <div class="card recon-top-card">
          <div class="recon-top-main">
            <div class="recon-title-row">
              <span class="recon-title">${esc(r.title)}</span>
              ${pillHtml}
            </div>
            <div class="recon-selectors">
              ${limitGroups.length > 1 ? `<div class="seg" role="group" aria-label="${esc(r.limitAria)}">${limitBtns}</div>` : ""}
              ${planControlHtml}
              ${availWindows.length ? `<div class="seg" role="group" aria-label="${esc(r.winAria)}">${winBtns}</div>` : ""}
              <button class="icon-btn${state.reconcileLoading ? " spinning" : ""}" id="toolbar-refresh-btn" data-action="refresh" data-refresh-scope="reconcile" type="button">${ICONS.refresh}<span>${esc(tr.refresh)}</span></button>
            </div>
          </div>
          ${kpiHtml}
        </div>`;

      const reconErrHtml = state.reconcileError
        ? `<div class="error-banner" role="alert"><span>${esc(state.reconcileError)}</span><button class="more-btn" data-action="refresh" data-refresh-scope="reconcile" type="button">${esc(tr.retry)}</button></div>`
        : "";

      if (!recon.has_data || (!activeSeries && !isCredits)) {
        return `<section class="reconcile-page${isUpdatingRange ? " recon-page-updating" : ""}">${reconErrHtml}${topCard}<div class="card"><div class="recon-empty"><div class="recon-empty-title">${esc(r.emptyTitle)}</div><div>${esc(r.emptyDesc)}</div></div></div></section>`;
      }

      const episodes = isCredits ? (credits?.episodes || []) : (activeSeries?.episodes || []);
      const zoom = state.reconZoom;
      const visibleEps = zoom
        ? episodes.filter((e) => (e.t1 || 0) >= zoom.start && (e.t0 || 0) <= zoom.end)
        : episodes;
      const pts = isCredits ? (credits?.points || []) : (activeSeries?.points || []);
      const hasDrops = isCredits ? (Number(credits?.total_credits_spent || 0) > 0) : (Number(activeSeries?.total_drop_pct || 0) > 0 || episodes.length > 0);

      let mainBody = "";
      if (!hasDrops && pts.length <= 2) {
        mainBody = `<div class="card"><div class="recon-empty"><div class="recon-empty-title">${esc(r.emptyNoDropTitle)}</div><div>${esc(r.emptyNoDropDesc)}</div></div></div>`;
      } else {
        const subTab = state.reconSubTab === "table" ? "table" : "chart";
        const zoomPillHidden = zoom ? "" : " hidden";
        const zoomTxt = zoom ? r.zoomSelected(fmtReconTime(zoom.start), fmtReconTime(zoom.end)) : "";
        const chartTitle = isCredits ? r.chartTitleCredits : r.chartTitleQuota(selWin);
        const legendHtml = isCredits
          ? `<div class="recon-chart-legend">
               <span class="recon-leg-item"><span class="recon-leg-line"></span>${esc(r.legCredBal)}</span>
               <span class="recon-leg-item"><span class="recon-leg-line implied"></span>${esc(r.legCredRate)}</span>
             </div>`
          : `<div class="recon-chart-legend">
               <span class="recon-leg-item"><span class="recon-leg-line"></span>${esc(r.legOfficial)}</span>
               <span class="recon-leg-item"><span class="recon-leg-line est"></span>${esc(r.legEstRem)}</span>
               <span class="recon-leg-item"><span class="recon-leg-line implied"></span>${esc(r.legImplied(selWin))}</span>
               ${(activeSeries?.unaccounted_episodes || 0) > 0 ? `<span class="recon-leg-item"><span class="recon-leg-bar unacc"></span>${esc(r.legUnacc)}</span>` : ""}
             </div>`;

        const chartCard = `
          <div class="card recon-chart-card">
            <div class="recon-card-head">
              <div class="recon-head-left">
                <span class="recon-card-title">${esc(chartTitle)}</span>
                <span class="recon-zoom-pill" id="recon-zoom-pill"${zoomPillHidden}>
                  <span id="recon-zoom-text">${esc(zoomTxt)}</span>
                  <button class="recon-zoom-reset" type="button" data-action="recon-zoom-reset">${esc(r.zoomReset)}</button>
                </span>
              </div>
              ${legendHtml}
            </div>
            <div class="recon-chart-stage" id="reconcile-chart-stage"></div>
            <div class="recon-brush-stage" id="reconcile-brush-stage" title="${esc(r.brushHint)}"></div>
          </div>`;

        let tableRowsHtml = "";
        visibleEps.forEach((ep, idx) => {
          const epKey = `${selWin}:${ep.t0}:${ep.t1}:${idx}`;
          const expanded = state.reconExpandedEp === epKey;
          const timeSpan = ep.t0 && ep.t0 !== ep.t1 ? `${fmtReconTime(ep.t0)} → ${fmtReconTime(ep.t1)}` : fmtReconTime(ep.t1 || ep.t0);
          if (isCredits) {
            const isTop = ep.kind === "topup";
            const deltaHtml = isTop
              ? `<span class="recon-delta-reset">+${Math.abs(ep.delta_credits).toFixed(2)}</span>`
              : `<span class="recon-delta-drop">${ep.from_balance.toFixed(2)} → ${ep.to_balance.toFixed(2)} <strong>(-${ep.delta_credits.toFixed(3)})</strong></span>`;
            const stCls = isTop ? "" : (ep.status === "unaccounted" ? " warn" : "");
            const stTxt = isTop ? r.statusTopup : (ep.status === "unaccounted" ? r.statusUnacc : r.statusMatched);
            tableRowsHtml += `
              <tr class="recon-row${isTop ? " is-reset" : (ep.status === "unaccounted" ? " is-unacc" : "")}" data-recon-ep="${esc(epKey)}" tabindex="0" role="button" aria-expanded="${expanded ? "true" : "false"}">
                <td class="left num">${esc(timeSpan)}</td>
                <td class="left num">${deltaHtml}</td>
                <td class="left num">${ep.requests ? `${ep.requests} · ${compact(ep.tokens)}` : "—"}</td>
                <td class="right num">${ep.cost > 0 ? esc(money(ep.cost)) : "—"}</td>
                <td class="right num">${ep.usd_per_credit != null ? esc(fmtReconUpc(ep.usd_per_credit)) : "—"}</td>
                <td class="left"><span class="recon-status-pill${stCls}">${esc(stTxt)}</span></td>
              </tr>`;
          } else {
            const isRst = ep.kind === "reset";
            const isUn = ep.status === "unaccounted";
            const deltaHtml = isRst
              ? `<span class="recon-delta-reset">${esc(r.resetDesc(ep.from_rem, ep.to_rem))}</span>`
              : `<span class="recon-delta-drop">${ep.from_rem}% → ${ep.to_rem}% <strong>(-${ep.drop_pct}%)</strong></span>`;
            const fastNote = ep.fast_ratio >= 0.05 ? ` · Fast ${Math.round(ep.fast_ratio * 100)}%` : "";
            const usageTxt = ep.requests ? `${ep.requests} · ${compact(ep.tokens)}${fastNote}` : "—";
            const impTxt = ep.cost_per_pct != null ? `${money(ep.cost_per_pct)} / ${fmtReconMoney(ep.implied_full)}` : "—";
            let stCls = "";
            let stTxt = r.statusMatched;
            if (isRst) { stTxt = r.statusReset; }
            else if (isUn) { stCls = " warn"; stTxt = r.statusUnacc; }
            else if (ep.status === "minor_unaccounted") { stCls = " muted"; stTxt = r.statusMinorUnacc; }
            else if (ep.status === "partial_priced") { stCls = " muted"; stTxt = r.statusPartial; }
            tableRowsHtml += `
              <tr class="recon-row${isRst ? " is-reset" : (isUn ? " is-unacc" : "")}" data-recon-ep="${esc(epKey)}" tabindex="0" role="button" aria-expanded="${expanded ? "true" : "false"}">
                <td class="left num">${esc(timeSpan)}</td>
                <td class="left num">${deltaHtml}</td>
                <td class="left num">${esc(usageTxt)}</td>
                <td class="right num">${ep.cost > 0 ? esc(money(ep.cost)) : "—"}</td>
                <td class="right num">${esc(impTxt)}</td>
                <td class="left"><span class="recon-status-pill${stCls}">${esc(stTxt)}</span></td>
              </tr>`;
          }
          if (expanded) {
            const modChips = (ep.models || []).map((m) => `<span class="recon-mini-chip"><span>${esc(m.model)}</span><strong class="num">${m.requests} · ${esc(money(m.cost))}</strong></span>`).join("") || `<span class="recon-card-meta">—</span>`;
            const sChips = (ep.sources || []).map((s) => `<span class="recon-mini-chip"><span>${esc(s.id === "primary" ? tr.primarySource : s.label)}</span><strong class="num">${s.requests} · ${esc(money(s.cost))}</strong></span>`).join("") || `<span class="recon-card-meta">—</span>`;
            const subs = Array.isArray(ep.sub_intervals) && ep.sub_intervals.length > 1
              ? `<div style="grid-column:1/-1">
                   <div class="recon-detail-title">${esc(r.detailSteps(ep.sub_intervals.length))}</div>
                   <table class="recon-sub-table">
                     <thead><tr><th>${esc(r.detailSubTime)}</th><th>${esc(r.detailSubDelta)}</th><th>${esc(r.detailSubUsage)}</th><th class="right">${esc(r.detailSubCost)}</th></tr></thead>
                     <tbody>${ep.sub_intervals.map((sub) => `<tr><td class="num">${esc(fmtReconTime(sub[0], true))} → ${esc(fmtReconTime(sub[1], true))}</td><td class="num">${sub[2]}% → ${sub[3]}% (-${sub[4]}%)</td><td class="num">${sub[5]} · ${compact(sub[6])}</td><td class="right num">${esc(money(sub[7]))}</td></tr>`).join("")}</tbody>
                   </table>
                 </div>`
              : "";
            tableRowsHtml += `
              <tr class="detail-row"><td colspan="6">
                <div class="recon-detail-grid">
                  <div><div class="recon-detail-title">${esc(r.detailModels)}</div><div class="recon-chip-row">${modChips}</div></div>
                  <div><div class="recon-detail-title">${esc(r.detailSources)}</div><div class="recon-chip-row">${sChips}</div></div>
                  ${subs}
                </div>
              </td></tr>`;
          }
        });

        const tableCard = `
          <div class="card recon-table-card">
            <div class="recon-card-head">
              <div class="recon-head-left">
                <span class="recon-card-title">${esc(isCredits ? r.tableTitleCred : r.tableTitle)}</span>
                <span class="recon-zoom-pill" id="recon-zoom-pill"${zoomPillHidden}>
                  <span id="recon-zoom-text">${esc(zoomTxt)}</span>
                  <button class="recon-zoom-reset" type="button" data-action="recon-zoom-reset">${esc(r.zoomReset)}</button>
                </span>
              </div>
              <span class="recon-card-meta num">${esc(r.tableMeta(isCredits ? pts.length : (activeSeries?.snapshot_count || pts.length), visibleEps.length))}</span>
            </div>
            <div class="table-scroll">
              <table class="req-table recon-table">
                <thead>
                  <tr>
                    <th class="left">${esc(r.colTime)}</th>
                    <th class="left">${esc(isCredits ? r.colCredDelta : r.colDelta)}</th>
                    <th class="left">${esc(r.colUsage)}</th>
                    <th class="right">${esc(r.colCost)}</th>
                    <th class="right">${esc(isCredits ? r.colCredUpc : r.colImplied)}</th>
                    <th class="left">${esc(r.colStatus)}</th>
                  </tr>
                </thead>
                <tbody>${tableRowsHtml || `<tr><td colspan="6" class="recon-empty">${esc(r.emptyNoDropTitle)}</td></tr>`}</tbody>
              </table>
            </div>
          </div>`;

        mainBody = `
          <div class="recon-subnav-row">
            <div class="recon-subnav" role="tablist" aria-label="${esc(r.title)}">
              <button class="recon-subtab${subTab === "chart" ? " active" : ""}" type="button" role="tab" aria-selected="${subTab === "chart"}" tabindex="${subTab === "chart" ? "0" : "-1"}" data-recon-subtab="chart">${esc(r.subTabChart)}</button>
              <button class="recon-subtab${subTab === "table" ? " active" : ""}" type="button" role="tab" aria-selected="${subTab === "table"}" tabindex="${subTab === "table" ? "0" : "-1"}" data-recon-subtab="table">${esc(r.subTabTable)}<span class="recon-subtab-cnt num">${visibleEps.length}</span></button>
            </div>
            ${subTab === "chart" ? `
              <div class="recon-subnav-right">
                <div class="seg" role="group" aria-label="${esc(tr.settings.xScaleLabel)}">
                  <button class="seg-btn${state.xScale === "active" ? " active" : ""}" data-recon-scale="active" aria-pressed="${state.xScale === "active" ? "true" : "false"}" type="button">${esc(tr.scaleActive)}</button>
                  <button class="seg-btn${state.xScale === "linear" ? " active" : ""}" data-recon-scale="linear" aria-pressed="${state.xScale === "linear" ? "true" : "false"}" type="button">${esc(tr.scaleLinear)}</button>
                </div>
                <span class="recon-subnav-note">${esc(r.subnavNote)}</span>
              </div>` : ""}
          </div>
          ${subTab === "table" ? tableCard : chartCard}`;
      }

      return `<section class="reconcile-page${isUpdatingRange ? " recon-page-updating" : ""}">${reconErrHtml}${topCard}${mainBody}</section>`;
    }

    function drawReconcileChart() {
      reconBrushDragging = false;
      const recon = state.reconcileData;
      const stage = mount.querySelector("#reconcile-chart-stage");
      const brushStage = mount.querySelector("#reconcile-brush-stage");
      if (!recon || !stage) return;
      const { selWin, activeSeries, credits } = resolveActiveReconcileSelection(recon);
      const isCredits = selWin === "credits";
      const pts = isCredits ? (credits?.points || []) : (activeSeries?.points || []);
      if (pts.length < 2) {
        stage.innerHTML = "";
        if (brushStage) { brushStage.innerHTML = ""; brushStage.hidden = true; }
        return;
      }

      const tr = t();
      const r = tr.reconcile;
      const dark = isDark();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const W = Math.max(320, Math.floor(stage.clientWidth || 720));
      const H = Math.max(260, Math.floor(stage.clientHeight || 316));

      stage.innerHTML = `<canvas class="recon-canvas" width="${Math.round(W * dpr)}" height="${Math.round(H * dpr)}" style="width:${W}px;height:${H}px"></canvas><canvas class="recon-overlay" id="recon-over" width="${Math.round(W * dpr)}" height="${Math.round(H * dpr)}" style="width:${W}px;height:${H}px"></canvas>`;
      const mainCanvas = stage.querySelector(".recon-canvas");
      const overCanvas = stage.querySelector(".recon-overlay");
      if (!mainCanvas || !overCanvas) return;
      const ctx = mainCanvas.getContext("2d");
      const octx = overCanvas.getContext("2d");
      if (!ctx || !octx) return;
      ctx.scale(dpr, dpr);
      octx.scale(dpr, dpr);

      const fullStart = pts[0][0];
      const fullEnd = pts[pts.length - 1][0];
      const fullSpan = Math.max(1000, fullEnd - fullStart);
      const padL = 56, padR = 16;
      const plotW = Math.max(80, W - padL - padR);
      const topY0 = 20, topY1 = Math.floor(H * 0.45);
      const botY0 = topY1 + 34, botY1 = H - 26;

      // Setup bottom curtain brush canvas
      let bctx = null;
      const BH = 40;
      if (brushStage && fullSpan > 60_000) {
        brushStage.hidden = false;
        brushStage.innerHTML = `<canvas class="recon-brush-canvas" width="${Math.round(W * dpr)}" height="${Math.round(BH * dpr)}" style="width:${W}px;height:${BH}px"></canvas>`;
        const bCan = brushStage.querySelector(".recon-brush-canvas");
        bctx = bCan ? bCan.getContext("2d") : null;
        if (bctx) bctx.scale(dpr, dpr);
      } else if (brushStage) {
        brushStage.innerHTML = "";
        brushStage.hidden = true;
      }

      const colSurface = dark ? "#141922" : "#ffffff";
      const colGrid = dark ? "rgba(148,163,184,0.14)" : "rgba(100,116,139,0.15)";
      const colAxis = dark ? "#94a3b8" : "#64748b";
      const colPrimary = dark ? "#34d399" : "#059669";
      const colEst = dark ? "#818cf8" : "#4f46e5";
      const colImplied = dark ? "#fbbf24" : "#d97706";
      const colUnaccBg = dark ? "rgba(251,191,36,0.16)" : "rgba(245,158,11,0.14)";
      const colUnaccBorder = dark ? "#fbbf24" : "#d97706";
      const colBreakBg = dark ? "rgba(148,163,184,0.11)" : "rgba(100,116,139,0.09)";
      const colBreakLine = dark ? "rgba(148,163,184,0.28)" : "rgba(100,116,139,0.26)";
      const isActiveScale = state.xScale !== "linear";

      // Overflow-safe piecewise-linear active-time X scale that folds long unchanged/idle gaps
      // while remaining strictly monotonic and invertible (xOf <-> tsOf) for both chart & curtain brush.
      const buildReconXScale = (pointList, dStart, dEnd, leftX, widthPx, compress) => {
        const dSpan = Math.max(1000, dEnd - dStart);
        if (!compress || widthPx <= 20) {
          return {
            breaks: [],
            xOf: (ts) => leftX + ((ts - dStart) / dSpan) * widthPx,
            tsOf: (x) => Math.round(dStart + Math.max(0, Math.min(1, (x - leftX) / widthPx)) * dSpan),
          };
        }
        const knots = [dStart];
        for (let i = 0; i < pointList.length; i++) {
          const tVal = Number(pointList[i][0] || 0);
          if (tVal > dStart && tVal < dEnd && tVal > knots[knots.length - 1]) {
            knots.push(tVal);
          }
        }
        if (dEnd > knots[knots.length - 1]) knots.push(dEnd);
        const K = knots.length;
        if (K < 3) {
          return {
            breaks: [],
            xOf: (ts) => leftX + ((ts - dStart) / dSpan) * widthPx,
            tsOf: (x) => Math.round(dStart + Math.max(0, Math.min(1, (x - leftX) / widthPx)) * dSpan),
          };
        }
        // Adaptive idle threshold so multi-week charts fold multi-hour/day flat plateaus while 1h/today fold >10m-30m gaps
        const idleThresholdMs = dSpan >= 7 * 86400e3
          ? 6 * 3600e3
          : dSpan >= 24 * 3600e3
            ? 2 * 3600e3
            : dSpan >= 4 * 3600e3
              ? 30 * 60e3
              : 10 * 60e3;

        let breakCount = 0;
        let activeWeightSum = 0;
        for (let i = 1; i < K; i++) {
          const dt = knots[i] - knots[i - 1];
          if (dt > idleThresholdMs) breakCount++;
          else activeWeightSum += 0.55 + 0.45 * Math.sqrt(dt / idleThresholdMs);
        }
        if (breakCount === 0) {
          return {
            breaks: [],
            xOf: (ts) => leftX + ((ts - dStart) / dSpan) * widthPx,
            tsOf: (x) => Math.round(dStart + Math.max(0, Math.min(1, (x - leftX) / widthPx)) * dSpan),
          };
        }
        // Strict width conservation: breaks never exceed 24% of plot width and last knot always lands exactly at leftX + widthPx
        const maxTotalBreakPx = widthPx * 0.24;
        const breakPx = activeWeightSum > 0
          ? Math.min(18, maxTotalBreakPx / breakCount)
          : widthPx / breakCount;
        const activePxBudget = Math.max(0, widthPx - breakCount * breakPx);
        const weightScale = activeWeightSum > 0 ? activePxBudget / activeWeightSum : 0;

        const knotX = new Float64Array(K);
        const breaks = [];
        let curX = leftX;
        knotX[0] = curX;
        for (let i = 1; i < K; i++) {
          const dt = knots[i] - knots[i - 1];
          if (dt > idleThresholdMs) {
            const x0 = curX;
            curX += breakPx;
            breaks.push({ x0, x1: curX, dt, fromTs: knots[i - 1], toTs: knots[i] });
          } else {
            curX += (0.55 + 0.45 * Math.sqrt(dt / idleThresholdMs)) * weightScale;
          }
          knotX[i] = curX;
        }
        knotX[K - 1] = leftX + widthPx;

        const xOf = (ts) => {
          if (ts < knots[0]) {
            const segDt = Math.max(1, knots[1] - knots[0]);
            const slope = (knotX[1] - knotX[0]) / segDt;
            return Math.max(knotX[0] - widthPx * 2, knotX[0] + (ts - knots[0]) * slope);
          }
          if (ts > knots[K - 1]) {
            const segDt = Math.max(1, knots[K - 1] - knots[K - 2]);
            const slope = (knotX[K - 1] - knotX[K - 2]) / segDt;
            return Math.min(knotX[K - 1] + widthPx * 2, knotX[K - 1] + (ts - knots[K - 1]) * slope);
          }
          if (ts === knots[0]) return knotX[0];
          if (ts === knots[K - 1]) return knotX[K - 1];
          let lo = 0, hi = K - 1;
          while (lo + 1 < hi) {
            const mid = (lo + hi) >> 1;
            if (knots[mid] <= ts) lo = mid;
            else hi = mid;
          }
          const spanSeg = Math.max(1, knots[hi] - knots[lo]);
          return knotX[lo] + ((ts - knots[lo]) / spanSeg) * (knotX[hi] - knotX[lo]);
        };
        const tsOf = (x) => {
          if (x <= knotX[0]) return knots[0];
          if (x >= knotX[K - 1]) return knots[K - 1];
          let lo = 0, hi = K - 1;
          while (lo + 1 < hi) {
            const mid = (lo + hi) >> 1;
            if (knotX[mid] <= x) lo = mid;
            else hi = mid;
          }
          const dxSeg = Math.max(1e-6, knotX[hi] - knotX[lo]);
          return Math.round(knots[lo] + ((x - knotX[lo]) / dxSeg) * (knots[hi] - knots[lo]));
        };
        return { breaks, xOf, tsOf };
      };

      const fullScale = buildReconXScale(pts, fullStart, fullEnd, padL, plotW, isActiveScale);
      const xFull = fullScale.xOf;
      const tsFromBrushX = fullScale.tsOf;

      const viewState = {
        domStart: state.reconZoom ? Math.max(fullStart, state.reconZoom.start) : fullStart,
        domEnd: state.reconZoom ? Math.min(fullEnd, state.reconZoom.end) : fullEnd,
        visPts: [],
        cumUpcByTs: new Map(),
        xOf: (ts) => padL,
        yTop: () => topY1,
        yBot: () => botY1,
        selX0: padL,
        selX1: padL + plotW,
      };
      if (viewState.domEnd <= viewState.domStart + 1000) {
        viewState.domStart = fullStart;
        viewState.domEnd = fullEnd;
        if (state.reconZoom) {
          state.reconZoom = null;
          const pill = mount.querySelector("#recon-zoom-pill");
          if (pill) pill.hidden = true;
        }
      }

      const drawBrush = () => {
        if (!bctx) return;
        bctx.clearRect(0, 0, W, BH);
        const bx = padL, bw = plotW, by = 5, bh = BH - 10;
        const sx0 = Math.max(bx, Math.min(bx + bw, xFull(viewState.domStart)));
        const sx1 = Math.max(sx0 + 6, Math.min(bx + bw, xFull(viewState.domEnd)));
        viewState.selX0 = sx0;
        viewState.selX1 = sx1;

        // Track background
        bctx.fillStyle = dark ? "rgba(30,41,59,0.55)" : "rgba(241,245,249,0.85)";
        bctx.beginPath();
        bctx.roundRect ? bctx.roundRect(bx, by, bw, bh, 6) : bctx.rect(bx, by, bw, bh);
        bctx.fill();
        bctx.strokeStyle = dark ? "rgba(148,163,184,0.22)" : "rgba(148,163,184,0.35)";
        bctx.lineWidth = 1;
        bctx.stroke();

        // Mini sparkline inside brush track
        let bMin = 0, bMax = 100;
        if (isCredits) {
          const vals = pts.map((p) => Number(p[1] || 0));
          bMin = Math.min(...vals);
          bMax = Math.max(...vals);
          if (bMax <= bMin) { bMin = Math.max(0, bMin - 1); bMax = bMin + 2; }
        }
        bctx.beginPath();
        pts.forEach((p, idx) => {
          const px = xFull(p[0]);
          const py = by + bh - 3 - ((Number(p[1] || 0) - bMin) / Math.max(1e-6, bMax - bMin)) * (bh - 6);
          if (idx === 0) bctx.moveTo(px, py);
          else {
            const prevY = by + bh - 3 - ((Number(pts[idx - 1][1] || 0) - bMin) / Math.max(1e-6, bMax - bMin)) * (bh - 6);
            bctx.lineTo(px, prevY);
            bctx.lineTo(px, py);
          }
        });
        bctx.strokeStyle = colorToRgba(colPrimary, 0.72);
        bctx.lineWidth = 1.4;
        bctx.stroke();

        // Curtain masks outside [sx0, sx1]
        bctx.fillStyle = dark ? "rgba(12,15,20,0.62)" : "rgba(15,23,42,0.16)";
        if (sx0 > bx) bctx.fillRect(bx, by, sx0 - bx, bh);
        if (sx1 < bx + bw) bctx.fillRect(sx1, by, bx + bw - sx1, bh);

        // Selected window highlight + border + handles
        bctx.fillStyle = colorToRgba(colPrimary, dark ? 0.14 : 0.1);
        bctx.fillRect(sx0, by, sx1 - sx0, bh);
        bctx.strokeStyle = colPrimary;
        bctx.lineWidth = 1.6;
        bctx.strokeRect(sx0, by + 0.5, sx1 - sx0, bh - 1);

        // Left & right curtain grip handles
        for (const hx of [sx0, sx1]) {
          bctx.fillStyle = colPrimary;
          bctx.beginPath();
          if (bctx.roundRect) bctx.roundRect(hx - 4, by + 4, 8, bh - 8, 3);
          else bctx.rect(hx - 4, by + 4, 8, bh - 8);
          bctx.fill();
          bctx.strokeStyle = colSurface;
          bctx.lineWidth = 1.2;
          bctx.beginPath();
          bctx.moveTo(hx - 1.2, by + 9);
          bctx.lineTo(hx - 1.2, by + bh - 9);
          bctx.moveTo(hx + 1.2, by + 9);
          bctx.lineTo(hx + 1.2, by + bh - 9);
          bctx.stroke();
        }
      };

      const renderMain = () => {
        ctx.clearRect(0, 0, W, H);
        octx.clearRect(0, 0, W, H);
        const domStart = viewState.domStart;
        const domEnd = viewState.domEnd;

        // Visible slice including 1 anchor point before domStart for clean step entry
        let startIdx = 0;
        for (let i = 0; i < pts.length; i++) {
          if (pts[i][0] <= domStart) startIdx = i;
          else break;
        }
        const vis = [];
        for (let i = startIdx; i < pts.length; i++) {
          vis.push(pts[i]);
          if (pts[i][0] > domEnd) break;
        }
        viewState.visPts = vis;
        if (!vis.length) return;

        const mainScale = buildReconXScale(vis, domStart, domEnd, padL, plotW, isActiveScale);
        const xOf = mainScale.xOf;
        const breaks = mainScale.breaks;
        viewState.xOf = xOf;

        // Draw folded idle-gap vertical bands across both panels when active compression is enabled
        if (breaks.length) {
          ctx.save();
          for (const br of breaks) {
            const bw = Math.max(2, br.x1 - br.x0);
            ctx.fillStyle = colBreakBg;
            ctx.fillRect(br.x0, topY0, bw, topY1 - topY0);
            ctx.fillRect(br.x0, botY0, bw, botY1 - botY0);
            ctx.strokeStyle = colBreakLine;
            ctx.lineWidth = 1;
            ctx.setLineDash([2, 3]);
            ctx.beginPath();
            ctx.moveTo(br.x0, topY0);
            ctx.lineTo(br.x0, topY1);
            ctx.moveTo(br.x1, topY0);
            ctx.lineTo(br.x1, topY1);
            ctx.moveTo(br.x0, botY0);
            ctx.lineTo(br.x0, botY1);
            ctx.moveTo(br.x1, botY0);
            ctx.lineTo(br.x1, botY1);
            ctx.stroke();
          }
          ctx.restore();
        }

        // Panel headers
        ctx.font = "600 10.5px -apple-system, BlinkMacSystemFont, sans-serif";
        ctx.fillStyle = colAxis;
        ctx.textAlign = "left";
        ctx.fillText(isCredits ? r.panelTopCred : r.panelTopQuota, padL, topY0 - 6);
        ctx.fillText(isCredits ? r.panelBotCred : r.panelBotQuota(selWin), padL, botY0 - 8);

        // --- TOP PANEL ---
        let topMin = 0, topMax = 100;
        if (isCredits) {
          const inRangeVis = vis.filter((p) => p[0] >= domStart && p[0] <= domEnd);
          const scaleSrc = inRangeVis.length ? inRangeVis : vis;
          const bVals = scaleSrc.map((p) => Number(p[1] || 0));
          const bLo = Math.min(...bVals), bHi = Math.max(...bVals);
          const pad = Math.max(0.5, (bHi - bLo) * 0.14);
          topMin = Math.max(0, bLo - pad);
          topMax = bHi + pad;
        }
        const yTop = (val) => topY1 - ((val - topMin) / Math.max(1e-6, topMax - topMin)) * (topY1 - topY0);
        viewState.yTop = yTop;

        // Top horizontal grid + Y ticks
        ctx.font = "10.5px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.textAlign = "right";
        for (let ti = 0; ti <= 4; ti++) {
          const frac = ti / 4;
          const v = topMin + (topMax - topMin) * frac;
          const y = topY1 - frac * (topY1 - topY0);
          ctx.strokeStyle = colGrid;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(padL + plotW, y);
          ctx.stroke();
          ctx.fillStyle = colAxis;
          ctx.fillText(isCredits ? (v >= 1000 ? v.toFixed(0) : v.toFixed(1)) : `${Math.round(v)}%`, padL - 7, y + 3.5);
        }

        // Clip drawing to plot horizontal bounds
        ctx.save();
        ctx.beginPath();
        ctx.rect(padL, topY0 - 2, plotW, topY1 - topY0 + 4);
        ctx.clip();

        // Highlight unaccounted intervals in top panel (Quota mode)
        if (!isCredits && activeSeries) {
          for (const ep of (activeSeries.episodes || [])) {
            if (ep.status !== "unaccounted") continue;
            if (ep.t1 < domStart || ep.t0 > domEnd) continue;
            const ux0 = Math.max(padL, xOf(ep.t0));
            const ux1 = Math.min(padL + plotW, Math.max(ux0 + 3, xOf(ep.t1)));
            ctx.fillStyle = colUnaccBg;
            ctx.fillRect(ux0, topY0, ux1 - ux0, topY1 - topY0);
            ctx.strokeStyle = colUnaccBorder;
            ctx.lineWidth = 1.5;
            ctx.beginPath();
            ctx.moveTo(ux0, topY0 + 1);
            ctx.lineTo(ux1, topY0 + 1);
            ctx.stroke();
          }
        }

        // Reset / top-up vertical dividers + primary step curve
        ctx.beginPath();
        for (let i = 0; i < vis.length; i++) {
          const px = xOf(vis[i][0]);
          const py = yTop(Number(vis[i][1] || 0));
          if (i === 0) {
            ctx.moveTo(px, py);
          } else {
            const isBoundary = isCredits ? Boolean(vis[i][7]) : Boolean(vis[i][11]);
            if (isBoundary) {
              ctx.lineTo(px, yTop(Number(vis[i - 1][1] || 0)));
              ctx.lineTo(px, py);
            } else {
              ctx.lineTo(px, yTop(Number(vis[i - 1][1] || 0)));
              ctx.lineTo(px, py);
            }
          }
        }
        ctx.strokeStyle = colPrimary;
        ctx.lineWidth = 2;
        ctx.stroke();

        // Soft fill under primary curve
        const lastX = xOf(vis[vis.length - 1][0]);
        const firstX = xOf(vis[0][0]);
        ctx.lineTo(lastX, topY1);
        ctx.lineTo(firstX, topY1);
        ctx.closePath();
        const grad = ctx.createLinearGradient(0, topY0, 0, topY1);
        grad.addColorStop(0, colorToRgba(colPrimary, dark ? 0.24 : 0.16));
        grad.addColorStop(1, colorToRgba(colPrimary, 0.01));
        ctx.fillStyle = grad;
        ctx.fill();

        // Cost-implied remaining % dashed curve (Quota mode)
        const activeStats = computeReconRangeStats(activeSeries, credits, selWin, state.reconZoom);
        const effCpp = !isCredits && activeStats ? (activeStats.avgCpp || (activeStats.medFull ? activeStats.medFull / 100 : null)) : null;
        if (!isCredits && effCpp && effCpp > 0) {
          ctx.save();
          ctx.setLineDash([4, 3]);
          ctx.strokeStyle = colEst;
          ctx.lineWidth = 1.6;
          let curWinId = null;
          let winStartRem = 100;
          let winStartCost = 0;
          ctx.beginPath();
          let started = false;
          for (let i = 0; i < vis.length; i++) {
            const p = vis[i];
            const px = xOf(p[0]);
            if (curWinId !== p[7] || p[11]) {
              curWinId = p[7];
              winStartRem = Number(p[1] || 0);
              winStartCost = Number(p[8] || 0);
              if (started) {
                ctx.stroke();
                ctx.beginPath();
              }
              ctx.moveTo(px, yTop(winStartRem));
              started = true;
            } else {
              const deltaC = Math.max(0, Number(p[8] || 0) - winStartCost);
              const estRem = Math.max(0, Math.min(100, winStartRem - deltaC / effCpp));
              ctx.lineTo(px, yTop(estRem));
            }
          }
          if (started) ctx.stroke();
          ctx.restore();
        }

        // Draw reset / top-up vertical lines on top panel
        for (const p of vis) {
          const isEvt = isCredits ? Boolean(p[7]) : Boolean(p[11]);
          if (!isEvt || p[0] < domStart || p[0] > domEnd) continue;
          const rx = xOf(p[0]);
          ctx.save();
          ctx.setLineDash([3, 3]);
          ctx.strokeStyle = colorToRgba(colPrimary, 0.75);
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(rx, topY0);
          ctx.lineTo(rx, topY1);
          ctx.stroke();
          ctx.fillStyle = colPrimary;
          ctx.font = "600 9.5px -apple-system, BlinkMacSystemFont, sans-serif";
          ctx.textAlign = "left";
          ctx.fillText(isCredits ? r.topupLabel : r.resetLabel, Math.min(rx + 4, padL + plotW - 34), topY0 + 10);
          ctx.restore();
        }
        ctx.restore();

        // --- BOTTOM PANEL: Implied Full Quota ($) or Implied $/Credit ---
        const botSeriesPts = [];
        const diamondPts = [];
        viewState.cumUpcByTs = new Map();
        if (isCredits) {
          let cumC = 0, cumCr = 0;
          for (const p of vis) {
            if (p[0] < domStart || p[0] > domEnd) continue;
            if (p[2] > 0) {
              if (p[4] != null && Number(p[3] || 0) > 0) {
                cumCr += Number(p[2]);
                cumC += Number(p[3]);
                if (cumCr >= 0.2 && cumC > 0) {
                  const cumRate = cumC / cumCr;
                  botSeriesPts.push({ ts: p[0], val: cumRate, winId: 0 });
                  viewState.cumUpcByTs.set(p[0], cumRate);
                }
                if (p[2] >= 0.05) {
                  diamondPts.push({ ts: p[0], val: Number(p[4]) });
                }
              }
            }
          }
        } else {
          for (const p of vis) {
            if (p[0] < domStart || p[0] > domEnd) continue;
            if (p[10] != null && Number.isFinite(Number(p[10]))) {
              botSeriesPts.push({ ts: p[0], val: Number(p[10]), winId: p[7], isReset: Boolean(p[11]) });
            }
          }
          for (const ep of (activeSeries?.episodes || [])) {
            if (ep.kind === "drop" && ep.status === "matched" && ep.implied_full != null && ep.drop_pct >= 2.0) {
              const midTs = Math.round((ep.t0 + ep.t1) / 2);
              if (midTs >= domStart && midTs <= domEnd) {
                diamondPts.push({ ts: midTs, val: Number(ep.implied_full) });
              }
            }
          }
        }

        const allBotVals = [...botSeriesPts.map((x) => x.val), ...diamondPts.map((x) => x.val)];
        if (!isCredits && activeStats?.estFull) allBotVals.push(activeStats.estFull);
        if (isCredits && activeStats?.avgUpc) allBotVals.push(activeStats.avgUpc);
        if (isCredits) allBotVals.push(0.04);

        let botMin = 0, botMax = isCredits ? 0.08 : 100;
        if (allBotVals.length) {
          const sortedV = [...allBotVals].sort((a, b) => a - b);
          // Clamp display max against extreme single-point spikes while keeping P95 + all cumulative curve points visible
          const p95 = sortedV[Math.min(sortedV.length - 1, Math.floor(sortedV.length * 0.95))];
          const curveMax = botSeriesPts.length ? Math.max(...botSeriesPts.map((x) => x.val)) : p95;
          const rawMax = Math.max(p95 * 1.15, curveMax * 1.12, isCredits ? 0.05 : 10);
          const nice = computeNiceYAxis(rawMax, { fixedTicks: 4 });
          botMin = 0;
          botMax = nice.yMax;
        }
        const yBot = (val) => {
          const clamped = Math.max(botMin, Math.min(botMax, val));
          return botY1 - ((clamped - botMin) / Math.max(1e-6, botMax - botMin)) * (botY1 - botY0);
        };
        viewState.yBot = yBot;

        // Bottom grid + Y labels
        ctx.font = "10.5px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.textAlign = "right";
        for (let ti = 0; ti <= 4; ti++) {
          const frac = ti / 4;
          const v = botMin + (botMax - botMin) * frac;
          const y = botY1 - frac * (botY1 - botY0);
          ctx.strokeStyle = colGrid;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(padL, y);
          ctx.lineTo(padL + plotW, y);
          ctx.stroke();
          ctx.fillStyle = colAxis;
          ctx.fillText(isCredits ? `$${v.toFixed(3)}` : fmtReconMoney(v), padL - 7, y + 3.5);
        }

        ctx.save();
        ctx.beginPath();
        ctx.rect(padL, botY0 - 4, plotW, botY1 - botY0 + 8);
        ctx.clip();

        // Reference horizontal line (mean / median or $0.04)
        const refVal = isCredits ? (activeStats?.avgUpc || 0.04) : (activeStats?.estFull || activeStats?.medFull || null);
        if (refVal != null && refVal > 0 && refVal <= botMax) {
          const ry = yBot(refVal);
          ctx.save();
          ctx.setLineDash([4, 4]);
          ctx.strokeStyle = colorToRgba(colImplied, 0.55);
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(padL, ry);
          ctx.lineTo(padL + plotW, ry);
          ctx.stroke();
          ctx.font = "600 10px -apple-system, BlinkMacSystemFont, sans-serif";
          ctx.textAlign = "right";
          const refLbl = isCredits ? r.refAvg(fmtReconUpc(refVal)) : r.refAvg(fmtReconMoney(refVal));
          const lblY = Math.max(botY0 + 11, ry - 4);
          const tw = ctx.measureText(refLbl).width;
          ctx.fillStyle = colorToRgba(colSurface, 0.86);
          ctx.fillRect(padL + plotW - tw - 8, lblY - 10, tw + 6, 13);
          ctx.fillStyle = colImplied;
          ctx.fillText(refLbl, padL + plotW - 4, lblY);
          ctx.restore();
        }

        // Cumulative implied curve (segmented cleanly per window; render visible dot for 1-point windows!)
        if (botSeriesPts.length >= 1) {
          ctx.strokeStyle = colImplied;
          ctx.lineWidth = 2;
          let prevWin = null;
          ctx.beginPath();
          let openPath = false;
          let segCount = 0;
          let lastBx = 0;
          let lastBy = 0;
          const flushBotSeg = () => {
            if (!openPath) return;
            if (segCount === 1) {
              ctx.beginPath();
              ctx.arc(lastBx, lastBy, 3.4, 0, Math.PI * 2);
              ctx.fillStyle = colImplied;
              ctx.fill();
              ctx.strokeStyle = colSurface;
              ctx.lineWidth = 1.2;
              ctx.stroke();
              ctx.strokeStyle = colImplied;
              ctx.lineWidth = 2;
            } else {
              ctx.stroke();
            }
          };
          for (let i = 0; i < botSeriesPts.length; i++) {
            const bp = botSeriesPts[i];
            const bx = xOf(bp.ts);
            const by = yBot(bp.val);
            if (prevWin !== bp.winId || bp.isReset) {
              flushBotSeg();
              ctx.beginPath();
              ctx.moveTo(bx, by);
              openPath = true;
              segCount = 1;
              lastBx = bx;
              lastBy = by;
              prevWin = bp.winId;
            } else {
              ctx.lineTo(bx, by);
              segCount += 1;
              lastBx = bx;
              lastBy = by;
            }
          }
          flushBotSeg();
        }

        // Settled segment diamond markers
        for (const dp of diamondPts) {
          const dx = xOf(dp.ts);
          const dy = yBot(dp.val);
          ctx.save();
          ctx.translate(dx, dy);
          ctx.rotate(Math.PI / 4);
          ctx.fillStyle = colImplied;
          ctx.fillRect(-3.2, -3.2, 6.4, 6.4);
          ctx.strokeStyle = colSurface;
          ctx.lineWidth = 1;
          ctx.strokeRect(-3.2, -3.2, 6.4, 6.4);
          ctx.restore();
        }
        ctx.restore();

        // Shared X-axis time ticks + subtle fold markers (`//`) at bottom
        const xTicks = Math.max(3, Math.min(7, Math.floor(plotW / 115)));
        ctx.font = "10.5px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillStyle = colAxis;
        ctx.textAlign = "center";
        const tickCenters = [];
        for (let xi = 0; xi <= xTicks; xi++) {
          const frac = xi / xTicks;
          const x = padL + plotW * frac;
          const ts = mainScale.tsOf(x);
          const lbl = fmtReconTime(ts);
          const clampedX = Math.max(padL + 34, Math.min(padL + plotW - 34, x));
          if (tickCenters.length && Math.abs(clampedX - tickCenters[tickCenters.length - 1]) < 74) continue;
          tickCenters.push(clampedX);
          ctx.fillText(lbl, clampedX, H - 7);
        }
        if (breaks.length) {
          ctx.save();
          ctx.font = "600 9.5px ui-monospace, SFMono-Regular, Menlo, monospace";
          ctx.fillStyle = colAxis;
          ctx.textAlign = "center";
          const topBreaks = breaks.length > 10
            ? [...breaks].sort((a, b) => (b.dt || 0) - (a.dt || 0)).slice(0, 10).sort((a, b) => a.x0 - b.x0)
            : breaks;
          let lastBrX = -Infinity;
          for (const br of topBreaks) {
            const cx = (br.x0 + br.x1) / 2;
            if (cx - lastBrX < 28) continue;
            if (tickCenters.some((tc) => Math.abs(tc - cx) < 28)) continue;
            ctx.fillText("//", cx, botY1 + 10);
            lastBrX = cx;
          }
          ctx.restore();
        }
      };

      const syncZoomUi = () => {
        const isZoomed = viewState.domStart > fullStart + 1000 || viewState.domEnd < fullEnd - 1000;
        state.reconZoom = isZoomed ? { start: viewState.domStart, end: viewState.domEnd } : null;
        const pill = mount.querySelector("#recon-zoom-pill");
        const pillTxt = mount.querySelector("#recon-zoom-text");
        if (pill && pillTxt) {
          pill.hidden = !isZoomed;
          if (isZoomed) pillTxt.textContent = r.zoomSelected(fmtReconTime(viewState.domStart), fmtReconTime(viewState.domEnd));
        }
        const kpiEl = mount.querySelector("#recon-kpi-strip");
        if (kpiEl) {
          const st = computeReconRangeStats(activeSeries, credits, selWin, state.reconZoom);
          if (st) kpiEl.innerHTML = renderReconKpiStripInner(st, tr);
        }
        const subCntEl = mount.querySelector(".recon-subtab-cnt");
        if (subCntEl) {
          const allEps = isCredits ? (credits?.episodes || []) : (activeSeries?.episodes || []);
          const visCnt = state.reconZoom
            ? allEps.filter((e) => (e.t1 || 0) >= state.reconZoom.start && (e.t0 || 0) <= state.reconZoom.end).length
            : allEps.length;
          subCntEl.textContent = String(visCnt);
        }
      };

      renderMain();
      drawBrush();

      // Interactive Curtain Brush dragging
      const bCanvas = brushStage ? brushStage.querySelector(".recon-brush-canvas") : null;
      if (bCanvas) {
        let dragMode = ""; // "left" | "right" | "move" | "new"
        let dragOriginX = 0;
        let dragInitX0 = padL;
        let dragInitX1 = padL + plotW;

        const hitBrush = (x) => {
          if (Math.abs(x - viewState.selX0) <= 10) return "left";
          if (Math.abs(x - viewState.selX1) <= 10) return "right";
          if (x > viewState.selX0 + 8 && x < viewState.selX1 - 8) return "move";
          return "new";
        };

        bCanvas.onpointermove = (ev) => {
          const rect = bCanvas.getBoundingClientRect();
          const x = ev.clientX - rect.left;
          if (!dragMode) {
            const mode = hitBrush(x);
            bCanvas.style.cursor = mode === "left" || mode === "right" ? "ew-resize" : mode === "move" ? "grab" : "crosshair";
            return;
          }
          const minSpan = Math.max(60_000, Math.round(fullSpan * 0.01));
          if (dragMode === "left") {
            viewState.domStart = Math.max(fullStart, Math.min(viewState.domEnd - minSpan, tsFromBrushX(x)));
          } else if (dragMode === "right") {
            viewState.domEnd = Math.min(fullEnd, Math.max(viewState.domStart + minSpan, tsFromBrushX(x)));
          } else if (dragMode === "move") {
            const selW = Math.max(6, dragInitX1 - dragInitX0);
            const dx = x - dragOriginX;
            let nx0 = dragInitX0 + dx;
            let nx1 = nx0 + selW;
            if (nx0 < padL) { nx0 = padL; nx1 = padL + selW; }
            if (nx1 > padL + plotW) { nx1 = padL + plotW; nx0 = padL + plotW - selW; }
            const ns = tsFromBrushX(nx0);
            const ne = Math.max(ns + minSpan, tsFromBrushX(nx1));
            viewState.domStart = Math.max(fullStart, Math.min(fullEnd - minSpan, ns));
            viewState.domEnd = Math.min(fullEnd, ne);
          } else if (dragMode === "new") {
            const tA = tsFromBrushX(dragOriginX);
            const tB = tsFromBrushX(x);
            if (Math.abs(tB - tA) >= minSpan) {
              viewState.domStart = Math.min(tA, tB);
              viewState.domEnd = Math.max(tA, tB);
            }
          }
          syncZoomUi();
          renderMain();
          drawBrush();
        };

        bCanvas.onpointerdown = (ev) => {
          if (ev.pointerType === "mouse" && ev.button !== 0) return;
          const rect = bCanvas.getBoundingClientRect();
          const x = ev.clientX - rect.left;
          dragMode = hitBrush(x);
          dragOriginX = x;
          dragInitX0 = viewState.selX0;
          dragInitX1 = viewState.selX1;
          reconBrushDragging = true;
          hideTooltip();
          if (typeof bCanvas.setPointerCapture === "function") {
            try { bCanvas.setPointerCapture(ev.pointerId); } catch {}
          }
          if (dragMode === "move") bCanvas.style.cursor = "grabbing";
        };

        const endDrag = (ev) => {
          if (!dragMode && !reconBrushDragging) return;
          dragMode = "";
          reconBrushDragging = false;
          bCanvas.style.cursor = "default";
          if (ev && typeof bCanvas.releasePointerCapture === "function") {
            try { bCanvas.releasePointerCapture(ev.pointerId); } catch {}
          }
          setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
        };
        bCanvas.onpointerup = endDrag;
        bCanvas.onpointercancel = endDrag;
        bCanvas.onlostpointercapture = endDrag;
        bCanvas.ondblclick = () => {
          viewState.domStart = fullStart;
          viewState.domEnd = fullEnd;
          syncZoomUi();
          renderMain();
          drawBrush();
        };
      }

      // Crosshair hover tooltip on stacked chart overlay
      clearChartOverlay = () => { octx.clearRect(0, 0, W, H); };
      const drawHover = (mx, my, clientX, clientY) => {
        octx.clearRect(0, 0, W, H);
        if (mx < padL || mx > padL + plotW || my < topY0 - 6 || my > botY1 + 6 || !viewState.visPts.length) {
          if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
          return;
        }
        // Snap strictly to nearest point inside [domStart, domEnd]
        let best = null, bestDist = Infinity;
        for (const p of viewState.visPts) {
          if (p[0] < viewState.domStart || p[0] > viewState.domEnd) continue;
          const px = viewState.xOf(p[0]);
          const d = Math.abs(px - mx);
          if (d < bestDist) { bestDist = d; best = p; }
        }
        if (!best) {
          if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
          return;
        }
        const bx = viewState.xOf(best[0]);
        if (bx < padL - 2 || bx > padL + plotW + 2) {
          if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
          return;
        }
        isChartHovered = true;

        // Vertical crosshair across both panels
        octx.save();
        octx.setLineDash([3, 3]);
        octx.strokeStyle = dark ? "rgba(226,232,240,0.45)" : "rgba(15,23,42,0.35)";
        octx.lineWidth = 1;
        octx.beginPath();
        octx.moveTo(bx, topY0);
        octx.lineTo(bx, topY1);
        octx.moveTo(bx, botY0);
        octx.lineTo(bx, botY1);
        octx.stroke();
        octx.restore();

        // Top point dot
        const ty = viewState.yTop(Number(best[1] || 0));
        octx.fillStyle = colPrimary;
        octx.beginPath();
        octx.arc(bx, ty, 4, 0, Math.PI * 2);
        octx.fill();
        octx.strokeStyle = colSurface;
        octx.lineWidth = 1.5;
        octx.stroke();

        // Bottom point dot aligned to exact plotted cumulative curve value
        const cumUpcVal = isCredits ? viewState.cumUpcByTs.get(best[0]) : null;
        const botVal = isCredits
          ? (cumUpcVal != null ? cumUpcVal : (best[4] != null ? Number(best[4]) : null))
          : (best[10] != null ? Number(best[10]) : null);
        if (botVal != null && Number.isFinite(botVal)) {
          const by = viewState.yBot(botVal);
          octx.fillStyle = colImplied;
          octx.beginPath();
          octx.arc(bx, by, 4, 0, Math.PI * 2);
          octx.fill();
          octx.strokeStyle = colSurface;
          octx.lineWidth = 1.5;
          octx.stroke();
        }

        let rowsHtml = "";
        if (isCredits) {
          rowsHtml += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${colPrimary}"></span>${esc(r.tipBal)}</span><span class="tip-val num">${Number(best[1] || 0).toFixed(3)}</span></div>`;
          if (best[2] > 0) {
            rowsHtml += `<div class="tip-row"><span class="tip-name">${esc(r.tipCredDelta)}</span><span class="tip-val num">-${Number(best[2]).toFixed(3)} · ${best[5]} req · ${esc(money(best[3]))}</span></div>`;
          }
          if (cumUpcVal != null) {
            rowsHtml += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${colImplied}"></span>${esc(r.tipCredUpc)}</span><span class="tip-val num">${esc(fmtReconUpc(cumUpcVal))}</span></div>`;
          } else if (best[4] != null) {
            rowsHtml += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${colImplied}"></span>${esc(r.tipCredUpc)}</span><span class="tip-val num">${esc(fmtReconUpc(best[4]))}</span></div>`;
          }
        } else {
          rowsHtml += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${colPrimary}"></span>${esc(r.tipRem)}</span><span class="tip-val num">${Number(best[1] || 0).toFixed(0)}%</span></div>`;
          if (best[9] > 0 || best[8] > 0) {
            rowsHtml += `<div class="tip-row"><span class="tip-name">${esc(r.tipWinDrop)}</span><span class="tip-val num">-${Number(best[9] || 0).toFixed(0)}% · ${esc(money(best[8]))}</span></div>`;
          }
          if (best[10] != null) {
            rowsHtml += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${colImplied}"></span>${esc(r.tipImplied(selWin))}</span><span class="tip-val num">${esc(fmtReconMoney(best[10]))}</span></div>`;
          }
          if (best[2] > 0) {
            rowsHtml += `<div class="tip-row"><span class="tip-name">${esc(r.tipStep)}</span><span class="tip-val num">-${best[2]}% · ${best[4]} req · ${esc(money(best[3]))}</span></div>`;
          }
        }
        showTooltip(`<div class="tip-title"><span>${esc(fmtReconTime(best[0], true))}</span></div>${rowsHtml}`, clientX, clientY);
      };

      overCanvas.onpointerdown = (ev) => {
        if (ev.pointerType === "mouse" && ev.button !== 0) return;
        const rect = overCanvas.getBoundingClientRect();
        drawHover(ev.clientX - rect.left, ev.clientY - rect.top, ev.clientX, ev.clientY);
      };
      overCanvas.onpointermove = (ev) => {
        const rect = overCanvas.getBoundingClientRect();
        drawHover(ev.clientX - rect.left, ev.clientY - rect.top, ev.clientX, ev.clientY);
      };
      overCanvas.onpointerleave = () => {
        if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
      };
      overCanvas.onpointercancel = overCanvas.onpointerleave;
    }

    function renderRequests(data) {
      const tr = t();
      const tot = data.totals || {};
      const view = getRequestView(data);
      state.page = view.page;
      const sem = Boolean(state.settings.semantic_colors);

      // Compute accurate summary bar for local filter / selected model / server search
      let summaryText;
      if (view.localFilter && (view.wantModel || view.wantQ)) {
        let sIn = 0;
        let sCr = 0;
        let sOut = 0;
        let sReas = 0;
        for (const r of view.list) {
          sIn += Number(r.input_total || 0);
          sCr += Number(r.cache_read || 0);
          sOut += Number(r.output || 0);
          sReas += Number(r.reasoning_tokens || 0);
        }
        summaryText = tr.summaryLine(view.list.length, compact(sIn), compact(sCr), compact(sOut), compact(sReas));
      } else if (!view.localFilter && view.wantModel && !view.wantQ) {
        const modObj = (data.models || []).find((m) => m.model === view.wantModel);
        summaryText = modObj
          ? tr.summaryLine(modObj.requests || 0, compact(modObj.input_total), compact(modObj.cache_read), compact(modObj.output), compact(modObj.reasoning_tokens))
          : tr.summaryMatched(view.totalMatched, data.requests_total || 0);
      } else if (!view.localFilter && view.wantQ) {
        summaryText = tr.summaryMatched(view.totalMatched, data.requests_total || 0);
      } else {
        summaryText = tr.summaryLine(tot.requests || 0, compact(tot.input_total), compact(tot.cache_read), compact(tot.output), compact(tot.reasoning_tokens));
      }

      const models = data.models || [];
      const modelBar = models.length > 1
        ? `<div class="model-filter-bar">
             <button class="model-pill-btn${!state.selectedModel ? " active" : ""}" data-req-model="" aria-pressed="${!state.selectedModel ? "true" : "false"}" type="button">${esc(tr.allModels)} (${tot.requests || 0})</button>
             ${models.map((m) => `<button class="model-pill-btn${state.selectedModel === m.model ? " active" : ""}" data-req-model="${esc(m.model)}" aria-pressed="${state.selectedModel === m.model ? "true" : "false"}" type="button"><span class="model-dot" style="background:${hashColor(m.model)}"></span><span>${esc(m.model)} (${m.requests})</span></button>`).join("")}
           </div>`
        : "";

      const enabledSources = (data.sources || []).filter((s) => s && s.enabled);
      const multiSource = enabledSources.length > 1;
      const sourceNameById = getSourceNameMap(data);

      const rowsHtml = view.shown.length
        ? view.shown.map((r) => {
            const rk = `${r.source_id || "primary"}:${r.session_id || ""}:${r.step || 0}:${r.ts_ms || 0}:${r.response_id || ""}`;
            const isExp = state.expandedRow === rk;
            const normEff = String(r.effort || "").toLowerCase();
            const effCls = sem && SAFE_EFFORT_CLASSES.has(normEff) ? ` eff-${normEff}` : "";
            const effBadge = r.effort ? `<span class="badge-effort${effCls}">${esc(r.effort)}</span>` : "";
            const tierKey = String(r.service_tier || "default").toLowerCase();
            const tierLabel = tr.tiers[tierKey] || r.service_tier || tr.tiers.default;
            const tierBadge = r.service_tier && tierKey !== "default"
              ? `<span class="badge-tier" title="${esc(`service_tier: ${tierKey}`)}">${esc(tierLabel)}</span>`
              : "";
            const rowSrcName = sourceNameById[r.source_id || "primary"] || tr.primarySource;
            const sourceBadge = multiSource
              ? `<span class="badge-source${r.source_id && r.source_id !== "primary" ? " extra" : ""}">${esc(rowSrcName)}</span>`
              : "";
            const srcBadge = r.timing_source === "sqlite_log"
              ? `<span class="badge-src exact" title="${esc(tr.srcLabels.sqlite_log)}">${esc(tr.srcExact)}</span>`
              : r.timing_source === "rollout"
                ? `<span class="badge-src est" title="${esc(tr.srcLabels.rollout)}">${esc(tr.srcEst)}</span>`
                : "";
            const ttftCls = sem && r.ttft_ms > 0 ? (r.ttft_ms < 2500 ? "sem-good" : r.ttft_ms < 6000 ? "sem-warn" : "sem-bad") : "";
            const durCls = sem && r.duration_ms > 0 ? (r.duration_ms < 10000 ? "sem-good" : r.duration_ms < 30000 ? "sem-warn" : "sem-bad") : "";
            const hitCls = sem ? (r.cache_hit >= 0.9 ? "sem-good" : r.cache_hit >= 0.5 ? "sem-warn" : "sem-bad") : "";
            const ansThink = r.tt_answer_ms > 0 || r.thinking_ms > 0
              ? `${r.tt_answer_ms > 0 ? fmtSec(r.tt_answer_ms, state.lang) : "—"} / ${r.thinking_ms > 0 ? fmtSec(r.thinking_ms, state.lang) : "—"}`
              : "—";
            const callKindLbl = tr.callKinds[r.call_kind] || r.call_kind || "—";
            const speedKindLbl = tr.speedKinds[r.speed_kind] || r.speed_kind || "—";

            let detailRow = "";
            if (isExp) {
              detailRow = `
                <tr class="detail-row">
                  <td colspan="10">
                    <div class="detail-grid">
                      <div><div class="detail-item-label">${esc(tr.detail.time)}</div><div class="detail-item-val num">${esc(r.time)}</div></div>
                      ${multiSource ? `<div><div class="detail-item-label">${esc(tr.detail.source)}</div><div class="detail-item-val">${esc(rowSrcName)}</div></div>` : ""}
                      <div><div class="detail-item-label">${esc(tr.detail.session)}</div><div class="detail-item-val mono">${esc(r.session_id)}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.respId)}</div><div class="detail-item-val mono">${esc(r.response_id || "—")}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.timingSrc)}</div><div class="detail-item-val">${esc(tr.srcLabels[r.timing_source] || r.timing_source)}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.firstItem)}</div><div class="detail-item-val mono">${esc(r.first_item_type || "—")}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.callKind)}</div><div class="detail-item-val">${esc(callKindLbl)} · ${esc(r.originator || "Codex")}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.uncachedIn)}</div><div class="detail-item-val num">${Number(r.input_uncached || 0).toLocaleString()}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.cacheRead)}</div><div class="detail-item-val num">${Number(r.cache_read || 0).toLocaleString()}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.outputSplit)}</div><div class="detail-item-val num">${esc(tr.kpi.reasoning)} ${Number(r.reasoning_tokens || 0).toLocaleString()} · ${esc(tr.kpi.answer)} ${Number(r.answer_tokens || 0).toLocaleString()}</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.decodeTime)}</div><div class="detail-item-val num">${esc(fmtSec(r.decode_ms, state.lang))} (${esc(speedKindLbl)})</div></div>
                      <div><div class="detail-item-label">${esc(tr.detail.tier)}</div><div class="detail-item-val">${esc(tierLabel)}</div></div>
                    </div>
                  </td>
                </tr>`;
            }

            return `
              <tr class="req-row${isExp ? " expanded" : ""}" data-row-key="${esc(rk)}" tabindex="0" role="button" aria-expanded="${isExp ? "true" : "false"}">
                <td class="left num">${esc(fmtReqTime(r.time))}</td>
                <td class="left"><span class="model-dot" style="background:${hashColor(r.model)};display:inline-block;margin-right:6px"></span><strong>${esc(r.model)}</strong>${effBadge}${tierBadge}${sourceBadge}</td>
                <td class="num">${esc(compact(r.input_total))}</td>
                <td class="num">${esc(compact(r.output))}${r.reasoning_tokens > 0 ? ` <span class="muted-cell">(${Math.round((r.reasoning_tokens / Math.max(1, r.output)) * 100)}%)</span>` : ""}</td>
                <td class="num ${hitCls}">${esc(pct(r.cache_hit))}</td>
                <td class="num">${esc(money(r.cost))}</td>
                <td class="num ${ttftCls}">${esc(fmtSec(r.ttft_ms, state.lang))}${srcBadge}</td>
                <td class="num muted-cell">${esc(ansThink)}</td>
                <td class="num ${durCls}">${esc(fmtSec(r.duration_ms, state.lang))}</td>
                <td class="num">${esc(fmtSpeed(r.speed, r.speed_kind, state.lang))}</td>
              </tr>${detailRow}`;
          }).join("")
        : `<tr><td class="empty-row" colspan="10">${esc(tr.noMatch)}</td></tr>`;

      const fromN = view.totalMatched > 0 && view.shown.length > 0 ? view.sliceStart + 1 : 0;
      const toN = view.shown.length > 0 ? view.sliceStart + view.shown.length : 0;

      return `
        <section>
          <div class="requests-meta-bar">
            <div class="requests-summary">
              <span class="num">${esc(summaryText)}</span>
              ${state.selectedModel ? `<button class="filter-chip" data-clear-model="1" aria-label="${esc(tr.clearModelFilter(state.selectedModel))}" type="button">${esc(state.selectedModel)} <span aria-hidden="true">×</span></button>` : ""}
            </div>
            <div class="toolbar-right">
              <div class="search-wrap">
                ${ICONS.search}
                <input class="search-input" id="usage-search" type="search" value="${esc(state.search)}" placeholder="${esc(tr.searchPlaceholder)}" aria-label="${esc(tr.searchAria)}"/>
              </div>
              <button class="icon-btn${state.loading ? " spinning" : ""}" id="toolbar-refresh-btn" data-action="refresh" data-refresh-scope="data" type="button">${ICONS.refresh}<span>${esc(tr.refresh)}</span></button>
            </div>
          </div>
          ${modelBar}
          <div class="card table-card">
            <div class="table-scroll">
              <table class="req-table">
                <thead>
                  <tr>
                    <th class="left">${esc(tr.cols.time)}</th>
                    <th class="left">${esc(tr.cols.model)}</th>
                    <th>${esc(tr.cols.input)}</th>
                    <th>${esc(tr.cols.output)}</th>
                    <th>${esc(tr.cols.cacheHit)}</th>
                    <th>${esc(tr.cols.cost)}</th>
                    <th>${esc(tr.cols.ttft)}</th>
                    <th>${esc(tr.cols.ansThink)}</th>
                    <th>${esc(tr.cols.duration)}</th>
                    <th>${esc(tr.cols.speed)}</th>
                  </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
              </table>
            </div>
            <div class="pagination-bar">
              <div class="pagination-left">
                <span class="num">${esc(tr.pageRange(fromN, toN, view.totalMatched))}</span>
                <label for="req-page-size">
                  <input class="num-input compact" id="req-page-size" type="number" min="1" max="500" value="${esc(view.pageSize)}" aria-label="${esc(tr.pageSizeAria)}"/>
                  <span>${esc(tr.perPage)}</span>
                </label>
              </div>
              <div class="pagination-controls">
                <button class="page-btn" data-page-dir="prev" data-page="${esc(view.page - 1)}" ${view.page <= 1 ? "disabled" : ""} type="button">‹ ${esc(tr.prev)}</button>
                <span class="num">${Number(view.page) || 1} / ${Number(view.totalPages) || 1}</span>
                <button class="page-btn" data-page-dir="next" data-page="${esc(view.page + 1)}" ${view.page >= view.totalPages ? "disabled" : ""} type="button">${esc(tr.next)} ›</button>
              </div>
            </div>
          </div>
        </section>`;
    }

    function renderSettings(data) {
      const tr = t();
      const st = tr.settings;
      const cfg = state.settings;
      const sqInfo = st.sqliteStatus(data?.sqlite, cfg.use_logs_sqlite);
      const zstInfo = st.zstStatus(data?.zst, cfg.include_zst);

      const extraHomes = Array.isArray(cfg.extra_codex_homes) ? cfg.extra_codex_homes : [];
      const srcList = Array.isArray(data?.sources) ? data.sources : [];
      const primaryMeta = srcList.find((s) => s && s.is_primary) || null;
      const srcMetaByPath = new Map();
      for (const s of srcList) {
        if (s && !s.is_primary && s.path) srcMetaByPath.set(s.path, s);
      }

      const primaryStatusHtml = primaryMeta
        ? (primaryMeta.exists
          ? `<div class="status-pill ok" id="src-status-pill-primary">${esc(st.sourceStatusOk(primaryMeta.files || 0, primaryMeta.requests_all ?? primaryMeta.requests ?? 0, primaryMeta.pending_files || 0))}</div>`
          : `<div class="status-pill warn" id="src-status-pill-primary">${esc(st.sourceStatusMissing)}</div>`)
        : "";

      const extraRowsHtml = extraHomes.map((item, idx) => {
        const sm = srcMetaByPath.get(item.path) || null;
        let pillCls = "";
        let pillTxt = "";
        if (!item.enabled) {
          pillTxt = st.sourceStatusDisabled;
        } else if (sm && !sm.exists) {
          pillCls = "warn";
          pillTxt = st.sourceStatusMissing;
        } else if (sm) {
          pillCls = "ok";
          pillTxt = st.sourceStatusOk(sm.files || 0, sm.requests_all ?? sm.requests ?? 0, sm.pending_files || 0);
        }
        const pillIdAttr = sm?.id ? ` id="src-status-pill-${esc(sm.id)}"` : "";
        return `
          <div class="extra-dir-row">
            <div class="extra-dir-meta">
              <div class="extra-dir-head">
                <span class="settings-row-label">${esc(item.label || item.path)}</span>
              </div>
              <div class="extra-dir-path mono">${esc(item.path)}</div>
              ${pillTxt ? `<div class="status-pill ${pillCls}"${pillIdAttr}>${esc(pillTxt)}</div>` : ""}
            </div>
            <div class="extra-dir-actions">
              <button class="toggle-switch${item.enabled ? " on" : ""}" type="button" role="switch" aria-checked="${item.enabled ? "true" : "false"}" aria-label="${esc(item.label || item.path)}" data-extra-toggle="${idx}"><span class="toggle-knob"></span></button>
              <button class="danger-icon-btn" type="button" data-extra-remove="${idx}" aria-label="${esc(st.removeDirAria(item.label || item.path))}" title="${esc(st.removeDirAria(item.label || item.path))}">×</button>
            </div>
          </div>`;
      }).join("");

      return `
        <section class="settings-page">
          <div class="settings-header">
            <div>
              <h2 class="settings-title">${esc(st.title)}</h2>
              <p class="settings-subtitle">${esc(st.subtitle)}</p>
            </div>
            <div class="settings-header-actions">
              <span id="settings-save-badge" role="status" aria-live="polite">${renderSaveBadgeInner()}</span>
              <button class="more-btn" data-action="reset-settings" type="button">${esc(st.reset)}</button>
            </div>
          </div>

          <div class="card settings-card">
            <div class="settings-card-head">${esc(st.secSources)}</div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-desc" style="margin-top:0">${esc(st.sourcesDesc)}</div>
              </div>
            </div>
            <div class="extra-dir-list">
              <div class="extra-dir-row primary">
                <div class="extra-dir-meta">
                  <div class="extra-dir-head">
                    <span class="settings-row-label">${esc(st.primaryDirLabel)}</span>
                    <span class="status-pill" style="margin-top:0">${esc(st.primaryDirTag)}</span>
                  </div>
                  ${primaryStatusHtml}
                </div>
              </div>
              ${extraRowsHtml}
            </div>
            <div class="extra-dir-add">
              <input class="text-input extra-path-input mono" id="extra-dir-path" type="text" value="${esc(state.newExtraPath)}" placeholder="${esc(st.addPathPlaceholder)}" aria-label="${esc(st.addPathPlaceholder)}"/>
              <input class="text-input extra-label-input" id="extra-dir-label" type="text" maxlength="48" value="${esc(state.newExtraLabel)}" placeholder="${esc(st.addLabelPlaceholder)}" aria-label="${esc(st.addLabelPlaceholder)}"/>
              <button class="primary-btn" data-action="add-extra-dir" type="button">${esc(st.addDirBtn)}</button>
            </div>
            ${state.extraDirError ? `<div class="extra-dir-error" role="alert">${esc(state.extraDirError)}</div>` : ""}
          </div>

          <div class="card settings-card">
            <div class="settings-card-head">${esc(st.secSafety)}</div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-label" id="lbl-use_logs_sqlite">${esc(st.useSqliteLabel)}</div>
                <div class="settings-row-desc">${esc(st.useSqliteDesc)}</div>
                <div class="status-pill ${sqInfo.cls}" id="sqlite-status-pill">${esc(sqInfo.txt)}</div>
              </div>
              <button class="toggle-switch${cfg.use_logs_sqlite ? " on" : ""}" type="button" role="switch" aria-checked="${cfg.use_logs_sqlite ? "true" : "false"}" aria-labelledby="lbl-use_logs_sqlite" data-toggle="use_logs_sqlite"><span class="toggle-knob"></span></button>
            </div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-label" id="lbl-include_zst">${esc(st.includeZstLabel)}</div>
                <div class="settings-row-desc">${esc(st.includeZstDesc)}</div>
                <div class="status-pill ${zstInfo.cls}" id="zst-status-pill" role="status" aria-live="polite">${esc(zstInfo.txt)}</div>
              </div>
              <button class="toggle-switch${cfg.include_zst ? " on" : ""}" type="button" role="switch" aria-checked="${cfg.include_zst ? "true" : "false"}" aria-labelledby="lbl-include_zst" data-toggle="include_zst"><span class="toggle-knob"></span></button>
            </div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-label" id="lbl-include_archived">${esc(st.archivedLabel)}</div>
                <div class="settings-row-desc">${esc(st.archivedDesc)}</div>
              </div>
              <button class="toggle-switch${cfg.include_archived ? " on" : ""}" type="button" role="switch" aria-checked="${cfg.include_archived ? "true" : "false"}" aria-labelledby="lbl-include_archived" data-toggle="include_archived"><span class="toggle-knob"></span></button>
            </div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-label" id="lbl-show_quota">${esc(st.quotaLabel)}</div>
                <div class="settings-row-desc">${esc(st.quotaDesc)}</div>
              </div>
              <button class="toggle-switch${cfg.show_quota ? " on" : ""}" type="button" role="switch" aria-checked="${cfg.show_quota ? "true" : "false"}" aria-labelledby="lbl-show_quota" data-toggle="show_quota"><span class="toggle-knob"></span></button>
            </div>
          </div>

          <div class="card settings-card">
            <div class="settings-card-head">${esc(st.secPrefs)}</div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.langLabel)}</div><div class="settings-row-desc">${esc(st.langDesc)}</div></div>
              <div class="seg">
                <button class="seg-btn${cfg.lang === "auto" ? " active" : ""}" data-set="lang" data-val="auto" aria-pressed="${cfg.lang === "auto" ? "true" : "false"}" type="button">${esc(st.langAuto)}</button>
                <button class="seg-btn${cfg.lang === "zh" ? " active" : ""}" data-set="lang" data-val="zh" aria-pressed="${cfg.lang === "zh" ? "true" : "false"}" type="button">简体中文</button>
                <button class="seg-btn${cfg.lang === "en" ? " active" : ""}" data-set="lang" data-val="en" aria-pressed="${cfg.lang === "en" ? "true" : "false"}" type="button">English</button>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.defaultPeriodLabel)}</div><div class="settings-row-desc">${esc(st.defaultPeriodDesc)}</div></div>
              <div class="seg">
                ${["1h", "today", "7d", "30d", "all"].map((p) => `<button class="seg-btn${cfg.default_period === p ? " active" : ""}" data-set="default_period" data-val="${p}" aria-pressed="${cfg.default_period === p ? "true" : "false"}" type="button">${esc(tr.periods[p])}</button>`).join("")}
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><label class="settings-row-label" for="setting-rows">${esc(st.rowsLabel)}</label><div class="settings-row-desc">${esc(st.rowsDesc)}</div></div>
              <div class="toolbar-group">
                <div class="seg">
                  ${[15, 20, 50, 100].map((n) => `<button class="seg-btn${cfg.rows_per_page === n ? " active" : ""}" data-set="rows_per_page" data-val="${n}" aria-pressed="${cfg.rows_per_page === n ? "true" : "false"}" type="button">${n}</button>`).join("")}
                </div>
                <input class="num-input compact" id="setting-rows" type="number" min="1" max="500" value="${esc(cfg.rows_per_page)}" aria-label="${esc(tr.pageSizeAria)}"/>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.refreshLabel)}</div><div class="settings-row-desc">${esc(st.refreshDesc)}</div></div>
              <div class="seg">
                ${[0, 5, 10, 30].map((s) => `<button class="seg-btn${cfg.auto_refresh_sec === s ? " active" : ""}" data-set="auto_refresh_sec" data-val="${s}" aria-pressed="${cfg.auto_refresh_sec === s ? "true" : "false"}" type="button">${esc(s === 0 ? st.refreshOff : st.refreshSec(s))}</button>`).join("")}
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.xScaleLabel)}</div><div class="settings-row-desc">${esc(st.xScaleDesc)}</div></div>
              <div class="seg">
                <button class="seg-btn${cfg.default_x_scale === "active" ? " active" : ""}" data-set="default_x_scale" data-val="active" aria-pressed="${cfg.default_x_scale === "active" ? "true" : "false"}" type="button">${esc(tr.scaleActive)}</button>
                <button class="seg-btn${cfg.default_x_scale === "linear" ? " active" : ""}" data-set="default_x_scale" data-val="linear" aria-pressed="${cfg.default_x_scale === "linear" ? "true" : "false"}" type="button">${esc(tr.scaleLinear)}</button>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.addModeLabel)}</div><div class="settings-row-desc">${esc(st.addModeDesc)}</div></div>
              <div class="seg">
                <button class="seg-btn${cfg.default_additive_mode === "cumulative" ? " active" : ""}" data-set="default_additive_mode" data-val="cumulative" aria-pressed="${cfg.default_additive_mode === "cumulative" ? "true" : "false"}" type="button">${esc(tr.cumMode)}</button>
                <button class="seg-btn${cfg.default_additive_mode === "per_call" ? " active" : ""}" data-set="default_additive_mode" data-val="per_call" aria-pressed="${cfg.default_additive_mode === "per_call" ? "true" : "false"}" type="button">${esc(tr.perCallMode)}</button>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-label" id="lbl-semantic_colors">${esc(st.semLabel)}</div>
                <div class="settings-row-desc">${esc(st.semDesc)}</div>
              </div>
              <button class="toggle-switch${cfg.semantic_colors ? " on" : ""}" type="button" role="switch" aria-checked="${cfg.semantic_colors ? "true" : "false"}" aria-labelledby="lbl-semantic_colors" data-toggle="semantic_colors"><span class="toggle-knob"></span></button>
            </div>
          </div>

          <div class="card settings-card">
            <div class="settings-card-head">${esc(st.secAbout)}</div>
            <div class="about-grid">
              <div class="about-item"><div class="about-title">${esc(st.about1Title)}</div><div class="about-desc">${esc(st.about1Desc)}</div></div>
              <div class="about-item"><div class="about-title">${esc(st.about2Title)}</div><div class="about-desc">${esc(st.about2Desc)}</div></div>
              <div class="about-item"><div class="about-title">${esc(st.about3Title)}</div><div class="about-desc">${esc(st.about3Desc)}</div></div>
              <div class="about-item"><div class="about-title">${esc(st.about4Title)}</div><div class="about-desc">${esc(st.about4Desc)}</div></div>
            </div>
          </div>
        </section>`;
    }

    function getSqliteBadgeInfo(sq, tr) {
      const mode = sq?.mode || "disabled";
      if (!state.settings.use_logs_sqlite || mode === "disabled") {
        return { cls: " plain", label: tr.modePlain, title: "" };
      }
      if (sq?.last_error) {
        return { cls: " warn", label: tr.modeFallback, title: String(sq.last_error) };
      }
      if (mode === "missing") {
        return { cls: " plain", label: tr.modeRollout, title: "" };
      }
      return { cls: "", label: tr.modeExact, title: "" };
    }

    function render() {
      if (hoverRafId) {
        cancelAnimationFrame(hoverRafId);
        hoverRafId = 0;
      }
      if (chartDrawRafId) {
        cancelAnimationFrame(chartDrawRafId);
        chartDrawRafId = 0;
      }
      clearChartOverlay = null;
      clearPieActive = null;
      isChartHovered = false;
      reconBrushDragging = false;
      clearSelectInteracting(false);
      hideTooltip();
      syncDocumentMeta();
      searchComposing = false;
      pendingSearchRender = false;
      const tr = t();
      if (!state.data) {
        if (state.error) {
          mount.innerHTML = `<div class="shell"><div class="error-banner" role="alert"><span>${esc(state.error)}</span><button class="more-btn" data-action="refresh" data-refresh-scope="data" type="button">${esc(tr.retry)}</button></div></div>`;
          bindEvents();
        } else {
          mount.innerHTML = `<div class="shell" role="status" aria-live="polite" aria-label="${esc(tr.loading)}"><div class="skel" style="height:42px;margin-bottom:14px"></div><div class="skel" style="height:210px;margin-bottom:14px"></div><div class="skel" style="height:320px"></div></div>`;
        }
        return;
      }

      const data = state.data;
      const sq = data.sqlite || {};
      const zst = data.zst || {};
      const zstBadgeHtml = renderZstBadgeInner(zst, tr);
      const effStartDate = state.activeTab === "reconcile"
        ? (state.reconcileData?.start_date || state.customStart || data.start_date)
        : (data.start_date || state.customStart);
      const effEndDate = state.activeTab === "reconcile"
        ? (state.reconcileData?.end_date || state.customEnd || data.end_date)
        : (data.end_date || state.customEnd);
      const customLbl = state.period === "custom" && effStartDate
        ? (effStartDate === effEndDate ? effStartDate.slice(5) : `${effStartDate.slice(5)}~${effEndDate.slice(5)}`)
        : tr.periods.custom;

      const enabledSources = (data.sources || []).filter((s) => s && s.enabled);
      if (state.selectedSource && !enabledSources.some((s) => s.id === state.selectedSource)) {
        state.selectedSource = "";
      }
      const effSource = state.selectedSource;
      let sourceControlHtml = "";
      if (state.activeTab !== "settings" && state.activeTab !== "reconcile" && enabledSources.length > 1) {
        sourceControlHtml = `<select class="source-select" id="source-select" aria-label="${esc(tr.sourceFilterAria)}">` +
          `<option value=""${!effSource ? " selected" : ""}>${esc(tr.allSources(enabledSources.length))}</option>` +
          enabledSources.map((s) => {
            const lbl = s.is_primary ? tr.primarySource : (s.label || s.id);
            return `<option value="${esc(s.id)}"${effSource === s.id ? " selected" : ""}>${esc(lbl)}</option>`;
          }).join("") +
          `</select>`;
      }

      const periodSeg = ["1h", "today", "7d", "30d", "all"].map((p) =>
        `<button class="seg-btn${state.period === p && !state.rangeOpen ? " active" : ""}" data-period="${p}" aria-pressed="${state.period === p && !state.rangeOpen ? "true" : "false"}" type="button">${esc(tr.periods[p])}</button>`
      ).join("") + `<button class="seg-btn${state.period === "custom" || state.rangeOpen ? " active" : ""}" data-action="toggle-custom" aria-pressed="${state.period === "custom" || state.rangeOpen ? "true" : "false"}" type="button">${ICONS.cal}<span>${esc(customLbl)}</span></button>`;

      const todayStr = todayLocalIso();
      const customBar = state.rangeOpen && state.activeTab !== "settings"
        ? `<div class="card custom-range-bar">
             <div class="range-fields">
               <label class="range-label" for="custom-start">${esc(tr.rangeStart)}</label>
               <input class="date-input" id="custom-start" type="date" value="${esc(state.customStart || data.start_date || todayStr)}"/>
               <span>—</span>
               <label class="range-label" for="custom-end">${esc(tr.rangeEnd)}</label>
               <input class="date-input" id="custom-end" type="date" value="${esc(state.customEnd || data.end_date || todayStr)}"/>
             </div>
             <div class="range-actions">
               <button class="more-btn" data-action="range-today" type="button">${esc(tr.rangeToToday)}</button>
               <button class="primary-btn" data-action="range-apply" type="button">${esc(tr.rangeApply)}</button>
             </div>
           </div>`
        : "";

      const bodyHtml = state.activeTab === "settings"
        ? renderSettings(data)
        : state.activeTab === "reconcile"
          ? renderReconcile()
          : state.activeTab === "requests"
            ? renderRequests(data)
            : renderOverview(data);

      const searchFocused = document.activeElement && document.activeElement.id === "usage-search";
      const selS = searchFocused ? document.activeElement.selectionStart : null;
      const selE = searchFocused ? document.activeElement.selectionEnd : null;

      const reconUnacc = Number(state.reconcileData?.total_unaccounted_episodes || 0);
      const reconBadgeHtml = reconUnacc > 0 ? `<span class="tab-count num">${reconUnacc}</span>` : "";

      mount.innerHTML = `
        <div class="shell">
          <header class="topbar">
            <div class="topbar-left">
              <nav class="page-tabs" role="tablist" aria-label="${esc(tr.navLabel)}">
                <button class="page-tab${state.activeTab === "overview" ? " active" : ""}" id="tab-overview" role="tab" aria-selected="${state.activeTab === "overview" ? "true" : "false"}" aria-controls="panel-overview" tabindex="${state.activeTab === "overview" ? "0" : "-1"}" data-tab="overview" type="button">${ICONS.overview}<span>${esc(tr.tabOverview)}</span></button>
                <button class="page-tab${state.activeTab === "requests" ? " active" : ""}" id="tab-requests" role="tab" aria-selected="${state.activeTab === "requests" ? "true" : "false"}" aria-controls="panel-requests" tabindex="${state.activeTab === "requests" ? "0" : "-1"}" data-tab="requests" type="button">${ICONS.list}<span>${esc(tr.tabRequests)}</span><span class="tab-count num">${Number(data.requests_total) || 0}</span></button>
                <button class="page-tab${state.activeTab === "reconcile" ? " active" : ""}" id="tab-reconcile" role="tab" aria-selected="${state.activeTab === "reconcile" ? "true" : "false"}" aria-controls="panel-reconcile" tabindex="${state.activeTab === "reconcile" ? "0" : "-1"}" data-tab="reconcile" type="button">${ICONS.reconcile}<span>${esc(tr.tabReconcile)}</span>${reconBadgeHtml}</button>
                <button class="page-tab${state.activeTab === "settings" ? " active" : ""}" id="tab-settings" role="tab" aria-selected="${state.activeTab === "settings" ? "true" : "false"}" aria-controls="panel-settings" tabindex="${state.activeTab === "settings" ? "0" : "-1"}" data-tab="settings" type="button">${ICONS.settings}<span>${esc(tr.tabSettings)}</span></button>
              </nav>
              <div class="brand-inline">
                <span id="zst-badge-slot" role="status" aria-live="polite" data-zst-key="${esc(getZstBadgeKey(zst))}">${zstBadgeHtml}</span>
                <span class="brand-sub">${esc(tr.updatedAt(fmtUpdatedTime((state.activeTab === "reconcile" && state.reconcileData?.generated_at) ? state.reconcileData.generated_at : data.generated_at)))}</span>
              </div>
            </div>
            <div class="topbar-controls">
              ${sourceControlHtml}
              ${state.activeTab !== "settings" ? `<div class="seg">${periodSeg}</div>` : ""}
            </div>
          </header>
          ${state.error ? `<div class="error-banner" role="alert"><span>${esc(state.error)}</span><button class="more-btn" data-action="refresh" data-refresh-scope="data" type="button">${esc(tr.retry)}</button></div>` : ""}
          ${state.activeTab !== "settings" && state.saveState === "error" ? `<div class="error-banner" role="alert"><span>${esc(tr.settings.saveError)}${state.saveError ? `${state.lang === "zh" ? "：" : ": "}${esc(state.saveError)}` : ""}</span><button class="more-btn" data-action="dismiss-save-err" type="button" aria-label="${esc(tr.dismiss)}">×</button></div>` : ""}
          ${customBar}
          <main id="panel-${state.activeTab}" role="tabpanel" aria-labelledby="tab-${state.activeTab}">${bodyHtml}</main>
          <footer class="foot">
            <span id="foot-note">${esc(tr.footerNote(data.files || 0, sq, zst, data.sources))}</span>
          </footer>
        </div>`;

      deferredSettingsRender = false;
      if (searchFocused) {
        const inp = mount.querySelector("#usage-search");
        if (inp) {
          inp.focus();
          if (selS != null) inp.setSelectionRange(selS, selE ?? selS);
        }
      }
      bindEvents();
      if (state.activeTab === "overview") {
        observeChartStage();
        scheduleChartDraw();
      } else if (state.activeTab === "reconcile") {
        if (!state.reconcileLoading && (!state.reconcileData || state.reconcileKey !== currentReconcileReqKey()) && !state.reconcileError) {
          void fetchReconcile({ keepScroll: false });
        } else if (state.reconcileData && state.reconSubTab !== "table") {
          observeChartStage();
          scheduleChartDraw();
        } else if (chartResizeObserver) {
          chartResizeObserver.disconnect();
          chartResizeObserver = null;
        }
      } else if (chartResizeObserver) {
        chartResizeObserver.disconnect();
        chartResizeObserver = null;
      }
      // If requests view needs a server refetch or wider/shifted window (skip while settings POST is queued/in-flight to avoid duplicate fetch)
      if (state.activeTab === "requests" && !state.loading && !settingsInFlight && !queuedPatch && !queuedReset) {
        const view = getRequestView(data);
        if (needsServerRefetch(data)) {
          const refKey = `refetch|${state.period}|${state.customStart}|${state.customEnd}|${state.selectedSource}|${state.selectedModel || ""}|${state.search.trim()}`;
          if (lastWindowFetchKey !== refKey) {
            lastWindowFetchKey = refKey;
            state.page = 1;
            state.fetchOffset = 0;
            void refresh({ keepScroll: true, kind: "filter" });
          }
        } else if (view.windowMissing) {
          const win = computeFetchWindow(view.sliceStart, view.pageSize);
          const winKey = `${state.period}|${state.customStart}|${state.customEnd}|${state.selectedSource}|${state.selectedModel || ""}|${state.search.trim()}|${win.offset}|${win.limit}`;
          if (lastWindowFetchKey !== winKey) {
            lastWindowFetchKey = winKey;
            state.fetchOffset = win.offset;
            state.fetchLimit = win.limit;
            void refresh({ keepScroll: true, kind: "filter" });
          }
        } else {
          lastWindowFetchKey = "";
        }
      }
    }

    function goToPage(nextPage) {
      if (!state.data) return;
      const view = getRequestView(state.data);
      const p = Math.max(1, Math.min(view.totalPages, nextPage));
      if (p === state.page && !view.windowMissing) return;
      state.page = p;
      if (view.localFilter) {
        renderPreservingFocusAndScroll();
        return;
      }
      const sliceStart = (p - 1) * view.pageSize;
      const loadedStart = view.offset;
      const loadedEnd = view.loadedEnd;
      if (sliceStart < loadedStart || Math.min(view.totalMatched, sliceStart + view.pageSize) > loadedEnd) {
        const win = computeFetchWindow(sliceStart, view.pageSize);
        state.fetchOffset = win.offset;
        state.fetchLimit = win.limit;
        void refresh({ keepScroll: true, kind: "filter" });
      } else {
        renderPreservingFocusAndScroll();
      }
    }

    function bindEvents() {
      mount.querySelectorAll("[data-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const next = btn.getAttribute("data-tab");
          if (next && next !== state.activeTab) {
            if (next !== "requests" && searchTimer) {
              clearTimeout(searchTimer);
              searchTimer = null;
            }
            state.activeTab = next;
            if (typeof btn.focus === "function") btn.focus({ preventScroll: true });
            scheduleAutoRefresh();
            if (next === "reconcile") {
              deferredSilentRender = false;
              deferredSettingsRender = false;
              state.reconcileError = null;
              renderPreservingFocusAndScroll({ keepScroll: false });
              return;
            }
            if ((next === "overview" || next === "requests") && state.data) {
              const periodDrift = (
                state.data.period !== state.period ||
                (state.period === "custom" && (state.data.start_date !== state.customStart || state.data.end_date !== state.customEnd))
              );
              if (periodDrift) {
                state.page = 1;
                state.fetchOffset = 0;
                state.loading = true;
                deferredSilentRender = false;
                deferredSettingsRender = false;
                renderPreservingFocusAndScroll({ keepScroll: false });
                void refresh({ keepScroll: false, kind: "period" });
                return;
              }
            }
            if (next === "requests" && needsServerRefetch(state.data)) {
              const sourceDrift = Boolean(state.data && (state.data.source_filter || "") !== (state.selectedSource || ""));
              const refKey = `refetch|${state.period}|${state.customStart}|${state.customEnd}|${state.selectedSource}|${state.selectedModel || ""}|${state.search.trim()}`;
              lastWindowFetchKey = refKey;
              state.page = 1;
              state.fetchOffset = 0;
              state.loading = true;
              deferredSilentRender = false;
              deferredSettingsRender = false;
              renderPreservingFocusAndScroll({ keepScroll: false });
              void refresh({ keepScroll: false, kind: sourceDrift ? "period" : "filter" });
              return;
            }
            deferredSilentRender = false;
            deferredSettingsRender = false;
            renderPreservingFocusAndScroll({ keepScroll: false });
          }
        });
      });

      const tablistEl = mount.querySelector("[role='tablist']");
      if (tablistEl) {
        const tabOrder = ["overview", "requests", "reconcile", "settings"];
        tablistEl.addEventListener("keydown", (ev) => {
          const idx = tabOrder.indexOf(state.activeTab);
          if (idx < 0) return;
          let nextIdx = -1;
          if (ev.key === "ArrowRight") nextIdx = (idx + 1) % tabOrder.length;
          else if (ev.key === "ArrowLeft") nextIdx = (idx - 1 + tabOrder.length) % tabOrder.length;
          else if (ev.key === "Home") nextIdx = 0;
          else if (ev.key === "End") nextIdx = tabOrder.length - 1;
          if (nextIdx < 0 || nextIdx === idx) return;
          ev.preventDefault();
          const nextBtn = mount.querySelector(`[data-tab="${tabOrder[nextIdx]}"]`);
          if (nextBtn) nextBtn.click();
        });
      }

      mount.querySelectorAll("[data-period]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const p = btn.getAttribute("data-period");
          if (!p) return;
          state.period = p;
          state.rangeOpen = false;
          state.page = 1;
          state.fetchOffset = 0;
          // Immediate 0ms visual feedback on the clicked period button before network completes
          mount.querySelectorAll("[data-period]").forEach((b) => {
            const isAct = b.getAttribute("data-period") === p;
            b.classList.toggle("active", isAct);
            b.setAttribute("aria-pressed", isAct ? "true" : "false");
          });
          const custBtn = mount.querySelector("[data-action='toggle-custom']");
          if (custBtn) {
            custBtn.classList.remove("active");
            custBtn.setAttribute("aria-pressed", "false");
          }
          if (state.activeTab === "reconcile") {
            state.reconZoom = null;
            void fetchReconcile({ keepScroll: false, fresh: false });
          } else {
            void refresh({ keepScroll: false, fresh: false, kind: "period" });
          }
        });
      });

      const toggleCustom = mount.querySelector("[data-action='toggle-custom']");
      if (toggleCustom) {
        toggleCustom.addEventListener("click", () => {
          state.rangeOpen = !state.rangeOpen;
          deferredSilentRender = false;
          renderPreservingFocusAndScroll();
        });
      }

      const applyRange = () => {
        const rawS = mount.querySelector("#custom-start")?.value?.trim() || "";
        const rawE = mount.querySelector("#custom-end")?.value?.trim() || "";
        if (!rawS && !rawE) return;
        const s0 = rawS || rawE;
        const e0 = rawE || rawS;
        const [s, e] = s0 <= e0 ? [s0, e0] : [e0, s0];
        state.period = "custom";
        state.customStart = s;
        state.customEnd = e;
        state.rangeOpen = false;
        state.page = 1;
        state.fetchOffset = 0;
        if (state.activeTab === "reconcile") {
          state.reconZoom = null;
          void fetchReconcile({ keepScroll: false, fresh: false });
        } else {
          void refresh({ keepScroll: false, fresh: false, kind: "period" });
        }
      };

      const applyBtn = mount.querySelector("[data-action='range-apply']");
      if (applyBtn) applyBtn.addEventListener("click", applyRange);
      const todayBtn = mount.querySelector("[data-action='range-today']");
      if (todayBtn) {
        todayBtn.addEventListener("click", () => {
          const endEl = mount.querySelector("#custom-end");
          if (endEl) endEl.value = todayLocalIso();
          applyRange();
        });
      }
      ["#custom-start", "#custom-end"].forEach((sel) => {
        const inp = mount.querySelector(sel);
        if (inp) {
          inp.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter") {
              ev.preventDefault();
              applyRange();
            }
          });
        }
      });

      mount.querySelectorAll("[data-action='refresh']").forEach((refreshBtn) => {
        refreshBtn.addEventListener("click", () => {
          const scope = refreshBtn.getAttribute("data-refresh-scope") || (state.activeTab === "reconcile" ? "reconcile" : "data");
          if (scope === "reconcile") {
            void fetchReconcile({ keepScroll: true, fresh: true });
          } else {
            void refresh({ keepScroll: true, fresh: true, kind: "period" });
          }
        });
      });

      // Reconcile tab interactions (limit-pool pills, plan dropdown, window/ledger selector, sub-tabs, zoom reset, row expand)
      mount.querySelectorAll("[data-recon-limit]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const lid = btn.getAttribute("data-recon-limit") || "";
          if (!lid || !state.reconcileData) return;
          const pools = Array.isArray(state.reconcileData.pools) ? state.reconcileData.pools : [];
          const match = pools.find((p) => String(p.limit_id || "codex") === lid);
          if (!match) return;
          state.reconPoolKey = match.key;
          if (state.reconWindow === "credits") state.reconWindow = "";
          state.reconZoom = null;
          state.reconExpandedEp = null;
          renderPreservingFocusAndScroll({ keepScroll: true });
        });
      });
      const planSelect = mount.querySelector("[data-recon-plan]");
      if (planSelect) {
        planSelect.addEventListener("change", () => {
          const pk = planSelect.value || "";
          if (!pk) return;
          state.reconPoolKey = pk;
          if (state.reconWindow === "credits") state.reconWindow = "";
          state.reconZoom = null;
          state.reconExpandedEp = null;
          renderPreservingFocusAndScroll({ keepScroll: true });
        });
      }
      mount.querySelectorAll("[data-recon-win]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const w = btn.getAttribute("data-recon-win") || "";
          if (!w || w === state.reconWindow) return;
          state.reconWindow = w;
          state.reconZoom = null;
          state.reconExpandedEp = null;
          renderPreservingFocusAndScroll({ keepScroll: true });
        });
      });
      mount.querySelectorAll("[data-recon-subtab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const st = btn.getAttribute("data-recon-subtab") || "chart";
          if (st === state.reconSubTab) return;
          state.reconSubTab = st;
          renderPreservingFocusAndScroll({ keepScroll: true });
        });
      });
      const reconSubnavEl = mount.querySelector(".recon-subnav");
      if (reconSubnavEl) {
        const subOrder = ["chart", "table"];
        reconSubnavEl.addEventListener("keydown", (ev) => {
          const cur = state.reconSubTab === "table" ? "table" : "chart";
          const idx = subOrder.indexOf(cur);
          let nextIdx = -1;
          if (ev.key === "ArrowRight") nextIdx = (idx + 1) % subOrder.length;
          else if (ev.key === "ArrowLeft") nextIdx = (idx - 1 + subOrder.length) % subOrder.length;
          else if (ev.key === "Home") nextIdx = 0;
          else if (ev.key === "End") nextIdx = subOrder.length - 1;
          if (nextIdx < 0 || nextIdx === idx) return;
          ev.preventDefault();
          const nextBtn = mount.querySelector(`[data-recon-subtab="${subOrder[nextIdx]}"]`);
          if (nextBtn) {
            nextBtn.focus();
            nextBtn.click();
          }
        });
      }
      mount.querySelectorAll("[data-recon-scale]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const mode = btn.getAttribute("data-recon-scale");
          if ((mode !== "active" && mode !== "linear") || mode === state.xScale) return;
          state.xScale = mode;
          renderPreservingFocusAndScroll({ keepScroll: true });
        });
      });
      const reconResetBtn = mount.querySelector("[data-action='recon-zoom-reset']");
      if (reconResetBtn) {
        reconResetBtn.addEventListener("click", () => {
          state.reconZoom = null;
          renderPreservingFocusAndScroll({ keepScroll: true });
        });
      }
      mount.querySelectorAll("[data-recon-ep]").forEach((row) => {
        const toggleEp = () => {
          const k = row.getAttribute("data-recon-ep");
          if (!k) return;
          state.reconExpandedEp = state.reconExpandedEp === k ? null : k;
          renderPreservingFocusAndScroll({ keepScroll: true });
        };
        row.addEventListener("click", () => {
          if (hasActiveSelection()) return;
          toggleEp();
        });
        row.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            toggleEp();
          }
        });
      });

      const dismissSaveErrBtn = mount.querySelector("[data-action='dismiss-save-err']");
      if (dismissSaveErrBtn) {
        dismissSaveErrBtn.addEventListener("click", () => {
          state.saveState = "";
          state.saveError = "";
          renderPreservingFocusAndScroll();
        });
      }

      mount.querySelectorAll("[data-metric]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.metric = btn.getAttribute("data-metric") || "ttft";
          renderPreservingFocusAndScroll();
        });
      });
      const ttftModeSel = mount.querySelector("#ttft-mode-select");
      if (ttftModeSel) {
        ttftModeSel.addEventListener("change", () => {
          state.ttftMode = ttftModeSel.value || "dual";
          renderPreservingFocusAndScroll();
        });
      }
      mount.querySelectorAll("[data-xscale]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.xScale = btn.getAttribute("data-xscale") || "active";
          renderPreservingFocusAndScroll();
        });
      });
      mount.querySelectorAll("[data-add]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.additiveMode = btn.getAttribute("data-add") || "cumulative";
          renderPreservingFocusAndScroll();
        });
      });
      mount.querySelectorAll("[data-czoom]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.cacheZoom = btn.getAttribute("data-czoom") === "1";
          renderPreservingFocusAndScroll();
        });
      });
      mount.querySelectorAll("[data-chart-type]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const next = btn.getAttribute("data-chart-type");
          if (next === "area" || next === "bar") {
            state.chartType = next;
            renderPreservingFocusAndScroll();
          }
        });
      });

      mount.querySelectorAll("[data-select-model]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const m = btn.getAttribute("data-select-model");
          state.selectedModel = state.selectedModel === m ? null : m;
          state.page = 1;
          state.fetchOffset = 0;
          renderPreservingFocusAndScroll();
        });
      });

      const tokenPieBox = mount.querySelector("#kpi-token-cell");
      if (tokenPieBox) {
        const pieSlices = [...tokenPieBox.querySelectorAll(".token-pie-slice")];
        const pieRows = [...tokenPieBox.querySelectorAll(".token-pie-leg-row")];
        if (pieRows.length) {
          const setPieActive = (idx) => {
            pieSlices.forEach((el) => {
              const match = idx != null && el.getAttribute("data-pie-idx") === String(idx);
              el.classList.toggle("is-active", match);
              el.classList.toggle("is-dim", idx != null && !match);
            });
            pieRows.forEach((el) => {
              const match = idx != null && el.getAttribute("data-pie-idx") === String(idx);
              el.classList.toggle("is-active", match);
            });
          };
          const showPieTip = (idx, x, y) => {
            const row = pieRows.find((r) => r.getAttribute("data-pie-idx") === String(idx));
            if (!row) return;
            const label = row.getAttribute("data-pie-label") || "";
            const val = row.getAttribute("data-pie-val") || "";
            const pctText = row.getAttribute("data-pie-pct") || "";
            const color = row.getAttribute("data-pie-color") || "#10b981";
            showTooltip(
              `<div class="tip-title"><span><span class="swatch" style="background:${color};margin-right:5px"></span>${esc(label)}</span><span class="tip-val num">${esc(pctText)}</span></div>` +
              `<div class="tip-row"><span class="tip-name">${esc(t().metrics.tokens)}</span><span class="tip-val num">${esc(val)}</span></div>`,
              x,
              y
            );
          };
          clearPieActive = () => setPieActive(null);
          [...pieSlices, ...pieRows].forEach((el) => {
            const idx = el.getAttribute("data-pie-idx");
            el.addEventListener("mouseenter", (ev) => {
              isChartHovered = true;
              setPieActive(idx);
              showPieTip(idx, ev.clientX, ev.clientY);
            });
            el.addEventListener("mousemove", (ev) => {
              isChartHovered = true;
              showPieTip(idx, ev.clientX, ev.clientY);
            });
            el.addEventListener("mouseleave", () => {
              if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
            });
          });
          pieRows.forEach((row) => {
            const idx = row.getAttribute("data-pie-idx");
            row.addEventListener("focus", () => {
              const r = row.getBoundingClientRect();
              isChartHovered = true;
              setPieActive(idx);
              showPieTip(idx, r.right, r.top);
            });
            row.addEventListener("blur", () => {
              if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
            });
          });
        }
      }

      mount.querySelectorAll("[data-heat-day]").forEach((cell) => {
        const showHeatTip = (x, y) => {
          isChartHovered = true;
          const tr = t();
          const d = cell.getAttribute("data-heat-day");
          const rq = cell.getAttribute("data-heat-req");
          const tk = Number(cell.getAttribute("data-heat-tok") || 0);
          const cs = Number(cell.getAttribute("data-heat-cost") || 0);
          showTooltip(
            `<div class="tip-title"><span>${esc(d)}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(tr.metrics.requests)}</span><span class="tip-val num">${esc(rq)}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(tr.metrics.tokens)}</span><span class="tip-val num">${esc(compact(tk))}</span></div>` +
            `<div class="tip-row"><span class="tip-name">${esc(tr.metrics.cost)}</span><span class="tip-val num">${esc(money(cs))}</span></div>`,
            x, y
          );
        };
        const dismissHeatTip = () => {
          if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
        };
        cell.addEventListener("mouseenter", (ev) => showHeatTip(ev.clientX, ev.clientY));
        cell.addEventListener("mouseleave", dismissHeatTip);
        cell.addEventListener("focus", () => {
          const r = cell.getBoundingClientRect();
          showHeatTip(r.right, r.top);
        });
        cell.addEventListener("blur", dismissHeatTip);
        cell.addEventListener("click", () => {
          const d = cell.getAttribute("data-heat-day");
          if (!d) return;
          state.period = "custom";
          state.customStart = d;
          state.customEnd = d;
          state.rangeOpen = false;
          state.page = 1;
          state.fetchOffset = 0;
          void refresh({ keepScroll: false, fresh: false, kind: "period" });
        });
      });

      mount.querySelectorAll("[data-req-model]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const m = btn.getAttribute("data-req-model") || null;
          state.selectedModel = m;
          state.page = 1;
          state.fetchOffset = 0;
          if (needsServerRefetch(state.data)) void refresh({ keepScroll: false, kind: "filter" });
          else { cancelObsoleteInflight(); renderPreservingFocusAndScroll(); }
        });
      });

      const clearMod = mount.querySelector("[data-clear-model]");
      if (clearMod) {
        clearMod.addEventListener("click", () => {
          state.selectedModel = null;
          state.page = 1;
          state.fetchOffset = 0;
          if (state.activeTab === "requests" && needsServerRefetch(state.data)) void refresh({ keepScroll: false, kind: "filter" });
          else { cancelObsoleteInflight(); renderPreservingFocusAndScroll(); }
        });
      }

      const searchEl = mount.querySelector("#usage-search");
      if (searchEl) {
        const applySearch = (val) => {
          state.search = typeof val === "string" ? val : searchEl.value;
          state.page = 1;
          state.fetchOffset = 0;
          clearTimeout(searchTimer);
          searchTimer = null;
          if (needsServerRefetch(state.data)) {
            searchTimer = setTimeout(() => { searchTimer = null; void refresh({ keepScroll: true, kind: "filter" }); }, 180);
          } else {
            cancelObsoleteInflight();
            render();
          }
        };
        searchEl.addEventListener("compositionstart", () => { searchComposing = true; });
        searchEl.addEventListener("compositionend", () => {
          searchComposing = false;
          const committed = searchEl.value;
          if (pendingSearchRender) {
            pendingSearchRender = false;
            state.search = committed;
            render();
            const freshEl = mount.querySelector("#usage-search");
            if (freshEl) {
              freshEl.focus();
              freshEl.setSelectionRange(freshEl.value.length, freshEl.value.length);
            }
          }
          applySearch(committed);
        });
        searchEl.addEventListener("input", (ev) => {
          if (searchComposing || ev.isComposing) return;
          applySearch(searchEl.value);
        });
        searchEl.addEventListener("keydown", (ev) => {
          if (ev.key === "Escape" && !ev.isComposing && !searchComposing) searchEl.blur();
        });
        searchEl.addEventListener("blur", () => {
          setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
        });
      }

      mount.querySelectorAll("[data-row-key]").forEach((row) => {
        const toggleRow = () => {
          const k = row.getAttribute("data-row-key");
          state.expandedRow = state.expandedRow === k ? null : k;
          renderPreservingFocusAndScroll();
        };
        row.addEventListener("click", () => {
          if (hasActiveSelection()) return;
          toggleRow();
        });
        row.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            toggleRow();
          }
        });
      });

      mount.querySelectorAll("[data-page]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const p = Number(btn.getAttribute("data-page"));
          if (Number.isFinite(p) && p >= 1) goToPage(p);
        });
      });

      const bindRowsInput = (el) => {
        if (!el) return;
        const commit = (fromEnter = false) => {
          const v = parseRowsInput(el.value);
          el.value = String(v);
          if (v !== state.settings.rows_per_page) {
            saveSettingsPatch({ rows_per_page: v }, { forceRender: !pointerDownInMount });
          } else if (fromEnter) {
            el.blur();
          }
        };
        el.addEventListener("change", () => {
          // If change fired because the user clicked another button inside mount, wait until click completes before full DOM rebuild
          if (pointerDownInMount) {
            const v = parseRowsInput(el.value);
            el.value = String(v);
            if (v !== state.settings.rows_per_page) {
              saveSettingsPatch({ rows_per_page: v }, { forceRender: false });
            }
          } else {
            commit(false);
          }
        });
        el.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter") {
            ev.preventDefault();
            el.blur();
            commit(true);
          }
        });
      };
      bindRowsInput(mount.querySelector("#req-page-size"));
      bindRowsInput(mount.querySelector("#setting-rows"));

      mount.querySelectorAll("[data-toggle]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const key = btn.getAttribute("data-toggle");
          if (key) saveSettingsPatch({ [key]: !state.settings[key] }, { forceRender: true });
        });
      });

      mount.querySelectorAll("[data-set]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const key = btn.getAttribute("data-set");
          const raw = btn.getAttribute("data-val");
          if (!key) return;
          const val = (key === "rows_per_page" || key === "auto_refresh_sec") ? Number(raw) : raw;
          if (state.settings[key] !== val) saveSettingsPatch({ [key]: val }, { forceRender: true });
        });
      });

      const sourceSel = mount.querySelector("#source-select");
      if (sourceSel) {
        sourceSel.addEventListener("change", () => {
          const sid = sourceSel.value || "";
          const renderedSource = state.data ? (state.data.source_filter || "") : state.selectedSource;
          if (sid === state.selectedSource && sid === renderedSource) return;
          state.selectedSource = sid;
          state.page = 1;
          state.fetchOffset = 0;
          void refresh({ keepScroll: false, fresh: false, kind: "period" });
        });
      }

      mount.querySelectorAll("[data-extra-toggle]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const idx = Number(btn.getAttribute("data-extra-toggle"));
          const cur = Array.isArray(state.settings.extra_codex_homes) ? state.settings.extra_codex_homes : [];
          if (!Number.isInteger(idx) || idx < 0 || idx >= cur.length) return;
          const next = cur.map((x, i) => (i === idx ? { ...x, enabled: !x.enabled } : { ...x }));
          state.extraDirError = "";
          saveSettingsPatch({ extra_codex_homes: next }, { forceRender: true });
        });
      });

      mount.querySelectorAll("[data-extra-remove]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const idx = Number(btn.getAttribute("data-extra-remove"));
          const cur = Array.isArray(state.settings.extra_codex_homes) ? state.settings.extra_codex_homes : [];
          if (!Number.isInteger(idx) || idx < 0 || idx >= cur.length) return;
          const next = cur.filter((_, i) => i !== idx).map((x) => ({ ...x }));
          state.extraDirError = "";
          saveSettingsPatch({ extra_codex_homes: next }, { forceRender: true });
        });
      });

      const extraPathEl = mount.querySelector("#extra-dir-path");
      const extraLabelEl = mount.querySelector("#extra-dir-label");
      const addExtraBtn = mount.querySelector("[data-action='add-extra-dir']");
      if (extraPathEl) {
        extraPathEl.addEventListener("input", () => {
          state.newExtraPath = extraPathEl.value;
          if (state.extraDirError) state.extraDirError = "";
        });
      }
      if (extraLabelEl) {
        extraLabelEl.addEventListener("input", () => {
          state.newExtraLabel = extraLabelEl.value;
        });
      }
      const commitAddExtraDir = () => {
        const st = t().settings;
        const rawPath = (extraPathEl ? extraPathEl.value : state.newExtraPath).trim();
        const rawLabel = (extraLabelEl ? extraLabelEl.value : state.newExtraLabel).trim().slice(0, 48);
        const cur = Array.isArray(state.settings.extra_codex_homes) ? state.settings.extra_codex_homes : [];
        if (cur.length >= 16) {
          state.extraDirError = st.addDirLimit;
          renderPreservingFocusAndScroll();
          return;
        }
        const isAbs = rawPath.startsWith("/") || rawPath.startsWith("~/") || /^[A-Za-z]:[/\\]/.test(rawPath);
        const cleanNorm = rawPath.replace(/\/+$/, "");
        if (!rawPath || !isAbs || !cleanNorm || cleanNorm === "~" || /[\x00-\x1f\x7f]/.test(rawPath)) {
          state.extraDirError = st.addDirInvalid;
          renderPreservingFocusAndScroll();
          return;
        }
        if (cur.some((x) => String(x.path || "").replace(/\/+$/, "") === cleanNorm)) {
          state.extraDirError = st.addDirDup;
          renderPreservingFocusAndScroll();
          return;
        }
        const next = [...cur.map((x) => ({ ...x })), { path: cleanNorm, label: rawLabel, enabled: true }];
        state.newExtraPath = "";
        state.newExtraLabel = "";
        state.extraDirError = "";
        saveSettingsPatch({ extra_codex_homes: next }, { forceRender: true });
      };
      if (addExtraBtn) addExtraBtn.addEventListener("click", commitAddExtraDir);
      [extraPathEl, extraLabelEl].forEach((el) => {
        if (!el) return;
        el.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" && !ev.isComposing) {
            ev.preventDefault();
            commitAddExtraDir();
          }
        });
      });

      const resetBtn = mount.querySelector("[data-action='reset-settings']");
      if (resetBtn) resetBtn.addEventListener("click", () => { saveSettingsPatch({}, { reset: true, forceRender: true }); });
    }

    // Keyboard pagination (safe against Cmd/Alt/Ctrl/Shift shortcuts, tablist/table scroll, and boundary no-ops)
    window.addEventListener("keydown", (ev) => {
      if (ev.metaKey || ev.ctrlKey || ev.altKey || ev.shiftKey) return;
      if (state.activeTab !== "requests" || !state.data || isEditableFocused() || ev.isComposing) return;
      const active = document.activeElement;
      if (active && typeof active.closest === "function" && active.closest("[role='tablist'], .table-scroll, [role='switch']")) {
        return;
      }
      const view = getRequestView(state.data);
      if (ev.key === "ArrowLeft" && state.page > 1) {
        ev.preventDefault();
        goToPage(state.page - 1);
      } else if (ev.key === "ArrowRight" && state.page < view.totalPages) {
        ev.preventDefault();
        goToPage(state.page + 1);
      }
    });
    if (typeof ResizeObserver !== "function") {
      window.addEventListener("resize", () => {
        if ((state.activeTab === "overview" && state.data) || (state.activeTab === "reconcile" && state.reconcileData)) {
          scheduleChartDraw();
        }
      });
    }
    mount.addEventListener("pointerdown", (ev) => {
      // Only guard primary button (right-click contextmenu never fires pointerup or focus on macOS)
      if (ev.pointerType === "mouse" && ev.button !== 0) return;
      const isSelectTarget = Boolean(ev.target && String(ev.target.tagName || "").toUpperCase() === "SELECT");
      if (isSelectTarget) {
        // Native macOS <select> popups swallow pointerup; track via selectInteracting instead of pointerDownInMount
        selectInteracting = true;
        selectInteractAt = Date.now();
        armSelectInteractFallback(6000);
      } else {
        if (selectInteracting) clearSelectInteracting(true);
        pointerDownInMount = true;
      }
      if (!windowFocused && typeof document.hasFocus === "function" && document.hasFocus()) {
        windowFocused = true;
      }
      if (bgPaused) {
        pendingPointerResume = !isSelectTarget;
        syncBackgroundPollState({ fromResume: true, deferSilentRefresh: true });
      } else if (!windowFocused) {
        extendVisibleGrace();
      }
    }, true);
    mount.addEventListener("keydown", (ev) => {
      if (!ev.target || String(ev.target.tagName || "").toUpperCase() !== "SELECT") return;
      if (ev.key === " " || ev.key === "Enter" || ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        selectInteracting = true;
        selectInteractAt = Date.now();
        armSelectInteractFallback(6000);
      } else if (ev.key === "Escape") {
        clearSelectInteracting(true);
      }
    }, true);
    mount.addEventListener("change", (ev) => {
      if (ev.target && String(ev.target.tagName || "").toUpperCase() === "SELECT") {
        pointerDownInMount = false;
        clearSelectInteracting(true);
      }
    }, true);
    mount.addEventListener("blur", (ev) => {
      if (ev.target && String(ev.target.tagName || "").toUpperCase() === "SELECT") {
        clearSelectInteracting(true);
      }
    }, true);
    const bumpPassiveActivity = () => {
      if (document.hidden || !mountVisible) return;
      const now = Date.now();
      if (bgPaused) {
        lastActivityGraceBumpAt = now;
        extendVisibleGrace({ allowResume: true });
      } else if (!windowFocused && now - lastActivityGraceBumpAt >= 5000) {
        lastActivityGraceBumpAt = now;
        extendVisibleGrace();
      }
    };
    mount.addEventListener("wheel", bumpPassiveActivity, { passive: true });
    mount.addEventListener("pointermove", () => {
      // Ignore residual pointermove right after opening <select>; once popup closes (>400ms), clear guard
      if (selectInteracting && (Date.now() - selectInteractAt) > 400) clearSelectInteracting(true);
      bumpPassiveActivity();
    }, { passive: true });
    // Dismiss pinned touch chart tooltip when tapping anywhere outside the overlay canvas, then flush deferred silent render
    window.addEventListener("pointerdown", (ev) => {
      if (selectInteracting && String(ev.target?.tagName || "").toUpperCase() !== "SELECT") {
        clearSelectInteracting(true);
      }
      if (tooltipEl && tooltipEl.style.display === "block" && ev.target?.id !== "c-over" && ev.target?.id !== "recon-over") {
        if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
      }
    }, true);
    const onPointerRelease = () => {
      const hadPointerResume = pendingPointerResume;
      pendingPointerResume = false;
      if (!pointerDownInMount && !hadPointerResume) return;
      pointerDownInMount = false;
      setTimeout(() => {
        flushDeferredSilentRenderSoon();
        if (
          hadPointerResume &&
          !state.loading &&
          !silentInFlight &&
          !state.reconcileLoading &&
          !reconcileSilentInFlight &&
          !settingsInFlight &&
          !state.rangeOpen &&
          !isEditableFocused() &&
          !searchTimer &&
          state.activeTab !== "settings" &&
          state.data
        ) {
          const autoSec = Number(state.settings.auto_refresh_sec || 0);
          const isZstIndexing = Boolean(state.data?.zst?.indexing && state.data.zst.pending_files > 0);
          const isReconIndexing = Boolean(state.activeTab === "reconcile" && state.reconcileData?.timeline_status?.indexing && state.reconcileData.timeline_status.pending_files > 0);
          if (autoSec > 0 || isZstIndexing || isReconIndexing) {
            if (state.activeTab === "reconcile") {
              void fetchReconcile({ silent: true, keepScroll: true });
            } else {
              void refresh({ silent: true, keepScroll: true, kind: "silent" });
            }
          }
        }
      }, 0);
    };
    window.addEventListener("pointerup", onPointerRelease, true);
    window.addEventListener("pointercancel", onPointerRelease, true);
    window.addEventListener("contextmenu", onPointerRelease, true);
    window.addEventListener("dragstart", onPointerRelease, true);
    window.addEventListener("blur", () => {
      reconBrushDragging = false;
      clearSelectInteracting(false);
      onPointerRelease();
      windowFocused = false;
      bgGraceUntil = !document.hidden && mountVisible ? Date.now() + BG_POLL_PAUSE_MS : 0;
      syncBackgroundPollState();
    });
    window.addEventListener("focus", () => {
      windowFocused = true;
      syncBackgroundPollState({ fromResume: true });
    });
    if (typeof IntersectionObserver === "function") {
      try {
        const io = new IntersectionObserver((entries) => {
          const ent = entries && entries[entries.length - 1];
          if (!ent) return;
          const vis = Boolean(ent.isIntersecting);
          if (vis !== mountVisible) {
            mountVisible = vis;
            syncBackgroundPollState({ fromResume: vis });
          }
        }, { threshold: 0 });
        io.observe(mount);
      } catch {}
    }
    document.addEventListener("selectionchange", () => {
      if ((deferredSilentRender || deferredSettingsRender) && !pointerDownInMount && !hasActiveSelection()) {
        setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
      }
    });
    mount.addEventListener("focusout", (ev) => {
      if (ev.target && String(ev.target.tagName || "").toUpperCase() === "SELECT") {
        clearSelectInteracting(false);
      }
      setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
    });
    window.addEventListener("scroll", () => {
      if (hideTooltip()) setTimeout(() => { flushDeferredSilentRenderSoon(); }, 0);
    }, { passive: true });
    if (window.matchMedia) {
      const mql = window.matchMedia("(prefers-color-scheme: dark)");
      const onThemeChange = () => {
        if (!state.themeOverride && state.data) renderPreservingFocusAndScroll();
      };
      if (typeof mql.addEventListener === "function") mql.addEventListener("change", onThemeChange);
      else if (typeof mql.addListener === "function") mql.addListener(onThemeChange);
    }
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        reconBrushDragging = false;
        clearSelectInteracting(false);
      }
      syncBackgroundPollState({ fromResume: !document.hidden });
    });
    if (!windowFocused || document.hidden || !mountVisible) {
      syncBackgroundPollState();
    }

    if (window.__BOOT_DATA__) {
      state.data = window.__BOOT_DATA__;
      state.latencyMs = Number(window.__BOOT_MS__) || 1;
      try { delete window.__BOOT_DATA__; } catch {}
      try { delete window.__BOOT_MS__; } catch {}
      lastDataFp = computeDataFingerprint(state.data);
      if (state.data.settings) {
        state.settingsHydrated = true;
        lastConfirmedSettings = { ...defaultSettings, ...state.data.settings };
        applySettings(state.data.settings, true);
      }
      if (state.data.period && state.period === "default") state.period = state.data.period;
      if (state.data.period === "custom") {
        if (state.data.start_date) state.customStart = state.data.start_date;
        if (state.data.end_date) state.customEnd = state.data.end_date;
      }
      render();
      scheduleAutoRefresh();
    } else {
      syncDocumentMeta();
      render();
      // Do NOT pass fresh=1 on cold boot so initial fetch coalesces with any in-flight SSR query
      void refresh({ keepScroll: false, fresh: false, kind: "period" });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootApp);
  } else {
    bootApp();
  }
})();

(() => {
  "use strict";

  const I18N = {
    zh: {
      title: "Codex GPT 观测",
      navLabel: "主导航",
      tabOverview: "概览",
      tabRequests: "请求明细",
      tabSettings: "设置",
      modeExact: "WAL 安全精确",
      modePlain: "纯文本零 SQLite",
      modeRollout: "会话估算模式",
      modeFallback: "SQLite 回退纯文本",
      updatedAt: (t, ms) => `更新于 ${t}${ms != null ? ` · ${ms}ms` : ""}`,
      loading: "正在只读解析本机 Codex 会话…",
      refresh: "刷新",
      retry: "重试",
      themeToggle: "切换浅色/深色主题",
      reqUnit: "次请求",
      ptsUnit: "个样本",
      p95Clipped: "P95 裁顶",
      bucketCalls: "桶内请求数",
      perCallAvg: "单次均值",
      periods: { "1h": "近 1 小时", today: "今天", "7d": "近 7 天", "30d": "近 30 天", all: "全部", custom: "自定义" },
      rangeStart: "起始",
      rangeEnd: "截止",
      rangeApply: "应用",
      rangeToToday: "至今日",
      allModels: "全部模型",
      kpi: {
        ttft: "平均首字耗时 (TTFT)",
        ttftSub: (exact, roll, cov) => `精确日志 ${exact} · 会话估算 ${roll} · 覆盖 ${cov}`,
        p50: "中位数 P50",
        p95: "P95 慢尾",
        ansTtft: "正文首字均值",
        thinkAvg: "思考均值",
        speedTitle: "真实解码速度",
        speedSub: (dur, hit, n) => `平均总耗时 ${dur} · 缓存命中 ${hit} · ${n} 次稳态测速`,
        mixTitle: "Token 构成与费用",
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
        heatmapTitle: "近 12 周活跃",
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
        priority: "优先 (Priority)",
        fast: "极速 (Fast)",
        ultrafast: "超极速 (Ultrafast)",
        flex: "弹性 (Flex)",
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
        sqliteStatus: (sq) => {
          if (!sq || sq.mode === "disabled") return { cls: "", txt: "当前模式：纯文本零 SQLite（仅读取 rollout-*.jsonl）" };
          if (sq.last_error) return { cls: "warn", txt: `SQLite 读取异常（已自动回退纯文本）：${sq.last_error}` };
          if (sq.mode === "missing") return { cls: "", txt: "未检测到 ~/.codex/logs_<N>.sqlite，当前自动使用 rollout-*.jsonl" };
          const tag = sq.mode === "immutable_ro" ? "immutable=1 纯只读（Codex 未运行）" : "WAL 短连接只读增量（读完立即关闭不占锁）";
          return { cls: "ok", txt: `已连接 · ${tag} · 已缓存 ${sq.spans_cached || 0} 笔精确计时` };
        },
        archivedLabel: "包含已归档会话（archived_sessions）",
        archivedDesc: "同时只读扫描 ~/.codex/archived_sessions 目录中的历史 JSONL 记录",
        quotaLabel: "显示官方剩余额度",
        quotaDesc: "直接读取 rollout-*.jsonl 中内嵌的 rate_limits 剩余比例与重置倒计时（零网络请求、零外部 CLI）",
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
      footerNote: (files, sq) => {
        const mode = sq?.mode || "disabled";
        const modeText = mode === "disabled"
          ? "纯文本零 SQLite 模式"
          : sq?.last_error
            ? "SQLite 回退纯文本模式"
            : mode === "missing"
              ? "纯文本会话估算模式"
              : "WAL 安全只读增强";
        return `只读解析 ${files} 个本机 Codex 会话文件 · ${modeText} · 零对话内容存储 · 费用为本地参考估算`;
      },
    },
    en: {
      title: "Codex GPT Telemetry",
      navLabel: "Main navigation",
      tabOverview: "Overview",
      tabRequests: "Requests",
      tabSettings: "Settings",
      modeExact: "WAL-Safe Exact",
      modePlain: "Plaintext Only",
      modeRollout: "Rollout Estimate",
      modeFallback: "SQLite Fallback",
      updatedAt: (t, ms) => `Updated ${t}${ms != null ? ` · ${ms}ms` : ""}`,
      loading: "Reading local Codex sessions…",
      refresh: "Refresh",
      retry: "Retry",
      themeToggle: "Toggle light/dark theme",
      reqUnit: "req",
      ptsUnit: "pts",
      p95Clipped: "P95 clipped",
      bucketCalls: "Calls in slot",
      perCallAvg: "Avg / call",
      periods: { "1h": "1H", today: "Today", "7d": "7D", "30d": "30D", all: "All", custom: "Custom" },
      rangeStart: "From",
      rangeEnd: "To",
      rangeApply: "Apply",
      rangeToToday: "To Today",
      allModels: "All models",
      kpi: {
        ttft: "Avg Time to First Token",
        ttftSub: (exact, roll, cov) => `Exact log ${exact} · Rollout est. ${roll} · Coverage ${cov}`,
        p50: "Median P50",
        p95: "P95 Tail",
        ansTtft: "Avg Answer TTFT",
        thinkAvg: "Avg Thinking",
        speedTitle: "True Decode Speed",
        speedSub: (dur, hit, n) => `Avg duration ${dur} · Cache hit ${hit} · ${n} timed calls`,
        mixTitle: "Token Mix & Cost",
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
        heatmapTitle: "12W Activity",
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
        priority: "Priority",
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
        sqliteStatus: (sq) => {
          if (!sq || sq.mode === "disabled") return { cls: "", txt: "Mode: Strict Plaintext Only (zero SQLite access)" };
          if (sq.last_error) return { cls: "warn", txt: `SQLite read warning (fell back to plaintext): ${sq.last_error}` };
          if (sq.mode === "missing") return { cls: "", txt: "~/.codex/logs_<N>.sqlite not found — using rollout-*.jsonl" };
          const tag = sq.mode === "immutable_ro" ? "immutable=1 pread (Codex idle)" : "WAL short read-only incremental";
          return { cls: "ok", txt: `Active · ${tag} · ${sq.spans_cached || 0} exact spans cached` };
        },
        archivedLabel: "Include archived sessions (archived_sessions)",
        archivedDesc: "Also scan historical JSONL files under ~/.codex/archived_sessions",
        quotaLabel: "Show official quota",
        quotaDesc: "Reads rate_limits embedded inside local rollout-*.jsonl (zero network or CLI calls)",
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
      footerNote: (files, sq) => {
        const mode = sq?.mode || "disabled";
        const modeText = mode === "disabled"
          ? "Plaintext-only mode"
          : sq?.last_error
            ? "SQLite fallback mode"
            : mode === "missing"
              ? "Rollout estimate mode"
              : "WAL-safe exact mode";
        return `Read-only from ${files} local Codex sessions · ${modeText} · Zero prompt content stored · Cost is estimated`;
      },
    },
  };

  const ICONS = {
    overview: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><rect x="1.75" y="1.75" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/><rect x="9" y="1.75" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/><rect x="1.75" y="9" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/><rect x="9" y="9" width="5.25" height="5.25" rx="1.4" stroke="currentColor" stroke-width="1.4"/></svg>`,
    list: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M5.5 4h8.25M5.5 8h8.25M5.5 12h8.25" stroke="currentColor" stroke-width="1.45" stroke-linecap="round"/><circle cx="2.75" cy="4" r="1" fill="currentColor"/><circle cx="2.75" cy="8" r="1" fill="currentColor"/><circle cx="2.75" cy="12" r="1" fill="currentColor"/></svg>`,
    settings: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="2.2" stroke="currentColor" stroke-width="1.4"/><path d="M8 1.8v1.4M8 12.8v1.4M1.8 8h1.4M12.8 8h1.4M3.6 3.6l1 1M11.4 11.4l1 1M12.4 3.6l-1 1M4.6 11.4l-1 1" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>`,
    refresh: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M13.5 8a5.5 5.5 0 1 1-1.4-3.68" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><path d="M13.5 2.5v2.6h-2.6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    sun: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="3" stroke="currentColor" stroke-width="1.4"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M12.6 3.4l-1.1 1.1M4.5 11.5l-1.1 1.1" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>`,
    moon: `<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M12.8 9.9A5.4 5.4 0 0 1 6.1 3.2a5.5 5.5 0 1 0 6.7 6.7Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>`,
    search: `<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="7.2" cy="7.2" r="4.8" stroke="currentColor" stroke-width="1.4"/><path d="M11 11l3 3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>`,
    cal: `<svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true"><rect x="2" y="3" width="12" height="11" rx="2" stroke="currentColor" stroke-width="1.4"/><path d="M2 6.5h12M5.5 1.8v2.4M10.5 1.8v2.4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>`,
  };

  const PALETTE_LIGHT = ["#059669", "#4338ca", "#b45309", "#0369a1", "#7e22ce", "#be123c", "#0f766e", "#c2410c"];
  const PALETTE_DARK = ["#34d399", "#818cf8", "#fbbf24", "#38bdf8", "#c084fc", "#fb7185", "#2dd4bf", "#fb923c"];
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

  function pct(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return "0.0%";
    return `${(n * 100).toFixed(1)}%`;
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

  function filterClientRequests(reqs, selectedModel, searchText) {
    const list = Array.isArray(reqs) ? reqs : [];
    const mFilter = String(selectedModel || "").trim().toLowerCase();
    const qFilter = String(searchText || "").trim().toLowerCase();
    if (!mFilter && !qFilter) return list;
    return list.filter((r) => {
      if (!r || typeof r !== "object") return false;
      if (mFilter && String(r.model || "").toLowerCase() !== mFilter) return false;
      if (qFilter) {
        const hay = `${r.model || ""} ${r.raw_model || ""} ${r.effort || ""} ${r.service_tier || ""} ${r.session_id || ""} ${r.timing_source || ""} ${r.first_item_type || ""} ${r.call_kind || ""}`.toLowerCase();
        if (!hay.includes(qFilter)) return false;
      }
      return true;
    });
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

    const defaultSettings = {
      lang: "auto",
      default_period: "today",
      rows_per_page: 20,
      auto_refresh_sec: 10,
      default_x_scale: "active",
      default_additive_mode: "cumulative",
      semantic_colors: true,
      use_logs_sqlite: true,
      include_archived: false,
      show_quota: true,
    };

    const state = {
      lang: hostLang,
      themeOverride: initialTheme,
      activeTab: "overview",
      period: params.get("period") || "default",
      customStart: params.get("start") || "",
      customEnd: params.get("end") || "",
      rangeOpen: params.get("period") === "custom",
      metric: "ttft",
      ttftMode: "dual",
      xScale: "active",
      additiveMode: "cumulative",
      cacheZoom: true,
      selectedModel: (params.get("model") || "").trim() || null,
      search: (params.get("q") || "").trim(),
      page: 1,
      fetchOffset: 0,
      fetchLimit: 250,
      expandedRow: null,
      settings: { ...defaultSettings },
      settingsHydrated: false,
      saveState: "",
      saveError: "",
      data: null,
      decodedRef: null,
      decoded: null,
      loading: false,
      error: null,
      latencyMs: null,
    };

    let lastConfirmedSettings = { ...defaultSettings };
    let fetchSeq = 0;
    let inFlightKind = ""; // "period" | "settings" | "filter" | "silent" | ""
    let searchTimer = null;
    let autoRefreshTimer = null;
    let savedBadgeTimer = null;
    let silentInFlight = false;
    let deferredSilentRender = false;
    let lastFingerprint = "";
    let searchComposing = false;
    let pendingSearchRender = false;
    let tooltipEl = null;
    let chartResizeObserver = null;
    let settingsInFlight = false;
    let queuedPatch = null;
    let queuedReset = false;
    let queuedNeedsReload = false;
    let settingsSaveId = 0;
    let lastWindowFetchKey = "";

    const t = () => I18N[state.lang] || I18N.zh;

    function isDark() {
      if (state.themeOverride === "dark") return true;
      if (state.themeOverride === "light") return false;
      return Boolean(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    }

    function hashColor(name) {
      const dark = isDark();
      const s = String(name || "");
      if (s.includes("6.3-astra")) return dark ? "#34d399" : "#059669";
      if (s.includes("6.2-sol")) return dark ? "#818cf8" : "#4338ca";
      if (s.includes("6.2-astra") || s.includes("6-astra")) return dark ? "#38bdf8" : "#0369a1";
      if (s.includes("sol")) return dark ? "#a5b4fc" : "#4f46e5";
      if (s.includes("terra")) return dark ? "#fbbf24" : "#b45309";
      if (s.includes("luna") || s.includes("mini")) return dark ? "#c084fc" : "#7e22ce";
      let h = 0;
      for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
      const pal = dark ? PALETTE_DARK : PALETTE_LIGHT;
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
      if (tooltipEl) tooltipEl.style.display = "none";
    }

    function isEditableFocused() {
      const el = document.activeElement;
      if (!el) return false;
      const tag = (el.tagName || "").toUpperCase();
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || Boolean(el.isContentEditable);
    }

    function getDecoded(data) {
      if (!data || !data.series) return null;
      if (state.decodedRef !== data.series) {
        state.decodedRef = data.series;
        state.decoded = decodeSeries(data.series);
      }
      return state.decoded;
    }

    function computeFingerprint(d) {
      if (!d) return "";
      const tot = d.totals || {};
      return JSON.stringify([
        d.period, d.start_date, d.end_date, d.files, d.requests_total, d.requests_matched, d.requests_offset,
        d.requests_filter?.model, d.requests_filter?.q,
        tot.requests, tot.tokens, tot.avg_ttft_ms, tot.avg_speed, tot.cost,
        d.sqlite?.mode, d.sqlite?.last_id, d.sqlite?.last_error, d.quota?.updated_ms, d.settings,
      ]);
    }

    function applySettings(s, isFirst = false) {
      if (!s || typeof s !== "object") return;
      state.settings = { ...state.settings, ...s };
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

    function scheduleAutoRefresh() {
      clearTimeout(autoRefreshTimer);
      autoRefreshTimer = null;
      if (document.hidden) return;
      const sec = Number(state.settings.auto_refresh_sec || 0);
      if (sec <= 0) return;
      autoRefreshTimer = setTimeout(() => {
        autoRefreshTimer = null;
        if (
          !document.hidden &&
          state.activeTab !== "settings" &&
          !state.loading &&
          !silentInFlight &&
          !settingsInFlight &&
          !state.rangeOpen &&
          !isEditableFocused() &&
          !searchTimer
        ) {
          void refresh({ silent: true, keepScroll: true, kind: "silent" });
        } else {
          scheduleAutoRefresh();
        }
      }, sec * 1000);
    }

    function canFilterLocally(data) {
      if (!data) return false;
      const rf = data.requests_filter || { model: "", q: "" };
      const total = data.requests_total ?? 0;
      const loaded = (data.requests || []).length;
      return !rf.model && !rf.q && (data.requests_offset || 0) === 0 && loaded >= total;
    }

    function getRequestView(data) {
      const allReqs = data?.requests || [];
      const pageSize = Math.max(1, Math.min(500, Number(state.settings.rows_per_page || 20)));
      const wantModel = state.selectedModel || "";
      const wantQ = state.search.trim();
      const localFilter = canFilterLocally(data);
      const list = localFilter ? filterClientRequests(allReqs, wantModel, wantQ) : allReqs;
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
        state.loading = false;
        silentInFlight = false;
        inFlightKind = "";
      }
    }

    async function refresh({ silent = false, keepScroll = true, fresh = false, kind = "filter" } = {}) {
      const seq = ++fetchSeq;
      inFlightKind = silent ? "silent" : kind;
      if (silent) {
        silentInFlight = true;
      } else {
        clearTimeout(searchTimer);
        searchTimer = null;
        silentInFlight = false;
        state.loading = true;
        state.error = null;
        const btn = mount.querySelector("[data-action='refresh']");
        if (btn) btn.classList.add("spinning");
      }
      const t0 = performance.now();
      const qs = new URLSearchParams();
      qs.set("period", state.period);
      if (state.period === "custom" && state.customStart) qs.set("start", state.customStart);
      if (state.period === "custom" && state.customEnd) qs.set("end", state.customEnd);
      if (state.selectedModel) qs.set("model", state.selectedModel);
      if (state.search.trim()) qs.set("q", state.search.trim());
      qs.set("limit", String(state.fetchLimit));
      if (state.fetchOffset > 0) qs.set("offset", String(state.fetchOffset));
      if (fresh) qs.set("fresh", "1");

      try {
        const reqUrl = `api/data?${qs.toString()}`;
        const reqInit = { cache: "no-store", headers: authHeaders() };
        let resp;
        try {
          resp = await fetch(reqUrl, reqInit);
        } catch (netErr) {
          if (seq !== fetchSeq) return;
          const msg = String(netErr && netErr.message ? netErr.message : netErr);
          if (/load failed|failed to fetch|networkerror|fetch failed/i.test(msg)) {
            await new Promise((r) => setTimeout(r, 600));
            if (seq !== fetchSeq) return;
            resp = await fetch(reqUrl, reqInit);
          } else {
            throw netErr;
          }
        }
        const payload = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(payload.error || `HTTP ${resp.status}`);
        if (seq !== fetchSeq) return;
        const nextFp = computeFingerprint(payload);
        const unchanged = silent && !state.error && Boolean(state.data) && nextFp === lastFingerprint;
        state.data = payload;
        lastFingerprint = nextFp;
        state.latencyMs = Math.max(1, Math.round(performance.now() - t0));
        state.loading = false;
        silentInFlight = false;
        inFlightKind = "";
        state.error = null;

        if (!state.settingsHydrated && payload.settings) {
          state.settingsHydrated = true;
          lastConfirmedSettings = { ...defaultSettings, ...payload.settings };
          applySettings(payload.settings, true);
        } else if (payload.settings && !settingsInFlight && state.saveState !== "saving") {
          lastConfirmedSettings = { ...defaultSettings, ...payload.settings };
          applySettings(payload.settings, false);
        }
        if (payload.period && state.period === "default") state.period = payload.period;
        if (payload.period === "custom") {
          if (payload.start_date) state.customStart = payload.start_date;
          if (payload.end_date) state.customEnd = payload.end_date;
        }
        if (unchanged) {
          const sub = mount.querySelector(".brand-sub");
          if (sub) sub.textContent = t().updatedAt(fmtUpdatedTime(payload.generated_at), state.latencyMs);
          scheduleAutoRefresh();
          return;
        }
        // Guard silent poll against clobbering Settings edits, custom range picker, or active input focus
        if (silent && (state.activeTab === "settings" || state.rangeOpen || isEditableFocused())) {
          deferredSilentRender = true;
          const sub = mount.querySelector(".brand-sub");
          if (sub) sub.textContent = t().updatedAt(fmtUpdatedTime(payload.generated_at), state.latencyMs);
          scheduleAutoRefresh();
          return;
        }
        if (searchComposing && state.activeTab === "requests") {
          pendingSearchRender = true;
        } else {
          deferredSilentRender = false;
          const sy = keepScroll ? window.scrollY : 0;
          render();
          if (keepScroll && sy > 0) window.scrollTo(0, sy);
        }
        scheduleAutoRefresh();
      } catch (err) {
        if (seq !== fetchSeq) return;
        state.loading = false;
        silentInFlight = false;
        inFlightKind = "";
        if (!silent) {
          state.error = err?.message || String(err);
          render();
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
      if (el.id) return `#${el.id}`;
      const tog = el.getAttribute("data-toggle");
      if (tog) return `[data-toggle="${tog}"]`;
      const setK = el.getAttribute("data-set");
      const setV = el.getAttribute("data-val");
      if (setK && setV !== null) return `[data-set="${setK}"][data-val="${setV}"]`;
      return null;
    }

    function renderPreservingFocusAndScroll() {
      const sy = window.scrollY;
      const focusSel = captureFocusTarget();
      render();
      if (sy > 0) window.scrollTo(0, sy);
      if (focusSel) {
        const nextEl = mount.querySelector(focusSel);
        if (nextEl && typeof nextEl.focus === "function") nextEl.focus({ preventScroll: true });
      }
    }

    async function flushSettingsQueue() {
      if (settingsInFlight) return;
      settingsInFlight = true;
      let batchNeedsReload = false;
      let batchHadRowsChange = false;
      try {
        while (queuedReset || queuedPatch) {
          const isReset = queuedReset;
          const patchToSend = isReset ? {} : { ...queuedPatch };
          if (queuedNeedsReload) batchNeedsReload = true;
          if (isReset || patchToSend.rows_per_page !== undefined) batchHadRowsChange = true;
          queuedReset = false;
          queuedPatch = null;
          queuedNeedsReload = false;

          const body = isReset ? { reset: true } : patchToSend;
          const resp = await fetch("api/settings", {
            method: "POST",
            headers: authHeaders({ "Content-Type": "application/json; charset=utf-8" }),
            body: JSON.stringify(body),
          });
          const saved = await resp.json().catch(() => ({}));
          if (!resp.ok) throw new Error(saved.error || `HTTP ${resp.status}`);

          lastConfirmedSettings = { ...defaultSettings, ...saved };
          // Only overwrite state.settings when no newer optimistic edit is queued behind this request
          if (!queuedReset && !queuedPatch) {
            applySettings(saved, isReset);
          }
        }
        const myId = ++settingsSaveId;
        state.saveState = "saved";
        state.saveError = "";
        if (batchHadRowsChange) {
          state.page = 1;
          state.fetchOffset = 0;
          state.fetchLimit = Math.max(250, Number(state.settings.rows_per_page || 20) * 2);
        }
        if (state.activeTab === "settings") {
          renderPreservingFocusAndScroll();
        } else if (batchHadRowsChange && state.activeTab === "requests") {
          const view = getRequestView(state.data);
          if (view.windowMissing) {
            void refresh({ keepScroll: true, kind: "settings" });
          } else {
            renderPreservingFocusAndScroll();
          }
        }
        if (batchNeedsReload) {
          void refresh({ keepScroll: true, fresh: true, kind: "settings" });
        }
        clearTimeout(savedBadgeTimer);
        savedBadgeTimer = setTimeout(() => {
          if (myId === settingsSaveId && state.saveState === "saved") {
            state.saveState = "";
            if (!updateSaveBadgeInPlace() && !isEditableFocused() && state.activeTab === "settings") {
              renderPreservingFocusAndScroll();
            }
          }
        }, 2000);
      } catch (err) {
        queuedReset = false;
        queuedPatch = null;
        queuedNeedsReload = false;
        // Rollback optimistic UI state to last server-confirmed settings
        applySettings(lastConfirmedSettings, false);
        state.saveState = "error";
        state.saveError = err?.message || String(err);
        renderPreservingFocusAndScroll();
      } finally {
        settingsInFlight = false;
      }
    }

    function saveSettingsPatch(patch, { reset = false, forceRender = false } = {}) {
      const needsDataReload = Boolean(
        reset ||
        (patch && (patch.use_logs_sqlite !== undefined || patch.include_archived !== undefined || patch.show_quota !== undefined))
      );
      if (reset) {
        queuedReset = true;
        queuedPatch = null;
        queuedNeedsReload = true;
        applySettings(defaultSettings, true);
      } else if (patch) {
        queuedPatch = { ...(queuedPatch || {}), ...patch };
        if (needsDataReload) queuedNeedsReload = true;
        applySettings({ ...state.settings, ...patch }, false);
        if (patch.default_x_scale) state.xScale = patch.default_x_scale;
        if (patch.default_additive_mode) state.additiveMode = patch.default_additive_mode;
        if (patch.rows_per_page !== undefined) {
          state.page = 1;
          state.fetchOffset = 0;
          state.fetchLimit = Math.max(250, Number(patch.rows_per_page) * 2);
        }
      }
      state.saveState = "saving";
      state.saveError = "";
      clearTimeout(savedBadgeTimer);
      if (forceRender || !isEditableFocused()) {
        renderPreservingFocusAndScroll();
      } else {
        updateSaveBadgeInPlace();
      }
      void flushSettingsQueue();
    }

    function renderOverview(data) {
      const tr = t();
      const tot = data.totals || {};
      const models = data.models || [];
      const sq = data.sqlite || {};
      const covPct = pct(tot.ttft_coverage || 0);
      const dark = isDark();

      // Card 1: TTFT core telemetry
      const card1 = `
        <div class="kpi-cell">
          <div class="kpi-head">
            <span class="kpi-label">${esc(tr.kpi.ttft)}</span>
            <span class="kpi-pill num">${esc(covPct)}</span>
          </div>
          <div class="kpi-value accent num">${esc(fmtSec(tot.avg_ttft_ms, state.lang))}</div>
          <div class="kpi-sub num">${esc(tr.kpi.ttftSub(tot.sqlite_ttft_count || 0, tot.rollout_ttft_count || 0, covPct))}</div>
          <div class="ttft-stat-grid">
            <div class="mini-stat"><div class="mini-stat-label">${esc(tr.kpi.p50)}</div><div class="mini-stat-val num">${esc(fmtSec(tot.p50_ttft_ms, state.lang))}</div></div>
            <div class="mini-stat"><div class="mini-stat-label">${esc(tr.kpi.p95)}</div><div class="mini-stat-val num">${esc(fmtSec(tot.p95_ttft_ms, state.lang))}</div></div>
            <div class="mini-stat"><div class="mini-stat-label">${esc(tr.kpi.ansTtft)}</div><div class="mini-stat-val num">${esc(fmtSec(tot.avg_tt_answer_ms, state.lang))}</div></div>
            <div class="mini-stat"><div class="mini-stat-label">${esc(tr.kpi.thinkAvg)}</div><div class="mini-stat-val num">${esc(fmtSec(tot.avg_thinking_ms, state.lang))}</div></div>
          </div>
        </div>`;

      // Card 2: True decode speed & per-model TTFT/speed breakdown
      const miniModels = models.slice(0, 4).map((m) => `
        <button class="model-mini-row${state.selectedModel === m.model ? " active" : ""}" data-select-model="${esc(m.model)}" type="button">
          <span class="model-name-wrap">
            <span class="model-dot" style="background:${hashColor(m.model)}"></span>
            <span class="model-name-txt">${esc(m.model)}</span>
          </span>
          <span class="model-mini-metrics num">
            <span>TTFT ${esc(fmtSec(m.avg_ttft_ms, state.lang))}</span>
            <span>${esc(fmtSpeed(m.avg_speed, "decode", state.lang))}</span>
          </span>
        </button>`).join("");

      const card2 = `
        <div class="kpi-cell">
          <div class="kpi-head">
            <span class="kpi-label">${esc(tr.kpi.speedTitle)}</span>
            <span class="kpi-pill num">${esc(pct(tot.cache_hit || 0))}</span>
          </div>
          <div class="kpi-value num">${esc(fmtSpeed(tot.avg_speed, "decode", state.lang))}</div>
          <div class="kpi-sub num">${esc(tr.kpi.speedSub(fmtSec(tot.avg_duration_ms, state.lang), pct(tot.cache_hit || 0), tot.speed_count || 0))}</div>
          <div class="model-mini-list">${miniModels || `<div class="kpi-sub">${esc(tr.noData)}</div>`}</div>
        </div>`;

      // Card 3: Token Mix Donut (exact circumference normalization + cache_write slice) + Official Quota
      const slices = [
        { key: "cr", label: tr.kpi.cacheRead, val: Number(tot.cache_read || 0), color: dark ? "#34d399" : "#059669" },
        { key: "in", label: tr.kpi.uncachedIn, val: Number(tot.input_uncached || 0), color: dark ? "#818cf8" : "#4338ca" },
      ];
      if (Number(tot.cache_write || 0) > 0) {
        slices.push({ key: "cw", label: tr.kpi.cacheWrite, val: Number(tot.cache_write || 0), color: dark ? "#c084fc" : "#7e22ce" });
      }
      slices.push(
        { key: "re", label: tr.kpi.reasoning, val: Number(tot.reasoning_tokens || 0), color: dark ? "#fbbf24" : "#b45309" },
        { key: "an", label: tr.kpi.answer, val: Number(tot.answer_tokens || 0), color: dark ? "#38bdf8" : "#0369a1" }
      );
      const R = 30;
      const C = 2 * Math.PI * R;
      const activeSlices = slices.filter((s) => s.val > 0);
      const sumVal = activeSlices.reduce((acc, s) => acc + s.val, 0) || 1;
      const minPx = activeSlices.length > 1 ? Math.min(2, C / (activeSlices.length * 4)) : 0;
      const lens = activeSlices.map((s) => (s.val / sumVal) * C);
      let deficit = 0;
      let flexTotal = 0;
      for (let i = 0; i < lens.length; i++) {
        if (lens[i] < minPx) {
          deficit += minPx - lens[i];
          lens[i] = minPx;
        } else {
          flexTotal += lens[i] - minPx;
        }
      }
      if (deficit > 0 && flexTotal > 0) {
        for (let i = 0; i < lens.length; i++) {
          if (lens[i] > minPx) {
            lens[i] -= deficit * ((lens[i] - minPx) / flexTotal);
          }
        }
      }
      let offset = 0;
      const segsSvg = activeSlices.map((s, i) => {
        const len = Math.max(0, lens[i]);
        const out = `<circle cx="39" cy="39" r="${R}" fill="none" stroke="${s.color}" stroke-width="10" stroke-dasharray="${len.toFixed(2)} ${Math.max(0, C - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 39 39)"/>`;
        offset += len;
        return out;
      }).join("");
      const legHtml = slices.map((s) => `
        <div class="mix-leg-row">
          <span class="mix-leg-name"><span class="swatch" style="background:${s.color}"></span>${esc(s.label)}</span>
          <span class="mix-leg-val num">${esc(compact(s.val))}</span>
        </div>`).join("");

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

      const card3 = `
        <div class="kpi-cell">
          <div class="kpi-head">
            <span class="kpi-label">${esc(tr.kpi.mixTitle)}</span>
            <span class="kpi-pill num">${esc(tr.kpi.estCost)} ${esc(fmtAggCost(tot))}</span>
          </div>
          <div class="mix-row">
            <svg class="donut-svg" viewBox="0 0 78 78" aria-hidden="true">
              <circle cx="39" cy="39" r="${R}" fill="none" stroke="var(--surface-subtle)" stroke-width="10"/>
              ${segsSvg}
              <text x="39" y="42" text-anchor="middle" font-size="11" font-weight="700" fill="var(--text)">${esc(compact(tot.tokens || 0))}</text>
            </svg>
            <div class="mix-legend">${legHtml}</div>
          </div>
          ${quotaHtml}
        </div>`;

      // Card 4: 12-week column-major calendar heatmap
      const hmDays = data.heatmap?.days || [];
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
      const card4 = `
        <div class="kpi-cell">
          <div class="heatmap-wrap">
            <div class="kpi-head">
              <span class="kpi-label">${esc(tr.kpi.heatmapTitle)}</span>
              <span class="kpi-sub num">${esc(`${hmTotalReqs} ${tr.reqUnit}`)}</span>
            </div>
            <div class="heatmap-grid">${hmCells}</div>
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
        `<button class="seg-btn${state.metric === mk ? " active" : ""}" data-metric="${mk}" type="button">${esc(tr.metrics[mk])}</button>`
      ).join("");

      let subModeHtml = "";
      if (state.metric === "ttft") {
        subModeHtml = `<div class="seg">${["dual", "ttft", "answer", "thinking", "duration"].map((m) =>
          `<button class="seg-btn${state.ttftMode === m ? " active" : ""}" data-ttft-mode="${m}" type="button">${esc(tr.ttftModes[m])}</button>`
        ).join("")}</div>`;
      } else if (state.metric === "tokens" || state.metric === "cost") {
        subModeHtml = `<div class="seg">
          <button class="seg-btn${state.additiveMode === "cumulative" ? " active" : ""}" data-add="cumulative" type="button">${esc(tr.cumMode)}</button>
          <button class="seg-btn${state.additiveMode === "per_call" ? " active" : ""}" data-add="per_call" type="button">${esc(tr.perCallMode)}</button>
        </div>`;
      } else if (state.metric === "cache_hit") {
        subModeHtml = `<div class="seg">
          <button class="seg-btn${state.cacheZoom ? " active" : ""}" data-czoom="1" type="button">${esc(tr.cacheZoom)}</button>
          <button class="seg-btn${!state.cacheZoom ? " active" : ""}" data-czoom="0" type="button">${esc(tr.cacheLinear)}</button>
        </div>`;
      }

      const maxModTok = models.reduce((mx, m) => Math.max(mx, m.tokens || 0), 1);
      const breakdownHtml = models.length
        ? models.map((m) => {
            const share = Math.max(2, Math.round(((m.tokens || 0) / maxModTok) * 100));
            return `
              <button class="breakdown-item${state.selectedModel === m.model ? " active" : ""}" data-select-model="${esc(m.model)}" type="button">
                <div class="breakdown-top">
                  <span class="model-name-wrap"><span class="model-dot" style="background:${hashColor(m.model)}"></span><span class="model-name-txt">${esc(m.model)}</span></span>
                  <span class="num">${esc(fmtSec(m.avg_ttft_ms, state.lang))}</span>
                </div>
                <div class="breakdown-bar"><div class="breakdown-bar-fill" style="width:${share}%;background:${hashColor(m.model)}"></div></div>
                <div class="breakdown-meta num">${esc(`${m.requests} ${tr.reqUnit}`)} · ${esc(compact(m.tokens))} · ${esc(fmtSpeed(m.avg_speed, "decode", state.lang))} · ${esc(pct(m.cache_hit))} · ${esc(fmtAggCost(m))}</div>
              </button>`;
          }).join("")
        : `<div class="kpi-sub">${esc(tr.noData)}</div>`;

      const modeBadge = getSqliteBadgeInfo(sq, tr);
      return `
        <section class="card overview-bento">${card1}${card2}${card3}${card4}</section>
        <section class="card analytics-card">
          <div class="analytics-toolbar">
            <div class="toolbar-group">
              <div class="seg">${metricBtns}</div>
              ${subModeHtml}
              <div class="seg">
                <button class="seg-btn${state.xScale === "active" ? " active" : ""}" data-xscale="active" type="button">${esc(tr.scaleActive)}</button>
                <button class="seg-btn${state.xScale === "linear" ? " active" : ""}" data-xscale="linear" type="button">${esc(tr.scaleLinear)}</button>
              </div>
            </div>
            <span class="chart-meta-pill num" id="chart-meta-pill">${esc(modeBadge.label)}</span>
          </div>
          <div class="analytics-body">
            <div class="chart-stage" id="chart-stage"></div>
            <div class="breakdown-list">${breakdownHtml}</div>
          </div>
        </section>`;
    }

    function drawChart() {
      const stage = mount.querySelector("#chart-stage");
      if (!stage || !state.data) return;
      const rect = stage.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) return;

      const tr = t();
      const dec = getDecoded(state.data);
      if (!dec || !dec.n) {
        stage.innerHTML = `<div class="chart-empty">${esc(tr.noData)}</div>`;
        return;
      }

      const metric = state.metric;
      const isDual = metric === "ttft" && state.ttftMode === "dual";
      const isCum = ((metric === "tokens" || metric === "cost") && state.additiveMode === "cumulative") || metric === "requests";
      const isPerCallAvg = dec.bucketed && (metric === "tokens" || metric === "cost") && state.additiveMode === "per_call";

      let allowed;
      if (state.selectedModel) {
        const selIdx = dec.models.indexOf(state.selectedModel);
        allowed = selIdx >= 0 ? new Set([selIdx]) : new Set();
      } else {
        allowed = new Set(dec.models.slice(0, 8).map((_, i) => i));
      }

      const pts = [];
      const byM = new Map();
      for (const mi of allowed) byM.set(mi, []);

      let reqTotal = 0;
      for (let i = 0; i < dec.n; i++) {
        const mi = dec.m[i];
        if (!allowed.has(mi)) continue;
        const rc = dec.rc ? dec.rc[i] : 1;
        let v1 = NaN;
        let v2 = NaN;
        if (metric === "ttft") {
          if (state.ttftMode === "dual") {
            v1 = dec.tf[i];
            v2 = dec.dur[i];
            if (Number.isNaN(v1) && Number.isNaN(v2)) continue;
          } else if (state.ttftMode === "ttft") v1 = dec.tf[i];
          else if (state.ttftMode === "answer") v1 = dec.ta[i];
          else if (state.ttftMode === "thinking") v1 = dec.th[i];
          else v1 = dec.dur[i];
        } else if (metric === "speed") v1 = dec.sp[i];
        else if (metric === "tokens") v1 = isPerCallAvg ? dec.tok[i] / rc : dec.tok[i];
        else if (metric === "cost") v1 = isPerCallAvg && Number.isFinite(dec.cost[i]) ? dec.cost[i] / rc : dec.cost[i];
        else if (metric === "cache_hit") v1 = dec.ch[i];
        else if (metric === "requests") v1 = rc;

        if (!isDual && Number.isNaN(v1)) continue;
        reqTotal += rc;
        const idx = pts.length;
        const pt = { idx, ts: dec.ts[i], mi, v1, v2, tok: dec.tok[i], rc };
        pts.push(pt);
        byM.get(mi).push(pt);
      }

      if (!pts.length) {
        const pill = mount.querySelector("#chart-meta-pill");
        if (pill) pill.textContent = `0 ${tr.ptsUnit}`;
        stage.innerHTML = `<div class="chart-empty">${esc(tr.noData)}</div>`;
        return;
      }

      const seriesList = [];
      for (const mi of allowed) {
        const arr = byM.get(mi);
        if (!arr.length) continue;
        let sum = 0;
        const ys = arr.map((p) => {
          if (isCum) {
            if (Number.isFinite(p.v1)) sum += p.v1;
            return sum;
          }
          return p.v1;
        });
        const ys2 = isDual ? arr.map((p) => p.v2) : null;
        seriesList.push({
          key: dec.models[mi] || "unknown",
          mi,
          color: hashColor(dec.models[mi] || "unknown"),
          arr,
          ys,
          ys2,
        });
      }

      const W = Math.max(240, Math.round(rect.width));
      const H = Math.max(220, Math.round(rect.height));
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const padL = metric === "cost" ? 58 : 48;
      const padR = isDual ? 50 : 16;
      const padT = isDual ? 24 : 14;
      const padB = 26;
      const plotW = Math.max(60, W - padL - padR);
      const plotH = Math.max(80, H - padT - padB);
      const baseY = padT + plotH;

      // X coordinates (overflow-safe active time compression or linear)
      const M = pts.length;
      const gx = new Float64Array(M);
      const minTs = pts[0].ts;
      const maxTs = pts[M - 1].ts;
      const spanMs = Math.max(1000, maxTs - minTs);
      if (M === 1) {
        gx[0] = padL + plotW / 2;
      } else if (state.xScale === "active") {
        const idleThresh = spanMs >= 6 * 3600e3 ? 30 * 60e3 : 10 * 60e3;
        let breaks = 0;
        let wSum = 0;
        for (let i = 1; i < M; i++) {
          const dt = Math.max(0, pts[i].ts - pts[i - 1].ts);
          if (dt > idleThresh) breaks++;
          else wSum += 0.72 + 0.28 * Math.sqrt(dt / idleThresh);
        }
        const innerW = Math.max(40, plotW - 12);
        if (wSum <= 0) {
          const step = innerW / (M - 1);
          for (let i = 0; i < M; i++) gx[i] = padL + 6 + i * step;
        } else {
          const breakPx = breaks > 0 ? Math.min(12, (innerW * 0.35) / breaks) : 0;
          const activeW = Math.max(20, innerW - breaks * breakPx);
          const scale = activeW / wSum;
          let x = padL + 6;
          gx[0] = x;
          for (let i = 1; i < M; i++) {
            const dt = Math.max(0, pts[i].ts - pts[i - 1].ts);
            x += dt > idleThresh ? breakPx : (0.72 + 0.28 * Math.sqrt(dt / idleThresh)) * scale;
            gx[i] = x;
          }
        }
      } else {
        for (let i = 0; i < M; i++) {
          gx[i] = padL + ((pts[i].ts - minTs) / spanMs) * plotW;
        }
      }

      // Y axis scaling (with P95 outlier clip + zero-TTFT dual guard)
      const vals1 = [];
      const vals2 = [];
      let rawMax1 = 0;
      let rawMax2 = 0;
      for (const s of seriesList) {
        for (let j = 0; j < s.ys.length; j++) {
          if (Number.isFinite(s.ys[j])) {
            vals1.push(s.ys[j]);
            if (s.ys[j] > rawMax1) rawMax1 = s.ys[j];
          }
          if (isDual && Number.isFinite(s.ys2[j])) {
            vals2.push(s.ys2[j]);
            if (s.ys2[j] > rawMax2) rawMax2 = s.ys2[j];
          }
        }
      }
      const hasVals1 = vals1.length > 0 && rawMax1 > 0;
      const clipCeil = (vals, mx) => {
        if (metric !== "ttft" && metric !== "speed") return mx || 1;
        if (vals.length < 15 || mx <= 0) return mx || 1;
        const s = [...vals].sort((a, b) => a - b);
        const p95 = s[Math.floor(s.length * 0.95)] || mx;
        return mx > p95 * 2.4 ? p95 * 1.45 : mx;
      };
      const ceil1 = clipCeil(vals1, rawMax1);
      const ceil2 = isDual ? clipCeil(vals2, rawMax2) : 1;
      const yMax1 = metric === "cache_hit"
        ? 100
        : metric === "requests"
          ? Math.max(4, Math.ceil(rawMax1 / 4) * 4)
          : Math.max(1e-6, ceil1 * 1.12);
      const yMax2 = isDual ? Math.max(1e-6, ceil2 * 1.12) : 1;
      const clipped = (hasVals1 && rawMax1 > yMax1 * 1.01) || (isDual && rawMax2 > yMax2 * 1.01);

      const pill = mount.querySelector("#chart-meta-pill");
      if (pill) {
        const baseCount = `${metric === "requests" || dec.bucketed ? reqTotal : pts.length} ${tr.ptsUnit}`;
        pill.textContent = clipped ? `${baseCount} · ${tr.p95Clipped}` : baseCount;
      }

      const isCacheZoom = metric === "cache_hit" && state.cacheZoom;
      const yFor1 = (v) => {
        const c = Math.max(0, Math.min(yMax1, v));
        if (isCacheZoom) {
          const p = c <= 90 ? (c / 90) * 0.2 : 0.2 + ((c - 90) / 10) * 0.8;
          return baseY - p * plotH;
        }
        return baseY - (c / yMax1) * plotH;
      };
      const yFor2 = (v) => baseY - (Math.max(0, Math.min(yMax2, v)) / yMax2) * plotH;

      let baseCanvas = stage.querySelector("#c-base");
      let overCanvas = stage.querySelector("#c-over");
      if (!baseCanvas || !overCanvas) {
        stage.innerHTML = `<canvas class="chart-canvas" id="c-base"></canvas><canvas class="chart-canvas chart-overlay" id="c-over"></canvas>`;
        baseCanvas = stage.querySelector("#c-base");
        overCanvas = stage.querySelector("#c-over");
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
      const cRight = isDark() ? "#fbbf24" : "#b45309";

      const ctx = baseCanvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);

      const fmtY = (v, axisMax = yMax1) => {
        if (metric === "cache_hit") return `${Math.round(v)}%`;
        if (metric === "ttft") return v >= 1000 ? `${(v / 1000).toFixed(v < 10000 ? 1 : 0)}s` : `${Math.round(v)}ms`;
        if (metric === "speed") return `${Math.round(v)}`;
        if (metric === "cost") {
          if (axisMax < 0.05) return `$${v.toFixed(4)}`;
          if (axisMax < 1) return `$${v.toFixed(3)}`;
          if (axisMax < 10) return `$${v.toFixed(2)}`;
          return `$${v.toFixed(1)}`;
        }
        if (metric === "requests") return String(Math.round(v));
        return compact(v);
      };

      // Grid + Y ticks
      ctx.font = `11px -apple-system, BlinkMacSystemFont, sans-serif`;
      ctx.textBaseline = "middle";
      const ticks = isCacheZoom ? [0, 90, 95, 98, 100] : [0, 0.25, 0.5, 0.75, 1].map((r) => r * yMax1);
      for (let i = 0; i < ticks.length; i++) {
        const y = Math.round(yFor1(ticks[i])) + 0.5;
        ctx.save();
        ctx.strokeStyle = cGrid;
        ctx.lineWidth = 1;
        if (i > 0) ctx.setLineDash([3, 3]);
        ctx.beginPath();
        ctx.moveTo(padL, y);
        ctx.lineTo(W - padR, y);
        ctx.stroke();
        ctx.restore();
        if (!isDual || hasVals1) {
          ctx.fillStyle = cMuted;
          ctx.textAlign = "right";
          ctx.fillText(fmtY(ticks[i], yMax1), padL - 7, y);
        } else if (i === 0) {
          ctx.fillStyle = cMuted;
          ctx.textAlign = "right";
          ctx.fillText("—", padL - 7, y);
        }
        if (isDual) {
          ctx.fillStyle = cRight;
          ctx.textAlign = "left";
          ctx.fillText(fmtY((yMax2 / (ticks.length - 1)) * i, yMax2), W - padR + 7, y);
        }
      }

      if (isDual) {
        const shortDual = plotW < 280;
        ctx.save();
        ctx.font = `600 10.5px -apple-system, BlinkMacSystemFont, sans-serif`;
        ctx.fillStyle = seriesList[0]?.color || "#059669";
        ctx.textAlign = "left";
        const leftLbl = state.lang === "zh"
          ? (shortDual ? "— 首字(左)" : (hasVals1 ? "— 首字耗时 (左轴)" : "— 首字耗时 (无样本)"))
          : (shortDual ? "— TTFT(L)" : (hasVals1 ? "— TTFT (L)" : "— TTFT (none)"));
        ctx.fillText(leftLbl, padL, 10);
        ctx.fillStyle = cRight;
        ctx.textAlign = "right";
        const rightLbl = state.lang === "zh"
          ? (shortDual ? "--- 耗时(右)" : "--- 总耗时 (右轴)")
          : (shortDual ? "--- Dur(R)" : "--- Duration (R)");
        ctx.fillText(rightLbl, W - padR, 10);
        ctx.restore();
      }

      // X ticks (adaptive density for narrow viewports)
      ctx.fillStyle = cMuted;
      ctx.textBaseline = "top";
      const minTickSpacing = spanMs > 86400e3 ? 130 : 90;
      const xTicks = Math.max(2, Math.min(6, Math.floor(plotW / minTickSpacing)));
      const p2 = (x) => String(x).padStart(2, "0");
      for (let i = 0; i <= xTicks; i++) {
        const idx = M === 1 ? 0 : Math.min(M - 1, Math.round((i / xTicks) * (M - 1)));
        const d = new Date(pts[idx].ts);
        const lbl = spanMs > 86400e3
          ? `${p2(d.getMonth() + 1)}/${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`
          : `${p2(d.getHours())}:${p2(d.getMinutes())}`;
        ctx.textAlign = i === 0 ? "left" : i === xTicks ? "right" : "center";
        ctx.fillText(lbl, i === 0 ? padL : i === xTicks ? W - padR : gx[idx], baseY + 7);
        if (M === 1) break;
      }

      // Plot series (breaks on NaN holes + markers for isolated/1-point series)
      ctx.save();
      ctx.beginPath();
      ctx.rect(padL - 4, padT - 4, plotW + 8, plotH + 8);
      ctx.clip();

      const drawContiguousSegments = (arr, vals, yFn, strokeColor, lineWidth, dashed, fillArea) => {
        let seg = [];
        const flushSeg = () => {
          if (!seg.length) return;
          if (seg.length === 1) {
            ctx.save();
            ctx.beginPath();
            ctx.arc(seg[0].x, seg[0].y, dashed ? 3.2 : 3.6, 0, Math.PI * 2);
            ctx.fillStyle = strokeColor;
            ctx.fill();
            ctx.strokeStyle = cSurface;
            ctx.lineWidth = 1.4;
            ctx.stroke();
            ctx.restore();
            seg = [];
            return;
          }
          ctx.save();
          ctx.strokeStyle = strokeColor;
          ctx.lineWidth = lineWidth;
          if (dashed) ctx.setLineDash([4, 3]);
          ctx.beginPath();
          ctx.moveTo(seg[0].x, seg[0].y);
          for (let k = 1; k < seg.length; k++) ctx.lineTo(seg[k].x, seg[k].y);
          ctx.stroke();
          if (fillArea) {
            ctx.lineTo(seg[seg.length - 1].x, baseY);
            ctx.lineTo(seg[0].x, baseY);
            ctx.closePath();
            const grad = ctx.createLinearGradient(0, padT, 0, baseY);
            grad.addColorStop(0, colorToRgba(strokeColor, 0.18));
            grad.addColorStop(1, colorToRgba(strokeColor, 0.0));
            ctx.fillStyle = grad;
            ctx.fill();
          }
          ctx.restore();
          seg = [];
        };

        for (let j = 0; j < arr.length; j++) {
          const v = vals[j];
          if (!Number.isFinite(v)) {
            flushSeg();
            continue;
          }
          seg.push({ x: gx[arr[j].idx], y: yFn(v) });
        }
        flushSeg();
      };

      for (const s of seriesList) {
        if (isDual && s.ys2) {
          const durColor = seriesList.length > 1 ? colorToRgba(s.color, 0.65) : colorToRgba(cRight, 0.78);
          drawContiguousSegments(s.arr, s.ys2, yFor2, durColor, 1.4, true, false);
        }
        drawContiguousSegments(s.arr, s.ys, yFor1, s.color, 2, false, seriesList.length <= 3);
      }
      ctx.restore();

      // Interactive hover (mouse + pointer/touch, scaled to actual canvas CSS width, multi-model slot support)
      const octx = overCanvas.getContext("2d");
      octx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const handlePointer = (ev) => {
        const box = overCanvas.getBoundingClientRect();
        if (!box.width) return;
        const mx = (ev.clientX - box.left) * (W / box.width);
        if (mx < padL - 6 || mx > W - padR + 6) {
          octx.clearRect(0, 0, W, H);
          hideTooltip();
          return;
        }
        let lo = 0;
        let hi = M - 1;
        while (lo < hi) {
          const mid = (lo + hi) >> 1;
          if (gx[mid] < mx) lo = mid + 1; else hi = mid;
        }
        let best = lo;
        if (lo > 0 && Math.abs(gx[lo - 1] - mx) < Math.abs(gx[lo] - mx)) best = lo - 1;
        const bx = gx[best];

        // Collect co-located points from distinct models at the same time slot
        const matchedPts = [pts[best]];
        const seenModels = new Set([pts[best].mi]);
        for (let k = best - 1; k >= 0 && Math.abs(gx[k] - bx) <= 2.5; k--) {
          if (!seenModels.has(pts[k].mi)) {
            seenModels.add(pts[k].mi);
            matchedPts.push(pts[k]);
          }
        }
        for (let k = best + 1; k < M && Math.abs(gx[k] - bx) <= 2.5; k++) {
          if (!seenModels.has(pts[k].mi)) {
            seenModels.add(pts[k].mi);
            matchedPts.push(pts[k]);
          }
        }

        octx.clearRect(0, 0, W, H);
        octx.strokeStyle = colorToRgba(cMuted, 0.45);
        octx.lineWidth = 1;
        octx.beginPath();
        octx.moveTo(bx, padT);
        octx.lineTo(bx, baseY);
        octx.stroke();

        const p0 = pts[best];
        const d = new Date(p0.ts);
        const tsStr = `${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
        const headerRight = matchedPts.length === 1 ? (dec.models[p0.mi] || "") : `${matchedPts.length} ${state.lang === "zh" ? "模型" : "models"}`;
        let html = `<div class="tip-title"><span>${esc(tsStr)}</span><span>${esc(headerRight)}</span></div>`;

        for (const p of matchedPts) {
          const mName = dec.models[p.mi] || "";
          const mColor = hashColor(mName);
          const sObj = seriesList.find((s) => s.mi === p.mi);
          const jIdx = sObj ? sObj.arr.indexOf(p) : -1;
          const yVal = sObj && jIdx >= 0 ? sObj.ys[jIdx] : p.v1;

          if (Number.isFinite(yVal)) {
            const py = yFor1(yVal);
            octx.beginPath();
            octx.arc(gx[p.idx], py, 4.5, 0, Math.PI * 2);
            octx.fillStyle = mColor;
            octx.fill();
            octx.strokeStyle = cSurface;
            octx.lineWidth = 2;
            octx.stroke();
          }
          if (isDual && Number.isFinite(p.v2)) {
            const py2 = yFor2(p.v2);
            const durCol = seriesList.length > 1 ? mColor : cRight;
            octx.beginPath();
            octx.arc(gx[p.idx], py2, 4, 0, Math.PI * 2);
            octx.fillStyle = durCol;
            octx.fill();
            octx.strokeStyle = cSurface;
            octx.lineWidth = 1.6;
            octx.stroke();
          }

          const prefixName = matchedPts.length > 1 ? `${mName} · ` : "";
          if (metric === "ttft") {
            if (Number.isFinite(p.v1)) {
              html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${mColor}"></span>${esc(prefixName + (state.ttftMode === "dual" ? tr.ttftModes.ttft : tr.ttftModes[state.ttftMode]))}</span><span class="tip-val num">${esc(fmtSec(p.v1, state.lang))}</span></div>`;
            }
            if (isDual && Number.isFinite(p.v2)) {
              const durCol = seriesList.length > 1 ? mColor : cRight;
              html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${durCol}"></span>${esc(prefixName + tr.cols.duration)}</span><span class="tip-val num">${esc(fmtSec(p.v2, state.lang))}</span></div>`;
            }
          } else if (metric === "speed") {
            html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${mColor}"></span>${esc(prefixName + tr.cols.speed)}</span><span class="tip-val num">${esc(fmtSpeed(yVal, "decode", state.lang))}</span></div>`;
          } else if (metric === "cache_hit") {
            html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${mColor}"></span>${esc(prefixName + tr.cols.cacheHit)}</span><span class="tip-val num">${yVal.toFixed(1)}%</span></div>`;
          } else if (metric === "cost") {
            const modeTag = isCum ? tr.cumMode : (isPerCallAvg ? tr.perCallAvg : tr.perCallMode);
            html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${mColor}"></span>${esc(`${prefixName}${tr.cols.cost} (${modeTag})`)}</span><span class="tip-val num">${esc(money(yVal))}</span></div>`;
          } else if (metric === "requests") {
            html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${mColor}"></span>${esc(`${prefixName}${tr.metrics.requests} (${tr.cumMode})`)}</span><span class="tip-val num">${Math.round(yVal)}</span></div>`;
          } else {
            const modeTag = isCum ? tr.cumMode : (isPerCallAvg ? tr.perCallAvg : tr.perCallMode);
            html += `<div class="tip-row"><span class="tip-name"><span class="swatch" style="background:${mColor}"></span>${esc(`${prefixName}${tr.metrics.tokens} (${modeTag})`)}</span><span class="tip-val num">${esc(compact(yVal))}</span></div>`;
          }
          if (dec.bucketed && p.rc > 1) {
            html += `<div class="tip-row"><span class="tip-name">${esc(tr.bucketCalls)}</span><span class="tip-val num">${p.rc}</span></div>`;
          }
        }
        showTooltip(html, ev.clientX, ev.clientY);
      };
      overCanvas.onpointermove = handlePointer;
      overCanvas.onpointerdown = handlePointer;
      overCanvas.onpointerleave = () => {
        octx.clearRect(0, 0, W, H);
        hideTooltip();
      };
    }

    function observeChartStage() {
      if (chartResizeObserver) {
        chartResizeObserver.disconnect();
        chartResizeObserver = null;
      }
      if (state.activeTab !== "overview" || typeof ResizeObserver !== "function") return;
      const stage = mount.querySelector("#chart-stage");
      if (!stage) return;
      chartResizeObserver = new ResizeObserver(() => {
        if (state.activeTab === "overview" && state.data) drawChart();
      });
      chartResizeObserver.observe(stage);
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
             <button class="model-pill-btn${!state.selectedModel ? " active" : ""}" data-req-model="" type="button">${esc(tr.allModels)} (${tot.requests || 0})</button>
             ${models.map((m) => `<button class="model-pill-btn${state.selectedModel === m.model ? " active" : ""}" data-req-model="${esc(m.model)}" type="button"><span class="model-dot" style="background:${hashColor(m.model)}"></span><span>${esc(m.model)} (${m.requests})</span></button>`).join("")}
           </div>`
        : "";

      const rowsHtml = view.shown.length
        ? view.shown.map((r) => {
            const rk = `${r.session_id || ""}:${r.step || 0}:${r.ts_ms || 0}:${r.response_id || ""}`;
            const isExp = state.expandedRow === rk;
            const normEff = String(r.effort || "").toLowerCase();
            const effCls = sem && SAFE_EFFORT_CLASSES.has(normEff) ? ` eff-${normEff}` : "";
            const effBadge = r.effort ? `<span class="badge-effort${effCls}">${esc(r.effort)}</span>` : "";
            const tierKey = String(r.service_tier || "default").toLowerCase();
            const tierLabel = tr.tiers[tierKey] || r.service_tier || tr.tiers.default;
            const tierBadge = r.service_tier && tierKey !== "default" ? `<span class="badge-tier">${esc(tierLabel)}</span>` : "";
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
                <td class="left"><span class="model-dot" style="background:${hashColor(r.model)};display:inline-block;margin-right:6px"></span><strong>${esc(r.model)}</strong>${effBadge}${tierBadge}</td>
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
              ${state.selectedModel ? `<button class="filter-chip" data-clear-model="1" type="button">${esc(state.selectedModel)} ×</button>` : ""}
            </div>
            <div class="search-wrap">
              ${ICONS.search}
              <input class="search-input" id="usage-search" type="search" value="${esc(state.search)}" placeholder="${esc(tr.searchPlaceholder)}" aria-label="${esc(tr.searchAria)}"/>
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
                <button class="page-btn" data-page="${esc(view.page - 1)}" ${view.page <= 1 ? "disabled" : ""} type="button">‹ ${esc(tr.prev)}</button>
                <span class="num">${view.page} / ${view.totalPages}</span>
                <button class="page-btn" data-page="${esc(view.page + 1)}" ${view.page >= view.totalPages ? "disabled" : ""} type="button">${esc(tr.next)} ›</button>
              </div>
            </div>
          </div>
        </section>`;
    }

    function renderSettings(data) {
      const tr = t();
      const st = tr.settings;
      const cfg = state.settings;
      const sqInfo = st.sqliteStatus(data?.sqlite);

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
            <div class="settings-card-head">${esc(st.secSafety)}</div>
            <div class="settings-row">
              <div class="settings-row-info">
                <div class="settings-row-label" id="lbl-use_logs_sqlite">${esc(st.useSqliteLabel)}</div>
                <div class="settings-row-desc">${esc(st.useSqliteDesc)}</div>
                <div class="status-pill ${sqInfo.cls}">${esc(sqInfo.txt)}</div>
              </div>
              <button class="toggle-switch${cfg.use_logs_sqlite ? " on" : ""}" type="button" role="switch" aria-checked="${cfg.use_logs_sqlite ? "true" : "false"}" aria-labelledby="lbl-use_logs_sqlite" data-toggle="use_logs_sqlite"><span class="toggle-knob"></span></button>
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
                <button class="seg-btn${cfg.lang === "auto" ? " active" : ""}" data-set="lang" data-val="auto" type="button">${esc(st.langAuto)}</button>
                <button class="seg-btn${cfg.lang === "zh" ? " active" : ""}" data-set="lang" data-val="zh" type="button">简体中文</button>
                <button class="seg-btn${cfg.lang === "en" ? " active" : ""}" data-set="lang" data-val="en" type="button">English</button>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.defaultPeriodLabel)}</div><div class="settings-row-desc">${esc(st.defaultPeriodDesc)}</div></div>
              <div class="seg">
                ${["1h", "today", "7d", "30d", "all"].map((p) => `<button class="seg-btn${cfg.default_period === p ? " active" : ""}" data-set="default_period" data-val="${p}" type="button">${esc(tr.periods[p])}</button>`).join("")}
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><label class="settings-row-label" for="setting-rows">${esc(st.rowsLabel)}</label><div class="settings-row-desc">${esc(st.rowsDesc)}</div></div>
              <div class="toolbar-group">
                <div class="seg">
                  ${[15, 20, 50, 100].map((n) => `<button class="seg-btn${cfg.rows_per_page === n ? " active" : ""}" data-set="rows_per_page" data-val="${n}" type="button">${n}</button>`).join("")}
                </div>
                <input class="num-input compact" id="setting-rows" type="number" min="1" max="500" value="${esc(cfg.rows_per_page)}" aria-label="${esc(tr.pageSizeAria)}"/>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.refreshLabel)}</div><div class="settings-row-desc">${esc(st.refreshDesc)}</div></div>
              <div class="seg">
                ${[0, 5, 10, 30].map((s) => `<button class="seg-btn${cfg.auto_refresh_sec === s ? " active" : ""}" data-set="auto_refresh_sec" data-val="${s}" type="button">${esc(s === 0 ? st.refreshOff : st.refreshSec(s))}</button>`).join("")}
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.xScaleLabel)}</div><div class="settings-row-desc">${esc(st.xScaleDesc)}</div></div>
              <div class="seg">
                <button class="seg-btn${cfg.default_x_scale === "active" ? " active" : ""}" data-set="default_x_scale" data-val="active" type="button">${esc(tr.scaleActive)}</button>
                <button class="seg-btn${cfg.default_x_scale === "linear" ? " active" : ""}" data-set="default_x_scale" data-val="linear" type="button">${esc(tr.scaleLinear)}</button>
              </div>
            </div>
            <div class="settings-row">
              <div class="settings-row-info"><div class="settings-row-label">${esc(st.addModeLabel)}</div><div class="settings-row-desc">${esc(st.addModeDesc)}</div></div>
              <div class="seg">
                <button class="seg-btn${cfg.default_additive_mode === "cumulative" ? " active" : ""}" data-set="default_additive_mode" data-val="cumulative" type="button">${esc(tr.cumMode)}</button>
                <button class="seg-btn${cfg.default_additive_mode === "per_call" ? " active" : ""}" data-set="default_additive_mode" data-val="per_call" type="button">${esc(tr.perCallMode)}</button>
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
      hideTooltip();
      syncDocumentMeta();
      searchComposing = false;
      pendingSearchRender = false;
      const tr = t();
      if (!state.data) {
        if (state.error) {
          mount.innerHTML = `<div class="shell"><div class="error-banner" role="alert"><span>${esc(state.error)}</span><button class="more-btn" data-action="refresh" type="button">${esc(tr.retry)}</button></div></div>`;
          bindEvents();
        } else {
          mount.innerHTML = `<div class="shell" role="status" aria-live="polite" aria-label="${esc(tr.loading)}"><div class="skel" style="height:42px;margin-bottom:14px"></div><div class="skel" style="height:210px;margin-bottom:14px"></div><div class="skel" style="height:320px"></div></div>`;
        }
        return;
      }

      const data = state.data;
      const sq = data.sqlite || {};
      const badge = getSqliteBadgeInfo(sq, tr);
      const customLbl = state.period === "custom" && data.start_date
        ? (data.start_date === data.end_date ? data.start_date.slice(5) : `${data.start_date.slice(5)}~${data.end_date.slice(5)}`)
        : tr.periods.custom;

      const periodSeg = ["1h", "today", "7d", "30d", "all"].map((p) =>
        `<button class="seg-btn${state.period === p && !state.rangeOpen ? " active" : ""}" data-period="${p}" type="button">${esc(tr.periods[p])}</button>`
      ).join("") + `<button class="seg-btn${state.period === "custom" || state.rangeOpen ? " active" : ""}" data-action="toggle-custom" type="button">${ICONS.cal}<span>${esc(customLbl)}</span></button>`;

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
        : state.activeTab === "requests"
          ? renderRequests(data)
          : renderOverview(data);

      const searchFocused = document.activeElement && document.activeElement.id === "usage-search";
      const selS = searchFocused ? document.activeElement.selectionStart : null;
      const selE = searchFocused ? document.activeElement.selectionEnd : null;

      mount.innerHTML = `
        <div class="shell">
          <header class="topbar">
            <div class="topbar-left">
              <nav class="page-tabs" role="tablist" aria-label="${esc(tr.navLabel)}">
                <button class="page-tab${state.activeTab === "overview" ? " active" : ""}" role="tab" aria-selected="${state.activeTab === "overview" ? "true" : "false"}" data-tab="overview" type="button">${ICONS.overview}<span>${esc(tr.tabOverview)}</span></button>
                <button class="page-tab${state.activeTab === "requests" ? " active" : ""}" role="tab" aria-selected="${state.activeTab === "requests" ? "true" : "false"}" data-tab="requests" type="button">${ICONS.list}<span>${esc(tr.tabRequests)}</span><span class="tab-count num">${data.requests_total || 0}</span></button>
                <button class="page-tab${state.activeTab === "settings" ? " active" : ""}" role="tab" aria-selected="${state.activeTab === "settings" ? "true" : "false"}" data-tab="settings" type="button">${ICONS.settings}<span>${esc(tr.tabSettings)}</span></button>
              </nav>
              <div class="brand-inline">
                <span class="mode-badge${badge.cls}"${badge.title ? ` title="${esc(badge.title)}"` : ""}><span class="mode-dot"></span>${esc(badge.label)}</span>
                <span class="brand-sub">${esc(tr.updatedAt(fmtUpdatedTime(data.generated_at), state.latencyMs))}</span>
              </div>
            </div>
            <div class="topbar-controls">
              ${state.activeTab !== "settings" ? `<div class="seg">${periodSeg}</div>` : ""}
              <button class="icon-btn square" data-action="theme" title="${esc(tr.themeToggle)}" aria-label="${esc(tr.themeToggle)}" type="button">${isDark() ? ICONS.sun : ICONS.moon}</button>
              ${state.activeTab !== "settings" ? `<button class="icon-btn${state.loading ? " spinning" : ""}" data-action="refresh" type="button">${ICONS.refresh}<span>${esc(tr.refresh)}</span></button>` : ""}
            </div>
          </header>
          ${state.error ? `<div class="error-banner" role="alert"><span>${esc(state.error)}</span><button class="more-btn" data-action="refresh" type="button">${esc(tr.retry)}</button></div>` : ""}
          ${customBar}
          ${bodyHtml}
          <footer class="foot">
            <span>${esc(tr.footerNote(data.files || 0, sq))}</span>
          </footer>
        </div>`;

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
        requestAnimationFrame(() => drawChart());
      } else if (chartResizeObserver) {
        chartResizeObserver.disconnect();
        chartResizeObserver = null;
      }
      // If requests view needs a wider server window (e.g., rows_per_page > 250 on boot), fetch automatically once
      if (state.activeTab === "requests" && !state.loading) {
        const view = getRequestView(data);
        if (view.windowMissing) {
          const nextOffset = Math.floor(view.sliceStart / 250) * 250;
          const nextLimit = Math.max(250, view.pageSize * 2);
          const winKey = `${state.period}|${state.customStart}|${state.customEnd}|${state.selectedModel || ""}|${state.search.trim()}|${nextOffset}|${nextLimit}`;
          if (lastWindowFetchKey !== winKey) {
            lastWindowFetchKey = winKey;
            state.fetchOffset = nextOffset;
            state.fetchLimit = nextLimit;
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
        render();
        return;
      }
      const sliceStart = (p - 1) * view.pageSize;
      const loadedStart = view.offset;
      const loadedEnd = view.loadedEnd;
      if (sliceStart < loadedStart || Math.min(view.totalMatched, sliceStart + view.pageSize) > loadedEnd) {
        state.fetchOffset = Math.floor(sliceStart / 250) * 250;
        state.fetchLimit = Math.max(250, view.pageSize * 2);
        void refresh({ keepScroll: true, kind: "filter" });
      } else {
        render();
      }
    }

    function bindEvents() {
      mount.querySelectorAll("[data-tab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const next = btn.getAttribute("data-tab");
          if (next && next !== state.activeTab) {
            state.activeTab = next;
            if (next === "requests" && needsServerRefetch(state.data)) {
              state.page = 1;
              state.fetchOffset = 0;
              void refresh({ keepScroll: false, kind: "filter" });
              return;
            }
            deferredSilentRender = false;
            render();
            window.scrollTo(0, 0);
          }
        });
      });

      mount.querySelectorAll("[data-period]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const p = btn.getAttribute("data-period");
          if (!p) return;
          state.period = p;
          state.rangeOpen = false;
          state.page = 1;
          state.fetchOffset = 0;
          void refresh({ keepScroll: false, fresh: true, kind: "period" });
        });
      });

      const toggleCustom = mount.querySelector("[data-action='toggle-custom']");
      if (toggleCustom) {
        toggleCustom.addEventListener("click", () => {
          state.rangeOpen = !state.rangeOpen;
          deferredSilentRender = false;
          render();
        });
      }

      const applyRange = () => {
        const s = mount.querySelector("#custom-start")?.value?.trim() || "";
        const e = mount.querySelector("#custom-end")?.value?.trim() || s;
        if (!s) return;
        state.period = "custom";
        state.customStart = s;
        state.customEnd = e || s;
        state.rangeOpen = false;
        state.page = 1;
        state.fetchOffset = 0;
        void refresh({ keepScroll: false, fresh: true, kind: "period" });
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

      const refreshBtn = mount.querySelector("[data-action='refresh']");
      if (refreshBtn) refreshBtn.addEventListener("click", () => { void refresh({ keepScroll: true, fresh: true, kind: "period" }); });

      const themeBtn = mount.querySelector("[data-action='theme']");
      if (themeBtn) {
        themeBtn.addEventListener("click", () => {
          const next = isDark() ? "light" : "dark";
          state.themeOverride = next;
          document.documentElement.setAttribute("data-theme", next);
          renderPreservingFocusAndScroll();
        });
      }

      mount.querySelectorAll("[data-metric]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.metric = btn.getAttribute("data-metric") || "ttft";
          render();
        });
      });
      mount.querySelectorAll("[data-ttft-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.ttftMode = btn.getAttribute("data-ttft-mode") || "dual";
          render();
        });
      });
      mount.querySelectorAll("[data-xscale]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.xScale = btn.getAttribute("data-xscale") || "active";
          render();
        });
      });
      mount.querySelectorAll("[data-add]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.additiveMode = btn.getAttribute("data-add") || "cumulative";
          render();
        });
      });
      mount.querySelectorAll("[data-czoom]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.cacheZoom = btn.getAttribute("data-czoom") === "1";
          render();
        });
      });

      mount.querySelectorAll("[data-select-model]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const m = btn.getAttribute("data-select-model");
          state.selectedModel = state.selectedModel === m ? null : m;
          state.page = 1;
          state.fetchOffset = 0;
          render();
        });
      });

      mount.querySelectorAll("[data-heat-day]").forEach((cell) => {
        const showHeatTip = (x, y) => {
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
        cell.addEventListener("mouseenter", (ev) => showHeatTip(ev.clientX, ev.clientY));
        cell.addEventListener("mouseleave", hideTooltip);
        cell.addEventListener("focus", () => {
          const r = cell.getBoundingClientRect();
          showHeatTip(r.right, r.top);
        });
        cell.addEventListener("blur", hideTooltip);
        cell.addEventListener("click", () => {
          const d = cell.getAttribute("data-heat-day");
          if (!d) return;
          state.period = "custom";
          state.customStart = d;
          state.customEnd = d;
          state.rangeOpen = false;
          state.page = 1;
          state.fetchOffset = 0;
          void refresh({ keepScroll: false, fresh: true, kind: "period" });
        });
      });

      mount.querySelectorAll("[data-req-model]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const m = btn.getAttribute("data-req-model") || null;
          state.selectedModel = m;
          state.page = 1;
          state.fetchOffset = 0;
          if (needsServerRefetch(state.data)) void refresh({ keepScroll: false, kind: "filter" });
          else { cancelObsoleteInflight(); render(); }
        });
      });

      const clearMod = mount.querySelector("[data-clear-model]");
      if (clearMod) {
        clearMod.addEventListener("click", () => {
          state.selectedModel = null;
          state.page = 1;
          state.fetchOffset = 0;
          if (needsServerRefetch(state.data)) void refresh({ keepScroll: false, kind: "filter" });
          else { cancelObsoleteInflight(); render(); }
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
          if (deferredSilentRender && state.activeTab === "requests") {
            deferredSilentRender = false;
            render();
          }
        });
      }

      mount.querySelectorAll("[data-row-key]").forEach((row) => {
        const toggleRow = () => {
          const k = row.getAttribute("data-row-key");
          state.expandedRow = state.expandedRow === k ? null : k;
          render();
        };
        row.addEventListener("click", () => {
          const sel = window.getSelection ? String(window.getSelection()) : "";
          if (sel && sel.trim().length > 0) return;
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
            saveSettingsPatch({ rows_per_page: v }, { forceRender: true });
          } else if (fromEnter) {
            el.blur();
          }
        };
        el.addEventListener("change", () => commit(false));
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
    window.addEventListener("resize", () => {
      if (state.activeTab === "overview" && state.data) drawChart();
    });
    window.addEventListener("scroll", hideTooltip, { passive: true });
    if (window.matchMedia) {
      const mql = window.matchMedia("(prefers-color-scheme: dark)");
      const onThemeChange = () => {
        if (!state.themeOverride && state.data) renderPreservingFocusAndScroll();
      };
      if (typeof mql.addEventListener === "function") mql.addEventListener("change", onThemeChange);
      else if (typeof mql.addListener === "function") mql.addListener(onThemeChange);
    }
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.data) {
        if (state.activeTab !== "settings" && !state.loading && !silentInFlight && !settingsInFlight && !state.rangeOpen && !isEditableFocused()) {
          void refresh({ silent: true, keepScroll: true, kind: "silent" });
        }
        scheduleAutoRefresh();
      } else {
        clearTimeout(autoRefreshTimer);
        autoRefreshTimer = null;
      }
    });

    if (window.__BOOT_DATA__) {
      state.data = window.__BOOT_DATA__;
      state.latencyMs = Number(window.__BOOT_MS__) || 1;
      lastFingerprint = computeFingerprint(state.data);
      if (state.data.settings) {
        state.settingsHydrated = true;
        lastConfirmedSettings = { ...defaultSettings, ...state.data.settings };
        applySettings(state.data.settings, true);
      }
      if (state.data.period && state.period === "default") state.period = state.data.period;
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

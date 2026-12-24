(() => {
  let port = 3499;
  let curLang = (navigator.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const spinEl = typeof document !== "undefined" ? document.getElementById("boot-spin") : null;
  const msgEl = typeof document !== "undefined" ? document.getElementById("boot-msg") : null;
  const retryEl = typeof document !== "undefined" ? document.getElementById("boot-retry") : null;
  let errorTimer = null;
  const showError = () => {
    if (spinEl) spinEl.style.display = "none";
    if (msgEl) msgEl.textContent = curLang === "zh" ? "无法连接本地服务" : "Unable to reach local service";
    if (retryEl) {
      retryEl.textContent = curLang === "zh" ? "重试" : "Retry";
      retryEl.style.display = "inline-block";
    }
  };
  const scheduleErrorTimer = () => {
    if (typeof document === "undefined" || errorTimer !== null) return;
    errorTimer = setTimeout(showError, 6000);
  };
  if (msgEl) msgEl.textContent = curLang === "zh" ? "正在打开 Codex GPT 观测…" : "Opening Codex GPT Telemetry…";
  if (retryEl) {
    retryEl.textContent = curLang === "zh" ? "重试" : "Retry";
    retryEl.addEventListener("click", () => { location.reload(); });
  }

  const withTimeout = (promise, ms) => {
    let thenFn = null;
    try {
      thenFn = promise && typeof promise.then === "function" ? promise.then : null;
    } catch {
      return Promise.resolve(null);
    }
    if (!thenFn) return Promise.resolve(promise);
    let timer = null;
    return Promise.race([
      Promise.resolve(promise).finally(() => { if (timer) clearTimeout(timer); }),
      new Promise((resolve) => { timer = setTimeout(() => resolve(null), ms); }),
    ]);
  };
  const safeInvoke = (fn) => {
    try {
      return fn();
    } catch {
      return null;
    }
  };
  const parsePort = (raw) => {
    if (typeof raw === "boolean" || raw === null || raw === undefined || raw === "") return null;
    const value = Number(raw);
    return Number.isInteger(value) && value > 0 && value < 65536 ? value : null;
  };
  const isLoopbackHost = (hostname) => {
    const h = String(hostname || "").toLowerCase();
    return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";
  };
  const hasUnsafePathSegment = (rawPath) => {
    const pathOnly = String(rawPath || "").split(/[?#]/)[0];
    if (/\\|%5c/i.test(pathOnly)) return true;
    const parts = pathOnly.split(/(?:\/|%2f)/i);
    for (const part of parts) {
      if (!part) continue;
      let decoded = part;
      try {
        decoded = decodeURIComponent(part);
      } catch {
        return true;
      }
      const norm = decoded.trim();
      if (norm === "." || norm === ".." || norm.includes("/") || norm.includes("\\")) {
        return true;
      }
      if (/%2e|%2f|%5c/i.test(decoded)) return true;
    }
    return false;
  };
  const extractRawPath = (rawInput) => {
    const s = String(rawInput || "");
    if (!s) return "";
    if (/^https?:\/\//i.test(s)) {
      const idx = s.indexOf("/", s.indexOf("://") + 3);
      return idx >= 0 ? s.slice(idx) : "/";
    }
    return s;
  };
  const isAllowedServiceUrl = (candidate, rawInput = "") => {
    if (!candidate || candidate.username || candidate.password) return false;
    if (candidate.protocol === "http:" && isLoopbackHost(candidate.hostname)) return true;
    // Allow official `magpie web` reverse-proxied service on the same origin with a strict non-empty plugin segment
    try {
      const loc = new URL(location.href);
      if (
        (candidate.protocol === "http:" || candidate.protocol === "https:") &&
        candidate.origin === loc.origin &&
        /^\/_magpie\/service\/[^/]+\//.test(candidate.pathname) &&
        !hasUnsafePathSegment(candidate.pathname) &&
        (!rawInput || !hasUnsafePathSegment(extractRawPath(rawInput)))
      ) {
        return true;
      }
    } catch {}
    return false;
  };
  const inferProxyFallback = () => {
    try {
      const loc = new URL(location.href);
      const m = /^\/_magpie\/page\/([^/]+)\//.exec(loc.pathname);
      if (m && !hasUnsafePathSegment(m[1]) && (loc.protocol === "http:" || loc.protocol === "https:")) {
        return `${loc.origin}/_magpie/service/${m[1]}/`;
      }
    } catch {}
    return `http://127.0.0.1:${port}/`;
  };

  (async () => {
    let lang = curLang;
    let theme = "";

    const [helloRes, optRes] = await Promise.allSettled([
      withTimeout(safeInvoke(() => window.magpie?.ready), 1500),
      withTimeout(safeInvoke(() => window.magpie?.options?.get?.()), 1500),
    ]);

    const hello = helloRes.status === "fulfilled" ? helloRes.value : null;
    if (typeof hello?.lang === "string" && hello.lang.trim()) {
      lang = hello.lang.toLowerCase().startsWith("zh") ? "zh" : "en";
      curLang = lang;
      if (msgEl) msgEl.textContent = curLang === "zh" ? "正在打开 Codex GPT 观测…" : "Opening Codex GPT Telemetry…";
      if (retryEl) retryEl.textContent = curLang === "zh" ? "重试" : "Retry";
    }
    if (hello?.theme === "dark" || hello?.theme === "light") theme = hello.theme;

    const options = optRes.status === "fulfilled" ? optRes.value : null;
    const optPort = parsePort(options?.port);
    if (optPort !== null) port = optPort;

    const fallback = inferProxyFallback();
    let target = "";
    try {
      const rawSvc = typeof window.magpie?.service === "string" ? window.magpie.service.trim() : "";
      if (rawSvc && (/^https?:\/\//i.test(rawSvc) || rawSvc.startsWith("/_magpie/service/"))) {
        const candidate = new URL(rawSvc, location.href);
        if (isAllowedServiceUrl(candidate, rawSvc)) {
          target = candidate.href;
        }
      }
    } catch {}

    let url;
    try {
      url = new URL(target || fallback, location.href);
      if (!isAllowedServiceUrl(url, target || fallback)) {
        url = new URL(fallback);
      }
    } catch {
      url = new URL(fallback);
    }
    url.searchParams.set("lang", lang);
    if (theme) url.searchParams.set("theme", theme);
    scheduleErrorTimer();
    location.replace(url.href);
  })().catch(() => {
    try {
      scheduleErrorTimer();
      location.replace(inferProxyFallback());
    } catch {
      showError();
    }
  });
})();

(() => {
  let port = 3499;
  const isZh = (navigator.language || "zh").toLowerCase().startsWith("zh");
  const spinEl = typeof document !== "undefined" ? document.getElementById("boot-spin") : null;
  const msgEl = typeof document !== "undefined" ? document.getElementById("boot-msg") : null;
  const retryEl = typeof document !== "undefined" ? document.getElementById("boot-retry") : null;
  const showError = () => {
    if (spinEl) spinEl.style.display = "none";
    if (msgEl) msgEl.textContent = isZh ? "无法连接本地服务" : "Unable to reach local service";
    if (retryEl) retryEl.style.display = "inline-block";
  };
  if (msgEl) msgEl.textContent = isZh ? "正在打开 Codex GPT 观测…" : "Opening Codex GPT Telemetry…";
  if (retryEl) {
    retryEl.textContent = isZh ? "重试" : "Retry";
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
  const isAllowedServiceUrl = (candidate) => {
    if (!candidate || candidate.username || candidate.password) return false;
    if (candidate.protocol === "http:" && isLoopbackHost(candidate.hostname)) return true;
    // Allow official `magpie web` reverse-proxied service on the same origin as the window
    try {
      const loc = new URL(location.href);
      if (
        (candidate.protocol === "http:" || candidate.protocol === "https:") &&
        candidate.origin === loc.origin &&
        candidate.pathname.startsWith("/_magpie/service/")
      ) {
        return true;
      }
    } catch {}
    return false;
  };

  (async () => {
    let lang = isZh ? "zh" : "en";
    let theme = "";

    const [helloRes, optRes] = await Promise.allSettled([
      withTimeout(safeInvoke(() => window.magpie?.ready), 1500),
      withTimeout(safeInvoke(() => window.magpie?.options?.get?.()), 1500),
    ]);

    const hello = helloRes.status === "fulfilled" ? helloRes.value : null;
    if (typeof hello?.lang === "string" && hello.lang.trim()) {
      lang = hello.lang.toLowerCase().startsWith("zh") ? "zh" : "en";
    }
    if (hello?.theme === "dark" || hello?.theme === "light") theme = hello.theme;

    const options = optRes.status === "fulfilled" ? optRes.value : null;
    const optPort = parsePort(options?.port);
    if (optPort !== null) port = optPort;

    const inferProxyFallback = () => {
      try {
        const loc = new URL(location.href);
        const m = /^\/_magpie\/page\/([^/]+)\//.exec(loc.pathname);
        if (m && (loc.protocol === "http:" || loc.protocol === "https:")) {
          return `${loc.origin}/_magpie/service/${m[1]}/`;
        }
      } catch {}
      return `http://127.0.0.1:${port}/`;
    };
    const fallback = inferProxyFallback();
    let target = "";
    try {
      const rawSvc = typeof window.magpie?.service === "string" ? window.magpie.service.trim() : "";
      if (rawSvc && (/^https?:\/\//i.test(rawSvc) || rawSvc.startsWith("/_magpie/service/"))) {
        const candidate = new URL(rawSvc, location.href);
        if (isAllowedServiceUrl(candidate)) {
          target = candidate.href;
        }
      }
    } catch {}

    let url;
    try {
      url = new URL(target || fallback, location.href);
      if (!isAllowedServiceUrl(url)) {
        url = new URL(fallback);
      }
    } catch {
      url = new URL(fallback);
    }
    url.searchParams.set("lang", lang);
    if (theme) url.searchParams.set("theme", theme);
    if (typeof document !== "undefined") {
      setTimeout(showError, 6000);
    }
    location.replace(url.href);
  })().catch(() => {
    try {
      if (typeof document !== "undefined") {
        setTimeout(showError, 6000);
      }
      location.replace(`http://127.0.0.1:${port}/`);
    } catch {
      showError();
    }
  });
})();

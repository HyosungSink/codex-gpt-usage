(async () => {
  const withTimeout = (promise, ms) => {
    if (!promise || typeof promise.then !== "function") return Promise.resolve(promise);
    return Promise.race([
      promise,
      new Promise((resolve) => setTimeout(() => resolve(null), ms)),
    ]);
  };
  const safeInvoke = (fn) => {
    try {
      return fn();
    } catch {
      return null;
    }
  };
  const isLoopbackHost = (hostname) => {
    const h = String(hostname || "").toLowerCase();
    return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";
  };

  let port = 3499;
  let lang = (navigator.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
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
  const value = Number(options?.port);
  if (Number.isInteger(value) && value > 0 && value < 65536) port = value;

  const fallback = `http://127.0.0.1:${port}/`;
  let target = "";
  try {
    if (typeof window.magpie?.service === "string" && /^https?:\/\//i.test(window.magpie.service)) {
      const candidate = new URL(window.magpie.service);
      if (isLoopbackHost(candidate.hostname)) {
        target = candidate.href;
      }
    }
  } catch {}

  let url;
  try {
    url = new URL(target || fallback, location.href);
    if (!isLoopbackHost(url.hostname)) {
      url = new URL(fallback);
    }
  } catch {
    url = new URL(fallback);
  }
  url.searchParams.set("lang", lang);
  if (theme) url.searchParams.set("theme", theme);
  location.replace(url.href);
})().catch(() => {
  try {
    location.replace("http://127.0.0.1:3499/");
  } catch {}
});

import { randomBytes, timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";
import { readFileSync, statSync } from "node:fs";
import { spawn } from "node:child_process";
import path from "node:path";
import readline from "node:readline";
import { StringDecoder } from "node:string_decoder";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPORTER = path.join(HERE, "scripts", "codex_usage.py");
const STATIC = path.join(HERE, "static");
const PAGE_ICON = path.join(HERE, "page", "icon.svg");
const ALLOWED_PERIODS = new Set(["1h", "today", "7d", "30d", "all", "custom", "default"]);
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function buildHtmlCsp(port) {
  const origins = `'self' http://127.0.0.1:${port} http://localhost:${port} http://[::1]:${port}`;
  return [
    `default-src ${origins}`,
    `script-src ${origins} 'unsafe-inline'`,
    `style-src ${origins} 'unsafe-inline'`,
    `img-src ${origins} data:`,
    `connect-src ${origins}`,
    "object-src 'none'",
    "base-uri 'none'",
  ].join("; ");
}

function cleanDate(value) {
  if (typeof value !== "string") return "";
  const s = value.trim();
  if (!DATE_RE.test(s)) return "";
  const [y, m, d] = s.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return "";
  return s;
}

// --- Persistent async Python worker (Node & Bun compatible) ---
let workerProc = null;
let workerSeq = 0;
let shuttingDown = false;
let cacheEpoch = 0;
let activeServerGen = 0;
const pending = new Map();
const inflight = new Map();
const microCache = new Map();
const CACHE_TTL_MS = 1000;
const MAX_CACHE_ENTRIES = 24;

function invalidateQueryCache() {
  cacheEpoch += 1;
  microCache.clear();
  inflight.clear();
}

function getMicroCache(key) {
  const entry = microCache.get(key);
  if (!entry) return null;
  if (Date.now() - entry.at >= CACHE_TTL_MS) {
    microCache.delete(key);
    return null;
  }
  return entry.data;
}

function setMicroCache(key, data) {
  const now = Date.now();
  for (const [k, v] of microCache) {
    if (now - v.at >= CACHE_TTL_MS) microCache.delete(k);
  }
  if (microCache.has(key)) microCache.delete(key);
  microCache.set(key, { at: now, data });
  while (microCache.size > MAX_CACHE_ENTRIES) {
    const oldestKey = microCache.keys().next().value;
    if (oldestKey === undefined) break;
    microCache.delete(oldestKey);
  }
}

function terminateProc(proc) {
  if (!proc || proc.exitCode !== null || proc.signalCode !== null) return;
  try { proc.kill("SIGTERM"); } catch {}
  const killTimer = setTimeout(() => {
    if (proc.exitCode === null && proc.signalCode === null) {
      try { proc.kill("SIGKILL"); } catch {}
    }
  }, 1500);
  if (typeof killTimer.unref === "function") killTimer.unref();
  proc.once("exit", () => clearTimeout(killTimer));
}

function rejectPendingFor(targetProc, err) {
  for (const [id, entry] of pending) {
    if (!targetProc || entry.proc === targetProc) {
      clearTimeout(entry.timer);
      pending.delete(id);
      entry.reject(err);
    }
  }
}

function stopWorker(targetProc = workerProc) {
  if (!targetProc) return;
  terminateProc(targetProc);
  if (workerProc === targetProc) {
    workerProc = null;
  }
  if (shuttingDown) {
    const err = new Error("codex telemetry server is shutting down");
    err.isShutdownError = true;
    rejectPendingFor(targetProc, err);
  }
}

function ensureWorker() {
  if (shuttingDown) {
    const err = new Error("codex telemetry server is shutting down");
    err.isShutdownError = true;
    throw err;
  }
  if (workerProc && !workerProc.killed && workerProc.exitCode === null && workerProc.signalCode === null) {
    return workerProc;
  }
  const proc = spawn("python3", [REPORTER, "--worker"], {
    cwd: HERE,
    stdio: ["pipe", "pipe", "pipe"],
  });
  workerProc = proc;

  const rl = readline.createInterface({ input: proc.stdout, crlfDelay: Infinity });
  rl.on("line", (line) => {
    if (!line.trim()) return;
    let msg;
    try { msg = JSON.parse(line); } catch { return; }
    const entry = pending.get(msg.id);
    if (!entry) return;
    pending.delete(msg.id);
    clearTimeout(entry.timer);
    if (msg.ok) entry.resolve(msg.data);
    else {
      const appErr = new Error(msg.error || "codex worker error");
      appErr.isWorkerAppError = true;
      entry.reject(appErr);
    }
  });

  const stderrDecoder = new StringDecoder("utf8");
  let stderrBuf = "";
  proc.stderr.on("data", (chunk) => {
    stderrBuf = (stderrBuf + stderrDecoder.write(chunk)).slice(-2048);
  });

  proc.stdin.on("error", (err) => {
    err.workerProc = proc;
    if (workerProc === proc) workerProc = null;
    rejectPendingFor(proc, err);
  });

  proc.on("error", (err) => {
    err.workerProc = proc;
    if (workerProc === proc) workerProc = null;
    rejectPendingFor(proc, err);
  });

  proc.on("close", (code) => {
    stderrBuf = (stderrBuf + stderrDecoder.end()).slice(-2048);
    if (workerProc === proc) workerProc = null;
    rejectPendingFor(proc, new Error((stderrBuf || `codex worker exited (${code})`).trim()));
  });

  return proc;
}

function sendWorkerRequest(payload, timeoutMs = 30000) {
  return new Promise((resolve, reject) => {
    let proc;
    try { proc = ensureWorker(); } catch (err) { reject(err); return; }
    const id = ++workerSeq;
    const timer = setTimeout(() => {
      pending.delete(id);
      const err = new Error("codex telemetry query timed out");
      err.workerProc = proc;
      err.timedOut = true;
      reject(err);
    }, timeoutMs);
    if (typeof timer.unref === "function") timer.unref();
    pending.set(id, { resolve, reject, timer, proc });
    try {
      proc.stdin.write(`${JSON.stringify({ id, ...payload })}\n`);
    } catch (err) {
      pending.delete(id);
      clearTimeout(timer);
      err.workerProc = proc;
      reject(err);
    }
  });
}

function shouldRecycleWorker(err) {
  if (!err || err.isWorkerAppError) return false;
  const failedProc = err.workerProc;
  if (!failedProc || workerProc !== failedProc) return false;
  if (err.timedOut || failedProc.exitCode !== null || failedProc.signalCode !== null || failedProc.killed) return true;
  return ![...pending.values()].some((entry) => entry.proc === failedProc);
}

async function sendWorkerWithRetry(req) {
  try {
    return await sendWorkerRequest(req);
  } catch (err) {
    if (shuttingDown || err?.isWorkerAppError || err?.isShutdownError) throw err;
    if (shouldRecycleWorker(err)) {
      stopWorker(err.workerProc);
    }
    return await sendWorkerRequest(req);
  }
}

async function queryReport({ period = "default", start = "", end = "", model = "", q = "", limit = 250, offset = 0, bypassCache = false } = {}) {
  const selectedStart = cleanDate(start);
  const selectedEnd = cleanDate(end);
  const selectedPeriod = selectedStart || selectedEnd ? "custom" : (ALLOWED_PERIODS.has(period) ? period : "default");
  const numLimit = Number(limit);
  const selectedLimit = Number.isFinite(numLimit) && numLimit > 0 ? Math.min(2000, Math.floor(numLimit)) : 250;
  const numOffset = Number(offset);
  const selectedOffset = Number.isFinite(numOffset) && numOffset > 0 ? Math.floor(numOffset) : 0;
  const selectedModel = typeof model === "string" ? model.trim().slice(0, 80) : "";
  const selectedQ = typeof q === "string" ? q.trim().slice(0, 120) : "";

  const key = JSON.stringify([selectedPeriod, selectedStart, selectedEnd, selectedModel, selectedQ, selectedLimit, selectedOffset]);
  if (!bypassCache) {
    const cached = getMicroCache(key);
    if (cached) return cached;
    const existing = inflight.get(key);
    if (existing) return existing;
  }

  const reqEpoch = cacheEpoch;
  const run = (async () => {
    try {
      const data = await sendWorkerWithRetry({
        cmd: "query",
        period: selectedPeriod,
        start: selectedStart || undefined,
        end: selectedEnd || undefined,
        model: selectedModel || undefined,
        q: selectedQ || undefined,
        limit: selectedLimit,
        offset: selectedOffset || undefined,
      });
      if (reqEpoch === cacheEpoch) {
        setMicroCache(key, data);
      }
      return data;
    } finally {
      if (inflight.get(key) === run) {
        inflight.delete(key);
      }
    }
  })();

  if (!bypassCache) {
    inflight.set(key, run);
  }
  return run;
}

// --- Static asset memory cache (mtime-checked) ---
const staticCache = new Map();

function readCachedEntry(filePath) {
  const st = statSync(filePath);
  const prev = staticCache.get(filePath);
  if (prev && prev.mtimeMs === st.mtimeMs) return prev;
  const entry = { mtimeMs: st.mtimeMs, body: readFileSync(filePath), inlineCss: null, inlineJs: null };
  staticCache.set(filePath, entry);
  return entry;
}

function readCachedFile(filePath) {
  return readCachedEntry(filePath).body;
}

function readCachedInlineCss(filePath) {
  const entry = readCachedEntry(filePath);
  if (entry.inlineCss === null) {
    entry.inlineCss = entry.body.toString("utf8").replace(/<\/style/gi, "<\\/style");
  }
  return entry.inlineCss;
}

function readCachedInlineJs(filePath) {
  const entry = readCachedEntry(filePath);
  if (entry.inlineJs === null) {
    entry.inlineJs = entry.body.toString("utf8").replace(/<\/script/gi, "<\\/script");
  }
  return entry.inlineJs;
}

function isJsonContentType(headerValue) {
  const essence = String(headerValue || "").split(";")[0].trim().toLowerCase();
  return essence === "application/json";
}

function safeInlineJson(value) {
  return JSON.stringify(value)
    .replace(/<\//g, "<\\/")
    .replace(/<!--/g, "<\\!--")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function sendJson(res, status, value, allowedOrigin = "", headOnly = false, extraHeaders = null) {
  const body = JSON.stringify(value);
  const headers = {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Length": Buffer.byteLength(body),
  };
  if (allowedOrigin) {
    headers["Access-Control-Allow-Origin"] = allowedOrigin;
    headers["Vary"] = "Origin";
  }
  if (extraHeaders) {
    Object.assign(headers, extraHeaders);
  }
  res.writeHead(status, headers);
  res.end(headOnly ? undefined : body);
}

function sendStatic(res, filePath, type, headOnly = false, htmlCsp = "") {
  try {
    const body = readCachedFile(filePath);
    const headers = {
      "Content-Type": type,
      "Cache-Control": "no-cache",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
      "Content-Length": body.length,
    };
    if (type.startsWith("text/html") && htmlCsp) {
      headers["Content-Security-Policy"] = htmlCsp;
    }
    res.writeHead(200, headers);
    res.end(headOnly ? undefined : body);
  } catch {
    sendJson(res, 404, { error: "not found" }, "", headOnly);
  }
}

async function sendHydratedIndex(res, url, headOnly = false, { pageToken = "", htmlCsp = "" } = {}) {
  try {
    const css = readCachedInlineCss(path.join(STATIC, "style.css"));
    const js = readCachedInlineJs(path.join(STATIC, "app.js"));
    const period = url.searchParams.get("period") || "default";
    const start = url.searchParams.get("start") || "";
    const end = url.searchParams.get("end") || "";
    const model = url.searchParams.get("model") || "";
    const q = url.searchParams.get("q") || "";
    const limit = url.searchParams.get("limit") || 250;
    const t0 = Date.now();
    let bootData = null;
    let bootTimer = null;
    try {
      bootData = await Promise.race([
        queryReport({ period, start, end, model, q, limit }),
        new Promise((resolve) => {
          bootTimer = setTimeout(() => resolve(null), 260);
        }),
      ]);
    } catch {} finally {
      if (bootTimer) clearTimeout(bootTimer);
    }
    const bootMs = Math.max(1, Date.now() - t0);
    const bootParts = [];
    if (pageToken) bootParts.push(`window.__PAGE_TOKEN__=${safeInlineJson(pageToken)};`);
    if (bootData) bootParts.push(`window.__BOOT_DATA__=${safeInlineJson(bootData)};window.__BOOT_MS__=${bootMs};`);
    const bootScript = bootParts.length ? `<script>${bootParts.join("")}</script>` : "";
    const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Codex GPT 观测</title><link rel="icon" href="icon.svg" type="image/svg+xml"><style>${css}</style></head><body><div id="app"></div>${bootScript}<script>${js}</script></body></html>`;
    const buf = Buffer.from(html, "utf8");
    const headers = {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
      "Content-Length": buf.length,
    };
    if (htmlCsp) headers["Content-Security-Policy"] = htmlCsp;
    res.writeHead(200, headers);
    res.end(headOnly ? undefined : buf);
  } catch {
    sendStatic(res, path.join(STATIC, "index.html"), "text/html; charset=utf-8", headOnly, htmlCsp);
  }
}

function readJsonBody(req, maxBytes = 8192) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    let tooLarge = false;
    let settled = false;
    const fail = (err) => {
      if (settled) return;
      settled = true;
      reject(err);
    };
    req.on("data", (chunk) => {
      if (settled) return;
      total += chunk.length;
      if (total > maxBytes) {
        tooLarge = true;
        chunks.length = 0;
        if (total > maxBytes * 16) {
          fail(new Error("request body too large"));
        }
        return;
      }
      if (!tooLarge) chunks.push(chunk);
    });
    req.on("end", () => {
      if (settled) return;
      if (tooLarge) {
        fail(new Error("request body too large"));
        return;
      }
      settled = true;
      try {
        const text = Buffer.concat(chunks).toString("utf8").trim();
        resolve(text ? JSON.parse(text) : {});
      } catch {
        reject(new Error("invalid json body"));
      }
    });
    req.on("error", fail);
  });
}

async function getSettings() {
  return sendWorkerWithRetry({ cmd: "get_settings" });
}

async function saveSettings(patch, reset = false) {
  const data = await sendWorkerWithRetry({ cmd: "save_settings", settings: patch, reset: Boolean(reset) });
  invalidateQueryCache();
  return data;
}

export async function startServer({ port = 3499 } = {}) {
  let actualPort = port;
  const pageToken = randomBytes(24).toString("hex");
  const pageTokenBuf = Buffer.from(pageToken, "utf8");
  const hasValidPageToken = (req) => {
    const raw = req.headers["x-page-token"];
    if (typeof raw !== "string" || !raw) return false;
    const cand = Buffer.from(raw, "utf8");
    return cand.length === pageTokenBuf.length && timingSafeEqual(cand, pageTokenBuf);
  };
  const isAllowedOrigin = (origin) =>
    typeof origin === "string" &&
    (origin === `http://127.0.0.1:${actualPort}` ||
      origin === `http://localhost:${actualPort}` ||
      origin === `http://[::1]:${actualPort}`);
  const isAllowedHost = (host) => {
    if (!host) return true;
    const h = String(host).trim().toLowerCase();
    return (
      h === `127.0.0.1:${actualPort}` ||
      h === `localhost:${actualPort}` ||
      h === `[::1]:${actualPort}`
    );
  };

  const server = createServer(async (req, res) => {
    const method = (req.method || "GET").toUpperCase();
    const headOnly = method === "HEAD";
    if (!isAllowedHost(req.headers.host)) {
      sendJson(res, 403, { error: "forbidden host" }, "", headOnly);
      return;
    }
    const rawOrigin = typeof req.headers.origin === "string" ? req.headers.origin : "";
    const isLoopbackOrigin = isAllowedOrigin(rawOrigin);
    const isNullOrigin = rawOrigin === "null";
    const tokenOk = hasValidPageToken(req);
    // Magpie desktop & web mount plugin pages in <iframe sandbox="allow-scripts"> (opaque Origin: null).
    // Only grant CORS & mutation access for Origin: null when accompanied by the per-boot X-Page-Token.
    const reqOrigin = isLoopbackOrigin ? rawOrigin : (isNullOrigin && tokenOk ? "null" : "");

    if (method === "OPTIONS") {
      if (rawOrigin && !isLoopbackOrigin && !isNullOrigin) {
        sendJson(res, 403, { error: "forbidden origin" });
        return;
      }
      const headers = {
        "Access-Control-Allow-Methods": "GET, HEAD, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-Page-Token",
        "Access-Control-Max-Age": "600",
        "Vary": "Origin",
        "Content-Length": "0",
      };
      if (rawOrigin) headers["Access-Control-Allow-Origin"] = rawOrigin;
      res.writeHead(204, headers);
      res.end();
      return;
    }

    let url;
    try {
      url = new URL(req.url || "/", `http://${req.headers.host || `127.0.0.1:${actualPort}`}`);
    } catch {
      sendJson(res, 400, { error: "invalid request url" }, reqOrigin, headOnly);
      return;
    }

    if (url.pathname === "/api/settings") {
      if (method === "GET" || method === "HEAD") {
        try {
          const data = await getSettings();
          sendJson(res, 200, data, reqOrigin, headOnly);
        } catch (error) {
          sendJson(res, 500, { error: error?.message || String(error) }, reqOrigin, headOnly);
        }
        return;
      }
      if (method === "POST") {
        const fetchSite = String(req.headers["sec-fetch-site"] || "").toLowerCase();
        if ((rawOrigin && !reqOrigin) || (!reqOrigin && fetchSite === "cross-site")) {
          sendJson(res, 403, { error: "forbidden origin" });
          return;
        }
        if (!isJsonContentType(req.headers["content-type"])) {
          sendJson(res, 415, { error: "content-type must be application/json" }, reqOrigin);
          return;
        }
        let body;
        try {
          body = await readJsonBody(req);
        } catch (error) {
          const status = /too large/i.test(error?.message) ? 413 : 400;
          sendJson(res, status, { error: error?.message || String(error) }, reqOrigin, false, status === 413 ? { Connection: "close" } : null);
          return;
        }
        if (!body || typeof body !== "object" || Array.isArray(body)) {
          sendJson(res, 400, { error: "invalid settings payload" }, reqOrigin);
          return;
        }
        try {
          const saved = await saveSettings(body, Boolean(body.reset));
          sendJson(res, 200, saved, reqOrigin);
        } catch (error) {
          sendJson(res, 500, { error: error?.message || String(error) }, reqOrigin);
        }
        return;
      }
      sendJson(res, 405, { error: "method not allowed" }, reqOrigin, false, { Allow: "GET, HEAD, POST" });
      return;
    }

    if (method !== "GET" && method !== "HEAD") {
      sendJson(res, 405, { error: "method not allowed" }, reqOrigin, false, { Allow: "GET, HEAD" });
      return;
    }

    if (url.pathname === "/api/data") {
      try {
        const freshParam = url.searchParams.get("fresh") || url.searchParams.get("bypass_cache") || "";
        const data = await queryReport({
          period: url.searchParams.get("period") || "default",
          start: url.searchParams.get("start") || "",
          end: url.searchParams.get("end") || "",
          model: url.searchParams.get("model") || "",
          q: url.searchParams.get("q") || "",
          limit: url.searchParams.get("limit") || 250,
          offset: url.searchParams.get("offset") || 0,
          bypassCache: freshParam === "1" || freshParam === "true",
        });
        sendJson(res, 200, data, reqOrigin, headOnly);
      } catch (error) {
        sendJson(res, 500, { error: error?.message || String(error) }, reqOrigin, headOnly);
      }
      return;
    }

    if (url.pathname === "/api/health") {
      sendJson(res, 200, { service: "codex-gpt-usage", ok: true }, reqOrigin, headOnly);
      return;
    }
    if (url.pathname === "/" || url.pathname === "/index.html") {
      return sendHydratedIndex(res, url, headOnly, { pageToken, htmlCsp: buildHtmlCsp(actualPort) });
    }
    if (url.pathname === "/app.js") {
      return sendStatic(res, path.join(STATIC, "app.js"), "text/javascript; charset=utf-8", headOnly);
    }
    if (url.pathname === "/style.css") {
      return sendStatic(res, path.join(STATIC, "style.css"), "text/css; charset=utf-8", headOnly);
    }
    if (url.pathname === "/icon.svg") {
      return sendStatic(res, PAGE_ICON, "image/svg+xml", headOnly);
    }
    sendJson(res, 404, { error: "not found" }, reqOrigin, headOnly);
  });

  server.requestTimeout = 120000;
  server.headersTimeout = 60000;
  server.keepAliveTimeout = 65000;

  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => {
      server.removeListener("error", reject);
      const addr = server.address();
      if (addr && typeof addr === "object" && addr.port) {
        actualPort = addr.port;
      }
      resolve();
    });
  });

  const myGen = ++activeServerGen;
  shuttingDown = false;
  invalidateQueryCache();
  let stopped = false;
  let stopPromise = null;
  const shutdownChildren = () => {
    if (stopped) return;
    stopped = true;
    process.removeListener("exit", onProcessExit);
    if (myGen !== activeServerGen) return;
    shuttingDown = true;
    stopWorker();
    invalidateQueryCache();
  };
  const onProcessExit = () => { shutdownChildren(); };
  process.once("exit", onProcessExit);
  server.once("close", () => { shutdownChildren(); });

  setImmediate(() => {
    if (shuttingDown || myGen !== activeServerGen) return;
    void queryReport({ period: "default", limit: 250 }).catch(() => {});
  });

  const stop = () => {
    if (stopPromise) return stopPromise;
    stopPromise = new Promise((resolve) => {
      shutdownChildren();
      if (!server.listening) {
        resolve();
        return;
      }
      server.close(() => resolve());
      if (typeof server.closeAllConnections === "function") {
        server.closeAllConnections();
      }
    });
    return stopPromise;
  };

  return { port: actualPort, url: `http://127.0.0.1:${actualPort}/`, server, stop };
}

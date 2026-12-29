import { randomBytes, timingSafeEqual } from "node:crypto";
import { createServer } from "node:http";
import { readFileSync, statSync } from "node:fs";
import { spawn } from "node:child_process";
import path from "node:path";
import { StringDecoder } from "node:string_decoder";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPORTER = path.join(HERE, "scripts", "codex_usage.py");
const STATIC = path.join(HERE, "static");
const STATIC_ICON = path.join(STATIC, "icon.svg");
const ALLOWED_PERIODS = new Set(["1h", "today", "7d", "30d", "all", "custom", "default"]);
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MAX_WORKER_LINE_BYTES = 16 * 1024 * 1024;
const MAX_STDERR_CHARS = 2048;
const BODY_READ_TIMEOUT_MS = 5000;
const MAX_TIMEOUT_MS = 2_147_483_647;
const SETTINGS_MAX_BODY_BYTES = 32 * 1024;
const MAX_WORKER_STDIN_BYTES = 65_536;
const SETTINGS_HARD_CUTOFF_BYTES = 128 * 1024;

function parseIdleMs(raw, defaultMs) {
  if (raw === undefined || raw === null) return defaultMs;
  const trimmed = String(raw).trim();
  if (!trimmed) return defaultMs;
  const n = Number(trimmed);
  if (!Number.isFinite(n) || n < 0) return defaultMs;
  if (n === 0) return 0;
  return Math.min(MAX_TIMEOUT_MS, Math.max(100, Math.floor(n)));
}
const WORKER_IDLE_MS = parseIdleMs(process.env.CODEX_WORKER_IDLE_MS, 3 * 60 * 1000);

function isPrivateLanHttpOrigin(rawOrigin) {
  if (typeof rawOrigin !== "string" || !rawOrigin.startsWith("http://")) return false;
  try {
    const u = new URL(rawOrigin);
    if (u.protocol !== "http:" || u.origin !== rawOrigin) return false;
    const h = u.hostname.toLowerCase();
    if (h === "localhost" || h === "127.0.0.1" || h === "[::1]") return true;
    if (h.length > 6 && h.endsWith(".local") && !h.startsWith(".") && !h.includes("..")) return true;
    if (/^\[(?:f[cd][0-9a-f]{2}|fe[89ab][0-9a-f]):[0-9a-f:.]*\]$/i.test(h)) return true;
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(h);
    if (!m) return false;
    const a = Number(m[1]);
    const b = Number(m[2]);
    const c = Number(m[3]);
    const d = Number(m[4]);
    if (a > 255 || b > 255 || c > 255 || d > 255) return false;
    if (a === 10) return true;
    if (a === 192 && b === 168) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 169 && b === 254) return true;
    if (a === 100 && b >= 64 && b <= 127) return true;
    return false;
  } catch {
    return false;
  }
}

function sanitizeErrorPaths(msg) {
  return String(msg || "internal server error")
    .replace(/(['"])(?:\/(?:Users|home|Volumes|Library|private\/var|var\/folders|tmp|opt|etc|data|mnt|srv|root)\/[^'"\r\n]+)\1/g, "$1<path>$1")
    .replace(/(['"])[A-Za-z]:[\\/][^'"\r\n]+\1/g, "$1<path>$1")
    .replace(/(?:\/(?:Users|home|Volumes|Library|private\/var|var\/folders|tmp|opt|etc|data|mnt|srv|root)\/)[^\s:'"`,)}\]]+(?:\s+(?![-–—|·•])[^\s:'"`,)}\]]+){0,3}(?=\/[^\s:'"`,)}\]]+)/g, "<path>")
    .replace(/(?:\/(?:Users|home|Volumes|Library|private\/var|var\/folders|tmp|opt|etc|data|mnt|srv|root)\/)[^\s:'"`,)}\]]+/g, "<path>")
    .replace(/[A-Za-z]:[\\/](?:[^\\/\s:'"`,)}\]]+[\\/])*[^\\/\s:'"`,)}\]]*/g, "<path>");
}

const VALID_IPV6_HOST_RE = /^\[([0-9a-f:.]+)\](?::([1-9]\d{0,4}))?$/i;
const VALID_NAME_HOST_RE = /^([a-z0-9.-]+)(?::([1-9]\d{0,4}))?$/i;
const VALID_DNS_LABEL_RE = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i;
const STRICT_IPV4_OCTET_RE = /^(?:0|[1-9]\d{0,2})$/;
const NUMERIC_OR_HEX_LABEL_RE = /^(?:\d+|0x[0-9a-f]+)$/i;

function isValidForwardedHost(rawHost) {
  if (!rawHost || rawHost.length > 255) return false;
  if (rawHost.startsWith("[")) {
    const m = VALID_IPV6_HOST_RE.exec(rawHost);
    if (!m) return false;
    if (m[2] && Number(m[2]) > 65535) return false;
    return true;
  }
  const m = VALID_NAME_HOST_RE.exec(rawHost);
  if (!m) return false;
  const hostPart = m[1];
  const portPart = m[2];
  if (portPart && Number(portPart) > 65535) return false;
  if (hostPart.startsWith(".") || hostPart.endsWith(".") || hostPart.includes("..")) return false;
  const labels = hostPart.split(".");
  for (const label of labels) {
    if (!VALID_DNS_LABEL_RE.test(label)) return false;
  }
  const lastLabel = labels[labels.length - 1];
  if (NUMERIC_OR_HEX_LABEL_RE.test(lastLabel)) {
    if (labels.length !== 4) return false;
    for (const part of labels) {
      if (!STRICT_IPV4_OCTET_RE.test(part) || Number(part) > 255) return false;
    }
  }
  return true;
}

const VALID_FWD_TOKEN_RE = /^[a-z0-9!#$%&'*+.^_`|~-]+$/i;

function parseRfc7239Forwarded(headerVal) {
  const s = Array.isArray(headerVal) ? headerVal.join(", ") : String(headerVal || "");
  if (!s.trim()) return { proto: "", host: "" };
  let proto = "";
  let host = "";
  let seenProto = false;
  let seenHost = false;
  // Quote-aware split of the first comma-separated Forwarded element (RFC 7239 §4 / RFC 9110 §5.6.4)
  const segs = [];
  let cur = "";
  let inQuotes = false;
  let escaped = false;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (inQuotes) {
      if (escaped) {
        cur += ch;
        escaped = false;
      } else if (ch === "\\") {
        cur += ch;
        escaped = true;
      } else if (ch === '"') {
        cur += ch;
        inQuotes = false;
      } else {
        cur += ch;
      }
    } else if (ch === '"') {
      cur += ch;
      inQuotes = true;
    } else if (ch === ",") {
      break;
    } else if (ch === ";") {
      segs.push(cur);
      cur = "";
    } else {
      cur += ch;
    }
  }
  if (inQuotes || escaped) return { proto: "", host: "" };
  segs.push(cur);

  for (const rawSeg of segs) {
    const seg = rawSeg.trim();
    if (!seg) continue;
    const eq = seg.indexOf("=");
    if (eq <= 0) return { proto: "", host: "" };
    const k = seg.slice(0, eq).trim().toLowerCase();
    if (!VALID_FWD_TOKEN_RE.test(k)) return { proto: "", host: "" };
    let v = seg.slice(eq + 1).trim();
    if (!v) return { proto: "", host: "" };
    if (v.startsWith('"')) {
      if (!/^"(?:[^"\\]|\\.)*"$/.test(v)) return { proto: "", host: "" };
      v = v.slice(1, -1).replace(/\\(.)/g, "$1");
      if (!v || /[\x00-\x1f\x7f]/.test(v)) return { proto: "", host: "" };
    } else if (/["\\\s\x00-\x1f\x7f]/.test(v)) {
      return { proto: "", host: "" };
    }
    if (k === "proto") {
      if (seenProto) return { proto: "", host: "" };
      seenProto = true;
      proto = v.toLowerCase();
    } else if (k === "host") {
      if (seenHost) return { proto: "", host: "" };
      seenHost = true;
      host = v;
    }
  }
  return { proto, host };
}

function parseForwardedOriginInfo(req) {
  const strHeader = (h) => (Array.isArray(h) ? h.join(",") : String(h || "")).trim();
  const xfProtoStr = strHeader(req?.headers?.["x-forwarded-proto"]);
  const xfHostStr = strHeader(req?.headers?.["x-forwarded-host"]);
  const fwdStr = strHeader(req?.headers?.forwarded);
  const hasXfHeaders = Boolean(xfProtoStr || xfHostStr);
  const hasForwardedHeaders = Boolean(hasXfHeaders || fwdStr);
  if (!hasForwardedHeaders) {
    return { origin: "", hasForwardedHeaders: false };
  }
  const remote = String(req?.socket?.remoteAddress || "").toLowerCase();
  // Fail closed: only trust forwarded headers when the TCP peer is explicitly local loopback
  if (remote !== "127.0.0.1" && remote !== "::1" && remote !== "::ffff:127.0.0.1") {
    return { origin: "", hasForwardedHeaders: true };
  }
  // Require a complete (proto, host) pair from the same header family — never cross-mix X-Forwarded-* and Forwarded
  const xfProto = xfProtoStr.split(",")[0].trim().toLowerCase();
  const xfHost = xfHostStr.split(",")[0].trim();
  let rawProto = "";
  let rawHost = "";
  if (hasXfHeaders) {
    if (xfProto && xfHost) {
      rawProto = xfProto;
      rawHost = xfHost;
    }
  } else {
    const rfc = parseRfc7239Forwarded(fwdStr);
    if (rfc.proto && rfc.host) {
      rawProto = rfc.proto;
      rawHost = rfc.host;
    }
  }
  if ((rawProto !== "http" && rawProto !== "https") || !isValidForwardedHost(rawHost)) {
    return { origin: "", hasForwardedHeaders: true };
  }
  try {
    const parsed = new URL(`${rawProto}://${rawHost}`);
    if (!parsed.origin || parsed.origin === "null" || parsed.port === "0") {
      return { origin: "", hasForwardedHeaders: true };
    }
    return { origin: parsed.origin, hasForwardedHeaders: true };
  } catch {
    return { origin: "", hasForwardedHeaders: true };
  }
}

function buildHtmlCsp(port, nonce = "", extraOrigin = "") {
  const originList = port === 80
    ? [`'self'`, "http://127.0.0.1", "http://localhost", "http://[::1]"]
    : [`'self'`, `http://127.0.0.1:${port}`, `http://localhost:${port}`, `http://[::1]:${port}`];
  if (extraOrigin && !originList.includes(extraOrigin)) {
    originList.push(extraOrigin);
  }
  const origins = originList.join(" ");
  const scriptSrc = nonce ? `${origins} 'nonce-${nonce}'` : origins;
  return [
    `default-src ${origins}`,
    `script-src ${scriptSrc}`,
    `style-src ${origins} 'unsafe-inline'`,
    `img-src ${origins} data:`,
    `connect-src ${origins}`,
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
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

function safeTailChars(str, maxLen) {
  if (str.length <= maxLen) return str;
  let sliced = str.slice(-maxLen);
  // Avoid leaving an orphaned UTF-16 low surrogate at index 0
  if (sliced.length > 0) {
    const code = sliced.charCodeAt(0);
    if (code >= 0xdc00 && code <= 0xdfff) {
      sliced = sliced.slice(1);
    }
  }
  return sliced;
}

// --- Persistent async Python worker (Node & Bun compatible) ---
let workerProc = null;
let workerSeq = 0;
let workerActivitySeq = 0;
let workerIdleTimer = null;
let lastZstIndexing = false;
let lastQuotaIndexing = false;
let idleCheckRunning = false;
let shuttingDown = false;
const exitingWorkers = new Set();
let cacheEpoch = 0;
let settingsWritesInFlight = 0;
let settingsWriteChain = Promise.resolve();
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
  if (settingsWritesInFlight > 0) return null;
  const entry = microCache.get(key);
  if (!entry) return null;
  if (Date.now() - entry.at >= CACHE_TTL_MS) {
    microCache.delete(key);
    return null;
  }
  return entry.data;
}

function setMicroCache(key, data) {
  if (settingsWritesInFlight > 0) return;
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

function terminateProc(proc, { immediate = false, fast = false } = {}) {
  if (!proc) return;
  try {
    if (proc.stdin && !proc.stdin.destroyed) proc.stdin.end();
  } catch {}
  if (!proc.pid || proc.exitCode !== null || proc.signalCode !== null) return;
  if (immediate) {
    try { proc.kill("SIGKILL"); } catch {}
    return;
  }
  if (fast) {
    // Timed-out or malformed-frame worker: escalate immediately to SIGTERM, then SIGKILL at 1000ms
    try { proc.kill("SIGTERM"); } catch {}
    const fastKillTimer = setTimeout(() => {
      if (proc.exitCode === null && proc.signalCode === null) {
        try { proc.kill("SIGKILL"); } catch {}
      }
    }, 1000);
    if (typeof fastKillTimer.unref === "function") fastKillTimer.unref();
    proc.once("exit", () => { clearTimeout(fastKillTimer); });
    return;
  }
  // Graceful shutdown: send stdin EOF, follow with SIGTERM at 150ms (Python disarms SIGTERM during finally: store.stop()),
  // and SIGKILL at 1800ms (strictly inside stop()'s 2100ms waitWorker budget so no orphan leaks)
  const termTimer = setTimeout(() => {
    if (proc.exitCode === null && proc.signalCode === null) {
      try { proc.kill("SIGTERM"); } catch {}
    }
  }, 150);
  const killTimer = setTimeout(() => {
    if (proc.exitCode === null && proc.signalCode === null) {
      try { proc.kill("SIGKILL"); } catch {}
    }
  }, 1800);
  if (typeof termTimer.unref === "function") termTimer.unref();
  if (typeof killTimer.unref === "function") killTimer.unref();
  proc.once("exit", () => {
    clearTimeout(termTimer);
    clearTimeout(killTimer);
  });
}

function hasPendingFor(targetProc) {
  for (const entry of pending.values()) {
    if (entry.proc === targetProc) return true;
  }
  return false;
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

function clearWorkerIdleTimer() {
  if (workerIdleTimer) {
    clearTimeout(workerIdleTimer);
    workerIdleTimer = null;
  }
}

function scheduleWorkerIdleCheck(delayMs = WORKER_IDLE_MS) {
  clearWorkerIdleTimer();
  if (shuttingDown || WORKER_IDLE_MS <= 0 || !isWorkerAlive(workerProc)) return;
  const waitMs = Math.max(100, Math.floor(delayMs));
  workerIdleTimer = setTimeout(() => {
    void onWorkerIdleTimeout();
  }, waitMs);
  if (typeof workerIdleTimer.unref === "function") workerIdleTimer.unref();
}

async function onWorkerIdleTimeout() {
  workerIdleTimer = null;
  if (shuttingDown || idleCheckRunning || WORKER_IDLE_MS <= 0 || !isWorkerAlive(workerProc)) return;
  const targetProc = workerProc;
  if (hasPendingFor(targetProc) || inflight.size > 0 || settingsWritesInFlight > 0) {
    scheduleWorkerIdleCheck(WORKER_IDLE_MS);
    return;
  }
  const actSeqBefore = workerActivitySeq;
  if (lastZstIndexing || lastQuotaIndexing) {
    idleCheckRunning = true;
    try {
      const st = await sendWorkerRequest({ cmd: "zst_status" }, 5000, { touchIdle: false });
      if (workerProc === targetProc && workerActivitySeq === actSeqBefore) {
        const stillIdx = Boolean(st?.indexing);
        if (!stillIdx) {
          lastZstIndexing = false;
          lastQuotaIndexing = false;
        }
      }
    } catch {
      if (workerProc === targetProc && workerActivitySeq === actSeqBefore) {
        lastZstIndexing = false;
        lastQuotaIndexing = false;
      }
    } finally {
      idleCheckRunning = false;
    }
    if (shuttingDown || workerProc !== targetProc || !isWorkerAlive(targetProc)) return;
    // If any real activity happened while zst_status was in flight, never kill the live worker!
    if (
      workerActivitySeq !== actSeqBefore ||
      workerIdleTimer !== null ||
      hasPendingFor(targetProc) ||
      inflight.size > 0 ||
      settingsWritesInFlight > 0
    ) {
      if (workerIdleTimer === null && !hasPendingFor(targetProc)) {
        scheduleWorkerIdleCheck(WORKER_IDLE_MS);
      }
      return;
    }
    if (lastZstIndexing || lastQuotaIndexing) {
      scheduleWorkerIdleCheck(Math.min(Math.max(WORKER_IDLE_MS, 2000), 30_000));
      return;
    }
  }
  if (
    shuttingDown ||
    workerProc !== targetProc ||
    workerActivitySeq !== actSeqBefore ||
    hasPendingFor(targetProc) ||
    inflight.size > 0 ||
    settingsWritesInFlight > 0
  ) {
    if (workerIdleTimer === null && isWorkerAlive(workerProc) && !hasPendingFor(workerProc)) {
      scheduleWorkerIdleCheck(WORKER_IDLE_MS);
    }
    return;
  }
  microCache.clear();
  stopWorker(targetProc, { reason: "idle worker sleep" });
}

function trackExitingWorker(proc) {
  if (!proc || !proc.pid || proc.exitCode !== null || proc.signalCode !== null) return;
  if (exitingWorkers.has(proc)) return;
  exitingWorkers.add(proc);
  const cleanup = () => {
    exitingWorkers.delete(proc);
    proc.removeListener("exit", cleanup);
    proc.removeListener("close", cleanup);
    proc.removeListener("error", cleanup);
  };
  proc.once("exit", cleanup);
  proc.once("close", cleanup);
  proc.once("error", cleanup);
}

function stopWorker(targetProc = workerProc, { reason = "", immediate = false, fast = false, isFatalSpawnError = false } = {}) {
  if (!targetProc) return;
  try { targetProc._clearStdinFallback?.(); } catch {}
  if (workerProc === targetProc) {
    clearWorkerIdleTimer();
    lastZstIndexing = false;
    lastQuotaIndexing = false;
    workerProc = null;
  }
  trackExitingWorker(targetProc);
  terminateProc(targetProc, { immediate, fast });
  const err = new Error(
    reason || (shuttingDown ? "codex telemetry server is shutting down" : "codex telemetry worker recycled")
  );
  if (shuttingDown) err.isShutdownError = true;
  else err.isRecycledError = true;
  if (isFatalSpawnError) err.isFatalSpawnError = true;
  err.workerProc = targetProc;
  rejectPendingFor(targetProc, err);
}

function isWorkerAlive(proc) {
  return Boolean(
    proc &&
      proc.pid &&
      !proc.killed &&
      proc.exitCode === null &&
      proc.signalCode === null &&
      proc.stdin &&
      !proc.stdin.destroyed &&
      proc.stdin.writable
  );
}

function waitForProcExit(proc, timeoutMs = 2200) {
  if (!proc || !proc.pid || proc.exitCode !== null || proc.signalCode !== null) {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      proc.removeListener("exit", done);
      proc.removeListener("close", done);
      proc.removeListener("error", done);
      resolve();
    };
    const timer = setTimeout(done, timeoutMs);
    if (typeof timer.unref === "function") timer.unref();
    proc.once("exit", done);
    proc.once("close", done);
    proc.once("error", done);
  });
}

let pendingAcquirePromise = null;

async function drainExitingWorkers() {
  if (shuttingDown) {
    const err = new Error("codex telemetry server is shutting down");
    err.isShutdownError = true;
    throw err;
  }
  if (isWorkerAlive(workerProc) || (exitingWorkers.size === 0 && !pendingAcquirePromise)) {
    return;
  }
  if (!pendingAcquirePromise) {
    const p = (async () => {
      while (!shuttingDown && !isWorkerAlive(workerProc) && exitingWorkers.size > 0) {
        const batch = [...exitingWorkers];
        await Promise.all(batch.map((proc) => waitForProcExit(proc, 2200)));
        // Break if a zombie process failed to exit within the kill window to avoid infinite loop
        if (batch.every((proc) => exitingWorkers.has(proc))) break;
      }
    })();
    pendingAcquirePromise = p;
    p.finally(() => {
      if (pendingAcquirePromise === p) pendingAcquirePromise = null;
    }).catch(() => {});
  }
  await pendingAcquirePromise;
}

function ensureWorker() {
  if (shuttingDown) {
    const err = new Error("codex telemetry server is shutting down");
    err.isShutdownError = true;
    throw err;
  }
  if (isWorkerAlive(workerProc)) {
    return workerProc;
  }
  if (workerProc) {
    const staleProc = workerProc;
    if (staleProc.pid && staleProc.exitCode === null && staleProc.signalCode === null) {
      stopWorker(staleProc, { reason: "codex worker stdin no longer writable", fast: true });
    } else {
      clearWorkerIdleTimer();
      lastZstIndexing = false;
      lastQuotaIndexing = false;
      workerProc = null;
    }
  }
  let proc;
  try {
    proc = spawn("python3", [REPORTER, "--worker"], {
      cwd: HERE,
      stdio: ["pipe", "pipe", "pipe"],
    });
  } catch (err) {
    if (err?.code === "ENOENT" || err?.code === "EACCES") {
      err.isFatalSpawnError = true;
    }
    throw err;
  }
  workerProc = proc;

  // Per-frame bounded Buffer 0x0a scanner (no pre-split overflow false positives, safe UTF-8 across chunks)
  let stdoutFrameChunks = [];
  let stdoutFrameBytes = 0;

  const handleStdoutFrame = (line) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let msg;
    try {
      msg = JSON.parse(trimmed);
    } catch {
      stopWorker(proc, { reason: "malformed JSON frame from codex worker", fast: true });
      return;
    }
    if (!msg || typeof msg !== "object" || Array.isArray(msg)) {
      stopWorker(proc, { reason: "invalid non-object IPC frame from codex worker", fast: true });
      return;
    }
    const entry = pending.get(msg.id);
    if (!entry) {
      // Never drop worker error frames with id: null (e.g. stdin framing/size error): fail the oldest pending call for this proc!
      if ((msg.id === null || msg.id === undefined) && msg.ok === false) {
        let targetId = null;
        let targetEntry = null;
        for (const [pid, pentry] of pending.entries()) {
          if (pentry.proc === proc) {
            targetId = pid;
            targetEntry = pentry;
            break;
          }
        }
        if (targetEntry !== null) {
          pending.delete(targetId);
          clearTimeout(targetEntry.timer);
          const appErr = new Error(typeof msg.error === "string" && msg.error ? msg.error : "codex worker error");
          appErr.isWorkerAppError = true;
          targetEntry.reject(appErr);
        }
      }
      return;
    }
    pending.delete(msg.id);
    clearTimeout(entry.timer);
    if (msg.ok) {
      entry.resolve(msg.data);
    } else {
      const appErr = new Error(typeof msg.error === "string" && msg.error ? msg.error : "codex worker error");
      appErr.isWorkerAppError = true;
      entry.reject(appErr);
    }
  };

  proc.stdout.on("data", (chunk) => {
    if (workerProc !== proc && !hasPendingFor(proc)) return;
    const buf = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, "utf8");
    let pos = 0;
    while (pos < buf.length) {
      const nl = buf.indexOf(0x0a, pos);
      if (nl === -1) {
        const tail = pos === 0 ? buf : buf.subarray(pos);
        stdoutFrameBytes += tail.length;
        if (stdoutFrameBytes > MAX_WORKER_LINE_BYTES) {
          stdoutFrameChunks = [];
          stdoutFrameBytes = 0;
          stopWorker(proc, { reason: "codex worker response exceeded size limit", fast: true });
          return;
        }
        stdoutFrameChunks.push(tail);
        break;
      }
      const segLen = nl - pos;
      if (stdoutFrameBytes + segLen > MAX_WORKER_LINE_BYTES) {
        stdoutFrameChunks = [];
        stdoutFrameBytes = 0;
        stopWorker(proc, { reason: "codex worker response exceeded size limit", fast: true });
        return;
      }
      let frameStr;
      if (stdoutFrameChunks.length === 0) {
        frameStr = buf.toString("utf8", pos, nl);
      } else {
        if (segLen > 0) stdoutFrameChunks.push(buf.subarray(pos, nl));
        frameStr = Buffer.concat(stdoutFrameChunks, stdoutFrameBytes + segLen).toString("utf8");
      }
      stdoutFrameChunks = [];
      stdoutFrameBytes = 0;
      pos = nl + 1;
      handleStdoutFrame(frameStr);
      if (workerProc !== proc && !hasPendingFor(proc)) {
        return;
      }
    }
  });

  const stderrDecoder = new StringDecoder("utf8");
  let stderrBuf = "";
  proc.stderr.on("data", (chunk) => {
    stderrBuf = safeTailChars(stderrBuf + stderrDecoder.write(chunk), MAX_STDERR_CHARS);
  });

  let stdinFallbackTimer = null;
  const clearStdinFallback = () => {
    if (stdinFallbackTimer) {
      clearTimeout(stdinFallbackTimer);
      stdinFallbackTimer = null;
    }
  };
  proc._clearStdinFallback = clearStdinFallback;
  proc.once("exit", clearStdinFallback);

  proc.stdin.on("error", (err) => {
    err.workerProc = proc;
    // Ignore expected shutdown EPIPE and pre-spawn errors so graceful flush timers and ENOENT/EACCES stay intact
    if (shuttingDown || !proc.pid) return;
    if (err?.code === "EPIPE" || err?.code === "ERR_STREAM_DESTROYED") {
      // Worker is closing: detach workerProc for new requests and let proc.on("close") drain stdout & preserve stderr
      if (workerProc === proc) {
        clearWorkerIdleTimer();
        lastZstIndexing = false;
        lastQuotaIndexing = false;
        workerProc = null;
      }
      trackExitingWorker(proc);
      if (!stdinFallbackTimer) {
        stdinFallbackTimer = setTimeout(() => {
          stdinFallbackTimer = null;
          if (!shuttingDown && proc.exitCode === null && proc.signalCode === null) {
            stopWorker(proc, { reason: err?.message || "codex worker stdin closed", fast: true });
          }
        }, 150);
        if (typeof stdinFallbackTimer.unref === "function") stdinFallbackTimer.unref();
      }
      return;
    }
    stopWorker(proc, { reason: err?.message || "codex worker stdin error", fast: true });
  });

  proc.on("error", (err) => {
    clearStdinFallback();
    err.workerProc = proc;
    const isFatal = err?.code === "ENOENT" || err?.code === "EACCES";
    if (isFatal) {
      err.isFatalSpawnError = true;
    }
    stopWorker(proc, {
      reason: err?.message || "codex worker spawn error",
      fast: true,
      isFatalSpawnError: isFatal,
    });
  });

  proc.on("close", (code, signal) => {
    clearStdinFallback();
    stderrBuf = safeTailChars(stderrBuf + stderrDecoder.end(), MAX_STDERR_CHARS);
    const tailOut = stdoutFrameBytes > 0
      ? Buffer.concat(stdoutFrameChunks, stdoutFrameBytes).toString("utf8")
      : "";
    stdoutFrameChunks = [];
    stdoutFrameBytes = 0;
    if (tailOut.trim()) {
      // Preserve real stderr exit diagnostics if worker crashed mid-frame
      let validTail = true;
      if (code !== 0 || signal) {
        try {
          const parsed = JSON.parse(tailOut.trim());
          validTail = Boolean(parsed && typeof parsed === "object" && !Array.isArray(parsed));
        } catch {
          validTail = false;
        }
      }
      if (validTail) handleStdoutFrame(tailOut);
    }
    if (workerProc === proc) {
      clearWorkerIdleTimer();
      lastZstIndexing = false;
      lastQuotaIndexing = false;
      workerProc = null;
    }

    const statusDesc = signal ? `signal ${signal}` : `code ${code}`;
    const trimmedStderr = stderrBuf.trim();
    const errMsg = trimmedStderr
      ? `codex worker exited (${statusDesc}): ${safeTailChars(sanitizeErrorPaths(trimmedStderr), 240)}`
      : `codex worker exited (${statusDesc})`;
    rejectPendingFor(proc, new Error(errMsg));
  });

  return proc;
}

async function sendWorkerRequest(payload, timeoutMs = 60000, { touchIdle = true } = {}) {
  if (!isWorkerAlive(workerProc) && (exitingWorkers.size > 0 || pendingAcquirePromise)) {
    await drainExitingWorkers();
  }
  return await new Promise((resolve, reject) => {
    let proc;
    try { proc = ensureWorker(); } catch (err) { reject(err); return; }
    if (touchIdle) {
      workerActivitySeq += 1;
      clearWorkerIdleTimer();
    }
    const id = ++workerSeq;
    const settleResolve = (val) => {
      if (touchIdle) {
        workerActivitySeq += 1;
        if (isWorkerAlive(workerProc) && !hasPendingFor(workerProc)) scheduleWorkerIdleCheck();
      }
      resolve(val);
    };
    const settleReject = (err) => {
      if (touchIdle) {
        workerActivitySeq += 1;
        if (isWorkerAlive(workerProc) && !hasPendingFor(workerProc)) scheduleWorkerIdleCheck();
      }
      reject(err);
    };
    const frame = `${JSON.stringify({ id, ...payload })}\n`;
    if (Buffer.byteLength(frame, "utf8") > MAX_WORKER_STDIN_BYTES) {
      const sizeErr = new Error("request payload too large for codex worker");
      sizeErr.isWorkerAppError = true;
      sizeErr.statusCode = 413;
      settleReject(sizeErr);
      return;
    }
    const timer = setTimeout(() => {
      pending.delete(id);
      const err = new Error("codex telemetry query timed out");
      err.workerProc = proc;
      err.timedOut = true;
      settleReject(err);
    }, timeoutMs);
    if (typeof timer.unref === "function") timer.unref();
    pending.set(id, { resolve: settleResolve, reject: settleReject, timer, proc });
    try {
      proc.stdin.write(frame);
    } catch (err) {
      pending.delete(id);
      clearTimeout(timer);
      err.workerProc = proc;
      settleReject(err);
    }
  });
}

function shouldRecycleWorker(err) {
  if (!err || err.isWorkerAppError || err.isShutdownError || err.isFatalSpawnError) return false;
  const failedProc = err.workerProc;
  if (!failedProc || workerProc !== failedProc) return false;
  if (
    err.timedOut ||
    failedProc.exitCode !== null ||
    failedProc.signalCode !== null ||
    failedProc.killed ||
    !failedProc.stdin ||
    failedProc.stdin.destroyed ||
    !failedProc.stdin.writable
  ) {
    return true;
  }
  return ![...pending.values()].some((entry) => entry.proc === failedProc);
}

async function sendWorkerWithRetry(req, { retryOnTimeout = true } = {}) {
  try {
    return await sendWorkerRequest(req);
  } catch (err) {
    if (shuttingDown || err?.isWorkerAppError || err?.isShutdownError || err?.isFatalSpawnError) throw err;
    if (shouldRecycleWorker(err)) {
      stopWorker(err.workerProc, { fast: Boolean(err?.timedOut) });
    }
    if (err?.timedOut && !retryOnTimeout) throw err;
    return await sendWorkerRequest(req);
  }
}

async function queryReport({ period = "default", start = "", end = "", model = "", q = "", source = "", limit = 250, offset = 0, bypassCache = false } = {}) {
  while (settingsWritesInFlight > 0) {
    await settingsWriteChain.catch(() => {});
  }
  const selectedStart = cleanDate(start);
  const selectedEnd = cleanDate(end);
  const selectedPeriod = selectedStart || selectedEnd ? "custom" : (ALLOWED_PERIODS.has(period) ? period : "default");
  const numLimit = Number(limit);
  const selectedLimit = Number.isFinite(numLimit) && numLimit > 0 ? Math.max(1, Math.min(2000, Math.floor(numLimit))) : 250;
  const numOffset = Number(offset);
  const selectedOffset = Number.isFinite(numOffset) && numOffset > 0 ? Math.min(10_000_000, Math.floor(numOffset)) : 0;
  const selectedModel = typeof model === "string" ? model.trim().slice(0, 128) : "";
  const selectedQ = typeof q === "string" ? q.trim().slice(0, 128) : "";
  const selectedSource = typeof source === "string" ? source.trim().slice(0, 48) : "";

  const key = JSON.stringify([
    selectedPeriod,
    selectedStart,
    selectedEnd,
    selectedLimit,
    selectedOffset,
    selectedModel,
    selectedQ,
    selectedSource,
  ]);
  const reqEpoch = cacheEpoch;
  const skipCache = Boolean(bypassCache) || settingsWritesInFlight > 0;
  if (!skipCache) {
    const cached = getMicroCache(key);
    if (cached) return cached;
    if (inflight.has(key)) return inflight.get(key);
  }

  const req = sendWorkerWithRetry(
    {
      cmd: "query",
      period: selectedPeriod,
      start: selectedStart,
      end: selectedEnd,
      model: selectedModel,
      q: selectedQ,
      source: selectedSource,
      limit: selectedLimit,
      offset: selectedOffset,
    },
    { retryOnTimeout: false }
  ).then((data) => {
    lastZstIndexing = Boolean(data?.zst?.indexing && Number(data?.zst?.pending_files || 0) > 0);
    if (cacheEpoch === reqEpoch && settingsWritesInFlight === 0) {
      setMicroCache(key, data);
    }
    return data;
  });

  if (!skipCache) {
    inflight.set(key, req);
    req.finally(() => {
      if (inflight.get(key) === req) inflight.delete(key);
    }).catch(() => {});
  }
  return req;
}

async function queryReconcile({ period = "default", start = "", end = "", source = "", bypassCache = false } = {}) {
  while (settingsWritesInFlight > 0) {
    await settingsWriteChain.catch(() => {});
  }
  const selectedStart = cleanDate(start);
  const selectedEnd = cleanDate(end);
  const selectedPeriod = selectedStart || selectedEnd ? "custom" : (ALLOWED_PERIODS.has(period) ? period : "default");
  const selectedSource = typeof source === "string" ? source.trim().slice(0, 48) : "";

  const key = JSON.stringify([
    "reconcile",
    selectedPeriod,
    selectedStart,
    selectedEnd,
    selectedSource,
  ]);
  const reqEpoch = cacheEpoch;
  const skipCache = Boolean(bypassCache) || settingsWritesInFlight > 0;
  if (!skipCache) {
    const cached = getMicroCache(key);
    if (cached) return cached;
    if (inflight.has(key)) return inflight.get(key);
  }

  const req = sendWorkerWithRetry(
    {
      cmd: "reconcile",
      period: selectedPeriod,
      start: selectedStart,
      end: selectedEnd,
      source: selectedSource,
    },
    { retryOnTimeout: false }
  ).then((data) => {
    lastQuotaIndexing = Boolean(data?.timeline_status?.indexing && Number(data?.timeline_status?.pending_files || 0) > 0);
    if (cacheEpoch === reqEpoch && settingsWritesInFlight === 0) {
      setMicroCache(key, data);
    }
    return data;
  });

  if (!skipCache) {
    inflight.set(key, req);
    req.finally(() => {
      if (inflight.get(key) === req) inflight.delete(key);
    }).catch(() => {});
  }
  return req;
}

// --- Static & SSR asset cache with (mtimeMs, size, ino) invalidation + safe HTML escaping ---
const staticCache = new Map();

function readCachedEntry(filePath) {
  const st = statSync(filePath);
  const prev = staticCache.get(filePath);
  if (prev && prev.mtimeMs === st.mtimeMs && prev.size === st.size && prev.ino === st.ino) {
    return prev;
  }
  const buf = readFileSync(filePath);
  const entry = { mtimeMs: st.mtimeMs, size: st.size, ino: st.ino, buf, inlineCss: null, inlineJs: null };
  staticCache.set(filePath, entry);
  return entry;
}

function readCachedFile(filePath) {
  return readCachedEntry(filePath).buf;
}

function readCachedInlineCss(filePath) {
  const entry = readCachedEntry(filePath);
  if (entry.inlineCss === null) {
    entry.inlineCss = entry.buf.toString("utf8").replace(/<\/style/gi, "<\\/style");
  }
  return entry.inlineCss;
}

function readCachedInlineJs(filePath) {
  const entry = readCachedEntry(filePath);
  if (entry.inlineJs === null) {
    // Escape both </script and HTML5 script double-escape opener <!--
    entry.inlineJs = entry.buf
      .toString("utf8")
      .replace(/<\/script/gi, "<\\/script")
      .replace(/<!--/g, "<\\!--");
  }
  return entry.inlineJs;
}

function isJsonContentType(headerValue) {
  const essence = String(headerValue || "").split(";")[0].trim().toLowerCase();
  return essence === "application/json";
}

function safeInlineJson(value) {
  return JSON.stringify(value)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function sendJson(res, status, value, allowedOrigin = "", headOnly = false, extraHeaders = null) {
  if (res.headersSent || res.writableEnded || res.destroyed) return;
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

function sendStatic(res, filePath, type, headOnly = false, extraCsp = "") {
  if (res.headersSent || res.writableEnded || res.destroyed) return;
  try {
    const body = readCachedFile(filePath);
    const headers = {
      "Content-Type": type,
      "Cache-Control": "no-cache",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
      "Content-Length": body.length,
    };
    if (extraCsp) {
      headers["Content-Security-Policy"] = extraCsp;
    }
    res.writeHead(200, headers);
    res.end(headOnly ? undefined : body);
  } catch {
    sendJson(res, 404, { error: "not found" }, "", headOnly);
  }
}

function hasStaticUiAssets() {
  try {
    return (
      statSync(path.join(STATIC, "app.js")).isFile() &&
      statSync(path.join(STATIC, "style.css")).isFile()
    );
  } catch {
    return false;
  }
}

async function sendHydratedIndex(res, url, headOnly = false, { pageToken = "", port = 3499, extraOrigin = "" } = {}) {
  if (res.headersSent || res.writableEnded || res.destroyed) return;
  const nonce = randomBytes(16).toString("base64");
  const htmlCsp = buildHtmlCsp(port, nonce, extraOrigin);
  // Short-circuit HEAD / without spawning a Python query or building inline HTML, while matching GET /'s 503 check
  if (headOnly) {
    if (!hasStaticUiAssets()) {
      res.writeHead(503, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": buildHtmlCsp(port, "", extraOrigin),
      });
      res.end();
      return;
    }
    res.writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
      "Content-Security-Policy": htmlCsp,
    });
    res.end();
    return;
  }
  const reqLang = (url.searchParams.get("lang") || "").toLowerCase().startsWith("en") ? "en" : "zh-CN";
  const pageTitle = reqLang === "en" ? "Codex GPT Telemetry" : "Codex GPT 观测";
  try {
    const css = readCachedInlineCss(path.join(STATIC, "style.css"));
    const js = readCachedInlineJs(path.join(STATIC, "app.js"));
    const period = url.searchParams.get("period") || "default";
    const start = url.searchParams.get("start") || "";
    const end = url.searchParams.get("end") || "";
    const model = url.searchParams.get("model") || "";
    const q = url.searchParams.get("q") || "";
    const source = url.searchParams.get("source") || "";
    // Match frontend default fetchLimit=250 so cold-boot inflight query coalesces cleanly
    const limit = 250;
    const t0 = Date.now();
    let bootData = null;
    let bootTimer = null;
    try {
      bootData = await Promise.race([
        queryReport({ period, start, end, model, q, source, limit }),
        new Promise((resolve) => {
          bootTimer = setTimeout(() => resolve(null), 260);
        }),
      ]);
    } catch {} finally {
      if (bootTimer) clearTimeout(bootTimer);
    }
    if (res.headersSent || res.writableEnded || res.destroyed) return;
    const bootMs = Math.max(1, Date.now() - t0);
    const bootParts = [];
    if (pageToken) bootParts.push(`window.__PAGE_TOKEN__=${safeInlineJson(pageToken)};`);
    if (bootData) bootParts.push(`window.__BOOT_DATA__=${safeInlineJson(bootData)};window.__BOOT_MS__=${bootMs};`);
    const bootScript = bootParts.length ? `<script nonce="${nonce}">${bootParts.join("")}</script>` : "";
    const html = `<!doctype html><html lang="${reqLang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${pageTitle}</title><link rel="icon" href="icon.svg" type="image/svg+xml"><style>${css}</style></head><body><div id="app"></div>${bootScript}<script nonce="${nonce}">${js}</script></body></html>`;
    const buf = Buffer.from(html, "utf8");
    res.writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
      "Content-Security-Policy": htmlCsp,
      "Content-Length": buf.length,
    });
    res.end(buf);
  } catch {
    if (res.headersSent || res.writableEnded || res.destroyed) return;
    // Only emit external-asset fallback shell when static/app.js & style.css are regular files; otherwise return 503
    if (!hasStaticUiAssets()) {
      const errMsg = reqLang === "en"
        ? "Static UI assets are missing (run npm run build)."
        : "静态前端资源缺失（请先执行 npm run build）。";
      const errHtml = `<!doctype html><html lang="${reqLang}"><head><meta charset="utf-8"><title>${pageTitle}</title></head><body style="font-family:system-ui,sans-serif;padding:24px;color:#b91c1c">${errMsg}</body></html>`;
      const errBuf = Buffer.from(errHtml, "utf8");
      res.writeHead(503, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": buildHtmlCsp(port, "", extraOrigin),
        "Content-Length": errBuf.length,
      });
      res.end(errBuf);
      return;
    }
    // Fallback shell still injects __PAGE_TOKEN__ with CSP nonce so sandbox clients stay authenticated
    const fallbackNonce = randomBytes(16).toString("base64");
    const tokenScript = pageToken
      ? `<script nonce="${fallbackNonce}">window.__PAGE_TOKEN__=${safeInlineJson(pageToken)};</script>`
      : "";
    const fallbackHtml = `<!doctype html><html lang="${reqLang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${pageTitle}</title><link rel="icon" href="icon.svg" type="image/svg+xml"><link rel="stylesheet" href="style.css"></head><body><div id="app"></div>${tokenScript}<script src="app.js" nonce="${fallbackNonce}"></script></body></html>`;
    const buf = Buffer.from(fallbackHtml, "utf8");
    res.writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
      "Content-Security-Policy": buildHtmlCsp(port, fallbackNonce, extraOrigin),
      "Content-Length": buf.length,
    });
    res.end(buf);
  }
}

function readJsonBody(req, maxBytes = SETTINGS_MAX_BODY_BYTES, hardCutoffBytes = SETTINGS_HARD_CUTOFF_BYTES) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    let tooLarge = false;
    let settled = false;

    const cleanup = () => {
      clearTimeout(timer);
      req.removeListener("data", onData);
      req.removeListener("end", onEnd);
      req.removeListener("error", onError);
      req.removeListener("aborted", onAbort);
      req.removeListener("close", onClose);
    };

    const fail = (err) => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(err);
    };

    const succeed = (val) => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(val);
    };

    const timer = setTimeout(() => {
      req.pause();
      const err = new Error("request body read timed out");
      err.statusCode = 408;
      err.hardCutoff = true;
      fail(err);
    }, BODY_READ_TIMEOUT_MS);
    if (typeof timer.unref === "function") timer.unref();

    const onData = (chunk) => {
      if (settled) return;
      total += chunk.length;
      if (total > maxBytes) {
        tooLarge = true;
        chunks.length = 0;
        if (total > Math.max(hardCutoffBytes, maxBytes * 4)) {
          req.pause();
          const err = new Error("request body too large");
          err.statusCode = 413;
          err.hardCutoff = true;
          fail(err);
        }
        return;
      }
      if (!tooLarge) {
        chunks.push(chunk);
      }
    };

    const onEnd = () => {
      if (settled) return;
      if (tooLarge) {
        const err = new Error("request body too large");
        err.statusCode = 413;
        fail(err);
        return;
      }
      try {
        const text = Buffer.concat(chunks).toString("utf8").trim();
        succeed(text ? JSON.parse(text) : {});
      } catch {
        const err = new Error("invalid json body");
        err.statusCode = 400;
        fail(err);
      }
    };

    const onError = (err) => fail(err);
    const onAbort = () => {
      const err = new Error("request aborted");
      err.statusCode = 499;
      fail(err);
    };
    const onClose = () => {
      if (!settled && !req.complete) {
        const err = new Error("request closed prematurely");
        err.statusCode = 499;
        fail(err);
      }
    };

    req.on("data", onData);
    req.on("end", onEnd);
    req.on("error", onError);
    req.on("aborted", onAbort);
    req.on("close", onClose);
  });
}

async function getSettings() {
  while (settingsWritesInFlight > 0) {
    await settingsWriteChain.catch(() => {});
  }
  return sendWorkerWithRetry({ cmd: "get_settings" });
}

async function saveSettings(patch, reset = false) {
  // Increment write fence synchronously so concurrent reads immediately wait for all queued mutations
  settingsWritesInFlight += 1;
  invalidateQueryCache();
  const run = settingsWriteChain
    .catch(() => {})
    .then(async () => {
      invalidateQueryCache();
      try {
        return await sendWorkerWithRetry(
          { cmd: "save_settings", settings: patch, reset: reset === true },
          { retryOnTimeout: false }
        );
      } finally {
        settingsWritesInFlight = Math.max(0, settingsWritesInFlight - 1);
        invalidateQueryCache();
      }
    });
  settingsWriteChain = run.catch(() => {});
  return run;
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
  const STALE_TOKEN_RE = /^[0-9a-f]{48}$/;
  const isAllowedOrigin = (origin) => {
    if (typeof origin !== "string" || !origin) return false;
    if (
      origin === `http://127.0.0.1:${actualPort}` ||
      origin === `http://localhost:${actualPort}` ||
      origin === `http://[::1]:${actualPort}`
    ) {
      return true;
    }
    if (actualPort === 80) {
      return origin === "http://127.0.0.1" || origin === "http://localhost" || origin === "http://[::1]";
    }
    return false;
  };
  const isAllowedHost = (host, httpVersionMajor = 1, httpVersionMinor = 1) => {
    if (!host) {
      // RFC 9112 §3.2: HTTP/1.1+ requests must include Host; only HTTP/1.0 may omit it
      return httpVersionMajor < 1 || (httpVersionMajor === 1 && httpVersionMinor < 1);
    }
    const h = String(host).trim().toLowerCase();
    if (h === `127.0.0.1:${actualPort}` || h === `localhost:${actualPort}` || h === `[::1]:${actualPort}`) {
      return true;
    }
    if (actualPort === 80) {
      return h === "127.0.0.1" || h === "localhost" || h === "[::1]";
    }
    return false;
  };

  const server = createServer(async (req, res) => {
    try {
      const method = (req.method || "GET").toUpperCase();
      const headOnly = method === "HEAD";
      if (!req.headers.host && (req.httpVersionMajor > 1 || (req.httpVersionMajor === 1 && req.httpVersionMinor >= 1))) {
        sendJson(res, 400, { error: "missing host header" }, "", headOnly);
        return;
      }
      if (!isAllowedHost(req.headers.host, req.httpVersionMajor, req.httpVersionMinor)) {
        sendJson(res, 403, { error: "forbidden host" }, "", headOnly);
        return;
      }
      const rawUrl = typeof req.url === "string" ? req.url : "/";
      // Require strict origin-form request target (reject //evil, /\evil, or absolute-form URLs)
      if (!rawUrl.startsWith("/") || rawUrl.startsWith("//") || rawUrl.startsWith("/\\")) {
        sendJson(res, 400, { error: "invalid request url" }, "", headOnly);
        return;
      }

      const rawOrigin = typeof req.headers.origin === "string" ? req.headers.origin : "";
      const forwardedInfo = parseForwardedOriginInfo(req);
      const forwardedOrigin = forwardedInfo.origin;
      const isLoopbackOrigin = isAllowedOrigin(rawOrigin);
      const isForwardedOrigin = Boolean(forwardedOrigin && rawOrigin === forwardedOrigin);
      const isNullOrigin = rawOrigin === "null";
      const rawPageToken = typeof req.headers["x-page-token"] === "string" ? req.headers["x-page-token"] : "";
      const tokenOk = hasValidPageToken(req);
      const fetchSite = String(req.headers["sec-fetch-site"] || "").toLowerCase();
      // Sandboxed iframes (<iframe sandbox="allow-scripts">) have an opaque Origin: null, so WKWebView/Safari/Chromium
      // send Sec-Fetch-Site: cross-site even when calling the serving loopback host. Allow ONLY with a valid per-boot token.
      const isSandboxTokenClient = isNullOrigin && tokenOk;
      const disallowedFetchSite = Boolean(
        !isSandboxTokenClient && fetchSite && fetchSite !== "same-origin" && fetchSite !== "none"
      );
      // Magpie desktop & web mount plugin pages in <iframe sandbox="allow-scripts"> (opaque Origin: null)
      // or via same-origin reverse proxy (X-Forwarded-Proto/Host + X-Page-Token).
      const reqOrigin = isLoopbackOrigin
        ? rawOrigin
        : (isNullOrigin && tokenOk)
          ? "null"
          : (isForwardedOrigin && tokenOk ? rawOrigin : "");

      if (method === "OPTIONS") {
        if (rawOrigin && !isLoopbackOrigin && !isNullOrigin && !isForwardedOrigin) {
          sendJson(res, 403, { error: "forbidden origin" });
          return;
        }
        if (res.headersSent || res.writableEnded || res.destroyed) return;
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

      const expectedOrigin = actualPort === 80 ? "http://127.0.0.1" : `http://127.0.0.1:${actualPort}`;
      let url;
      try {
        url = new URL(rawUrl, expectedOrigin);
      } catch {
        sendJson(res, 400, { error: "invalid request url" }, reqOrigin, headOnly);
        return;
      }
      if (url.origin !== expectedOrigin) {
        sendJson(res, 400, { error: "invalid request url" }, reqOrigin, headOnly);
        return;
      }

      // If an already-open plugin iframe/tab sends an expired 48-hex pageToken after a hot-reload or plugin-host restart,
      // short-circuit with 401 reload_required (no data exposed, no settings mutated) so the UI can cleanly auto-reload.
      const isPlainLanOrigin = Boolean(
        !disallowedFetchSite &&
        !forwardedInfo.hasForwardedHeaders &&
        isPrivateLanHttpOrigin(rawOrigin)
      );
      const isSameOriginProxyStale = Boolean(
        !disallowedFetchSite &&
        !forwardedInfo.hasForwardedHeaders &&
        fetchSite === "same-origin"
      );
      if (
        (url.pathname === "/api/data" || url.pathname === "/api/reconcile" || url.pathname === "/api/settings") &&
        !tokenOk &&
        STALE_TOKEN_RE.test(rawPageToken) &&
        (isNullOrigin || isPlainLanOrigin || isSameOriginProxyStale || (!disallowedFetchSite && (!rawOrigin || isLoopbackOrigin || isForwardedOrigin)))
      ) {
        const staleCorsOrigin = isNullOrigin
          ? "null"
          : (isLoopbackOrigin || isForwardedOrigin ? rawOrigin : "");
        sendJson(res, 401, { error: "stale_page_token", reload_required: true }, staleCorsOrigin, headOnly);
        return;
      }

      if (url.pathname === "/api/settings") {
        if (method === "GET" || method === "HEAD") {
          if (!tokenOk || disallowedFetchSite || (rawOrigin && !reqOrigin && forwardedInfo.hasForwardedHeaders)) {
            sendJson(res, 403, { error: "forbidden origin" }, "", headOnly);
            return;
          }
          try {
            const data = await getSettings();
            sendJson(res, 200, data, reqOrigin, headOnly);
          } catch (error) {
            sendJson(res, 500, { error: sanitizeErrorPaths(error?.message || String(error)) }, reqOrigin, headOnly);
          }
          return;
        }
        if (method === "POST") {
          // Enforce per-boot 192-bit X-Page-Token on ALL state-changing POST requests (blocks origin-less local CSRF/probing),
          // reject cross-site/same-site fetch metadata, and fail closed whenever forwarded headers were present (valid or malformed).
          const sameOriginTokenAuth = Boolean(tokenOk && !disallowedFetchSite && !forwardedInfo.hasForwardedHeaders);
          if (!tokenOk || disallowedFetchSite || (rawOrigin && !reqOrigin && !sameOriginTokenAuth)) {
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
            if (res.headersSent || res.writableEnded || res.destroyed) return;
            const status = error?.statusCode || (/too large/i.test(error?.message) ? 413 : 400);
            const shouldCloseSocket = Boolean(error?.hardCutoff || status === 408);
            const closeSocket = () => {
              try { req.socket?.end(); } catch {}
              const destroyTimer = setTimeout(() => {
                try { req.socket?.destroy(); } catch {}
              }, 200);
              if (typeof destroyTimer.unref === "function") destroyTimer.unref();
            };
            if (shouldCloseSocket) {
              res.once("finish", closeSocket);
            }
            sendJson(
              res,
              status,
              { error: sanitizeErrorPaths(error?.message || String(error)) },
              reqOrigin,
              false,
              status === 413 || status === 408 ? { Connection: "close" } : null
            );
            if (shouldCloseSocket && res.writableFinished) {
              closeSocket();
            }
            return;
          }
          if (!body || typeof body !== "object" || Array.isArray(body)) {
            sendJson(res, 400, { error: "invalid settings payload" }, reqOrigin);
            return;
          }
          try {
            const saved = await saveSettings(body, body.reset === true);
            sendJson(res, 200, saved, reqOrigin);
          } catch (error) {
            const errStatus = Number.isInteger(error?.statusCode) && error.statusCode >= 400 && error.statusCode < 600
              ? error.statusCode
              : 500;
            sendJson(res, errStatus, { error: sanitizeErrorPaths(error?.message || String(error)) }, reqOrigin);
          }
          return;
        }
        sendJson(res, 405, { error: "method not allowed" }, reqOrigin, false, { Allow: "GET, HEAD, POST, OPTIONS" });
        return;
      }

      if (method !== "GET" && method !== "HEAD") {
        sendJson(res, 405, { error: "method not allowed" }, reqOrigin, false, { Allow: "GET, HEAD, OPTIONS" });
        return;
      }

      if (url.pathname === "/api/data") {
        if (!tokenOk || disallowedFetchSite || (rawOrigin && !reqOrigin && forwardedInfo.hasForwardedHeaders)) {
          sendJson(res, 403, { error: "forbidden origin" }, "", headOnly);
          return;
        }
        try {
          const freshParam = url.searchParams.get("fresh") || url.searchParams.get("bypass_cache") || "";
          const data = await queryReport({
            period: url.searchParams.get("period") || "default",
            start: url.searchParams.get("start") || "",
            end: url.searchParams.get("end") || "",
            model: url.searchParams.get("model") || "",
            q: url.searchParams.get("q") || "",
            source: url.searchParams.get("source") || "",
            limit: url.searchParams.get("limit") || 250,
            offset: url.searchParams.get("offset") || 0,
            bypassCache: freshParam === "1" || freshParam === "true",
          });
          sendJson(res, 200, data, reqOrigin, headOnly);
        } catch (error) {
          sendJson(res, 500, { error: sanitizeErrorPaths(error?.message || String(error)) }, reqOrigin, headOnly);
        }
        return;
      }

      if (url.pathname === "/api/reconcile") {
        if (!tokenOk || disallowedFetchSite || (rawOrigin && !reqOrigin && forwardedInfo.hasForwardedHeaders)) {
          sendJson(res, 403, { error: "forbidden origin" }, "", headOnly);
          return;
        }
        try {
          const freshParam = url.searchParams.get("fresh") || url.searchParams.get("bypass_cache") || "";
          const data = await queryReconcile({
            period: url.searchParams.get("period") || "default",
            start: url.searchParams.get("start") || "",
            end: url.searchParams.get("end") || "",
            source: url.searchParams.get("source") || "",
            bypassCache: freshParam === "1" || freshParam === "true",
          });
          sendJson(res, 200, data, reqOrigin, headOnly);
        } catch (error) {
          sendJson(res, 500, { error: sanitizeErrorPaths(error?.message || String(error)) }, reqOrigin, headOnly);
        }
        return;
      }

      if (url.pathname === "/api/health") {
        sendJson(res, 200, { service: "codex-gpt-usage", ok: true, worker_alive: isWorkerAlive(workerProc) }, reqOrigin, headOnly);
        return;
      }
      if (url.pathname === "/" || url.pathname === "/index.html") {
        return await sendHydratedIndex(res, url, headOnly, { pageToken, port: actualPort, extraOrigin: forwardedOrigin });
      }
      if (url.pathname === "/app.js") {
        return sendStatic(res, path.join(STATIC, "app.js"), "text/javascript; charset=utf-8", headOnly);
      }
      if (url.pathname === "/style.css") {
        return sendStatic(res, path.join(STATIC, "style.css"), "text/css; charset=utf-8", headOnly);
      }
      if (url.pathname === "/icon.svg") {
        return sendStatic(res, STATIC_ICON, "image/svg+xml", headOnly, "default-src 'none'");
      }
      sendJson(res, 404, { error: "not found" }, reqOrigin, headOnly);
    } catch (unhandled) {
      if (!res.headersSent && !res.writableEnded && !res.destroyed) {
        sendJson(res, 500, { error: sanitizeErrorPaths(unhandled?.message || "internal server error") });
      } else if (!res.writableEnded && !res.destroyed) {
        try { res.end(); } catch {}
      }
    }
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

  // Persistent post-listen error handler prevents unhandled 'error' events from crashing the Magpie host
  server.on("error", () => {});

  const myGen = ++activeServerGen;
  shuttingDown = false;
  invalidateQueryCache();
  let stopped = false;
  let stopPromise = null;
  const shutdownChildren = ({ immediate = false } = {}) => {
    if (stopped) return;
    stopped = true;
    process.removeListener("exit", onProcessExit);
    if (myGen !== activeServerGen) return;
    shuttingDown = true;
    clearWorkerIdleTimer();
    lastZstIndexing = false;
    lastQuotaIndexing = false;
    stopWorker(workerProc, { immediate });
    for (const p of [...exitingWorkers]) {
      terminateProc(p, { immediate });
    }
    invalidateQueryCache();
  };
  const onProcessExit = () => { shutdownChildren({ immediate: true }); };
  process.once("exit", onProcessExit);
  server.once("close", () => { shutdownChildren(); });

  const stop = () => {
    if (stopPromise) return stopPromise;
    stopPromise = new Promise((resolve) => {
      // Only await workers if this server instance is still the active generation
      const procsToAwait = myGen === activeServerGen
        ? [...new Set([...(workerProc ? [workerProc] : []), ...exitingWorkers])]
        : [];
      shutdownChildren();
      const closeServer = new Promise((resClose) => {
        if (!server.listening) {
          resClose();
          return;
        }
        server.close(() => resClose());
        if (typeof server.closeAllConnections === "function") {
          server.closeAllConnections();
        }
      });
      // Budget strictly exceeds terminateProc's 1800ms SIGKILL deadline so stop() never leaks an exiting worker;
      // also check pid and listen on error/close so a same-tick failed spawn never stalls 2100ms.
      const waitOne = (procRef) => (
        procRef && procRef.pid && procRef.exitCode === null && procRef.signalCode === null
          ? new Promise((resW) => {
              let done = false;
              const finish = () => {
                if (done) return;
                done = true;
                clearTimeout(t);
                procRef.removeListener("exit", finish);
                procRef.removeListener("close", finish);
                procRef.removeListener("error", finish);
                resW();
              };
              const t = setTimeout(finish, 2100);
              if (typeof t.unref === "function") t.unref();
              procRef.once("exit", finish);
              procRef.once("close", finish);
              procRef.once("error", finish);
            })
          : Promise.resolve()
      );
      const waitWorkers = Promise.all(procsToAwait.map(waitOne));
      Promise.all([closeServer, waitWorkers]).then(() => resolve());
    });
    return stopPromise;
  };

  return { port: actualPort, url: `http://127.0.0.1:${actualPort}/`, pageToken, server, stop };
}

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "codex_usage.py"

spec = importlib.util.spec_from_file_location("codex_usage", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec is not None and spec.loader is not None
spec.loader.exec_module(module)


def _create_logs_db(db_path: Path, rows: list[tuple[int, int, int, str, str, str, str]], *, leave_wal_open: bool = False):
    """Create a realistic Codex logs_2.sqlite in WAL mode."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute(
        """
        CREATE TABLE logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            ts_nanos INTEGER NOT NULL,
            level TEXT NOT NULL,
            target TEXT NOT NULL,
            feedback_log_body TEXT,
            module_path TEXT,
            file TEXT,
            line INTEGER,
            thread_id TEXT,
            process_uuid TEXT,
            estimated_bytes INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.executemany(
        "INSERT INTO logs (id, ts, ts_nanos, level, target, feedback_log_body, thread_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    if leave_wal_open:
        return conn
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    # Ensure clean-closed WAL DB has no -wal or -shm files on disk
    for suffix in ("-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()
    return None


class CodexUsageTests(unittest.TestCase):
    def _env_sandbox(self, tmp: Path) -> tuple[dict[str, str | None], Path]:
        codex_home = tmp / "codex_home"
        cache_dir = tmp / "cache"
        settings_path = tmp / "config" / "settings.json"
        (codex_home / "sessions" / "2026" / "12" / "24").mkdir(parents=True)
        keys = ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")
        old = {k: os.environ.get(k) for k in keys}
        os.environ["HOME"] = str(tmp / "home")
        (tmp / "home").mkdir(exist_ok=True)
        os.environ["CODEX_HOME"] = str(codex_home)
        os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
        os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)
        return old, codex_home

    def _restore_env(self, old: dict[str, str | None]) -> None:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_privacy_wal_safety_exact_ttft_tool_speed_and_quota(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old_env, codex_home = self._env_sandbox(tmp)
            writer_conn = None
            try:
                # Place a dummy auth.json with secret sentinel; we assert it is NEVER read or leaked
                auth_f = codex_home / "auth.json"
                auth_f.write_text('{"access_token":"SECRET_AUTH_TOKEN_NEVER_READ"}', encoding="utf-8")

                now_utc = datetime.now(timezone.utc).replace(microsecond=0)
                t0 = now_utc - timedelta(seconds=60)
                tid = "00000000-0000-4000-8000-000000000122"
                ts0 = int(t0.timestamp())

                # Write realistic rollout JSONL with:
                # - Turn 1: reasoning + answer message + custom_tool_call (with secret prompt/reply/tool content)
                # - Turn 2: pure custom_tool_call (no reasoning, no message)
                rollout = codex_home / "sessions" / "2026" / "12" / "24" / f"rollout-test-{tid}.jsonl"
                iso = lambda ms: datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                base_ms = ts0 * 1000
                lines = [
                    {"timestamp": iso(base_ms), "type": "session_meta", "payload": {"id": tid, "originator": "Codex Desktop"}},
                    {"timestamp": iso(base_ms + 10), "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "effort": "xhigh"}},
                    {"timestamp": iso(base_ms + 20), "type": "response_item", "payload": {"type": "message", "role": "user", "content": "SECRET_USER_PROMPT_TEXT"}},
                    {"timestamp": iso(base_ms + 25), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 25, "completed_at_ms": base_ms + 25, "item": {"type": "UserMessage", "id": "u1"}}},
                    {"timestamp": iso(base_ms + 4500), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 1500, "completed_at_ms": base_ms + 4500, "item": {"type": "Reasoning", "id": "rs_turn1"}}},
                    {"timestamp": iso(base_ms + 4505), "type": "response_item", "payload": {"type": "reasoning", "id": "rs_turn1", "summary": "SECRET_THINKING_TEXT"}},
                    {"timestamp": iso(base_ms + 6500), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 4510, "completed_at_ms": base_ms + 6500, "item": {"type": "AgentMessage", "id": "msg_turn1"}}},
                    {"timestamp": iso(base_ms + 6505), "type": "response_item", "payload": {"type": "message", "id": "msg_turn1", "role": "assistant", "content": "SECRET_ASSISTANT_REPLY"}},
                    {"timestamp": iso(base_ms + 9500), "type": "response_item", "payload": {"type": "custom_tool_call", "id": "ctc_turn1", "name": "apply_patch", "input": "SECRET_TOOL_INPUT"}},
                    {"timestamp": iso(base_ms + 9600), "type": "token_usage_record", "payload": {
                        "thread_id": tid, "model": "gpt-6.3-astra", "response_id": "resp_turn1",
                        "usage": {"input_tokens": 140000, "cached_input_tokens": 138000, "cache_write_input_tokens": 0, "output_tokens": 400, "reasoning_output_tokens": 150, "total_tokens": 140400},
                    }},
                    {"timestamp": iso(base_ms + 9650), "type": "response_item", "payload": {"type": "custom_tool_call_output", "id": "ctco1", "output": "SECRET_TOOL_OUTPUT"}},
                    {"timestamp": iso(base_ms + 9660), "type": "event_msg", "payload": {
                        "type": "token_count",
                        "rate_limits": {
                            "limit_id": "codex",
                            "plan_type": "prolite",
                            "primary": {"used_percent": 25.0, "window_minutes": 10080, "resets_at": ts0 + 500000},
                            "credits": {"has_credits": True, "unlimited": False, "balance": "1234.50"},
                        },
                    }},
                    # Turn 2: pure custom_tool_call (NO reasoning, NO message -> only logs_2.sqlite knows its TTFT!)
                    {"timestamp": iso(base_ms + 15650), "type": "response_item", "payload": {"type": "custom_tool_call", "id": "ctc_turn2", "name": "exec", "input": "echo hi"}},
                    {"timestamp": iso(base_ms + 15700), "type": "token_usage_record", "payload": {
                        "thread_id": tid, "model": "gpt-6.3-astra", "response_id": "resp_turn2",
                        "usage": {"input_tokens": 141000, "cached_input_tokens": 140000, "cache_write_input_tokens": 0, "output_tokens": 200, "reasoning_output_tokens": 0, "total_tokens": 141200},
                    }},
                ]
                rollout.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

                # 1. Clean-closed WAL logs_2.sqlite (NO -wal/-shm on disk) -> MUST use immutable=1 and NEVER create -wal/-shm!
                db_path = codex_home / "logs_2.sqlite"
                log_rows = [
                    (100, ts0, 40_000_000, "INFO", "feedback_tags", 'model="gpt-6.3-astra" effort=Some(XHigh) tags_json={"service_tier":"priority"}', tid),
                    (101, ts0, 50_000_000, "INFO", "feedback_tags", 'endpoint="/responses" auth_mode="Chatgpt"', tid),
                    (102, ts0 + 1, 500_000_000, "DEBUG", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_turn1"', tid),
                    (103, ts0 + 4, 500_000_000, "DEBUG", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_turn1"', tid),
                    (104, ts0 + 4, 510_000_000, "DEBUG", "codex_core::stream_events_utils", 'Output item item_type="message" item_id="msg_turn1"', tid),
                    (105, ts0 + 6, 500_000_000, "DEBUG", "codex_core::stream_events_utils", 'Output item item_type="message" item_id="msg_turn1"', tid),
                    (106, ts0 + 6, 510_000_000, "DEBUG", "codex_core::stream_events_utils", 'Output item item_type="custom_tool_call" item_id="ctc_turn1"', tid),
                    (107, ts0 + 9, 600_000_000, "INFO", "feedback_tags", 'last_model_response_id="resp_turn1"', tid),
                    # Turn 2 pure tool call: send at +9.700s, tool starts streaming at +11.700s (TTFT = 2.000s!), exec at +15.650s (decode = 3.950s)
                    (108, ts0 + 9, 700_000_000, "INFO", "feedback_tags", 'endpoint="/responses" auth_mode="Chatgpt"', tid),
                    (109, ts0 + 11, 700_000_000, "DEBUG", "codex_core::stream_events_utils", 'Output item item_type="custom_tool_call" item_id="ctc_turn2"', tid),
                    (110, ts0 + 15, 650_000_000, "INFO", "codex_core::stream_events_utils", f"exec thread_id={tid}", tid),
                    (111, ts0 + 15, 700_000_000, "INFO", "feedback_tags", 'last_model_response_id="resp_turn2"', tid),
                ]
                _create_logs_db(db_path, log_rows, leave_wal_open=False)
                self.assertFalse((codex_home / "logs_2.sqlite-wal").exists())
                self.assertFalse((codex_home / "logs_2.sqlite-shm").exists())

                store = module.CodexUsageStore()
                rep = store.query_report(period="all", limit=50)
                self.assertEqual(rep["sqlite"]["mode"], "immutable_ro")
                # CRITICAL WAL SAFETY ASSERTION: clean-closed DB MUST NOT get -wal or -shm created!
                self.assertFalse((codex_home / "logs_2.sqlite-wal").exists(), "immutable read must never create -wal!")
                self.assertFalse((codex_home / "logs_2.sqlite-shm").exists(), "immutable read must never create -shm!")

                # Verify exact TTFT, answer TTFT, thinking duration, non-exec tool done_ms, priority 2x cost, and official quota!
                self.assertEqual(rep["totals"]["requests"], 2)
                self.assertEqual(rep["totals"]["sqlite_ttft_count"], 2)
                self.assertAlmostEqual(rep["totals"]["ttft_coverage"], 1.0)
                r2, r1 = rep["requests"][0], rep["requests"][1]  # newest first
                # Turn 1: send=50ms, first_item=1500ms -> TTFT=1450ms; first_msg=4510ms -> ans=4460ms; think=3000ms; done=9500ms -> dur=9450ms!
                self.assertEqual(r1["ttft_ms"], 1450)
                self.assertEqual(r1["tt_answer_ms"], 4460)
                self.assertEqual(r1["thinking_ms"], 3000)
                self.assertEqual(r1["duration_ms"], 9450)
                self.assertEqual(r1["decode_ms"], 8000)
                self.assertAlmostEqual(r1["speed"], 50.0, places=1)
                self.assertEqual(r1["service_tier"], "priority")
                # Priority tier multiplier (2x base gpt-6.3-astra $4/$20/$0.20)
                expected_p1 = round(((2000 * 4.0 + 138000 * 0.20 + 400 * 20.0) / 1e6) * 2.0, 6)
                self.assertAlmostEqual(r1["cost"], expected_p1, places=5)

                # Turn 2 pure tool call: send=9700ms, first_item=11700ms -> TTFT=2000ms; done=15650ms -> dur=5950ms, dec=3950ms -> 50.6 tok/s
                self.assertEqual(r2["ttft_ms"], 2000)
                self.assertEqual(r2["duration_ms"], 5950)
                self.assertEqual(r2["timing_source"], "sqlite_log")
                self.assertEqual(r2["first_item_type"], "custom_tool_call")
                self.assertAlmostEqual(r2["speed"], 50.6, places=1)

                # Embedded official quota
                self.assertIsNotNone(rep["quota"])
                self.assertEqual(rep["quota"]["plan_type"], "prolite")
                self.assertEqual(rep["quota"]["buckets"][0]["remaining_percent"], 75.0)
                self.assertEqual(rep["quota"]["credits"]["balance"], 1234.5)

                # Strict ZERO-CONTENT privacy check across report JSON & all cache files
                blob_json = json.dumps(rep)
                for secret in ("SECRET_AUTH_TOKEN_NEVER_READ", "SECRET_USER_PROMPT_TEXT", "SECRET_THINKING_TEXT", "SECRET_ASSISTANT_REPLY", "SECRET_TOOL_INPUT", "SECRET_TOOL_OUTPUT"):
                    self.assertNotIn(secret, blob_json)
                for cf in (tmp / "cache").rglob("*"):
                    if cf.is_file():
                        txt = cf.read_text(encoding="utf-8", errors="replace")
                        for secret in ("SECRET_AUTH_TOKEN_NEVER_READ", "SECRET_USER_PROMPT_TEXT", "SECRET_THINKING_TEXT", "SECRET_ASSISTANT_REPLY", "SECRET_TOOL_INPUT", "SECRET_TOOL_OUTPUT"):
                            self.assertNotIn(secret, txt)

                # 2. Active WAL mode test: keep a live writer connection open in WAL mode, append new log rows,
                #    verify incremental read works AND immediately closes so writer can checkpoint(TRUNCATE) freely!
                writer_conn = sqlite3.connect(str(db_path))
                writer_conn.execute("PRAGMA journal_mode = WAL")
                writer_conn.execute(
                    "INSERT INTO logs (id, ts, ts_nanos, level, target, feedback_log_body, thread_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (112, ts0 + 20, 0, "INFO", "feedback_tags", 'endpoint="/responses" auth_mode="Chatgpt"', tid),
                )
                writer_conn.commit()
                self.assertTrue((codex_home / "logs_2.sqlite-wal").exists())

                rep_wal = store.query_report(period="all", limit=50)
                self.assertEqual(rep_wal["sqlite"]["mode"], "wal_ro_short")
                self.assertEqual(rep_wal["sqlite"]["last_id"], 112)
                # Writer MUST be able to truncate WAL immediately (proving our reader released all locks!)
                busy, _log, _ckpt = writer_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                self.assertEqual(busy, 0, "Reader must never hold open WAL snapshot blocking checkpoint!")
                writer_conn.close()
                writer_conn = None

                # 3. Strict Plaintext Zero-SQLite Mode (use_logs_sqlite=False)
                module.save_ui_settings({"use_logs_sqlite": False})
                rep_plain = store.query_report(period="all", limit=50)
                self.assertEqual(rep_plain["sqlite"]["mode"], "disabled")
                r2_p, r1_p = rep_plain["requests"][0], rep_plain["requests"][1]
                # Turn 1 still gets rollout-estimated TTFT from item_completed.started_at_ms!
                self.assertEqual(r1_p["timing_source"], "rollout")
                self.assertGreater(r1_p["ttft_ms"], 1000)
                # Turn 2 pure tool call degrades gracefully to duration-only with 0 TTFT
                self.assertEqual(r2_p["timing_source"], "rollout_dur_only")
                self.assertEqual(r2_p["ttft_ms"], 0)
            finally:
                if writer_conn is not None:
                    try:
                        writer_conn.close()
                    except Exception:
                        pass
                self._restore_env(old_env)

    def test_series_bucketing_above_4000_preserves_exact_sums(self) -> None:
        base_ms = 1798000000_000
        recs = []
        tok_sum = 0
        cost_sum = 0.0
        for i in range(4500):
            m = "gpt-6.3-astra" if i % 3 else "gpt-6.2-sol"
            inp = 10000 + (i % 13) * 100
            cr = 9000
            out = 100 + (i % 7) * 20
            tok = inp + out
            cost = 0.015 if m == "gpt-6.3-astra" else 0.008
            tok_sum += tok
            cost_sum += cost
            recs.append({
                "ts_ms": base_ms + i * 30_000,
                "model": m,
                "tokens": tok,
                "input_total": inp,
                "cache_read": cr,
                "cost": cost,
                "ttft_ms": 1800,
                "tt_answer_ms": 3200,
                "thinking_ms": 1400,
                "duration_ms": 5000,
                "speed": 52.0,
                "speed_kind": "decode",
                "cache_hit": cr / inp,
            })
        ser = module._build_series(recs, ["gpt-6.3-astra", "gpt-6.2-sol"])
        self.assertTrue(ser["bucketed"])
        self.assertEqual(ser["raw_count"], 4500)
        self.assertLess(ser["count"], 3000)
        self.assertEqual(sum(ser["rc"]), 4500)
        self.assertEqual(sum(ser["tok"]), tok_sum)
        self.assertAlmostEqual(sum(ser["cost"]) / 100_000.0, cost_sum, places=2)

    def test_magpie_service_security_restart_and_boot_sandbox(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            (tmp / "home").mkdir()
            (tmp / "codex_home" / "sessions").mkdir(parents=True)
            env = {
                **os.environ,
                "HOME": str(tmp / "home"),
                "CODEX_HOME": str(tmp / "codex_home"),
                "CODEX_USAGE_CACHE_DIR": str(tmp / "cache"),
                "CODEX_USAGE_SETTINGS_PATH": str(tmp / "config" / "settings.json"),
            }

            e2e_js = r"""
import assert from "node:assert/strict";
import http from "node:http";
import plugin from "./index.mjs";

const getFreePort = async () => {
  const s = http.createServer();
  await new Promise((r) => s.listen(0, "127.0.0.1", r));
  const p = s.address().port;
  await new Promise((r) => s.close(r));
  return p;
};

const p1 = await getFreePort();
const s1 = await plugin.server(null, { port: p1 });
// Concurrent stop() + plugin.server() must return fresh healthy s2
const stopP = s1.stop();
const p2 = await getFreePort();
const s2 = await plugin.server(null, { port: p2 });
await stopP;
assert.notEqual(s1, s2);

try {
  // 1. Health + Security headers + SSR CSP
  const hRes = await fetch(`http://127.0.0.1:${s2.port}/api/health`);
  assert.equal(hRes.status, 200);
  assert.equal(hRes.headers.get("x-content-type-options"), "nosniff");
  assert.equal(hRes.headers.get("referrer-policy"), "no-referrer");

  const idxRes = await fetch(`http://127.0.0.1:${s2.port}/`);
  assert.equal(idxRes.status, 200);
  const csp = idxRes.headers.get("content-security-policy") || "";
  assert.ok(csp.includes("object-src 'none'"));
  assert.ok(!csp.includes("frame-ancestors"), "CSP must not block Magpie native desktop window embedding");
  assert.ok(csp.includes(`connect-src 'self' http://127.0.0.1:${s2.port}`), "CSP must allow sandboxed WKWebView connect-src to explicit loopback origin");
  const idxHtml = await idxRes.text();
  const tokMatch = idxHtml.match(/window\.__PAGE_TOKEN__="([a-f0-9]+)"/);
  assert.ok(tokMatch && tokMatch[1].length >= 32, "Hydrated index must inject per-boot page token");
  const pageToken = tokMatch[1];

  // 1b. Magpie sandboxed iframe (Origin: null) CORS preflight + token-gated GET/POST
  const optNull = await fetch(`http://127.0.0.1:${s2.port}/api/data`, {
    method: "OPTIONS",
    headers: { Origin: "null", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-page-token" },
  });
  assert.equal(optNull.status, 204);
  assert.equal(optNull.headers.get("access-control-allow-origin"), "null");
  assert.ok((optNull.headers.get("access-control-allow-headers") || "").includes("X-Page-Token"));

  const optEvil = await fetch(`http://127.0.0.1:${s2.port}/api/data`, {
    method: "OPTIONS",
    headers: { Origin: "https://evil.example", "Access-Control-Request-Method": "GET" },
  });
  assert.equal(optEvil.status, 403);

  const nullGetNoTok = await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today`, {
    headers: { Origin: "null" },
  });
  assert.equal(nullGetNoTok.headers.get("access-control-allow-origin"), null);

  const nullGetWithTok = await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today`, {
    headers: { Origin: "null", "X-Page-Token": pageToken },
  });
  assert.equal(nullGetWithTok.status, 200);
  assert.equal(nullGetWithTok.headers.get("access-control-allow-origin"), "null");

  const nullPostNoTok = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "null" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(nullPostNoTok.status, 403);

  const nullPostWithTok = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "null", "X-Page-Token": pageToken },
    body: JSON.stringify({ rows_per_page: 25 }),
  });
  assert.equal(nullPostWithTok.status, 200);
  assert.equal(nullPostWithTok.headers.get("access-control-allow-origin"), "null");

  // 2. Host header DNS rebinding defense -> 403
  const badHost = await new Promise((resolve, reject) => {
    const req = http.request({ host: "127.0.0.1", port: s2.port, path: "/api/health", headers: { Host: "evil.example", Connection: "close" } }, (res) => {
      res.resume(); res.on("end", () => resolve(res.statusCode));
    });
    req.on("error", reject); req.end();
  });
  assert.equal(badHost, 403);

  // 3. Cross-origin CSRF + cross-site Sec-Fetch-Site -> 403
  const badOrigin = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "https://evil.example" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(badOrigin.status, 403);

  const badSite = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Sec-Fetch-Site": "cross-site" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(badSite.status, 403);

  // 4. Strict MIME essence -> 415
  const badMime = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "text/plain; x=application/json" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(badMime.status, 415);

  // 5. Oversized payload -> 413
  const tooBig = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pad: "x".repeat(12000) }),
  });
  assert.equal(tooBig.status, 413);

  // 6. Valid loopback POST (even inside Magpie cross-scheme iframe) + GET /api/data reflects saved setting
  const okSave = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json; charset=utf-8", Origin: `http://[::1]:${s2.port}`, "Sec-Fetch-Site": "cross-site" },
    body: JSON.stringify({ use_logs_sqlite: false, rows_per_page: 35 }),
  });
  assert.equal(okSave.status, 200);
  const saved = await okSave.json();
  assert.equal(saved.use_logs_sqlite, false);
  assert.equal(saved.rows_per_page, 35);

  const dataRes = await (await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today`)).json();
  assert.equal(dataRes.sqlite.mode, "disabled");
  assert.equal(dataRes.settings.rows_per_page, 35);
} finally {
  await s2.stop();
}
console.log("SERVICE_E2E_OK");
"""
            res = subprocess.run(
                ["node", "--input-type=module", "-e", e2e_js],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(res.returncode, 0, f"Service E2E failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            self.assertIn("SERVICE_E2E_OK", res.stdout)

            # Boot.js sandbox check: sync throw + non-loopback rejection
            boot_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const src = fs.readFileSync("./page/boot.js", "utf8");
const runBoot = (magpieObj) => new Promise((resolve) => {
  const ctx = vm.createContext({
    URL, Promise, Number, String, setTimeout,
    navigator: { language: "en-US" },
    location: { href: "http://127.0.0.1:3499/boot.html", replace: (u) => resolve(u) },
    window: { magpie: magpieObj },
  });
  vm.runInContext(src, ctx);
});

const u1 = await runBoot({
  ready: Promise.resolve({ lang: "zh-CN", theme: "dark" }),
  options: { get() { throw new Error("sync boom"); } },
  service: "https://evil.example/phish",
});
assert.equal(u1, "http://127.0.0.1:3499/?lang=zh&theme=dark");

const u2 = await runBoot({
  ready: Promise.resolve({ lang: "en", theme: "light" }),
  options: { get: () => Promise.resolve({ port: 4123 }) },
  service: "http://localhost:4123/",
});
assert.equal(u2, "http://localhost:4123/?lang=en&theme=light");
console.log("BOOT_OK");
"""
            res_b = subprocess.run(
                ["node", "--input-type=module", "-e", boot_js],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(res_b.returncode, 0, f"boot.js test failed:\n{res_b.stdout}\n{res_b.stderr}")
            self.assertIn("BOOT_OK", res_b.stdout)

            # Built static assets parity
            self.assertEqual((ROOT / "ui" / "app.js").read_bytes(), (ROOT / "static" / "app.js").read_bytes())
            self.assertEqual((ROOT / "ui" / "style.css").read_bytes(), (ROOT / "static" / "style.css").read_bytes())


if __name__ == "__main__":
    unittest.main()

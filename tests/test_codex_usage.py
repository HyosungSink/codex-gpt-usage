from __future__ import annotations

import gzip
import importlib.util
import json
import os
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "codex_usage.py"

spec = importlib.util.spec_from_file_location("codex_usage", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec is not None and spec.loader is not None
spec.loader.exec_module(module)


def _create_logs_db(
    db_path: Path,
    rows: list[tuple[int, int, int, str, str, str, str]],
    *,
    leave_wal_open: bool = False,
    create_ts_index: bool = True,
):
    """Create a realistic Codex logs_<N>.sqlite in WAL mode."""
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
    if create_ts_index:
        conn.execute("CREATE INDEX idx_logs_ts ON logs(ts DESC, ts_nanos DESC, id DESC)")
    conn.executemany(
        "INSERT INTO logs (id, ts, ts_nanos, level, target, feedback_log_body, thread_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    if leave_wal_open:
        return conn
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    for suffix in ("-wal", "-shm", "-journal"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()
    return None


def _iso_ms(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class CodexUsageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_extra_homes = os.environ.pop("CODEX_EXTRA_HOMES", None)

    def tearDown(self) -> None:
        if self._saved_extra_homes is None:
            os.environ.pop("CODEX_EXTRA_HOMES", None)
        else:
            os.environ["CODEX_EXTRA_HOMES"] = self._saved_extra_homes

    def _env_sandbox(self, tmp: Path) -> tuple[dict[str, str | None], Path]:
        codex_home = tmp / "codex_home"
        cache_dir = tmp / "cache"
        settings_path = tmp / "config" / "settings.json"
        (codex_home / "sessions" / "2026" / "12" / "24").mkdir(parents=True)
        keys = ("HOME", "CODEX_HOME", "CODEX_EXTRA_HOMES", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")
        old = {k: os.environ.get(k) for k in keys}
        os.environ["HOME"] = str(tmp / "home")
        (tmp / "home").mkdir(exist_ok=True)
        os.environ["CODEX_HOME"] = str(codex_home)
        os.environ.pop("CODEX_EXTRA_HOMES", None)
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
                auth_f = codex_home / "auth.json"
                auth_f.write_text('{"access_token":"SECRET_AUTH_TOKEN_NEVER_READ"}', encoding="utf-8")

                now_utc = datetime.now(timezone.utc).replace(microsecond=0)
                t0 = now_utc - timedelta(seconds=60)
                tid = "00000000-0000-4000-8000-000000000122"
                ts0 = int(t0.timestamp())

                rollout = codex_home / "sessions" / "2026" / "12" / "24" / f"rollout-test-{tid}.jsonl"
                base_ms = ts0 * 1000
                lines = [
                    {"timestamp": _iso_ms(base_ms), "type": "session_meta", "payload": {"id": tid, "originator": "Codex Desktop"}},
                    {"timestamp": _iso_ms(base_ms + 10), "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "effort": "xhigh", "service_tier": "priority"}},
                    {"timestamp": _iso_ms(base_ms + 20), "type": "response_item", "payload": {"type": "message", "role": "user", "content": "SECRET_USER_PROMPT_TEXT"}},
                    {"timestamp": _iso_ms(base_ms + 25), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 25, "completed_at_ms": base_ms + 25, "item": {"type": "UserMessage", "id": "u1"}}},
                    {"timestamp": _iso_ms(base_ms + 4500), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 1500, "completed_at_ms": base_ms + 4500, "item": {"type": "Reasoning", "id": "rs_turn1"}}},
                    {"timestamp": _iso_ms(base_ms + 4505), "type": "response_item", "payload": {"type": "reasoning", "id": "rs_turn1", "summary": "SECRET_THINKING_TEXT"}},
                    {"timestamp": _iso_ms(base_ms + 6500), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 4510, "completed_at_ms": base_ms + 6500, "item": {"type": "AgentMessage", "id": "msg_turn1"}}},
                    {"timestamp": _iso_ms(base_ms + 6505), "type": "response_item", "payload": {"type": "message", "id": "msg_turn1", "role": "assistant", "content": "SECRET_ASSISTANT_REPLY"}},
                    {"timestamp": _iso_ms(base_ms + 9500), "type": "response_item", "payload": {"type": "custom_tool_call", "id": "ctc_turn1", "name": "apply_patch", "input": "SECRET_TOOL_INPUT"}},
                    {"timestamp": _iso_ms(base_ms + 9600), "type": "token_usage_record", "payload": {
                        "thread_id": tid, "model": "gpt-6.3-astra", "response_id": "resp_turn1",
                        "usage": {"input_tokens": 140000, "cached_input_tokens": 138000, "cache_write_input_tokens": 0, "output_tokens": 400, "reasoning_output_tokens": 150, "total_tokens": 140400},
                    }},
                    {"timestamp": _iso_ms(base_ms + 9650), "type": "response_item", "payload": {"type": "custom_tool_call_output", "id": "ctco1", "output": "SECRET_TOOL_OUTPUT"}},
                    {"timestamp": _iso_ms(base_ms + 9660), "type": "event_msg", "payload": {
                        "type": "token_count",
                        "rate_limits": {
                            "limit_id": "codex",
                            "plan_type": "prolite",
                            "primary": {"used_percent": 25.0, "window_minutes": 10080, "resets_at": ts0 + 500000, "secret_extra": "SECRET_QUOTA_EXTRA"},
                            "credits": {"has_credits": True, "unlimited": False, "balance": "1234.50", "secret_credit": "SECRET_CREDIT_FIELD"},
                        },
                    }},
                    # Turn 2: pure custom_tool_call (reset service_tier to default)
                    {"timestamp": _iso_ms(base_ms + 9680), "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "effort": "", "service_tier": "default"}},
                    {"timestamp": _iso_ms(base_ms + 15650), "type": "response_item", "payload": {"type": "custom_tool_call", "id": "ctc_turn2", "name": "exec", "input": "echo hi"}},
                    {"timestamp": _iso_ms(base_ms + 15700), "type": "token_usage_record", "payload": {
                        "thread_id": tid, "model": "gpt-6.3-astra", "response_id": "resp_turn2",
                        "usage": {"input_tokens": 141000, "cached_input_tokens": 140000, "cache_write_input_tokens": 0, "output_tokens": 200, "reasoning_output_tokens": 0, "total_tokens": 141200},
                    }},
                ]
                rollout.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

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
                self.assertFalse((codex_home / "logs_2.sqlite-wal").exists(), "immutable read must never create -wal!")
                self.assertFalse((codex_home / "logs_2.sqlite-shm").exists(), "immutable read must never create -shm!")

                self.assertEqual(rep["totals"]["requests"], 2)
                self.assertEqual(rep["totals"]["sqlite_ttft_count"], 2)
                self.assertAlmostEqual(rep["totals"]["ttft_coverage"], 1.0)
                r2, r1 = rep["requests"][0], rep["requests"][1]
                # Turn 1: send=50ms, first_item=1500ms -> TTFT=1450ms; first_msg=4510ms -> ans=4460ms; think=3000ms; done=9600ms (sq_span.done_ms) -> dur=9550ms!
                self.assertEqual(r1["ttft_ms"], 1450)
                self.assertEqual(r1["tt_answer_ms"], 4460)
                self.assertEqual(r1["thinking_ms"], 3000)
                self.assertEqual(r1["duration_ms"], 9550)
                self.assertEqual(r1["decode_ms"], 8100)
                self.assertAlmostEqual(r1["speed"], 49.4, places=1)
                self.assertEqual(r1["service_tier"], "priority")
                expected_p1 = round(((2000 * 8.0 + 138000 * 0.40 + 400 * 40.0) / 1e6) * 2.0, 6)
                self.assertAlmostEqual(r1["cost"], expected_p1, places=5)

                # Turn 2 cleared effort cleanly when turn_context set effort=""; done=15700ms (sq_span.done_ms) -> dur=6000ms, dec=4000ms -> 50.0 tok/s
                self.assertEqual(r2["effort"], "")
                self.assertEqual(r2["ttft_ms"], 2000)
                self.assertEqual(r2["duration_ms"], 6000)
                self.assertEqual(r2["timing_source"], "sqlite_log")
                self.assertEqual(r2["first_item_type"], "custom_tool_call")
                self.assertAlmostEqual(r2["speed"], 50.0, places=1)

                # Embedded official quota + allowlist sanitization
                self.assertIsNotNone(rep["quota"])
                self.assertEqual(rep["quota"]["plan_type"], "prolite")
                self.assertEqual(rep["quota"]["limit_id"], "codex")
                self.assertFalse(rep["quota"]["buckets"][0]["expired"])
                self.assertEqual(rep["quota"]["buckets"][0]["remaining_percent"], 75.0)
                self.assertEqual(rep["quota"]["credits"]["balance"], 1234.5)

                # Privacy: zero secret text & zero $HOME / absolute path in cache keys
                blob_json = json.dumps(rep)
                secrets = (
                    "SECRET_AUTH_TOKEN_NEVER_READ", "SECRET_USER_PROMPT_TEXT", "SECRET_THINKING_TEXT",
                    "SECRET_ASSISTANT_REPLY", "SECRET_TOOL_INPUT", "SECRET_TOOL_OUTPUT",
                    "SECRET_QUOTA_EXTRA", "SECRET_CREDIT_FIELD", str(codex_home),
                )
                for secret in secrets:
                    self.assertNotIn(secret, blob_json)
                for cf in (tmp / "cache").rglob("*"):
                    if cf.is_file():
                        # 0600 file permissions check
                        self.assertEqual(stat.S_IMODE(cf.stat().st_mode), 0o600)
                        txt = cf.read_text(encoding="utf-8", errors="replace")
                        for secret in secrets:
                            self.assertNotIn(secret, txt)

                # Active WAL mode test: incremental read closes immediately so writer can checkpoint(TRUNCATE)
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
                busy, _log, _ckpt = writer_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                self.assertEqual(busy, 0, "Reader must never hold open WAL snapshot blocking checkpoint!")
                writer_conn.close()
                writer_conn = None

                # Plaintext Zero-SQLite Mode still preserves rollout service_tier ("priority")!
                module.save_ui_settings({"use_logs_sqlite": False})
                rep_plain = store.query_report(period="all", limit=50)
                self.assertEqual(rep_plain["sqlite"]["mode"], "disabled")
                r2_p, r1_p = rep_plain["requests"][0], rep_plain["requests"][1]
                self.assertEqual(r1_p["timing_source"], "rollout")
                self.assertEqual(r1_p["service_tier"], "priority")
                self.assertAlmostEqual(r1_p["cost"], expected_p1, places=5)
                self.assertEqual(r2_p["timing_source"], "rollout_dur_only")
                self.assertEqual(r2_p["ttft_ms"], 0)
            finally:
                if writer_conn is not None:
                    try:
                        writer_conn.close()
                    except Exception:
                        pass
                self._restore_env(old_env)

    def test_mixed_token_count_fallback_compaction_and_archive_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old_env, codex_home = self._env_sandbox(tmp)
            try:
                now_ms = int(datetime.now(timezone.utc).timestamp() * 1000) - 60_000
                tid = "11111111-2222-7333-8444-555555555555"

                # File 1: token_count BEFORE token_usage_record + empty response_id -> MUST NOT double count or clear item_ids!
                mixed_file = codex_home / "sessions" / "2026" / "12" / "24" / f"rollout-mixed-{tid}.jsonl"
                mixed_lines = [
                    {"timestamp": _iso_ms(now_ms), "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "effort": "high"}},
                    {"timestamp": _iso_ms(now_ms + 100), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": now_ms + 100, "completed_at_ms": now_ms + 100, "item": {"type": "UserMessage", "id": "u1"}}},
                    {"timestamp": _iso_ms(now_ms + 1500), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": now_ms + 800, "completed_at_ms": now_ms + 1500, "item": {"type": "AgentMessage", "id": "m1"}}},
                    {"timestamp": _iso_ms(now_ms + 1550), "type": "event_msg", "payload": {
                        "type": "token_count",
                        "info": {"total_token_usage": {"total_tokens": 1100}, "last_token_usage": {"input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 100}},
                    }},
                    {"timestamp": _iso_ms(now_ms + 1600), "type": "token_usage_record", "payload": {
                        "model": "gpt-6.3-astra", "response_id": "",
                        "usage": {"input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 100, "reasoning_output_tokens": 0},
                    }},
                    {"timestamp": _iso_ms(now_ms + 3000), "type": "token_usage_record", "payload": {
                        "model": "gpt-6.3-astra", "response_id": "resp_2",
                        "usage": {"input_tokens": 2000, "cached_input_tokens": 1000, "output_tokens": 50, "reasoning_output_tokens": 0},
                    }},
                ]
                mixed_file.write_text("\n".join(json.dumps(x) for x in mixed_lines) + "\n", encoding="utf-8")

                recs, _ = module.parse_rollout_file(mixed_file)
                self.assertEqual(len(recs), 2, "Mixed token_count + token_usage_record must never double count!")
                self.assertEqual(recs[0]["thread_id"], tid, "Should extract UUID from filename when session_meta is absent")
                self.assertIn("m1", recs[0]["item_ids"], "token_count must not wipe token_usage_record turn accumulator!")
                self.assertEqual(recs[0]["rollout_first_item_ms"], now_ms + 800)

                # File 2: pure token_count-only file with compaction rollback + total_token_usage delta fallback
                tid2 = "22222222-3333-7444-8555-666666666666"
                tc_file = codex_home / "sessions" / "2026" / "12" / "24" / f"rollout-legacy-{tid2}.jsonl"
                tc_lines = [
                    {"timestamp": _iso_ms(now_ms + 5000), "type": "turn_context", "payload": {"model": "gpt-5.4"}},
                    {"timestamp": _iso_ms(now_ms + 6000), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 400, "output_tokens": 100, "total_tokens": 500}, "last_token_usage": {"input_tokens": 400, "output_tokens": 100}}}},
                    # Compaction drops total_tokens down to 300 -> must still emit!
                    {"timestamp": _iso_ms(now_ms + 7000), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 250, "output_tokens": 50, "total_tokens": 300}, "last_token_usage": {"input_tokens": 250, "output_tokens": 50}}}},
                    # Delta-only (no last_token_usage) -> 700 - 300 = 400 tokens
                    {"timestamp": _iso_ms(now_ms + 8000), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 550, "cached_input_tokens": 100, "output_tokens": 150, "total_tokens": 700}}}},
                ]
                tc_file.write_text("\n".join(json.dumps(x) for x in tc_lines) + "\n", encoding="utf-8")
                tc_recs, _ = module.parse_rollout_file(tc_file)
                self.assertEqual(len(tc_recs), 3)
                # Turn 2 left total_token_usage at (250 in, 50 out); turn 3 delta is 550-250=300 in, 150-50=100 out (400 total)
                self.assertEqual(tc_recs[2]["input_total"], 300)
                self.assertEqual(tc_recs[2]["output"], 100)

                # Put an older duplicate in archived_sessions with the same empty-response_id record -> active sessions/ must win with 0 dupes!
                arch_dir = codex_home / "archived_sessions"
                arch_dir.mkdir(parents=True)
                (arch_dir / f"rollout-mixed-{tid}.jsonl").write_text(mixed_file.read_text(encoding="utf-8"), encoding="utf-8")

                module.save_ui_settings({"include_archived": True, "use_logs_sqlite": False})
                store = module.CodexUsageStore()
                rep = store.query_report(period="all", limit=50)
                self.assertEqual(rep["totals"]["requests"], 5)  # 2 from mixed + 3 from legacy, NOT 7!
            finally:
                self._restore_env(old_env)

    def test_sqlite_discovery_symlink_journal_cold_start_and_cursor_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old_env, codex_home = self._env_sandbox(tmp)
            try:
                now_sec = int(datetime.now(timezone.utc).timestamp())
                tid = "33333333-4444-7555-8666-777777777777"

                # Create logs_1.sqlite and logs_3.sqlite (symlinked to real_dir/actual.sqlite) -> must pick logs_3.sqlite!
                _create_logs_db(codex_home / "logs_1.sqlite", [])
                real_dir = tmp / "real_db"
                real_dir.mkdir()
                real_db = real_dir / "actual.sqlite"
                # Insert 1 old row (30 days ago, id=1) + 1 recent non-matching row (id=500000) -> tests cold-start idx_logs_ts jump & cursor persistence on 0 matches!
                _create_logs_db(
                    real_db,
                    [
                        (1, now_sec - 30 * 86400, 0, "INFO", "feedback_tags", 'endpoint="/responses"', tid),
                        (500_000, now_sec - 30, 0, "INFO", "unrelated_target", "noise", tid),
                    ],
                )
                link_db = codex_home / "logs_3.sqlite"
                link_db.symlink_to(real_db)

                picked = module._find_logs_sqlite(codex_home)
                self.assertEqual(picked, link_db)

                # Place a -journal beside the RESOLVED real_db -> sidecar check MUST see it!
                journal = Path(str(real_db) + "-journal")
                journal.write_bytes(b"active-rollback-journal")
                self.assertTrue(module._sqlite_sidecars_exist(link_db.resolve()))
                journal.unlink()
                self.assertFalse(module._sqlite_sidecars_exist(link_db.resolve()))

                sq = module.SqliteTimingStore()
                meta1 = sq.sync_incremental(codex_home)
                self.assertEqual(meta1["mode"], "immutable_ro")
                self.assertEqual(meta1["last_id"], 500_000)

                # Reload from disk into a fresh SqliteTimingStore -> cursor 500_000 MUST have been persisted even with 0 matching spans!
                sq2 = module.SqliteTimingStore()
                sq2._load_cache()
                self.assertEqual(sq2._state["last_id"], 500_000)

                # Replace DB with a smaller truncated DB (different inode & MAX(id)=10 < 500_000) -> must detect rotation and persist reset!
                real_db.unlink()
                _create_logs_db(
                    real_db,
                    [(10, now_sec - 10, 0, "INFO", "unrelated_target", "after_rotation", tid)],
                )
                meta2 = sq2.sync_incremental(codex_home)
                self.assertEqual(meta2["last_id"], 10)

                # Deleting DB afterwards -> mode becomes missing and lookup returns None (no stale spans attached!)
                link_db.unlink()
                (codex_home / "logs_1.sqlite").unlink()
                meta3 = sq2.sync_incremental(codex_home)
                self.assertEqual(meta3["mode"], "missing")
                self.assertEqual(
                    sq2.lookup_with_id(item_ids=[], response_id="", thread_id=tid, end_ms=now_sec * 1000),
                    (None, None),
                )
            finally:
                self._restore_env(old_env)

    def test_nan_surrogates_corrupt_cache_self_healing_and_error_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old_env, codex_home = self._env_sandbox(tmp)
            try:
                # 1. Path redaction
                red = module._safe_error_text("OperationalError: unable to open /Users/alice/.codex/logs_2.sqlite")
                self.assertNotIn("/Users/alice", red)
                self.assertIn("<path>", red)

                # 2. Corrupt disk caches must self-heal cleanly
                cache_dir = tmp / "cache"
                cache_dir.mkdir(parents=True)
                (cache_dir / f"rollout-cache-v{module.CACHE_VERSION}.json").write_text(
                    json.dumps({"version": module.CACHE_VERSION, "files": {"bad": {"sig": 123, "records": ["corrupt"]}}}),
                    encoding="utf-8",
                )
                (cache_dir / f"sqlite-timing-cache-v{module.CACHE_VERSION}.json").write_text(
                    json.dumps({"version": module.CACHE_VERSION, "last_id": "nan", "spans": [None, 42], "active_by_thread": None}),
                    encoding="utf-8",
                )
                stale_tmp = cache_dir / ".tmp-rollout-stale.json"
                stale_tmp.write_text("stale", encoding="utf-8")
                old_ts = datetime.now(timezone.utc).timestamp() - 600
                os.utime(stale_tmp, (old_ts, old_ts))

                # 3. Malicious effort, NaN/Infinity, bool float, and lone UTF-16 surrogate in JSONL
                now_ms = int(datetime.now(timezone.utc).timestamp() * 1000) - 5000
                f = codex_home / "sessions" / "2026" / "12" / "24" / "rollout-weird.jsonl"
                raw_lines = [
                    '{"timestamp":"' + _iso_ms(now_ms) + '","type":"turn_context","payload":{"model":"gpt-6.3-astra\\ud800","effort":"high\\" onclick=\\"alert(1)"}}',
                    '{"timestamp":"' + _iso_ms(now_ms + 500) + '","type":"event_msg","payload":{"type":"item_completed","started_at_ms":NaN,"completed_at_ms":Infinity,"item":{"type":"Reasoning","id":"r1"}}}',
                    '{"timestamp":"' + _iso_ms(now_ms + 600) + '","type":"event_msg","payload":{"type":"item_completed","started_at_ms":true,"completed_at_ms":false,"item":{"type":"AgentMessage","id":"m1"}}}',
                    '{"timestamp":"' + _iso_ms(now_ms + 900) + '","type":"token_usage_record","payload":{"model":"gpt-6.3-astra\\ud800","response_id":"resp_nan","usage":{"input_tokens":500,"cached_input_tokens":0,"output_tokens":50,"reasoning_output_tokens":0}}}',
                ]
                f.write_text("\n".join(raw_lines) + "\n", encoding="utf-8")

                store = module.CodexUsageStore()
                rep = store.query_report(period="all", limit=20)
                self.assertEqual(rep["totals"]["requests"], 1)
                self.assertEqual(rep["requests"][0]["effort"], "", "Malicious XSS effort must be rejected")
                self.assertFalse(stale_tmp.exists(), "Stale .tmp-* file must be swept on cache load")
                # IPC dump must be strictly valid ASCII JSON with zero surrogates/NaN
                ipc_str = module._dump_ipc_line({"ok": True, "data": rep, "extra": (float("nan"), float("inf"), "ok\ud800")})
                parsed = json.loads(ipc_str)
                self.assertEqual(parsed["extra"][0], None)
                self.assertEqual(parsed["extra"][1], None)
                self.assertNotIn("\ud800", parsed["extra"][2])
            finally:
                self._restore_env(old_env)

    def test_enrich_invariants_tools_pricing_iso_dates_and_quota(self) -> None:
        # 1. Strict pricing & tier multipliers (P1-B5, v1.5.3 Standard API list calibration)
        self.assertAlmostEqual(module.estimate_cost("o3-pro", 1_000_000, 0, 0, 1_000_000), 100.0, places=4)
        self.assertAlmostEqual(module.estimate_cost("gpt-5-pro", 1_000_000, 0, 0, 1_000_000), 135.0, places=4)
        # Official Standard API (<=272K) list prices: 1M uncached input + 1M cached input + 1M output
        expected_std_totals = {
            "gpt-6.3-astra": 8.00 + 0.40 + 40.00,
            "gpt-6.2-astra": 8.00 + 0.40 + 40.00,
            "gpt-6.2-sol": 2.00 + 0.10 + 10.00,
            "gpt-6.1-sol": 2.00 + 0.10 + 10.00,
            "gpt-6.1-terra": 1.00 + 0.05 + 5.00,
            "gpt-6-astra": 10.00 + 1.00 + 50.00,
            "gpt-6-sol": 2.00 + 0.20 + 10.00,
            "gpt-6-luna": 0.10 + 0.01 + 0.50,
            "gpt-5.6-sol": 5.00 + 0.50 + 30.00,
            "gpt-5.6-terra": 2.00 + 0.20 + 12.00,
            "gpt-5.6-luna": 0.20 + 0.02 + 1.20,
        }
        for model_key, exp_total in expected_std_totals.items():
            self.assertAlmostEqual(
                module.estimate_cost(model_key, 2_000_000, 1_000_000, 0, 1_000_000, service_tier="default"),
                exp_total,
                places=5,
                msg=f"{model_key} Standard API list pricing mismatch",
            )
        self.assertIsNone(module.estimate_cost("gpt-5.7", 1_000_000, 0, 0, 1_000_000), "Unknown future minor model must return None")
        self.assertIsNone(module.estimate_cost("o3-super", 1_000_000, 0, 0, 1_000_000))
        self.assertIsNotNone(module.estimate_cost("gpt-5-2026-01-01", 1000, 0, 0, 100))
        base_c = module.estimate_cost("gpt-5.4", 1_000_000, 0, 0, 1_000_000, service_tier="default")
        flex_c = module.estimate_cost("gpt-5.4", 1_000_000, 0, 0, 1_000_000, service_tier="flex")
        self.assertAlmostEqual(flex_c, base_c * 0.5, places=4)
        # Personal subscription Fast/Ultrafast multipliers by model generation (v1.3.9)
        for m2x in ("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol"):
            b_m = module.estimate_cost(m2x, 1_000_000, 0, 0, 1_000_000, service_tier="default")
            f_m = module.estimate_cost(m2x, 1_000_000, 0, 0, 1_000_000, service_tier="priority")
            self.assertAlmostEqual(f_m, b_m * 2.0, places=4, msg=f"{m2x} Fast must be 2.0x")
        for m25x in ("gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"):
            b_m = module.estimate_cost(m25x, 1_000_000, 0, 0, 1_000_000, service_tier="default")
            f_m = module.estimate_cost(m25x, 1_000_000, 0, 0, 1_000_000, service_tier="priority")
            self.assertAlmostEqual(f_m, b_m * 2.5, places=4, msg=f"{m25x} Fast must be 2.5x")
        for m8x in ("gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna"):
            b_m = module.estimate_cost(m8x, 1_000_000, 0, 0, 1_000_000, service_tier="default")
            u_m = module.estimate_cost(m8x, 1_000_000, 0, 0, 1_000_000, service_tier="ultrafast")
            self.assertAlmostEqual(u_m, b_m * 8.0, places=4, msg=f"{m8x} Ultrafast must be 8.0x")
        b_62 = module.estimate_cost("gpt-6.2-sol", 1_000_000, 0, 0, 1_000_000, service_tier="default")
        u_62 = module.estimate_cost("gpt-6.2-sol", 1_000_000, 0, 0, 1_000_000, service_tier="ultrafast")
        self.assertAlmostEqual(u_62, b_62 * (3.0 if time.time() < module.ULTRAFAST_PROMO_END_TS else 6.0), places=4)

        # 2. _safe_float rejects bool (P3-B1)
        self.assertEqual(module._safe_float(True, -1.0), -1.0)
        self.assertEqual(module._safe_float(False, -1.0), -1.0)

        # 3. Py3.9 parse_iso_ms variants (P2-B2)
        self.assertIsNotNone(module.parse_iso_ms("2026-12-24 10:00:00.123456789z"))
        self.assertIsNotNone(module.parse_iso_ms("2026-12-24t10:00:00.123456789+0000"))
        self.assertIsNotNone(module.parse_iso_ms("2026-12-24T10:00:00+08"))
        self.assertIsNone(module.parse_local_date("2026-02-31"))

        # 4. enrich_record invariants: no cross-source bleed + tt_answer_ms <= duration_ms + speed cap (P1-B3)
        raw = {
            "thread_id": "t1", "step": 1, "ts_ms": 1798000010_000, "response_id": "r1",
            "model": "gpt-6.3-astra", "raw_model": "gpt-6.3-astra", "effort": "high",
            "service_tier": "default", "originator": "Codex",
            "input_total": 1000, "cache_read": 900, "cache_write": 0, "output": 50000, "reasoning_tokens": 0,
            "prev_boundary_ms": 1798000000_000, "prev_boundary_kind": "user_msg",
            "rollout_first_item_ms": 1798000002_000, "rollout_first_item_type": "message",
            "rollout_first_msg_ms": 1798000009_500, "rollout_reasoning_ms": 999_999,
            "rollout_last_item_done_ms": 1798000008_000, "has_tool_call": False, "has_message": True,
        }
        # SQLite span missing first_item_ms -> must cleanly fall back to rollout without keeping SQLite's thinking_ms=7777
        sq_partial = {"send_ms": 1798000001_000, "first_item_ms": None, "reasoning_ms": 7777, "first_msg_ms": 1798000005_000}
        en = module.enrich_record(raw, sq_partial)
        self.assertEqual(en["timing_source"], "rollout")
        self.assertLessEqual(en["ttft_ms"], en["tt_answer_ms"])
        self.assertLessEqual(en["tt_answer_ms"], en["duration_ms"])
        self.assertLessEqual(en["thinking_ms"], en["duration_ms"])
        # 50,000 tokens in 6s = 8,333 tok/s > 2000 tok/s cap -> speed rejected cleanly!
        self.assertEqual(en["speed"], 0.0)
        self.assertEqual(en["speed_kind"], "none")

        # 5. Quota expired + millisecond resets_at + clamped percent (P1-B7, P3-B2)
        now_s = 1798000000.0
        q_fmt = module._format_quota(
            {
                "ts_ms": int((now_s - 60) * 1000),
                "plan_type": "pro",
                "limit_id": "codex",
                "primary": {"used_percent": 120.0, "window_minutes": 300, "resets_at": int((now_s - 10) * 1000)},
            },
            now_sec=now_s,
        )
        self.assertEqual(q_fmt["buckets"][0]["used_percent"], 100.0)
        self.assertEqual(q_fmt["buckets"][0]["remaining_percent"], 0.0)
        self.assertTrue(q_fmt["buckets"][0]["expired"])
        self.assertEqual(q_fmt["buckets"][0]["resets_at"], int(now_s - 10))

        # 6. New tool calls (web_search_call, mcp_tool_call, CommandExecution, ms task_started, duplicate Reasoning)
        with tempfile.TemporaryDirectory() as tmp_str:
            f = Path(tmp_str) / "tools.jsonl"
            b = 1798000000_000
            tlines = [
                {"timestamp": _iso_ms(b), "type": "event_msg", "payload": {"type": "task_started", "started_at": b}},
                {"timestamp": _iso_ms(b + 2000), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": b + 500, "completed_at_ms": b + 2000, "item": {"type": "Reasoning", "id": "rs1"}}},
                # Duplicate reasoning completed event with same id -> must NOT double count reasoning_ms!
                {"timestamp": _iso_ms(b + 2010), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": b + 500, "completed_at_ms": b + 2000, "item": {"type": "Reasoning", "id": "rs1"}}},
                {"timestamp": _iso_ms(b + 2500), "type": "response_item", "payload": {"type": "web_search_call", "id": "ws1"}},
                {"timestamp": _iso_ms(b + 2600), "type": "token_usage_record", "payload": {"model": "gpt-6.3-astra", "response_id": "r_ws", "usage": {"input_tokens": 100, "output_tokens": 50}}},
                {"timestamp": _iso_ms(b + 5000), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": b + 2600, "completed_at_ms": b + 5000, "item": {"type": "CommandExecution", "id": "cmd1"}}},
                {"timestamp": _iso_ms(b + 6000), "type": "response_item", "payload": {"type": "mcp_tool_call", "id": "mcp1"}},
                {"timestamp": _iso_ms(b + 6100), "type": "token_usage_record", "payload": {"model": "gpt-6.3-astra", "response_id": "r_mcp", "usage": {"input_tokens": 100, "output_tokens": 50}}},
            ]
            f.write_text("\n".join(json.dumps(x) for x in tlines) + "\n", encoding="utf-8")
            recs, _ = module.parse_rollout_file(f)
            self.assertEqual(len(recs), 2)
            self.assertEqual(recs[0]["prev_boundary_ms"], b)
            self.assertEqual(recs[0]["rollout_reasoning_ms"], 1500)
            self.assertTrue(recs[0]["has_tool_call"])
            self.assertIn("ws1", recs[0]["item_ids"])
            # CommandExecution updated boundary for turn 2 to b + 5000!
            self.assertEqual(recs[1]["prev_boundary_ms"], b + 5000)
            self.assertIn("mcp1", recs[1]["item_ids"])

    def test_series_bucketing_above_4000_preserves_exact_sums_and_weighted_speed(self) -> None:
        # Empty series still emits rc
        empty_ser = module._build_series([], [])
        self.assertEqual(empty_ser["rc"], [])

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
                "output": out,
                "decode_ms": 2000,
                "cost": cost,
                "ttft_ms": 1800,
                "tt_answer_ms": 3200,
                "thinking_ms": 1400,
                "duration_ms": 5000,
                "speed": round(out / 2.0, 1),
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
        self.assertTrue(all(v > 0 for v in ser["sp"]))

        # Same-timestamp > 4,000 records must still bucket (P2-B3)
        same_ts_recs = [{**recs[0], "ts_ms": base_ms} for _ in range(4100)]
        ser_same = module._build_series(same_ts_recs, ["gpt-6.3-astra"])
        self.assertTrue(ser_same["bucketed"])
        self.assertEqual(ser_same["count"], 1)
        self.assertEqual(ser_same["rc"], [4100])

    def test_worker_stdin_guards_service_security_boot_and_frontend_vm(self) -> None:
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

            # 0. Python --worker resilience against non-dict JSON, invalid UTF-8, oversized line, unknown cmd
            w_proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), "--worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            assert w_proc.stdin is not None and w_proc.stdout is not None
            payload_bytes = (
                b"null\n"
                b"[]\n"
                b"\xff\xfeinvalid-utf8\n"
                + (b'{"id":99,"cmd":"' + b"x" * 70_000 + b'"}\n')
                + b'{"id":7,"cmd":"get_settings"}\n'
            )
            out_b, err_b = w_proc.communicate(payload_bytes, timeout=15)
            self.assertEqual(w_proc.returncode, 0, f"Worker crashed: {err_b.decode('utf-8', 'replace')}")
            out_lines = [json.loads(ln) for ln in out_b.decode("ascii").splitlines() if ln.strip()]
            self.assertTrue(any(m.get("id") == 7 and m.get("ok") is True for m in out_lines))

            # 1. Magpie Service E2E security, CSP nonce, HEAD /, icon.svg, HTTP boundaries & strict reset
            e2e_js = r"""
import assert from "node:assert/strict";
import http from "node:http";
import net from "node:net";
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
  // Health + Security headers + SSR CSP nonce (no 'unsafe-inline' in script-src!)
  const hRes = await fetch(`http://127.0.0.1:${s2.port}/api/health`);
  assert.equal(hRes.status, 200);
  assert.equal(hRes.headers.get("x-content-type-options"), "nosniff");
  assert.equal(hRes.headers.get("referrer-policy"), "no-referrer");

  const idxRes = await fetch(`http://127.0.0.1:${s2.port}/`);
  assert.equal(idxRes.status, 200);
  const csp = idxRes.headers.get("content-security-policy") || "";
  assert.ok(csp.includes("object-src 'none'"));
  assert.ok(csp.includes("form-action 'none'"));
  assert.ok(!csp.includes("frame-ancestors"), "CSP must not block Magpie native desktop window embedding");
  assert.ok(csp.includes(`connect-src 'self' http://127.0.0.1:${s2.port}`), "CSP must allow sandboxed WKWebView connect-src");
  const scriptSrcMatch = csp.match(/script-src ([^;]+)/);
  assert.ok(scriptSrcMatch && scriptSrcMatch[1].includes("'nonce-"), "script-src must use per-request nonce");
  assert.ok(!scriptSrcMatch[1].includes("'unsafe-inline'"), "script-src must not allow unsafe-inline");
  const idxHtml = await idxRes.text();
  const tokMatch = idxHtml.match(/window\.__PAGE_TOKEN__="([a-f0-9]+)"/);
  assert.ok(tokMatch && tokMatch[1].length >= 32, "Hydrated index must inject per-boot page token");
  const pageToken = tokMatch[1];

  // HEAD / short-circuits cleanly
  const headIdx = await fetch(`http://127.0.0.1:${s2.port}/`, { method: "HEAD" });
  assert.equal(headIdx.status, 200);
  assert.equal(await headIdx.text(), "");

  // /icon.svg served with strict SVG CSP
  const iconRes = await fetch(`http://127.0.0.1:${s2.port}/icon.svg`);
  assert.equal(iconRes.status, 200);
  assert.equal(iconRes.headers.get("content-type"), "image/svg+xml");
  assert.ok((iconRes.headers.get("content-security-policy") || "").includes("default-src 'none'"));

  // Magpie sandboxed iframe (Origin: null) & cross-loopback OPTIONS CORS preflight
  const optNull = await fetch(`http://127.0.0.1:${s2.port}/api/data`, {
    method: "OPTIONS",
    headers: { Origin: "null", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-page-token" },
  });
  assert.equal(optNull.status, 204);
  assert.equal(optNull.headers.get("access-control-allow-origin"), "null");

  const optLoop = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "OPTIONS",
    headers: { Origin: `http://localhost:${s2.port}`, "Access-Control-Request-Method": "POST" },
  });
  assert.equal(optLoop.status, 204);
  assert.equal(optLoop.headers.get("access-control-allow-origin"), `http://localhost:${s2.port}`);

  const optEvil = await fetch(`http://127.0.0.1:${s2.port}/api/data`, {
    method: "OPTIONS",
    headers: { Origin: "https://evil.example", "Access-Control-Request-Method": "GET" },
  });
  assert.equal(optEvil.status, 403);

  const nullGetNoTok = await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today`, { headers: { Origin: "null" } });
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

  // Strict reset === true: {"reset":"false"} must NOT reset settings!
  const nonReset = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "null", "X-Page-Token": pageToken },
    body: JSON.stringify({ reset: "false", rows_per_page: 33 }),
  });
  assert.equal(nonReset.status, 200);
  assert.equal((await nonReset.json()).rows_per_page, 33);

  // Raw TCP checks: Host DNS rebinding (403), HTTP/1.1 missing Host (400), protocol-relative //evil URL (400)
  const rawReq = (payload) => new Promise((resolve, reject) => {
    const sock = net.connect(s2.port, "127.0.0.1", () => sock.write(payload));
    let data = "";
    sock.on("data", (c) => { data += c.toString("latin1"); });
    sock.on("end", () => {
      const m = data.match(/^HTTP\/1\.\d (\d{3})/);
      resolve(m ? Number(m[1]) : 0);
    });
    sock.on("error", reject);
  });
  assert.equal(await rawReq("GET /api/health HTTP/1.1\r\nHost: evil.example\r\nConnection: close\r\n\r\n"), 403);
  assert.equal(await rawReq("GET /api/health HTTP/1.1\r\nConnection: close\r\n\r\n"), 400);
  assert.equal(await rawReq(`GET //evil.example/api/health HTTP/1.1\r\nHost: 127.0.0.1:${s2.port}\r\nConnection: close\r\n\r\n`), 400);

  // CSRF: cross-origin, same-site without Origin, invalid MIME, oversized body
  const badOrigin = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "https://evil.example" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(badOrigin.status, 403);

  const badSameSite = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Sec-Fetch-Site": "same-site" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(badSameSite.status, 403);

  // Origin-less requests WITHOUT X-Page-Token must be rejected (403) on /api/data, /api/reconcile, /api/settings (GET & POST)
  assert.equal((await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today`)).status, 403);
  assert.equal((await fetch(`http://127.0.0.1:${s2.port}/api/reconcile?period=today`)).status, 403);
  assert.equal((await fetch(`http://127.0.0.1:${s2.port}/api/settings`)).status, 403);
  assert.equal((await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ use_logs_sqlite: false }),
  })).status, 403);

  const badMime = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "text/plain; x=application/json", "X-Page-Token": pageToken },
    body: JSON.stringify({ use_logs_sqlite: false }),
  });
  assert.equal(badMime.status, 415);

  const tooBig = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Page-Token": pageToken },
    body: JSON.stringify({ pad: "x".repeat(40000) }),
  });
  assert.equal(tooBig.status, 413);

  // Valid loopback POST + GET /api/data reflects saved settings
  const okSave = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json; charset=utf-8", Origin: `http://[::1]:${s2.port}`, "X-Page-Token": pageToken },
    body: JSON.stringify({ use_logs_sqlite: false, rows_per_page: 35 }),
  });
  assert.equal(okSave.status, 200);
  const saved = await okSave.json();
  assert.equal(saved.use_logs_sqlite, false);
  assert.equal(saved.rows_per_page, 35);

  const dataRes = await (await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today`, { headers: { "X-Page-Token": pageToken } })).json();
  assert.equal(dataRes.sqlite.mode, "disabled");
  assert.equal(dataRes.settings.rows_per_page, 35);
  assert.equal(typeof dataRes.zst, "object");
  assert.equal(dataRes.zst.enabled, true);

  // Round 2 security & reverse-proxy checks: /\evil rejected, /icon.svg strict CSP, limit=0.5 & offset cap, magpie web reverse proxy
  const rawSlashBack = await new Promise((resolve, reject) => {
    const sock = net.connect(s2.port, "127.0.0.1", () => {
      sock.write(`GET /\\evil.example/api/health HTTP/1.1\r\nHost: 127.0.0.1:${s2.port}\r\nConnection: close\r\n\r\n`);
    });
    let out = "";
    sock.setEncoding("utf8");
    sock.on("data", (d) => { out += d; });
    sock.on("end", () => resolve(out));
    sock.on("error", reject);
  });
  assert.ok(rawSlashBack.startsWith("HTTP/1.1 400 "), `Expected 400 for /\\evil, got: ${rawSlashBack.slice(0, 60)}`);

  const iconResp = await fetch(`http://127.0.0.1:${s2.port}/icon.svg`);
  assert.equal(iconResp.status, 200);
  assert.equal(iconResp.headers.get("content-security-policy"), "default-src 'none'");

  const clampedRes = await (await fetch(`http://127.0.0.1:${s2.port}/api/data?period=today&limit=0.5&offset=999999999999999`, { headers: { "X-Page-Token": pageToken } })).json();
  assert.equal(clampedRes.requests_limit, 1);
  assert.ok(clampedRes.requests_offset <= 10_000_000);

  // magpie web reverse proxy: X-Forwarded-Proto/Host enters CSP & same-origin POST with X-Page-Token succeeds
  const ssrProxied = await fetch(`http://127.0.0.1:${s2.port}/`, {
    headers: { "X-Forwarded-Proto": "https", "X-Forwarded-Host": "magpie.local" },
  });
  assert.equal(ssrProxied.status, 200);
  const proxiedCsp = ssrProxied.headers.get("content-security-policy") || "";
  assert.ok(proxiedCsp.includes("https://magpie.local"), `Expected proxy origin in CSP: ${proxiedCsp}`);
  const ssrHtml = await ssrProxied.text();
  const tokM = ssrHtml.match(/window\.__PAGE_TOKEN__\s*=\s*"([^"]+)"/);
  assert.ok(tokM, "Missing __PAGE_TOKEN__");
  const proxySave = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: "https://magpie.local",
      "Sec-Fetch-Site": "same-origin",
      "X-Page-Token": tokM[1],
    },
    body: JSON.stringify({ include_zst: false }),
  });
  assert.equal(proxySave.status, 200);
  assert.equal((await proxySave.json()).include_zst, false);

  // Plain-HTTP LAN magpie web: no Sec-Fetch-Site header, valid X-Page-Token + non-loopback Origin -> 200 OK
  const lanSave = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: "http://192.168.1.50:8080",
      "X-Page-Token": tokM[1],
    },
    body: JSON.stringify({ include_zst: true }),
  });
  assert.equal(lanSave.status, 200);
  assert.equal((await lanSave.json()).include_zst, true);

  // Cross-site metadata must STILL be rejected even with X-Page-Token
  const crossSiteTok = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: "https://evil.example",
      "Sec-Fetch-Site": "cross-site",
      "X-Page-Token": tokM[1],
    },
    body: JSON.stringify({ include_zst: false }),
  });
  assert.equal(crossSiteTok.status, 403);

  // parseForwardedOrigin hardening: reject malformed hosts/ports, accept IPv4-mapped IPv6 & RFC 7239 Forwarded
  for (const badHost of ["example.com:0", ".evil.com", "evil..com", "-bad.com", "123456", "0x7f000001", "127.1"]) {
    const rBad = await fetch(`http://127.0.0.1:${s2.port}/`, {
      headers: { "X-Forwarded-Proto": "https", "X-Forwarded-Host": badHost },
    });
    const badCsp = rBad.headers.get("content-security-policy") || "";
    assert.ok(!badCsp.includes(badHost), `Malformed host ${badHost} must not enter CSP: ${badCsp}`);
  }
  const rMapped = await fetch(`http://127.0.0.1:${s2.port}/`, {
    headers: { "X-Forwarded-Proto": "https", "X-Forwarded-Host": "[::ffff:127.0.0.1]:8443" },
  });
  const mappedCsp = rMapped.headers.get("content-security-policy") || "";
  assert.ok(mappedCsp.includes("8443"), `Expected IPv4-mapped IPv6 origin in CSP: ${mappedCsp}`);

  const rRfc7239 = await fetch(`http://127.0.0.1:${s2.port}/`, {
    headers: { Forwarded: 'for=127.0.0.1;proto=https;host="magpie-lan.local:8443"' },
  });
  const rfcCsp = rRfc7239.headers.get("content-security-policy") || "";
  assert.ok(rfcCsp.includes("https://magpie-lan.local:8443"), `Expected RFC 7239 Forwarded origin in CSP: ${rfcCsp}`);

  // Round 4 service.mjs hardening:
  // 1) Quoted ; and , in RFC 7239 Forwarded must NOT smuggle params or truncate valid header
  const rQuotedSemi = await fetch(`http://127.0.0.1:${s2.port}/`, {
    headers: { Forwarded: 'by="a;proto=http;host=evil.example;b=1";proto=https;host="magpie-lan.local:8443"' },
  });
  const quotedSemiCsp = rQuotedSemi.headers.get("content-security-policy") || "";
  assert.ok(!quotedSemiCsp.includes("evil.example"), `Quoted semicolon smuggled host into CSP: ${quotedSemiCsp}`);
  assert.ok(quotedSemiCsp.includes("https://magpie-lan.local:8443"), `Real Forwarded host lost: ${quotedSemiCsp}`);

  const rQuotedComma = await fetch(`http://127.0.0.1:${s2.port}/`, {
    headers: { Forwarded: 'by="proxy,1";proto=https;host="magpie-lan.local:8443"' },
  });
  assert.ok((rQuotedComma.headers.get("content-security-policy") || "").includes("https://magpie-lan.local:8443"));

  // 2) Cross-family X-Forwarded-* + Forwarded mixing must NOT synthesize an origin
  const rCrossMix = await fetch(`http://127.0.0.1:${s2.port}/`, {
    headers: { "X-Forwarded-Proto": "https", Forwarded: "host=evil.example" },
  });
  assert.ok(!(rCrossMix.headers.get("content-security-policy") || "").includes("evil.example"));

  // 3) POST /api/settings with known forwardedOrigin + contradicting Origin + X-Page-Token (no Sec-Fetch-Site) -> 403
  const fwdMismatch = await fetch(`http://127.0.0.1:${s2.port}/api/settings`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Forwarded-Proto": "https",
      "X-Forwarded-Host": "magpie.local",
      Origin: "http://evil.example",
      "X-Page-Token": tokM[1],
    },
    body: JSON.stringify({ include_zst: false }),
  });
  assert.equal(fwdMismatch.status, 403);

  // 4) Real stale-generation stop() test directly via service.mjs startServer (not cached index.mjs stopOnce)
  const { startServer } = await import("./service.mjs");
  const rawA = await startServer({ port: 0 });
  const rawB = await startServer({ port: 0 });
  // Spawn a live worker on rawB before calling stale rawA.stop()
  const rLiveB = await fetch(`http://127.0.0.1:${rawB.port}/api/data?period=today`, { headers: { "X-Page-Token": rawB.pageToken } });
  assert.equal(rLiveB.status, 200);
  const tStaleStop = Date.now();
  await rawA.stop();
  assert.ok(Date.now() - tStaleStop < 500, "Stale generation rawA.stop() must not wait on rawB live worker");
  await rawB.stop();

  // Live port-change recycling in index.mjs without explicit s2.stop()
  const p3 = await getFreePort();
  const s3 = await plugin.server(null, { port: p3 });
  assert.equal(s3.port, p3);
  assert.notEqual(s3, s2);
  await s3.stop();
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

            # 2. page/boot.js sandbox check: boolean port, https loopback/credentials rejected, magpie web reverse proxy allowed
            boot_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const src = fs.readFileSync("./page/boot.js", "utf8");
const runBoot = (magpieObj, href = "http://127.0.0.1:3499/boot.html") => new Promise((resolve) => {
  const ctx = vm.createContext({
    URL, Promise, Number, String, setTimeout, clearTimeout,
    navigator: { language: "en-US" },
    location: { href, replace: (u) => resolve(u), reload: () => {} },
    window: { magpie: magpieObj },
  });
  vm.runInContext(src, ctx);
});

const u1 = await runBoot({
  ready: Promise.resolve({ lang: "zh-CN", theme: "dark" }),
  options: { get: () => Promise.resolve({ port: true }) },
  service: "https://evil.example/phish",
});
assert.equal(u1, "http://127.0.0.1:3499/?lang=zh&theme=dark");

const u2 = await runBoot({
  ready: Promise.resolve({ lang: "en", theme: "light" }),
  options: { get: () => Promise.resolve({ port: 4123 }) },
  service: "http://user:pass@localhost:4123/",
});
assert.equal(u2, "http://127.0.0.1:4123/?lang=en&theme=light");

const u3 = await runBoot(
  {
    ready: Promise.resolve({ lang: "en" }),
    options: { get: () => Promise.resolve({}) },
    service: "https://magpie.local/_magpie/service/codex-gpt-usage/",
  },
  "https://magpie.local/_magpie/page/codex-gpt-usage/index.html"
);
assert.equal(u3, "https://magpie.local/_magpie/service/codex-gpt-usage/?lang=en");
// Reject non-prefix /_magpie/service/ substring and infer same-origin HTTPS service fallback on magpie web
const u4 = await runBoot(
  {
    ready: Promise.resolve({ lang: "zh" }),
    options: { get: () => Promise.resolve({}) },
    service: "https://magpie.local/evil/_magpie/service/codex-gpt-usage/",
  },
  "https://magpie.local/_magpie/page/codex-gpt-usage/index.html"
);
assert.equal(u4, "https://magpie.local/_magpie/service/codex-gpt-usage/?lang=zh");

// Round 3 + Round 4 boot.js hardening: reject encoded/backslash/whitespace/NUL/triple-encoded traversal & bare /_magpie/service/
for (const badSvc of [
  "https://magpie.local/_magpie/service/..%2fevil",
  "https://magpie.local/_magpie/service/%2e%2e/evil",
  "https://magpie.local/_magpie/service/codex-gpt-usage/..%2fadmin",
  "https://magpie.local/_magpie/service/",
  "https://magpie.local\\_magpie\\service\\codex\\..\\other\\",
  "https://magpie.local/_magpie/service/%20/",
  "https://magpie.local/_magpie/service/..%00/",
  "https://magpie.local/_magpie/service/%25252e%25252e/",
]) {
  const uBad = await runBoot(
    {
      ready: Promise.resolve({ lang: "en" }),
      options: { get: () => Promise.resolve({}) },
      service: badSvc,
    },
    "https://magpie.local/_magpie/page/codex-gpt-usage/index.html"
  );
  assert.equal(uBad, "https://magpie.local/_magpie/service/codex-gpt-usage/?lang=en", `Must reject ${badSvc}`);
}

// Slashless /_magpie/service/<id> must be accepted and normalized with trailing "/"
const uSlashless = await runBoot(
  {
    ready: Promise.resolve({ lang: "en" }),
    options: { get: () => Promise.resolve({}) },
    service: "https://magpie.local/_magpie/service/codex-gpt-usage",
  },
  "https://magpie.local/_magpie/page/other-slug/index.html"
);
assert.equal(uSlashless, "https://magpie.local/_magpie/service/codex-gpt-usage/?lang=en");

// Verify showError uses host hello.lang rather than stale navigator.language
const errMsgText = await new Promise((resolve) => {
  const els = {
    "boot-spin": { style: {} },
    "boot-msg": { textContent: "" },
    "boot-retry": { style: {}, textContent: "", addEventListener: () => {} },
  };
  let scheduledErr = null;
  const ctx = vm.createContext({
    URL, Promise, Number, String,
    setTimeout: (fn, ms) => { if (ms >= 6000) scheduledErr = fn; return 1; },
    clearTimeout: () => {},
    document: { getElementById: (id) => els[id] || null },
    navigator: { language: "zh-CN" },
    location: {
      href: "https://magpie.local/_magpie/page/codex-gpt-usage/index.html",
      replace: () => { if (scheduledErr) scheduledErr(); resolve(els["boot-msg"].textContent); },
      reload: () => {},
    },
    window: {
      magpie: {
        ready: Promise.resolve({ lang: "en-US" }),
        options: { get: () => Promise.resolve({}) },
      },
    },
  });
  vm.runInContext(src, ctx);
});
assert.equal(errMsgText, "Unable to reach local service");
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

            # 3. Frontend ui/app.js regression check via Node vm (XSS effort allowlist, client filtering, money(null), fmtSec, parseRowsInput)
            fe_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const src = fs.readFileSync("./ui/app.js", "utf8");
// Expose pure helpers inside isolated vm for unit verification without modifying production code
const instrumented = src.replace(
  '  if (document.readyState === "loading") {',
  '  globalThis.__TEST__ = { I18N, esc, money, fmtAggCost, fmtSec, parseRowsInput, computeFetchWindow, filterClientRequests, SAFE_EFFORT_CLASSES, computeNiceYAxis, decimatePixelColumns, traceMonotoneCanvas, decodeSeries, nearestSortedIndex, formatAxisTickLabels };\n  if (document.readyState === "loading") {'
);
const ctx = vm.createContext({
  document: { readyState: "complete", getElementById: () => null, addEventListener: () => {} },
  window: {},
  navigator: { language: "zh-CN" },
  location: { search: "" },
  URLSearchParams,
});
vm.runInContext(instrumented, ctx);
const T = ctx.__TEST__;

assert.equal(T.money(null), "—");
assert.equal(T.money(undefined), "—");
assert.equal(T.money(""), "—");
assert.equal(T.money(0), "$0.000");
assert.equal(T.fmtAggCost({ cost: 0, cost_known: 0, cost_unknown: 3 }), "—");
assert.equal(T.fmtAggCost({ cost: 1.5, cost_known: 2, cost_unknown: 1 }), "$1.50+");
assert.equal(T.fmtSec(999.8, "zh"), "1.00 秒");
assert.equal(T.fmtSec(59990, "zh"), "1分0秒");
assert.equal(T.fmtSec(119600, "en"), "2m 0s");
assert.equal(T.parseRowsInput("0"), 1);
assert.equal(T.parseRowsInput("999"), 500);
assert.equal(T.parseRowsInput("abc"), 20);
assert.equal(T.SAFE_EFFORT_CLASSES.has('high" onclick="alert(1)'), false);
assert.equal(T.SAFE_EFFORT_CLASSES.has("xhigh"), true);

// Ported Gemini chart helpers: nice Y-axis, pixel-column min-max decimation, binary search, dedup X labels
const niceLatency = T.computeNiceYAxis(6900);
assert.equal(niceLatency.yMax, 7500);
assert.equal(niceLatency.yTicks, 3);
const niceLatency2 = T.computeNiceYAxis(7600);
assert.equal(niceLatency2.yMax, 8000);
assert.equal(niceLatency2.yTicks, 4);
const niceInt = T.computeNiceYAxis(3, { integerOnly: true });
assert.equal(niceInt.yMax % niceInt.yTicks, 0);
assert.ok(niceInt.yMax >= 3);

const pxArr = new Float64Array(2000);
const yArr = new Float64Array(2000);
for (let i = 0; i < 2000; i++) {
  pxArr[i] = 50 + (i / 2000) * 200;
  yArr[i] = i === 777 ? 9999 : i === 888 ? 1 : 500 + (i % 40);
}
const decRes = T.decimatePixelColumns(pxArr, yArr, 200);
assert.equal(decRes.decimated, true);
assert.ok(decRes.len < 1000);
assert.ok(Array.from(decRes.val).includes(9999), "Decimation must preserve exact peak");
assert.ok(Array.from(decRes.val).includes(1), "Decimation must preserve exact valley");
assert.equal(T.nearestSortedIndex(Float64Array.from([10, 20, 35, 90]), 33), 2);
const baseT = Date.UTC(2026, 11, 24, 10, 0, 0);
const xLbls = T.formatAxisTickLabels([baseT, baseT + 10000, baseT + 20000], 2 * 3600 * 1000);
assert.equal(new Set(xLbls).size, 3, "Duplicate HH:mm labels must promote to HH:mm:ss");

const sample = [
  { model: "gpt-6.3-astra", raw_model: "gpt-6.3-astra", effort: "xhigh", service_tier: "priority", session_id: "s1", timing_source: "sqlite_log", first_item_type: "reasoning", call_kind: "tool" },
  { model: "gpt-5.4", raw_model: "gpt-5.4", effort: "low", service_tier: "default", session_id: "s2", timing_source: "rollout", first_item_type: "message", call_kind: "message" },
];
assert.equal(T.filterClientRequests(sample, "gpt-5.4", "").length, 1);
assert.equal(T.filterClientRequests(sample, "", "priority").length, 1);
assert.equal(T.filterClientRequests(sample, "gpt-6.3-astra", "s2").length, 0);

// Round 2 frontend regressions: 250-boundary pagination window, decodeSeries, traceMonotoneCanvas, zstStatus/footerNote
const w13 = T.computeFetchWindow(240, 20);
assert.ok(w13.offset <= 240 && w13.offset + w13.limit >= 260, `Page 13 (240..260) must be covered: ${JSON.stringify(w13)}`);
const w3 = T.computeFetchWindow(200, 100);
assert.ok(w3.offset <= 200 && w3.offset + w3.limit >= 300, `Page 3 (200..300) must be covered: ${JSON.stringify(w3)}`);
const w17 = T.computeFetchWindow(240, 15);
assert.ok(w17.offset <= 240 && w17.offset + w17.limit >= 255, `Page 17 (240..255) must be covered: ${JSON.stringify(w17)}`);

const decSer = T.decodeSeries({
  models: ["gpt-6.3-astra"], t0: 1000, count: 2, bucketed: true, raw_count: 10,
  dt: [0, 500], m: [0, 0], tok: [100, 200], cost: [-1, 150000], tf: [0, 800], ta: [0, 900],
  th: [0, 100], dur: [2000, 3000], sp: [0, 50], ch: [-1, 9500], rc: [4, 6],
});
assert.equal(decSer.n, 2);
assert.ok(Number.isNaN(decSer.cost[0]) && Math.abs(decSer.cost[1] - 1.5) < 1e-6);
assert.ok(Number.isNaN(decSer.tf[0]) && decSer.tf[1] === 800);
assert.ok(Number.isNaN(decSer.ch[0]) && Math.abs(decSer.ch[1] - 95) < 1e-6);

// traceMonotoneCanvas must clamp all bezier control points inside [padT, baseY] and tolerate duplicate X
const ops = [];
const mockCtx = {
  moveTo: (x, y) => ops.push(["M", x, y]),
  lineTo: (x, y) => ops.push(["L", x, y]),
  bezierCurveTo: (c1x, c1y, c2x, c2y, x, y) => ops.push(["C", c1x, c1y, c2x, c2y, x, y]),
};
T.traceMonotoneCanvas(mockCtx, Float64Array.from([10, 10, 40, 80]), Float64Array.from([100, 20, 100, 20]), 4, 100, 10);
assert.ok(ops.length >= 2);
for (const op of ops) {
  if (op[0] === "C") {
    assert.ok(op[2] >= 10 && op[2] <= 100, `c1y out of bounds: ${op[2]}`);
    assert.ok(op[4] >= 10 && op[4] <= 100, `c2y out of bounds: ${op[4]}`);
  }
}

const zstFailOnly = T.I18N.zh.settings.zstStatus({ enabled: true, backend: "libzstd", total_files: 3, indexed_files: 0, pending_files: 0, failed_files: 3, indexing: false }, true);
assert.equal(zstFailOnly.cls, "warn");
assert.ok(!zstFailOnly.txt.includes("已全部索引"));
const zstDisabledOpt = T.I18N.zh.settings.zstStatus({ enabled: true, backend: "libzstd", total_files: 3, indexed_files: 3, pending_files: 0, failed_files: 0, indexing: false }, false);
assert.equal(zstDisabledOpt.cls, "");
assert.ok(zstDisabledOpt.txt.includes("已关闭"));
const footUnavail = T.I18N.zh.footerNote(5, { mode: "disabled" }, { enabled: true, backend: "unavailable", total_files: 50, indexed_files: 0, pending_files: 50, indexing: false });
assert.ok(!footUnavail.includes("含 0 个"));
console.log("FRONTEND_VM_OK");
"""
            res_fe = subprocess.run(
                ["node", "--input-type=module", "-e", fe_js],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(res_fe.returncode, 0, f"Frontend VM test failed:\n{res_fe.stdout}\n{res_fe.stderr}")
            self.assertIn("FRONTEND_VM_OK", res_fe.stdout)

            # 4. Built static assets parity
            self.assertEqual((ROOT / "ui" / "app.js").read_bytes(), (ROOT / "static" / "app.js").read_bytes())
            self.assertEqual((ROOT / "ui" / "style.css").read_bytes(), (ROOT / "static" / "style.css").read_bytes())
            self.assertEqual((ROOT / "page" / "icon.svg").read_bytes(), (ROOT / "static" / "icon.svg").read_bytes())

    def test_zst_streaming_sharded_cache_fast_path_privacy_and_bg_worker(self) -> None:
        zstd_bin = shutil.which("zstd") or (
            "/opt/homebrew/bin/zstd" if Path("/opt/homebrew/bin/zstd").is_file() else None
        )
        if not zstd_bin:
            self.skipTest("zstd binary unavailable for test fixture generation")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codex_home = root / "codex_home"
            cache_dir = root / "cache"
            settings_path = root / "cfg" / "settings.json"
            sess_dir = codex_home / "sessions" / "2026" / "10" / "01"
            sess_dir.mkdir(parents=True)

            # Build realistic Codex rollout with optional "ordinal", huge >10KB response_item & item_completed
            # carrying sentinel secrets, token_usage_record, and rate_limits.
            t0_ms = int(datetime(2026, 10, 1, 10, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
            huge_tool_secret = "ZST_SUPER_SECRET_TOOL_OUTPUT_" + ("A" * 12000)
            huge_cmd_secret = "ZST_SUPER_SECRET_CMD_STDOUT_" + ("B" * 12000)
            huge_msg_secret = "ZST_SUPER_SECRET_PROMPT_" + ("C" * 10000)

            lines = [
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:00.000Z",
                        "ordinal": 0,
                        "type": "session_meta",
                        "payload": {"id": "sess-zst-001", "originator": "codex_cli_rs"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:00.100Z",
                        "ordinal": 1,
                        "type": "turn_context",
                        "payload": {"model": "gpt-6.3-astra", "effort": "high", "service_tier": "priority"},
                    }
                ),
                # Irrelevant large event skipped at byte prefilter
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:00.150Z",
                        "ordinal": 2,
                        "type": "world_state",
                        "payload": {"blob": huge_msg_secret},
                    }
                ),
                # Huge >10KB event_msg:item_completed CommandExecution (exercises fast-path regex extraction)
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:00.200Z",
                        "ordinal": 3,
                        "type": "event_msg",
                        "payload": {
                            "type": "item_completed",
                            "item": {
                                "type": "CommandExecution",
                                "id": "cmd_zst_001",
                                "aggregated_output": huge_cmd_secret,
                            },
                            "started_at_ms": t0_ms + 100,
                            "completed_at_ms": t0_ms + 200,
                        },
                    }
                ),
                # Reasoning item_completed at +1200ms..+2000ms
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:02.000Z",
                        "ordinal": 4,
                        "type": "event_msg",
                        "payload": {
                            "type": "item_completed",
                            "item": {
                                "type": "Reasoning",
                                "id": "rs_zst_001",
                                "summary": [{"type": "summary_text", "text": "ZST_SUPER_SECRET_THINKING"}],
                            },
                            "started_at_ms": t0_ms + 1200,
                            "completed_at_ms": t0_ms + 2000,
                        },
                    }
                ),
                # Huge >10KB event_msg:item_completed AgentMessage at +2200ms..+4100ms (exercises fast-path)
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:04.100Z",
                        "ordinal": 5,
                        "type": "event_msg",
                        "payload": {
                            "type": "item_completed",
                            "item": {
                                "type": "AgentMessage",
                                "id": "msg_zst_001",
                                "text": huge_msg_secret,
                            },
                            "started_at_ms": t0_ms + 2200,
                            "completed_at_ms": t0_ms + 4100,
                        },
                    }
                ),
                # Huge >10KB response_item message (exercises >4KB response_item fast-path)
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:04.120Z",
                        "ordinal": 6,
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "id": "msg_zst_001",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": huge_msg_secret}],
                        },
                    }
                ),
                # Huge >10KB custom_tool_call_output (never deserialized)
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:04.150Z",
                        "ordinal": 7,
                        "type": "response_item",
                        "payload": {
                            "type": "custom_tool_call_output",
                            "call_id": "call_zst_001",
                            "output": huge_tool_secret,
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:04.200Z",
                        "ordinal": 8,
                        "type": "token_usage_record",
                        "payload": {
                            "response_id": "resp_zst_001",
                            "model": "gpt-6.3-astra",
                            "service_tier": "priority",
                            "usage": {
                                "input_tokens": 20000,
                                "cached_input_tokens": 18000,
                                "output_tokens": 300,
                                "reasoning_output_tokens": 100,
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-10-01T10:00:04.250Z",
                        "ordinal": 9,
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "rate_limits": {
                                "limit_id": "codex",
                                "plan_type": "prolite",
                                "primary": {"used_percent": 22.0, "window_minutes": 10080, "resets_at": 1893456000},
                            },
                        },
                    }
                ),
            ]
            raw_jsonl_bytes = ("\n".join(lines) + "\n").encode("utf-8")
            plain_ref = root / "plain_ref.jsonl"
            plain_ref.write_bytes(raw_jsonl_bytes)

            zst_path = sess_dir / "rollout-2026-10-01T10-00-00-sess-zst-001.jsonl.zst"
            comp = subprocess.run(
                [zstd_bin, "-q", "-f", "-o", str(zst_path), str(plain_ref)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(comp.returncode, 0, f"zstd compress failed: {comp.stderr}")
            zst_stat_before = zst_path.stat()

            # Corrupt .jsonl.zst file must be gracefully skipped without crashing
            bad_zst = sess_dir / "rollout-2026-10-01T09-00-00-corrupt.jsonl.zst"
            bad_zst.write_bytes(b"not-valid-zstd-frame-bytes-1234567890")
            codex_files_before = sorted(str(p.relative_to(codex_home)) for p in codex_home.rglob("*"))

            # 1. Parity check: .jsonl.zst fast-path streaming matches plain .jsonl
            recs_plain, q_plain = module.parse_rollout_file(plain_ref)
            recs_zst, q_zst = module.parse_rollout_file(zst_path)
            self.assertEqual(len(recs_plain), 1)
            self.assertEqual(len(recs_zst), 1)
            self.assertEqual(recs_zst[0]["model"], "gpt-6.3-astra")
            self.assertEqual(recs_zst[0]["service_tier"], "priority")
            self.assertEqual(recs_zst[0]["input_total"], 20000)
            self.assertEqual(recs_zst[0]["cache_read"], 18000)
            self.assertEqual(recs_zst[0]["output"], 300)
            self.assertEqual(recs_zst[0]["prev_boundary_ms"], recs_plain[0]["prev_boundary_ms"])
            self.assertEqual(recs_zst[0]["rollout_first_item_ms"], recs_plain[0]["rollout_first_item_ms"])
            self.assertEqual(recs_zst[0]["rollout_first_msg_ms"], recs_plain[0]["rollout_first_msg_ms"])
            self.assertEqual(recs_zst[0]["rollout_first_item_type"], "reasoning")
            self.assertEqual(recs_zst, recs_plain)
            self.assertEqual(q_zst, q_plain)
            self.assertIn("codex", q_zst)

            # 2. Sharded cache + privacy + zero-damage check via CodexUsageStore
            fake_home = root / "fake_home"
            fake_home.mkdir(exist_ok=True)
            old_env = {
                k: os.environ.get(k)
                for k in ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")
            }
            os.environ["HOME"] = str(fake_home)
            os.environ["CODEX_HOME"] = str(codex_home)
            os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
            os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)
            try:
                store = module.CodexUsageStore(allow_bg_zst=False)
                st_idx = store.index_zst_now(include_archived=False, budget_sec=10.0)
                self.assertEqual(st_idx["total_files"], 2)
                self.assertEqual(st_idx["indexed_files"], 1)
                self.assertEqual(st_idx["failed_files"], 1)
                self.assertEqual(st_idx["pending_files"], 0)
                self.assertNotEqual(st_idx["backend"], "unavailable")

                # Monthly compact gzipped shard written with 0600 permissions, relative key only, ZERO secrets
                shard_path = cache_dir / f"zst-cache-v{module.CACHE_VERSION}" / "2026-10.json.gz"
                self.assertTrue(shard_path.is_file(), f"Missing shard {shard_path}")
                self.assertEqual(stat.S_IMODE(shard_path.stat().st_mode), 0o600)
                shard_txt = gzip.decompress(shard_path.read_bytes()).decode("utf-8")
                self.assertNotIn("ZST_SUPER_SECRET", shard_txt)
                self.assertNotIn(str(codex_home), shard_txt)
                shard_obj = json.loads(shard_txt)
                self.assertIn("sessions/2026/10/01/rollout-2026-10-01T10-00-00-sess-zst-001.jsonl.zst", shard_obj["files"])

                # Round-trip reload from compact gzipped shard in a fresh store instance
                store2 = module.CodexUsageStore(allow_bg_zst=False)
                rep2 = store2.query_report(period="all")
                self.assertEqual(rep2["totals"]["requests"], 1)
                self.assertEqual(rep2["requests"][0]["ttft_ms"], 1000)
                self.assertEqual(rep2["requests"][0]["tt_answer_ms"], 2000)
                self.assertEqual(rep2["requests"][0]["duration_ms"], 3920)

                # Query report returns indexed .zst record with accurate TTFT & zero secrets
                rep = store.query_report(period="all")
                self.assertEqual(rep["totals"]["requests"], 1)
                self.assertEqual(rep["zst"]["indexed_files"], 1)
                self.assertEqual(rep["requests"][0]["ttft_ms"], 1000)
                self.assertEqual(rep["requests"][0]["tt_answer_ms"], 2000)
                self.assertEqual(rep["requests"][0]["duration_ms"], 3920)
                self.assertNotIn("ZST_SUPER_SECRET", json.dumps(rep))

                # Disabling include_zst hides .zst records immediately without touching cache
                module.save_ui_settings({"include_zst": False})
                rep_off = store.query_report(period="all")
                self.assertEqual(rep_off["totals"]["requests"], 0)
                self.assertFalse(rep_off["zst"]["enabled"])

                # Re-enabling restores instantly from disk shard
                module.save_ui_settings({"include_zst": True})
                rep_on = store.query_report(period="all")
                self.assertEqual(rep_on["totals"]["requests"], 1)

                # Zero-damage: CODEX_HOME untouched
                zst_stat_after = zst_path.stat()
                self.assertEqual(zst_stat_after.st_mtime_ns, zst_stat_before.st_mtime_ns)
                self.assertEqual(zst_stat_after.st_size, zst_stat_before.st_size)
                codex_files_after = sorted(str(p.relative_to(codex_home)) for p in codex_home.rglob("*"))
                self.assertEqual(codex_files_after, codex_files_before)
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

            # 3. Live --worker non-blocking background indexing with fresh empty cache dir
            bg_cache = root / "bg_cache"
            env_w = dict(os.environ)
            env_w["HOME"] = str(fake_home)
            env_w["CODEX_HOME"] = str(codex_home)
            env_w["CODEX_USAGE_CACHE_DIR"] = str(bg_cache)
            env_w["CODEX_USAGE_SETTINGS_PATH"] = str(root / "bg_cfg" / "settings.json")
            proc = subprocess.Popen(
                [sys.executable, str(SCRIPT), "--worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env_w,
                text=True,
            )
            try:
                assert proc.stdin is not None and proc.stdout is not None
                indexed = False
                for i in range(1, 25):
                    proc.stdin.write(json.dumps({"id": i, "cmd": "query", "period": "all"}) + "\n")
                    proc.stdin.flush()
                    line = proc.stdout.readline()
                    self.assertTrue(line, "Worker closed unexpectedly")
                    resp = json.loads(line)
                    self.assertTrue(resp.get("ok"), f"Worker error: {resp}")
                    z = resp["data"]["zst"]
                    if z["indexed_files"] == 1 and z["pending_files"] == 0:
                        self.assertEqual(resp["data"]["totals"]["requests"], 1)
                        self.assertEqual(z["failed_files"], 1)
                        indexed = True
                        break
                    time.sleep(0.08)
                self.assertTrue(indexed, "Background worker did not finish indexing .jsonl.zst in time")
            finally:
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception:
                            pass
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)

    def test_round2_zst_audit_regressions(self) -> None:
        zstd_bin = shutil.which("zstd") or (
            "/opt/homebrew/bin/zstd" if Path("/opt/homebrew/bin/zstd").is_file() else None
        )
        if not zstd_bin:
            self.skipTest("zstd binary unavailable for test fixture generation")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codex_home = root / "codex_home"
            cache_dir = root / "cache"
            settings_path = root / "cfg" / "settings.json"
            sess_dir = codex_home / "sessions" / "2026" / "10" / "15"
            sess_dir.mkdir(parents=True)

            t0_ms = int(datetime(2026, 10, 15, 10, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
            enc_blob = "E" * 6000
            cmd_decoy = '{"started_at_ms":9999999999999,"completed_at_ms":9999999999999}' + ("Z" * 9000)

            # Session with:
            # 1) event_msg:thread_settings_applied setting service_tier="priority" (2.0x cost on gpt-6.3-astra)
            # 2) >5KB custom_tool_call where encrypted_content precedes call_id (must NOT drop item_ids)
            # 3) >9KB item_completed with decoy started_at_ms in payload text (must use real tail timestamp)
            # 4) second thread_settings_applied resetting service_tier to "default"
            lines = [
                json.dumps({"timestamp": "2026-10-15T10:00:00.000Z", "type": "session_meta", "payload": {"id": "sess-r2-001"}}),
                json.dumps({
                    "timestamp": "2026-10-15T10:00:00.050Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "thread_settings_applied",
                        "thread_settings": {"model": "gpt-6.3-astra", "reasoning_effort": "xhigh", "service_tier": "priority"},
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-15T10:00:00.200Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "item": {"type": "CommandExecution", "id": "cmd_r2_1", "aggregated_output": cmd_decoy},
                        "started_at_ms": t0_ms + 100,
                        "completed_at_ms": t0_ms + 200,
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-15T10:00:01.000Z",
                    "type": "response_item",
                    "payload": {
                        "type": "custom_tool_call",
                        "encrypted_content": enc_blob,
                        "call_id": "ctc_after_encrypted_123",
                        "name": "exec_command",
                        "input": "ls",
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-15T10:00:02.000Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r2_1",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 100000, "cached_input_tokens": 0, "output_tokens": 10000, "reasoning_output_tokens": 0},
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-15T10:00:03.000Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "thread_settings_applied",
                        "thread_settings": {"service_tier": "default"},
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-15T10:00:04.000Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r2_2",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 100000, "cached_input_tokens": 0, "output_tokens": 10000, "reasoning_output_tokens": 0},
                    },
                }),
            ]
            plain_ref = root / "r2_plain.jsonl"
            plain_ref.write_text("\n".join(lines) + "\n", encoding="utf-8")
            zst_ok = sess_dir / "rollout-2026-10-15T10-00-00-sess-r2-001.jsonl.zst"
            subprocess.run([zstd_bin, "-q", "-f", "-o", str(zst_ok), str(plain_ref)], check=True)

            # Truncated zst frame + empty 0-byte zst must BOTH fail (not silently cache 0 records!)
            raw_zst_bytes = zst_ok.read_bytes()
            zst_trunc = sess_dir / "rollout-2026-10-15T09-00-00-truncated.jsonl.zst"
            zst_trunc.write_bytes(raw_zst_bytes[: max(8, len(raw_zst_bytes) // 2)])
            zst_empty = sess_dir / "rollout-2026-10-15T08-00-00-empty.jsonl.zst"
            zst_empty.write_bytes(b"")

            # Verify direct parse: priority tier, encrypted_content call_id preserved, real tail timestamp used
            recs, _q = module.parse_rollout_file(zst_ok)
            self.assertEqual(len(recs), 2)
            self.assertEqual(recs[0]["service_tier"], "priority")
            self.assertEqual(recs[0]["effort"], "xhigh")
            self.assertIn("ctc_after_encrypted_123", recs[0]["item_ids"])
            self.assertEqual(recs[0]["prev_boundary_ms"], t0_ms + 200)  # NOT decoy 9999999999999
            self.assertEqual(recs[1]["service_tier"], "default")

            with self.assertRaises(RuntimeError):
                module.parse_rollout_file(zst_trunc)
            with self.assertRaises(RuntimeError):
                module.parse_rollout_file(zst_empty)

            # Verify >MAX_ROLLOUT_LINE_BYTES overflow still preserves head & tail timestamps
            old_cap = module.MAX_ROLLOUT_LINE_BYTES
            module.MAX_ROLLOUT_LINE_BYTES = 4096
            try:
                recs_ov, _ = module.parse_rollout_file(zst_ok)
                self.assertEqual(len(recs_ov), 2)
                self.assertEqual(recs_ov[0]["prev_boundary_ms"], t0_ms + 200)
            finally:
                module.MAX_ROLLOUT_LINE_BYTES = old_cap

            # Verify shard validation rejects bool ints, non-str item_ids, and self-heals zlib.error
            self.assertFalse(module._is_valid_cached_raw_record({"ts_ms": True, "model": "gpt-5", "output": 1, "input_total": 1}))
            self.assertFalse(module._is_valid_cached_raw_record({"ts_ms": 1, "model": "gpt-5", "output": 1, "input_total": 1, "item_ids": [{}]}))
            self.assertIsNone(module._validate_packed_rows([["t", 1, True, "", "m", "m", "", "", "C", 1, 0, 0, 1, 0, None, "", None, "", None, 0, None, 0, []]]))

            fake_home = root / "fake_home"
            fake_home.mkdir(exist_ok=True)
            old_env = {k: os.environ.get(k) for k in ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")}
            os.environ["HOME"] = str(fake_home)
            os.environ["CODEX_HOME"] = str(codex_home)
            os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
            os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)
            try:
                # Plant a corrupt deflate payload shard (zlib.error) -> must self-heal without crashing
                shard_dir = cache_dir / f"zst-cache-v{module.CACHE_VERSION}"
                shard_dir.mkdir(parents=True, exist_ok=True)
                bad_shard = shard_dir / "2026-09.json.gz"
                good_gz = bytearray(gzip.compress(b'{"version":3,"month":"2026-09","files":{}}'))
                good_gz[len(good_gz) // 2] ^= 0xFF
                bad_shard.write_bytes(bytes(good_gz))

                store = module.CodexUsageStore(allow_bg_zst=False)
                st = store.index_zst_now(include_archived=False, budget_sec=10.0)
                self.assertFalse(bad_shard.exists(), "Corrupt zlib shard must be unlinked to self-heal")
                self.assertEqual(st["indexed_files"], 1)
                self.assertEqual(st["failed_files"], 2)  # truncated + empty

                # Priority turn cost must be exactly 2.0x default turn cost
                rep = store.query_report(period="all")
                self.assertEqual(rep["totals"]["requests"], 2)
                by_rid = {r["response_id"]: r for r in rep["requests"]}
                self.assertAlmostEqual(by_rid["resp_r2_1"]["cost"], by_rid["resp_r2_2"]["cost"] * 2.0, places=5)

                # Deleting zst_ok must evict it cleanly from cache & query_report
                zst_ok.unlink()
                store._zst_cache._disc_key = None
                rep_del = store.query_report(period="all")
                self.assertEqual(rep_del["totals"]["requests"], 0)
                self.assertEqual(rep_del["zst"]["indexed_files"], 0)

                # Disabling include_zst must immediately drop _entries RAM and stay disabled
                store.set_zst_enabled(False)
                self.assertFalse(store._zst_cache._enabled)
                self.assertEqual(len(store._zst_cache._entries), 0)
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

            # Verify --worker handles SIGTERM cleanly (exits 0 without leaving .tmp-*.json.gz)
            zst_sig = sess_dir / "rollout-2026-10-15T11-00-00-sigterm.jsonl.zst"
            subprocess.run([zstd_bin, "-q", "-f", "-o", str(zst_sig), str(plain_ref)], check=True)
            sig_cache = root / "sig_cache"
            env_sig = dict(os.environ)
            env_sig["HOME"] = str(fake_home)
            env_sig["CODEX_HOME"] = str(codex_home)
            env_sig["CODEX_USAGE_CACHE_DIR"] = str(sig_cache)
            env_sig["CODEX_USAGE_SETTINGS_PATH"] = str(root / "sig_cfg" / "settings.json")
            wproc = subprocess.Popen(
                [sys.executable, str(SCRIPT), "--worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env_sig,
                text=True,
            )
            try:
                assert wproc.stdin is not None and wproc.stdout is not None
                wproc.stdin.write(json.dumps({"id": 1, "cmd": "query", "period": "all"}) + "\n")
                wproc.stdin.flush()
                first_line = wproc.stdout.readline()
                self.assertTrue(json.loads(first_line)["ok"])
                time.sleep(0.25)
                wproc.send_signal(signal.SIGTERM)
                rc = wproc.wait(timeout=5)
                self.assertEqual(rc, 0, f"Worker did not exit cleanly on SIGTERM (rc={rc})")
                leftovers = list(sig_cache.rglob(".tmp-*")) if sig_cache.exists() else []
                self.assertEqual(leftovers, [], f"Orphan temp files after SIGTERM: {leftovers}")
            finally:
                for s in (wproc.stdin, wproc.stdout, wproc.stderr):
                    if s is not None:
                        try:
                            s.close()
                        except Exception:
                            pass
                if wproc.poll() is None:
                    wproc.kill()
                    wproc.wait(timeout=3)

    def test_round3_concurrency_parser_and_shutdown_regressions(self) -> None:
        zstd_bin = shutil.which("zstd") or (
            "/opt/homebrew/bin/zstd" if Path("/opt/homebrew/bin/zstd").is_file() else None
        )
        if not zstd_bin:
            self.skipTest("zstd binary unavailable for test fixture generation")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_home = root / "fake_home"
            fake_home.mkdir()
            codex_home = root / "codex_home"
            cache_dir = root / "cache"
            settings_path = root / "cfg" / "settings.json"
            sess_dir = codex_home / "sessions" / "2026" / "10" / "20"
            sess_dir.mkdir(parents=True)

            t0_ms = int(datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
            # 1) [BE-P2-1] & [BE-P2-4]:
            #    - >5KB assistant message containing nested {"role":"user"} inside content must NOT be dropped as user message
            #    - >9KB item_completed with inner started_at_ms inside item and outer started_at_ms:null must honor outer null
            #    - token_usage_record with explicit "service_tier": null must NOT fall back to stale priority
            lines = [
                json.dumps({"timestamp": "2026-10-20T12:00:00.000Z", "type": "session_meta", "payload": {"id": "sess-r3-001"}}),
                json.dumps({"timestamp": "2026-10-20T12:00:00.050Z", "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "service_tier": "priority"}}),
                json.dumps({
                    "timestamp": "2026-10-20T12:00:00.200Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "item": {
                            "type": "CommandExecution",
                            "id": "cmd_r3_null",
                            "aggregated_output": '{"started_at_ms":1111111111111,"completed_at_ms":2222222222222}' + ("X" * 9000),
                        },
                        "started_at_ms": None,
                        "completed_at_ms": t0_ms + 200,
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-20T12:00:01.000Z",
                    "type": "response_item",
                    "payload": {
                        "type": "message",
                        "id": "msg_r3_asst",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": '{"role":"user","nested":true}' + ("Y" * 5000)}],
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-20T12:00:02.000Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r3_null_tier",
                        "model": "gpt-6.3-astra",
                        "service_tier": None,
                        "usage": {"input_tokens": 50000, "cached_input_tokens": 0, "output_tokens": 500, "reasoning_output_tokens": 0},
                    },
                }),
            ]
            plain_ref = root / "r3_plain.jsonl"
            plain_ref.write_text("\n".join(lines) + "\n", encoding="utf-8")
            zst_path = sess_dir / "rollout-2026-10-20T12-00-00-11111111-1111-1111-1111-111111111111_22222222-2222-2222-2222-222222222222.jsonl.zst"
            subprocess.run([zstd_bin, "-q", "-f", "-o", str(zst_path), str(plain_ref)], check=True)

            # [BE-P3-4] Forked filename picks child (last) UUID
            self.assertEqual(
                module._default_thread_id_from_path(zst_path),
                "22222222-2222-2222-2222-222222222222",
            )

            recs, _ = module.parse_rollout_file(zst_path)
            self.assertEqual(len(recs), 1)
            self.assertIn("msg_r3_asst", recs[0]["item_ids"])
            self.assertEqual(recs[0]["prev_boundary_ms"], t0_ms + 200)
            self.assertNotEqual(recs[0]["rollout_first_item_ms"], 1111111111111)
            self.assertEqual(recs[0]["service_tier"], "")

            # [BE-P2-4] enrich_record must NOT let SQLite tier overwrite explicit rollout service_tier
            raw_with_tier = dict(recs[0])
            raw_with_tier["service_tier"] = "flex"
            fake_timing = {
                "send_ms": t0_ms + 250,
                "first_item_ms": t0_ms + 900,
                "first_answer_ms": t0_ms + 1000,
                "end_ms": t0_ms + 2000,
                "reasoning_ms": 0,
                "service_tier": "priority",
                "first_item_type": "message",
            }
            enriched = module.enrich_record(raw_with_tier, fake_timing)
            self.assertEqual(enriched["service_tier"], "flex")

            # [BE-P3-1] Active in-flight SQLite span computes reasoning_ms from reasoning_ranges
            sq_store = module.SqliteTimingStore()
            sq_store._loaded = True
            sq_store._state["wal_mode_used"] = "wal_ro"
            sq_store._state["active_by_thread"] = {
                "th-live": [{
                    "thread_id": "th-live",
                    "response_id": "resp-live",
                    "item_ids": ["rs_live"],
                    "send_ms": 1000,
                    "first_item_ms": 1200,
                    "first_answer_ms": 1800,
                    "end_ms": 2000,
                    "reasoning_ms": 0,
                    "reasoning_ranges": {"rs_live": [1200, 1750]},
                    "first_item_type": "reasoning",
                    "service_tier": "",
                }]
            }
            sp_live, _ = sq_store.lookup_with_id(
                thread_id="th-live", response_id="resp-live", item_ids=["rs_live"], end_ms=2000
            )
            self.assertIsNotNone(sp_live)
            self.assertEqual(sp_live["reasoning_ms"], 550)

            # [BE-P0-1], [BE-P1-2], [BE-P1-3], [BE-P1-4] Concurrency & shard safety invariants
            old_env = {k: os.environ.get(k) for k in ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")}
            os.environ["HOME"] = str(fake_home)
            os.environ["CODEX_HOME"] = str(codex_home)
            os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
            os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)
            try:
                store = module.CodexUsageStore(allow_bg_zst=False)
                st = store.index_zst_now(include_archived=False, budget_sec=10.0)
                self.assertEqual(st["indexed_files"], 1)
                shard_path = cache_dir / f"zst-cache-v{module.CACHE_VERSION}" / "2026-10.json.gz"
                self.assertTrue(shard_path.is_file())
                shard_bytes_before = shard_path.read_bytes()

                # [BE-P0-1] Closing include_zst & calling _save_dirty_months MUST NOT delete or empty disk shard
                zc = store._zst_cache
                old_epoch = zc._enabled_epoch
                zc.set_enabled(False)
                zc._save_dirty_months({"2026-10"}, expected_epoch=old_epoch)
                zc._save_dirty_months({"2026-10"})
                self.assertTrue(shard_path.is_file(), "set_enabled(False) race deleted disk shard!")
                self.assertEqual(shard_path.read_bytes(), shard_bytes_before)

                # Rapid False -> True before disk reload also MUST NOT wipe disk shard
                zc.set_enabled(True)
                self.assertFalse(zc._loaded_disk)
                zc._save_dirty_months({"2026-10"})
                self.assertEqual(shard_path.read_bytes(), shard_bytes_before)

                # Reload cleanly and verify [BE-P1-2]: stale empty active_keys must NOT evict existing file on disk
                zc._load_disk_shards()
                self.assertEqual(len(zc._entries), 1)
                zc._evict_deleted_keys(codex_home, False, set())
                self.assertEqual(len(zc._entries), 1, "Stale active_keys evicted an existing .zst file!")

                # [BE-P1-3]: backoff-only pending file must NOT stick indexing=True (even with allow_bg=True!)
                bad_key = "sessions/2026/10/20/rollout-2026-10-20T13-00-00-backoff.jsonl.zst"
                backoff_file = codex_home / bad_key
                backoff_file.write_bytes(b"transient")
                st_b = backoff_file.stat()
                sig_b = f"{st_b.st_size}:{st_b.st_mtime_ns}"
                bg_spawned: list[bool] = []
                orig_ensure_bg = zc._ensure_bg_thread
                zc._allow_bg = True
                zc._ensure_bg_thread = lambda *a, **kw: bg_spawned.append(True)  # type: ignore[assignment]
                try:
                    zc._transient_fails[bad_key] = (sig_b, 1, time.monotonic() + 60.0)
                    zc._disc_key = None
                    _ents, _zgen, status = zc.get_snapshot(codex_home, False, enabled=True)
                    self.assertFalse(status["indexing"], "Backoff-only pending file must not report indexing=True")
                    self.assertEqual(status["pending_files"], 1)
                    self.assertEqual(bg_spawned, [], "Backoff-only pending file must not spawn bg thread")

                    # Once backoff expires, the same file MUST flip indexing=True and schedule bg thread
                    zc._transient_fails[bad_key] = (sig_b, 1, time.monotonic() - 1.0)
                    zc._disc_key = None
                    _ents2, _zgen2, status2 = zc.get_snapshot(codex_home, False, enabled=True)
                    self.assertTrue(status2["indexing"], "Expired backoff file must report indexing=True")
                    self.assertEqual(len(bg_spawned), 1)
                finally:
                    zc._allow_bg = False
                    zc._ensure_bg_thread = orig_ensure_bg  # type: ignore[assignment]
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

            # [SVC-P1-6] & [SVC-P3-3] ENOENT fast-fail + same-tick stop() must not stall 2100ms
            enoent_js = r"""
import assert from "node:assert/strict";
import { startServer } from "./service.mjs";

const s = await startServer({ port: 0 });
try {
  const t0 = Date.now();
  const r = await fetch(`http://127.0.0.1:${s.port}/api/data?period=today`, { headers: { "X-Page-Token": s.pageToken } });
  const elapsed = Date.now() - t0;
  assert.equal(r.status, 500);
  const body = await r.json();
  assert.match(String(body.error || ""), /ENOENT|spawn/i);
  assert.ok(elapsed < 1500, `Expected fast fail on ENOENT, took ${elapsed}ms`);
  // Trigger same-tick spawn fail followed immediately by s.stop()
  const pFail = fetch(`http://127.0.0.1:${s.port}/api/data?period=today`, { headers: { "X-Page-Token": s.pageToken } }).catch(() => null);
  const ts = Date.now();
  await s.stop();
  const stopMs = Date.now() - ts;
  await pFail;
  assert.ok(stopMs < 800, `stop() on failed spawn stalled for ${stopMs}ms`);
} finally {
  await s.stop();
}
console.log("ENOENT_FAST_FAIL_OK");
"""
            env_no_py = dict(os.environ)
            env_no_py["PATH"] = str(root / "empty_bin")
            (root / "empty_bin").mkdir(exist_ok=True)
            node_bin = shutil.which("node") or "node"
            res_en = subprocess.run(
                [node_bin, "--input-type=module", "-e", enoent_js],
                cwd=str(ROOT),
                env=env_no_py,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(res_en.returncode, 0, f"ENOENT test failed:\n{res_en.stdout}\n{res_en.stderr}")
            self.assertIn("ENOENT_FAST_FAIL_OK", res_en.stdout)

    def test_round4_parser_sqlite_fd_and_ui_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1) [BE-P1-1] & [BE-P2-4]: item_completed >8KB & >256KB outer_tail MUST extract timestamps (not b"}}"),
            #    handle timestamps before "item", and message >256KB with id after content must keep item_id
            t0_ms = int(datetime(2026, 10, 22, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
            r4_jsonl = root / "r4_item_completed.jsonl"
            lines = [
                json.dumps({"timestamp": "2026-10-22T12:00:00.000Z", "type": "session_meta", "payload": {"id": "sess-r4-001"}}),
                json.dumps({"timestamp": "2026-10-22T12:00:00.050Z", "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}}),
                # >9KB CommandExecution where completed_at_ms (t0+200) != line timestamp (t0+900)
                json.dumps({
                    "timestamp": "2026-10-22T12:00:00.900Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "item": {"type": "CommandExecution", "id": "cmd_r4_1", "aggregated_output": '{"completed_at_ms":999}' + ("A" * 9500)},
                        "started_at_ms": t0_ms + 100,
                        "completed_at_ms": t0_ms + 200,
                    },
                }),
                # >270KB AgentMessage item_completed (exceeds 256KB fast-path threshold)
                json.dumps({
                    "timestamp": "2026-10-22T12:00:04.000Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "item": {"type": "AgentMessage", "id": "msg_r4_big", "text": "B" * 270_000},
                        "started_at_ms": t0_ms + 1500,
                        "completed_at_ms": t0_ms + 3500,
                    },
                }),
                # >270KB response_item message where "id" appears AFTER "content"
                '{"timestamp":"2026-10-22T12:00:04.100Z","type":"response_item","payload":{"type":"message","role":"assistant","content":[{"type":"output_text","text":"'
                + ("C" * 270_000)
                + '"}],"id":"msg_r4_tail_id"}}',
                json.dumps({
                    "timestamp": "2026-10-22T12:00:04.200Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r4_1",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 10000, "cached_input_tokens": 0, "output_tokens": 400, "reasoning_output_tokens": 0},
                    },
                }),
                # >9KB CommandExecution with started_at_ms/completed_at_ms BEFORE "item"
                json.dumps({
                    "timestamp": "2026-10-22T12:00:05.900Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "started_at_ms": t0_ms + 5100,
                        "completed_at_ms": t0_ms + 5200,
                        "item": {"type": "CommandExecution", "id": "cmd_r4_pre", "aggregated_output": "D" * 9500},
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-22T12:00:06.500Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r4_2",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 10000, "cached_input_tokens": 0, "output_tokens": 200, "reasoning_output_tokens": 0},
                    },
                }),
            ]
            r4_jsonl.write_text("\n".join(lines) + "\n", encoding="utf-8")
            recs, _ = module.parse_rollout_file(r4_jsonl)
            self.assertEqual(len(recs), 2)
            self.assertEqual(recs[0]["prev_boundary_ms"], t0_ms + 200)
            self.assertEqual(recs[0]["rollout_first_msg_ms"], t0_ms + 1500)
            self.assertIn("msg_r4_big", recs[0]["item_ids"])
            self.assertIn("msg_r4_tail_id", recs[0]["item_ids"])
            self.assertEqual(recs[1]["prev_boundary_ms"], t0_ms + 5200)

            # 2) [BE-P1-4] _atomic_write_json / _atomic_write_json_gz must NEVER double-close fd on os.replace failure
            closed_fds: list[int] = []
            real_close = os.close
            real_replace = os.replace
            def tracking_close(fd: int) -> None:
                closed_fds.append(fd)
                real_close(fd)
            def fail_replace(src: str, dst: Any) -> None:
                raise OSError("simulated replace fail")
            os.close = tracking_close  # type: ignore[assignment]
            os.replace = fail_replace  # type: ignore[assignment]
            try:
                with self.assertRaises(OSError):
                    module._atomic_write_json(root / "a.json", {"ok": 1})
                with self.assertRaises(OSError):
                    module._atomic_write_json_gz(root / "a.json.gz", {"ok": 1})
                self.assertEqual(closed_fds, [], f"os.close() was called on already-closed fd: {closed_fds}")
            finally:
                os.close = real_close  # type: ignore[assignment]
                os.replace = real_replace  # type: ignore[assignment]

            # 3) [BE-P2-3] & [BE-P3-1] HTTP retry LIFO/FIFO fix + collision-free tuple active_key
            sq = module.SqliteTimingStore()
            sq._loaded = True
            sq._state["wal_mode_used"] = "wal_ro"
            base_sec = 1766570400
            sq._ingest_rows([
                (1, base_sec, 0, "th-retry", "feedback_tags", 'endpoint="/responses"'),
                (2, base_sec + 2, 0, "th-retry", "feedback_tags", 'endpoint="/responses"'),
                (3, base_sec + 3, 0, "th-retry", "codex_core::stream_events_utils", 'Output item item_type="message" item_id="msg_retry_ok"'),
                (4, base_sec + 5, 0, "th-retry", "feedback_tags", 'last_model_response_id="resp_retry_ok"'),
            ])
            sp_ok, _ = sq.lookup_with_id(thread_id="th-retry", response_id="resp_retry_ok", item_ids=["msg_retry_ok"], end_ms=(base_sec + 5) * 1000)
            self.assertIsNotNone(sp_ok)
            self.assertEqual(sp_ok["send_ms"], (base_sec + 2) * 1000)
            self.assertEqual(sp_ok["first_item_ms"], (base_sec + 3) * 1000)

            sq._state["active_by_thread"]["th-tuple"] = [{
                "thread_id": "th-tuple", "send_ms": 1000, "first_item_ms": 1200, "first_msg_ms": 1200,
                "reasoning_ranges": {}, "reasoning_ms": 0, "item_ids": ["msg_tup"], "first_item_type": "message",
            }]
            _sp_t, tup_key = sq.lookup_with_id(thread_id="th-tuple", response_id="", item_ids=["msg_tup"], end_ms=2000)
            self.assertEqual(tup_key, ("th-tuple", 0))

            # 4) [BE-P3-2] Path redaction handles spaces & /Volumes/
            red = module._safe_error_text(OSError("open '/Users/Jane Doe/.codex/logs_2.sqlite' /Volumes/Ext/file failed"))
            self.assertNotIn("Jane", red)
            self.assertNotIn("Doe", red)
            self.assertNotIn("/Volumes", red)

            # 5) [FE-P1-5] System dark mode @media must NOT regress to low-contrast #059669 / #10b981 buttons
            css_text = (ROOT / "ui" / "style.css").read_text(encoding="utf-8")
            self.assertNotIn("--accent-btn-bg: #059669", css_text)
            self.assertNotIn("--accent-btn-hover: #10b981", css_text)
            self.assertEqual(css_text, (ROOT / "static" / "style.css").read_text(encoding="utf-8"))

            # 6) [FE-P2-17] formatAxisTickLabels same-day 1.5s burst stays HH:mm:ss (never bloats to MM/DD)
            r4_fe_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
const src = fs.readFileSync("./ui/app.js", "utf8").replace(
  '  if (document.readyState === "loading") {',
  '  globalThis.__T4__ = { formatAxisTickLabels };\n  if (document.readyState === "loading") {'
);
const ctx = vm.createContext({
  document: { readyState: "complete", getElementById: () => null, addEventListener: () => {} },
  window: {}, navigator: { language: "zh-CN" }, location: { search: "" }, URLSearchParams,
});
vm.runInContext(src, ctx);
const t0 = Date.UTC(2026, 11, 24, 14, 32, 7, 100);
const lbls = ctx.__T4__.formatAxisTickLabels([t0, t0 + 300, t0 + 600, t0 + 900, t0 + 1200], 1200);
for (const l of lbls) {
  assert.ok(!l.includes("/"), `Same-day burst must not add MM/DD prefix: ${l}`);
}
console.log("R4_FE_OK");
"""
            node_bin = shutil.which("node") or "node"
            res_r4fe = subprocess.run([node_bin, "--input-type=module", "-e", r4_fe_js], cwd=str(ROOT), capture_output=True, text=True, timeout=15)
            self.assertEqual(res_r4fe.returncode, 0, f"R4 FE test failed: {res_r4fe.stderr}")
            self.assertIn("R4_FE_OK", res_r4fe.stdout)

    def test_round5_audit_regressions(self) -> None:
        """Regression suite for Round 5 audit fixes across backend, service, boot, and frontend."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1) [BE-P2-1] _safe_error_text redacts >160-char quoted space paths, escaped \', and Windows C:/ paths before truncating
            long_path = "/Users/Secret User Name/" + ("sub folder/" * 18) + "target.sqlite"
            err1 = module._safe_error_text(OSError(f"cannot open '{long_path}' because permission denied"))
            self.assertNotIn("Secret", err1)
            self.assertNotIn("target.sqlite", err1)
            err2 = module._safe_error_text(OSError(r"open '/Users/O\'Brien/file.db' and C:/Users/Alice/AppData/x.db failed"))
            self.assertNotIn("Brien", err2)
            self.assertNotIn("Alice", err2)

            # 2) [BE-P2-2] & [BE-P2-3] Depth-isolated JSON tail scanner blocks nested id/role spoofing and handles trailing meta/content-before-id
            r5_jsonl = root / "rollout-2026-10-23T12-00-00-11111111-2222-3333-4444-555555555555.jsonl"
            t0_ms = int(datetime(2026, 10, 23, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
            lines = [
                json.dumps({
                    "timestamp": "2026-10-23T12:00:00.100Z",
                    "type": "session_meta",
                    "payload": {"id": "11111111-2222-3333-4444-555555555555", "originator": "codex_cli_rs"},
                }),
                json.dumps({
                    "timestamp": "2026-10-23T12:00:00.200Z",
                    "type": "event_msg",
                    "payload": {"type": "task_started"},
                }),
                # >262 KB assistant message whose nested annotations contain spoofed role="user" and id="fake_nested_id"
                json.dumps({
                    "timestamp": "2026-10-23T12:00:01.000Z",
                    "type": "response_item",
                    "payload": {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": "A" * 270_000, "annotations": [{"role": "user", "id": "fake_nested_id"}]}
                        ],
                        "role": "assistant",
                        "id": "real_msg_id_r5",
                    },
                }),
                # >262 KB item_completed with content BEFORE id AND a trailing sibling meta object
                json.dumps({
                    "timestamp": "2026-10-23T12:00:02.000Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "started_at_ms": t0_ms + 1200,
                        "completed_at_ms": t0_ms + 1900,
                        "item": {
                            "type": "AgentMessage",
                            "content": [{"type": "Text", "text": "B" * 270_000}],
                            "id": "real_agent_item_id",
                        },
                        "meta": {"nested": {"k": "v" * 200}},
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-23T12:00:02.500Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r5_1",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 5000, "cached_input_tokens": 0, "output_tokens": 100, "reasoning_output_tokens": 0},
                    },
                }),
                # >8 KB CommandExecution item_completed with trailing meta >1200 bytes
                json.dumps({
                    "timestamp": "2026-10-23T12:00:04.000Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "item_completed",
                        "started_at_ms": t0_ms + 3000,
                        "completed_at_ms": t0_ms + 3800,
                        "item": {"type": "CommandExecution", "id": "cmd_r5", "aggregated_output": "C" * 9500},
                        "meta": {"trace": "X" * 1500},
                    },
                }),
                json.dumps({
                    "timestamp": "2026-10-23T12:00:05.000Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_r5_2",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 6000, "cached_input_tokens": 0, "output_tokens": 120, "reasoning_output_tokens": 0},
                    },
                }),
            ]
            r5_jsonl.write_text("\n".join(lines) + "\n", encoding="utf-8")
            recs, _ = module.parse_rollout_file(r5_jsonl)
            self.assertEqual(len(recs), 2)
            # Spoofed nested role="user" must NOT hijack prev_boundary_ms; fake_nested_id must NOT enter item_ids
            self.assertEqual(recs[0]["prev_boundary_ms"], t0_ms + 200)
            self.assertNotIn("fake_nested_id", recs[0]["item_ids"])
            self.assertIn("real_msg_id_r5", recs[0]["item_ids"])
            self.assertIn("real_agent_item_id", recs[0]["item_ids"])
            # CommandExecution completed_at_ms preserved even with 1.5KB trailing meta
            self.assertEqual(recs[1]["prev_boundary_ms"], t0_ms + 3800)

            # 3) [BE-P1-1] _transient_fails pruning when include_archived=False or file matches _entries
            home_dir = root / "codex_home_p1"
            (home_dir / "sessions").mkdir(parents=True, exist_ok=True)
            zcache = module.ZstRolloutCache(allow_background=False)
            zcache._shard_dir = root / "zst_shards_p1"
            zcache._shard_dir.mkdir(parents=True, exist_ok=True)
            zcache._home_sig = str(home_dir)
            zcache._loaded_disk = True
            zcache._loaded_zst_disk = True
            zcache._transient_fails["archived_sessions/2026/old.jsonl.zst"] = ("1:100", 1, time.monotonic() - 10)
            zcache._transient_fails["sessions/2026/10/23/gone.jsonl.zst"] = ("1:100", 1, time.monotonic() - 10)
            zcache.index_pending_sync(home_dir, False, budget_sec=1.0)
            # Stale non-archived transient fail must be pruned; archived transient fail stays ignored when include_archived=False
            self.assertNotIn("sessions/2026/10/23/gone.jsonl.zst", zcache._transient_fails)
            zcache.set_enabled(False)
            self.assertEqual(zcache._transient_fails, {})

            # 4) [BE-P1-2] _load_disk_shards transient OSError must NOT allow _save_dirty_months to wipe unread disk shard
            shard_dir = root / "zst_shards_p2"
            shard_dir.mkdir(parents=True, exist_ok=True)
            shard_path = shard_dir / "2026-10.json.gz"
            original_payload = {
                "version": module.CACHE_VERSION,
                "month": "2026-10",
                "files": {
                    "sessions/2026/10/01/old.jsonl.zst": {"sig": "1:100", "r": [], "quotas": {}},
                },
                "failed": {},
            }
            module._atomic_write_json_gz(shard_path, original_payload)
            zc2 = module.ZstRolloutCache(allow_background=False)
            zc2._shard_dir = shard_dir
            real_gzip_open = gzip.open
            fail_reads = True
            def flaky_gzip_open(p, mode="rb", *a, **kw):
                if fail_reads and "r" in str(mode) and Path(p) == shard_path:
                    raise OSError("simulated EMFILE")
                return real_gzip_open(p, mode, *a, **kw)
            gzip.open = flaky_gzip_open  # type: ignore[assignment]
            try:
                zc2._load_disk_shards()
                self.assertIn("2026-10", zc2._unloaded_months)
                zc2._entries["sessions/2026/10/02/new.jsonl.zst"] = {
                    "sig": "2:200", "rows": [], "quotas": {}, "month": "2026-10"
                }
                # While read still fails, _save_dirty_months MUST skip writing and preserve old shard intact
                zc2._save_dirty_months({"2026-10"}, expected_epoch=zc2._enabled_epoch)
            finally:
                gzip.open = real_gzip_open  # type: ignore[assignment]
            with gzip.open(shard_path, "rt", encoding="utf-8") as fh:
                on_disk = json.load(fh)
            self.assertIn("sessions/2026/10/01/old.jsonl.zst", on_disk["files"])
            # Once transient OSError clears, _save_dirty_months merges disk + memory safely
            zc2._save_dirty_months({"2026-10"}, expected_epoch=zc2._enabled_epoch)
            with gzip.open(shard_path, "rt", encoding="utf-8") as fh:
                merged = json.load(fh)
            self.assertIn("sessions/2026/10/01/old.jsonl.zst", merged["files"])
            self.assertIn("sessions/2026/10/02/new.jsonl.zst", merged["files"])
            self.assertNotIn("2026-10", zc2._unloaded_months)

            # 5) [BE-P2-5], [BE-P2-6], [BE-P3-3] SqliteTimingStore dead retry span cleanup + corrupt active_by_thread normalization
            sq = module.SqliteTimingStore()
            sq._loaded = True
            base_sec = 1766570400
            sq._ingest_rows([
                (1, base_sec, 0, "th-dead", "feedback_tags", 'endpoint="/responses"'),
                (2, base_sec + 1, 0, "th-dead", "feedback_tags", 'endpoint="/responses"'),
                # Completes WITHOUT any intermediate Output item -> match_idx is None, MUST drop dead span #1 too
                (3, base_sec + 3, 0, "th-dead", "feedback_tags", 'last_model_response_id="resp_dead_end"'),
            ])
            self.assertNotIn("th-dead", sq._state["active_by_thread"])
            # Corrupt active_by_thread loaded from cache must normalize without crashing lookup_with_id
            corrupt_cache = root / "corrupt_sqlite_cache.json"
            corrupt_cache.write_text(json.dumps({
                "version": module.CACHE_VERSION,
                "ingest_rev": module.SQLITE_TIMING_INGEST_REV,
                "spans": [],
                "active_by_thread": {
                    "th-bad": [
                        "not-a-dict",
                        {"send_ms": "bad"},
                        {"send_ms": 1000, "item_ids": [123, "ok_id"], "reasoning_ranges": {"r1": [1000, 1200], "bad": "x"}},
                    ],
                },
            }), encoding="utf-8")
            sq2 = module.SqliteTimingStore()
            sq2._cache_path = corrupt_cache
            sq2._load_cache()
            loaded_list = sq2._state["active_by_thread"].get("th-bad", [])
            self.assertEqual(len(loaded_list), 1)
            self.assertEqual(loaded_list[0]["item_ids"], ["ok_id"])
            sp_c, _ = sq2.lookup_with_id(thread_id="th-bad", response_id="", item_ids=["ok_id"], end_ms=2000)
            self.assertIsNotNone(sp_c)

            # 6) [BE-P2-7] Extreme dates 0001-01-01 / 9999-12-31 safely rejected instead of raising ValueError/OverflowError
            self.assertIsNone(module.parse_local_date("0001-01-01"))
            self.assertIsNone(module.parse_local_date("9999-12-31"))
            self.assertIsNotNone(module.parse_local_date("2026-12-24"))

            # 7) [BE-P3-2] Transiently unreadable plain .jsonl must NOT be cached as empty []
            h_tr = root / "codex_home_tr"
            sess_tr = h_tr / "sessions" / "2026" / "10" / "23"
            sess_tr.mkdir(parents=True, exist_ok=True)
            unreadable = sess_tr / "rollout-2026-10-23T12-00-00-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee.jsonl"
            unreadable.write_text("{}\n", encoding="utf-8")
            real_parse = module.parse_rollout_file
            old_envs = {
                k: os.environ.get(k)
                for k in ("CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")
            }
            os.environ["CODEX_HOME"] = str(h_tr)
            os.environ["CODEX_USAGE_CACHE_DIR"] = str(root / "cache_tr")
            os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(root / "settings_tr.json")
            store = module.CodexUsageStore()
            store._file_cache_path = root / "rollout_cache_tr.json"
            def fail_once(path, *, raise_on_error=False):
                if raise_on_error:
                    raise OSError("transient busy")
                return real_parse(path, raise_on_error=raise_on_error)
            module.parse_rollout_file = fail_once  # type: ignore[assignment]
            try:
                store.load({"include_archived": False, "include_zst": False, "use_logs_sqlite": False})
                self.assertEqual(len(store._file_entries), 0)
            finally:
                module.parse_rollout_file = real_parse  # type: ignore[assignment]
                for k, v in old_envs.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

            # 8) [SVC-P2-9], [SVC-P2-10], [SVC-P3-4], [BOOT-P1-3], [BOOT-P2-8], [BOOT-P3-6], [FE-P2-17], [FE-P3-8]
            r5_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import vm from "node:vm";
import { startServer } from "./service.mjs";

const srv = await startServer({ port: 0 });
try {
  // Fetch pageToken from hydrated index
  const idxRes = await fetch(srv.url);
  assert.equal(idxRes.status, 200);
  const idxHtml = await idxRes.text();
  const tokMatch = /window\.__PAGE_TOKEN__="([0-9a-f]+)"/.exec(idxHtml);
  assert.ok(tokMatch, "missing __PAGE_TOKEN__");
  const token = tokMatch[1];

  // HEAD / returns 200 when static assets present
  const headRes = await fetch(srv.url, { method: "HEAD" });
  assert.equal(headRes.status, 200);

  // [SVC-P2-9] & [SVC-P2-10] Malformed Forwarded / X-Forwarded-* MUST fail closed (403) even with valid X-Page-Token
  const malformedCases = [
    { Forwarded: 'proto=https; host="foo"bar"baz"' },
    { Forwarded: 'proto=https; host=""; host="evil.example"' },
    { Forwarded: 'proto=https; host=a.example; host=b.example' },
    { Forwarded: 'proto=https; garbage_no_eq; host=evil.example' },
    { "X-Forwarded-Proto": "javascript", "X-Forwarded-Host": "evil.example" },
    { "X-Forwarded-Proto": "https" },
  ];
  for (const extraHeaders of malformedCases) {
    const r = await fetch(`${srv.url}api/settings`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Origin: "https://evil.example",
        "X-Page-Token": token,
        ...extraHeaders,
      },
      body: JSON.stringify({ rows_per_page: 25 }),
    });
    assert.equal(r.status, 403, `Expected 403 for malformed forwarded headers ${JSON.stringify(extraHeaders)}, got ${r.status}`);
  }

  // [SVC-P3-4] >128KB hardCutoff delivers complete 413 JSON response cleanly (no premature TCP RST)
  const bigStatus = await new Promise((resolve, reject) => {
    const req = http.request(`${srv.url}api/settings`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Page-Token": token,
        Origin: srv.url.slice(0, -1),
      },
    }, (res) => {
      let data = "";
      res.on("data", (c) => { data += c; });
      res.on("end", () => resolve({ status: res.statusCode, body: data }));
    });
    req.on("error", (e) => {
      // Write-side EPIPE after server pauses is normal; wait for response or reject only if no response arrived
      if (e.code !== "EPIPE" && e.code !== "ECONNRESET") reject(e);
    });
    req.end(JSON.stringify({ pad: "A".repeat(160 * 1024) }));
  });
  assert.equal(bigStatus.status, 413, `Expected 413 for >128KB body, got ${bigStatus.status}`);
  const parsed413 = JSON.parse(bigStatus.body);
  assert.match(parsed413.error, /too large/i);

  // [v1.3.5] Stale 48-hex X-Page-Token recovery: 401 reload_required for Origin: null & valid forwardedOrigin,
  // while evil Origin and non-48-hex junk tokens remain strictly blocked (no ACAO / 403).
  const staleTok = token.startsWith("0") ? ("f" + token.slice(1)) : ("0" + token.slice(1));
  const rStaleNullGet = await fetch(`${srv.url}api/data?period=today`, {
    headers: { Origin: "null", "Sec-Fetch-Site": "cross-site", "X-Page-Token": staleTok },
  });
  assert.equal(rStaleNullGet.status, 401);
  assert.equal(rStaleNullGet.headers.get("access-control-allow-origin"), "null");
  assert.equal((await rStaleNullGet.json()).reload_required, true);

  const rStaleNullPost = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "null", "X-Page-Token": staleTok },
    body: JSON.stringify({ rows_per_page: 99 }),
  });
  assert.equal(rStaleNullPost.status, 401);
  assert.equal(rStaleNullPost.headers.get("access-control-allow-origin"), "null");
  assert.equal((await rStaleNullPost.json()).reload_required, true);

  const rStaleFwd = await fetch(`${srv.url}api/data?period=today`, {
    headers: {
      "X-Forwarded-Proto": "https",
      "X-Forwarded-Host": "magpie.local",
      Origin: "https://magpie.local",
      "Sec-Fetch-Site": "same-origin",
      "X-Page-Token": staleTok,
    },
  });
  assert.equal(rStaleFwd.status, 401);
  assert.equal(rStaleFwd.headers.get("access-control-allow-origin"), "https://magpie.local");
  assert.equal((await rStaleFwd.json()).reload_required, true);

  // Evil Origin with stale 48-hex token MUST still get 403 / no ACAO
  const rEvilStalePost = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "https://evil.example", "X-Page-Token": staleTok },
    body: JSON.stringify({ rows_per_page: 99 }),
  });
  assert.equal(rEvilStalePost.status, 403);
  assert.equal(rEvilStalePost.headers.get("access-control-allow-origin"), null);

  // Non-48-hex junk token from Origin: null MUST still get 403 / no ACAO
  const rJunkNullPost = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "null", "X-Page-Token": "not-a-valid-hex-token" },
    body: JSON.stringify({ rows_per_page: 99 }),
  });
  assert.equal(rJunkNullPost.status, 403);
  assert.equal(rJunkNullPost.headers.get("access-control-allow-origin"), null);
} finally {
  await srv.stop();
}

// [BOOT-P1-3], [BOOT-P2-8], [BOOT-P3-6] page/boot.js loopback traversal, 4x/5x encoding, and trimmed lang
const bootSrc = fs.readFileSync("./page/boot.js", "utf8");
async function runBoot(locHref, svcUrl, helloLang = "en") {
  let replaced = null;
  const docEl = { lang: "en" };
  const ctx = vm.createContext({
    URL,
    setTimeout: () => 1,
    clearTimeout: () => {},
    navigator: { language: "en-US" },
    document: { documentElement: docEl, getElementById: () => null },
    location: { href: locHref, replace: (u) => { replaced = u; }, reload: () => {} },
    window: {
      magpie: {
        ready: Promise.resolve({ lang: helloLang, theme: "light" }),
        options: { get: () => Promise.resolve({ port: 3499 }) },
        service: svcUrl,
      },
    },
  });
  vm.runInContext(bootSrc, ctx);
  await new Promise((r) => setTimeout(r, 30));
  return { replaced, docLang: docEl.lang };
}

for (const badLoop of [
  "http://127.0.0.1:8080/_magpie/service/..%2fadmin",
  "http://127.0.0.1:8080/_magpie/service/",
  "http://localhost:8080/_magpie/admin",
  "http://127.0.0.1:8080/_magpie/service/%25252520/",
  "http://127.0.0.1:8080/_magpie/service/%252525252e%252525252e/admin",
]) {
  const res = await runBoot("http://127.0.0.1:8080/_magpie/page/codex-gpt-usage/index.html", badLoop);
  assert.ok(
    res.replaced && res.replaced.startsWith("http://127.0.0.1:8080/_magpie/service/codex-gpt-usage/?"),
    `Loopback malicious service URL was not rejected: ${badLoop} -> ${res.replaced}`
  );
}
const langRes = await runBoot("http://127.0.0.1:8080/_magpie/page/codex-gpt-usage/index.html", "http://127.0.0.1:3499/", "  zh-CN  ");
assert.equal(langRes.docLang, "zh-CN");
assert.ok(langRes.replaced.includes("lang=zh"));

// [FE-P2-17] & [FE-P3-8] Frontend axis tick dedup across ~24h midnight & integerOnly speed ticks
const feSrc = fs.readFileSync("./ui/app.js", "utf8").replace(
  '  if (document.readyState === "loading") {',
  '  globalThis.__T5__ = { formatAxisTickLabels, computeNiceYAxis };\n  if (document.readyState === "loading") {'
);
const feCtx = vm.createContext({
  document: { readyState: "complete", getElementById: () => null, addEventListener: () => {} },
  window: {}, navigator: { language: "zh-CN" }, location: { search: "" }, URLSearchParams,
});
vm.runInContext(feSrc, feCtx);
const day1 = new Date(2026, 11, 23, 10, 0, 0).getTime();
const cross24 = [0, 4, 8, 12, 16, 20, 24].map((h) => day1 + h * 3600 * 1000);
const crossLbls = feCtx.__T5__.formatAxisTickLabels(cross24, 24 * 3600 * 1000);
assert.notEqual(crossLbls[0], crossLbls[crossLbls.length - 1], `~24h cross-midnight must not duplicate endpoints: ${JSON.stringify(crossLbls)}`);
assert.ok(crossLbls[0].includes("/") && crossLbls[crossLbls.length - 1].includes("/"));
const spdAxis = feCtx.__T5__.computeNiceYAxis(1.5, { integerOnly: true });
assert.ok(Number.isInteger(spdAxis.yMax) && spdAxis.yTicks >= 1 && spdAxis.yMax / spdAxis.yTicks >= 1);
const spdLabels = Array.from({ length: spdAxis.yTicks + 1 }, (_, i) => String(Math.round((spdAxis.yMax / spdAxis.yTicks) * i)));
assert.equal(new Set(spdLabels).size, spdLabels.length, `Speed integer ticks must be distinct: ${JSON.stringify(spdLabels)}`);

// [v1.3.5] Frontend stale-token auto-reload preserves tab/period/model and respects 8s _rt anti-loop guard
const reloadSrc = fs.readFileSync("./ui/app.js", "utf8").replace(
  '      try { delete window.__BOOT_MS__; } catch {}',
  '      globalThis.__RELOAD_TEST__ = { triggerStaleTokenReload, state };\n      try { delete window.__BOOT_MS__; } catch {}'
);
async function runReloadCase(searchStr) {
  let replaced = null;
  const fakeMount = { innerHTML: "", querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {} };
  const rCtx = vm.createContext({
    URL, URLSearchParams, setTimeout: () => 1, clearTimeout: () => {},
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    performance: { now: () => 1 },
    navigator: { language: "zh-CN" },
    location: { href: `http://127.0.0.1:3499/${searchStr}`, search: searchStr, replace: (u) => { replaced = u; }, reload: () => { replaced = "RELOAD"; } },
    document: {
      readyState: "complete",
      hidden: false,
      documentElement: { lang: "zh-CN", setAttribute: () => {} },
      body: { appendChild: () => {} },
      getElementById: (id) => (id === "app" ? fakeMount : null),
      addEventListener: () => {},
    },
    window: {
      __PAGE_TOKEN__: "a".repeat(48),
      __BOOT_DATA__: { period: "30d", totals: {}, models: [], requests: [], sqlite: {}, zst: {} },
      __BOOT_MS__: 5,
      addEventListener: () => {},
      scrollTo: () => {},
      devicePixelRatio: 1,
    },
  });
  rCtx.window.location = rCtx.location;
  vm.runInContext(reloadSrc, rCtx);
  const ok = rCtx.__RELOAD_TEST__.triggerStaleTokenReload();
  return { ok, replaced, tab: rCtx.__RELOAD_TEST__.state.activeTab };
}
const rFirst = await runReloadCase("?lang=zh&tab=requests&period=30d&model=gpt-6.3-astra");
assert.equal(rFirst.ok, true);
assert.equal(rFirst.tab, "requests");
assert.ok(rFirst.replaced && rFirst.replaced.includes("tab=requests") && rFirst.replaced.includes("period=30d") && rFirst.replaced.includes("_rt="));
const rLoop = await runReloadCase(`?lang=zh&period=30d&_rt=${Date.now() - 1000}`);
assert.equal(rLoop.ok, false, "Reload within 8s _rt window must be blocked by anti-loop guard");
assert.equal(rLoop.replaced, null);

// [v1.3.7] Multi-model collision-free 12-hue palette: 4 sol variants + 8 other models MUST get 12 strictly distinct colors
const palSrc = fs.readFileSync("./ui/app.js", "utf8").replace(
  '      try { delete window.__BOOT_MS__; } catch {}',
  '      globalThis.__PAL_TEST__ = { hashColor, state };\n      try { delete window.__BOOT_MS__; } catch {}'
);
const testModels = [
  "gpt-6.1-sol", "gpt-6.2-sol", "gpt-6-sol", "gpt-5.6-sol",
  "gpt-6-astra", "gpt-6.1-terra", "gpt-6.3-astra", "deepseek-flash",
  "deepseek-v4.1-flash", "gpt-6-luna", "gpt-5.6-luna", "gpt-6.2-astra",
];
for (const theme of ["light", "dark"]) {
  const fakeM = { innerHTML: "", querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {} };
  const pCtx = vm.createContext({
    URL, URLSearchParams, setTimeout: () => 1, clearTimeout: () => {},
    requestAnimationFrame: () => 1, cancelAnimationFrame: () => {},
    performance: { now: () => 1 }, navigator: { language: "zh-CN" },
    location: { href: `http://127.0.0.1:3499/?theme=${theme}`, search: `?theme=${theme}`, replace: () => {}, reload: () => {} },
    document: {
      readyState: "complete", hidden: false,
      documentElement: { lang: "zh-CN", setAttribute: () => {} },
      body: { appendChild: () => {} },
      getElementById: (id) => (id === "app" ? fakeM : null),
      addEventListener: () => {},
    },
    window: {
      __PAGE_TOKEN__: "b".repeat(48),
      __BOOT_DATA__: { period: "all", totals: {}, models: testModels.map((m) => ({ model: m })), requests: [], sqlite: {}, zst: {} },
      __BOOT_MS__: 5, addEventListener: () => {}, scrollTo: () => {}, devicePixelRatio: 1,
    },
  });
  pCtx.window.location = pCtx.location;
  vm.runInContext(palSrc, pCtx);
  const cols = testModels.map((m) => pCtx.__PAL_TEST__.hashColor(m));
  assert.equal(new Set(cols).size, 12, `Expected 12 distinct colors in ${theme} mode, got ${JSON.stringify(cols)}`);
}

console.log("R5_ALL_OK");
"""
            node_bin = shutil.which("node") or "node"
            r5_home = root / "r5_home"
            (r5_home / ".codex" / "sessions").mkdir(parents=True, exist_ok=True)
            env_r5 = dict(os.environ)
            env_r5["HOME"] = str(r5_home)
            env_r5["CODEX_HOME"] = str(r5_home / ".codex")
            env_r5["CODEX_USAGE_CACHE_DIR"] = str(root / "r5_cache")
            env_r5["CODEX_USAGE_SETTINGS_PATH"] = str(root / "r5_settings.json")
            res_r5 = subprocess.run([node_bin, "--input-type=module", "-e", r5_js], cwd=str(ROOT), env=env_r5, capture_output=True, text=True, timeout=30)
            self.assertEqual(res_r5.returncode, 0, f"R5 JS/HTTP test failed:\nSTDOUT:\n{res_r5.stdout}\nSTDERR:\n{res_r5.stderr}")
            self.assertIn("R5_ALL_OK", res_r5.stdout)

    def test_v136_perf_exactness_and_incremental_tail_parser(self) -> None:
        """Verify O(log N) two-sorted percentiles, 15m timestamp cache, and append-only incremental JSONL tail parser."""
        # 1) _percentile_two_sorted exact equivalence vs _percentile(sorted(a + b), p)
        cases = [
            ([], [500]),
            ([100, 200], []),
            ([10, 30, 50, 70, 90], [20, 40, 60, 80, 100]),
            ([100, 100, 100, 500], [100, 100, 200, 900, 900]),
            (list(range(1, 500, 3)), list(range(2, 100, 5))),
        ]
        for a, b in cases:
            merged = sorted(a + b)
            for p in (0.0, 0.25, 0.50, 0.75, 0.95, 1.0):
                got = module._percentile_two_sorted(a, b, p)
                exp = module._percentile(merged, p)
                self.assertAlmostEqual(got, exp, places=9, msg=f"Mismatch for p={p} a={a[:5]} b={b[:5]}")

        # 2) _format_local_ts_day exact match against _safe_local_dt_from_ms across boundaries
        tz_sig = module._current_tz_sig()
        for ts_ms in (1700000000_000, 1700000899_999, 1700000900_000, 1798118354_927, 1798156799_500, 1798156800_001):
            t_fast, d_fast = module._format_local_ts_day(ts_ms, tz_sig)
            dt_ref = module._safe_local_dt_from_ms(ts_ms)
            self.assertEqual(t_fast, dt_ref.isoformat(timespec="seconds"))
            self.assertEqual(d_fast, dt_ref.strftime("%Y-%m-%d"))

        # 3) _parse_rollout_file_incremental: append complete lines, mid-write partial line, and rewrite fallback
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "rollout-2026-12-24T12-00-00-11111111-2222-3333-4444-555555555555.jsonl"
            l1 = json.dumps({"timestamp": "2026-12-24T12:00:00.000Z", "type": "session_meta", "payload": {"id": "sess-inc"}})
            l2 = json.dumps({"timestamp": "2026-12-24T12:00:01.000Z", "type": "event_msg", "payload": {"type": "task_started"}})
            l3 = json.dumps({
                "timestamp": "2026-12-24T12:00:02.500Z",
                "type": "token_usage_record",
                "payload": {"response_id": "r_inc_1", "model": "gpt-6.3-astra", "usage": {"input_tokens": 1000, "cached_input_tokens": 500, "output_tokens": 50, "reasoning_output_tokens": 10}},
            })
            p.write_text(f"{l1}\n{l2}\n{l3}\n", encoding="utf-8")
            recs1, _q1, tail1 = module._parse_rollout_file_incremental(p, None)
            self.assertEqual(len(recs1), 1)
            self.assertIsNotNone(tail1)

            # Append a half-written line (no trailing '\n' yet): must keep previous record intact without corrupting cursor
            l4 = json.dumps({
                "timestamp": "2026-12-24T12:00:05.000Z",
                "type": "token_usage_record",
                "payload": {"response_id": "r_inc_2", "model": "gpt-6.3-astra", "usage": {"input_tokens": 2000, "cached_input_tokens": 1000, "output_tokens": 80, "reasoning_output_tokens": 20}},
            })
            with p.open("ab") as fh:
                fh.write(l4[:40].encode("utf-8"))
            recs_mid, _qm, tail_mid = module._parse_rollout_file_incremental(p, tail1)
            self.assertEqual(len(recs_mid), 1)
            self.assertEqual(tail_mid[1], tail1[1])

            # Finish writing the line + '\n': incremental resume picks up r_inc_2 identically to full parse
            with p.open("ab") as fh:
                fh.write((l4[40:] + "\n").encode("utf-8"))
            recs2, _q2, tail2 = module._parse_rollout_file_incremental(p, tail_mid)
            full_recs, _ = module.parse_rollout_file(p)
            self.assertEqual(recs2, full_recs)
            self.assertEqual(len(recs2), 2)

            # Overwrite with different content (same or larger size): tail64 mismatch triggers clean byte-0 fallback
            l3_alt = json.dumps({
                "timestamp": "2026-12-24T12:00:03.000Z",
                "type": "token_usage_record",
                "payload": {"response_id": "r_alt_only", "model": "gpt-6.2-sol", "usage": {"input_tokens": 3000, "cached_input_tokens": 0, "output_tokens": 90, "reasoning_output_tokens": 0}},
            })
            p.write_text(f"{l1}\n{l2}\n{l3_alt}\n" + (" " * 500) + "\n", encoding="utf-8")
            recs3, _q3, _tail3 = module._parse_rollout_file_incremental(p, tail2)
            self.assertEqual([r["response_id"] for r in recs3], ["r_alt_only"])

    def test_v1310_fork_resumed_abort_and_cross_session_dedup(self) -> None:
        """Verify forked/resumed inherited token_count skipping, mid-reasoning abort rollback, cross-session no-rid dedup, and selective PARSER_REV migration."""
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old_env, codex_home = self._env_sandbox(tmp)
            try:
                sess_dir = codex_home / "sessions" / "2026" / "12" / "24"
                sess_dir.mkdir(parents=True, exist_ok=True)
                now_ms = int(datetime.now(timezone.utc).timestamp() * 1000) - 60_000

                # 1) Blank aborted fork (forked_from_id + inherited token_count, zero assistant output) -> 0 records
                f_blank_fork = sess_dir / "rollout-2026-12-24T10-00-00-fork-blank.jsonl"
                f_blank_fork.write_text("\n".join(json.dumps(x) for x in [
                    {"timestamp": _iso_ms(now_ms), "type": "session_meta", "payload": {"id": "fork-blank", "forked_from_id": "parent-001"}},
                    {"timestamp": _iso_ms(now_ms + 100), "type": "event_msg", "payload": {"type": "task_started"}},
                    {"timestamp": _iso_ms(now_ms + 200), "type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
                    {"timestamp": _iso_ms(now_ms + 300), "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "id": "u1"}}},
                    {"timestamp": _iso_ms(now_ms + 900), "type": "event_msg", "payload": {"type": "token_count", "info": {
                        "total_token_usage": {"input_tokens": 12000000, "cached_input_tokens": 11500000, "output_tokens": 288510, "reasoning_output_tokens": 120000, "total_tokens": 12288510},
                        "last_token_usage": {"input_tokens": 232692, "cached_input_tokens": 230978, "output_tokens": 1176, "reasoning_output_tokens": 669, "total_tokens": 233868},
                    }}},
                    {"timestamp": _iso_ms(now_ms + 905), "type": "event_msg", "payload": {"type": "turn_aborted"}},
                ]) + "\n", encoding="utf-8")
                recs_bf, _ = module.parse_rollout_file(f_blank_fork)
                self.assertEqual(recs_bf, [], "Blank aborted fork must emit 0 records")

                # 2) Fork from 1-turn parent (tot == last, zero assistant activity) followed by a genuine new legacy turn -> ONLY the 1 new turn
                f_fork_cont = sess_dir / "rollout-2026-12-24T10-01-00-fork-cont.jsonl"
                f_fork_cont.write_text("\n".join(json.dumps(x) for x in [
                    {"timestamp": _iso_ms(now_ms + 1000), "type": "session_meta", "payload": {"id": "fork-cont", "forked_from_id": "parent-1turn"}},
                    {"timestamp": _iso_ms(now_ms + 1100), "type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
                    # Inherited snapshot from 1-turn parent (tot == last, no assistant activity)
                    {"timestamp": _iso_ms(now_ms + 1200), "type": "event_msg", "payload": {"type": "token_count", "info": {
                        "total_token_usage": {"input_tokens": 50000, "cached_input_tokens": 40000, "output_tokens": 500, "reasoning_output_tokens": 100, "total_tokens": 50500},
                        "last_token_usage": {"input_tokens": 50000, "cached_input_tokens": 40000, "output_tokens": 500, "reasoning_output_tokens": 100, "total_tokens": 50500},
                    }}},
                    # Real new turn in the fork
                    {"timestamp": _iso_ms(now_ms + 2000), "type": "event_msg", "payload": {"type": "task_started"}},
                    {"timestamp": _iso_ms(now_ms + 3000), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m_new"}},
                    {"timestamp": _iso_ms(now_ms + 3500), "type": "event_msg", "payload": {"type": "token_count", "info": {
                        "total_token_usage": {"input_tokens": 102000, "cached_input_tokens": 90000, "output_tokens": 1100, "reasoning_output_tokens": 300, "total_tokens": 103100},
                        "last_token_usage": {"input_tokens": 52000, "cached_input_tokens": 50000, "output_tokens": 600, "reasoning_output_tokens": 200, "total_tokens": 52600},
                    }}},
                ]) + "\n", encoding="utf-8")
                recs_fc, _ = module.parse_rollout_file(f_fork_cont)
                self.assertEqual(len(recs_fc), 1)
                self.assertEqual(recs_fc[0]["input_total"], 52000)
                self.assertEqual(recs_fc[0]["output"], 600)

                # 3) Resumed/rotated segment (no forked_from_id, tot > last) aborted mid-Reasoning -> 0 records,
                #    including incremental tail resume split between token_count and turn_aborted!
                f_resumed = sess_dir / "rollout-2026-12-24T10-02-00-orig_seg2.jsonl"
                resumed_part1 = [
                    {"timestamp": _iso_ms(now_ms + 4000), "type": "session_meta", "payload": {"id": "orig-sess"}},
                    {"timestamp": _iso_ms(now_ms + 4100), "type": "turn_context", "payload": {"model": "gpt-6-sol"}},
                    {"timestamp": _iso_ms(now_ms + 4200), "type": "event_msg", "payload": {"type": "task_started"}},
                    {"timestamp": _iso_ms(now_ms + 5000), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": now_ms + 4500, "completed_at_ms": now_ms + 5000, "item": {"type": "Reasoning", "id": "rs_mid"}}},
                    {"timestamp": _iso_ms(now_ms + 5100), "type": "response_item", "payload": {"type": "reasoning", "id": "rs_mid"}},
                    {"timestamp": _iso_ms(now_ms + 5200), "type": "event_msg", "payload": {"type": "token_count", "info": {
                        "total_token_usage": {"input_tokens": 3500000, "cached_input_tokens": 3400000, "output_tokens": 88088, "reasoning_output_tokens": 40000, "total_tokens": 3588088},
                        "last_token_usage": {"input_tokens": 147259, "cached_input_tokens": 141568, "output_tokens": 1861, "reasoning_output_tokens": 1287, "total_tokens": 149120},
                    }}},
                    # Codex sometimes injects a role=user interruption message 3ms before turn_aborted
                    {"timestamp": _iso_ms(now_ms + 5203), "type": "response_item", "payload": {"type": "message", "role": "user"}},
                ]
                resumed_part2 = [
                    {"timestamp": _iso_ms(now_ms + 5206), "type": "event_msg", "payload": {"type": "turn_aborted"}},
                ]
                f_resumed.write_text("\n".join(json.dumps(x) for x in resumed_part1) + "\n", encoding="utf-8")
                recs_r1, _, tail_r1 = module._parse_rollout_file_incremental(f_resumed, None)
                self.assertEqual(len(recs_r1), 1, "Before turn_aborted arrives, reasoning-only turn is tentatively preserved")
                with f_resumed.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(resumed_part2[0]) + "\n")
                recs_r2, _, _ = module._parse_rollout_file_incremental(f_resumed, tail_r1)
                self.assertEqual(recs_r2, [], "turn_aborted within 5s must roll back inherited mid-reasoning snapshot")
                recs_r_full, _ = module.parse_rollout_file(f_resumed)
                self.assertEqual(recs_r_full, [])

                # 4) Genuine first legacy turn in a forked session (assistant message before token_count) MUST be kept!
                f_fork_real = sess_dir / "rollout-2026-12-24T10-03-00-fork-real.jsonl"
                f_fork_real.write_text("\n".join(json.dumps(x) for x in [
                    {"timestamp": _iso_ms(now_ms + 6000), "type": "session_meta", "payload": {"id": "fork-real", "forked_from_id": "parent-002"}},
                    {"timestamp": _iso_ms(now_ms + 6100), "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}},
                    {"timestamp": _iso_ms(now_ms + 6200), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m_real"}},
                    {"timestamp": _iso_ms(now_ms + 6500), "type": "event_msg", "payload": {"type": "token_count", "info": {
                        "total_token_usage": {"input_tokens": 500000, "cached_input_tokens": 450000, "output_tokens": 2000, "reasoning_output_tokens": 500, "total_tokens": 502000},
                        "last_token_usage": {"input_tokens": 60000, "cached_input_tokens": 55000, "output_tokens": 400, "reasoning_output_tokens": 100, "total_tokens": 60400},
                    }}},
                ]) + "\n", encoding="utf-8")
                recs_fr, _ = module.parse_rollout_file(f_fork_real)
                self.assertEqual(len(recs_fr), 1)
                self.assertEqual(recs_fr[0]["input_total"], 60000)

                # 5) Cross-session deduplication for copied legacy token_count records (different session_ids, empty response_id)
                f_copy = sess_dir / "rollout-2026-12-24T10-03-01-fork-real-copy.jsonl"
                f_copy.write_text("\n".join(json.dumps(x) for x in [
                    {"timestamp": _iso_ms(now_ms + 6000), "type": "session_meta", "payload": {"id": "fork-real-different-sid"}},
                    {"timestamp": _iso_ms(now_ms + 6100), "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}},
                    {"timestamp": _iso_ms(now_ms + 6200), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m_real"}},
                    {"timestamp": _iso_ms(now_ms + 6500), "type": "event_msg", "payload": {"type": "token_count", "info": {
                        "total_token_usage": {"input_tokens": 60000, "cached_input_tokens": 55000, "output_tokens": 400, "reasoning_output_tokens": 100, "total_tokens": 60400},
                        "last_token_usage": {"input_tokens": 60000, "cached_input_tokens": 55000, "output_tokens": 400, "reasoning_output_tokens": 100, "total_tokens": 60400},
                    }}},
                ]) + "\n", encoding="utf-8")

                # 6) Selective PARSER_REV migration: pre-v1.3.10 cache holding a stale blank-fork entry MUST re-parse it
                #    while preserving modern response_id entries untouched
                cache_dir = tmp / "cache"
                cache_dir.mkdir(parents=True, exist_ok=True)
                st_bf = f_blank_fork.stat()
                stale_rec = module._make_raw_record(
                    thread_id="fork-blank", step=1, ts_ms=now_ms + 900, response_id="",
                    model="gpt-6.2-sol", effort="", service_tier="", originator="Codex",
                    inp=232692, cr=230978, cw=0, out_t=1176, reas_t=669,
                    prev_boundary_ms=None, prev_boundary_kind="", first_item_ms=None, first_item_type="",
                    first_msg_ms=None, reasoning_ms=0, last_item_done_ms=None,
                    has_tool_call=False, has_message=False, item_ids=[],
                )
                (cache_dir / f"rollout-cache-v{module.CACHE_VERSION}.json").write_text(json.dumps({
                    "version": module.CACHE_VERSION,
                    "files": {
                        "sessions/2026/12/24/rollout-2026-12-24T10-00-00-fork-blank.jsonl": {
                            "sig": f"{st_bf.st_size}:{st_bf.st_mtime_ns}",
                            "records": [stale_rec],
                            "quotas": {},
                        },
                    },
                }), encoding="utf-8")

                store = module.CodexUsageStore()
                rep = store.query_report(period="all", limit=50)
                # Expected unique records: 1 from fork-cont (52000) + 1 deduped from fork-real / fork-real-copy (60000) = 2!
                self.assertEqual(rep["totals"]["requests"], 2)
                inputs = sorted(r["input_total"] for r in rep["requests"])
                self.assertEqual(inputs, [52000, 60000])
                # Persisted cache should now carry parser_rev == PARSER_REV
                store.stop()
                saved_cache = json.loads((cache_dir / f"rollout-cache-v{module.CACHE_VERSION}.json").read_text(encoding="utf-8"))
                self.assertEqual(saved_cache.get("parser_rev"), module.PARSER_REV)
            finally:
                self._restore_env(old_env)
        # Verify bucket-aware idleThresholdMs in ui/app.js (v1.3.11) and 24-week heatmap (v1.7.9)
        app_src = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn("dec.bucketed", app_src)
        self.assertIn("(rawSpanMs / 1200) * 3.0", app_src)
        self.assertIn("近 24 周活跃", app_src)
        self.assertIn("24W Activity", app_src)
        now_dt = datetime.now().astimezone()
        hm_direct = module._build_heatmap([], now_dt)
        hm_merged = module._build_heatmap_merged({}, [], now_dt)
        self.assertEqual(hm_direct["weeks"], 24)
        self.assertEqual(len(hm_direct["days"]), 168)
        self.assertEqual(hm_merged["weeks"], 24)
        self.assertEqual(len(hm_merged["days"]), 168)

        # Verify v1.3.13 fused _aggregate_and_bucket_series exact equivalence vs _aggregate_records + _build_series
        base_ms = 1798000000_000
        synth = []
        for i in range(4200):
            m = "gpt-6.3-astra" if i % 3 else "gpt-6.2-sol"
            inp = 10000 + (i % 17) * 50
            cr = 9000
            out = 80 + (i % 9) * 15
            synth.append({
                "session_id": f"s-{i // 50}",
                "step": i + 1,
                "response_id": f"r-{i}",
                "ts": round((base_ms + i * 20_000) / 1000.0, 3),
                "ts_ms": base_ms + i * 20_000,
                "time": "2026-12-24T12:00:00+08:00",
                "day": "2026-12-24",
                "model": m,
                "raw_model": m,
                "effort": "high",
                "service_tier": "default",
                "originator": "Codex",
                "input_total": inp,
                "input_uncached": inp - cr,
                "cache_read": cr,
                "cache_write": 0,
                "output": out,
                "reasoning_tokens": 20,
                "answer_tokens": out - 20,
                "tokens": inp + out,
                "cache_hit": round(cr / inp, 4),
                "cost": 0.012 if m == "gpt-6.3-astra" else 0.006,
                "ttft_ms": 1500 + (i % 11) * 50,
                "tt_answer_ms": 2800,
                "thinking_ms": 1100,
                "duration_ms": 4200,
                "decode_ms": 2000,
                "speed": round(out / 2.0, 1),
                "speed_kind": "decode",
                "timing_source": "rollout",
                "first_item_type": "reasoning",
                "call_kind": "message",
            })
        t_ref, m_ref = module._aggregate_records(synth)
        s_ref = module._build_series(synth, [x["model"] for x in m_ref])
        t_fused, m_fused, s_fused = module._aggregate_and_bucket_series(synth)
        self.assertEqual(t_fused, t_ref)
        self.assertEqual(m_fused, m_ref)
        self.assertEqual(s_fused, s_ref)

    def test_v140_multi_source_extra_codex_homes_cold_jsonl_shards_and_filter(self) -> None:
        """Verify multi-directory .codex ingestion, cold .jsonl monthly sharding, dedup, source filter, and zero writes."""
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            old_env, codex_home = self._env_sandbox(tmp)
            try:
                extra_home = tmp / "mini_machine" / ".codex"
                extra_sess = extra_home / "sessions" / "2026" / "07" / "15"
                extra_sess.mkdir(parents=True)

                # 1) Path validation & sanitization security checks
                san = module.sanitize_settings({
                    "extra_codex_homes": [
                        {"path": "/", "label": "Root"},
                        {"path": "relative/path", "label": "Rel"},
                        {"path": "/tmp/bad\x00path", "label": "Null"},
                        {"path": str(extra_home), "label": "Mac Mini", "enabled": True},
                        {"path": str(extra_home) + "/", "label": "Dup", "enabled": True},
                    ]
                })
                self.assertEqual(len(san["extra_codex_homes"]), 1)
                self.assertEqual(san["extra_codex_homes"][0]["label"], "Mac Mini")
                self.assertTrue(san["extra_codex_homes"][0]["enabled"])
                self.assertEqual(module._default_source_label(str(extra_home)), "mini_machine")

                # 2) Pricing check for legacy Codex models
                self.assertIsNotNone(module.estimate_cost("gpt-5-codex", 100000, 80000, 0, 500))
                self.assertIsNotNone(module.estimate_cost("gpt-5.2-codex", 100000, 80000, 0, 500))

                # 3) Write 2 primary records (1 unique + 1 shared response_id)
                now_ms = int(time.time() * 1000) - 30_000
                p_file = codex_home / "sessions" / "2026" / "12" / "24" / "rollout-2026-12-24T12-00-00-primary-1.jsonl"
                p_file.write_text("\n".join(json.dumps(x) for x in [
                    {"timestamp": _iso_ms(now_ms), "type": "session_meta", "payload": {"id": "p-sess-1"}},
                    {"timestamp": _iso_ms(now_ms + 100), "type": "token_usage_record", "payload": {
                        "thread_id": "p-sess-1", "model": "gpt-6.3-astra", "response_id": "resp_primary_only",
                        "usage": {"input_tokens": 50000, "cached_input_tokens": 45000, "output_tokens": 200, "reasoning_output_tokens": 50},
                    }},
                    {"timestamp": _iso_ms(now_ms + 200), "type": "token_usage_record", "payload": {
                        "thread_id": "p-sess-1", "model": "gpt-6.2-sol", "response_id": "resp_shared_dup",
                        "usage": {"input_tokens": 40000, "cached_input_tokens": 35000, "output_tokens": 150, "reasoning_output_tokens": 30},
                    }},
                ]) + "\n", encoding="utf-8")

                # 4) Write 35 backdated cold .jsonl files (> COLD_JSONL_THRESHOLD=32) + 1 overlapping dup in extra_home
                old_sec = int(time.time()) - 40 * 86400
                old_ms = old_sec * 1000
                for idx in range(35):
                    ef = extra_sess / f"rollout-2026-07-15T10-00-{idx:02d}-mini-{idx}.jsonl"
                    lines = [
                        {"timestamp": _iso_ms(old_ms + idx * 5000), "type": "session_meta", "payload": {"id": f"m-sess-{idx}"}},
                        {"timestamp": _iso_ms(old_ms + idx * 5000 + 100), "type": "token_usage_record", "payload": {
                            "thread_id": f"m-sess-{idx}", "model": "gpt-5.2-codex", "response_id": f"resp_mini_{idx}",
                            "usage": {"input_tokens": 30000, "cached_input_tokens": 25000, "output_tokens": 100, "reasoning_output_tokens": 20},
                        }},
                    ]
                    if idx == 0:
                        # Duplicate of resp_shared_dup -> must be deduplicated with primary winning!
                        lines.append({"timestamp": _iso_ms(now_ms + 200), "type": "token_usage_record", "payload": {
                            "thread_id": "m-sess-0", "model": "gpt-6.2-sol", "response_id": "resp_shared_dup",
                            "usage": {"input_tokens": 40000, "cached_input_tokens": 35000, "output_tokens": 150, "reasoning_output_tokens": 30},
                        }})
                    ef.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
                    os.utime(ef, (old_sec, old_sec))

                extra_snapshot_before = sorted(p.relative_to(extra_home).as_posix() for p in extra_home.rglob("*"))

                # Save extra directory into settings (also test cold .jsonl indexing works with include_zst=False!)
                module.save_ui_settings({
                    "include_zst": False,
                    "extra_codex_homes": [{"path": str(extra_home), "label": "Mac Mini", "enabled": True}],
                })

                store = module.CodexUsageStore(allow_bg_zst=False)
                # Index cold .jsonl synchronously (simulating background indexer)
                st_idx = store.index_zst_now(include_archived=False)
                self.assertEqual(st_idx["indexed_files"], 35)
                self.assertEqual(st_idx["pending_files"], 0)

                # Verify shard file uses half-month jsonl- prefix & NEVER leaks OS paths or usernames
                shard_dir = tmp / "cache" / f"zst-cache-v{module.CACHE_VERSION}"
                shard_names = sorted(p.name for p in shard_dir.glob("*.json.gz"))
                self.assertEqual(shard_names, ["jsonl-2026-07a.json.gz"])
                shard_raw = gzip.decompress((shard_dir / "jsonl-2026-07a.json.gz").read_bytes()).decode("utf-8")
                self.assertNotIn("mini_machine", shard_raw)
                self.assertIn("src/src_", shard_raw)

                # Combined report: 2 primary + 35 extra (shared dup counted once under primary) = 37
                rep_all = store.query_report(period="all", limit=100)
                self.assertEqual(rep_all["totals"]["requests"], 37)
                self.assertEqual(len(rep_all["sources"]), 2)
                extra_src = next(s for s in rep_all["sources"] if not s["is_primary"])
                self.assertEqual(extra_src["label"], "Mac Mini")
                self.assertEqual(extra_src["requests"], 35)
                self.assertEqual(extra_src["files"], 35)

                # Filter by primary source only
                rep_pri = store.query_report(period="all", source="primary", limit=100)
                self.assertEqual(rep_pri["totals"]["requests"], 2)
                self.assertEqual(rep_pri["source_filter"], "primary")
                self.assertTrue(all(r["source_id"] == "primary" for r in rep_pri["requests"]))

                # Filter by extra source only
                rep_ext = store.query_report(period="all", source=extra_src["id"], limit=100)
                self.assertEqual(rep_ext["totals"]["requests"], 35)
                self.assertEqual(rep_ext["source_filter"], extra_src["id"])
                self.assertTrue(all(r["source_id"] == extra_src["id"] for r in rep_ext["requests"]))

                # Search by source label ("Mac Mini")
                rep_q = store.query_report(period="all", q="Mac Mini", limit=100)
                self.assertEqual(rep_q["requests_matched"], 35)

                # Disabling extra source removes its records immediately while preserving shards on disk
                module.save_ui_settings({
                    "extra_codex_homes": [{"path": str(extra_home), "label": "Mac Mini", "enabled": False}],
                })
                store.invalidate_sources_cache()
                rep_off = store.query_report(period="all", limit=100)
                self.assertEqual(rep_off["totals"]["requests"], 2)
                self.assertTrue((shard_dir / "jsonl-2026-07a.json.gz").is_file())

                # Re-enabling restores all 37 instantly from warm shard cache without re-indexing
                module.save_ui_settings({
                    "extra_codex_homes": [{"path": str(extra_home), "label": "Mac Mini", "enabled": True}],
                })
                store.invalidate_sources_cache()
                rep_on = store.query_report(period="all", limit=100)
                self.assertEqual(rep_on["totals"]["requests"], 37)

                # Strict zero-write guarantee on extra_home
                extra_snapshot_after = sorted(p.relative_to(extra_home).as_posix() for p in extra_home.rglob("*"))
                self.assertEqual(extra_snapshot_before, extra_snapshot_after)
                store.stop()
            finally:
                self._restore_env(old_env)

    def test_v141_lazy_display_and_fused_hist_indices_exact_parity(self) -> None:
        """Verify Wave-2 lazy display hydration and single-pass fused multi-source index builder match reference exactly."""
        tz_sig = module._current_tz_sig()
        base_ms = 1_785_000_000_000
        # 23-tuples covering decode, e2e, e2e_lower_bound, priority tier, unpriced model, and zero-input edge cases
        raw_rows = [
            # decode speed (ttft=500ms, dur=2500ms, dec=2000ms, out=100)
            ("s1", 1, base_ms, "r1", "gpt-6.3-astra", "gpt-6.3-astra", "high", "priority", "Codex", 20000, 15000, 0, 100, 30, base_ms - 2500, "prev_turn", base_ms - 2000, "reasoning", base_ms - 1500, 400, base_ms, 2, []),
            # e2e speed (decode_ms < 400 -> e2e)
            ("s1", 2, base_ms + 5000, "r2", "gpt-6.2-sol", "gpt-6.2-sol", "", "", "Codex", 10000, 8000, 0, 20, 0, base_ms + 4000, "user_message", base_ms + 4700, "message", base_ms + 4700, 0, base_ms + 5000, 3, []),
            # e2e_lower_bound (no first_item_ms, dur=2000ms, out=60)
            ("s2", 1, base_ms + 90_000, "r3", "gpt-5.2-codex", "gpt-5.2-codex", "medium", "", "Codex", 5000, 0, 0, 60, 10, base_ms + 88_000, "user_message", None, "", None, 0, base_ms + 90_000, 1, []),
            # unpriced model & zero input
            ("s2", 2, base_ms + 900_000, "r4", "unknown-custom-x", "unknown-custom-x", "", "", "Codex", 0, 0, 0, 0, 0, None, "", None, "", None, 0, None, 0, []),
        ]
        validated = module._validate_packed_rows(raw_rows)
        self.assertIsNotNone(validated)
        assert validated is not None

        eager_p = module._enrich_packed_hist_rows(validated[:2], tz_sig, source_id="primary", lazy_display=False)
        lazy_p = module._enrich_packed_hist_rows(validated[:2], tz_sig, source_id="primary", lazy_display=True)
        eager_m = module._enrich_packed_hist_rows(validated[2:], tz_sig, source_id="src_mini", lazy_display=False)
        lazy_m = module._enrich_packed_hist_rows(validated[2:], tz_sig, source_id="src_mini", lazy_display=True)

        # Verify lazy hydration produces bit-for-bit identical records to eager enrichment
        for e_rec, l_rec in zip(eager_p + eager_m, lazy_p + lazy_m):
            hydrated = module._materialize_display_record(dict(l_rec), tz_sig)
            self.assertEqual(hydrated, e_rec)

        # Verify _build_hist_indices_fused matches reference _build_agg_state + _build_day_counts + _fold_series_buckets
        combined = sorted(lazy_p + lazy_m, key=module._SORT_TS_STEP)
        warm_slot = 60_000
        now_ms = base_ms + 1_000_000
        src_spans = {
            "primary": (base_ms, base_ms + 5000),
            "src_mini": (base_ms + 90_000, base_ms + 900_000),
        }
        ts_list, agg_fused, day_fused, ser_fused, src_cnts, by_src = module._build_hist_indices_fused(
            combined, warm_slot, now_ms, build_by_source=True, src_span_hints=src_spans
        )
        self.assertEqual(ts_list, [r["ts_ms"] for r in combined])
        self.assertEqual(src_cnts, {"primary": 2, "src_mini": 2})

        ref_tot, ref_models = module._aggregate_records(combined)
        assert agg_fused is not None
        fus_tot, fus_models = module._merge_finalize_agg(agg_fused, ({}, [], 0))
        self.assertEqual(fus_tot, ref_tot)
        self.assertEqual(fus_models, ref_models)
        self.assertEqual(day_fused, module._build_day_counts(combined))

        ref_ser_b: dict[tuple[int, str], list[object]] = {}
        module._fold_series_buckets(combined, warm_slot, ref_ser_b)
        self.assertEqual(ser_fused, ref_ser_b)

        # Per-source parity check
        for sid, expected_recs in (("primary", lazy_p), ("src_mini", lazy_m)):
            ent = by_src[sid]
            self.assertEqual(ent["ts"], [r["ts_ms"] for r in expected_recs])
            self.assertEqual(ent["by_day"], module._build_day_counts(expected_recs))
            s_tot, s_models = module._merge_finalize_agg(ent["agg"], ({}, [], 0))
            r_tot, r_models = module._aggregate_records(expected_recs)
            self.assertEqual(s_tot, r_tot)
            self.assertEqual(s_models, r_models)

    def test_v142_draw_chart_e2e_vm_smoke_all_modes(self) -> None:
        """Regression for v1.4.2: execute real drawChart() end-to-end in Node vm across bucketed/selectedModel/modes."""
        draw_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const src = fs.readFileSync("./ui/app.js", "utf8");
const hook = '      globalThis.__DRAW_TEST__ = { state, drawChart };\n';
assert.ok(src.includes('    function drawChart() {'), "drawChart marker missing");
const instrumented = src.replace(
  '    function drawChart() {',
  hook + '    function drawChart() {'
);

let canvasDrawOps = 0;
function makeCanvasCtx() {
  const grad = { addColorStop() {} };
  return {
    setTransform() {}, clearRect() {}, save() {}, restore() {},
    beginPath() {}, closePath() {}, clip() {}, rect() {},
    moveTo() { canvasDrawOps++; }, lineTo() { canvasDrawOps++; },
    bezierCurveTo() { canvasDrawOps++; }, arc() { canvasDrawOps++; },
    fill() { canvasDrawOps++; }, stroke() { canvasDrawOps++; },
    fillRect() { canvasDrawOps++; }, strokeRect() { canvasDrawOps++; },
    setLineDash() {}, fillText() { canvasDrawOps++; },
    measureText(s) { return { width: String(s || "").length * 6 }; },
    createLinearGradient() { return grad; },
    font: "", fillStyle: "", strokeStyle: "", lineWidth: 1,
    textAlign: "left", textBaseline: "top", lineJoin: "round", lineCap: "round",
  };
}
function makeEl(tag = "div") {
  const el = {
    tagName: tag.toUpperCase(),
    id: "", className: "", style: {}, innerHTML: "", textContent: "",
    width: 0, height: 0, dataset: {}, children: [],
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    setAttribute() {}, getAttribute() { return null; }, removeAttribute() {},
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {}, removeEventListener() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 720, height: 320 }; },
    getContext() { return makeCanvasCtx(); },
    querySelector(sel) {
      if (sel === "#chart-stage") return stageEl;
      if (sel === "#chart-meta-pill") return pillEl;
      if (sel === "#c-base") return baseCanvasEl;
      if (sel === "#c-over") return overCanvasEl;
      if (sel === "canvas") return baseCanvasEl;
      return null;
    },
    querySelectorAll() { return []; },
    contains() { return false; },
  };
  return el;
}
const baseCanvasEl = makeEl("canvas");
const overCanvasEl = makeEl("canvas");
const stageEl = makeEl("div");
const pillEl = makeEl("span");
const mountEl = makeEl("div");
mountEl.id = "app";

const doc = {
  readyState: "complete",
  hidden: false,
  title: "",
  activeElement: null,
  documentElement: {
    dataset: {},
    setAttribute() {},
    removeAttribute() {},
    style: {},
  },
  body: makeEl("body"),
  getElementById(id) { return id === "app" ? mountEl : null; },
  createElement(tag) { return makeEl(tag); },
  addEventListener() {},
  removeEventListener() {},
  getSelection() { return null; },
};

const win = {
  devicePixelRatio: 2,
  scrollY: 0,
  scrollTo() {},
  addEventListener() {},
  removeEventListener() {},
  getComputedStyle() { return { getPropertyValue() { return ""; } }; },
  matchMedia() { return { matches: false, addEventListener() {}, removeEventListener() {} }; },
  history: { replaceState() {} },
};

const ctx = vm.createContext({
  document: doc,
  window: win,
  getComputedStyle: win.getComputedStyle,
  navigator: { language: "zh-CN" },
  location: { search: "", href: "http://127.0.0.1:3499/", pathname: "/" },
  URL,
  URLSearchParams,
  Float64Array,
  Int32Array,
  Uint32Array,
  Map,
  Set,
  Math,
  Date,
  Number,
  String,
  Array,
  Object,
  JSON,
  Promise,
  setTimeout: () => 1,
  clearTimeout() {},
  requestAnimationFrame: () => 1,
  cancelAnimationFrame() {},
  performance: { now: () => 0 },
  fetch: () => new Promise(() => {}),
  ResizeObserver: class { observe() {} disconnect() {} },
});

vm.runInContext(instrumented, ctx);
const { state, drawChart } = ctx.__DRAW_TEST__;
assert.ok(typeof drawChart === "function", "drawChart not exposed");

state.data = {
  period: "all",
  totals: { requests: 6737, tokens: 736321025, cost: 332.85, avg_ttft_ms: 1200, avg_speed: 48 },
  models: [
    { model: "gpt-5-codex", requests: 6737, tokens: 736321025, cost: 332.85, avg_ttft_ms: 1200, avg_speed: 48 },
    { model: "gpt-6.3-astra", requests: 120, tokens: 9000000, cost: 12.5, avg_ttft_ms: 900, avg_speed: 55 },
  ],
  series: {
    mode: "per_request",
    bucketed: true,
    raw_count: 6857,
    models: ["gpt-5-codex", "gpt-6.3-astra"],
    t0: 1777800000000,
    count: 4,
    dt: [0, 3600000, 86400000, 14400000],
    m: [0, 1, 0, 1],
    tok: [705834054, 4500000, 30486971, 4500000],
    cost: [32240290, 625000, 1044677, 625000],
    tf: [1200, 900, 1100, 850],
    ta: [1800, 1200, 1600, 1100],
    th: [500, 300, 400, 250],
    dur: [6000, 4000, 5200, 3800],
    sp: [48, 55, 51, 56],
    ch: [9500, 9800, 9400, 9900],
    rc: [6097, 60, 640, 60],
  },
};

const combos = [
  { metric: "cost", additiveMode: "cumulative", xScale: "active", chartType: "area", selectedModel: "gpt-5-codex" },
  { metric: "cost", additiveMode: "per_call", xScale: "time", chartType: "bar", selectedModel: null },
  { metric: "tokens", additiveMode: "cumulative", xScale: "active", chartType: "area", selectedModel: null },
  { metric: "ttft", ttftMode: "dual", xScale: "active", chartType: "area", selectedModel: "gpt-5-codex" },
  { metric: "speed", xScale: "active", chartType: "area", selectedModel: null },
  { metric: "cache_hit", xScale: "time", chartType: "area", selectedModel: null },
  { metric: "requests", xScale: "active", chartType: "bar", selectedModel: null },
];
for (const c of combos) {
  canvasDrawOps = 0;
  stageEl.children = [];
  pillEl.innerHTML = "";
  Object.assign(state, c);
  drawChart();
  assert.ok(canvasDrawOps > 10, `Expected canvas drawing ops for ${JSON.stringify(c)}, got ${canvasDrawOps}`);
  assert.ok(pillEl.innerHTML.includes("个样本"), `Expected updated sample pill for ${JSON.stringify(c)}, got ${pillEl.innerHTML}`);
}
console.log("DRAW_CHART_E2E_OK");
"""
        res = subprocess.run(
            ["node", "--input-type=module", "-e", draw_js],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0, f"drawChart VM test failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        self.assertIn("DRAW_CHART_E2E_OK", res.stdout)

    def test_v150_hist_column_store_lazy_summary_eviction_and_idle_sleep(self) -> None:
        """Verify v1.5.0 columnar historical storage, lazy 7d summary, shard row eviction/save safety, and idle worker sleep."""
        zstd_bin = shutil.which("zstd") or (
            "/opt/homebrew/bin/zstd" if Path("/opt/homebrew/bin/zstd").is_file() else None
        )
        if not zstd_bin:
            self.skipTest("zstd binary unavailable for test fixture generation")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codex_home = root / "primary_codex"
            extra_home = root / "extra_mini_codex"
            cache_dir = root / "cache"
            settings_path = root / "cfg" / "settings.json"

            now_dt = datetime.now(timezone.utc)
            hist_dt = now_dt - timedelta(days=25)
            hist_iso_dir = hist_dt.strftime("%Y/%m/%d")
            recent_dt = now_dt - timedelta(hours=2)
            recent_iso_dir = recent_dt.strftime("%Y/%m/%d")

            def _make_session_lines(sess_id: str, base_dt: datetime, count: int, model: str, rid_prefix: str) -> str:
                rows = [
                    json.dumps({
                        "timestamp": base_dt.isoformat().replace("+00:00", "Z"),
                        "type": "session_meta",
                        "payload": {"id": sess_id},
                    })
                ]
                for i in range(count):
                    t_item = (base_dt + timedelta(seconds=i * 15 + 1)).isoformat().replace("+00:00", "Z")
                    t_use = (base_dt + timedelta(seconds=i * 15 + 2)).isoformat().replace("+00:00", "Z")
                    rows.append(json.dumps({
                        "timestamp": t_item,
                        "type": "response_item",
                        "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "ok"}]},
                    }))
                    rows.append(json.dumps({
                        "timestamp": t_use,
                        "type": "token_usage_record",
                        "payload": {
                            "response_id": f"{rid_prefix}_{i}" if rid_prefix else "",
                            "model": model,
                            "usage": {
                                "input_tokens": 2000 + i * 10,
                                "cached_input_tokens": 1500,
                                "output_tokens": 120 + i,
                                "reasoning_output_tokens": 30,
                            },
                        },
                    }))
                return "\n".join(rows) + "\n"

            def _write_zst(path: Path, text: str) -> None:
                path.parent.mkdir(parents=True, exist_ok=True)
                raw = path.with_suffix("")
                raw.write_text(text, encoding="utf-8")
                subprocess.run([zstd_bin, "-q", "-f", "--rm", str(raw)], check=True)

            # 1) Primary historical .zst (2 files in same historical month to also test eviction + sibling dirty save)
            p_hist1 = codex_home / "sessions" / hist_iso_dir / "rollout-hist-a.jsonl.zst"
            p_hist2 = codex_home / "sessions" / hist_iso_dir / "rollout-hist-b.jsonl.zst"
            _write_zst(p_hist1, _make_session_lines("sess-hist-a", hist_dt, 6, "gpt-6.3-astra", "rid_a"))
            _write_zst(p_hist2, _make_session_lines("sess-hist-b", hist_dt + timedelta(minutes=10), 4, "gpt-6.2-sol", "rid_b"))

            # 2) Extra source historical .zst with 2 overlapping response_ids (must dedup cleanly against primary!) + 5 unique
            e_hist1 = extra_home / "sessions" / hist_iso_dir / "rollout-extra-a.jsonl.zst"
            _write_zst(e_hist1, _make_session_lines("sess-hist-a", hist_dt, 2, "gpt-6.3-astra", "rid_a"))
            e_hist2 = extra_home / "sessions" / hist_iso_dir / "rollout-extra-b.jsonl.zst"
            _write_zst(e_hist2, _make_session_lines("sess-extra-u", hist_dt + timedelta(minutes=25), 5, "gpt-6.1-sol", "rid_extra"))

            # 3) Primary recent plain .jsonl (2h ago)
            p_recent = codex_home / "sessions" / recent_iso_dir / "rollout-recent-1.jsonl"
            p_recent.parent.mkdir(parents=True, exist_ok=True)
            p_recent.write_text(_make_session_lines("sess-recent-1", recent_dt, 3, "gpt-6.3-astra", "rid_rec"), encoding="utf-8")

            old_env = {
                k: os.environ.get(k)
                for k in ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")
            }
            try:
                os.environ["HOME"] = str(root / "fake_home")
                os.environ["CODEX_HOME"] = str(codex_home)
                os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
                os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)

                module.save_ui_settings({
                    "include_zst": True,
                    "extra_codex_homes": [{"path": str(extra_home), "label": "MiniBox", "enabled": True}],
                })

                # Index synchronously so shards + manifest.json are written
                store1 = module.CodexUsageStore(allow_bg_zst=False)
                st = store1.index_zst_now(include_archived=False, budget_sec=15.0)
                self.assertEqual(st["indexed_files"], 4)
                self.assertEqual(st["pending_files"], 0)

                # Query "all" to build HistColumnStore and persist hist-summary-v3.json
                rep_all_1 = store1.query_report(period="all", limit=50)
                self.assertIsNotNone(store1._hist_col)
                # 6 + 4 primary hist + 5 unique extra hist (2 dupes dropped) + 3 recent = 18 total
                self.assertEqual(rep_all_1["totals"]["requests"], 18)
                self.assertEqual(rep_all_1["requests_total"], 18)
                self.assertEqual(len(rep_all_1["requests"]), 18)

                # Privacy check on manifest.json and hist-summary-v3.json: zero OS paths
                shard_dir = cache_dir / f"zst-cache-v{module.CACHE_VERSION}"
                manifest_path = shard_dir / "manifest.json"
                summary_path = shard_dir / f"hist-summary-v{module.CACHE_VERSION}.json"
                self.assertTrue(manifest_path.is_file())
                self.assertTrue(summary_path.is_file())
                for fpath in (manifest_path, summary_path):
                    txt = fpath.read_text(encoding="utf-8")
                    self.assertNotIn(str(codex_home), txt)
                    self.assertNotIn(str(extra_home), txt)
                    self.assertNotIn("primary_codex", txt)
                    self.assertNotIn("extra_mini_codex", txt)

                # Fresh store querying default 7d MUST take lazy summary fast path (_hist_col remains None!)
                store2 = module.CodexUsageStore(allow_bg_zst=False)
                rep_7d = store2.query_report(period="7d", limit=50)
                self.assertIsNone(store2._hist_col, "7d lazy fast path must not load historical column store into RAM")
                self.assertEqual(rep_7d["totals"]["requests"], 3)
                self.assertEqual(rep_7d["heatmap"], rep_all_1["heatmap"])
                self.assertEqual(sum(d["requests"] for d in rep_7d["heatmap"]["days"]), 18)
                # Verify per-source all-time counts match full store without loading historical shards
                src_counts_7d = {s["id"]: s["requests_all"] for s in rep_7d["sources"]}
                src_counts_all = {s["id"]: s["requests_all"] for s in rep_all_1["sources"]}
                self.assertEqual(src_counts_7d, src_counts_all)
                self.assertEqual(sum(src_counts_7d.values()), 18)

                # Now click "all" on store2: builds HistColumnStore on demand and evicts historical raw rows from ZstRolloutCache
                rep_all_2 = store2.query_report(period="all", limit=50)
                self.assertIsNotNone(store2._hist_col)
                self.assertEqual(rep_all_2["totals"], rep_all_1["totals"])
                self.assertEqual(rep_all_2["models"], rep_all_1["models"])
                self.assertEqual(rep_all_2["series"], rep_all_1["series"])
                self.assertEqual(
                    [(r["ts_ms"], r["model"], r["source_id"], r["input_total"]) for r in rep_all_2["requests"]],
                    [(r["ts_ms"], r["model"], r["source_id"], r["input_total"]) for r in rep_all_1["requests"]],
                )
                # Check source filter + model filter + search + pagination on HistColumnStore
                extra_sid = next(s["id"] for s in rep_all_2["sources"] if s["label"] == "MiniBox")
                rep_extra = store2.query_report(period="all", source=extra_sid, limit=10)
                self.assertEqual(rep_extra["totals"]["requests"], 5)
                rep_search = store2.query_report(period="all", model="gpt-6.1-sol", q="MiniBox", limit=2, offset=1)
                self.assertEqual(rep_search["requests_matched"], 5)
                self.assertEqual(len(rep_search["requests"]), 2)
                rep_search_src = store2.query_report(period="all", q="MiniBox", limit=10)
                self.assertEqual(rep_search_src["requests_matched"], 5)
                rep_model = store2.query_report(period="all", model="gpt-6.2-sol", limit=10)
                self.assertEqual(rep_model["requests_matched"], 4)

                # Verify historical entries in ZstRolloutCache were evicted (rows is None)
                evicted_count = sum(1 for ent in store2._zst_cache._entries.values() if ent.get("rows") is None)
                self.assertGreaterEqual(evicted_count, 4, "Historical shard raw rows should be evicted from ZstRolloutCache RAM")

                # Add a new sibling .zst file in the SAME historical month -> _save_dirty_months MUST reload evicted sibling rows from disk without losing them!
                p_hist3 = codex_home / "sessions" / hist_iso_dir / "rollout-hist-c.jsonl.zst"
                _write_zst(p_hist3, _make_session_lines("sess-hist-c", hist_dt + timedelta(minutes=40), 2, "gpt-6.3-astra", "rid_c"))
                store2._zst_cache.invalidate_discovery()
                st2 = store2.index_zst_now(include_archived=False, budget_sec=15.0)
                self.assertEqual(st2["indexed_files"], 5)

                # Verify fresh store3 still sees ALL 20 records (no evicted sibling dropped when dirty month saved!)
                store3 = module.CodexUsageStore(allow_bg_zst=False)
                rep_all_3 = store3.query_report(period="all", limit=50)
                self.assertEqual(rep_all_3["totals"]["requests"], 20)
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v

            # 4) Verify service.mjs idle worker auto-sleep & transparent wake-up!
            idle_js = """
import assert from "node:assert/strict";
import { startServer } from "./service.mjs";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const srv = await startServer({ port: 0 });
try {
  // Lazy boot: no Python worker spawned until first query
  const h0 = await (await fetch(`http://127.0.0.1:${srv.port}/api/health`)).json();
  assert.equal(h0.ok, true);
  assert.equal(h0.worker_alive, false, "Codex service must not spawn worker eagerly at boot");

  // First query wakes worker
  const r1 = await fetch(`http://127.0.0.1:${srv.port}/api/data?period=7d`, { headers: { "X-Page-Token": srv.pageToken } });
  assert.equal(r1.status, 200);
  const d1 = await r1.json();
  assert.equal(d1.totals.requests, 3);
  const h1 = await (await fetch(`http://127.0.0.1:${srv.port}/api/health`)).json();
  assert.equal(h1.worker_alive, true, "Worker should be alive right after query");

  // Wait past CODEX_WORKER_IDLE_MS (250ms) -> worker auto-sleeps cleanly to 0 RAM
  let slept = false;
  for (let i = 0; i < 20; i++) {
    await sleep(100);
    const h = await (await fetch(`http://127.0.0.1:${srv.port}/api/health`)).json();
    if (h.worker_alive === false) {
      slept = true;
      break;
    }
  }
  assert.equal(slept, true, "Worker did not auto-sleep after idle timeout");

  // Next request transparently respawns worker and returns exact data
  const r2 = await fetch(`http://127.0.0.1:${srv.port}/api/data?period=7d`, { headers: { "X-Page-Token": srv.pageToken } });
  assert.equal(r2.status, 200);
  const d2 = await r2.json();
  assert.equal(d2.totals.requests, 3);
  const h2 = await (await fetch(`http://127.0.0.1:${srv.port}/api/health`)).json();
  assert.equal(h2.worker_alive, true, "Worker should respawn transparently on next query");
  console.log("CODEX_IDLE_SLEEP_OK");
} finally {
  await srv.stop();
}
"""
            env_srv = dict(os.environ)
            env_srv["HOME"] = str(root / "fake_home")
            env_srv["CODEX_HOME"] = str(codex_home)
            env_srv["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
            env_srv["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)
            env_srv["CODEX_WORKER_IDLE_MS"] = "250"
            res_idle = subprocess.run(
                ["node", "--input-type=module", "-e", idle_js],
                cwd=str(ROOT),
                env=env_srv,
                capture_output=True,
                text=True,
                timeout=25,
            )
            self.assertEqual(
                res_idle.returncode,
                0,
                f"Codex idle sleep test failed:\nSTDOUT:\n{res_idle.stdout}\nSTDERR:\n{res_idle.stderr}",
            )
            self.assertIn("CODEX_IDLE_SLEEP_OK", res_idle.stdout)

    def test_v151_full_audit_regressions(self) -> None:
        """Regression suite for v1.5.1 audit fixes across HistColumnStore, ZstRolloutCache, CodexUsageStore, and service.mjs."""
        # 1) C-P1-6 empty session_id sentinel + C-P1-7 tt_answer_ms clamp + C-P2-3 int64 overflow clamp
        hc = module.HistColumnStore(capacity=4)
        seen_r: set[str] = set()
        seen_f: dict[int, int | list[int]] = {}
        tz = module._current_tz_sig()
        t_base = 1_700_000_000_000
        # Row 0: normal session with out-of-order first_msg_ms > last_item_done_ms (C-P1-7)
        row0 = (
            "thread-A", 1, t_base + 10_000, "rid_0", "gpt-6.3-astra", "gpt-6.3-astra",
            "high", "", "Codex", 1000, 500, 0, 200, 50,
            t_base, "user", t_base + 1000, "message", t_base + 8000, 500, t_base + 5000, 2, 0,
        )
        hc.append_packed_rows([row0], tz, "primary", seen_r, seen_f, tier_cache={}, eff_cache={}, price_cache={})
        # Call 2: empty session_id + >63-bit integer input_tokens (C-P1-6 + C-P2-3)
        row1 = (
            "", 2, t_base + 20_000, "rid_1", "gpt-6.3-astra", "gpt-6.3-astra",
            "high", "", "Codex", 10**20, 0, 0, 100, 0,
            None, "", None, "", None, 0, None, 2, 0,
        )
        hc.append_packed_rows([row1], tz, "primary", seen_r, seen_f, tier_cache={}, eff_cache={}, price_cache={})
        hc.finalize(seen_r, seen_f)

        m0 = hc.materialize_row(0, tz)
        ref0 = module.enrich_record(module._unpack_raw_record_one(row0), None, tz_sig=tz, source_id="primary")
        self.assertEqual(m0["duration_ms"], ref0["duration_ms"])
        self.assertEqual(m0["tt_answer_ms"], ref0["tt_answer_ms"])
        self.assertEqual(m0["duration_ms"], 5000)
        self.assertEqual(m0["tt_answer_ms"], 5000)
        m1 = hc.materialize_row(1, tz)
        self.assertEqual(m1["session_id"], "", "Empty session_id must not be misattributed to sessions[0]")
        self.assertEqual(m1["input_total"], (1 << 63) - 1)

        # 2) C-P2-4 root-directory bypass (/tmp/..)
        self.assertEqual(module._sanitize_extra_codex_homes([{"path": "/tmp/..", "label": "root", "enabled": True}]), [])

        # 3) C-P1-5 set_enabled(False) while already disabled must not bump _enabled_epoch or set _cancel_event
        zc = module.ZstRolloutCache(allow_background=False)
        zc.set_enabled(False)
        zc._cancel_event.clear()
        ep_before = zc._enabled_epoch
        zc.set_enabled(False)
        self.assertEqual(zc._enabled_epoch, ep_before)
        self.assertFalse(zc._cancel_event.is_set())

        # 4) C-P0-1 copy-on-evict + C-P0-2 missing disk shard drops ghost entries + C-P1-3 overlap dedup on 7d + C-P1-4 memo_key + C-P2-7 bad summary
        zstd_bin = shutil.which("zstd") or (
            "/opt/homebrew/bin/zstd" if Path("/opt/homebrew/bin/zstd").is_file() else None
        )
        if zstd_bin:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                codex_home = root / "codex_home"
                cache_dir = root / "cache"
                settings_path = root / "cfg" / "settings.json"
                now_dt = datetime.now(timezone.utc)
                hist_dt = now_dt - timedelta(days=25)
                recent_dt = now_dt - timedelta(hours=1)

                def _mk_lines(sess_id: str, turns: list[tuple[datetime, str]]) -> str:
                    rows = [json.dumps({"timestamp": turns[0][0].isoformat().replace("+00:00", "Z"), "type": "session_meta", "payload": {"id": sess_id}})]
                    for dt_i, rid in turns:
                        rows.append(json.dumps({
                            "timestamp": dt_i.isoformat().replace("+00:00", "Z"),
                            "type": "token_usage_record",
                            "payload": {
                                "response_id": rid,
                                "model": "gpt-6.3-astra",
                                "usage": {"input_tokens": 1000, "cached_input_tokens": 500, "output_tokens": 50, "reasoning_output_tokens": 10},
                            },
                        }))
                    return "\n".join(rows) + "\n"

                # Historical .zst with 2 turns (rid_shared + rid_hist_only)
                zst_p = codex_home / "sessions" / hist_dt.strftime("%Y/%m/%d") / "rollout-overlap.jsonl.zst"
                zst_p.parent.mkdir(parents=True, exist_ok=True)
                raw_p = zst_p.with_suffix("")
                raw_p.write_text(_mk_lines("sess-ov", [(hist_dt, "rid_shared"), (hist_dt + timedelta(minutes=1), "rid_hist_only")]), encoding="utf-8")
                subprocess.run([zstd_bin, "-q", "-f", "--rm", str(raw_p)], check=True)

                # Active recent .jsonl resuming the same session (contains rid_shared from 25d ago + rid_now from 1h ago!)
                act_p = codex_home / "sessions" / recent_dt.strftime("%Y/%m/%d") / "rollout-active.jsonl"
                act_p.parent.mkdir(parents=True, exist_ok=True)
                act_p.write_text(_mk_lines("sess-ov", [(hist_dt, "rid_shared"), (recent_dt, "rid_now")]), encoding="utf-8")

                old_env = {k: os.environ.get(k) for k in ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_SETTINGS_PATH")}
                try:
                    os.environ["HOME"] = str(root / "fake_home")
                    os.environ["CODEX_HOME"] = str(codex_home)
                    os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
                    os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(settings_path)

                    module.save_ui_settings({"include_zst": True})
                    st1 = module.CodexUsageStore(allow_bg_zst=False)
                    st1.index_zst_now(include_archived=False, budget_sec=10.0)
                    rep_all = st1.query_report(period="all", limit=50)
                    # Total unique turns = 3 (rid_shared deduped, rid_hist_only, rid_now)
                    self.assertEqual(rep_all["totals"]["requests"], 3)
                    hm_all = sum(d["requests"] for d in rep_all["heatmap"]["days"])
                    self.assertEqual(hm_all, 3)

                    # Fresh store on 7d (need_hist=False) must NOT double-count rid_shared in heatmap or sources!
                    st2 = module.CodexUsageStore(allow_bg_zst=False)
                    rep_7d = st2.query_report(period="7d", limit=50)
                    hm_7d = sum(d["requests"] for d in rep_7d["heatmap"]["days"])
                    self.assertEqual(hm_7d, 3, "7d lazy/overlap path must not double-count overlapping historical turn")
                    self.assertEqual(rep_7d["sources"][0]["requests_all"], 3)

                    # C-P2-7: malformed hist-summary-v3.json must self-heal cleanly (never crash!)
                    sp_sum = st2._hist_summary_path()
                    sp_sum.write_text(json.dumps({"version": module.CACHE_VERSION, "parser_rev": module.PARSER_REV, "key": "bad", "by_day": {"2026-01-01": "corrupt"}, "source_counts": {"primary": "nan"}}), encoding="utf-8")
                    self.assertIsNone(st2._try_load_hist_summary("bad"))

                    # C-P0-2: corrupt/deleted shard during _save_dirty_months drops ghost evicted entries instead of keeping rows=None
                    zc2 = st2._zst_cache
                    hist_month = hist_dt.strftime("%Y-%m")
                    sh_path = zc2._shard_dir / f"{hist_month}.json.gz"
                    with zc2._lock:
                        for k, ent in list(zc2._entries.items()):
                            if ent.get("month") == hist_month:
                                zc2._entries[k] = {**ent, "rows": None}
                    if sh_path.is_file():
                        sh_path.unlink()
                    zc2._save_dirty_months({hist_month})
                    with zc2._lock:
                        ghosts = [k for k, ent in zc2._entries.items() if ent.get("month") == hist_month and ent.get("rows") is None]
                    self.assertEqual(ghosts, [], "Ghost evicted entries must be dropped when disk shard is missing/corrupt")

                    # C-P1-4: 0-historical-row memo_key must hit _enriched_cache on repeated period="all" calls!
                    module.save_ui_settings({"include_zst": False})
                    st3 = module.CodexUsageStore(allow_bg_zst=False)
                    r_a1 = st3.query_report(period="all", limit=50)
                    r_a2 = st3.query_report(period="all", limit=50)
                    self.assertEqual(r_a1["totals"]["requests"], 2)
                    self.assertEqual(r_a2["totals"]["requests"], 2)
                    # Second call must reuse the exact same enriched_cache object (cache hit!)
                    self.assertIsNotNone(st3._enriched_cache)
                    ec_before = st3._enriched_cache
                    st3.query_report(period="all", limit=50)
                    self.assertIs(st3._enriched_cache, ec_before, "Repeated period=all with 0 historical rows must hit _enriched_cache")
                finally:
                    for k, v in old_env.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v

        # 5) C-P3-4 (32KB settings limit) & C-P3-7 (plain-HTTP LAN stale token 401 vs evil Origin 403)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_s = dict(os.environ)
            env_s["HOME"] = str(root / "home")
            env_s["CODEX_HOME"] = str(root / "codex")
            env_s["CODEX_USAGE_CACHE_DIR"] = str(root / "cache")
            env_s["CODEX_USAGE_SETTINGS_PATH"] = str(root / "cfg" / "settings.json")
            svc_js = """
import assert from "node:assert/strict";
import { startServer } from "./service.mjs";

const srv = await startServer({ port: 0 });
try {
  // 16 long extra directories (~11KB JSON) must succeed under 32KB limit
  const bigValid = Array.from({ length: 16 }, (_, i) => ({
    path: `/nonexistent/very/long/path/segment/${"a".repeat(400)}/dir_${i}`,
    label: `Device-${i}`,
    enabled: false,
  }));
  const rOk = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Page-Token": srv.pageToken },
    body: JSON.stringify({ extra_codex_homes: bigValid }),
  });
  assert.equal(rOk.status, 200, "16 long extra_codex_homes (~11KB) should be accepted");

  // Plain-HTTP LAN Origin with stale 48-hex token gets 401 reload_required (no ACAO)
  const staleTok = "0".repeat(48);
  const rLan = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "http://192.168.1.50:3499", "X-Page-Token": staleTok },
    body: JSON.stringify({ lang: "en" }),
  });
  assert.equal(rLan.status, 401);
  assert.equal(rLan.headers.get("access-control-allow-origin"), null);
  assert.equal((await rLan.json()).reload_required, true);

  // External https://evil.example with stale token MUST still get 403
  const rEvil = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "https://evil.example", "X-Page-Token": staleTok },
    body: JSON.stringify({ lang: "en" }),
  });
  assert.equal(rEvil.status, 403);
  console.log("CODEX_V151_SVC_OK");
} finally {
  await srv.stop();
}
"""
            res_svc = subprocess.run(
                ["node", "--input-type=module", "-e", svc_js],
                cwd=str(ROOT),
                env=env_s,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(res_svc.returncode, 0, f"v1.5.1 service test failed:\n{res_svc.stdout}\n{res_svc.stderr}")
            self.assertIn("CODEX_V151_SVC_OK", res_svc.stdout)

    def test_v152_audit_regressions(self) -> None:
        """Regression suite for v1.5.2 audit fixes: single-retry ghost eviction, per-family shard guards, summary scope/indexing memo, >5s rid drift, framing, worker drain, iframe grace."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1) C-P1-1: stream_entries_rows retries at most ONCE per month & self-heals ghost rows=None entries
            zc = module.ZstRolloutCache(allow_background=False)
            zc._shard_dir = root / "zst_c1"
            zc._shard_dir.mkdir(parents=True, exist_ok=True)
            bad_shard = zc._shard_dir / "2026-09.json.gz"
            bad_shard.write_bytes(b"not-a-valid-gzip-stream")
            zc._loaded_disk = True
            zc._loaded_zst_disk = True
            tagged = []
            for idx in range(8):
                k = f"sessions/2026/09/0{idx+1}/rollout-ghost-{idx}.jsonl.zst"
                ent = {"sig": f"10:{idx}", "rows": None, "quotas": {}, "month": "2026-09", "min_ts": 1000, "max_ts": 2000, "row_count": 1}
                zc._entries[k] = ent
                tagged.append((k, ent, "primary"))
            read_calls = 0
            orig_read_gz = module._read_bounded_gzip
            def count_read_gz(p, *a, **kw):
                nonlocal read_calls
                read_calls += 1
                return orig_read_gz(p, *a, **kw)
            module._read_bounded_gzip = count_read_gz  # type: ignore[assignment]
            try:
                gen_before = zc._zst_gen
                zc.stream_entries_rows(tagged, lambda _zk, _sid, _r: None)
                self.assertEqual(read_calls, 1, f"Corrupt shard must be read once, not O(N)={read_calls} times")
                self.assertEqual(len(zc._entries), 0, "Ghost rows=None entries on corrupt shard must be evicted")
                self.assertGreater(zc._zst_gen, gen_before)
                self.assertFalse(bad_shard.exists(), "Corrupt shard must be unlinked for self-healing")
            finally:
                module._read_bounded_gzip = orig_read_gz  # type: ignore[assignment]

            # 2) C-P1-2: Per-family _loaded_zst_disk guard protects .zst shards when cold .jsonl is loaded
            zc2 = module.ZstRolloutCache(allow_background=False)
            zc2._shard_dir = root / "zst_c2"
            zc2._shard_dir.mkdir(parents=True, exist_ok=True)
            zst_shard = zc2._shard_dir / "2026-10.json.gz"
            module._atomic_write_json_gz(zst_shard, {
                "version": module.CACHE_VERSION,
                "parser_rev": module.PARSER_REV,
                "month": "2026-10",
                "files": {"sessions/2026/10/01/keep.jsonl.zst": {"sig": "1:1", "r": [], "quotas": {}}},
                "failed": {},
            })
            before_bytes = zst_shard.read_bytes()
            zc2._loaded_disk = True
            zc2._loaded_jsonl_disk = True
            zc2._loaded_zst_disk = True
            zc2._entries["jsonl:primary:sessions/2026/08/01/cold.jsonl"] = {"sig": "2:2", "rows": [], "quotas": {}, "month": "jsonl-2026-08a"}
            zc2._entries["sessions/2026/10/01/keep.jsonl.zst"] = {"sig": "1:1", "rows": [], "quotas": {}, "month": "2026-10"}
            zc2.set_enabled(False)
            # _loaded_disk stays True because cold .jsonl remains, while _loaded_zst_disk became False
            self.assertTrue(zc2._loaded_disk)
            self.assertFalse(zc2._loaded_zst_disk)
            zc2.set_enabled(True)
            zc2._save_dirty_months({"2026-10"})
            self.assertTrue(zst_shard.exists(), "Per-family guard must NOT unlink 2026-10.json.gz when _loaded_zst_disk=False")
            self.assertEqual(zst_shard.read_bytes(), before_bytes)

            # 3) C-P2-1: HistColumnStore.find_overlap_indices catches >5s drifted response_id beyond ts_a[-1]
            hc = module.HistColumnStore(capacity=2)
            base_ts = 1_760_000_000_000
            packed = module._pack_raw_records([{
                "session_id": "s-drift",
                "step": 1,
                "ts_ms": base_ts,
                "response_id": "resp_clock_drift_1",
                "raw_model": "gpt-6.2-sol",
                "model": "gpt-6.2-sol",
                "effort": "high",
                "service_tier": "",
                "originator": "Codex",
                "input_tokens": 1000,
                "cached_input_tokens": 200,
                "cache_write_tokens": 0,
                "output_tokens": 50,
                "reasoning_tokens": 10,
                "prev_boundary_ms": None,
                "prev_boundary_kind": "",
                "rollout_first_item_ms": None,
                "rollout_first_item_type": "",
                "rollout_first_msg_ms": None,
                "rollout_reasoning_ms": 0,
                "rollout_done_ms": None,
                "has_tool_call": False,
                "has_message": True,
                "item_ids": [],
            }])
            seen_r: set[str] = set()
            seen_f: dict[int, int | list[int]] = {}
            hc.append_packed_rows(packed, module._current_tz_sig(), "primary", seen_r, seen_f, tier_cache={}, eff_cache={}, price_cache={})
            hc.finalize(seen_r, seen_f)
            ov = hc.find_overlap_indices({"resp_clock_drift_1": base_ts + 120_000}, set())
            self.assertEqual(ov, {0}, "Duplicate response_id with >5s clock drift beyond ts_a[-1] must still deduplicate")

            # 4) C-P1-3: invalidate_sources_cache clears _hist_summary_data / _hist_summary_scope / _hist_overlap_cache
            st = module.CodexUsageStore(allow_bg_zst=False)
            st._hist_summary_hash = "abc"
            st._hist_summary_data = {"by_day": {"2026-10-01": [1, 100, 0.1]}}
            st._hist_summary_scope = ("old",)
            st._hist_overlap_cache[("k",)] = ({}, {}, {})
            st.invalidate_sources_cache()
            self.assertIsNone(st._hist_summary_data)
            self.assertEqual(st._hist_summary_scope, ())
            self.assertEqual(st._hist_overlap_cache, {})

            # 5) C-P2-4, BOTH-P1-2, C-P1-4, BOTH-P1-1: service.mjs proxy stale token + strict origin + ui/app.js invariants
            env_s = dict(os.environ)
            env_s["HOME"] = str(root / "home")
            env_s["CODEX_HOME"] = str(root / "codex")
            env_s["CODEX_USAGE_CACHE_DIR"] = str(root / "cache")
            env_s["CODEX_USAGE_SETTINGS_PATH"] = str(root / "cfg" / "settings.json")
            env_s.pop("CODEX_EXTRA_HOMES", None)
            svc_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import { startServer } from "./service.mjs";

const appSrc = fs.readFileSync("./ui/app.js", "utf8");
assert.ok(appSrc.includes("extendVisibleGrace") && appSrc.includes("bgGraceUntil") && appSrc.includes("pendingPointerResume"), "ui/app.js missing iframe smart grace");
assert.ok(appSrc.includes("state.selectedSource}|${state.selectedModel"), "lastWindowFetchKey must include selectedSource");

const srv = await startServer({ port: 0 });
try {
  const staleTok = "0".repeat(48);
  // Proxied localhost on another port (e.g. magpie web :8080) with stale token -> 401 reload_required (no ACAO)
  const rLocal = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "http://localhost:8080", "X-Page-Token": staleTok },
    body: JSON.stringify({ lang: "en" }),
  });
  assert.equal(rLocal.status, 401);
  assert.equal(rLocal.headers.get("access-control-allow-origin"), null);
  assert.equal((await rLocal.json()).reload_required, true);

  // IPv6 ULA HTTP LAN origin -> 401 reload_required (no ACAO)
  const rV6 = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "http://[fd00::1]:8080", "X-Page-Token": staleTok },
    body: JSON.stringify({ lang: "en" }),
  });
  assert.equal(rV6.status, 401);
  assert.equal(rV6.headers.get("access-control-allow-origin"), null);

  // Same-origin HTTPS proxy (Sec-Fetch-Site: same-origin, no Forwarded) -> 401 reload_required (no ACAO)
  const rSame = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: "https://mybox.example", "Sec-Fetch-Site": "same-origin", "X-Page-Token": staleTok },
    body: JSON.stringify({ lang: "en" }),
  });
  assert.equal(rSame.status, 401);
  assert.equal(rSame.headers.get("access-control-allow-origin"), null);

  // Malformed LAN origin http://.local or userinfo http://user@10.0.0.1/x MUST still get 403
  for (const badOrigin of ["http://.local", "http://user@10.0.0.1/x", "https://evil.example"]) {
    const rBad = await fetch(`${srv.url}api/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: badOrigin, "X-Page-Token": staleTok },
      body: JSON.stringify({ lang: "en" }),
    });
    assert.equal(rBad.status, 403, `Expected 403 for ${badOrigin}, got ${rBad.status}`);
  }
  console.log("CODEX_V152_SVC_OK");
} finally {
  await srv.stop();
}
"""
            res_svc = subprocess.run(
                ["node", "--input-type=module", "-e", svc_js],
                cwd=str(ROOT),
                env=env_s,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(res_svc.returncode, 0, f"v1.5.2 service test failed:\n{res_svc.stdout}\n{res_svc.stderr}")
            self.assertIn("CODEX_V152_SVC_OK", res_svc.stdout)

    def test_v160_quota_reconciliation_zero_damage_service_and_ui_vm(self) -> None:
        """End-to-end test for v1.6.0 read-only historical quota & credits reconciliation."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old_env, codex_home = self._env_sandbox(root)
            sess_day = codex_home / "sessions" / "2026" / "12" / "26"
            sess_day.mkdir(parents=True, exist_ok=True)
            cache_dir = root / "cache"
            cfg_path = root / "config" / "settings.json"
            try:
                base_ms = int(time.time() * 1000) - 3600_000
                rst1 = int(base_ms // 1000) + 7 * 86400
                rst2 = rst1 + 7 * 86400

                def _rl_line(ts_ms: int, plan: str, used: float, win_m: int, rst: int, *, sec: dict | None = None, cred_bal: str | None = None, lid: str = "codex") -> str:
                    rl: dict[str, Any] = {
                        "limit_id": lid,
                        "plan_type": plan,
                        "primary": {"used_percent": used, "window_minutes": win_m, "resets_at": rst},
                        "secondary": sec,
                    }
                    if cred_bal is not None:
                        rl["credits"] = {"has_credits": True, "unlimited": False, "balance": cred_bal}
                    return json.dumps({
                        "timestamp": _iso_ms(ts_ms),
                        "type": "event_msg",
                        "payload": {"type": "token_count", "rate_limits": rl},
                    })

                def _tur_line(ts_ms: int, rid: str, model: str, inp: int, cr: int, out_t: int, tier: str = "default") -> str:
                    return json.dumps({
                        "timestamp": _iso_ms(ts_ms),
                        "type": "token_usage_record",
                        "payload": {
                            "thread_id": "t-recon-1",
                            "response_id": rid,
                            "model": model,
                            "service_tier": tier,
                            "usage": {
                                "input_tokens": inp,
                                "cached_input_tokens": cr,
                                "output_tokens": out_t,
                                "reasoning_output_tokens": 0,
                            },
                        },
                    })

                # Build synthetic rollout covering:
                # 1. prolite weekly window 1 with resets_at +-20s server drift + concurrent out-of-order dip (5% -> 4% -> 10%)
                #    Each 5% step uses gpt-6.3-astra (5M uncached + 0.25M out = $40 + $10 = $50 -> $10/1% -> $1000/week!)
                # 2. Unaccounted 10% jump (10% -> 20% with 0 local requests)
                # 3. True weekly reset (rst2 = rst1 + 7d, 0% -> 5%, $50 -> $1000/week)
                # 4. plus 5h window hitting 100% + Credits overage deduction (-1.0 credit for $0.04 gpt-6.2-sol turn!)
                # 5. Embedded secret prompt text that must NEVER appear in quota-timeline-v1.json.gz or API output
                lines = [
                    json.dumps({"timestamp": _iso_ms(base_ms - 1000), "type": "response_item", "payload": {"type": "message", "role": "user", "content": "SECRET_RECON_PROMPT_NEVER_LEAK"}}),
                    _rl_line(base_ms, "prolite", 0.0, 10080, rst1, cred_bal="100.000000"),
                    _tur_line(base_ms + 10_000, "r_w1_1", "gpt-6.3-astra", 5_000_000, 0, 250_000),
                    # Jittered resets_at (+18s) inside same window!
                    _rl_line(base_ms + 11_000, "prolite", 5.0, 10080, rst1 + 18, cred_bal="100.000000"),
                    # Concurrent stale out-of-order dip (4.0% < 5.0%) must be ignored by HWM!
                    _rl_line(base_ms + 12_000, "prolite", 4.0, 10080, rst1 + 12, cred_bal="100.000000"),
                    _tur_line(base_ms + 20_000, "r_w1_2", "gpt-6.3-astra", 5_000_000, 0, 250_000),
                    _rl_line(base_ms + 21_000, "prolite", 10.0, 10080, rst1 + 5, cred_bal="100.000000"),
                    # Unaccounted 10% jump (no local request between +21s and +40s)
                    _rl_line(base_ms + 40_000, "prolite", 20.0, 10080, rst1 + 5, cred_bal="100.000000"),
                    # True weekly reset to rst2
                    _rl_line(base_ms + 100_000, "prolite", 0.0, 10080, rst2, cred_bal="100.000000"),
                    _tur_line(base_ms + 110_000, "r_w2_1", "gpt-6.3-astra", 5_000_000, 0, 250_000),
                    _rl_line(base_ms + 111_000, "prolite", 5.0, 10080, rst2 + 9, cred_bal="100.000000"),
                    # Plus 5h window at 100% + Credits deduction: 20,000 uncached gpt-6.2-sol = $0.04 -> 1.0 credit = $0.04/credit!
                    _rl_line(base_ms + 200_000, "plus", 95.0, 300, rst1, sec={"used_percent": 10.0, "window_minutes": 10080, "resets_at": rst2}, cred_bal="100.000000"),
                    _tur_line(base_ms + 210_000, "r_plus_1", "gpt-6.2-sol", 100_000, 0, 20_000),  # $0.20 + $0.20 = $0.40 for 5% -> $8/5h
                    _rl_line(base_ms + 211_000, "plus", 100.0, 300, rst1, sec={"used_percent": 11.0, "window_minutes": 10080, "resets_at": rst2}, cred_bal="100.000000"),
                    # Overage turn billed to Credits (1.0 credit = $0.04)
                    _tur_line(base_ms + 220_000, "r_cred_1", "gpt-6.2-sol", 20_000, 0, 0),  # 20k * $2/1M = $0.04
                    _rl_line(base_ms + 221_000, "plus", 100.0, 300, rst1, sec={"used_percent": 11.0, "window_minutes": 10080, "resets_at": rst2}, cred_bal="99.000000"),
                ]
                rollout_path = sess_day / "rollout-2026-12-26T12-00-00-01a20000-0000-7000-8000-000000000001.jsonl"
                rollout_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

                # Snapshot exact state of codex_home BEFORE any query (strict zero-damage proof!)
                before_codex = {
                    str(p.relative_to(codex_home)): (p.stat().st_size, p.stat().st_mtime_ns)
                    for p in codex_home.rglob("*")
                    if p.is_file()
                }

                store = module.CodexUsageStore(allow_bg_zst=False)
                # 1. Overview query MUST NOT load/create quota-timeline cache (zero overhead on overview!)
                _rep = store.query_report(period="all", limit=50)
                q_cache_file = cache_dir / f"quota-timeline-v{module.QUOTA_TIMELINE_CACHE_VERSION}.json.gz"
                self.assertFalse(q_cache_file.exists(), "Overview query must not create quota-timeline cache")

                # 2. On-demand reconciliation query
                recon = store.query_reconcile(period="all")
                self.assertTrue(recon["has_data"])
                self.assertTrue(q_cache_file.exists(), "query_reconcile must persist quota-timeline cache")
                self.assertEqual(stat.S_IMODE(q_cache_file.stat().st_mode), 0o600)

                # Zero-damage verification: codex_home files 100% untouched!
                after_codex = {
                    str(p.relative_to(codex_home)): (p.stat().st_size, p.stat().st_mtime_ns)
                    for p in codex_home.rglob("*")
                    if p.is_file()
                }
                self.assertEqual(before_codex, after_codex, "query_reconcile MUST NOT touch or write inside codex_home!")

                # Privacy verification: zero prompt text & zero codex_home path in cache & API output
                raw_qcache = gzip.decompress(q_cache_file.read_bytes()).decode("utf-8")
                recon_json = json.dumps(recon)
                for secret in ("SECRET_RECON_PROMPT_NEVER_LEAK", str(codex_home), str(root)):
                    self.assertNotIn(secret, raw_qcache)
                    self.assertNotIn(secret, recon_json)

                # Verify series math
                by_key = {s["key"]: s for s in recon["series"]}
                self.assertIn("codex:prolite:weekly", by_key)
                pro = by_key["codex:prolite:weekly"]
                self.assertEqual(pro["window_count"], 2, "resets_at +-18s drift must stay inside 1 window, rst2 starts window 2")
                self.assertEqual(pro["reset_count"], 1)
                self.assertAlmostEqual(pro["total_drop_pct"], 25.0, places=2)
                self.assertAlmostEqual(pro["matched_drop_pct"], 15.0, places=2)
                self.assertAlmostEqual(pro["unaccounted_drop_pct"], 10.0, places=2)
                self.assertEqual(pro["unaccounted_episodes"], 1)
                self.assertAlmostEqual(pro["reconciled_cost"], 150.0, places=2)
                self.assertAlmostEqual(pro["avg_cost_per_pct"], 10.0, places=3)
                self.assertAlmostEqual(pro["est_full_window_cost"], 1000.0, places=2)
                self.assertAlmostEqual(pro["median_est_full_window_cost"], 1000.0, places=2)

                # Verify plus 5h window
                self.assertIn("codex:plus:5h", by_key)
                p5 = by_key["codex:plus:5h"]
                self.assertAlmostEqual(p5["total_drop_pct"], 5.0, places=2)
                self.assertAlmostEqual(p5["reconciled_cost"], 0.40, places=3)
                self.assertAlmostEqual(p5["est_full_window_cost"], 8.0, places=2)

                # Verify Credits ledger ($0.04 / 1.0 credit)
                cl = recon["credits_ledger"]
                self.assertIsNotNone(cl)
                self.assertAlmostEqual(cl["total_credits_spent"], 1.0, places=4)
                self.assertAlmostEqual(cl["matched_cost"], 0.04, places=4)
                self.assertAlmostEqual(cl["avg_usd_per_credit"], 0.04, places=4)
                self.assertAlmostEqual(cl["latest_balance"], 99.0, places=4)
                self.assertAlmostEqual(cl["est_balance_usd"], 3.96, places=2)

                # 3. Verify service.mjs /api/reconcile endpoint + security + static/app.js VM smoke render
                env_s = os.environ.copy()
                env_s["CODEX_HOME"] = str(codex_home)
                env_s["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
                env_s["CODEX_USAGE_SETTINGS_PATH"] = str(cfg_path)
                env_s.pop("CODEX_EXTRA_HOMES", None)
                recon_js = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { startServer } from "./service.mjs";

const srv = await startServer({ port: 0 });
let reconPayload = null;
let dataPayload = null;
try {
  // 405 on POST /api/reconcile
  const rPost = await fetch(`${srv.url}api/reconcile`, { method: "POST" });
  assert.equal(rPost.status, 405);

  // 401 stale_page_token on /api/reconcile
  const rStale = await fetch(`${srv.url}api/reconcile?period=all`, {
    headers: { Origin: "null", "X-Page-Token": "a".repeat(48) },
  });
  assert.equal(rStale.status, 401);
  assert.equal((await rStale.json()).reload_required, true);

  // Valid GET /api/reconcile & /api/data (requires X-Page-Token)
  assert.equal((await fetch(`${srv.url}api/reconcile?period=all`)).status, 403);
  // Magpie WKWebView sandbox iframe (Origin: null + Sec-Fetch-Site: cross-site + valid X-Page-Token) MUST succeed with ACAO: null
  const rSandboxData = await fetch(`${srv.url}api/data?period=all`, {
    headers: { Origin: "null", "Sec-Fetch-Site": "cross-site", "X-Page-Token": srv.pageToken },
  });
  assert.equal(rSandboxData.status, 200);
  assert.equal(rSandboxData.headers.get("access-control-allow-origin"), "null");
  const rSandboxRecon = await fetch(`${srv.url}api/reconcile?period=all`, {
    headers: { Origin: "null", "Sec-Fetch-Site": "cross-site", "X-Page-Token": srv.pageToken },
  });
  assert.equal(rSandboxRecon.status, 200);
  assert.equal(rSandboxRecon.headers.get("access-control-allow-origin"), "null");
  const rSandboxSet = await fetch(`${srv.url}api/settings`, {
    method: "POST",
    headers: { Origin: "null", "Sec-Fetch-Site": "cross-site", "Content-Type": "application/json", "X-Page-Token": srv.pageToken },
    body: JSON.stringify({ lang: "zh" }),
  });
  assert.equal(rSandboxSet.status, 200);
  assert.equal(rSandboxSet.headers.get("access-control-allow-origin"), "null");
  // Sandbox iframe WITHOUT token or cross-site non-null Origin WITH token MUST still return 403
  assert.equal((await fetch(`${srv.url}api/data?period=all`, { headers: { Origin: "null", "Sec-Fetch-Site": "cross-site" } })).status, 403);
  assert.equal((await fetch(`${srv.url}api/data?period=all`, { headers: { Origin: "https://evil.example", "Sec-Fetch-Site": "cross-site", "X-Page-Token": srv.pageToken } })).status, 403);

  const rOk = await fetch(`${srv.url}api/reconcile?period=all`, { headers: { "X-Page-Token": srv.pageToken } });
  assert.equal(rOk.status, 200);
  reconPayload = await rOk.json();
  assert.equal(reconPayload.has_data, true);
  assert.ok(Array.isArray(reconPayload.series) && reconPayload.series.length >= 2);
  assert.ok(reconPayload.credits_ledger && reconPayload.credits_ledger.avg_usd_per_credit > 0.039);

  const rData = await fetch(`${srv.url}api/data?period=all`, { headers: { "X-Page-Token": srv.pageToken } });
  assert.equal(rData.status, 200);
  dataPayload = await rData.json();
} finally {
  await srv.stop();
}

// Run built static/app.js in Node VM on tab=reconcile (both Quota & Credits modes, Chart & Table sub-tabs, Curtain drag!)
const noopCtx = {
  scale() {}, clearRect() {}, fillRect() {}, strokeRect() {}, beginPath() {}, closePath() {},
  moveTo() {}, lineTo() {}, arc() {}, stroke() {}, fill() {}, save() {}, restore() {},
  rect() {}, clip() {}, setLineDash() {}, translate() {}, rotate() {}, fillText() {},
  measureText(s) { return { width: String(s || "").length * 6 }; },
  roundRect() {},
  createLinearGradient() { return { addColorStop() {} }; },
};
function makeEl(id = "") {
  const listeners = new Map();
  let inner = "";
  const el = {
    id, tagName: "DIV", style: {}, hidden: false, clientWidth: 760, clientHeight: 316,
    classList: { add() {}, remove() {}, toggle() {} },
    setAttribute() {}, getAttribute() { return ""; },
    getBoundingClientRect() { return { left: 0, top: 0, width: 760, height: 316 }; },
    getContext() { return noopCtx; },
    addEventListener(ev, fn) { if (!listeners.has(ev)) listeners.set(ev, []); listeners.get(ev).push(fn); },
    removeEventListener() {},
    appendChild() {},
    focus() {},
    querySelector(sel) {
      if (sel === "#reconcile-chart-stage" && inner.includes("reconcile-chart-stage")) return chartStage;
      if (sel === "#reconcile-brush-stage" && inner.includes("reconcile-brush-stage")) return brushStage;
      if (sel === "#recon-kpi-strip") return kpiStrip;
      if (sel === "#recon-zoom-pill") return zoomPill;
      if (sel === "#recon-zoom-text") return zoomText;
      if (sel === ".recon-canvas") return mainCan;
      if (sel === ".recon-overlay") return overCan;
      if (sel === ".recon-brush-canvas") return brushCan;
      return null;
    },
    querySelectorAll() { return []; },
    get innerHTML() { return inner; },
    set innerHTML(v) { inner = String(v || ""); },
  };
  return el;
}
const mainCan = makeEl("recon-main");
const overCan = makeEl("recon-over");
const brushCan = makeEl("recon-brush");
const chartStage = makeEl("reconcile-chart-stage");
const brushStage = makeEl("reconcile-brush-stage");
const kpiStrip = makeEl("recon-kpi-strip");
const zoomPill = makeEl("recon-zoom-pill");
const zoomText = makeEl("recon-zoom-text");
const appEl = makeEl("app");
let domReadyCb = null;
const rafQueue = [];

const sandbox = {
  console,
  setTimeout: (fn, ms) => { const t = setTimeout(fn, ms); if (t && typeof t.unref === "function") t.unref(); return t; },
  clearTimeout,
  URL, URLSearchParams, performance: { now: () => Date.now() },
  navigator: { language: "zh-CN" },
  location: { href: "http://127.0.0.1:3499/?tab=reconcile&period=all", search: "?tab=reconcile&period=all", reload() {}, replace() {} },
  document: {
    readyState: "loading", hidden: false, activeElement: null,
    documentElement: { lang: "zh-CN", setAttribute() {} },
    body: makeEl("body"),
    getElementById(id) { return id === "app" ? appEl : null; },
    createElement(tag) { return makeEl(tag); },
    addEventListener(ev, fn) { if (ev === "DOMContentLoaded") domReadyCb = fn; },
    hasFocus() { return true; },
  },
  window: null,
  requestAnimationFrame(fn) { rafQueue.push(fn); return rafQueue.length; },
  cancelAnimationFrame() {},
  fetch: async (url) => ({
    ok: true,
    status: 200,
    json: async () => (String(url).includes("api/reconcile") ? reconPayload : dataPayload),
  }),
};
sandbox.window = sandbox;
sandbox.window.innerWidth = 1024;
sandbox.window.innerHeight = 768;
sandbox.window.devicePixelRatio = 1;
sandbox.window.scrollX = 0;
sandbox.window.scrollY = 0;
sandbox.window.scrollTo = () => {};
sandbox.window.addEventListener = () => {};
sandbox.window.removeEventListener = () => {};
sandbox.window.__BOOT_DATA__ = dataPayload;
sandbox.window.__BOOT_MS__ = 5;

const appSrc = fs.readFileSync("./static/app.js", "utf8");
vm.runInNewContext(appSrc, sandbox, { filename: "static/app.js" });
assert.ok(domReadyCb, "DOMContentLoaded handler should register");
domReadyCb();
await new Promise((r) => setTimeout(r, 60));
while (rafQueue.length) { const fn = rafQueue.shift(); fn(); }
assert.ok(appEl.innerHTML.includes("reconcile-page"), "Reconcile tab must render");
assert.ok(appEl.innerHTML.includes("prolite") && appEl.innerHTML.includes("recon-plan-"), "Plan selector must render prolite");
assert.ok(!appEl.innerHTML.includes("data-recon-limit="), "Single unified Codex pool must not render redundant limit-pool pills");
assert.ok(appEl.innerHTML.includes("reconcile-chart-stage"), "Stacked chart stage must render");
assert.ok(appEl.innerHTML.includes('data-recon-scale="active"') && appEl.innerHTML.includes('data-recon-scale="linear"'), "Reconcile chart must render idle-compression scale toggle");
assert.ok(appEl.innerHTML.includes("reconcile-brush-stage"), "Curtain brush stage must render");
assert.ok(typeof overCan.onpointermove === "function", "Chart hover handler must attach");
assert.ok(typeof brushCan.onpointerdown === "function", "Curtain brush drag handler must attach");

// Exercise hover tooltip & curtain drag without any runtime error
overCan.onpointermove({ clientX: 200, clientY: 80 });
overCan.onpointerleave();
brushCan.onpointerdown({ pointerType: "mouse", button: 0, clientX: 56, pointerId: 1 });
brushCan.onpointermove({ clientX: 160 });
brushCan.onpointerup({ pointerId: 1 });
assert.ok(kpiStrip.innerHTML.includes("recon-kpi"), "Curtain drag must recompute KPI strip live");

console.log("CODEX_V160_RECON_ALL_OK");
"""
                res_js = subprocess.run(
                    ["node", "--input-type=module", "-e", recon_js],
                    cwd=str(ROOT),
                    env=env_s,
                    capture_output=True,
                    text=True,
                    timeout=25,
                )
                self.assertEqual(res_js.returncode, 0, f"v1.6.0 service+UI VM test failed:\n{res_js.stdout}\n{res_js.stderr}")
                self.assertIn("CODEX_V160_RECON_ALL_OK", res_js.stdout)
            finally:
                self._restore_env(old_env)

    def test_v162_reconcile_noise_filter_unknown_merge_and_dual_selector(self) -> None:
        """Regression for v1.6.2: noise-pool filter, 3-tier unknown plan merge, 30d window, and dual pool+plan UI."""
        base_ms = 1_795_000_000_000
        rst_prolite = (base_ms // 1000) + 5 * 86400
        rst_pro = (base_ms // 1000) - 20 * 86400
        legacy_ms = base_ms - 180 * 86400_000  # 180d earlier -> no nearby known plan -> stays unknown

        quota_events = [
            # Legacy unattributable unknown (180 days before any known plan) -> must honestly stay unknown
            (legacy_ms, "codex", "", 10.0, 10080, (legacy_ms // 1000) + 500000, None, 0, 0, None, "primary"),
            (legacy_ms + 600_000, "codex", "", 15.0, 10080, (legacy_ms // 1000) + 500000, None, 0, 0, None, "primary"),
            # Historical pro window + Tier 2 same-day unknown Spark event -> Spark unknown merges into pro
            (base_ms - 25 * 86400_000, "codex", "pro", 10.0, 10080, rst_pro, None, 0, 0, None, "primary"),
            (base_ms - 25 * 86400_000 + 300_000, "codex", "pro", 16.0, 10080, rst_pro, None, 0, 0, None, "primary"),
            (base_ms - 25 * 86400_000 + 600_000, "codex_bengalfox", "", 5.0, 10080, rst_pro + 100, None, 0, 0, None, "primary"),
            (base_ms - 25 * 86400_000 + 900_000, "codex_bengalfox", "", 12.0, 10080, rst_pro + 100, None, 0, 0, None, "primary"),
            # Isolated 1-snapshot experimental noise pool (0 drops, 0 episodes) -> must be filtered out!
            (base_ms - 10 * 86400_000, "base_model_inference", "pro", 0.0, 10080, rst_pro + 9000, None, 0, 0, None, "primary"),
            # Free 30-day window (43200m) -> must classify as "30d", NOT "weekly"
            (base_ms - 8 * 86400_000, "codex", "free", 10.0, 43200, (base_ms // 1000) + 2_000_000, None, 0, 0, None, "primary"),
            (base_ms - 8 * 86400_000 + 600_000, "codex", "free", 20.0, 43200, (base_ms // 1000) + 2_000_000, None, 0, 0, None, "primary"),
            # Current prolite window: Tier 1 exact resets_at unknown + Tier 3 +-48h bracketed unknown -> both merge into prolite!
            (base_ms - 24 * 3600_000, "codex", "prolite", 10.0, 10080, rst_prolite, None, 0, 0, None, "primary"),
            (base_ms - 24 * 3600_000 + 300_000, "codex", "", 16.0, 10080, rst_prolite + 5, None, 0, 0, None, "primary"),  # Tier 1 exact rst
            (base_ms - 12 * 3600_000, "codex", "", 22.0, 10080, rst_prolite + 9000, None, 0, 0, None, "primary"),  # Tier 3 bracketed +-48h
            (base_ms, "codex", "prolite", 28.0, 10080, rst_prolite + 9000, None, 0, 0, None, "primary"),
        ]
        records_compact = [
            (base_ms - 24 * 3600_000 + 150_000, 12.0, 200_000, 1000, "gpt-6.3-astra", "primary", False),
            (base_ms - 12 * 3600_000 - 60_000, 12.0, 200_000, 1000, "gpt-6.3-astra", "primary", False),
            (base_ms - 60_000, 12.0, 200_000, 1000, "gpt-6.3-astra", "primary", False),
        ]
        recon = module.build_codex_reconciliation(
            quota_events=quota_events,
            records_compact=records_compact,
            source_labels={"primary": "本机"},
            cutoff_ms=None,
            end_ms_excl=None,
            now_ms=base_ms + 60_000,
        )
        pool_keys = [p["key"] for p in recon["pools"]]
        # 1) Auxiliary/noise pools (codex_bengalfox Spark & base_model_inference) are NOT split into separate pools
        self.assertNotIn("base_model_inference:pro", pool_keys)
        self.assertNotIn("codex_bengalfox:pro", pool_keys)
        self.assertNotIn("codex_bengalfox:unknown", pool_keys)
        self.assertTrue(all(p["limit_id"] == "codex" for p in recon["pools"]))
        # 2) Most recent active plan (prolite) is first; Tier 1 + Tier 3 unknown merged into prolite (4 snapshots)
        self.assertEqual(pool_keys[0], "codex:prolite")
        prolite_s = next(s for s in recon["series"] if s["key"] == "codex:prolite:weekly")
        self.assertEqual(prolite_s["snapshot_count"], 4)
        # 3) Legacy 180d-old unknown stays honestly separated as unknown
        self.assertIn("codex:unknown", pool_keys)
        # 4) 43200m free window labeled "30d"
        free_s = next(s for s in recon["series"] if s["pool_key"] == "codex:free")
        self.assertEqual(free_s["window"], "30d")

        # 5) Verify UI hides limit-pool pills when <=1 pool, renders plan <select>, and includes flicker-free cache
        ui_src = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn("limitGroups.length > 1", ui_src)
        self.assertIn("data-recon-plan", ui_src)
        self.assertIn("recon-plan-select", ui_src)
        self.assertIn("reconcileCache", ui_src)
        self.assertNotIn("正在只读回溯本地 Codex 额度变化记录", ui_src)

    def test_v163_recon_hist_binary_cache_parity_perms_and_self_healing(self) -> None:
        """Regression for v1.6.3: ReconHistStore binary C-array cache exact parity, 0600 perms, and self-healing."""
        import math as _math
        import stat as _stat

        tz_sig = module._current_tz_sig()
        base_ms = 1_785_000_000_000
        # Build HistColumnStore containing codex (standard + fast) and codex_bengalfox (spark) rows
        raw_rows = [
            ("s1", 1, base_ms + 10_000, "rh1", "gpt-6.3-astra", "gpt-6.3-astra", "high", "", "Codex", 50000, 40000, 0, 500, 100, None, "", None, "", None, 0, None, 0, []),
            ("s1", 2, base_ms + 40_000, "rh2", "gpt-6.2-sol", "gpt-6.2-sol", "high", "priority", "Codex", 40000, 30000, 0, 400, 80, None, "", None, "", None, 0, None, 0, []),
            ("s2", 1, base_ms + 70_000, "rh3", "gpt-5.3-codex-spark", "gpt-5.3-codex-spark", "", "", "Codex", 20000, 15000, 0, 200, 0, None, "", None, "", None, 0, None, 0, []),
            ("s2", 2, base_ms + 110_000, "rh4", "gpt-6.3-astra", "gpt-6.3-astra", "xhigh", "", "Codex", 60000, 50000, 0, 600, 120, None, "", None, "", None, 0, None, 0, []),
        ]
        validated = module._validate_packed_rows(raw_rows)
        assert validated is not None
        hc = module.HistColumnStore(capacity=4)
        seen_rids: set[str] = set()
        seen_fps: dict[int, Any] = {}
        tier_c: dict[str, str] = {}
        eff_c: dict[str, str] = {}
        price_c: dict[Any, Any] = {}
        hc.append_packed_rows(validated[:2], tz_sig, "primary", seen_rids, seen_fps, tier_cache=tier_c, eff_cache=eff_c, price_cache=price_c)
        hc.append_packed_rows(validated[2:], tz_sig, "src_peer1", seen_rids, seen_fps, tier_cache=tier_c, eff_cache=eff_c, price_cache=price_c)
        hc.finalize(seen_rids, seen_fps)

        # Build equivalent reference records_compact list directly from HistColumnStore
        fast_is = {i for i, t in enumerate(hc.tiers) if t in ("priority", "fast", "ultrafast")}
        ref_compact = [
            (
                hc.ts_ms[i],
                None if _math.isnan(hc.cost[i]) else hc.cost[i],
                hc.inp[i] + hc.cw[i] + hc.out[i],
                hc.out[i],
                hc.models[hc.mod_i[i]],
                hc.sources[hc.src_i[i]],
                hc.tier_i[i] in fast_is,
            )
            for i in range(len(hc))
        ]
        recent_extra = [
            (base_ms + 200_000, 1.25, 100_000, 500, "gpt-6.3-astra", "primary", False),
        ]

        rst_s = (base_ms // 1000) + 500_000
        quota_events = [
            (base_ms, "codex", "prolite", 10.0, 10080, rst_s, None, 0, 0, 100.0, "primary"),
            (base_ms + 50_000, "codex", "prolite", 15.0, 10080, rst_s, None, 0, 0, 100.0, "primary"),
            (base_ms + 120_000, "codex", "prolite", 22.0, 10080, rst_s, None, 0, 0, 95.0, "primary"),
            (base_ms + 220_000, "codex", "prolite", 27.0, 10080, rst_s, None, 0, 0, 95.0, "primary"),
            (base_ms + 50_000, "codex_bengalfox", "prolite", 5.0, 10080, rst_s + 200, None, 0, 0, None, "src_peer1"),
            (base_ms + 90_000, "codex_bengalfox", "prolite", 12.0, 10080, rst_s + 200, None, 0, 0, None, "src_peer1"),
        ]

        with tempfile.TemporaryDirectory() as td:
            bin_path = Path(td) / "sub" / f"reconcile-hist-v{module.CACHE_VERSION}.bin"
            rh = module.ReconHistStore.from_hist_col(hc)
            self.assertTrue(rh.save(bin_path, "deadbeef1234"))
            if os.name == "posix":
                self.assertEqual(_stat.S_IMODE(bin_path.stat().st_mode), 0o600)
                self.assertEqual(_stat.S_IMODE(bin_path.parent.stat().st_mode), 0o700)

            # Wrong hash returns None; correct hash loads cleanly
            self.assertIsNone(module.ReconHistStore.load(bin_path, "wronghash"))
            rh_loaded = module.ReconHistStore.load(bin_path, "deadbeef1234")
            self.assertIsNotNone(rh_loaded)

            # Exact parity between (records_compact=ref_compact+recent_extra, hist_store=None)
            # and (records_compact=recent_extra, hist_store=rh_loaded)
            res_ref = module.build_codex_reconciliation(
                quota_events=quota_events,
                records_compact=sorted(ref_compact + recent_extra, key=lambda x: x[0]),
                source_labels={"primary": "本机", "src_peer1": "Peer"},
                cutoff_ms=None,
                end_ms_excl=None,
                now_ms=base_ms + 300_000,
                hist_store=None,
            )
            res_bin = module.build_codex_reconciliation(
                quota_events=quota_events,
                records_compact=recent_extra,
                source_labels={"primary": "本机", "src_peer1": "Peer"},
                cutoff_ms=None,
                end_ms_excl=None,
                now_ms=base_ms + 300_000,
                hist_store=rh_loaded,
            )
            self.assertEqual(res_bin, res_ref)

            # Corrupt / truncated file self-heals by returning None
            bin_path.write_bytes(bin_path.read_bytes()[:24])
            self.assertIsNone(module.ReconHistStore.load(bin_path, "deadbeef1234"))

    def test_v168_contiguous_subscription_era_splitting(self) -> None:
        """Regression for v1.6.8: split non-contiguous eras of same plan when interrupted by another plan or >14d gap."""
        # Era 1: prolite on Day 0..1 -> pro on Day 10..20 -> Era 2: prolite on Day 30..31 -> plus on Day 36 -> Era 3: prolite on Day 40..41
        # Also test same-day dual-account overlap (pro + free on Day 12) does NOT shatter pro into micro-eras!
        d0 = 1_780_000_000_000
        DAY = 86_400_000
        quota_events = [
            # Era 1: prolite
            (d0 + 0 * DAY, "codex", "prolite", 10.0, 10080, (d0 // 1000) + 5 * 86400, None, 0, 0, None, "primary"),
            (d0 + 1 * DAY, "codex", "prolite", 20.0, 10080, (d0 // 1000) + 5 * 86400, None, 0, 0, None, "primary"),
            # Intervening pro era (with same-day free overlap on Day 12 -> must stay 1 single pro era!)
            (d0 + 10 * DAY, "codex", "pro", 10.0, 10080, (d0 // 1000) + 17 * 86400, None, 0, 0, None, "primary"),
            (d0 + 12 * DAY, "codex", "pro", 18.0, 10080, (d0 // 1000) + 17 * 86400, None, 0, 0, None, "primary"),
            (d0 + 12 * DAY + 3600_000, "codex", "free", 5.0, 43200, (d0 // 1000) + 42 * 86400, None, 0, 0, None, "primary"),
            (d0 + 12 * DAY + 7200_000, "codex", "free", 10.0, 43200, (d0 // 1000) + 42 * 86400, None, 0, 0, None, "primary"),
            (d0 + 13 * DAY, "codex", "pro", 26.0, 10080, (d0 // 1000) + 17 * 86400, None, 0, 0, None, "primary"),
            # Era 2: prolite (after >14d gap + intervening pro)
            (d0 + 30 * DAY, "codex", "prolite", 10.0, 10080, (d0 // 1000) + 37 * 86400, None, 0, 0, None, "primary"),
            (d0 + 31 * DAY, "codex", "prolite", 20.0, 10080, (d0 // 1000) + 37 * 86400, None, 0, 0, None, "primary"),
            # Intervening plus (6-day gap with plus strictly inside -> splits Era 2 from Era 3!)
            (d0 + 35 * DAY, "codex", "plus", 10.0, 10080, (d0 // 1000) + 42 * 86400, None, 0, 0, None, "primary"),
            (d0 + 36 * DAY, "codex", "plus", 25.0, 10080, (d0 // 1000) + 42 * 86400, None, 0, 0, None, "primary"),
            # Era 3: newest prolite
            (d0 + 40 * DAY, "codex", "prolite", 10.0, 10080, (d0 // 1000) + 47 * 86400, None, 0, 0, None, "primary"),
            (d0 + 41 * DAY, "codex", "prolite", 20.0, 10080, (d0 // 1000) + 47 * 86400, None, 0, 0, None, "primary"),
        ]
        records_compact = [
            (d0 + 12 * 3600_000, 50.0, 500_000, 5000, "gpt-6.3-astra", "primary", False),   # Era 1: $50 / 10% = $500 full
            (d0 + 30 * DAY + 12 * 3600_000, 60.0, 600_000, 6000, "gpt-6.3-astra", "primary", False),  # Era 2: $60 / 10% = $600 full
            (d0 + 40 * DAY + 12 * 3600_000, 100.0, 1_000_000, 10000, "gpt-6.3-astra", "primary", False),  # Era 3: $100 / 10% = $1000 full
        ]
        recon = module.build_codex_reconciliation(
            quota_events=quota_events,
            records_compact=records_compact,
            source_labels={"primary": "本机"},
            cutoff_ms=None,
            end_ms_excl=None,
            now_ms=d0 + 42 * DAY,
        )
        prolite_pools = [p for p in recon["pools"] if p["plan_type"] == "prolite"]
        pro_pools = [p for p in recon["pools"] if p["plan_type"] == "pro"]
        plus_pools = [p for p in recon["pools"] if p["plan_type"] == "plus"]
        # 1) prolite split cleanly into 3 eras (newest first!), each with its own unmixed full-window quota!
        self.assertEqual(len(prolite_pools), 3)
        self.assertEqual(recon["pools"][0]["key"], prolite_pools[0]["key"])
        prolite_series = [s for s in recon["series"] if s["plan_type"] == "prolite"]
        self.assertEqual([round(s["est_full_window_cost"]) for s in prolite_series], [1000, 600, 500])
        # 2) Same-day dual-account overlap on Day 12 did NOT shatter pro into multiple eras (still 1 clean pool_key)
        self.assertEqual(len(pro_pools), 1)
        self.assertEqual(pro_pools[0]["key"], "codex:pro")
        self.assertEqual(len(plus_pools), 1)
        self.assertEqual(plus_pools[0]["key"], "codex:plus")

    def test_v169_flattened_timestamp_recovery_and_resets_in_seconds(self) -> None:
        """Regression for v1.6.9: recover filename timestamps + resets_in_seconds on flattened historical rollouts."""
        from datetime import datetime as _dt

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1) Corrupted 2025 rollout: every line stamped to 2026-05-03T08:41:14.000Z, using legacy resets_in_seconds
            bad_ts = "2026-05-03T08:41:14.000Z"
            f_flat = tmp_dir / "rollout-2025-09-28T20-09-50-00000000-0000-7000-8000-000000000001.jsonl"
            lines_flat = [
                json.dumps({"timestamp": bad_ts, "type": "session_meta", "payload": {"id": "sess-flat-1", "originator": "codex_vscode"}}),
                json.dumps({"timestamp": bad_ts, "type": "turn_context", "payload": {"model": "gpt-5-codex"}}),
                json.dumps({"timestamp": bad_ts, "type": "response_item", "payload": {"type": "message", "role": "user"}}),
                json.dumps({"timestamp": bad_ts, "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m1"}}),
                json.dumps({
                    "timestamp": bad_ts,
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 10_000, "cached_input_tokens": 0, "output_tokens": 500, "reasoning_output_tokens": 0, "total_tokens": 10_500},
                            "last_token_usage": {"input_tokens": 10_000, "cached_input_tokens": 0, "output_tokens": 500, "reasoning_output_tokens": 0, "total_tokens": 10_500},
                        },
                        "rate_limits": {
                            "primary": {"used_percent": 20, "window_minutes": 299, "resets_in_seconds": 3000},
                            "secondary": {"used_percent": 7, "window_minutes": 10079, "resets_in_seconds": 590_000},
                        },
                    },
                }),
                json.dumps({"timestamp": bad_ts, "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m2"}}),
                json.dumps({
                    "timestamp": bad_ts,
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 25_000, "cached_input_tokens": 5_000, "output_tokens": 1_500, "reasoning_output_tokens": 0, "total_tokens": 26_500},
                            "last_token_usage": {"input_tokens": 15_000, "cached_input_tokens": 5_000, "output_tokens": 1_000, "reasoning_output_tokens": 0, "total_tokens": 16_000},
                        },
                        "rate_limits": {
                            "primary": {"used_percent": 22, "window_minutes": 299, "resets_in_seconds": 2700},
                            "secondary": {"used_percent": 9, "window_minutes": 10079, "resets_in_seconds": 589_700},
                        },
                    },
                }),
            ]
            f_flat.write_text("\n".join(lines_flat) + "\n", encoding="utf-8")

            expected_base_ms = int(round(_dt(2025, 9, 28, 20, 9, 50).timestamp() * 1000.0))
            recs, quotas = module.parse_rollout_file(f_flat)
            self.assertEqual(len(recs), 2)
            # First turn at filename ts, second turn +300s from resets_in_seconds delta (590000 - 589700)
            self.assertEqual(recs[0]["ts_ms"], expected_base_ms)
            self.assertEqual(recs[1]["ts_ms"], expected_base_ms + 300_000)
            # Flattened bogus timing anchors must be cleared
            self.assertIsNone(recs[0]["prev_boundary_ms"])
            self.assertIsNone(recs[0]["rollout_first_item_ms"])
            # Quotas timestamp & resets_at recovered to 2025
            self.assertIn("codex", quotas)
            self.assertEqual(quotas["codex"]["ts_ms"], expected_base_ms + 300_000)
            self.assertEqual(quotas["codex"]["secondary"]["resets_at"], int(round((expected_base_ms + 300_000) / 1000.0)) + 589_700)

            q_evs = module._extract_quota_transitions_from_file(f_flat, is_zst=False)
            self.assertEqual(len(q_evs), 2)
            self.assertEqual(q_evs[0][0], expected_base_ms)
            self.assertEqual(q_evs[1][0], expected_base_ms + 300_000)
            # Both transitions share the EXACT same reconstructed weekly resets_at!
            self.assertEqual(q_evs[0][8], q_evs[1][8])
            self.assertEqual(q_evs[0][8], int(round(expected_base_ms / 1000.0)) + 590_000)

            # 2) Normal session resumed 5 days later (Line 1 matches filename -> MUST NOT be remapped!)
            f_norm = tmp_dir / "rollout-2026-06-01T10-00-00-00000000-0000-7000-8000-000000000002.jsonl"
            t_start = _dt(2026, 6, 1, 10, 0, 5).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            t_later = _dt(2026, 6, 6, 10, 0, 5).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            lines_norm = [
                json.dumps({"timestamp": t_start, "type": "session_meta", "payload": {"id": "sess-norm-1"}}),
                json.dumps({"timestamp": t_later, "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m3"}}),
                json.dumps({
                    "timestamp": t_later,
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 5_000, "cached_input_tokens": 0, "output_tokens": 200, "reasoning_output_tokens": 0, "total_tokens": 5_200},
                            "last_token_usage": {"input_tokens": 5_000, "cached_input_tokens": 0, "output_tokens": 200, "reasoning_output_tokens": 0, "total_tokens": 5_200},
                        },
                        "rate_limits": {"primary": {"used_percent": 10, "window_minutes": 300, "resets_at": 1780747205}, "plan_type": "pro"},
                    },
                }),
            ]
            f_norm.write_text("\n".join(lines_norm) + "\n", encoding="utf-8")
            recs_n, _ = module.parse_rollout_file(f_norm)
            self.assertEqual(len(recs_n), 1)
            self.assertEqual(recs_n[0]["ts_ms"], module.parse_iso_ms(t_later))
            q_evs_n = module._extract_quota_transitions_from_file(f_norm, is_zst=False)
            self.assertEqual(len(q_evs_n), 1)
            self.assertEqual(q_evs_n[0][0], module.parse_iso_ms(t_later))

    def test_v170_fork_subagent_replay_prefix_stripping(self) -> None:
        """Regression for v1.7.0: strip Fork/Subagent opening ancestor replay bursts in parser & quota extractor."""
        from datetime import datetime as _dt

        def _iso(ms: int) -> str:
            return _dt.fromtimestamp(ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            t0 = int(_dt(2026, 7, 31, 4, 25, 19, tzinfo=timezone.utc).timestamp() * 1000)
            old_rst = int(_dt(2026, 7, 19, 19, 0, 0, tzinfo=timezone.utc).timestamp())
            cur_rst = int(_dt(2026, 8, 5, 5, 0, 0, tzinfo=timezone.utc).timestamp())

            # 1) Nested forked subagent with ancestor session_meta + 2 replayed turns in +0..+125ms
            #    + pre-rollback duplicate token_count at +1500ms + 2 genuine child turns at +11s and +20s
            f_sub = tmp_dir / "rollout-2026-07-31T12-25-19-00000000-0000-7000-8000-000000000010.jsonl"
            lines_sub = [
                json.dumps({"timestamp": _iso(t0), "type": "session_meta", "payload": {"id": "child-sub-1", "forked_from_id": "parent-1"}}),
                json.dumps({"timestamp": _iso(t0 + 1), "type": "session_meta", "payload": {"id": "parent-1", "forked_from_id": "grand-1"}}),
                json.dumps({"timestamp": _iso(t0 + 2), "type": "session_meta", "payload": {"id": "grand-1"}}),
                json.dumps({"timestamp": _iso(t0 + 5), "type": "turn_context", "payload": {"model": "gpt-5.4", "service_tier": "priority", "effort": "high"}}),
                json.dumps({"timestamp": _iso(t0 + 10), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "anc_m1"}}),
                json.dumps({
                    "timestamp": _iso(t0 + 20),
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 100_000, "cached_input_tokens": 80_000, "output_tokens": 2_000, "reasoning_output_tokens": 500, "total_tokens": 102_000},
                            "last_token_usage": {"input_tokens": 100_000, "cached_input_tokens": 80_000, "output_tokens": 2_000, "reasoning_output_tokens": 500, "total_tokens": 102_000},
                        },
                        "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 31.0, "window_minutes": 10080, "resets_at": old_rst}},
                    },
                }),
                json.dumps({"timestamp": _iso(t0 + 80), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "anc_m2"}}),
                json.dumps({
                    "timestamp": _iso(t0 + 125),
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 500_000, "cached_input_tokens": 450_000, "output_tokens": 10_000, "reasoning_output_tokens": 2_000, "total_tokens": 510_000},
                            "last_token_usage": {"input_tokens": 400_000, "cached_input_tokens": 370_000, "output_tokens": 8_000, "reasoning_output_tokens": 1_500, "total_tokens": 408_000},
                        },
                        "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 90.0, "window_minutes": 10080, "resets_at": cur_rst}},
                    },
                }),
                # Pre-rollback duplicate flush (identical cumulative total_tokens=510_000, rl=null)
                json.dumps({
                    "timestamp": _iso(t0 + 1_500),
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 500_000, "cached_input_tokens": 450_000, "output_tokens": 10_000, "reasoning_output_tokens": 2_000, "total_tokens": 510_000},
                            "last_token_usage": {"input_tokens": 400_000, "cached_input_tokens": 370_000, "output_tokens": 8_000, "reasoning_output_tokens": 1_500, "total_tokens": 408_000},
                        },
                        "rate_limits": None,
                    },
                }),
                # Genuine child turn 1 (inherits model=gpt-5.4, service_tier=priority without new turn_context!)
                json.dumps({"timestamp": _iso(t0 + 5_000), "type": "event_msg", "payload": {"type": "task_started"}}),
                json.dumps({"timestamp": _iso(t0 + 7_500), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "child_m1"}}),
                json.dumps({
                    "timestamp": _iso(t0 + 11_600),
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 528_000, "cached_input_tokens": 470_000, "output_tokens": 10_700, "reasoning_output_tokens": 2_100, "total_tokens": 538_700},
                            "last_token_usage": {"input_tokens": 28_000, "cached_input_tokens": 20_000, "output_tokens": 700, "reasoning_output_tokens": 100, "total_tokens": 28_700},
                        },
                        "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 91.0, "window_minutes": 10080, "resets_at": cur_rst}},
                    },
                }),
                # Genuine child turn 2 (using total_token_usage delta fallback without last_token_usage!)
                json.dumps({"timestamp": _iso(t0 + 20_000), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "child_m2"}}),
                json.dumps({
                    "timestamp": _iso(t0 + 21_000),
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 548_000, "cached_input_tokens": 485_000, "output_tokens": 11_200, "reasoning_output_tokens": 2_200, "total_tokens": 559_200},
                        },
                        "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 92.0, "window_minutes": 10080, "resets_at": cur_rst}},
                    },
                }),
            ]
            f_sub.write_text("\n".join(lines_sub) + "\n", encoding="utf-8")

            recs, quotas = module.parse_rollout_file(f_sub)
            self.assertEqual(len(recs), 2)
            # Own thread_id preserved (NOT clobbered by grand-1!)
            self.assertEqual(recs[0]["thread_id"], "child-sub-1")
            # Inherited model/tier/effort from replay turn_context preserved!
            self.assertEqual(recs[0]["raw_model"], "gpt-5.4")
            self.assertEqual(recs[0]["service_tier"], "priority")
            self.assertEqual(recs[0]["effort"], "high")
            # Exact child deltas only (28_000 and 20_000, NOT 100_000 / 400_000 replayed!)
            self.assertEqual([r["input_total"] for r in recs], [28_000, 20_000])
            self.assertEqual([r["output"] for r in recs], [700, 500])
            # Child turn 1 TTFT boundary preserved from task_started (+5_000) and assistant item (+7_500)
            self.assertEqual(recs[0]["prev_boundary_ms"], t0 + 5_000)
            self.assertEqual(recs[0]["rollout_last_item_done_ms"], t0 + 7_500)
            # Ancestor stale item_ids NOT leaked into child turn 1
            self.assertEqual(recs[0]["item_ids"], ["child_m1"])
            # Quota transitions skip stale 31% old_rst & replayed 90%, keeping only child's 91% and 92%
            q_evs = module._extract_quota_transitions_from_file(f_sub, is_zst=False)
            self.assertEqual(len(q_evs), 2)
            self.assertEqual([e[3] for e in q_evs], [91.0, 92.0])
            self.assertTrue(all(e[5] == cur_rst for e in q_evs))

            # 2) Forked session WITHOUT ancestor session_meta: 3 replayed turns at +0/+1/+2ms + 1 child turn at +27s
            f_noanc = tmp_dir / "rollout-2026-08-17T01-00-04-00000000-0000-7000-8000-000000000011.jsonl"
            t1 = int(_dt(2026, 8, 17, 1, 0, 4, tzinfo=timezone.utc).timestamp() * 1000)
            lines_noanc = [
                json.dumps({"timestamp": _iso(t1), "type": "session_meta", "payload": {"id": "child-noanc", "forked_from_id": "parent-noanc"}}),
                json.dumps({"timestamp": _iso(t1), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "p1"}}),
                json.dumps({"timestamp": _iso(t1 + 1), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 15_000, "cached_input_tokens": 0, "output_tokens": 500, "total_tokens": 15_500}, "last_token_usage": {"input_tokens": 15_000, "cached_input_tokens": 0, "output_tokens": 500, "total_tokens": 15_500}}, "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 5.0, "window_minutes": 10080, "resets_at": old_rst}}}}),
                json.dumps({"timestamp": _iso(t1 + 1), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "p2"}}),
                json.dumps({"timestamp": _iso(t1 + 2), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 50_000, "cached_input_tokens": 0, "output_tokens": 1_000, "total_tokens": 51_000}, "last_token_usage": {"input_tokens": 35_000, "cached_input_tokens": 0, "output_tokens": 500, "total_tokens": 35_500}}, "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 10.0, "window_minutes": 10080, "resets_at": old_rst}}}}),
                json.dumps({"timestamp": _iso(t1 + 25_000), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "c1"}}),
                json.dumps({"timestamp": _iso(t1 + 27_500), "type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 80_000, "cached_input_tokens": 40_000, "output_tokens": 1_500, "total_tokens": 81_500}, "last_token_usage": {"input_tokens": 30_000, "cached_input_tokens": 40_000, "output_tokens": 500, "total_tokens": 30_500}}, "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 12.0, "window_minutes": 10080, "resets_at": cur_rst}}}}),
            ]
            f_noanc.write_text("\n".join(lines_noanc) + "\n", encoding="utf-8")
            recs2, _ = module.parse_rollout_file(f_noanc)
            self.assertEqual(len(recs2), 1)
            self.assertEqual(recs2[0]["input_total"], 30_000)
            q_evs2 = module._extract_quota_transitions_from_file(f_noanc, is_zst=False)
            self.assertEqual(len(q_evs2), 1)
            self.assertEqual(q_evs2[0][3], 12.0)

    def test_v171_quota_stale_and_transient_zero_glitch_filtering(self) -> None:
        """Regression for v1.7.1: filter stale expired snapshots and transient A->0%->A glitches while preserving real resets."""
        base = 1_783_500_000_000  # 2026-07-08
        DAY_S = 86_400
        MIN_MS = 60_000
        rst_old = (base // 1000) - 5 * DAY_S  # already expired 5 days ago -> stale!
        rst_w1 = (base // 1000) + 2 * DAY_S   # active window 1
        rst_glitch = (base // 1000) + 7 * DAY_S  # phantom 0% (now+7d)
        rst_w2 = (base // 1000) + 8 * DAY_S   # genuine OAI manual reset!
        rst_w3 = (base // 1000) + 11 * DAY_S  # fresh current tail window at 0% (must NOT be dropped!)

        quota_events = [
            # Active window 1 climbing 70% -> 74% -> [phantom 0% glitch] -> 74% -> [stale expired] -> 80%
            (base + 0 * MIN_MS, "codex", "pro", None, 0, 0, 70.0, 10080, rst_w1, None, "primary"),
            (base + 5 * MIN_MS, "codex", "pro", None, 0, 0, 74.0, 10080, rst_w1, None, "primary"),
            # Transient 0% glitch 1 second later!
            (base + 5 * MIN_MS + 1_000, "codex", "pro", None, 0, 0, 0.0, 10080, rst_glitch, None, "primary"),
            # Immediate bounce back to same rst_w1 at 74%
            (base + 5 * MIN_MS + 2_000, "codex", "pro", None, 0, 0, 74.0, 10080, rst_w1, None, "primary"),
            # Expired stale snapshot (ts > rst_old + 1h)
            (base + 10 * MIN_MS, "codex", "pro", None, 0, 0, 50.0, 10080, rst_old, None, "primary"),
            (base + 15 * MIN_MS, "codex", "pro", None, 0, 0, 80.0, 10080, rst_w1, None, "primary"),
            # Genuine OAI manual reset to rst_w2 (0% -> [1 stale flush of old rst_w1 at 100%] -> 0% -> 10%)
            (base + 60 * MIN_MS, "codex", "pro", None, 0, 0, 0.0, 10080, rst_w2, None, "primary"),
            (base + 65 * MIN_MS, "codex", "pro", None, 0, 0, 100.0, 10080, rst_w1, None, "primary"),
            (base + 70 * MIN_MS, "codex", "pro", None, 0, 0, 10.0, 10080, rst_w2, None, "primary"),
            # Genuine brand-new reset at the very end sitting at 0% (MUST be preserved!)
            (base + 180 * MIN_MS, "codex", "pro", None, 0, 0, 0.0, 10080, rst_w3, None, "primary"),
        ]
        records_compact = [
            (base + 3 * MIN_MS, 20.0, 200_000, 2000, "gpt-5.4", "primary", False),
            (base + 12 * MIN_MS, 30.0, 300_000, 3000, "gpt-5.4", "primary", False),
            (base + 68 * MIN_MS, 50.0, 500_000, 5000, "gpt-5.4", "primary", False),
        ]
        recon = module.build_codex_reconciliation(
            quota_events=quota_events,
            records_compact=records_compact,
            source_labels={"primary": "本机"},
            cutoff_ms=None,
            end_ms_excl=None,
            now_ms=base + 200 * MIN_MS,
        )
        pro_weekly = [s for s in recon["series"] if s["plan_type"] == "pro" and s["window"] == "weekly"][0]
        # Exactly 3 clean windows (w1, w2, w3) and 2 genuine resets (NOT 6 windows / 5 resets!)
        self.assertEqual(pro_weekly["window_count"], 3)
        self.assertEqual(pro_weekly["reset_count"], 2)
        # Total drop = (80 - 70) + (10 - 0) = 20% (NOT +74% or +100% fake drops!)
        self.assertAlmostEqual(pro_weekly["total_drop_pct"], 20.0, places=1)
        # Tail freshly-reset 0% window preserved (remaining = 100%)
        self.assertAlmostEqual(pro_weekly["current_rem_pct"], 100.0, places=1)
        self.assertEqual(pro_weekly["current_resets_at"], rst_w3)

    def test_v176_compaction_sq_done_and_short_tail_speed_guards(self) -> None:
        """Regression for v1.7.6: compaction exclusion, truncated sq_done/done_ms recovery, short-tail & buffered-reasoning guards, and 4-way parity."""
        tz_sig = module._current_tz_sig()
        base_ms = 1_798_300_000_000

        # 1) Parser: server-side compacted (large line with ordinal) & context_compacted mark preceding turn as is_compaction
        with tempfile.TemporaryDirectory() as tmp_str:
            p = Path(tmp_str) / "rollout-compact.jsonl"
            big_pad = "x" * 120_000  # exercises fast-path without json.loads
            lines = [
                json.dumps({"timestamp": _iso_ms(base_ms), "type": "session_meta", "payload": {"id": "sess-cmp", "originator": "Codex Desktop"}}),
                json.dumps({"timestamp": _iso_ms(base_ms + 10), "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "service_tier": "priority"}}),
                json.dumps({"timestamp": _iso_ms(base_ms + 1_000), "type": "response_item", "payload": {"type": "custom_tool_call_output", "id": "ctco_0"}}),
                # Compaction summary turn: no assistant items, 6246 output tokens, followed 9ms later by huge compacted event
                json.dumps({
                    "timestamp": _iso_ms(base_ms + 13_526),
                    "type": "token_usage_record",
                    "payload": {
                        "thread_id": "sess-cmp",
                        "response_id": "resp_compact_1",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 460_000, "cached_input_tokens": 450_000, "output_tokens": 6_246, "reasoning_output_tokens": 0},
                    },
                }),
                '{"timestamp":"' + _iso_ms(base_ms + 13_535) + '","ordinal":76679,"type":"compacted","payload":{"message":"","replacement_history":["' + big_pad + '"]}}',
                # Subsequent normal turn after compaction MUST NOT be marked as compaction
                json.dumps({"timestamp": _iso_ms(base_ms + 15_500), "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": base_ms + 15_000, "completed_at_ms": base_ms + 15_500, "item": {"type": "AgentMessage", "id": "msg_after"}}}),
                json.dumps({"timestamp": _iso_ms(base_ms + 17_000), "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "msg_after"}}),
                json.dumps({
                    "timestamp": _iso_ms(base_ms + 17_010),
                    "type": "token_usage_record",
                    "payload": {
                        "thread_id": "sess-cmp",
                        "response_id": "resp_normal_after",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 100_000, "cached_input_tokens": 90_000, "output_tokens": 120, "reasoning_output_tokens": 0},
                    },
                }),
                # Second compaction via event_msg context_compacted
                json.dumps({
                    "timestamp": _iso_ms(base_ms + 30_000),
                    "type": "token_usage_record",
                    "payload": {
                        "thread_id": "sess-cmp",
                        "response_id": "resp_compact_2",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 450_000, "cached_input_tokens": 440_000, "output_tokens": 4_000, "reasoning_output_tokens": 0},
                    },
                }),
                json.dumps({"timestamp": _iso_ms(base_ms + 30_015), "type": "event_msg", "payload": {"type": "context_compacted"}}),
            ]
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            recs, _ = module.parse_rollout_file(p)
            self.assertEqual(len(recs), 3)
            self.assertTrue(recs[0]["is_compaction"])
            self.assertFalse(recs[1]["is_compaction"])
            self.assertTrue(recs[2]["is_compaction"])

            # Packed flags bit 4 preserved
            packed = module._pack_raw_records(recs)
            self.assertEqual(packed[0][21] & 4, 4)
            self.assertEqual(packed[1][21] & 4, 0)
            self.assertEqual(packed[2][21] & 4, 4)

            # Enrich compaction: keeps tokens & cost, excludes speed & ignores stray SQLite span
            stray_sq = {"send_ms": base_ms + 1_000, "first_item_ms": base_ms + 2_000, "first_item_type": "message", "done_ms": base_ms + 13_526}
            en_cmp = module.enrich_record(recs[0], stray_sq, tz_sig=tz_sig)
            self.assertEqual(en_cmp["output"], 6_246)
            self.assertGreater(en_cmp["cost"], 0.0)
            self.assertEqual(en_cmp["speed"], 0.0)
            self.assertEqual(en_cmp["speed_kind"], "none")
            self.assertEqual(en_cmp["decode_ms"], 0)
            self.assertEqual(en_cmp["duration_ms"], 0)
            self.assertEqual(en_cmp["timing_source"], "none")

            # Legacy token_count arriving right AFTER compacted is also tagged is_compaction
            p_leg = Path(tmp_str) / "rollout-compact-legacy.jsonl"
            leg_lines = [
                json.dumps({"timestamp": _iso_ms(base_ms), "type": "session_meta", "payload": {"id": "sess-cmp-leg"}}),
                json.dumps({"timestamp": _iso_ms(base_ms + 10), "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}}),
                json.dumps({"timestamp": _iso_ms(base_ms + 10_000), "type": "compacted", "payload": {"message": ""}}),
                json.dumps({
                    "timestamp": _iso_ms(base_ms + 10_012),
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 460_000, "cached_input_tokens": 450_000, "output_tokens": 5_000, "total_tokens": 465_000},
                            "last_token_usage": {"input_tokens": 460_000, "cached_input_tokens": 450_000, "output_tokens": 5_000, "total_tokens": 465_000},
                        },
                    },
                }),
            ]
            p_leg.write_text("\n".join(leg_lines) + "\n", encoding="utf-8")
            leg_recs, _ = module.parse_rollout_file(p_leg)
            self.assertEqual(len(leg_recs), 1)
            self.assertTrue(leg_recs[0]["is_compaction"])

        # 2) Truncated sq_done & rollout done_ms (269.0 tps bug -> 72.0 tps)
        raw_trunc = {
            "thread_id": "t-trunc",
            "step": 1,
            "ts_ms": base_ms + 12_785,
            "response_id": "resp_trunc",
            "model": "gpt-6.3-astra",
            "raw_model": "gpt-6.3-astra",
            "effort": "xhigh",
            "service_tier": "priority",
            "originator": "Codex Desktop",
            "input_total": 204_186,
            "cache_read": 203_230,
            "cache_write": 0,
            "output": 768,
            "reasoning_tokens": 95,
            "prev_boundary_ms": base_ms,
            "prev_boundary_kind": "custom_tool_call_output",
            "rollout_first_item_ms": base_ms + 2_119,
            "rollout_first_item_type": "reasoning",
            "rollout_first_msg_ms": None,
            "rollout_reasoning_ms": 2_852,
            "rollout_last_item_done_ms": base_ms + 4_974,
            "has_tool_call": False,
            "has_message": False,
            "is_compaction": False,
            "item_ids": ["rs_1"],
        }
        sq_trunc = {
            "send_ms": base_ms,
            "first_item_ms": base_ms + 2_119,
            "first_item_type": "reasoning",
            "first_msg_ms": None,
            "reasoning_ms": 2_852,
            "last_item_done_ms": base_ms + 4_974,
            "exec_ms": None,
            "done_ms": base_ms + 4_974,
            "resp_id": "",
            "service_tier": "priority",
            "effort": "xhigh",
        }
        en_sq_trunc = module.enrich_record(raw_trunc, sq_trunc, tz_sig=tz_sig)
        self.assertEqual(en_sq_trunc["timing_source"], "sqlite_log")
        self.assertEqual(en_sq_trunc["decode_ms"], 10_666)
        self.assertAlmostEqual(en_sq_trunc["speed"], 72.0, places=1)
        self.assertEqual(en_sq_trunc["speed_kind"], "decode")

        # Same turn without SQLite (rollout-only) must ALSO recover full ts_ms decode window
        en_rl_trunc = module.enrich_record(raw_trunc, None, tz_sig=tz_sig)
        self.assertEqual(en_rl_trunc["timing_source"], "rollout")
        self.assertEqual(en_rl_trunc["decode_ms"], 10_666)
        self.assertAlmostEqual(en_rl_trunc["speed"], 72.0, places=1)
        self.assertEqual(en_rl_trunc["speed_kind"], "decode")

        # Control: explicit exec_ms on a legitimate fast tool call MUST keep exec_ms (not stretched to ts_ms)
        sq_explicit = dict(sq_trunc, exec_ms=base_ms + 11_800, done_ms=base_ms + 11_800)
        raw_explicit = dict(raw_trunc, has_tool_call=True, rollout_last_item_done_ms=base_ms + 11_800)
        en_exp = module.enrich_record(raw_explicit, sq_explicit, tz_sig=tz_sig)
        self.assertEqual(en_exp["duration_ms"], 11_800)
        self.assertEqual(en_exp["decode_ms"], 9_681)

        # 3) Short-tail & buffered-reasoning guards + 4-way exact parity across all enrichment paths
        def _mk_raw(step: int, out_t: int, reas_t: int, ttft: int, dec: int, thk: int, fi: str, is_cmp: bool = False) -> dict[str, object]:
            ts = base_ms + step * 30_000
            send = ts - (ttft + dec)
            return {
                "thread_id": "s-par",
                "step": step,
                "ts_ms": ts,
                "response_id": f"r-par-{step}",
                "model": "gpt-6.3-astra",
                "raw_model": "gpt-6.3-astra",
                "effort": "xhigh",
                "service_tier": "priority",
                "originator": "Codex Desktop",
                "input_total": 50_000,
                "cache_read": 48_000,
                "cache_write": 0,
                "output": out_t,
                "reasoning_tokens": reas_t,
                "prev_boundary_ms": send,
                "prev_boundary_kind": "user_msg",
                "rollout_first_item_ms": (send + ttft) if ttft > 0 else None,
                "rollout_first_item_type": fi,
                "rollout_first_msg_ms": (send + ttft) if fi == "message" else None,
                "rollout_reasoning_ms": thk,
                "rollout_last_item_done_ms": ts,
                "has_tool_call": not is_cmp,
                "has_message": fi == "message",
                "is_compaction": is_cmp,
                "item_ids": [],
            }

        parity_raws = [
            raw_trunc,                                                 # 0: rollout done_ms recovery -> decode (72.0)
            _mk_raw(2, 82, 8, 2500, 577, 2, "reasoning"),              # 1: decode_ms < 800 -> e2e
            _mk_raw(3, 25, 0, 1500, 900, 0, "message"),                # 2: output < 30 -> e2e
            _mk_raw(4, 160, 56, 3400, 1135, 304, "reasoning"),         # 3: buffered reasoning burst (184 tps) -> e2e
            _mk_raw(5, 114, 38, 3818, 901, 81, "reasoning"),           # 4: buffered reasoning flush (<=100ms) -> e2e
            _mk_raw(6, 189, 0, 2975, 1747, 0, "message"),              # 5: genuine fast-mode burst -> decode (108.2)
            _mk_raw(7, 160, 64, 2000, 1920, 960, "reasoning"),         # 6: steady reasoning (66.7 tps, >=150 tok) -> decode (83.3)
            _mk_raw(8, 6246, 0, 0, 12526, 0, "", is_cmp=True),         # 7: compaction -> none (0.0)
        ]
        expected_kinds = ["decode", "e2e", "e2e", "e2e", "e2e", "decode", "decode", "none"]

        packed_par = module._validate_packed_rows(module._pack_raw_records(parity_raws))
        assert packed_par is not None
        ref_list = [module.enrich_record(r, None, tz_sig=tz_sig, source_id="primary") for r in parity_raws]
        row_list = [module._enrich_packed_hist_row(row, tz_sig=tz_sig, source_id="primary") for row in packed_par]
        batch_eager = module._enrich_packed_hist_rows(packed_par, tz_sig=tz_sig, source_id="primary", lazy_display=False)
        batch_lazy = [
            module._materialize_display_record(dict(r), tz_sig)
            for r in module._enrich_packed_hist_rows(packed_par, tz_sig=tz_sig, source_id="primary", lazy_display=True)
        ]
        hcol = module.HistColumnStore()
        seen_rids: set[str] = set()
        seen_fp: dict[int, int | list[int]] = {}
        hcol.append_packed_rows(
            packed_par,
            tz_sig,
            "primary",
            seen_rids,
            seen_fp,
            tier_cache={},
            eff_cache={},
            price_cache={},
        )
        hcol.finalize(seen_rids, seen_fp)
        col_list = [hcol.materialize_row(i, tz_sig) for i in range(len(hcol))]

        self.assertEqual([r["speed_kind"] for r in ref_list], expected_kinds)
        self.assertAlmostEqual(ref_list[5]["speed"], 108.2, places=1)
        self.assertAlmostEqual(ref_list[6]["speed"], 83.3, places=1)
        self.assertEqual(ref_list[7]["speed"], 0.0)
        for i in range(len(parity_raws)):
            self.assertEqual(row_list[i], ref_list[i], f"_enrich_packed_hist_row mismatch at idx={i}")
            self.assertEqual(batch_eager[i], ref_list[i], f"_enrich_packed_hist_rows(eager) mismatch at idx={i}")
            self.assertEqual(batch_lazy[i], ref_list[i], f"_enrich_packed_hist_rows(lazy) mismatch at idx={i}")
            self.assertEqual(col_list[i], ref_list[i], f"HistColumnStore mismatch at idx={i}")

    def test_v180_audit_regressions(self) -> None:
        """Regressions for v1.8.0 audit: unpack is_compaction, flattened-ts fork, COW compaction, stale reasoning done_ms, credits avg, quota L3+ ancestor, service & UI guards."""
        tz_sig = module._current_tz_sig()
        base_ms = 1_798_000_000_000

        # 1) _unpack_raw_record_one MUST preserve is_compaction (flags bit 4)
        cmp_raw = {
            "thread_id": "s-cmp-unpack",
            "step": 1,
            "ts_ms": base_ms,
            "response_id": "resp-cmp-1",
            "raw_model": "gpt-6.3-astra",
            "model": "gpt-6.3-astra",
            "effort": "high",
            "service_tier": "priority",
            "originator": "Codex",
            "input_total": 120_000,
            "cache_read": 115_000,
            "cache_write": 0,
            "output": 4200,
            "reasoning_tokens": 0,
            "prev_boundary_ms": base_ms - 10_000,
            "prev_boundary_kind": "user_msg",
            "rollout_first_item_ms": None,
            "rollout_first_item_type": "",
            "rollout_first_msg_ms": None,
            "rollout_reasoning_ms": 0,
            "rollout_last_item_done_ms": None,
            "has_tool_call": False,
            "has_message": False,
            "is_compaction": True,
            "item_ids": [],
        }
        packed_cmp = module._validate_packed_rows(module._pack_raw_records([cmp_raw]))
        assert packed_cmp is not None
        unpacked_cmp = module._unpack_raw_record_one(packed_cmp[0])
        self.assertTrue(unpacked_cmp["is_compaction"], "_unpack_raw_record_one must restore flags & 4 as is_compaction")
        en_cmp = module.enrich_record(unpacked_cmp, None, tz_sig=tz_sig)
        self.assertEqual(en_cmp["speed"], 0.0)
        self.assertEqual(en_cmp["speed_kind"], "none")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 2) Flattened-timestamp forked rollout must NOT be wiped by ForkReplayGuard (both turns & quota timeline)
            flat_path = root / "rollout-2026-06-01T10-00-00-aaaa1111-2222-3333-4444-555566667777.jsonl"
            flat_ts = "2026-08-15T12:00:00.000Z"  # >48h drift from filename -> flattened-timestamp candidate
            flat_lines = [
                {"timestamp": flat_ts, "type": "session_meta", "payload": {"id": "child-flat-1", "forked_from_id": "parent-flat-0"}},
                {"timestamp": flat_ts, "type": "session_meta", "payload": {"id": "parent-flat-0"}},
                {"timestamp": flat_ts, "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "effort": "high"}},
                {"timestamp": flat_ts, "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m-flat-1"}},
                {
                    "timestamp": flat_ts,
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 5000, "cached_input_tokens": 4000, "output_tokens": 120, "reasoning_output_tokens": 20, "total_tokens": 5120},
                            "last_token_usage": {"input_tokens": 5000, "cached_input_tokens": 4000, "output_tokens": 120, "reasoning_output_tokens": 20, "total_tokens": 5120},
                        },
                        "rate_limits": {"limit_id": "codex", "plan_type": "plus", "primary": {"used_percent": 12.0, "window_minutes": 300, "resets_in_seconds": 12000}},
                    },
                },
                {"timestamp": flat_ts, "type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "m-flat-2"}},
                {
                    "timestamp": flat_ts,
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 11000, "cached_input_tokens": 9000, "output_tokens": 300, "reasoning_output_tokens": 40, "total_tokens": 11300},
                            "last_token_usage": {"input_tokens": 6000, "cached_input_tokens": 5000, "output_tokens": 180, "reasoning_output_tokens": 20, "total_tokens": 6180},
                        },
                        "rate_limits": {"limit_id": "codex", "plan_type": "plus", "primary": {"used_percent": 18.0, "window_minutes": 300, "resets_in_seconds": 11900}},
                    },
                },
            ]
            flat_path.write_text("\n".join(json.dumps(x) for x in flat_lines) + "\n", encoding="utf-8")
            flat_recs, flat_quotas = module.parse_rollout_file(flat_path)
            self.assertEqual(len(flat_recs), 2, f"Flattened-ts forked rollout must keep both turns, got {len(flat_recs)}")
            self.assertIn("codex", flat_quotas)
            flat_qev = module._extract_quota_transitions_from_file(flat_path, is_zst=False)
            self.assertEqual(len(flat_qev), 2, f"Flattened-ts forked quota extractor must keep both transitions, got {len(flat_qev)}")

            # 3) _extract_quota_transitions_from_file catches L3+ ancestor session_meta inside synchronous fork burst
            l3_path = root / "rollout-2026-12-20T10-00-00-bbbb1111-2222-3333-4444-555566667777.jsonl"
            l3_lines = [
                {"timestamp": "2026-12-20T10:00:00.000Z", "type": "session_meta", "payload": {"id": "child-l3"}},
                {"timestamp": "2026-12-20T10:00:00.010Z", "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}},
                {"timestamp": "2026-12-20T10:00:00.020Z", "type": "session_meta", "payload": {"id": "ancestor-l3"}},
                {
                    "timestamp": "2026-12-20T10:00:00.040Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 5.0, "window_minutes": 300, "resets_at": 1_798_000_000}},
                    },
                },
                {
                    "timestamp": "2026-12-20T10:00:12.000Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 9.0, "window_minutes": 300, "resets_at": 1_798_000_000}},
                    },
                },
            ]
            l3_path.write_text("\n".join(json.dumps(x) for x in l3_lines) + "\n", encoding="utf-8")
            l3_qev = module._extract_quota_transitions_from_file(l3_path, is_zst=False)
            self.assertEqual(len(l3_qev), 1, f"L3 ancestor rate_limits must be skipped, got {l3_qev}")
            self.assertEqual(l3_qev[0][3], 9.0)

            # 4) Copy-on-write compaction tagging during incremental tail parse + token_usage_record post-compacted parity
            inc_path = root / "rollout-2026-12-20T11-00-00-cccc1111-2222-3333-4444-555566667777.jsonl"
            inc_part1 = [
                {"timestamp": "2026-12-20T11:00:00.000Z", "type": "session_meta", "payload": {"id": "cow-1"}},
                {"timestamp": "2026-12-20T11:00:00.010Z", "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}},
                {"timestamp": "2026-12-20T11:00:01.000Z", "type": "response_item", "payload": {"type": "message", "role": "user"}},
                {
                    "timestamp": "2026-12-20T11:00:11.000Z",
                    "type": "event_msg",
                    "payload": {
                        "type": "token_count",
                        "info": {
                            "total_token_usage": {"input_tokens": 120000, "cached_input_tokens": 115000, "output_tokens": 3500, "reasoning_output_tokens": 0, "total_tokens": 123500},
                            "last_token_usage": {"input_tokens": 120000, "cached_input_tokens": 115000, "output_tokens": 3500, "reasoning_output_tokens": 0, "total_tokens": 123500},
                        },
                    },
                },
            ]
            inc_path.write_text("\n".join(json.dumps(x) for x in inc_part1) + "\n", encoding="utf-8")
            recs_1, _q1, tail_1 = module._parse_rollout_file_incremental(inc_path, None)
            self.assertEqual(len(recs_1), 1)
            old_ref = recs_1[0]
            self.assertFalse(old_ref["is_compaction"])
            with inc_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"timestamp": "2026-12-20T11:00:12.000Z", "type": "compacted", "payload": {}}) + "\n")
            recs_2, _q2, _tail_2 = module._parse_rollout_file_incremental(inc_path, tail_1)
            self.assertEqual(len(recs_2), 1)
            self.assertIsNot(recs_2[0], old_ref, "Compaction tagging must use copy-on-write for enrich cache safety")
            self.assertFalse(old_ref["is_compaction"], "Old dict object must stay immutable")
            self.assertTrue(recs_2[0]["is_compaction"])

            # token_usage_record immediately after compacted (no items) must also get is_compaction=True
            tur_cmp_path = root / "rollout-2026-12-20T11-05-00-dddd1111-2222-3333-4444-555566667777.jsonl"
            tur_cmp_lines = [
                {"timestamp": "2026-12-20T11:05:00.000Z", "type": "session_meta", "payload": {"id": "tur-cmp-1"}},
                {"timestamp": "2026-12-20T11:05:01.000Z", "type": "compacted", "payload": {}},
                {
                    "timestamp": "2026-12-20T11:05:02.000Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp-tur-cmp",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 90000, "cached_input_tokens": 85000, "output_tokens": 2500, "reasoning_output_tokens": 0},
                    },
                },
            ]
            tur_cmp_path.write_text("\n".join(json.dumps(x) for x in tur_cmp_lines) + "\n", encoding="utf-8")
            tur_recs, _ = module.parse_rollout_file(tur_cmp_path)
            self.assertEqual(len(tur_recs), 1)
            self.assertTrue(tur_recs[0]["is_compaction"])

            # 5) Stale Reasoning done_ms recovery when AgentMessage has completed_at_ms=null (all 4 enrichment paths + SQLite)
            msg_null_path = root / "rollout-2026-12-20T11-10-00-eeee1111-2222-3333-4444-555566667777.jsonl"
            t0 = base_ms
            msg_null_lines = [
                {"timestamp": "2026-12-20T11:10:00.000Z", "type": "session_meta", "payload": {"id": "msg-null-1"}},
                {"timestamp": "2026-12-20T11:10:00.010Z", "type": "turn_context", "payload": {"model": "gpt-6.3-astra"}},
                {"timestamp": "2026-12-20T11:10:01.000Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage"}, "started_at_ms": t0, "completed_at_ms": t0}},
                {"timestamp": "2026-12-20T11:10:05.000Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "Reasoning", "id": "rs_null"}, "started_at_ms": t0 + 2000, "completed_at_ms": t0 + 4000}},
                {"timestamp": "2026-12-20T11:10:05.100Z", "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "AgentMessage", "id": "am_null"}, "started_at_ms": t0 + 4100, "completed_at_ms": None}},
                {
                    "timestamp": datetime.fromtimestamp((t0 + 14_000) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp-msg-null",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 50000, "cached_input_tokens": 48000, "output_tokens": 720, "reasoning_output_tokens": 120},
                    },
                },
            ]
            msg_null_path.write_text("\n".join(json.dumps(x) for x in msg_null_lines) + "\n", encoding="utf-8")
            mn_recs, _ = module.parse_rollout_file(msg_null_path)
            self.assertEqual(len(mn_recs), 1)
            mn_raw = mn_recs[0]
            self.assertTrue(mn_raw["has_message"])
            self.assertEqual(mn_raw["rollout_last_item_done_ms"], t0 + 4000)
            # Rollout path + 4-way parity must recover ts_ms (decode_ms = 12_000, speed = 60.0) instead of stale 2_000ms (360.0)
            mn_ref = module.enrich_record(mn_raw, None, tz_sig=tz_sig)
            self.assertEqual(mn_ref["decode_ms"], 12_000)
            self.assertAlmostEqual(mn_ref["speed"], 60.0, places=1)
            mn_packed = module._validate_packed_rows(module._pack_raw_records([mn_raw]))
            assert mn_packed is not None
            self.assertEqual(module._enrich_packed_hist_row(mn_packed[0], tz_sig=tz_sig), mn_ref)
            self.assertEqual(module._enrich_packed_hist_rows(mn_packed, tz_sig=tz_sig, lazy_display=False)[0], mn_ref)
            hc_mn = module.HistColumnStore()
            sr_mn: set[str] = set()
            sf_mn: dict[int, int | list[int]] = {}
            hc_mn.append_packed_rows(mn_packed, tz_sig, "primary", sr_mn, sf_mn, tier_cache={}, eff_cache={}, price_cache={})
            hc_mn.finalize(sr_mn, sf_mn)
            self.assertEqual(hc_mn.materialize_row(0, tz_sig), mn_ref)
            # SQLite Candidate 1 must ALSO recover ts_ms when sq_span has no exec_ms / resp_id and stale reasoning done_ms
            sq_mn = {
                "send_ms": t0,
                "first_item_ms": t0 + 2000,
                "first_item_type": "reasoning",
                "first_msg_ms": t0 + 4100,
                "reasoning_ms": 2000,
                "last_item_done_ms": t0 + 4000,
                "exec_ms": None,
                "done_ms": t0 + 4000,
                "resp_id": "",
            }
            mn_sq = module.enrich_record(mn_raw, sq_mn, tz_sig=tz_sig)
            self.assertEqual(mn_sq["timing_source"], "sqlite_log")
            self.assertEqual(mn_sq["decode_ms"], 12_000)
            self.assertAlmostEqual(mn_sq["speed"], 60.0, places=1)

            # 6) credits_ledger.avg_usd_per_credit uses strictly fully-priced cost numerator
            t_c0 = base_ms
            q_evs = [
                (t_c0, "codex", "pro", 100.0, 300, 0, 100.0, 10080, 0, 100.0, "primary"),
                (t_c0 + 60_000, "codex", "pro", 100.0, 300, 0, 100.0, 10080, 0, 90.0, "primary"),   # -10 credits, fully priced ($0.40)
                (t_c0 + 120_000, "codex", "pro", 100.0, 300, 0, 100.0, 10080, 0, 80.0, "primary"),  # -10 credits, partial priced ($1.00 + unknown)
            ]
            c_recs = [
                (t_c0 + 30_000, 0.40, 1000, 100, "gpt-6.3-astra", "primary", False),
                (t_c0 + 90_000, 1.00, 1000, 100, "gpt-6.3-astra", "primary", False),
                (t_c0 + 95_000, None, 1000, 100, "unknown-future-model", "primary", False),
            ]
            recon_c = module.build_codex_reconciliation(
                quota_events=q_evs,
                records_compact=c_recs,
                source_labels={"primary": "local"},
                cutoff_ms=t_c0 - 1000,
                end_ms_excl=t_c0 + 200_000,
                now_ms=t_c0 + 200_000,
            )
            cl = recon_c["credits_ledger"]
            assert cl is not None
            self.assertAlmostEqual(cl["matched_cost"], 1.4, places=4)
            # Strictly 0.40 / 10.0 = 0.04 (NOT 1.40 / 10.0 = 0.14!)
            self.assertAlmostEqual(cl["avg_usd_per_credit"], 0.04, places=5)

            # 7) PARSER_REV >= 6 selectively drops empty rev<6 shard entries for re-parse
            self.assertGreaterEqual(module.PARSER_REV, 6)
            self.assertEqual(module.QUOTA_TIMELINE_CACHE_VERSION, 4)
            rev5_shard = root / "2026-06.json.gz"
            module._atomic_write_json_gz(rev5_shard, {
                "version": module.CACHE_VERSION,
                "parser_rev": 5,
                "month": "2026-06",
                "files": {
                    "sessions/2026/06/01/empty-flat.jsonl.zst": {"sig": "1:1", "r": [], "quotas": {}},
                },
                "failed": {},
            })
            parsed_rev5, _ = module.ZstRolloutCache._parse_shard_file(rev5_shard)
            self.assertEqual(len(parsed_rev5), 0, "rev<6 empty shard entry must be skipped so flattened-ts rollouts re-parse")

            # 8) service.mjs & ui/app.js & ui/style.css v1.8.0 invariants
            svc_src = (ROOT / "service.mjs").read_text(encoding="utf-8")
            app_src = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
            css_src = (ROOT / "ui" / "style.css").read_text(encoding="utf-8")
            self.assertIn("function sanitizeErrorPaths(", svc_src)
            self.assertIn("while (settingsWritesInFlight > 0)", svc_src)
            self.assertIn('mount.querySelectorAll("[data-action=\'refresh\']")', app_src)
            self.assertIn('data-refresh-scope="reconcile"', app_src)
            self.assertIn("selectInteracting", app_src)
            self.assertIn("clearPieActive", app_src)
            self.assertIn('"data-recon-ep"', app_src)
            self.assertNotIn("var(--surface-soft)", css_src)
            self.assertNotIn(".mode-badge", css_src)
            self.assertNotIn(".mode-badge", app_src)

    def test_v181_audit_regressions(self) -> None:
        """Verify all v1.8.1 P1/P2/P3 fixes: top-level sanitizeErrorPaths live 500, QuotaTimelineCache thread/write/prune safety, done_ms recovery parity, reconcile 1h/multi-account/credits, CLI cold jsonl, and UI fixes."""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            old_env, codex_home = self._env_sandbox(tmp)
            try:
                cache_dir = tmp / "cache"
                config_dir = tmp / "config"
                (codex_home / "sessions").mkdir(parents=True, exist_ok=True)
                cache_dir.mkdir(parents=True, exist_ok=True)
                config_dir.mkdir(parents=True, exist_ok=True)
                os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_dir)
                os.environ["CODEX_USAGE_CONFIG_DIR"] = str(config_dir)

                # 1) Live Node test: trigger a real 500 in /api/settings (config path blocked by a regular file)
                # Proves sanitizeErrorPaths is top-level (no ReferenceError crash) and scrubs host paths!
                bad_cfg_file = tmp / "not_a_dir_cfg"
                bad_cfg_file.write_text("blocker", encoding="utf-8")
                node_probe = """
                import { startServer } from "./service.mjs";
                const srv = await startServer({ port: 0 });
                try {
                  const origin = new URL(srv.url).origin;
                  const res = await fetch(srv.url + "api/settings", {
                    method: "POST",
                    headers: { "Content-Type": "application/json", "X-Page-Token": srv.pageToken, "Origin": origin },
                    body: JSON.stringify({ auto_refresh_sec: 15 }),
                  });
                  const body = await res.json();
                  console.log(JSON.stringify({ status: res.status, error: body.error || "" }));
                } finally {
                  await srv.stop();
                }
                """
                env_node = dict(os.environ)
                env_node["HOME"] = str(bad_cfg_file)
                env_node.pop("CODEX_USAGE_SETTINGS_PATH", None)
                proc = subprocess.run(
                    ["node", "--input-type=module", "-e", node_probe],
                    cwd=str(ROOT),
                    env=env_node,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, f"service.mjs crashed: stderr={proc.stderr}")
                res_obj = json.loads(proc.stdout.strip().splitlines()[-1])
                self.assertEqual(res_obj["status"], 500)
                self.assertNotIn("ReferenceError", res_obj["error"])
                self.assertNotIn(str(tmp), res_obj["error"])

                # 2) Obsolete cache cleanup + .tmp-recon-hist-*.bin stale tmp cleanup
                old_q = cache_dir / "quota-timeline-v1.json.gz"
                old_r = cache_dir / "rollout-cache-v2.json"
                old_s = cache_dir / "sqlite-timing-cache-v1.json"
                cur_q = cache_dir / f"quota-timeline-v{module.QUOTA_TIMELINE_CACHE_VERSION}.json.gz"
                stale_bin = cache_dir / ".tmp-recon-hist-deadbeef.bin"
                for fp in (old_q, old_r, old_s, cur_q, stale_bin):
                    fp.write_bytes(b"dummy")
                old_t = time.time() - 600
                os.utime(stale_bin, (old_t, old_t))
                module._cleanup_stale_tmp_files(cache_dir)
                module._cleanup_obsolete_cache_files(cache_dir)
                self.assertFalse(old_q.exists())
                self.assertFalse(old_r.exists())
                self.assertFalse(old_s.exists())
                self.assertFalse(stale_bin.exists())
                self.assertTrue(cur_q.exists())
                cur_q.unlink()

                # 3) QuotaTimelineCache: _save_disk restores _dirty on write failure, _index_one_file honors cancel_event,
                # and collect_events prunes deleted files while preserving disabled sources
                qc = module.QuotaTimelineCache(allow_background=False)
                f1 = codex_home / "sessions" / "rollout-2026-10-01T10-00-00-q1.jsonl"
                base_ms = int(datetime(2026, 10, 1, 10, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
                f1.write_text(
                    json.dumps({
                        "timestamp": _iso_ms(base_ms),
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "rate_limits": {"limit_id": "codex", "plan_type": "pro", "primary": {"used_percent": 20.0, "window_minutes": 300, "resets_at": base_ms // 1000 + 18000}},
                        },
                    }) + "\n",
                    encoding="utf-8",
                )
                st1 = f1.stat()
                sig1 = f"{st1.st_size}:{st1.st_mtime_ns}"
                # Cancelled index must NOT write into _entries
                cancel_ev = module.threading.Event()
                cancel_ev.set()
                self.assertFalse(qc._index_one_file("sessions/rollout-2026-10-01T10-00-00-q1.jsonl", f1, sig1, "primary", False, cancel_event=cancel_ev))
                self.assertEqual(len(qc._entries), 0)
                # Real index + simulated disk failure restores _dirty = True
                evs, _, _ = qc.collect_events(codex_home, [("sessions/rollout-2026-10-01T10-00-00-q1.jsonl", f1, sig1, "primary", False, st1.st_mtime)], cutoff_ms=None, end_ms_excl=None)
                self.assertEqual(len(evs), 1)
                qc._dirty = True
                orig_write = module._atomic_write_json_gz
                def _boom(*_a, **_kw):
                    raise OSError("disk full")
                module._atomic_write_json_gz = _boom
                try:
                    qc._save_disk()
                finally:
                    module._atomic_write_json_gz = orig_write
                self.assertTrue(qc._dirty, "_dirty must be restored to True when _atomic_write_json_gz fails")
                # Pruning deleted rollout removes it from _entries
                qc.collect_events(codex_home, [], cutoff_ms=None, end_ms_excl=None, prune_scope=({"primary"}, False))
                self.assertEqual(len(qc._entries), 0)
                qc.stop()

                # 4) done_ms recovery parity: SQLite out-of-range sq_exec_ms, thinking_ms = max(sq, rl),
                # and rollout done_ms == first_item_ms + multi-reasoning done_ms < first_msg_ms across all 4 paths
                tz_sig = module._current_tz_sig()
                t0 = base_ms
                raw_mr = module._make_raw_record(
                    thread_id="t-mr", step=1, ts_ms=t0 + 15_000, response_id="resp_mr_1",
                    model="gpt-6.3-astra", effort="high", service_tier="default", originator="Codex",
                    inp=5000, cr=4000, cw=0, out_t=800, reas_t=100,
                    prev_boundary_ms=t0, prev_boundary_kind="user",
                    first_item_ms=t0 + 2000, first_item_type="reasoning",
                    first_msg_ms=t0 + 6000, reasoning_ms=1500,
                    last_item_done_ms=t0 + 4500,  # > f_ms + reasoning_ms + 50 (3550), yet < first_msg_ms (6000)!
                    has_tool_call=False, has_message=True, item_ids=[],
                )
                ref_mr = module.enrich_record(raw_mr, None, tz_sig=tz_sig)
                self.assertEqual(ref_mr["decode_ms"], 13_000)
                pk_mr = module._validate_packed_rows(module._pack_raw_records([raw_mr]))
                assert pk_mr is not None
                self.assertEqual(module._enrich_packed_hist_row(pk_mr[0], tz_sig=tz_sig), ref_mr)
                self.assertEqual(module._enrich_packed_hist_rows(pk_mr, tz_sig=tz_sig, lazy_display=False)[0], ref_mr)
                hc_mr = module.HistColumnStore()
                sr_m: set[str] = set()
                sf_m: dict[int, int | list[int]] = {}
                hc_mr.append_packed_rows(pk_mr, tz_sig, "primary", sr_m, sf_m, tier_cache={}, eff_cache={}, price_cache={})
                hc_mr.finalize(sr_m, sf_m)
                self.assertEqual(hc_mr.materialize_row(0, tz_sig), ref_mr)

                # Rollout tool call with done_ms == first_item_ms must recover ts_ms across all 4 paths
                raw_eq = module._make_raw_record(
                    thread_id="t-eq", step=1, ts_ms=t0 + 8000, response_id="resp_eq_1",
                    model="gpt-6.3-astra", effort="", service_tier="default", originator="Codex",
                    inp=5000, cr=4000, cw=0, out_t=300, reas_t=0,
                    prev_boundary_ms=t0, prev_boundary_kind="user",
                    first_item_ms=t0 + 2000, first_item_type="tool_call",
                    first_msg_ms=None, reasoning_ms=0, last_item_done_ms=t0 + 2000,
                    has_tool_call=True, has_message=False, item_ids=[],
                )
                ref_eq = module.enrich_record(raw_eq, None, tz_sig=tz_sig)
                self.assertEqual(ref_eq["decode_ms"], 6000)
                pk_eq = module._validate_packed_rows(module._pack_raw_records([raw_eq]))
                assert pk_eq is not None
                self.assertEqual(module._enrich_packed_hist_row(pk_eq[0], tz_sig=tz_sig)["decode_ms"], 6000)
                self.assertEqual(module._enrich_packed_hist_rows(pk_eq, tz_sig=tz_sig, lazy_display=False)[0]["decode_ms"], 6000)

                # SQLite Candidate 1: out-of-range sq_exec_ms must NOT block recovery, and thinking_ms takes max(sq, rl)
                sq_oor = {
                    "send_ms": t0,
                    "first_item_ms": t0 + 2000,
                    "first_item_type": "reasoning",
                    "first_msg_ms": t0 + 6000,
                    "reasoning_ms": 0,  # single-line SQLite reasoning
                    "last_item_done_ms": t0 + 4500,
                    "exec_ms": t0 + 99_000,  # out of range (> ts_ms + 2000)
                    "done_ms": None,
                    "resp_id": "",
                }
                sq_mr = module.enrich_record(raw_mr, sq_oor, tz_sig=tz_sig)
                self.assertEqual(sq_mr["timing_source"], "sqlite_log")
                self.assertEqual(sq_mr["decode_ms"], 13_000)
                self.assertEqual(sq_mr["thinking_ms"], 1500)

                # 5) Multi-account concurrent sources must NOT shatter each other's continuous subscription eras
                # + credits_ledger latest_balance matches lwm_bal & >400 downsampling preserves c_pts[0] and top-ups
                day_ms = 86_400_000
                q_multi = [
                    (t0, "codex", "prolite", 10.0, 300, t0 // 1000 + 18000, 10.0, 10080, t0 // 1000 + 604800, None, "primary"),
                    (t0 + 2 * day_ms, "codex", "plus", 15.0, 300, (t0 + 2 * day_ms) // 1000 + 18000, 15.0, 10080, (t0 + 2 * day_ms) // 1000 + 604800, None, "src_other"),
                    (t0 + 4 * day_ms, "codex", "prolite", 30.0, 300, t0 // 1000 + 18000, 30.0, 10080, t0 // 1000 + 604800, None, "primary"),
                ]
                rec_multi = module.build_codex_reconciliation(
                    quota_events=q_multi, records_compact=[], source_labels={"primary": "local", "src_other": "other"},
                    cutoff_ms=None, end_ms_excl=None, now_ms=t0 + 5 * day_ms,
                )
                prolite_weekly = [s for s in rec_multi["series"] if s["plan_type"] == "prolite" and s["window"] == "weekly"]
                self.assertEqual(len(prolite_weekly), 1, "concurrent other-source plan must not split primary's continuous era")

                # Credits >400 points + jitter bounce at end
                q_cred = []
                bal = 500.0
                for ci in range(460):
                    ts_c = t0 + ci * 10_000
                    if ci == 200:
                        bal += 100.0  # top-up
                    elif ci > 0:
                        bal -= 0.5
                    q_cred.append((ts_c, "codex", "pro", 100.0, 300, 0, 100.0, 10080, 0, round(bal, 4), "primary"))
                # Add tiny out-of-order bounce (+0.3 < 1.0) at very end: lwm_bal stays at `bal`, NOT `bal + 0.3`
                q_cred.append((t0 + 460 * 10_000, "codex", "pro", 100.0, 300, 0, 100.0, 10080, 0, round(bal + 0.3, 4), "primary"))
                rec_cred = module.build_codex_reconciliation(
                    quota_events=q_cred, records_compact=[], source_labels={"primary": "local"},
                    cutoff_ms=None, end_ms_excl=None, now_ms=t0 + 500 * 10_000,
                )
                cl = rec_cred["credits_ledger"]
                assert cl is not None
                self.assertLessEqual(len(cl["points"]), 400)
                self.assertEqual(cl["points"][0][0], t0, "baseline c_pts[0] must survive >400 downsampling")
                self.assertTrue(any(p[7] for p in cl["points"]), "top-up point must survive >400 downsampling")
                self.assertAlmostEqual(cl["latest_balance"], round(bal, 4), places=4)
                self.assertAlmostEqual(cl["latest_balance"], cl["points"][-1][1], places=4)

                # 6) Incremental parser bounded partial-tail stream (>64KB delta without trailing \n)
                inc_f = codex_home / "sessions" / "rollout-2026-10-02T10-00-00-inc.jsonl"
                l1 = json.dumps({"timestamp": _iso_ms(t0), "type": "session_meta", "payload": {"id": "inc-s1"}}) + "\n"
                inc_f.write_text(l1, encoding="utf-8")
                _, _, tail1 = module._parse_rollout_file_incremental(inc_f, None)
                self.assertIsNotNone(tail1)
                pad_msg = json.dumps({"timestamp": _iso_ms(t0 + 1000), "type": "response_item", "payload": {"type": "message", "role": "assistant", "pad": "x" * 70_000}}) + "\n"
                rec_line = json.dumps({
                    "timestamp": _iso_ms(t0 + 2000), "type": "token_usage_record",
                    "payload": {"thread_id": "inc-s1", "model": "gpt-6.3-astra", "response_id": "resp_inc_1", "usage": {"input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 50}},
                }) + "\n"
                partial_tail = '{"timestamp":"2026-10-02T10:00:05.000Z","type":"event_msg"'  # no newline yet!
                with inc_f.open("a", encoding="utf-8") as fh_a:
                    fh_a.write(pad_msg + rec_line + partial_tail)
                recs_inc, _, tail2 = module._parse_rollout_file_incremental(inc_f, tail1)
                self.assertEqual(len(recs_inc), 1)
                self.assertEqual(recs_inc[0]["response_id"], "resp_inc_1")
                self.assertIsNotNone(tail2)
                self.assertLess(tail2[1], inc_f.stat().st_size)

                # 7) CLI allow_bg_zst=False with >32 cold plain .jsonl files auto-indexes without dropping data
                cold_dir = codex_home / "sessions" / "2026" / "07" / "10"
                cold_dir.mkdir(parents=True)
                old_sec = int(time.time()) - 40 * 86400
                for ci in range(34):
                    cf = cold_dir / f"rollout-2026-07-10T10-00-{ci:02d}-cold-{ci}.jsonl"
                    cf.write_text(
                        json.dumps({
                            "timestamp": _iso_ms(old_sec * 1000 + ci * 1000),
                            "type": "token_usage_record",
                            "payload": {"thread_id": f"c-{ci}", "model": "gpt-6.2-sol", "response_id": f"resp_cold_{ci}", "usage": {"input_tokens": 2000, "cached_input_tokens": 0, "output_tokens": 40}},
                        }) + "\n",
                        encoding="utf-8",
                    )
                    os.utime(cf, (old_sec, old_sec))
                cli_store = module.CodexUsageStore(allow_bg_zst=False)
                rep_cli = cli_store.query_report(period="all", limit=100)
                self.assertGreaterEqual(rep_cli["totals"]["requests"], 34, "CLI mode must not drop >32 unindexed cold plain .jsonl files")
                cli_store.stop()

                # 8) Static UI & CSS invariants for v1.8.1 fixes
                app_src = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
                css_src = (ROOT / "ui" / "style.css").read_text(encoding="utf-8")
                self.assertIn("clearSelectInteracting", app_src)
                self.assertIn("armSelectInteractFallback", app_src)
                self.assertIn("bCanvas.onlostpointercapture", app_src)
                self.assertIn('class="table-scroll"', app_src)
                self.assertNotIn('class="table-wrap"', app_src)
                self.assertIn("syncZoomUi();\n          renderMain();", app_src)
                self.assertNotIn(".kpi-value.green", css_src)
                self.assertNotIn("#d97706", css_src)
                self.assertIn(".recon-row:hover", css_src)
            finally:
                self._restore_env(old_env)

    def test_v182_buffered_burst_decode_guard_and_4way_parity(self) -> None:
        """Verify high-TTFT-ratio / buffered-burst decode spikes downgrade cleanly to e2e across all 4 enrichment paths while preserving genuine Fast-mode steady bursts."""
        tz_sig = module._current_tz_sig()
        t0 = int(datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)

        # Case 1: High-TTFT short burst (ttft=7385ms [89.3%], dec=886ms, out=189 -> 213.3 tps fake spike -> must downgrade to e2e 22.9)
        t1 = t0
        raw_burst = module._make_raw_record(
            thread_id="t-b1", step=1, ts_ms=t1 + 8271, response_id="resp_b1",
            model="gpt-6.3-astra", effort="high", service_tier="default", originator="Codex",
            inp=340000, cr=339000, cw=0, out_t=189, reas_t=0,
            prev_boundary_ms=t1, prev_boundary_kind="tool_output",
            first_item_ms=t1 + 7385, first_item_type="custom_tool_call",
            first_msg_ms=None, reasoning_ms=0, last_item_done_ms=t1 + 8271,
            has_tool_call=True, has_message=False, item_ids=[],
        )
        # Case 2: Extreme TTFT ratio >= 90% even with dec=3000ms (ttft=27000ms [90.0%], dec=3000ms, out=401 -> must downgrade to e2e 13.4)
        t2 = t0 + 60_000
        raw_ttft90 = module._make_raw_record(
            thread_id="t-b2", step=2, ts_ms=t2 + 30000, response_id="resp_b2",
            model="gpt-6.2-sol", effort="high", service_tier="priority", originator="Codex",
            inp=200000, cr=10000, cw=0, out_t=401, reas_t=289,
            prev_boundary_ms=t2, prev_boundary_kind="user",
            first_item_ms=t2 + 27000, first_item_type="reasoning",
            first_msg_ms=t2 + 29950, reasoning_ms=2900, last_item_done_ms=t2 + 30000,
            has_tool_call=False, has_message=True, item_ids=[],
        )
        # Case 3: Long >=10s stall + >=78% TTFT + instant 0ms reasoning dump (ttft=18735ms [81.5%], dec=4241ms -> must downgrade to e2e 30.9)
        t3 = t0 + 120_000
        raw_stall = module._make_raw_record(
            thread_id="t-b3", step=3, ts_ms=t3 + 22976, response_id="resp_b3",
            model="gpt-6.3-astra", effort="high", service_tier="default", originator="Codex",
            inp=32000, cr=28000, cw=0, out_t=711, reas_t=14,
            prev_boundary_ms=t3, prev_boundary_kind="tool_output",
            first_item_ms=t3 + 18735, first_item_type="reasoning",
            first_msg_ms=t3 + 18736, reasoning_ms=0, last_item_done_ms=t3 + 22976,
            has_tool_call=True, has_message=True, item_ids=[],
        )
        # Case 4: Buffered 0ms-flush reasoning burst at 74% TTFT & dec=1036ms (ttft=2920ms [73.8%], out=147, reas=16 -> must downgrade to e2e 37.2)
        t4 = t0 + 180_000
        raw_reas_burst = module._make_raw_record(
            thread_id="t-b4", step=4, ts_ms=t4 + 3956, response_id="resp_b4",
            model="gpt-6.3-astra", effort="high", service_tier="priority", originator="Codex",
            inp=250000, cr=249000, cw=0, out_t=147, reas_t=16,
            prev_boundary_ms=t4, prev_boundary_kind="tool_output",
            first_item_ms=t4 + 2920, first_item_type="reasoning",
            first_msg_ms=None, reasoning_ms=0, last_item_done_ms=t4 + 3956,
            has_tool_call=True, has_message=False, item_ids=[],
        )
        # Case 5: Interrupted mid-stream tool call after [rs_1, msg_1, rs_2] (stale done_ms 30.6s early -> must recover ts_ms -> 50.0 tok/s!)
        t5 = t0 + 240_000
        raw_interrupted = module._make_raw_record(
            thread_id="t-b5", step=5, ts_ms=t5 + 38507, response_id="resp_b5",
            model="gpt-6.3-astra", effort="ultra", service_tier="default", originator="Codex",
            inp=320000, cr=319600, cw=0, out_t=1808, reas_t=121,
            prev_boundary_ms=t5, prev_boundary_kind="tool_output",
            first_item_ms=t5 + 2331, first_item_type="reasoning",
            first_msg_ms=t5 + 2635, reasoning_ms=4075, last_item_done_ms=t5 + 7886,
            has_tool_call=False, has_message=True,
            item_ids=["rs_aaa1", "msg_aaa2", "rs_aaa3"],
        )
        # Case 6: Genuine Fast-mode 109.1 tok/s long steady decode (ttft=2414ms [45.4%], dec=2905ms, out=317 -> MUST remain decode!)
        t6 = t0 + 300_000
        raw_real_fast = module._make_raw_record(
            thread_id="t-b6", step=6, ts_ms=t6 + 5319, response_id="resp_b6",
            model="gpt-6.3-astra", effort="high", service_tier="priority", originator="Codex",
            inp=290000, cr=288000, cw=0, out_t=317, reas_t=96,
            prev_boundary_ms=t6, prev_boundary_kind="tool_output",
            first_item_ms=t6 + 2414, first_item_type="reasoning",
            first_msg_ms=None, reasoning_ms=307, last_item_done_ms=t6 + 5319,
            has_tool_call=True, has_message=False, item_ids=[],
        )

        raws = [raw_burst, raw_ttft90, raw_stall, raw_reas_burst, raw_interrupted, raw_real_fast]
        refs = [module.enrich_record(r, None, tz_sig=tz_sig) for r in raws]
        self.assertEqual(refs[0]["speed_kind"], "e2e")
        self.assertAlmostEqual(refs[0]["speed"], 22.9, places=1)
        self.assertEqual(refs[1]["speed_kind"], "e2e")
        self.assertAlmostEqual(refs[1]["speed"], 13.4, places=1)
        self.assertEqual(refs[2]["speed_kind"], "e2e")
        self.assertAlmostEqual(refs[2]["speed"], 30.9, places=1)
        self.assertEqual(refs[3]["speed_kind"], "e2e")
        self.assertAlmostEqual(refs[3]["speed"], 37.2, places=1)
        self.assertEqual(refs[4]["speed_kind"], "decode")
        self.assertEqual(refs[4]["decode_ms"], 36176)
        self.assertAlmostEqual(refs[4]["speed"], 50.0, places=1)
        self.assertEqual(refs[5]["speed_kind"], "decode")
        self.assertAlmostEqual(refs[5]["speed"], 109.1, places=1)

        # Also verify SQLite exact timing path hits the exact same guard & interrupted-item recovery
        sq_burst = {
            "thread_id": "t-b1",
            "send_ms": t1,
            "first_item_ms": t1 + 7385,
            "first_item_type": "custom_tool_call",
            "first_msg_ms": None,
            "reasoning_ms": 0,
            "last_item_done_ms": t1 + 8271,
            "exec_ms": t1 + 8271,
            "done_ms": t1 + 8271,
            "resp_id": "resp_b1",
        }
        sq_ref = module.enrich_record(raw_burst, sq_burst, tz_sig=tz_sig)
        self.assertEqual(sq_ref["timing_source"], "sqlite_log")
        self.assertEqual(sq_ref["speed_kind"], "e2e")
        self.assertAlmostEqual(sq_ref["speed"], 22.9, places=1)

        sq_interrupted = {
            "thread_id": "t-b5",
            "send_ms": t5,
            "first_item_ms": t5 + 2331,
            "first_item_type": "reasoning",
            "first_msg_ms": t5 + 2635,
            "reasoning_ms": 4075,
            "last_item_done_ms": t5 + 7907,
            "exec_ms": None,
            "done_ms": t5 + 7907,
            "resp_id": "",
            "item_ids": ["rs_aaa1", "msg_aaa2", "rs_aaa3", "ctc_interrupted"],
        }
        sq_int_ref = module.enrich_record(raw_interrupted, sq_interrupted, tz_sig=tz_sig)
        self.assertEqual(sq_int_ref["timing_source"], "sqlite_log")
        self.assertEqual(sq_int_ref["speed_kind"], "decode")
        self.assertEqual(sq_int_ref["decode_ms"], 36176)
        self.assertAlmostEqual(sq_int_ref["speed"], 50.0, places=1)

        # Verify cross-thread SQLite span hijack protection in enrich_record AND SqliteTimingStore
        sq_wrong_thread = dict(sq_burst, thread_id="t-other-session", send_ms=t6 + 3000, first_item_ms=t6 + 4000, done_ms=t6 + 5319)
        cross_ref = module.enrich_record(raw_real_fast, sq_wrong_thread, tz_sig=tz_sig)
        self.assertEqual(cross_ref["timing_source"], "rollout")
        self.assertAlmostEqual(cross_ref["speed"], 109.1, places=1)

        with tempfile.TemporaryDirectory() as tmpdir:
            st = module.SqliteTimingStore()
            st._cache_path = Path(tmpdir) / "sq.json"
            st._loaded = True
            st._state = st._empty_state()
            base_sec = t0 // 1000
            # Two concurrent threads; anonymous last_model_response_id for thread A must NOT bind to thread B!
            rows = [
                (1, base_sec, 0, "tid-A", "feedback_tags", 'endpoint="/responses"'),
                (2, base_sec + 1, 0, "tid-A", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_aaaaaaaaaaaaaaaa111111111111"'),
                (3, base_sec + 2, 0, "tid-B", "feedback_tags", 'endpoint="/responses"'),
                (4, base_sec + 3, 0, "tid-B", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_bbbbbbbbbbbbbbbb222222222222"'),
                (5, base_sec + 4, 0, "", "feedback_tags", 'last_model_response_id="resp_aaaaaaaaaaaaaaaa999999999999"'),
                # Also an unrelated resp_id with no matching active thread must NOT hijack tid-B
                (6, base_sec + 5, 0, "", "feedback_tags", 'last_model_response_id="resp_cccccccccccccccc333333333333"'),
            ]
            st._ingest_rows(rows)
            sp_a, _ = st.lookup_with_id(
                item_ids=[],
                response_id="resp_aaaaaaaaaaaaaaaa999999999999",
                thread_id="tid-A",
                end_ms=(base_sec + 4) * 1000,
                allow_ts_fallback=False,
            )
            self.assertIsNotNone(sp_a)
            assert sp_a is not None
            self.assertEqual(sp_a["thread_id"], "tid-A")
            # Cross-thread lookup for tid-B with tid-A's resp_id must be rejected
            sp_cross, _ = st.lookup_with_id(
                item_ids=[],
                response_id="resp_aaaaaaaaaaaaaaaa999999999999",
                thread_id="tid-B",
                end_ms=(base_sec + 4) * 1000,
                allow_ts_fallback=False,
            )
            self.assertIsNone(sp_cross)
            # Unrelated resp_cccc must not have been bound to tid-B
            sp_c, _ = st.lookup_with_id(
                item_ids=[],
                response_id="resp_cccccccccccccccc333333333333",
                thread_id="tid-B",
                end_ms=(base_sec + 5) * 1000,
                allow_ts_fallback=False,
            )
            self.assertIsNone(sp_c)

        # Verify 100% 4-way exact parity across packed single, packed batch, and HistColumnStore
        packed = module._validate_packed_rows(module._pack_raw_records(raws))
        assert packed is not None
        batch_out = module._enrich_packed_hist_rows(packed, tz_sig=tz_sig, lazy_display=False)
        hc = module.HistColumnStore()
        sr: set[str] = set()
        sf: dict[int, int | list[int]] = {}
        hc.append_packed_rows(packed, tz_sig, "primary", sr, sf, tier_cache={}, eff_cache={}, price_cache={})
        hc.finalize(sr, sf)
        for idx, ref in enumerate(refs):
            self.assertEqual(module._enrich_packed_hist_row(packed[idx], tz_sig=tz_sig), ref)
            self.assertEqual(batch_out[idx], ref)
            self.assertEqual(hc.materialize_row(idx, tz_sig), ref)

    def test_v183_round7_audit_regressions(self) -> None:
        """Verify all v1.8.3 Round 7 fixes across SQLite, parser, 4-way parity, cache preservation, reconcile, service.mjs, and ui/app.js."""
        tz_sig = module._current_tz_sig()
        t0 = int(datetime(2026, 10, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)  # >15 days old!

        # 1) [C-P1-2 & C-P1-5] trailing_reasoning flag survives strip_old_item_ids=True AND handles [rs_1, ctc_1, rs_2, interrupted_ctc_2] across all 4 paths + SQLite
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rl = root / "rollout-2026-10-01T12-00-00-11111111-2222-3333-4444-555566667777.jsonl"
            iso = lambda ms: datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            lines = [
                {"timestamp": iso(t0), "type": "session_meta", "payload": {"id": "tid-r7-tr"}},
                {"timestamp": iso(t0 + 10), "type": "turn_context", "payload": {"model": "gpt-6.3-astra", "service_tier": "default"}},
                {"timestamp": iso(t0 + 100), "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage"}, "started_at_ms": t0 + 100, "completed_at_ms": t0 + 100}},
                {"timestamp": iso(t0 + 2500), "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "Reasoning", "id": "rs_r7_1"}, "started_at_ms": t0 + 2100, "completed_at_ms": t0 + 2500}},
                {"timestamp": iso(t0 + 2501), "type": "response_item", "payload": {"type": "reasoning", "id": "rs_r7_1"}},
                # Earlier tool call completed before second reasoning + interrupted second tool call
                {"timestamp": iso(t0 + 5000), "type": "response_item", "payload": {"type": "custom_tool_call", "call_id": "call_r7_1", "id": "ctc_r7_1", "input": "x" * 5000}},
                {"timestamp": iso(t0 + 8000), "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "Reasoning", "id": "rs_r7_2"}, "started_at_ms": t0 + 5100, "completed_at_ms": t0 + 8000}},
                {"timestamp": iso(t0 + 8001), "type": "response_item", "payload": {"type": "reasoning", "id": "rs_r7_2"}},
                # 30s later token_usage_record arrives after interrupted ctc_r7_2
                {"timestamp": iso(t0 + 38100), "type": "token_usage_record", "payload": {"response_id": "resp_r7_tr1", "model": "gpt-6.3-astra", "usage": {"input_tokens": 50000, "cached_input_tokens": 49000, "output_tokens": 1800, "reasoning_output_tokens": 100}}},
            ]
            rl.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
            # Parse with strip_old_item_ids=True (as ZstRolloutCache does for >15d history!)
            recs_stripped, _ = module.parse_rollout_file(rl, strip_old_item_ids=True)
            self.assertEqual(len(recs_stripped), 1)
            r_tr = recs_stripped[0]
            self.assertEqual(r_tr["item_ids"], [], "item_ids should be stripped on >15d record")
            self.assertTrue(r_tr["trailing_reasoning"], "trailing_reasoning flag must survive strip_old_item_ids=True")
            # Also verify [C-P2-3] fast-path extracted ctc_r7_1 (id) instead of call_r7_1 (call_id) when NOT stripped
            recs_full, _ = module.parse_rollout_file(rl, strip_old_item_ids=False)
            self.assertIn("ctc_r7_1", recs_full[0]["item_ids"])
            self.assertNotIn("call_r7_1", recs_full[0]["item_ids"])

            ref_tr = module.enrich_record(r_tr, None, tz_sig=tz_sig)
            self.assertEqual(ref_tr["decode_ms"], 36000)
            self.assertAlmostEqual(ref_tr["speed"], 50.0, places=1)
            packed_tr = module._validate_packed_rows(module._pack_raw_records([r_tr]))
            assert packed_tr is not None
            self.assertTrue(bool(packed_tr[0][21] & 8), "flags bit 3 must encode trailing_reasoning")
            self.assertEqual(module._enrich_packed_hist_row(packed_tr[0], tz_sig=tz_sig), ref_tr)
            self.assertEqual(module._enrich_packed_hist_rows(packed_tr, tz_sig=tz_sig, lazy_display=False)[0], ref_tr)
            hc_tr = module.HistColumnStore()
            sr_t: set[str] = set()
            sf_t: dict[int, int | list[int]] = {}
            hc_tr.append_packed_rows(packed_tr, tz_sig, "primary", sr_t, sf_t, tier_cache={}, eff_cache={}, price_cache={})
            hc_tr.finalize(sr_t, sf_t)
            self.assertEqual(hc_tr.materialize_row(0, tz_sig), ref_tr)

            # SQLite Candidate 1 with earlier sq_exec_ms superseded by later interrupted ctc_r7_2
            sq_int2 = {
                "thread_id": "tid-r7-tr",
                "send_ms": t0 + 100,
                "first_item_ms": t0 + 2100,
                "first_item_type": "reasoning",
                "first_msg_ms": None,
                "reasoning_ms": 3300,
                "last_item_done_ms": t0 + 8050,
                "exec_ms": t0 + 5000,
                "done_ms": t0 + 8050,
                "resp_id": "",
                "item_ids": ["rs_r7_1", "ctc_r7_1", "rs_r7_2", "ctc_r7_2_interrupted"],
            }
            sq_res2 = module.enrich_record(recs_full[0], sq_int2, tz_sig=tz_sig)
            self.assertEqual(sq_res2["timing_source"], "sqlite_log")
            self.assertEqual(sq_res2["decode_ms"], 36000)
            self.assertAlmostEqual(sq_res2["speed"], 50.0, places=1)

            # 2) [C-P1-1] Cross-user immutable fallback must trust quiescent DB when allow_existing_sidecars=True
            db_path = root / "logs_2.sqlite"
            c_db = sqlite3.connect(str(db_path))
            c_db.execute("CREATE TABLE logs (id INTEGER PRIMARY KEY, ts INTEGER, ts_nanos INTEGER, thread_id TEXT, target TEXT, feedback_log_body TEXT)")
            c_db.execute("INSERT INTO logs VALUES (1, ?, 0, 'tid-x', 'feedback_tags', 'endpoint=\"/responses\"')", (t0 // 1000,))
            c_db.commit()
            c_db.close()
            # Create sidecar file to simulate WAL directory where mode=ro fails cross-user
            (root / "logs_2.sqlite-wal").write_bytes(b"wal-marker")
            st_db = module.SqliteTimingStore()
            _mid, _we, rows_strict, trust_strict = st_db._fetch_batch_once(db_path, use_immutable=True, last_id=0, cold_cutoff_sec=0, allow_existing_sidecars=False)
            self.assertFalse(trust_strict)
            _mid2, _we2, rows_fb, trust_fb = st_db._fetch_batch_once(db_path, use_immutable=True, last_id=0, cold_cutoff_sec=0, allow_existing_sidecars=True)
            self.assertTrue(trust_fb)
            self.assertEqual(len(rows_fb), 1)

            # 3) [C-P1-3, C-P1-4, C-P3-1] Unstarted active span must NOT be hijacked, retry keeps pending_meta, Step 1/Step 4 guards
            st_sq = module.SqliteTimingStore()
            st_sq._cache_path = root / "sq_r7.json"
            st_sq._loaded = True
            st_sq._state = st_sq._empty_state()
            bsec = t0 // 1000
            st_sq._ingest_rows([
                # Retry metadata preservation: tag -> attempt 1 (no items) -> retry attempt 2 -> stream -> resp_id
                (1, bsec, 0, "tid-retry", "feedback_tags", 'model="gpt-6.3-astra" service_tier=Some("priority") effort=Some(High)'),
                (2, bsec + 1, 0, "tid-retry", "feedback_tags", 'endpoint="/responses"'),
                (3, bsec + 2, 0, "tid-retry", "feedback_tags", 'endpoint="/responses"'),
                # Unstarted Thread B waiting for TTFT
                (4, bsec + 3, 0, "tid-B", "feedback_tags", 'endpoint="/responses"'),
                # Anonymous last_model_response_id must NOT hijack unstarted tid-B!
                (5, bsec + 4, 0, "", "feedback_tags", 'last_model_response_id="resp_1111111111111111aaaaaaaaaaaa"'),
                # Thread B now starts streaming -> must still be alive in active["tid-B"]!
                (6, bsec + 5, 0, "tid-B", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_2222222222222222bbbbbbbbbbbb"'),
                (7, bsec + 6, 0, "tid-retry", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_3333333333333333cccccccccccc"'),
                (8, bsec + 7, 0, "tid-retry", "feedback_tags", 'last_model_response_id="resp_3333333333333333cccccccccccc"'),
                # Duplicate late resp_id arriving after new Turn 2 opened on tid-retry must NOT clobber Turn 2 or _resp_index!
                (9, bsec + 8, 0, "tid-retry", "feedback_tags", 'endpoint="/responses"'),
                (10, bsec + 9, 0, "tid-retry", "feedback_tags", 'last_model_response_id="resp_3333333333333333cccccccccccc"'),
                (11, bsec + 10, 0, "tid-retry", "codex_core::stream_events_utils", 'Output item item_type="reasoning" item_id="rs_4444444444444444dddddddddddd"'),
                (12, bsec + 11, 0, "tid-retry", "feedback_tags", 'last_model_response_id="resp_4444444444444444dddddddddddd"'),
            ])
            sp_b, _ = st_sq.lookup_with_id(item_ids=["rs_2222222222222222bbbbbbbbbbbb"], response_id="", thread_id="tid-B", end_ms=(bsec + 6) * 1000)
            self.assertIsNotNone(sp_b, "Unstarted tid-B must NOT be destroyed by anonymous last_model_response_id")
            sp_r1, _ = st_sq.lookup_with_id(item_ids=[], response_id="resp_3333333333333333cccccccccccc", thread_id="tid-retry", end_ms=(bsec + 7) * 1000, allow_ts_fallback=False)
            self.assertIsNotNone(sp_r1)
            assert sp_r1 is not None
            self.assertEqual(sp_r1["service_tier"], "priority", "Retry attempt 2 must preserve pending_meta service_tier")
            self.assertIsNotNone(sp_r1["first_item_ms"], "Duplicate late resp_id must NOT overwrite valid _resp_index span")
            sp_r2, _ = st_sq.lookup_with_id(item_ids=[], response_id="resp_4444444444444444dddddddddddd", thread_id="tid-retry", end_ms=(bsec + 11) * 1000, allow_ts_fallback=False)
            self.assertIsNotNone(sp_r2, "Turn 2 active span must survive late duplicate resp_id from Turn 1")
            # Step 1 rejects wrong thread; Step 4 rejects contradicting OpenAI prefix
            sp_wrong_s1, _ = st_sq.lookup_with_id(item_ids=["rs_3333333333333333cccccccccccc"], response_id="", thread_id="tid-OTHER", end_ms=(bsec + 7) * 1000, allow_ts_fallback=False)
            self.assertIsNone(sp_wrong_s1)
            sp_wrong_s4, _ = st_sq.lookup_with_id(item_ids=["rs_9999999999999999eeeeeeeeeeee"], response_id="", thread_id="tid-retry", end_ms=(bsec + 7) * 1000 + 500, allow_ts_fallback=True)
            self.assertIsNone(sp_wrong_s4)

            # 4) [C-P2-1] _ForkReplayGuard strips forked_from_id-only token_usage_record bursts
            fk = root / "rollout-2026-12-28T12-00-00-aaaa1111-2222-3333-4444-555566667777.jsonl"
            fk_t = int(datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
            fk_lines = [
                {"timestamp": iso(fk_t), "type": "session_meta", "payload": {"id": "child-tid", "forked_from_id": "parent-tid"}},
                {"timestamp": iso(fk_t + 10), "type": "token_usage_record", "payload": {"response_id": "resp_anc_1", "model": "gpt-6.3-astra", "usage": {"input_tokens": 1000, "output_tokens": 100}}},
                {"timestamp": iso(fk_t + 20), "type": "token_usage_record", "payload": {"response_id": "resp_anc_2", "model": "gpt-6.3-astra", "usage": {"input_tokens": 2000, "output_tokens": 150}}},
                {"timestamp": iso(fk_t + 3000), "type": "token_usage_record", "payload": {"response_id": "resp_child_live", "model": "gpt-6.3-astra", "usage": {"input_tokens": 3000, "output_tokens": 200}}},
            ]
            fk.write_text("\n".join(json.dumps(x) for x in fk_lines) + "\n", encoding="utf-8")
            fk_recs, _ = module.parse_rollout_file(fk)
            self.assertEqual([r["response_id"] for r in fk_recs], ["resp_child_live"])

            # 5) [C-P2-2] Incremental parser marks _tainted on mid-read error so reuse forces clean byte-0 re-parse
            inc_p = root / "rollout-2026-12-28T13-00-00-bbbb1111-2222-3333-4444-555566667777.jsonl"
            inc_l1 = json.dumps({"timestamp": iso(fk_t), "type": "session_meta", "payload": {"id": "inc-t"}})
            inc_l2 = json.dumps({"timestamp": iso(fk_t + 5000), "type": "token_usage_record", "payload": {"response_id": "resp_i1", "model": "gpt-6.3-astra", "usage": {"input_tokens": 500, "output_tokens": 50}}})
            inc_p.write_text(inc_l1 + "\n" + inc_l2 + "\n", encoding="utf-8")
            r_inc1, _, tail1 = module._parse_rollout_file_incremental(inc_p, None)
            self.assertEqual(len(r_inc1), 1)
            assert tail1 is not None
            # Simulate a mid-read crash leaving _tainted=True and half-mutated tc_records/tur_records
            tail1[3]["_tainted"] = True
            tail1[3]["tur_records"].append(dict(r_inc1[0]))
            r_inc2, _, tail2 = module._parse_rollout_file_incremental(inc_p, tail1)
            self.assertEqual(len(r_inc2), 1, "Tainted tail state must fall back to clean byte-0 parse with zero duplicates")
            assert tail2 is not None and not tail2[3].get("_tainted")

            # 6) [C-P1-6 & C-P1-7] Offline extra home preserves ZstRolloutCache & QuotaTimelineCache; ZstdError isolated
            zc = module.ZstRolloutCache(allow_background=False)
            zc._entries["src/offline_mini/sessions/2026/10/a.jsonl.zst"] = {"sig": "1:1", "month": "2026-10", "rows": []}
            zc._evict_deleted_keys(
                root,
                True,
                set(),
                sources=(("primary", root, root), ("offline_mini", root / "not_mounted", root / "not_mounted")),
                include_zst=True,
                has_cold_jsonl=True,
            )
            self.assertIn("src/offline_mini/sessions/2026/10/a.jsonl.zst", zc._entries)

            class _FakeZstdError(Exception):
                pass

            old_env_r7, _ch_r7 = self._env_sandbox(root)
            try:
                qc = module.QuotaTimelineCache(allow_background=False)
                qc._reset_if_home_changed(root)
                qc._loaded_disk = True
                qc._entries["sessions/2026/10/old.jsonl.zst"] = {"sig": "1:1", "sid": "primary", "min_ts": t0, "max_ts": t0, "ev": []}
                # Pruning with include_zst=False must preserve .jsonl.zst entries!
                qc.collect_events(root, [], cutoff_ms=None, end_ms_excl=None, prune_scope=({"primary"}, True, False))
                self.assertIn("sessions/2026/10/old.jsonl.zst", qc._entries)
                # _index_one_file must isolate ZstdError into _failed_sigs without raising
                orig_ext = module._extract_quota_transitions_from_file
                try:
                    def _boom(*_a, **_kw):
                        raise _FakeZstdError("corrupt frame")
                    module._extract_quota_transitions_from_file = _boom  # type: ignore[assignment]
                    ok_idx = qc._index_one_file("sessions/2026/10/bad.jsonl.zst", root / "bad.jsonl.zst", "9:9", "primary", True)
                    self.assertFalse(ok_idx)
                    self.assertEqual(qc._failed_sigs.get("sessions/2026/10/bad.jsonl.zst"), "9:9")
                finally:
                    module._extract_quota_transitions_from_file = orig_ext  # type: ignore[assignment]
            finally:
                self._restore_env(old_env_r7)

        # 7) [C-P1-10, C-P2-4, C-P2-7] Multi-account alternating windows, credits anti-bounce + LWM + >400 sum folding, _downsample_recon_points separation
        base_ms = int(datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
        rst_a = (base_ms // 1000) + 7 * 86400
        rst_b = rst_a + 3 * 86400
        q_multi = [
            (base_ms + 0, "codex", "pro", 10.0, 10080, rst_a, None, 0, 0, None, "primary"),
            (base_ms + 60_000, "codex", "pro", 20.0, 10080, rst_b, None, 0, 0, None, "src_b"),
            (base_ms + 120_000, "codex", "pro", 15.0, 10080, rst_a, None, 0, 0, None, "primary"),
            (base_ms + 180_000, "codex", "pro", 26.0, 10080, rst_b, None, 0, 0, None, "src_b"),
        ]
        rec_multi = [
            (base_ms + 90_000, 5.0, 10000, 500, "gpt-6.3-astra", "primary", False),
            (base_ms + 150_000, 6.0, 12000, 600, "gpt-6.3-astra", "src_b", False),
        ]
        rb_multi = module.build_codex_reconciliation(
            quota_events=q_multi,
            records_compact=rec_multi,
            source_labels={"primary": "P", "src_b": "B"},
            cutoff_ms=None,
            end_ms_excl=None,
            now_ms=base_ms + 240_000,
        )
        s_multi = rb_multi["series"][0]
        self.assertEqual(s_multi["reset_count"], 0, "Concurrent overlapping multi-account windows must NOT emit negative-duration fake resets")
        self.assertAlmostEqual(s_multi["total_drop_pct"], 11.0, places=2)
        self.assertAlmostEqual(s_multi["reconciled_cost"], 11.0, places=2)

        # Credits anti-bounce + pre-cutoff LWM + >400 sum-preserving fold
        c_cut = base_ms + 600_000
        q_cred = [
            (base_ms + 100_000, "codex", "pro", None, 0, 0, None, 0, 0, 100.0, "primary"),
            (base_ms + 200_000, "codex", "pro", None, 0, 0, None, 0, 0, 95.0, "primary"),
            # Lagging pre-cutoff stale high snapshot (100.0) must NOT become pre-cutoff baseline!
            (base_ms + 500_000, "codex", "pro", None, 0, 0, None, 0, 0, 100.0, "primary"),
            # Post-cutoff: stays at 95.0 -> 0 phantom spend; then transient bounce to 99.0 then back to 94.0 -> only 1.0 real spend!
            (c_cut + 10_000, "codex", "pro", None, 0, 0, None, 0, 0, 95.0, "primary"),
            (c_cut + 20_000, "codex", "pro", None, 0, 0, None, 0, 0, 99.0, "primary"),
            (c_cut + 30_000, "codex", "pro", None, 0, 0, None, 0, 0, 94.0, "primary"),
        ]
        rb_cred = module.build_codex_reconciliation(
            quota_events=q_cred,
            records_compact=[(c_cut + 25_000, 0.04, 1000, 100, "gpt-6.3-astra", "primary", False)],
            source_labels={"primary": "P"},
            cutoff_ms=c_cut,
            end_ms_excl=None,
            now_ms=c_cut + 60_000,
        )
        cl = rb_cred["credits_ledger"]
        assert cl is not None
        self.assertAlmostEqual(cl["total_credits_spent"], 1.0, places=3)
        self.assertGreaterEqual(cl["points"][0][0], c_cut, "Clipped credit anchor display ts must clamp to cutoff_ms")

        # >400 credit points downsampling preserves exact sum of delta_c and cost
        raw_cpts = [[base_ms, 600.0, 0.0, 0.0, None, 0, 0, False]] + [
            [base_ms + i * 1000, 600.0 - i, 1.0, 0.04, 0.04, 1, 100, False] for i in range(1, 501)
        ]
        ds_cpts = module._downsample_credit_points(raw_cpts, max_points=400)
        self.assertLessEqual(len(ds_cpts), 400)
        self.assertAlmostEqual(sum(p[2] for p in ds_cpts), 500.0, places=3)
        self.assertAlmostEqual(sum(p[3] for p in ds_cpts), 20.0, places=3)

        # _downsample_recon_points must NOT merge unaccounted (reqs=0) into fully priced (reqs==priced>0)
        raw_rpts = [[base_ms, 100.0, 0.0, 0.0, 0, 0, 0, 0, 0.0, 0.0, None, False, 0.0]]
        for i in range(1, 451):
            is_unacc = (i % 2 == 0)
            raw_rpts.append([
                base_ms + i * 1000, max(0.0, 100.0 - i * 0.1), 0.1,
                0.0 if is_unacc else 1.0,
                0 if is_unacc else 1,
                0 if is_unacc else 1000,
                0 if is_unacc else 1,
                0, float(i), i * 0.1, 1000.0, False, 0.0,
            ])
        ds_rpts = module._downsample_recon_points(raw_rpts, max_points=400)
        self.assertTrue(
            all(not (p[4] > 0 and p[4] == p[6] and p[3] < p[2] * 9.5) for p in ds_rpts[1:]),
            "Unaccounted drops must never be folded into fully-priced step points",
        )

        # 8) [C-P3-3] _safe_error_text space paths & extra roots + _format_quota 30d label
        err_space = module._safe_error_text(RuntimeError("unable to open database file: /Volumes/Mac Mini/.codex/logs_2.sqlite"))
        self.assertNotIn("Mac Mini", err_space)
        self.assertNotIn("logs_2.sqlite", err_space)
        err_data = module._safe_error_text(RuntimeError("open failed /data/alice/.codex/sessions/a.jsonl"))
        self.assertNotIn("alice", err_data)
        fq = module._format_quota({"ts_ms": base_ms, "primary": {"used_percent": 25.0, "window_minutes": 43200, "resets_at": rst_a}})
        self.assertEqual(fq["buckets"][0]["window"], "30d")

        # 9) [C-P1-11..13, C-P2-8..11, C-P3-4..6] Service & UI structural invariants
        svc_src = (ROOT / "service.mjs").read_text(encoding="utf-8")
        ui_src = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        self.assertIn("MAX_WORKER_STDIN_BYTES", svc_src)
        self.assertIn("sizeErr.statusCode = 413", svc_src)
        self.assertIn("sanitizeErrorPaths(error?.message || String(error))", svc_src)
        self.assertIn('state.activeTab !== "reconcile" && state.data?.zst?.indexing', ui_src)
        self.assertIn("pricedCost += c;", ui_src)
        self.assertIn("const avgUpc = pricedSpent > 1e-4 && pricedCost > 0 ? pricedCost / pricedSpent : null;", ui_src)
        self.assertIn("if (p[4] != null && Number(p[3] || 0) > 0)", ui_src)
        self.assertIn("reconcileFetchSeq += 1;", ui_src)
        self.assertIn("const flushBotSeg = () =>", ui_src)
        self.assertIn("const [s, e] = s0 <= e0 ? [s0, e0] : [e0, s0];", ui_src)

    def test_v184_round8_audit_regressions(self) -> None:
        """Verify all Round 8 fixes across Codex backend, SQLite safety, Fast/Std speed split, reconciliation, service, and UI."""
        self.assertEqual(module.PARSER_REV, 7)
        self.assertEqual(module.SQLITE_TIMING_INGEST_REV, 2)
        self.assertEqual(module.MIN_STEADY_DECODE_TOKENS, 150)

        def _swap_env(home_d: Path, cache_d: Path, cfg_d: Path) -> dict[str, str | None]:
            keys = ("HOME", "CODEX_HOME", "CODEX_USAGE_CACHE_DIR", "CODEX_USAGE_CONFIG_DIR", "CODEX_USAGE_SETTINGS_PATH")
            prev = {k: os.environ.get(k) for k in keys}
            os.environ["HOME"] = str(home_d)
            os.environ["CODEX_HOME"] = str(home_d / ".codex")
            os.environ["CODEX_USAGE_CACHE_DIR"] = str(cache_d)
            os.environ["CODEX_USAGE_CONFIG_DIR"] = str(cfg_d)
            os.environ["CODEX_USAGE_SETTINGS_PATH"] = str(cfg_d / "settings.json")
            module._SETTINGS_CACHE = None
            return prev

        def _restore_env(prev: dict[str, str | None]) -> None:
            for k, v in prev.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            module._SETTINGS_CACHE = None

        # 1) [C-P0-1] all -> 7d -> today switch with warm _hist_col must NEVER raise UnboundLocalError
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            codex_home = home / ".codex"
            old_day = datetime.now(timezone.utc) - timedelta(days=25)
            old_dir = codex_home / "sessions" / old_day.strftime("%Y/%m/%d")
            old_dir.mkdir(parents=True, exist_ok=True)
            now_dt = datetime.now(timezone.utc)
            new_dir = codex_home / "sessions" / now_dt.strftime("%Y/%m/%d")
            new_dir.mkdir(parents=True, exist_ok=True)

            old_ts = int(old_day.timestamp() * 1000)
            new_ts = int(now_dt.timestamp() * 1000)
            old_iso = old_day.isoformat().replace("+00:00", "Z")
            new_iso = now_dt.isoformat().replace("+00:00", "Z")
            old_f = old_dir / f"rollout-{old_day.strftime('%Y-%m-%dT%H-%M-%S')}-aaaaaaaa-1111-2222-3333-444444444444.jsonl"
            old_f.write_text(
                json.dumps({
                    "timestamp": old_iso,
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_old1111111111111111",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 300, "reasoning_output_tokens": 0},
                    },
                }) + "\n",
                encoding="utf-8",
            )
            old_mtime = old_day.timestamp()
            os.utime(old_f, (old_mtime, old_mtime))

            new_f = new_dir / f"rollout-{now_dt.strftime('%Y-%m-%dT%H-%M-%S')}-bbbbbbbb-1111-2222-3333-444444444444.jsonl"
            new_f.write_text(
                json.dumps({
                    "timestamp": new_iso,
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "resp_new2222222222222222",
                        "model": "gpt-6.3-astra",
                        "usage": {"input_tokens": 2000, "cached_input_tokens": 1500, "output_tokens": 400, "reasoning_output_tokens": 0},
                    },
                }) + "\n",
                encoding="utf-8",
            )

            # Force cold-jsonl sharding so _hist_col is materialized on "all"
            old_env = _swap_env(home, root / "cache", root / "cfg")
            orig_thresh = module.COLD_JSONL_THRESHOLD
            try:
                module.COLD_JSONL_THRESHOLD = 0
                store = module.CodexUsageStore(allow_bg_zst=False)
                rep_all = store.query_report(period="all")
                self.assertEqual(rep_all["totals"]["requests"], 2)
                self.assertIsNotNone(store._hist_col)
                # Mutate today's file so load() recomputes instead of hitting _enriched_key cache, hitting elif _hist_col!
                with new_f.open("a", encoding="utf-8") as fh:
                    fh.write(
                        json.dumps({
                            "timestamp": (now_dt + timedelta(seconds=2)).isoformat().replace("+00:00", "Z"),
                            "type": "token_usage_record",
                            "payload": {
                                "response_id": "resp_new3333333333333333",
                                "model": "gpt-6.3-astra",
                                "usage": {"input_tokens": 2200, "cached_input_tokens": 1800, "output_tokens": 350, "reasoning_output_tokens": 0},
                            },
                        }) + "\n"
                    )
                rep_7d = store.query_report(period="7d")
                self.assertEqual(rep_7d["totals"]["requests"], 2)
                rep_today = store.query_report(period="today")
                self.assertEqual(rep_today["totals"]["requests"], 2)
            finally:
                module.COLD_JSONL_THRESHOLD = orig_thresh
                _restore_env(old_env)

        # 2) [C-P0-2] Mid-stream disconnect/retry poisoning: lookup_with_id prioritizes response_id & prefix parity;
        #    rollout parser clears Attempt-1 on prefix shift; 4 enrichment paths reject reas==0 && first_item_type=="reasoning"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_env = _swap_env(root / "home", root / "cache", root / "cfg")
            try:
                sq = module.SqliteTimingStore()
                sq._loaded = True
                sq._state["wal_mode_used"] = "wal_ro_short"
                t0 = 1_767_000_000_000
                # Span 0: abandoned Attempt 1 (rs_0123...) 300s earlier, no resp_id
                sq._commit_span({
                    "thread_id": "t-retry",
                    "send_ms": t0,
                    "first_item_ms": t0 + 1000,
                    "first_item_type": "reasoning",
                    "done_ms": t0 + 300_000,
                    "resp_id": "",
                    "item_ids": ["rs_0123456789abcdef00000001"],
                })
                # Span 1: winning Attempt 2 (msg_fedc...) 5s duration with resp_id
                sq._commit_span({
                    "thread_id": "t-retry",
                    "send_ms": t0 + 295_000,
                    "first_item_ms": t0 + 296_000,
                    "first_item_type": "message",
                    "done_ms": t0 + 300_000,
                    "resp_id": "resp_fedcba987654321000000001",
                    "item_ids": ["msg_fedcba987654321000000002"],
                })
                sp_hit, _ = sq.lookup_with_id(
                    item_ids=["rs_0123456789abcdef00000001", "msg_fedcba987654321000000002"],
                    response_id="resp_fedcba987654321000000001",
                    thread_id="t-retry",
                    end_ms=t0 + 300_000,
                )
                assert sp_hit is not None
                self.assertEqual(sp_hit["resp_id"], "resp_fedcba987654321000000001")
                self.assertEqual(sp_hit["send_ms"], t0 + 295_000)

                # Rollout parser clears Attempt-1 rs_0123... when Attempt-2 msg_fedc... arrives
                lines_retry = [
                    json.dumps({"timestamp": "2026-12-28T10:00:00.000Z", "type": "response_item", "payload": {"type": "message", "role": "user"}}).encode(),
                    json.dumps({"timestamp": "2026-12-28T10:00:02.000Z", "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": t0 + 1000, "completed_at_ms": t0 + 2000, "item": {"type": "Reasoning", "id": "rs_0123456789abcdef00000001"}}}).encode(),
                    json.dumps({"timestamp": "2026-12-28T10:04:58.000Z", "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": t0 + 296_000, "completed_at_ms": t0 + 298_000, "item": {"type": "AgentMessage", "id": "msg_fedcba987654321000000002"}}}).encode(),
                    json.dumps({"timestamp": "2026-12-28T10:05:00.000Z", "type": "token_usage_record", "payload": {"response_id": "resp_fedcba987654321000000001", "model": "gpt-6.3-astra", "usage": {"input_tokens": 1000, "cached_input_tokens": 900, "output_tokens": 300, "reasoning_output_tokens": 0}}}).encode(),
                ]
                recs_r, _ = module._parse_rollout_bytes_iter(iter(lines_retry), Path("rollout-2026-12-28T10-00-00-t-retry.jsonl"))
                self.assertEqual(len(recs_r), 1)
                self.assertEqual(recs_r[0]["item_ids"], ["msg_fedcba987654321000000002"])
                self.assertEqual(recs_r[0]["rollout_first_item_type"], "message")

                # Impossible pair (reas==0 & first_item_type=="reasoning") rejected from steady decode across all 4 paths
                imp_raw = module._make_raw_record(
                    thread_id="t-imp", step=1, ts_ms=t0 + 60_000, response_id="resp_imp1",
                    model="gpt-6.3-astra", effort="", service_tier="", originator="Codex",
                    inp=1000, cr=900, cw=0, out_t=300, reas_t=0,
                    prev_boundary_ms=t0, prev_boundary_kind="user_msg",
                    first_item_ms=t0 + 1000, first_item_type="reasoning", first_msg_ms=None,
                    reasoning_ms=500, last_item_done_ms=t0 + 60_000,
                    has_tool_call=False, has_message=True, item_ids=[],
                )
                e_imp = module.enrich_record(imp_raw, None)
                self.assertNotEqual(e_imp["speed_kind"], "decode")
                packed_imp = module._pack_raw_records([imp_raw])
                self.assertNotEqual(module._enrich_packed_hist_row(packed_imp[0])["speed_kind"], "decode")
                self.assertNotEqual(module._enrich_packed_hist_rows(packed_imp)[0]["speed_kind"], "decode")
                col_imp = module.HistColumnStore(capacity=1)
                col_imp.append_packed_rows(packed_imp, module._current_tz_sig(), "primary", set(), {}, tier_cache={}, eff_cache={}, price_cache={})
                self.assertNotEqual(col_imp.materialize_row(0)["speed_kind"], "decode")

                # Stale SQLite cache with ingest_rev=1 must automatically invalidate on load
                stale_sq_p = root / "stale_sq.json"
                stale_sq_p.write_text(json.dumps({"version": module.CACHE_VERSION, "ingest_rev": 1, "spans": [{"send_ms": t0}]}), encoding="utf-8")
                sq_stale = module.SqliteTimingStore()
                sq_stale._cache_path = stale_sq_p
                sq_stale._load_cache()
                self.assertEqual(sq_stale._state["spans"], [])
                self.assertEqual(sq_stale._state["ingest_rev"], module.SQLITE_TIMING_INGEST_REV)
            finally:
                _restore_env(old_env)

        # 3) [C-P1-1, C-P1-2, C-P0-3] Compaction duration==0, turn_aborted excluded from avg latency/speed & kept in detail, hung stall downgraded
        t_base = 1_767_050_000_000
        comp_raw = module._make_raw_record(
            thread_id="t-comp", step=1, ts_ms=t_base + 72_000, response_id="resp_comp",
            model="gpt-6.3-astra", effort="", service_tier="", originator="Codex",
            inp=50000, cr=0, cw=0, out_t=2000, reas_t=0,
            prev_boundary_ms=t_base, prev_boundary_kind="user_msg",
            first_item_ms=None, first_item_type="", first_msg_ms=None,
            reasoning_ms=0, last_item_done_ms=None,
            has_tool_call=False, has_message=False, item_ids=[], is_compaction=True,
        )
        self.assertEqual(module.enrich_record(comp_raw, None)["duration_ms"], 0)
        p_comp = module._pack_raw_records([comp_raw])
        self.assertEqual(module._enrich_packed_hist_row(p_comp[0])["duration_ms"], 0)
        self.assertEqual(module._enrich_packed_hist_rows(p_comp)[0]["duration_ms"], 0)

        # Hung stall (>=60s decode at <5 tok/s) downgraded to e2e
        hung_raw = module._make_raw_record(
            thread_id="t-hung", step=1, ts_ms=t_base + 200_000, response_id="resp_hung",
            model="gpt-6.3-astra", effort="", service_tier="", originator="Codex",
            inp=1000, cr=800, cw=0, out_t=300, reas_t=0,
            prev_boundary_ms=t_base, prev_boundary_kind="user_msg",
            first_item_ms=t_base + 2_000, first_item_type="message", first_msg_ms=t_base + 2_000,
            reasoning_ms=0, last_item_done_ms=t_base + 200_000,
            has_tool_call=False, has_message=True, item_ids=[],
        )
        self.assertEqual(module.enrich_record(hung_raw, None)["speed_kind"], "e2e")

        # turn_aborted tags preceding turn is_aborted=True & clears items; detail keeps duration, aggregates/series exclude
        ab_lines = [
            json.dumps({"timestamp": "2026-12-28T11:00:00.000Z", "type": "response_item", "payload": {"type": "message", "role": "user"}}).encode(),
            json.dumps({"timestamp": "2026-12-28T11:01:00.000Z", "type": "event_msg", "payload": {"type": "item_completed", "started_at_ms": t_base + 1_000, "completed_at_ms": t_base + 60_000, "item": {"type": "AgentMessage", "id": "msg_ab1"}}}).encode(),
            json.dumps({"timestamp": "2026-12-28T11:01:00.000Z", "type": "token_usage_record", "payload": {"response_id": "resp_ab1", "model": "gpt-6.3-astra", "usage": {"input_tokens": 1000, "cached_input_tokens": 500, "output_tokens": 400, "reasoning_output_tokens": 0}}}).encode(),
            json.dumps({"timestamp": "2026-12-28T11:01:01.000Z", "type": "event_msg", "payload": {"type": "turn_aborted"}}).encode(),
            json.dumps({"timestamp": "2026-12-28T11:01:05.000Z", "type": "token_usage_record", "payload": {"response_id": "resp_ok2", "model": "gpt-6.3-astra", "usage": {"input_tokens": 1000, "cached_input_tokens": 500, "output_tokens": 200, "reasoning_output_tokens": 0}}}).encode(),
        ]
        recs_ab, _ = module._parse_rollout_bytes_iter(iter(ab_lines), Path("rollout-2026-12-28T11-00-00-t-ab.jsonl"))
        self.assertEqual(len(recs_ab), 2)
        self.assertTrue(recs_ab[0]["is_aborted"])
        self.assertEqual(recs_ab[1]["prev_boundary_kind"], "turn_aborted")
        enr_ab = [module.enrich_record(r, None) for r in recs_ab]
        self.assertGreater(enr_ab[0]["duration_ms"], 50_000)
        tot_ab, _ = module._aggregate_records(enr_ab)
        self.assertEqual(tot_ab["requests"], 2)
        # Aborted 60s turn must NOT pull avg_duration_ms up to ~32s (only ok turn ~4s counted!)
        self.assertLess(tot_ab["avg_duration_ms"], 10_000)

        # 4) [C-P3-4] Fast vs Standard avg_speed split in both recent & HistColumnStore
        fast_raw = module._make_raw_record(
            thread_id="t-sp", step=1, ts_ms=t_base + 5_000, response_id="resp_f1",
            model="gpt-6.3-astra", effort="", service_tier="priority", originator="Codex",
            inp=1000, cr=800, cw=0, out_t=400, reas_t=0,
            prev_boundary_ms=t_base, prev_boundary_kind="user_msg",
            first_item_ms=t_base + 1_000, first_item_type="message", first_msg_ms=t_base + 1_000,
            reasoning_ms=0, last_item_done_ms=t_base + 5_000,
            has_tool_call=False, has_message=True, item_ids=[],
        )
        std_raw = module._make_raw_record(
            thread_id="t-sp", step=2, ts_ms=t_base + 15_000, response_id="resp_s1",
            model="gpt-6.3-astra", effort="", service_tier="", originator="Codex",
            inp=1000, cr=800, cw=0, out_t=400, reas_t=0,
            prev_boundary_ms=t_base + 6_000, prev_boundary_kind="user_msg",
            first_item_ms=t_base + 7_000, first_item_type="message", first_msg_ms=t_base + 7_000,
            reasoning_ms=0, last_item_done_ms=t_base + 15_000,
            has_tool_call=False, has_message=True, item_ids=[],
        )
        tot_sp, mods_sp = module._aggregate_records([module.enrich_record(fast_raw, None), module.enrich_record(std_raw, None)])
        self.assertAlmostEqual(tot_sp["avg_speed_fast"], 100.0, places=1)
        self.assertAlmostEqual(tot_sp["avg_speed_std"], 50.0, places=1)
        self.assertEqual(tot_sp["speed_count_fast"], 1)
        self.assertEqual(tot_sp["speed_count_std"], 1)
        self.assertAlmostEqual(mods_sp[0]["avg_speed_fast"], 100.0, places=1)
        self.assertAlmostEqual(mods_sp[0]["avg_speed_std"], 50.0, places=1)

        col_sp = module.HistColumnStore(capacity=2)
        col_sp.append_packed_rows(module._pack_raw_records([fast_raw, std_raw]), module._current_tz_sig(), "primary", set(), {}, tier_cache={}, eff_cache={}, price_cache={})
        col_sp.finalize(set(), {})
        h_agg, _, _, _, _ = col_sp.build_indices(0, build_by_source=False)
        h_tot, h_mods = module._merge_finalize_agg(h_agg, ({}, [], 0))
        self.assertAlmostEqual(h_tot["avg_speed_fast"], 100.0, places=1)
        self.assertAlmostEqual(h_tot["avg_speed_std"], 50.0, places=1)
        self.assertAlmostEqual(h_mods[0]["avg_speed_fast"], 100.0, places=1)
        self.assertAlmostEqual(h_mods[0]["avg_speed_std"], 50.0, places=1)

        # 5) [C-P2-1] Zero-damage SQLite: -wal WITHOUT -shm in writable dir must NEVER create -shm!
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codex_d = root / "home" / ".codex"
            codex_d.mkdir(parents=True, exist_ok=True)
            db_p = codex_d / "logs_2.sqlite"
            conn = sqlite3.connect(str(db_p))
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE logs (id INTEGER PRIMARY KEY, ts INTEGER, ts_nanos INTEGER, thread_id TEXT, target TEXT, feedback_log_body TEXT)")
            conn.execute("INSERT INTO logs VALUES (1, ?, 0, 'tid1', 'feedback_tags', 'endpoint=\"/responses\"')", (int(time.time()),))
            conn.commit()
            conn.close()
            # Simulate orphan -wal without -shm in writable dir
            wal_p = Path(str(db_p) + "-wal")
            shm_p = Path(str(db_p) + "-shm")
            if shm_p.exists():
                shm_p.unlink()
            wal_p.write_bytes(b"")
            self.assertFalse(shm_p.exists())
            old_env = _swap_env(root / "home", root / "cache", root / "cfg")
            try:
                sq_ro = module.SqliteTimingStore()
                st_ro = sq_ro.sync_incremental(codex_d)
                self.assertEqual(st_ro["mode"], "immutable_ro")
                self.assertFalse(shm_p.exists(), "Reading -wal without -shm must NEVER create -shm inside .codex")
            finally:
                _restore_env(old_env)

        # 6) [C-P1-3, C-P2-2, C-P2-3, C-P2-6, C-P3-3, C-P3-4] Recon monotonicity, credits isolation, bounded zst, 35d lead-in, fork guard, hard cap, promo ts
        base_ms = int(datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
        rst_1 = (base_ms // 1000) + 7 * 86400
        rst_2 = rst_1 + 2 * 86400
        q_ov = [
            (base_ms + 0, "codex", "pro", 10.0, 10080, rst_1, None, 0, 0, 500.0, "primary"),
            (base_ms + 60_000, "codex", "pro", 5.0, 10080, rst_2, None, 0, 0, 100.0, "mini"),
            (base_ms + 120_000, "codex", "pro", 20.0, 10080, rst_1, None, 0, 0, 495.0, "primary"),
            (base_ms + 180_000, "codex", "pro", 15.0, 10080, rst_2, None, 0, 0, 96.0, "mini"),
            (base_ms + 300_000, "codex", "pro", 30.0, 10080, rst_1, None, 0, 0, 490.0, "primary"),
        ]
        rb_ov = module.build_codex_reconciliation(
            quota_events=q_ov,
            records_compact=[],
            source_labels={"primary": "P", "mini": "M"},
            cutoff_ms=None,
            end_ms_excl=None,
            now_ms=base_ms + 400_000,
        )
        s_ov = rb_ov["series"][0]
        pts_ov = s_ov["points"]
        for i_p in range(1, len(pts_ov)):
            self.assertGreaterEqual(pts_ov[i_p][0], pts_ov[i_p - 1][0], "step_points must be strictly monotonic in ts")
        for ep in s_ov["episodes"]:
            self.assertGreaterEqual(ep["t1"], ep["t0"], "No negative-duration episode/reset allowed")
        # Latest observation is primary at +300s (used=30% -> rem=70%), NOT mini's +180s (rem=85%)!
        self.assertAlmostEqual(s_ov["current_rem_pct"], 70.0, places=1)
        # Divergent multi-account credits (500->490 = 10 spent on primary + 100->96 = 4 spent on mini = 14 total, ZERO fake 400-credit topup!)
        cl_ov = rb_ov["credits_ledger"]
        assert cl_ov is not None
        self.assertAlmostEqual(cl_ov["total_credits_spent"], 14.0, places=2)
        self.assertFalse(any(e["kind"] == "topup" for e in cl_ov["episodes"]))

        # Bounded stream cap raises RuntimeError
        with self.assertRaises(RuntimeError):
            list(module._iter_bounded_chunks_to_lines(iter([b"a" * 100, b"b" * 100]), max_total_bytes=150))

        # 35-day quota lookback preserves 30d window files
        self.assertTrue(module._file_could_overlap_quota_range("sessions/2026/11/a.jsonl", (base_ms / 1000.0) - 25 * 86400, base_ms, None))

        # _ForkReplayGuard tolerates ts_ms < first_ts ancestor events
        fg = module._ForkReplayGuard()
        fg.observe_line_ts(base_ms + 10_000)
        fg.observe_session_meta("child-tid", "parent-tid")
        fg.observe_line_ts(base_ms)  # older ancestor timestamp
        self.assertTrue(fg.burst_active)

        # _downsample_recon_points hard cap <= max_points even with 60 resets
        many_resets = []
        for w_i in range(60):
            t_w = base_ms + w_i * 10_000
            many_resets.append([t_w, 100.0, 0.0, 0.0, 0, 0, 0, w_i, 0.0, 0.0, None, w_i > 0, 0.0])
            for k_i in range(1, 10):
                many_resets.append([t_w + k_i * 100, 100.0 - k_i, 1.0, 1.0, 1, 100, 1, w_i, float(k_i), float(k_i), 100.0, False, 0.0])
        ds_hard = module._downsample_recon_points(many_resets, max_points=400)
        self.assertLessEqual(len(ds_hard), 400)

        # _resolve_price_mult honors historical ts_sec vs post-promo ts_sec
        promo_model = sorted(module.ULTRAFAST_PROMO_MODELS)[0]
        pm_before = module._resolve_price_mult(promo_model, "ultrafast", ts_sec=module.ULTRAFAST_PROMO_END_TS - 86400)
        pm_after = module._resolve_price_mult(promo_model, "ultrafast", ts_sec=module.ULTRAFAST_PROMO_END_TS + 86400)
        assert pm_before is not None and pm_after is not None
        self.assertEqual(pm_before[4], 3.0)
        self.assertNotEqual(pm_after[4], 3.0)

        # 7) Service & UI Round 8 structural invariants
        svc_src = (ROOT / "service.mjs").read_text(encoding="utf-8")
        ui_src = (ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        css_src = (ROOT / "ui" / "style.css").read_text(encoding="utf-8")
        self.assertIn("safeTailChars(sanitizeErrorPaths(trimmedStderr), 240)", svc_src)
        self.assertIn("lastQuotaIndexing", svc_src)
        self.assertIn("function fmtModelSpeedSplit(", ui_src)
        self.assertIn("const normKey = currentReconcileReqKey();", ui_src)
        self.assertIn("(b.dt || 0) - (a.dt || 0)", ui_src)
        self.assertIn("(Date.now() - selectInteractAt) > 400", ui_src)
        self.assertIn("@container (max-width: 356px)", css_src)


if __name__ == "__main__":
    unittest.main()

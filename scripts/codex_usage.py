#!/usr/bin/env python3
"""Read-only local Codex GPT telemetry engine (TTFT, thinking latency, decode speed, cost & quota).

Security & Safety Guarantees:
- Strictly read-only on ~/.codex/sessions/**/*.jsonl (and optional archived_sessions).
- Never reads ~/.codex/auth.json, ~/.codex/config.toml, or any credentials/API keys.
- Never stores or emits prompt, assistant reply, thinking text, tool arguments, or tool outputs.
- WAL-safe SQLite access to ~/.codex/logs_2.sqlite (when enabled by settings):
    * When -wal and -shm are absent (Codex cleanly exited): opens with `mode=ro&immutable=1`
      pure pread() so SQLite NEVER creates -shm/-wal files or triggers a checkpoint.
    * When active -wal/-shm exist (Codex running): opens with `mode=ro`, sets
      `PRAGMA query_only = ON` and short `busy_timeout`, runs a single indexed incremental
      query (`WHERE id > last_id`), and immediately closes the connection in `finally`
      so WAL read marks are never pinned.
    * Never writes any file inside ~/.codex/; all local cache/settings live in
      ~/.cache/codex-gpt-usage/ (0700/0600) and ~/.config/codex-gpt-usage/ (0700/0600).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote as url_quote

CACHE_VERSION = 1
SERIES_BUCKET_THRESHOLD = 4000
SERIES_TARGET_TIME_SLOTS = 1200
SQLITE_MAX_ROWS_PER_SCAN = 30000
SQLITE_SPAN_RETENTION_SEC = 14 * 86400
SQLITE_MAX_SPANS = 30000

DEFAULT_UI_SETTINGS: dict[str, Any] = {
    "lang": "auto",  # "auto" | "zh" | "en"
    "default_period": "today",  # "1h" | "today" | "7d" | "30d" | "all"
    "rows_per_page": 20,  # 1..500
    "auto_refresh_sec": 10,  # 0 | 5 | 10 | 30
    "default_x_scale": "active",  # "active" | "linear"
    "default_additive_mode": "cumulative",  # "cumulative" | "per_call"
    "semantic_colors": True,
    "use_logs_sqlite": True,  # WAL-safe incremental read of logs_2.sqlite (False = pure plaintext rollout mode)
    "include_archived": False,  # Also scan ~/.codex/archived_sessions
    "show_quota": True,  # Show official rate_limits embedded in local rollout logs
}

VALID_LANGS = {"auto", "zh", "en"}
VALID_DEFAULT_PERIODS = {"1h", "today", "7d", "30d", "all"}
VALID_AUTO_REFRESH_SECS = {0, 5, 10, 30}
VALID_X_SCALES = {"active", "linear"}
VALID_ADDITIVE_MODES = {"cumulative", "per_call"}

# Reference list pricing ($ per 1M tokens): (uncached_input, output, cache_read, cache_write)
# Priority / fast service tier applies tier multiplier where noted (e.g. 2x).
MODEL_PRICES: dict[str, tuple[float, float, float, float]] = {
    "gpt-6.3-astra": (4.00, 20.00, 0.20, 5.00),
    "gpt-6.2-astra": (4.00, 20.00, 0.20, 5.00),
    "gpt-6.2-sol": (2.00, 10.00, 0.10, 2.50),
    "gpt-6.1-sol": (2.00, 10.00, 0.10, 2.50),
    "gpt-6.1-terra": (1.50, 7.50, 0.075, 1.875),
    "gpt-6-astra": (10.00, 50.00, 1.00, 12.50),
    "gpt-6-sol": (2.00, 10.00, 0.10, 2.50),
    "gpt-6-luna": (0.75, 4.50, 0.075, 0.9375),
    "gpt-5.6-sol": (2.00, 10.00, 0.10, 2.50),
    "gpt-5.6-terra": (1.50, 7.50, 0.075, 1.875),
    "gpt-5.6-luna": (0.75, 4.50, 0.075, 0.9375),
    "gpt-5.5": (2.50, 15.00, 0.25, 3.125),
    "gpt-5.4": (2.50, 15.00, 0.25, 3.125),
    "gpt-5.4-mini": (0.75, 4.50, 0.075, 0.9375),
    "gpt-5.3-codex": (1.75, 14.00, 0.175, 2.1875),
    "gpt-5.3-codex-spark": (0.50, 4.00, 0.05, 0.625),
    "gpt-5.2": (1.75, 14.00, 0.175, 2.1875),
    "gpt-5.1": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5.1-codex": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5.1-codex-mini": (0.25, 2.00, 0.025, 0.3125),
    "gpt-5": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5-mini": (0.25, 2.00, 0.025, 0.3125),
    "gpt-5-nano": (0.05, 0.40, 0.005, 0.0625),
    "o3": (2.00, 8.00, 0.50, 2.50),
    "o3-mini": (1.10, 4.40, 0.55, 1.375),
    "o4-mini": (1.10, 4.40, 0.275, 1.375),
    "gpt-4.1": (2.00, 8.00, 0.50, 2.50),
    "gpt-4.1-mini": (0.40, 1.60, 0.10, 0.50),
    "gpt-4.1-nano": (0.10, 0.40, 0.025, 0.125),
}

PRIORITY_MULTIPLIER_BY_MODEL: dict[str, float] = {
    "gpt-6-astra": 2.5,
}
DEFAULT_PRIORITY_MULTIPLIER = 2.0
ULTRAFAST_MULTIPLIER = 6.0

_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_DATE_SUFFIX = re.compile(r"-20\d{2}-\d{2}-\d{2}$")
_RE_THREAD_IN_BODY = re.compile(r"thread_id=([0-9a-fA-F-]{36})")
_RE_OUTPUT_ITEM = re.compile(r'Output item item_type="([^"]+)" item_id="([^"]+)"')
_RE_LAST_RESP_ID = re.compile(r'last_model_response_id="([^"]+)"')
_RE_LOG_MODEL = re.compile(r'\bmodel="([^"]+)"')
_RE_LOG_EFFORT = re.compile(r'\beffort=Some\(([^)]+)\)')
_RE_LOG_TIER = re.compile(r'"service_tier":"([^"]+)"')
_RE_EXEC_THREAD = re.compile(r'\bexec thread_id=([0-9a-fA-F-]{36})')


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if isinstance(val, bool):
            return default
        if isinstance(val, int):
            return val
        f = float(val)
        return int(f) if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _codex_home() -> Path:
    override = os.environ.get("CODEX_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".codex"


def _cache_dir() -> Path:
    override = os.environ.get("CODEX_USAGE_CACHE_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cache" / "codex-gpt-usage"


def _settings_path() -> Path:
    override = os.environ.get("CODEX_USAGE_SETTINGS_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "codex-gpt-usage" / "settings.json"


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=str(path.parent))
    try:
        try:
            os.chmod(tmp_name, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def sanitize_settings(raw: dict[str, Any] | None, base: dict[str, Any] | None = None) -> dict[str, Any]:
    out = dict(DEFAULT_UI_SETTINGS if base is None else base)
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get("lang"), str) and raw["lang"] in VALID_LANGS:
        out["lang"] = raw["lang"]
    if isinstance(raw.get("default_period"), str) and raw["default_period"] in VALID_DEFAULT_PERIODS:
        out["default_period"] = raw["default_period"]
    if "rows_per_page" in raw:
        rpp = _safe_int(raw["rows_per_page"], out["rows_per_page"])
        out["rows_per_page"] = max(1, min(500, rpp))
    if "auto_refresh_sec" in raw:
        ars = _safe_int(raw["auto_refresh_sec"], out["auto_refresh_sec"])
        if ars in VALID_AUTO_REFRESH_SECS:
            out["auto_refresh_sec"] = ars
    if isinstance(raw.get("default_x_scale"), str) and raw["default_x_scale"] in VALID_X_SCALES:
        out["default_x_scale"] = raw["default_x_scale"]
    if isinstance(raw.get("default_additive_mode"), str) and raw["default_additive_mode"] in VALID_ADDITIVE_MODES:
        out["default_additive_mode"] = raw["default_additive_mode"]
    for bkey in ("semantic_colors", "use_logs_sqlite", "include_archived", "show_quota"):
        if isinstance(raw.get(bkey), bool):
            out[bkey] = raw[bkey]
    return out


def load_ui_settings() -> dict[str, Any]:
    path = _settings_path()
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            return sanitize_settings(raw)
    except (OSError, json.JSONDecodeError, ValueError):
        pass
    return dict(DEFAULT_UI_SETTINGS)


def save_ui_settings(patch: dict[str, Any] | None = None, *, reset: bool = False) -> dict[str, Any]:
    cur = dict(DEFAULT_UI_SETTINGS) if reset else load_ui_settings()
    merged = sanitize_settings(patch or {}, cur) if not reset else cur
    _atomic_write_json(_settings_path(), merged)
    return merged


def parse_iso_ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value:
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # Handle arbitrary subsecond precision safely across Python 3.9+
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.(\d+))?(.*)$", s)
    if m:
        base, _, frac, tz = m.groups()
        if frac:
            frac_norm = (frac[:6]).ljust(6, "0")
            s = f"{base}.{frac_norm}{tz}"
        else:
            s = f"{base}{tz}"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(round(dt.timestamp() * 1000))
    except ValueError:
        return None


def normalize_model(raw: str | None) -> str:
    if not raw:
        return "unknown"
    s = str(raw).strip()
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    s_low = s.lower()
    s_low = _RE_DATE_SUFFIX.sub("", s_low)
    return s_low or "unknown"


def estimate_cost(
    model: str,
    input_total: int,
    cached_input: int,
    cache_write: int,
    output_tokens: int,
    service_tier: str = "",
) -> float | None:
    norm = normalize_model(model)
    price = MODEL_PRICES.get(norm)
    if price is None:
        # Prefix fallback (e.g., gpt-6.3-astra-preview -> gpt-6.3-astra)
        for key in sorted(MODEL_PRICES.keys(), key=len, reverse=True):
            if norm.startswith(key + "-") or norm.startswith(key + "."):
                price = MODEL_PRICES[key]
                break
    if price is None:
        return None
    p_in, p_out, p_cr, p_cw = price
    uncached = max(0, input_total - cached_input)
    base_cost = (
        (uncached * p_in)
        + (cached_input * p_cr)
        + (cache_write * p_cw)
        + (output_tokens * p_out)
    ) / 1_000_000.0
    tier = (service_tier or "").strip().lower()
    mult = 1.0
    if tier in ("priority", "fast"):
        mult = PRIORITY_MULTIPLIER_BY_MODEL.get(norm, DEFAULT_PRIORITY_MULTIPLIER)
    elif tier == "ultrafast":
        mult = ULTRAFAST_MULTIPLIER
    return round(base_cost * mult, 6)


def _sqlite_readonly_uri(db_path: Path, immutable: bool) -> str:
    # Properly percent-encode path characters (#, ?, %, spaces) for SQLite URI safety
    resolved = str(db_path.resolve())
    encoded = url_quote(resolved, safe="/:")
    if immutable:
        return f"file:{encoded}?mode=ro&immutable=1"
    return f"file:{encoded}?mode=ro"


class SqliteTimingStore:
    """WAL-safe incremental reader for ~/.codex/logs_2.sqlite.

    Never writes to ~/.codex/. Holds read snapshots for milliseconds only, immediately
    closing the SQLite connection after fetching rows with `id > last_id`.
    """

    def __init__(self) -> None:
        self._cache_path = _cache_dir() / "sqlite-timing-cache-v1.json"
        self._loaded = False
        self._state: dict[str, Any] = self._empty_state()
        self._item_index: dict[str, int] = {}
        self._resp_index: dict[str, int] = {}
        self._thread_index: dict[str, list[int]] = defaultdict(list)

    @staticmethod
    def _empty_state() -> dict[str, Any]:
        return {
            "version": CACHE_VERSION,
            "db_inode": 0,
            "last_id": 0,
            "spans": [],  # list of compact timing dicts
            "active_by_thread": {},  # open spans waiting for completion
            "pending_meta_by_thread": {},  # latest model/effort/service_tier before endpoint="/responses"
            "last_scan_ts": 0.0,
            "wal_mode_used": "disabled",
            "last_error": "",
        }

    def _rebuild_indices(self) -> None:
        self._item_index.clear()
        self._resp_index.clear()
        self._thread_index.clear()
        for idx, sp in enumerate(self._state["spans"]):
            for iid in sp.get("item_ids", ()):
                self._item_index[iid] = idx
            rid = sp.get("resp_id")
            if rid:
                self._resp_index[rid] = idx
            tid = sp.get("thread_id")
            if tid:
                self._thread_index[tid].append(idx)

    def _load_cache(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            if self._cache_path.is_file():
                raw = json.loads(self._cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("version") == CACHE_VERSION and isinstance(raw.get("spans"), list):
                    self._state = raw
                    self._state.setdefault("active_by_thread", {})
                    self._state.setdefault("pending_meta_by_thread", {})
                    self._rebuild_indices()
        except (OSError, json.JSONDecodeError, ValueError):
            self._state = self._empty_state()

    def _save_cache(self) -> None:
        try:
            _atomic_write_json(self._cache_path, self._state)
        except OSError:
            pass

    def _prune_spans(self, now_ms: int) -> None:
        cutoff_ms = now_ms - SQLITE_SPAN_RETENTION_SEC * 1000
        spans = self._state["spans"]
        if len(spans) > SQLITE_MAX_SPANS or (spans and (spans[0].get("send_ms") or 0) < cutoff_ms):
            kept = [s for s in spans if (s.get("send_ms") or 0) >= cutoff_ms]
            if len(kept) > SQLITE_MAX_SPANS:
                kept = kept[-SQLITE_MAX_SPANS:]
            self._state["spans"] = kept
            self._rebuild_indices()
        # Prune stale open spans (> 30 min old)
        active = self._state["active_by_thread"]
        stale_tids = [tid for tid, sp in active.items() if now_ms - (sp.get("send_ms") or 0) > 1800_000]
        for tid in stale_tids:
            sp = active.pop(tid)
            if sp.get("first_item_ms") is not None or sp.get("resp_id"):
                self._commit_span(sp)

    def _commit_span(self, sp: dict[str, Any]) -> None:
        # Store only compact numeric timing metadata (zero text/content)
        rec = {
            "thread_id": sp.get("thread_id", ""),
            "send_ms": sp.get("send_ms"),
            "first_item_ms": sp.get("first_item_ms"),
            "first_item_type": sp.get("first_item_type", ""),
            "first_msg_ms": sp.get("first_msg_ms"),
            "reasoning_ms": sp.get("reasoning_ms", 0),
            "last_item_done_ms": sp.get("last_item_done_ms"),
            "exec_ms": sp.get("exec_ms"),
            "done_ms": sp.get("done_ms") or sp.get("exec_ms") or sp.get("last_item_done_ms"),
            "resp_id": sp.get("resp_id", ""),
            "item_ids": list(dict.fromkeys(sp.get("item_ids", [])))[:32],
            "service_tier": sp.get("service_tier", ""),
            "effort": sp.get("effort", ""),
        }
        idx = len(self._state["spans"])
        self._state["spans"].append(rec)
        for iid in rec["item_ids"]:
            self._item_index[iid] = idx
        if rec["resp_id"]:
            self._resp_index[rec["resp_id"]] = idx
        if rec["thread_id"]:
            self._thread_index[rec["thread_id"]].append(idx)

    def sync_incremental(self, codex_home: Path) -> dict[str, Any]:
        self._load_cache()
        db_path = codex_home / "logs_2.sqlite"
        if not db_path.is_file():
            self._state["wal_mode_used"] = "missing"
            return self.status_summary()

        try:
            st = db_path.stat()
            inode = int(getattr(st, "st_ino", 0))
        except OSError as exc:
            self._state["last_error"] = str(exc)[:160]
            return self.status_summary()

        if self._state.get("db_inode") and inode and self._state["db_inode"] != inode:
            # DB rotated/replaced -> clean reset of cursor
            self._state = self._empty_state()
            self._rebuild_indices()
        self._state["db_inode"] = inode

        wal_path = codex_home / "logs_2.sqlite-wal"
        shm_path = codex_home / "logs_2.sqlite-shm"
        has_active_wal = wal_path.exists() or shm_path.exists()
        use_immutable = not has_active_wal
        uri = _sqlite_readonly_uri(db_path, immutable=use_immutable)

        conn: sqlite3.Connection | None = None
        new_rows_count = 0
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=0.6)
            conn.execute("PRAGMA query_only = ON")
            if not use_immutable:
                conn.execute("PRAGMA busy_timeout = 500")

            # Verify DB wasn't truncated/reset with same inode
            max_row = conn.execute("SELECT MAX(id) FROM logs").fetchone()
            max_id = int(max_row[0]) if (max_row and max_row[0] is not None) else 0
            if max_id < int(self._state.get("last_id") or 0):
                self._state = self._empty_state()
                self._state["db_inode"] = inode
                self._rebuild_indices()

            last_id = int(self._state.get("last_id") or 0)
            if max_id > last_id:
                rows = conn.execute(
                    "SELECT id, ts, ts_nanos, thread_id, target, feedback_log_body "
                    "FROM logs "
                    "WHERE id > ? AND target IN ('feedback_tags', 'codex_core::stream_events_utils') "
                    "ORDER BY id ASC LIMIT ?",
                    (last_id, SQLITE_MAX_ROWS_PER_SCAN),
                ).fetchall()
                new_rows_count = len(rows)
                if rows:
                    self._ingest_rows(rows)
                    self._state["last_id"] = int(rows[-1][0])
                elif max_id > last_id:
                    # Advance cursor past irrelevant log targets so we never re-scan them
                    self._state["last_id"] = max_id

            self._state["wal_mode_used"] = "immutable_ro" if use_immutable else "wal_ro_short"
            self._state["last_scan_ts"] = round(time.time(), 3)
            self._state["last_error"] = ""
            if new_rows_count > 0:
                self._prune_spans(int(time.time() * 1000))
                self._save_cache()
        except sqlite3.Error as exc:
            self._state["last_error"] = f"sqlite: {exc}"[:160]
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        return self.status_summary()

    def _ingest_rows(self, rows: list[tuple[Any, ...]]) -> None:
        active = self._state["active_by_thread"]
        pending_meta = self._state["pending_meta_by_thread"]

        for row in rows:
            _rid, ts_sec, ts_nanos, col_tid, target, body = row
            if not body:
                continue
            ts_ms = int(ts_sec) * 1000 + int(ts_nanos or 0) // 1_000_000
            tid = str(col_tid or "").strip()
            if not tid:
                m_tid = _RE_THREAD_IN_BODY.search(body)
                if m_tid:
                    tid = m_tid.group(1)

            if target == "feedback_tags":
                if 'endpoint="/responses"' in body:
                    if not tid:
                        continue
                    prev = active.pop(tid, None)
                    if prev is not None and (prev.get("first_item_ms") is not None or prev.get("resp_id")):
                        self._commit_span(prev)
                    meta = pending_meta.pop(tid, None) or {}
                    # Ignore stale metadata older than 15s
                    if meta and ts_ms - (meta.get("ts_ms") or 0) > 15_000:
                        meta = {}
                    active[tid] = {
                        "thread_id": tid,
                        "send_ms": ts_ms,
                        "first_item_ms": None,
                        "first_item_type": "",
                        "first_msg_ms": None,
                        "reasoning_starts": {},
                        "reasoning_ms": 0,
                        "last_item_done_ms": None,
                        "exec_ms": None,
                        "done_ms": None,
                        "resp_id": "",
                        "item_ids": [],
                        "service_tier": meta.get("service_tier", ""),
                        "effort": meta.get("effort", ""),
                    }
                    continue

                if 'last_model_response_id="' in body:
                    m_resp = _RE_LAST_RESP_ID.search(body)
                    if m_resp:
                        resp_id = m_resp.group(1)
                        sp = active.pop(tid, None) if tid else None
                        if sp is None and not tid:
                            # Bind only when uniquely matching a recent active span (<= 15s)
                            cands = [
                                (k, v)
                                for k, v in active.items()
                                if 0 <= ts_ms - (v.get("last_item_done_ms") or v.get("send_ms") or 0) <= 15_000
                            ]
                            if len(cands) == 1:
                                k, sp = cands[0]
                                active.pop(k, None)
                        if sp is not None:
                            sp["resp_id"] = resp_id
                            sp["done_ms"] = ts_ms
                            self._commit_span(sp)
                    continue

                if tid and ('model="' in body or '"service_tier"' in body):
                    m_tier = _RE_LOG_TIER.search(body)
                    m_eff = _RE_LOG_EFFORT.search(body)
                    m_mod = _RE_LOG_MODEL.search(body)
                    if m_tier or m_eff or m_mod:
                        pending_meta[tid] = {
                            "ts_ms": ts_ms,
                            "service_tier": m_tier.group(1).lower() if m_tier else "",
                            "effort": m_eff.group(1).lower() if m_eff else "",
                            "model": m_mod.group(1) if m_mod else "",
                        }
                    continue

            elif target == "codex_core::stream_events_utils":
                m_item = _RE_OUTPUT_ITEM.search(body)
                if m_item:
                    if not tid:
                        continue
                    sp = active.get(tid)
                    if sp is None or ts_ms - (sp.get("send_ms") or 0) > 600_000:
                        continue
                    itype = m_item.group(1)
                    iid = m_item.group(2)
                    if sp["first_item_ms"] is None:
                        sp["first_item_ms"] = ts_ms
                        sp["first_item_type"] = itype
                    if itype == "message" and sp["first_msg_ms"] is None:
                        sp["first_msg_ms"] = ts_ms
                    if itype == "reasoning":
                        r_starts = sp.setdefault("reasoning_starts", {})
                        if iid not in r_starts:
                            r_starts[iid] = ts_ms
                        else:
                            delta = max(0, ts_ms - int(r_starts[iid]))
                            sp["reasoning_ms"] = int(sp.get("reasoning_ms") or 0) + delta
                            r_starts.pop(iid, None)
                    if iid and iid not in sp["item_ids"] and len(sp["item_ids"]) < 32:
                        sp["item_ids"].append(iid)
                    sp["last_item_done_ms"] = ts_ms
                    continue

                m_exec = _RE_EXEC_THREAD.search(body)
                if m_exec:
                    etid = tid or m_exec.group(1)
                    sp = active.get(etid)
                    if sp is not None and ts_ms - (sp.get("send_ms") or 0) <= 600_000:
                        sp["exec_ms"] = ts_ms
                        sp["last_item_done_ms"] = ts_ms

    def lookup(
        self,
        *,
        item_ids: list[str],
        response_id: str,
        thread_id: str,
        end_ms: int,
    ) -> dict[str, Any] | None:
        self._load_cache()
        spans = self._state["spans"]
        # 1. Exact item_id match (highest precision: globally unique rs_/msg_/ctc_/fc_ IDs)
        for iid in item_ids:
            idx = self._item_index.get(iid)
            if idx is not None and 0 <= idx < len(spans):
                return spans[idx]
        # 2. Check active unclosed spans by item_id (for live in-flight turns!)
        active = self._state.get("active_by_thread") or {}
        if thread_id and thread_id in active:
            asp = active[thread_id]
            asp_items = set(asp.get("item_ids") or ())
            if any(iid in asp_items for iid in item_ids):
                return asp
        # 3. Exact response_id match
        if response_id:
            idx = self._resp_index.get(response_id)
            if idx is not None and 0 <= idx < len(spans):
                return spans[idx]
        # 4. Same thread_id + nearest end/done timestamp within ±3.5s
        if thread_id and thread_id in self._thread_index:
            best = None
            best_diff = 3501
            for idx in self._thread_index[thread_id]:
                sp = spans[idx]
                ref = sp.get("done_ms") or sp.get("last_item_done_ms") or sp.get("first_item_ms")
                if ref is None:
                    continue
                diff = abs(end_ms - int(ref))
                if diff < best_diff:
                    best_diff = diff
                    best = sp
            if best is not None:
                return best
        return None

    def status_summary(self) -> dict[str, Any]:
        return {
            "mode": self._state.get("wal_mode_used", "disabled"),
            "spans_cached": len(self._state.get("spans") or []),
            "last_id": int(self._state.get("last_id") or 0),
            "last_scan_ts": float(self._state.get("last_scan_ts") or 0.0),
            "last_error": str(self._state.get("last_error") or ""),
        }


def parse_rollout_file(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Parse one Codex rollout-*.jsonl strictly extracting metering & timing metadata (ZERO text)."""
    records: list[dict[str, Any]] = []
    latest_quota: dict[str, Any] | None = None

    thread_id = ""
    originator = "Codex"
    cur_model = ""
    cur_effort = ""
    prev_boundary_ms: int | None = None
    prev_boundary_kind = ""
    turn_item_ids: list[str] = []
    turn_first_item_ms: int | None = None
    turn_first_item_type = ""
    turn_first_msg_ms: int | None = None
    turn_reasoning_ms = 0
    turn_has_tool_call = False
    turn_has_message = False
    turn_last_item_done_ms: int | None = None
    seen_resp_ids: set[str] = set()
    step_seq = 0
    last_total_tokens_prev = 0

    def reset_turn_accum() -> None:
        nonlocal turn_item_ids, turn_first_item_ms, turn_first_item_type
        nonlocal turn_first_msg_ms, turn_reasoning_ms, turn_has_tool_call
        nonlocal turn_has_message, turn_last_item_done_ms
        turn_item_ids = []
        turn_first_item_ms = None
        turn_first_item_type = ""
        turn_first_msg_ms = None
        turn_reasoning_ms = 0
        turn_has_tool_call = False
        turn_has_message = False
        turn_last_item_done_ms = None

    try:
        fh = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return [], None

    with fh:
        for line in fh:
            line = line.strip()
            if not line or line[0] != "{":
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue

            ts_ms = parse_iso_ms(obj.get("timestamp"))
            ev_type = obj.get("type")
            payload = obj.get("payload")
            if not isinstance(payload, dict):
                continue
            ptype = payload.get("type")

            if ev_type == "session_meta":
                sid = str(payload.get("id") or payload.get("session_id") or "").strip()
                if sid:
                    thread_id = sid
                orig = str(payload.get("originator") or "").strip()
                if orig:
                    originator = orig
                continue

            if ev_type == "turn_context":
                m = str(payload.get("model") or "").strip()
                if m:
                    cur_model = m
                eff = str(payload.get("effort") or "").strip().lower()
                if eff:
                    cur_effort = eff
                continue

            if ev_type == "event_msg" and ptype == "task_started":
                sa = payload.get("started_at")
                if isinstance(sa, (int, float)) and math.isfinite(sa) and sa > 1e9:
                    prev_boundary_ms = int(round(sa * 1000))
                elif ts_ms is not None:
                    prev_boundary_ms = ts_ms
                prev_boundary_kind = "task_started"
                reset_turn_accum()
                continue

            if ev_type == "response_item":
                iid = str(payload.get("id") or "").strip()
                if ptype == "message":
                    role = str(payload.get("role") or "").lower()
                    if role == "user":
                        if ts_ms is not None:
                            prev_boundary_ms = ts_ms
                            prev_boundary_kind = "user_msg"
                        reset_turn_accum()
                    elif role == "assistant":
                        turn_has_message = True
                        if iid:
                            turn_item_ids.append(iid)
                        if ts_ms is not None:
                            turn_last_item_done_ms = ts_ms
                elif ptype == "reasoning":
                    if iid:
                        turn_item_ids.append(iid)
                    if ts_ms is not None:
                        turn_last_item_done_ms = ts_ms
                elif ptype in ("custom_tool_call", "function_call"):
                    turn_has_tool_call = True
                    if iid:
                        turn_item_ids.append(iid)
                    if ts_ms is not None:
                        turn_last_item_done_ms = ts_ms
                elif ptype in ("custom_tool_call_output", "function_call_output"):
                    if ts_ms is not None:
                        prev_boundary_ms = ts_ms
                        prev_boundary_kind = str(ptype)
                    reset_turn_accum()
                continue

            if ev_type == "event_msg" and ptype == "item_completed":
                item = payload.get("item")
                if isinstance(item, dict):
                    itype = str(item.get("type") or "")
                    iid = str(item.get("id") or "").strip()
                    s_ms = payload.get("started_at_ms")
                    c_ms = payload.get("completed_at_ms")
                    if itype == "UserMessage":
                        if isinstance(c_ms, (int, float)) and c_ms > 0:
                            prev_boundary_ms = int(c_ms)
                            prev_boundary_kind = "user_msg"
                        elif ts_ms is not None:
                            prev_boundary_ms = ts_ms
                            prev_boundary_kind = "user_msg"
                        reset_turn_accum()
                    elif itype in ("Reasoning", "AgentMessage", "Message"):
                        if iid:
                            turn_item_ids.append(iid)
                        norm_it = "reasoning" if itype == "Reasoning" else "message"
                        if norm_it == "message":
                            turn_has_message = True
                        if isinstance(s_ms, (int, float)) and s_ms > 0:
                            s_i = int(s_ms)
                            if turn_first_item_ms is None or s_i < turn_first_item_ms:
                                turn_first_item_ms = s_i
                                turn_first_item_type = norm_it
                            if norm_it == "message" and (turn_first_msg_ms is None or s_i < turn_first_msg_ms):
                                turn_first_msg_ms = s_i
                            if norm_it == "reasoning" and isinstance(c_ms, (int, float)) and c_ms >= s_ms:
                                turn_reasoning_ms += int(c_ms - s_ms)
                        if isinstance(c_ms, (int, float)) and c_ms > 0:
                            turn_last_item_done_ms = int(c_ms)
                    elif itype == "CommandExecution":
                        if isinstance(c_ms, (int, float)) and c_ms > 0:
                            # Only update boundary if no response_item tool_output comes later
                            pass
                continue

            if ev_type == "event_msg" and ptype == "token_count":
                rl = payload.get("rate_limits")
                if isinstance(rl, dict) and ts_ms is not None:
                    if latest_quota is None or ts_ms >= latest_quota["ts_ms"]:
                        latest_quota = {
                            "ts_ms": ts_ms,
                            "plan_type": str(rl.get("plan_type") or ""),
                            "limit_id": str(rl.get("limit_id") or "codex"),
                            "primary": rl.get("primary") if isinstance(rl.get("primary"), dict) else None,
                            "secondary": rl.get("secondary") if isinstance(rl.get("secondary"), dict) else None,
                            "credits": rl.get("credits") if isinstance(rl.get("credits"), dict) else None,
                        }
                # Fallback for older Codex rollouts that only emit event_msg:token_count (no token_usage_record)
                info = payload.get("info")
                if isinstance(info, dict) and ts_ms is not None and not seen_resp_ids:
                    tot_u = info.get("total_token_usage")
                    last_u = info.get("last_token_usage")
                    tot_tok = _safe_int(tot_u.get("total_tokens")) if isinstance(tot_u, dict) else 0
                    if isinstance(last_u, dict) and tot_tok > last_total_tokens_prev:
                        last_total_tokens_prev = tot_tok
                        inp = _safe_int(last_u.get("input_tokens"))
                        cr = _safe_int(last_u.get("cached_input_tokens"))
                        cw = _safe_int(last_u.get("cache_write_input_tokens"))
                        out_t = _safe_int(last_u.get("output_tokens"))
                        reas_t = _safe_int(last_u.get("reasoning_output_tokens"))
                        if inp > 0 or out_t > 0:
                            step_seq += 1
                            records.append(
                                _make_raw_record(
                                    thread_id=thread_id or path.stem,
                                    step=step_seq,
                                    ts_ms=ts_ms,
                                    response_id="",
                                    model=cur_model or "unknown",
                                    effort=cur_effort,
                                    originator=originator,
                                    inp=inp,
                                    cr=cr,
                                    cw=cw,
                                    out_t=out_t,
                                    reas_t=reas_t,
                                    prev_boundary_ms=prev_boundary_ms,
                                    prev_boundary_kind=prev_boundary_kind,
                                    first_item_ms=turn_first_item_ms,
                                    first_item_type=turn_first_item_type,
                                    first_msg_ms=turn_first_msg_ms,
                                    reasoning_ms=turn_reasoning_ms,
                                    last_item_done_ms=turn_last_item_done_ms,
                                    has_tool_call=turn_has_tool_call,
                                    has_message=turn_has_message,
                                    item_ids=list(dict.fromkeys(turn_item_ids)),
                                )
                            )
                            prev_boundary_ms = ts_ms
                            prev_boundary_kind = "prev_turn"
                            reset_turn_accum()
                continue

            if ev_type == "token_usage_record" and ts_ms is not None:
                usage = payload.get("usage")
                if not isinstance(usage, dict):
                    continue
                resp_id = str(payload.get("response_id") or "").strip()
                if resp_id and resp_id in seen_resp_ids:
                    continue
                if resp_id:
                    seen_resp_ids.add(resp_id)
                rec_tid = str(payload.get("thread_id") or payload.get("session_id") or thread_id or path.stem).strip()
                if rec_tid and not thread_id:
                    thread_id = rec_tid
                model = str(payload.get("model") or cur_model or "unknown").strip()
                inp = _safe_int(usage.get("input_tokens"))
                cr = _safe_int(usage.get("cached_input_tokens"))
                cw = _safe_int(usage.get("cache_write_input_tokens"))
                out_t = _safe_int(usage.get("output_tokens"))
                reas_t = _safe_int(usage.get("reasoning_output_tokens"))
                if inp <= 0 and out_t <= 0:
                    continue
                step_seq += 1
                records.append(
                    _make_raw_record(
                        thread_id=rec_tid,
                        step=step_seq,
                        ts_ms=ts_ms,
                        response_id=resp_id,
                        model=model,
                        effort=cur_effort,
                        originator=originator,
                        inp=inp,
                        cr=cr,
                        cw=cw,
                        out_t=out_t,
                        reas_t=reas_t,
                        prev_boundary_ms=prev_boundary_ms,
                        prev_boundary_kind=prev_boundary_kind,
                        first_item_ms=turn_first_item_ms,
                        first_item_type=turn_first_item_type,
                        first_msg_ms=turn_first_msg_ms,
                        reasoning_ms=turn_reasoning_ms,
                        last_item_done_ms=turn_last_item_done_ms,
                        has_tool_call=turn_has_tool_call,
                        has_message=turn_has_message,
                        item_ids=list(dict.fromkeys(turn_item_ids)),
                    )
                )
                prev_boundary_ms = ts_ms
                prev_boundary_kind = "prev_turn"
                reset_turn_accum()

    return records, latest_quota


def _make_raw_record(
    *,
    thread_id: str,
    step: int,
    ts_ms: int,
    response_id: str,
    model: str,
    effort: str,
    originator: str,
    inp: int,
    cr: int,
    cw: int,
    out_t: int,
    reas_t: int,
    prev_boundary_ms: int | None,
    prev_boundary_kind: str,
    first_item_ms: int | None,
    first_item_type: str,
    first_msg_ms: int | None,
    reasoning_ms: int,
    last_item_done_ms: int | None,
    has_tool_call: bool,
    has_message: bool,
    item_ids: list[str],
) -> dict[str, Any]:
    return {
        "thread_id": thread_id,
        "step": step,
        "ts_ms": ts_ms,
        "response_id": response_id,
        "raw_model": model,
        "model": normalize_model(model),
        "effort": effort,
        "originator": originator,
        "input_total": max(0, inp),
        "cache_read": max(0, min(cr, inp)),
        "cache_write": max(0, cw),
        "output": max(0, out_t),
        "reasoning_tokens": max(0, min(reas_t, out_t)),
        "prev_boundary_ms": prev_boundary_ms,
        "prev_boundary_kind": prev_boundary_kind,
        "rollout_first_item_ms": first_item_ms,
        "rollout_first_item_type": first_item_type,
        "rollout_first_msg_ms": first_msg_ms,
        "rollout_reasoning_ms": max(0, reasoning_ms),
        "rollout_last_item_done_ms": last_item_done_ms,
        "has_tool_call": has_tool_call,
        "has_message": has_message,
        "item_ids": item_ids[:24],
    }


def enrich_record(raw: dict[str, Any], sq_span: dict[str, Any] | None) -> dict[str, Any]:
    """Compute final TTFT, thinking duration, decode time, speed, and cost."""
    ts_ms = int(raw["ts_ms"])
    dt_local = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone()
    out_t = int(raw["output"])
    reas_t = int(raw["reasoning_tokens"])
    ans_t = max(0, out_t - reas_t)
    inp_total = int(raw["input_total"])
    cr = int(raw["cache_read"])
    cw = int(raw["cache_write"])
    uncached_in = max(0, inp_total - cr)

    service_tier = ""
    effort = raw.get("effort") or ""
    send_ms: int | None = None
    first_item_ms: int | None = None
    first_item_type = ""
    first_msg_ms: int | None = None
    thinking_ms = 0
    done_ms = ts_ms
    timing_source = "none"

    if sq_span is not None and sq_span.get("send_ms"):
        s_ms = int(sq_span["send_ms"])
        f_ms = sq_span.get("first_item_ms")
        # Sanity check: send_ms must precede record end within 20 min
        if 0 <= ts_ms - s_ms <= 1_200_000:
            send_ms = s_ms
            service_tier = str(sq_span.get("service_tier") or "")
            if not effort and sq_span.get("effort"):
                effort = str(sq_span["effort"])
            done_cands = [
                int(x)
                for x in (
                    sq_span.get("exec_ms"),
                    sq_span.get("last_item_done_ms"),
                    raw.get("rollout_last_item_done_ms"),
                )
                if isinstance(x, (int, float)) and s_ms <= int(x) <= ts_ms + 2000
            ]
            if done_cands:
                done_ms = min(ts_ms, max(done_cands))
            else:
                done_ms = ts_ms
            if isinstance(f_ms, (int, float)) and s_ms <= int(f_ms) <= done_ms + 500:
                first_item_ms = int(f_ms)
                first_item_type = str(sq_span.get("first_item_type") or "")
                timing_source = "sqlite_log"
            fm_ms = sq_span.get("first_msg_ms")
            if isinstance(fm_ms, (int, float)) and s_ms <= int(fm_ms) <= done_ms + 500:
                first_msg_ms = int(fm_ms)
            thinking_ms = max(0, int(sq_span.get("reasoning_ms") or 0))

    if timing_source == "none":
        prev_b = raw.get("prev_boundary_ms")
        rf_ms = raw.get("rollout_first_item_ms")
        # Only trust rollout prev_boundary if within 10 minutes (otherwise user paused between prompts!)
        if isinstance(prev_b, int) and 0 < ts_ms - prev_b <= 600_000:
            send_ms = prev_b
            d_cand = raw.get("rollout_last_item_done_ms")
            if isinstance(d_cand, int) and prev_b <= d_cand <= ts_ms:
                done_ms = d_cand
            if isinstance(rf_ms, int) and prev_b <= rf_ms <= ts_ms:
                first_item_ms = rf_ms
                first_item_type = str(raw.get("rollout_first_item_type") or "")
                timing_source = "rollout"
            rm_ms = raw.get("rollout_first_msg_ms")
            if isinstance(rm_ms, int) and prev_b <= rm_ms <= ts_ms:
                first_msg_ms = rm_ms
            thinking_ms = max(0, int(raw.get("rollout_reasoning_ms") or 0))
            if timing_source == "none":
                timing_source = "rollout_dur_only"

    ttft_ms = 0
    tt_answer_ms = 0
    duration_ms = 0
    decode_ms = 0
    speed = 0.0
    speed_kind = "none"

    if send_ms is not None and done_ms >= send_ms:
        duration_ms = max(1, done_ms - send_ms)
        if first_item_ms is not None and first_item_ms >= send_ms:
            ttft_ms = max(0, first_item_ms - send_ms)
            if ttft_ms > duration_ms:
                duration_ms = ttft_ms
        if first_msg_ms is not None and first_msg_ms >= send_ms:
            tt_answer_ms = max(0, first_msg_ms - send_ms)

    # Decode speed calculation with short-tail & tool-only guards
    if out_t > 0 and duration_ms > 0:
        if ttft_ms > 0 and duration_ms > ttft_ms:
            decode_ms = duration_ms - ttft_ms
            # Guard against tiny decode windows (< 400ms) or tiny outputs (< 12 tokens) that create huge speed spikes
            if decode_ms >= 400 and out_t >= 12:
                speed = round(out_t / (decode_ms / 1000.0), 1)
                speed_kind = "decode"
            elif duration_ms >= 500:
                speed = round(out_t / (duration_ms / 1000.0), 1)
                speed_kind = "e2e"
        elif duration_ms >= 1000 and out_t >= 30:
            speed = round(out_t / (duration_ms / 1000.0), 1)
            speed_kind = "e2e_lower_bound"

    call_kind = "tool" if (raw.get("has_tool_call") and not raw.get("has_message")) else ("mixed" if raw.get("has_tool_call") else "message")
    cost = estimate_cost(raw["model"], inp_total, cr, cw, out_t, service_tier=service_tier)
    cache_hit = round(cr / inp_total, 4) if inp_total > 0 else 0.0

    # Anonymize/shorten thread ID hash for display while preserving full session grouping locally
    tid = raw["thread_id"]
    return {
        "session_id": tid,
        "step": raw["step"],
        "response_id": raw["response_id"],
        "ts": round(ts_ms / 1000.0, 3),
        "ts_ms": ts_ms,
        "time": dt_local.isoformat(timespec="seconds"),
        "day": dt_local.strftime("%Y-%m-%d"),
        "model": raw["model"],
        "raw_model": raw["raw_model"],
        "effort": effort,
        "service_tier": service_tier,
        "originator": raw["originator"],
        "input_total": inp_total,
        "input_uncached": uncached_in,
        "cache_read": cr,
        "cache_write": cw,
        "output": out_t,
        "reasoning_tokens": reas_t,
        "answer_tokens": ans_t,
        "tokens": inp_total + cw + out_t,
        "cache_hit": cache_hit,
        "cost": cost,
        "ttft_ms": ttft_ms,
        "tt_answer_ms": tt_answer_ms,
        "thinking_ms": thinking_ms,
        "duration_ms": duration_ms,
        "decode_ms": decode_ms,
        "speed": speed,
        "speed_kind": speed_kind,
        "timing_source": timing_source,
        "first_item_type": first_item_type,
        "call_kind": call_kind,
    }


class CodexUsageStore:
    """Incremental file-cached read-only store for Codex sessions + WAL-safe logs_2.sqlite."""

    def __init__(self) -> None:
        self._file_cache_path = _cache_dir() / "rollout-cache-v1.json"
        self._file_entries: dict[str, dict[str, Any]] = {}
        self._loaded_disk = False
        self._sqlite_store = SqliteTimingStore()

    def _load_disk_cache(self) -> None:
        if self._loaded_disk:
            return
        self._loaded_disk = True
        try:
            if self._file_cache_path.is_file():
                raw = json.loads(self._file_cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("version") == CACHE_VERSION and isinstance(raw.get("files"), dict):
                    self._file_entries = raw["files"]
        except (OSError, json.JSONDecodeError, ValueError):
            self._file_entries = {}

    def _save_disk_cache(self) -> None:
        try:
            _atomic_write_json(
                self._file_cache_path,
                {"version": CACHE_VERSION, "files": self._file_entries},
            )
        except OSError:
            pass

    def _discover_rollout_files(self, codex_home: Path, include_archived: bool) -> list[Path]:
        roots = [codex_home / "sessions"]
        if include_archived:
            roots.append(codex_home / "archived_sessions")
        found: list[Path] = []
        for root in roots:
            if not root.is_dir():
                continue
            try:
                for p in root.rglob("*.jsonl"):
                    if p.is_file():
                        found.append(p)
            except OSError:
                continue
        found.sort(key=lambda p: str(p))
        return found

    def load(self, settings: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any]]:
        self._load_disk_cache()
        codex_home = _codex_home()
        use_sqlite = bool(settings.get("use_logs_sqlite", True))
        include_archived = bool(settings.get("include_archived", False))

        files = self._discover_rollout_files(codex_home, include_archived)
        seen_keys: set[str] = set()
        dirty = False
        raw_records: list[dict[str, Any]] = []
        latest_quota: dict[str, Any] | None = None

        for p in files:
            key = str(p)
            seen_keys.add(key)
            try:
                st = p.stat()
                sig = f"{st.st_size}:{st.st_mtime_ns}"
            except OSError:
                continue
            cached = self._file_entries.get(key)
            if cached and cached.get("sig") == sig:
                recs = cached.get("records") or []
                q = cached.get("quota")
            else:
                recs, q = parse_rollout_file(p)
                self._file_entries[key] = {"sig": sig, "records": recs, "quota": q}
                dirty = True
            raw_records.extend(recs)
            if isinstance(q, dict):
                if latest_quota is None or (q.get("ts_ms") or 0) > (latest_quota.get("ts_ms") or 0):
                    latest_quota = q

        # Evict deleted files from cache
        for dead in [k for k in self._file_entries.keys() if k not in seen_keys]:
            self._file_entries.pop(dead, None)
            dirty = True
        if dirty:
            self._save_disk_cache()

        sqlite_status = (
            self._sqlite_store.sync_incremental(codex_home)
            if use_sqlite
            else {"mode": "disabled", "spans_cached": 0, "last_id": 0, "last_scan_ts": 0.0, "last_error": ""}
        )

        # Deduplicate across files by response_id when available
        deduped: list[dict[str, Any]] = []
        seen_rids: set[str] = set()
        for raw in raw_records:
            rid = raw.get("response_id") or ""
            if rid:
                if rid in seen_rids:
                    continue
                seen_rids.add(rid)
            sq_span = (
                self._sqlite_store.lookup(
                    item_ids=raw.get("item_ids") or [],
                    response_id=rid,
                    thread_id=raw.get("thread_id") or "",
                    end_ms=int(raw["ts_ms"]),
                )
                if use_sqlite
                else None
            )
            deduped.append(enrich_record(raw, sq_span))

        deduped.sort(key=lambda r: (r["ts_ms"], r["step"]))
        meta = {
            "files": len(files),
            "codex_home_exists": codex_home.is_dir(),
            "sqlite": sqlite_status,
        }
        return deduped, latest_quota, meta

    def query_report(
        self,
        *,
        period: str = "default",
        start: str = "",
        end: str = "",
        model: str = "",
        q: str = "",
        limit: int = 250,
        offset: int = 0,
    ) -> dict[str, Any]:
        settings = load_ui_settings()
        records, latest_quota, meta = self.load(settings)

        now_local = datetime.now().astimezone()
        today_str = now_local.strftime("%Y-%m-%d")
        eff_period = settings["default_period"] if period == "default" else period
        if start or end:
            eff_period = "custom"
        if eff_period not in ("1h", "today", "7d", "30d", "all", "custom"):
            eff_period = settings["default_period"]

        start_date = ""
        end_date = ""
        cutoff_ms: int | None = None
        end_ms_excl: int | None = None

        if eff_period == "1h":
            cutoff_ms = int((now_local - timedelta(hours=1)).timestamp() * 1000)
        elif eff_period == "today":
            day0 = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
            cutoff_ms = int(day0.timestamp() * 1000)
            start_date = today_str
            end_date = today_str
        elif eff_period == "7d":
            day0 = (now_local - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
            cutoff_ms = int(day0.timestamp() * 1000)
            start_date = day0.strftime("%Y-%m-%d")
            end_date = today_str
        elif eff_period == "30d":
            day0 = (now_local - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
            cutoff_ms = int(day0.timestamp() * 1000)
            start_date = day0.strftime("%Y-%m-%d")
            end_date = today_str
        elif eff_period == "custom":
            sd = start.strip() if _RE_DATE.match(start.strip()) else today_str
            ed = end.strip() if _RE_DATE.match(end.strip()) else sd
            if ed < sd:
                sd, ed = ed, sd
            start_date, end_date = sd, ed
            dt_s = datetime.strptime(sd, "%Y-%m-%d").replace(tzinfo=now_local.tzinfo)
            dt_e = datetime.strptime(ed, "%Y-%m-%d").replace(tzinfo=now_local.tzinfo) + timedelta(days=1)
            cutoff_ms = int(dt_s.timestamp() * 1000)
            end_ms_excl = int(dt_e.timestamp() * 1000)

        selected: list[dict[str, Any]] = []
        for r in records:
            tms = r["ts_ms"]
            if cutoff_ms is not None and tms < cutoff_ms:
                continue
            if end_ms_excl is not None and tms >= end_ms_excl:
                continue
            selected.append(r)

        totals, models_out = _aggregate_records(selected)
        model_order = [m["model"] for m in models_out]
        series = _build_series(selected, model_order)
        heatmap = _build_heatmap(records, now_local)
        bounds = {
            "min_day": records[0]["day"] if records else "",
            "max_day": records[-1]["day"] if records else "",
        }

        # Filter requests table (newest first)
        req_desc = list(reversed(selected))
        m_filter = model.strip().lower()
        q_filter = q.strip().lower()
        if m_filter or q_filter:
            filtered = []
            for r in req_desc:
                if m_filter and r["model"].lower() != m_filter:
                    continue
                if q_filter:
                    hay = f"{r['model']} {r['raw_model']} {r['effort']} {r['service_tier']} {r['session_id']} {r['timing_source']} {r['first_item_type']} {r['call_kind']}".lower()
                    if q_filter not in hay:
                        continue
                filtered.append(r)
        else:
            filtered = req_desc

        safe_limit = max(1, min(2000, int(limit)))
        safe_offset = max(0, int(offset))
        page_slice = filtered[safe_offset : safe_offset + safe_limit]

        quota_out = None
        if settings.get("show_quota", True) and latest_quota:
            quota_out = _format_quota(latest_quota)

        return {
            "generated_at": now_local.isoformat(timespec="seconds"),
            "period": eff_period,
            "start_date": start_date,
            "end_date": end_date,
            "files": meta["files"],
            "codex_home_exists": meta["codex_home_exists"],
            "sqlite": meta["sqlite"],
            "data_bounds": bounds,
            "settings": settings,
            "quota": quota_out,
            "totals": totals,
            "models": models_out,
            "series": series,
            "heatmap": heatmap,
            "requests_total": len(selected),
            "requests_matched": len(filtered),
            "requests_offset": safe_offset,
            "requests_limit": safe_limit,
            "requests_filter": {"model": model.strip(), "q": q.strip()},
            "requests": page_slice,
        }


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def _aggregate_records(records: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    def make_bucket() -> dict[str, Any]:
        return {
            "requests": 0,
            "tokens": 0,
            "input_total": 0,
            "input_uncached": 0,
            "cache_read": 0,
            "cache_write": 0,
            "output": 0,
            "reasoning_tokens": 0,
            "answer_tokens": 0,
            "cost": 0.0,
            "cost_known": 0,
            "cost_unknown": 0,
            "ttft_vals": [],
            "tt_ans_vals": [],
            "think_vals": [],
            "dur_vals": [],
            "decode_tok": 0,
            "decode_ms": 0,
            "decode_count": 0,
            "sqlite_ttft_count": 0,
            "rollout_ttft_count": 0,
            "sessions": set(),
            "days": set(),
        }

    tot = make_bucket()
    by_model: dict[str, dict[str, Any]] = defaultdict(make_bucket)

    for r in records:
        for b in (tot, by_model[r["model"]]):
            b["requests"] += 1
            b["tokens"] += r["tokens"]
            b["input_total"] += r["input_total"]
            b["input_uncached"] += r["input_uncached"]
            b["cache_read"] += r["cache_read"]
            b["cache_write"] += r["cache_write"]
            b["output"] += r["output"]
            b["reasoning_tokens"] += r["reasoning_tokens"]
            b["answer_tokens"] += r["answer_tokens"]
            if r["cost"] is not None:
                b["cost"] += r["cost"]
                b["cost_known"] += 1
            else:
                b["cost_unknown"] += 1
            if r["ttft_ms"] > 0:
                b["ttft_vals"].append(float(r["ttft_ms"]))
                if r["timing_source"] == "sqlite_log":
                    b["sqlite_ttft_count"] += 1
                elif r["timing_source"] == "rollout":
                    b["rollout_ttft_count"] += 1
            if r["tt_answer_ms"] > 0:
                b["tt_ans_vals"].append(float(r["tt_answer_ms"]))
            if r["thinking_ms"] > 0:
                b["think_vals"].append(float(r["thinking_ms"]))
            if r["duration_ms"] > 0:
                b["dur_vals"].append(float(r["duration_ms"]))
            if r["speed_kind"] == "decode" and r["decode_ms"] > 0:
                b["decode_tok"] += r["output"]
                b["decode_ms"] += r["decode_ms"]
                b["decode_count"] += 1
            b["sessions"].add(r["session_id"])
            b["days"].add(r["day"])

    def finalize(b: dict[str, Any], name: str | None = None) -> dict[str, Any]:
        ttfts = sorted(b["ttft_vals"])
        tt_ans = b["tt_ans_vals"]
        thinks = b["think_vals"]
        durs = b["dur_vals"]
        avg_ttft = round(sum(ttfts) / len(ttfts)) if ttfts else 0
        p50_ttft = round(_percentile(ttfts, 0.50)) if ttfts else 0
        p95_ttft = round(_percentile(ttfts, 0.95)) if ttfts else 0
        avg_tt_ans = round(sum(tt_ans) / len(tt_ans)) if tt_ans else 0
        avg_think = round(sum(thinks) / len(thinks)) if thinks else 0
        avg_dur = round(sum(durs) / len(durs)) if durs else 0
        avg_speed = round(b["decode_tok"] / (b["decode_ms"] / 1000.0), 1) if b["decode_ms"] > 0 else 0.0
        cache_hit = round(b["cache_read"] / b["input_total"], 4) if b["input_total"] > 0 else 0.0
        out = {
            "requests": b["requests"],
            "tokens": b["tokens"],
            "input_total": b["input_total"],
            "input_uncached": b["input_uncached"],
            "cache_read": b["cache_read"],
            "cache_write": b["cache_write"],
            "output": b["output"],
            "reasoning_tokens": b["reasoning_tokens"],
            "answer_tokens": b["answer_tokens"],
            "cache_hit": cache_hit,
            "cost": round(b["cost"], 4),
            "cost_known": b["cost_known"],
            "cost_unknown": b["cost_unknown"],
            "ttft_count": len(ttfts),
            "ttft_coverage": round(len(ttfts) / b["requests"], 4) if b["requests"] > 0 else 0.0,
            "sqlite_ttft_count": b["sqlite_ttft_count"],
            "rollout_ttft_count": b["rollout_ttft_count"],
            "avg_ttft_ms": avg_ttft,
            "p50_ttft_ms": p50_ttft,
            "p95_ttft_ms": p95_ttft,
            "avg_tt_answer_ms": avg_tt_ans,
            "avg_thinking_ms": avg_think,
            "avg_duration_ms": avg_dur,
            "avg_speed": avg_speed,
            "speed_count": b["decode_count"],
            "sessions": len(b["sessions"]),
            "active_days": len(b["days"]),
        }
        if name is not None:
            out["model"] = name
        return out

    models_out = [finalize(b, name=m) for m, b in by_model.items()]
    models_out.sort(key=lambda x: (-x["tokens"], -x["requests"], x["model"]))
    return finalize(tot), models_out


def _build_series(selected_asc: list[dict[str, Any]], model_order: list[str]) -> dict[str, Any]:
    if not selected_asc:
        return {
            "mode": "per_request",
            "bucketed": False,
            "raw_count": 0,
            "models": model_order,
            "t0": 0,
            "count": 0,
            "dt": [],
            "m": [],
            "tok": [],
            "cost": [],
            "tf": [],
            "ta": [],
            "th": [],
            "dur": [],
            "sp": [],
            "ch": [],
            "rc": [],
        }

    model_idx = {name: i for i, name in enumerate(model_order)}
    n_raw = len(selected_asc)
    first_ms = selected_asc[0]["ts_ms"]
    last_ms = selected_asc[-1]["ts_ms"]

    if n_raw > SERIES_BUCKET_THRESHOLD and last_ms > first_ms:
        span_ms = max(60_000.0, float(last_ms - first_ms))
        slot_ms = max(60_000.0, span_ms / float(SERIES_TARGET_TIME_SLOTS))
        buckets: dict[tuple[int, int], dict[str, Any]] = {}
        for r in selected_asc:
            b_idx = int((r["ts_ms"] - first_ms) // slot_ms)
            mi = model_idx.get(r["model"], 0)
            key = (b_idx, mi)
            s = buckets.get(key)
            if s is None:
                s = {
                    "ts_ms": r["ts_ms"], "mi": mi, "rc": 0, "tok": 0,
                    "cost": 0.0, "cost_known": 0,
                    "tf_s": 0, "tf_n": 0, "ta_s": 0, "ta_n": 0,
                    "th_s": 0, "th_n": 0, "dur_s": 0, "dur_n": 0,
                    "sp_s": 0.0, "sp_n": 0, "cr": 0, "inp": 0,
                }
                buckets[key] = s
            if r["ts_ms"] > s["ts_ms"]:
                s["ts_ms"] = r["ts_ms"]
            s["rc"] += 1
            s["tok"] += r["tokens"]
            if r["cost"] is not None:
                s["cost"] += r["cost"]
                s["cost_known"] += 1
            if r["ttft_ms"] > 0:
                s["tf_s"] += r["ttft_ms"]; s["tf_n"] += 1
            if r["tt_answer_ms"] > 0:
                s["ta_s"] += r["tt_answer_ms"]; s["ta_n"] += 1
            if r["thinking_ms"] > 0:
                s["th_s"] += r["thinking_ms"]; s["th_n"] += 1
            if r["duration_ms"] > 0:
                s["dur_s"] += r["duration_ms"]; s["dur_n"] += 1
            if r["speed_kind"] == "decode" and r["speed"] > 0:
                s["sp_s"] += r["speed"]; s["sp_n"] += 1
            s["cr"] += r["cache_read"]
            s["inp"] += r["input_total"]

        ordered = sorted(buckets.values(), key=lambda x: (x["ts_ms"], x["mi"]))
        t0 = ordered[0]["ts_ms"]
        prev = t0
        dt_a, m_a, tok_a, cost_a, tf_a, ta_a, th_a, dur_a, sp_a, ch_a, rc_a = (
            [], [], [], [], [], [], [], [], [], [], []
        )
        for s in ordered:
            d = max(0, s["ts_ms"] - prev)
            prev += d
            dt_a.append(d)
            m_a.append(s["mi"])
            tok_a.append(s["tok"])
            cost_a.append(round(s["cost"] * 100_000) if s["cost_known"] > 0 else -1)
            tf_a.append(round(s["tf_s"] / s["tf_n"]) if s["tf_n"] > 0 else 0)
            ta_a.append(round(s["ta_s"] / s["ta_n"]) if s["ta_n"] > 0 else 0)
            th_a.append(round(s["th_s"] / s["th_n"]) if s["th_n"] > 0 else 0)
            dur_a.append(round(s["dur_s"] / s["dur_n"]) if s["dur_n"] > 0 else 0)
            sp_a.append(round(s["sp_s"] / s["sp_n"]) if s["sp_n"] > 0 else 0)
            ch_a.append(round(s["cr"] * 10_000 / s["inp"]) if s["inp"] > 0 else -1)
            rc_a.append(s["rc"])
        return {
            "mode": "per_request",
            "bucketed": True,
            "raw_count": n_raw,
            "models": model_order,
            "t0": t0,
            "count": len(ordered),
            "dt": dt_a, "m": m_a, "tok": tok_a, "cost": cost_a,
            "tf": tf_a, "ta": ta_a, "th": th_a, "dur": dur_a,
            "sp": sp_a, "ch": ch_a, "rc": rc_a,
        }

    t0 = first_ms
    prev = t0
    dt_a, m_a, tok_a, cost_a, tf_a, ta_a, th_a, dur_a, sp_a, ch_a = (
        [], [], [], [], [], [], [], [], [], []
    )
    for r in selected_asc:
        d = max(0, r["ts_ms"] - prev)
        prev += d
        dt_a.append(d)
        m_a.append(model_idx.get(r["model"], 0))
        tok_a.append(r["tokens"])
        cost_a.append(round(r["cost"] * 100_000) if r["cost"] is not None else -1)
        tf_a.append(r["ttft_ms"])
        ta_a.append(r["tt_answer_ms"])
        th_a.append(r["thinking_ms"])
        dur_a.append(r["duration_ms"])
        sp_a.append(round(r["speed"]) if r["speed_kind"] == "decode" else 0)
        ch_a.append(round(r["cache_hit"] * 10_000) if r["input_total"] > 0 else -1)
    return {
        "mode": "per_request",
        "bucketed": False,
        "raw_count": n_raw,
        "models": model_order,
        "t0": t0,
        "count": n_raw,
        "dt": dt_a, "m": m_a, "tok": tok_a, "cost": cost_a,
        "tf": tf_a, "ta": ta_a, "th": th_a, "dur": dur_a,
        "sp": sp_a, "ch": ch_a,
    }


def _build_heatmap(all_records: list[dict[str, Any]], now_local: datetime) -> dict[str, Any]:
    end_d = now_local.date()
    start_d = end_d - timedelta(days=83)
    by_day: dict[str, dict[str, Any]] = {}
    for r in all_records:
        d = r["day"]
        cell = by_day.get(d)
        if cell is None:
            cell = {"day": d, "requests": 0, "tokens": 0, "cost": 0.0}
            by_day[d] = cell
        cell["requests"] += 1
        cell["tokens"] += r["tokens"]
        if r["cost"] is not None:
            cell["cost"] += r["cost"]
    days = []
    cur = start_d
    while cur <= end_d:
        ds = cur.isoformat()
        c = by_day.get(ds)
        days.append(
            {
                "day": ds,
                "requests": c["requests"] if c else 0,
                "tokens": c["tokens"] if c else 0,
                "cost": round(c["cost"], 4) if c else 0.0,
            }
        )
        cur += timedelta(days=1)
    return {"start_day": start_d.isoformat(), "end_day": end_d.isoformat(), "days": days}


def _format_quota(q: dict[str, Any]) -> dict[str, Any]:
    ts_ms = int(q.get("ts_ms") or 0)
    dt_iso = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone().isoformat(timespec="seconds") if ts_ms else ""
    buckets = []
    for key in ("primary", "secondary"):
        b = q.get(key)
        if not isinstance(b, dict):
            continue
        used = _safe_float(b.get("used_percent"), -1.0)
        if used < 0:
            continue
        rem = max(0.0, min(100.0, 100.0 - used))
        win_m = _safe_int(b.get("window_minutes"), 0)
        win_label = "weekly" if win_m >= 10000 else ("5h" if 240 <= win_m <= 360 else (f"{win_m}m" if win_m > 0 else key))
        resets_at = _safe_int(b.get("resets_at"), 0)
        reset_iso = datetime.fromtimestamp(resets_at, tz=timezone.utc).isoformat(timespec="seconds") if resets_at > 0 else ""
        buckets.append(
            {
                "id": key,
                "window": win_label,
                "window_minutes": win_m,
                "used_percent": round(used, 2),
                "remaining_percent": round(rem, 2),
                "resets_at": resets_at,
                "reset_time": reset_iso,
            }
        )
    credits_raw = q.get("credits")
    credits_out = None
    if isinstance(credits_raw, dict) and credits_raw.get("has_credits"):
        bal = _safe_float(credits_raw.get("balance"), -1.0)
        credits_out = {
            "unlimited": bool(credits_raw.get("unlimited")),
            "balance": round(bal, 2) if bal >= 0 else None,
        }
    return {
        "updated_at": dt_iso,
        "updated_ms": ts_ms,
        "plan_type": str(q.get("plan_type") or ""),
        "buckets": buckets,
        "credits": credits_out,
    }


def _sanitize_json_numbers(obj: Any) -> Any:
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_json_numbers(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json_numbers(v) for v in obj]
    return obj


def _dump_ipc_line(obj: Any) -> str:
    text = json.dumps(_sanitize_json_numbers(obj), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # Escape JS line separators so node:readline never splits a JSON frame mid-line
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def run_worker() -> None:
    store = CodexUsageStore()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req_id = None
        try:
            req = json.loads(line)
            req_id = req.get("id")
            cmd = req.get("cmd")
            if cmd == "query":
                data = store.query_report(
                    period=str(req.get("period") or "default"),
                    start=str(req.get("start") or ""),
                    end=str(req.get("end") or ""),
                    model=str(req.get("model") or ""),
                    q=str(req.get("q") or ""),
                    limit=_safe_int(req.get("limit"), 250),
                    offset=_safe_int(req.get("offset"), 0),
                )
                out = {"id": req_id, "ok": True, "data": data}
            elif cmd == "get_settings":
                out = {"id": req_id, "ok": True, "data": load_ui_settings()}
            elif cmd == "save_settings":
                saved = save_ui_settings(req.get("settings"), reset=bool(req.get("reset")))
                out = {"id": req_id, "ok": True, "data": saved}
            else:
                out = {"id": req_id, "ok": False, "error": f"unknown command: {cmd}"}
        except Exception as exc:
            out = {"id": req_id, "ok": False, "error": str(exc)}
        try:
            sys.stdout.write(_dump_ipc_line(out) + "\n")
            sys.stdout.flush()
        except BrokenPipeError:
            return


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only local Codex GPT telemetry engine")
    parser.add_argument("--worker", action="store_true", help="Run persistent JSON-lines stdin/stdout worker")
    parser.add_argument("--period", default="default", choices=["default", "1h", "today", "7d", "30d", "all", "custom"])
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--q", default="")
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    if args.worker:
        run_worker()
        return

    store = CodexUsageStore()
    report = store.query_report(
        period=args.period,
        start=args.start,
        end=args.end,
        model=args.model,
        q=args.q,
        limit=args.limit,
    )
    if args.json:
        print(json.dumps(_sanitize_json_numbers(report), ensure_ascii=False, indent=2, allow_nan=False))
        return

    tot = report["totals"]
    print(f"Codex GPT Telemetry ({report['period']}) · {report['files']} session files · SQLite={report['sqlite']['mode']}")
    print(
        f"Requests: {tot['requests']} | Tokens: {tot['tokens']:,} | Cache Hit: {tot['cache_hit']*100:.2f}% | "
        f"Est. Cost: ${tot['cost']:.3f}"
    )
    print(
        f"TTFT avg/p50/p95: {tot['avg_ttft_ms']/1000:.2f}s / {tot['p50_ttft_ms']/1000:.2f}s / {tot['p95_ttft_ms']/1000:.2f}s "
        f"(coverage {tot['ttft_coverage']*100:.1f}%: sqlite={tot['sqlite_ttft_count']}, rollout={tot['rollout_ttft_count']})"
    )
    print(
        f"Answer TTFT avg: {tot['avg_tt_answer_ms']/1000:.2f}s | Thinking avg: {tot['avg_thinking_ms']/1000:.2f}s | "
        f"Duration avg: {tot['avg_duration_ms']/1000:.2f}s | Decode Speed: {tot['avg_speed']:.1f} tok/s"
    )


if __name__ == "__main__":
    main()

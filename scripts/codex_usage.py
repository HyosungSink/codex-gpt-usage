#!/usr/bin/env python3
"""Read-only local Codex GPT telemetry engine (TTFT, thinking latency, decode speed, cost & quota).

Security & Safety Guarantees:
- Strictly read-only on ~/.codex/sessions/**/*.jsonl (and optional archived_sessions).
- Never reads ~/.codex/auth.json, ~/.codex/config.toml, or any credentials/API keys.
- Never stores or emits prompt, assistant reply, thinking text, tool arguments, or tool outputs.
- WAL-safe SQLite access to ~/.codex/logs_<N>.sqlite (when enabled by settings):
    * Resolves symlinks first and checks -wal, -shm, and -journal beside the resolved DB path.
    * When sidecars are absent (Codex cleanly exited): opens with `mode=ro&immutable=1` pure pread()
      so SQLite NEVER creates -shm/-wal files or triggers a checkpoint, then re-verifies stat &
      sidecars after closing; if anything changed mid-read, discards rows and retries with `mode=ro`.
    * When active -wal/-shm exist (Codex running): opens with `mode=ro`, sets `PRAGMA query_only = ON`
      and short `busy_timeout`, runs a bounded indexed incremental scan (`idx_logs_ts` cold-start jump
      + raw `id` window), and immediately closes the connection BEFORE regex ingestion or cache writes.
    * Never writes any file inside ~/.codex/; all local cache/settings live in
      ~/.cache/codex-gpt-usage/ (0700/0600) and ~/.config/codex-gpt-usage/ (0700/0600).
"""

from __future__ import annotations

import argparse
from array import array
import bisect
import ctypes
import ctypes.util
import gc
import gzip
import hashlib
import json
import math
import operator
import os
import re
import shutil
import signal
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote as url_quote

CACHE_VERSION = 3
PARSER_REV = 7
SQLITE_TIMING_INGEST_REV = 2
HEATMAP_WEEKS = 24
HEATMAP_DAYS = HEATMAP_WEEKS * 7
SERIES_BUCKET_THRESHOLD = 4000
SERIES_TARGET_TIME_SLOTS = 1200
SQLITE_MAX_ROWS_PER_SCAN = 30000
SQLITE_ID_SCAN_WINDOW = 200_000
SQLITE_SCAN_BUDGET_SEC = 0.45
SQLITE_SPAN_RETENTION_SEC = 14 * 86400
SQLITE_MAX_SPANS = 30000
MAX_WORKER_STDIN_BYTES = 65_536
MAX_ROLLOUT_LINE_BYTES = 64 * 1024 * 1024
MAX_ZST_DECOMPRESSED_BYTES = 512 * 1024 * 1024
MAX_SHARD_DECOMPRESSED_BYTES = 256 * 1024 * 1024
ZST_DISCOVERY_TTL_SEC = 30.0
ZST_BG_FLUSH_FILES = 64
ZST_BG_FLUSH_SEC = 4.0
ZST_TRANSIENT_RETRY_SEC = 60.0
ZST_MAX_TRANSIENT_RETRIES = 3
MAX_EXTRA_CODEX_HOMES = 16
COLD_JSONL_AGE_SEC = 3 * 86400
COLD_JSONL_THRESHOLD = 32
EXTRA_COLD_SCAN_TTL_SEC = 60.0
MAX_DECODE_SPEED_TPS = 2000.0
MIN_STEADY_DECODE_MS = 800
MIN_STEADY_DECODE_TOKENS = 150
HUNG_DECODE_MIN_MS = 60_000
HUNG_DECODE_MAX_TPS = 5.0
BUFFERED_REASONING_MAX_DECODE_MS = 1500
BUFFERED_REASONING_FLUSH_MS = 100
BUFFERED_REASONING_BURST_TPS = 150
MAX_TTFT_RATIO_PCT = 90
BUFFERED_BURST_MAX_DECODE_MS = 2500
BUFFERED_BURST_TTFT_RATIO_PCT = 78
BUFFERED_REAS_TTFT_RATIO_PCT = 70
BUFFERED_STALL_MIN_TTFT_MS = 10000
MIN_VALID_TS_SEC = 946_684_800  # 2000-01-01T00:00:00Z
MAX_VALID_TS_SEC = 4_102_444_800  # 2100-01-01T00:00:00Z
QUOTA_TIMELINE_CACHE_VERSION = 4
QUOTA_TIMELINE_SYNC_BUDGET_SEC = 3.0
QUOTA_TIMELINE_FLUSH_SEC = 4.0
QUOTA_TIMELINE_MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
QUOTA_RESET_JITTER_SEC = 600
QUOTA_EPISODE_STEP_PCT = 5.0
QUOTA_EPISODE_IDLE_MS = 15 * 60 * 1000
QUOTA_HEARTBEAT_MS = 30 * 60 * 1000

DEFAULT_UI_SETTINGS: dict[str, Any] = {
    "lang": "auto",  # "auto" | "zh" | "en"
    "default_period": "today",  # "1h" | "today" | "7d" | "30d" | "all"
    "rows_per_page": 20,  # 1..500
    "auto_refresh_sec": 10,  # 0 | 5 | 10 | 30
    "default_x_scale": "active",  # "active" | "linear"
    "default_additive_mode": "cumulative",  # "cumulative" | "per_call"
    "semantic_colors": True,
    "use_logs_sqlite": True,  # WAL-safe incremental read of logs_<N>.sqlite (False = pure plaintext rollout mode)
    "include_zst": True,  # Background streaming read-only index of historical *.jsonl.zst sessions
    "include_archived": False,  # Also scan ~/.codex/archived_sessions
    "show_quota": True,  # Show official rate_limits embedded in local rollout logs
    "extra_codex_homes": [],  # Optional read-only extra .codex directories: [{"path": ..., "label": ..., "enabled": True}]
}

VALID_LANGS = {"auto", "zh", "en"}
VALID_DEFAULT_PERIODS = {"1h", "today", "7d", "30d", "all"}
VALID_AUTO_REFRESH_SECS = {0, 5, 10, 30}
VALID_X_SCALES = {"active", "linear"}
VALID_ADDITIVE_MODES = {"cumulative", "per_call"}

# Reference Standard API list pricing (short context <=272K, $ per 1M tokens):
# (uncached_input, output, cache_read, cache_write).
# Priority / fast / ultrafast / flex service tiers apply tier multipliers where noted.
MODEL_PRICES: dict[str, tuple[float, float, float, float]] = {
    "gpt-6.3-astra": (8.00, 40.00, 0.40, 10.00),
    "gpt-6.2-astra": (8.00, 40.00, 0.40, 10.00),
    "gpt-6.2-sol": (2.00, 10.00, 0.10, 2.50),
    "gpt-6.1-sol": (2.00, 10.00, 0.10, 2.50),
    "gpt-6.1-terra": (1.00, 5.00, 0.05, 1.25),
    "gpt-6-astra": (10.00, 50.00, 1.00, 12.50),
    "gpt-6-sol": (2.00, 10.00, 0.20, 2.50),
    "gpt-6-luna": (0.10, 0.50, 0.01, 0.125),
    "gpt-5.6-sol": (5.00, 30.00, 0.50, 6.25),
    "gpt-5.6-terra": (2.00, 12.00, 0.20, 2.50),
    "gpt-5.6-luna": (0.20, 1.20, 0.02, 0.25),
    "gpt-5.5": (2.50, 15.00, 0.25, 3.125),
    "gpt-5.4": (2.50, 15.00, 0.25, 3.125),
    "gpt-5.4-mini": (0.75, 4.50, 0.075, 0.9375),
    "gpt-5.3-codex": (1.75, 14.00, 0.175, 2.1875),
    "gpt-5.3-codex-spark": (0.50, 4.00, 0.05, 0.625),
    "gpt-5.2": (1.75, 14.00, 0.175, 2.1875),
    "gpt-5.2-codex": (1.75, 14.00, 0.175, 2.1875),
    "gpt-5.1": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5.1-codex": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5.1-codex-max": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5.1-codex-mini": (0.25, 2.00, 0.025, 0.3125),
    "gpt-5": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5-codex": (1.25, 10.00, 0.125, 1.5625),
    "gpt-5-pro": (15.00, 120.00, 1.50, 18.75),
    "gpt-5-mini": (0.25, 2.00, 0.025, 0.3125),
    "gpt-5-nano": (0.05, 0.40, 0.005, 0.0625),
    "o3": (2.00, 8.00, 0.50, 2.50),
    "o3-pro": (20.00, 80.00, 5.00, 25.00),
    "o3-mini": (1.10, 4.40, 0.55, 1.375),
    "o4-mini": (1.10, 4.40, 0.275, 1.375),
    "gpt-4.1": (2.00, 8.00, 0.50, 2.50),
    "gpt-4.1-mini": (0.40, 1.60, 0.10, 0.50),
    "gpt-4.1-nano": (0.10, 0.40, 0.025, 0.125),
}

# Personal subscription (Included Usage) Fast / Priority & Ultrafast multipliers by model:
# - Fast: GPT-6.3 Astra / GPT-6.2 Astra / GPT-6.2 Sol -> 2.0x; GPT-6.1 / GPT-6 / GPT-5.6 series -> 2.5x
# - Ultrafast: GPT-6.2 Astra / Sol -> 3.0x promo through 2027-02-28 (6.0x thereafter); GPT-6.1 / GPT-6 -> 8.0x
PRIORITY_MULTIPLIER_BY_MODEL: dict[str, float] = {
    "gpt-6.1-sol": 2.5,
    "gpt-6.1-terra": 2.5,
    "gpt-6-astra": 2.5,
    "gpt-6-sol": 2.5,
    "gpt-6-luna": 2.5,
    "gpt-5.6-sol": 2.5,
    "gpt-5.6-terra": 2.5,
    "gpt-5.6-luna": 2.5,
}
DEFAULT_PRIORITY_MULTIPLIER = 2.0
ULTRAFAST_MULTIPLIER_BY_MODEL: dict[str, float] = {
    "gpt-6.1-sol": 8.0,
    "gpt-6.1-terra": 8.0,
    "gpt-6-astra": 8.0,
    "gpt-6-sol": 8.0,
    "gpt-6-luna": 8.0,
}
ULTRAFAST_PROMO_MODELS: set[str] = {"gpt-6.2-astra", "gpt-6.2-sol"}
ULTRAFAST_PROMO_END_TS = 1_803_859_200  # 2027-03-01T00:00:00Z (3.0x promo valid through 2027-02-28)
ULTRAFAST_MULTIPLIER = 6.0
FLEX_MULTIPLIER = 0.5
_PRICING_BASE_DIGEST = hashlib.sha256(
    json.dumps(
        [
            sorted(MODEL_PRICES.items()),
            sorted(PRIORITY_MULTIPLIER_BY_MODEL.items()),
            DEFAULT_PRIORITY_MULTIPLIER,
            sorted(ULTRAFAST_MULTIPLIER_BY_MODEL.items()),
            sorted(ULTRAFAST_PROMO_MODELS),
            ULTRAFAST_PROMO_END_TS,
            ULTRAFAST_MULTIPLIER,
            FLEX_MULTIPLIER,
        ],
        separators=(",", ":"),
    ).encode("utf-8")
).hexdigest()[:16]


def _current_pricing_digest() -> str:
    return f"{_PRICING_BASE_DIGEST}:{1 if time.time() < ULTRAFAST_PROMO_END_TS else 0}"

_RE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_DATE_SUFFIX = re.compile(r"-20\d{2}-\d{2}-\d{2}$")
_RE_SAFE_VARIANT_SUFFIX = re.compile(
    r"^(?:-(?:preview|latest|chat-latest|exp|beta|alpha|20\d{6}|20\d{2}-\d{2}-\d{2}))+$"
)
_RE_EFFORT_SAFE = re.compile(r"^[a-z0-9_-]{1,24}$")
_RE_TIER_SAFE = re.compile(r"^[a-z0-9_-]{1,24}$")
_RE_UUID_IN_STEM = re.compile(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")
_RE_THREAD_IN_BODY = re.compile(r"thread_id=([0-9a-fA-F-]{36})")
_RE_OUTPUT_ITEM = re.compile(r'Output item item_type="([^"]+)" item_id="([^"]+)"')
_RE_LAST_RESP_ID = re.compile(r'last_model_response_id="([^"]+)"')
_RE_OPENAI_ID_PREFIX = re.compile(r"^[a-z]{2,8}_([0-9a-fA-F]{16})[0-9a-fA-F]{8,}$")


def _openai_id_prefix(val: Any) -> str:
    """Return the 16-hex OpenAI response/item family prefix, or '' for non-OpenAI / synthetic IDs."""
    if not isinstance(val, str) or "_" not in val:
        return ""
    m = _RE_OPENAI_ID_PREFIX.match(val)
    return m.group(1).lower() if m else ""
_RE_LOG_MODEL = re.compile(r'\bmodel="([^"]+)"')
_RE_LOG_EFFORT = re.compile(r'\beffort=Some\(([^)]+)\)')
_RE_LOG_TIER = re.compile(r'(?:"service_tier"\s*:\s*"([^"]+)"|\bservice_tier=Some\("?([A-Za-z0-9_-]+)"?\))')
_RE_EXEC_THREAD = re.compile(r'\bexec thread_id=([0-9a-fA-F-]{36})')
_RE_LOGS_DB_NAME = re.compile(r"^logs_(\d+)\.sqlite$")
_RE_ISO_PARTS = re.compile(r"^(\d{4}-\d{2}-\d{2})[Tt ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?(.*)$")
_RE_TZ_COMPACT = re.compile(r"^([+-]\d{2})(\d{2})$")
_RE_TZ_HOUR = re.compile(r"^([+-]\d{2})$")
_ABS_PATH_PREFIX = r"(?:/(?:Users|home|private|var|tmp|opt|etc|Volumes|mnt|root|srv|Library|usr|data|media|proc|sys|dev|bin|sbin|Applications|System|nix|run)/|[A-Za-z]:[/\\])"
_RE_ABS_PATH = re.compile(
    rf"""(?:'{_ABS_PATH_PREFIX}(?:\\.|[^'\r\n])*'?|"{_ABS_PATH_PREFIX}(?:\\.|[^"\r\n])*"?|{_ABS_PATH_PREFIX}[^\s:'",)]+(?:(?:[ \t][^\s:'",)/\\]+){{1,4}}(?=[/\\][^\s:'",)]+)|[/\\][^\s:'",)]+)*)"""
)
_RE_ROLLOUT_MONTH = re.compile(r"(20\d{2})[-/](\d{2})(?:[-/](\d{2}))?")
_RE_ROLLOUT_FILENAME_TS = re.compile(r"rollout-(20\d{2})-(\d{2})-(\d{2})T(\d{2})-(\d{2})-(\d{2})(?:-|$)")
_FLATTENED_TS_DRIFT_MS = 2 * 86_400_000  # >=48h drift from filename (strictly beyond any timezone offset)
_FORK_REPLAY_LINE_GAP_MS = 500  # consecutive lines in Codex's synchronous fork replay flush arrive <=500ms apart
_FORK_REPLAY_MAX_SPAN_MS = 15_000  # safety upper bound for total opening replay flush duration
_FORK_REPLAY_INSTANT_TC_MS = 50  # forked token_count <=50ms after L1 session_meta cannot be a live LLM response
_RE_VALID_SHARD_MONTH = re.compile(r"^(?:jsonl-)?(?:20\d{2}-(?:0[1-9]|1[0-2])[ab]?|other)$")
_RE_CTRL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_RE_LINE_HEAD_B = re.compile(
    rb'^\{\s*"timestamp"\s*:\s*"([^"]{10,48})"(?:\s*,\s*"ordinal"\s*:\s*\d+)?\s*,\s*"type"\s*:\s*"([^"]{2,40})"'
)
_RE_PTYPE_B = re.compile(rb'"payload"\s*:\s*\{\s*"type"\s*:\s*"([^"]{2,48})"')
_RE_ROLE_B = re.compile(rb'"role"\s*:\s*"([^"]{1,24})"')
_RE_ID_ONLY_B = re.compile(rb'"id"\s*:\s*"([^"]{1,96})"')
_RE_CALL_ID_B = re.compile(rb'"call_id"\s*:\s*"([^"]{1,96})"')
_RE_STARTED_MS_OPT_B = re.compile(rb'"started_at_ms"\s*:\s*(\d+|null)')
_RE_COMPLETED_MS_OPT_B = re.compile(rb'"completed_at_ms"\s*:\s*(\d+|null)')
_RE_ITEM_TYPE_B = re.compile(rb'"item"\s*:\s*\{[^{}]{0,256}"type"\s*:\s*"([^"]{1,48})"')
_RE_ITEM_ID_ONLY_B = re.compile(rb'"item"\s*:\s*\{[^{}]{0,256}"id"\s*:\s*"([^"]{1,96})"')
_RE_ITEM_CALL_ID_B = re.compile(rb'"item"\s*:\s*\{[^{}]{0,256}"call_id"\s*:\s*"([^"]{1,96})"')


def _extract_pref_id_b(buf: bytes, *, last: bool = False) -> str:
    """Extract preferred item id matching json.loads ('id' strictly before 'call_id')."""
    if not buf:
        return ""
    if last:
        ms = _RE_ID_ONLY_B.findall(buf)
        if ms:
            return _clean_str(ms[-1].decode("utf-8", "ignore"), 96).strip()
        mc = _RE_CALL_ID_B.findall(buf)
        return _clean_str(mc[-1].decode("utf-8", "ignore"), 96).strip() if mc else ""
    m = _RE_ID_ONLY_B.search(buf)
    if m is not None:
        return _clean_str(m.group(1).decode("utf-8", "ignore"), 96).strip()
    m = _RE_CALL_ID_B.search(buf)
    return _clean_str(m.group(1).decode("utf-8", "ignore"), 96).strip() if m is not None else ""


def _extract_pref_item_id_b(buf: bytes) -> str:
    """Extract preferred nested item id matching json.loads ('id' strictly before 'call_id')."""
    if not buf:
        return ""
    m = _RE_ITEM_ID_ONLY_B.search(buf)
    if m is not None:
        return _clean_str(m.group(1).decode("utf-8", "ignore"), 96).strip()
    m = _RE_ITEM_CALL_ID_B.search(buf)
    return _clean_str(m.group(1).decode("utf-8", "ignore"), 96).strip() if m is not None else ""
_RE_NESTED_PAYLOAD_KEY_B = re.compile(rb'"(?:encrypted_content|content|summary|input|arguments|output|action)"\s*:')


_EFFORT_MEMO: dict[Any, str] = {}
_TIER_MEMO: dict[Any, str] = {}
_PRICE_MULT_CACHE: dict[tuple[str, str], tuple[float, float, float, float, float] | None] = {}
_TS_SLOT_CACHE_TZ: tuple[Any, ...] = ()
_TS_SLOT_CACHE: dict[int, tuple[str, str, int, str]] = {}

_NICE_SERIES_SLOTS_MS: tuple[int, ...] = (
    60_000,         # 1m
    120_000,        # 2m
    300_000,        # 5m
    600_000,        # 10m
    900_000,        # 15m
    1_800_000,      # 30m
    3_600_000,      # 1h
    7_200_000,      # 2h
    10_800_000,     # 3h
    14_400_000,     # 4h
    21_600_000,     # 6h
    28_800_000,     # 8h
    43_200_000,     # 12h
    86_400_000,     # 1d
    172_800_000,    # 2d
    259_200_000,    # 3d
    604_800_000,    # 7d
)


def _clean_str(val: Any, max_len: int = 256) -> str:
    if val is None:
        return ""
    if type(val) is str:
        s = val if len(val) <= max_len else val[:max_len]
        if s.isascii():
            return s
    else:
        s = str(val)
        if len(s) > max_len:
            s = s[:max_len]
        if s.isascii():
            return s
    # Replace lone UTF-16 surrogates so JSON/UTF-8 encoding never raises UnicodeEncodeError
    try:
        s.encode("utf-8")
        return s
    except UnicodeEncodeError:
        return s.encode("utf-8", "replace").decode("utf-8")


def _sanitize_effort(val: Any) -> str:
    if type(val) is str:
        hit = _EFFORT_MEMO.get(val)
        if hit is not None:
            return hit
        s = _clean_str(val, 32).strip().strip('"').strip("'").lower()
        res = sys.intern(s) if _RE_EFFORT_SAFE.match(s) else ""
        if len(_EFFORT_MEMO) < 512:
            _EFFORT_MEMO[val] = res
        return res
    s = _clean_str(val, 32).strip().strip('"').strip("'").lower()
    return sys.intern(s) if _RE_EFFORT_SAFE.match(s) else ""


def _sanitize_tier(val: Any) -> str:
    if type(val) is str:
        hit = _TIER_MEMO.get(val)
        if hit is not None:
            return hit
        s = _clean_str(val, 32).strip().strip('"').strip("'").lower()
        res = sys.intern(s) if _RE_TIER_SAFE.match(s) else ""
        if len(_TIER_MEMO) < 512:
            _TIER_MEMO[val] = res
        return res
    s = _clean_str(val, 32).strip().strip('"').strip("'").lower()
    return sys.intern(s) if _RE_TIER_SAFE.match(s) else ""


def _safe_error_text(exc: BaseException, prefix: str = "") -> str:
    """Return a compact, path-redacted error description safe for JSON responses & logs."""
    # Redact paths BEFORE truncating to 140 chars so long quoted paths never lose their closing quote and leak tails
    raw = _clean_str(str(exc), 2048).replace("\r", " ").replace("\n", " ").strip()
    redacted = _RE_ABS_PATH.sub("<path>", raw)
    if not redacted:
        redacted = exc.__class__.__name__
    out = f"{prefix}{redacted}" if prefix else redacted
    return out[:140]


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if isinstance(val, bool):
            return default
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if isinstance(val, bool):
            return default
        if isinstance(val, int):
            return val
        f = float(val)
        return int(f) if math.isfinite(f) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_finite_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val) if math.isfinite(val) else None
    return None


def _sanitize_json_obj(obj: Any) -> Any:
    if obj is None or isinstance(obj, bool) or isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, str):
        try:
            obj.encode("utf-8")
            return obj
        except UnicodeEncodeError:
            return obj.encode("utf-8", "replace").decode("utf-8")
    if isinstance(obj, dict):
        return {_clean_str(k, 256): _sanitize_json_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_obj(v) for v in obj]
    return _clean_str(obj, 256)


_OS_MEM_TRIM_FN: Any = None
_OS_MEM_TRIM_INIT = False
_OS_MEM_TRIM_LOCK = threading.Lock()


def _release_freed_os_memory() -> None:
    """Ask the OS allocator to reclaim freed heap pages (macOS malloc_zone_pressure_relief / Linux malloc_trim)."""
    global _OS_MEM_TRIM_FN, _OS_MEM_TRIM_INIT
    if not _OS_MEM_TRIM_INIT:
        with _OS_MEM_TRIM_LOCK:
            if not _OS_MEM_TRIM_INIT:
                fn_pair: Any = None
                try:
                    if sys.platform == "darwin":
                        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
                        fn = lib.malloc_zone_pressure_relief
                        fn.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
                        fn.restype = ctypes.c_size_t
                        fn_pair = ("darwin", fn)
                    elif sys.platform.startswith("linux"):
                        libc_name = ctypes.util.find_library("c") or "libc.so.6"
                        lib = ctypes.CDLL(libc_name)
                        fn = lib.malloc_trim
                        fn.argtypes = [ctypes.c_size_t]
                        fn.restype = ctypes.c_int
                        fn_pair = ("linux", fn)
                except Exception:
                    fn_pair = None
                _OS_MEM_TRIM_FN = fn_pair
                _OS_MEM_TRIM_INIT = True
    trim_pair = _OS_MEM_TRIM_FN
    if trim_pair is None:
        return
    try:
        kind, fn = trim_pair
        if kind == "darwin":
            fn(None, 0)
        else:
            fn(0)
    except Exception:
        pass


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


def _should_chmod_private_dir(parent: Path, *, created_new: bool = False) -> bool:
    """Only chmod 0700 app-dedicated or newly created directories, never $HOME, /tmp, ~/.config, ~/.cache, or system roots."""
    try:
        resolved = parent.resolve()
        home_resolved = Path.home().resolve()
        tmp_resolved = Path(tempfile.gettempdir()).resolve()
        shared_blocked = {
            resolved.parent,
            home_resolved,
            tmp_resolved,
            Path("/tmp").resolve(),
            (home_resolved / ".config").resolve(),
            (home_resolved / ".cache").resolve(),
            (home_resolved / ".local").resolve(),
            (home_resolved / ".local" / "share").resolve(),
            Path("/etc").resolve(),
            Path("/var").resolve(),
        }
        if resolved in shared_blocked:
            return False
        if created_new:
            return True
        return (
            resolved.name == "codex-gpt-usage"
            or resolved.name.startswith("zst-cache-")
            or resolved.parent.name == "codex-gpt-usage"
        )
    except OSError:
        return False


_RE_OLD_QUOTA_CACHE = re.compile(r"^quota-timeline-v(\d+)\.json\.gz$")
_RE_OLD_ROLLOUT_CACHE = re.compile(r"^rollout-cache-v(\d+)\.json$")
_RE_OLD_SQLITE_CACHE = re.compile(r"^sqlite-timing-cache-v(\d+)(?:-[0-9a-f]+)?\.json$")


def _cleanup_stale_tmp_files(directory: Path, max_age_sec: float = 300.0) -> None:
    try:
        if not directory.is_dir():
            return
        cutoff = time.time() - max_age_sec
        for entry in os.scandir(directory):
            if entry.is_file() and entry.name.startswith(".tmp-") and (
                entry.name.endswith(".json") or entry.name.endswith(".json.gz") or entry.name.endswith(".bin")
            ):
                try:
                    if entry.stat().st_mtime < cutoff:
                        os.unlink(entry.path)
                except OSError:
                    pass
    except OSError:
        pass


def _cleanup_obsolete_cache_files(directory: Path) -> None:
    """Remove strictly older versioned cache files left behind by prior plugin upgrades."""
    try:
        if not directory.is_dir():
            return
        for entry in os.scandir(directory):
            if not entry.is_file(follow_symlinks=False):
                continue
            name = entry.name
            m_q = _RE_OLD_QUOTA_CACHE.match(name)
            if m_q and int(m_q.group(1)) < QUOTA_TIMELINE_CACHE_VERSION:
                try:
                    os.unlink(entry.path)
                except OSError:
                    pass
                continue
            m_r = _RE_OLD_ROLLOUT_CACHE.match(name)
            if m_r and int(m_r.group(1)) < CACHE_VERSION:
                try:
                    os.unlink(entry.path)
                except OSError:
                    pass
                continue
            m_s = _RE_OLD_SQLITE_CACHE.match(name)
            if m_s and int(m_s.group(1)) < CACHE_VERSION:
                try:
                    os.unlink(entry.path)
                except OSError:
                    pass
    except OSError:
        pass


def _atomic_write_json(path: Path, data: Any, *, pre_sanitized: bool = False) -> None:
    existed_before = path.parent.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    if _should_chmod_private_dir(path.parent, created_new=not existed_before):
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    if pre_sanitized:
        try:
            payload_str = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        except ValueError:
            payload_str = json.dumps(_sanitize_json_obj(data), ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    else:
        payload_str = json.dumps(_sanitize_json_obj(data), ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=str(path.parent))
    fh = None
    try:
        fh = os.fdopen(fd, "w", encoding="utf-8")
        fd = -1
        try:
            os.fchmod(fh.fileno(), 0o600)
        except (OSError, AttributeError):
            pass
        fh.write(payload_str)
        fh.flush()
        fh.close()
        fh = None
        os.replace(tmp_name, path)
    except BaseException:
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
        elif fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_json_gz(path: Path, data: Any, *, pre_sanitized: bool = False) -> None:
    """Atomically write compact gzipped JSON (level 1: ~15-25x smaller than verbose JSON, fast I/O, 0600)."""
    existed_before = path.parent.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    if _should_chmod_private_dir(path.parent, created_new=not existed_before):
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    clean = data if pre_sanitized else _sanitize_json_obj(data)
    raw_bytes = json.dumps(clean, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    gz_bytes = gzip.compress(raw_bytes, compresslevel=1)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".json.gz", dir=str(path.parent))
    fh = None
    try:
        fh = os.fdopen(fd, "wb")
        fd = -1
        try:
            os.fchmod(fh.fileno(), 0o600)
        except (OSError, AttributeError):
            pass
        fh.write(gz_bytes)
        fh.flush()
        fh.close()
        fh = None
        os.replace(tmp_name, path)
    except BaseException:
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
        elif fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_bounded_gzip(path: Path, max_bytes: int = MAX_SHARD_DECOMPRESSED_BYTES) -> bytes:
    """Decompress a gzip file in fixed 1 MiB chunks (zero realloc staircase) with a hard byte ceiling."""
    chunks: list[bytes] = []
    total = 0
    with gzip.open(path, "rb") as gfh:
        while True:
            chunk = gfh.read(1_048_576)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("gzip shard exceeded maximum decompressed size")
            chunks.append(chunk)
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


def _default_source_label(path_str: str) -> str:
    try:
        p = Path(path_str)
        name = p.name.strip()
        if not name or name.lower() in (".codex", "codex"):
            parent_name = p.parent.name.strip()
            if parent_name:
                return _clean_str(parent_name, 48)
        if name:
            return _clean_str(name, 48)
    except (OSError, ValueError):
        pass
    return "Extra"


def _source_id_for_resolved(resolved: Path) -> str:
    return "src_" + hashlib.sha256(str(resolved).encode("utf-8", "replace")).hexdigest()[:10]


def _sanitize_extra_codex_homes(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen_norm: set[str] = set()
    for item in raw:
        if len(out) >= MAX_EXTRA_CODEX_HOMES:
            break
        if isinstance(item, str):
            raw_path = item
            raw_label = ""
            enabled = True
        elif isinstance(item, dict):
            raw_path = item.get("path")
            raw_label = item.get("label") or ""
            enabled = item["enabled"] if isinstance(item.get("enabled"), bool) else True
        else:
            continue
        if not isinstance(raw_path, str):
            continue
        ps = _clean_str(raw_path, 512).strip()
        if not ps or _RE_CTRL_CHARS.search(ps):
            continue
        try:
            p_exp = Path(ps).expanduser()
        except (OSError, RuntimeError, ValueError):
            continue
        if not p_exp.is_absolute():
            continue
        # Reject filesystem roots (/, C:\) both before and after normalization/symlink resolution
        if p_exp.parent == p_exp:
            continue
        clean_path = os.path.normpath(str(p_exp))
        p_norm = Path(clean_path)
        if p_norm.parent == p_norm:
            continue
        try:
            p_res = p_exp.resolve()
            if p_res.parent == p_res:
                continue
            norm_key = str(p_res)
        except OSError:
            norm_key = clean_path
        if norm_key in seen_norm:
            continue
        seen_norm.add(norm_key)
        label_s = _clean_str(raw_label, 48).strip() if isinstance(raw_label, str) else ""
        label_s = _RE_CTRL_CHARS.sub("", label_s).strip()
        if not label_s:
            label_s = _default_source_label(clean_path)
        out.append({"path": clean_path, "label": label_s, "enabled": bool(enabled)})
    return out


def _configured_codex_sources(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ordered Codex home sources: primary first, followed by deduplicated extra homes."""
    primary_path = _codex_home()
    try:
        primary_resolved = primary_path.resolve()
    except OSError:
        primary_resolved = primary_path
    sources: list[dict[str, Any]] = [
        {
            "id": "primary",
            "label": "",
            "path": primary_path,
            "path_str": str(primary_path),
            "resolved": primary_resolved,
            "is_primary": True,
            "enabled": True,
        }
    ]
    seen_resolved: set[str] = {str(primary_resolved)}

    extra_items = list(_sanitize_extra_codex_homes(settings.get("extra_codex_homes")))
    env_extra = os.environ.get("CODEX_EXTRA_HOMES", "").strip()
    if env_extra:
        env_raw: list[Any] = []
        if env_extra.startswith("["):
            try:
                parsed_env = json.loads(env_extra)
                if isinstance(parsed_env, list):
                    env_raw = parsed_env
            except (json.JSONDecodeError, ValueError):
                env_raw = []
        else:
            for part in env_extra.split(os.pathsep):
                part = part.strip()
                if not part:
                    continue
                if "=" in part and not part.startswith("/") and not part.startswith("~"):
                    lbl, pth = part.split("=", 1)
                    env_raw.append({"label": lbl.strip(), "path": pth.strip(), "enabled": True})
                else:
                    env_raw.append({"path": part, "enabled": True})
        extra_items.extend(_sanitize_extra_codex_homes(env_raw))

    for item in extra_items:
        if len(sources) >= MAX_EXTRA_CODEX_HOMES + 1:
            break
        p = Path(item["path"])
        try:
            res = p.resolve()
        except OSError:
            res = p
        res_s = str(res)
        if res_s in seen_resolved:
            continue
        seen_resolved.add(res_s)
        sources.append(
            {
                "id": _source_id_for_resolved(res),
                "label": item["label"],
                "path": p,
                "path_str": item["path"],
                "resolved": res,
                "is_primary": False,
                "enabled": bool(item["enabled"]),
            }
        )
    return sources


def sanitize_settings(raw: dict[str, Any] | None, base: dict[str, Any] | None = None) -> dict[str, Any]:
    src_base = DEFAULT_UI_SETTINGS if base is None else base
    out = dict(src_base)
    out["extra_codex_homes"] = _sanitize_extra_codex_homes(src_base.get("extra_codex_homes"))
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
    for bkey in ("semantic_colors", "use_logs_sqlite", "include_zst", "include_archived", "show_quota"):
        if isinstance(raw.get(bkey), bool):
            out[bkey] = raw[bkey]
    if "extra_codex_homes" in raw and isinstance(raw.get("extra_codex_homes"), list):
        out["extra_codex_homes"] = _sanitize_extra_codex_homes(raw.get("extra_codex_homes"))
    return out


def load_ui_settings() -> dict[str, Any]:
    path = _settings_path()
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            return sanitize_settings(raw)
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        pass
    return sanitize_settings(None)


def save_ui_settings(patch: dict[str, Any] | None = None, *, reset: bool = False) -> dict[str, Any]:
    cur = sanitize_settings(None) if reset else load_ui_settings()
    merged = sanitize_settings(patch or {}, cur) if not reset else cur
    _atomic_write_json(_settings_path(), merged)
    return merged


def parse_iso_ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value:
        return None
    s = value.strip()
    m = _RE_ISO_PARTS.match(s)
    if m:
        day_part, time_part, frac, tz = m.groups()
        tz = tz.strip()
        if tz in ("Z", "z"):
            tz = "+00:00"
        else:
            mc = _RE_TZ_COMPACT.match(tz)
            if mc:
                tz = f"{mc.group(1)}:{mc.group(2)}"
            else:
                mh = _RE_TZ_HOUR.match(tz)
                if mh:
                    tz = f"{mh.group(1)}:00"
        if frac:
            frac_norm = (frac[:6]).ljust(6, "0")
            s = f"{day_part}T{time_part}.{frac_norm}{tz}"
        else:
            s = f"{day_part}T{time_part}{tz}"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ts_sec = dt.timestamp()
        if not (MIN_VALID_TS_SEC <= ts_sec <= MAX_VALID_TS_SEC):
            return None
        return int(round(ts_sec * 1000))
    except (ValueError, OverflowError, OSError):
        return None


def parse_local_date(value: Any) -> tuple[int, int, int] | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not _RE_DATE.match(s):
        return None
    try:
        dt = datetime.strptime(s, "%Y-%m-%d")
        if dt.year < 1970 or dt.year > 2099:
            return None
        return dt.year, dt.month, dt.day
    except ValueError:
        return None


def _local_midnight_ms(year: int, month: int, day: int) -> int:
    """Resolve exact local midnight timestamp for (year, month, day) honoring DST transitions."""
    return int(round(datetime(year, month, day, 0, 0, 0).timestamp() * 1000))


def _safe_local_dt_from_ms(ts_ms: int) -> datetime:
    ts_sec = ts_ms / 1000.0
    if not (MIN_VALID_TS_SEC <= ts_sec <= MAX_VALID_TS_SEC):
        ts_sec = max(MIN_VALID_TS_SEC, min(MAX_VALID_TS_SEC, ts_sec))
    return datetime.fromtimestamp(ts_sec, tz=timezone.utc).astimezone()


def _format_local_ts_day(ts_ms: int, tz_sig: tuple[Any, ...] | None = None) -> tuple[str, str]:
    """Fast 15-minute-slot cached local ISO timestamp (timespec='seconds') and YYYY-MM-DD day string.

    Exact across every IANA timezone (including :30 and :45 offsets and DST transitions, which align to 15m/30m/60m).
    """
    global _TS_SLOT_CACHE_TZ
    ts_sec = ts_ms // 1000
    if ts_sec < MIN_VALID_TS_SEC:
        ts_sec = MIN_VALID_TS_SEC
    elif ts_sec > MAX_VALID_TS_SEC:
        ts_sec = MAX_VALID_TS_SEC
    if tz_sig is not None and tz_sig != _TS_SLOT_CACHE_TZ:
        _TS_SLOT_CACHE.clear()
        _TS_SLOT_CACHE_TZ = tz_sig
    slot = ts_sec // 900
    entry = _TS_SLOT_CACHE.get(slot)
    if entry is None:
        base_sec = slot * 900
        dt0 = datetime.fromtimestamp(base_sec, tz=timezone.utc).astimezone()
        if dt0.minute <= 45 and dt0.second == 0:
            iso0 = dt0.isoformat(timespec="seconds")
            day_s = sys.intern(iso0[:10])
            prefix_h = iso0[:14]  # "YYYY-MM-DDTHH:"
            tz_off = sys.intern(iso0[19:])
            entry = (day_s, prefix_h, dt0.minute, tz_off)
            if len(_TS_SLOT_CACHE) >= 65_536:
                _TS_SLOT_CACHE.clear()
            _TS_SLOT_CACHE[slot] = entry
        else:
            dt_exact = datetime.fromtimestamp(ts_sec, tz=timezone.utc).astimezone()
            iso_e = dt_exact.isoformat(timespec="seconds")
            return iso_e, sys.intern(iso_e[:10])
    day_s, prefix_h, base_min, tz_off = entry
    rem = ts_sec - slot * 900
    mm = base_min + (rem // 60)
    ss = rem % 60
    return f"{prefix_h}{mm:02d}:{ss:02d}{tz_off}", day_s


def _current_tz_sig() -> tuple[Any, ...]:
    if hasattr(time, "tzset"):
        try:
            time.tzset()
        except OSError:
            pass
    now = datetime.now().astimezone()
    return (time.tzname, time.timezone, time.altzone, now.utcoffset())


def normalize_model(raw: str | None) -> str:
    if not raw:
        return "unknown"
    s = _clean_str(raw, 128).strip()
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    s_low = s.lower()
    s_low = _RE_DATE_SUFFIX.sub("", s_low)
    return s_low or "unknown"


def _is_fast_tier(service_tier: str) -> bool:
    return service_tier in ("priority", "fast", "ultrafast")


def _resolve_price_mult(
    model: str,
    service_tier: str,
    ts_sec: float | None = None,
) -> tuple[float, float, float, float, float] | None:
    eff_ts = ts_sec if (ts_sec is not None and ts_sec > 0) else time.time()
    is_promo = eff_ts < ULTRAFAST_PROMO_END_TS
    ck = (model, service_tier, is_promo)
    if ck in _PRICE_MULT_CACHE:
        return _PRICE_MULT_CACHE[ck]
    norm = normalize_model(model)
    matched_key = norm if norm in MODEL_PRICES else ""
    price = MODEL_PRICES.get(norm)
    if price is None:
        # Strict safe-variant suffix matching only (e.g., gpt-6.3-astra-preview -> gpt-6.3-astra).
        # Never match tier/size-changing suffixes like -pro, -mini, -nano, -spark, or .x minor versions.
        for key in sorted(MODEL_PRICES.keys(), key=len, reverse=True):
            if norm.startswith(key + "-"):
                tail = norm[len(key) :]
                if _RE_SAFE_VARIANT_SUFFIX.match(tail):
                    price = MODEL_PRICES[key]
                    matched_key = key
                    break
    if price is None:
        res = None
    else:
        tier = _sanitize_tier(service_tier)
        mkey = matched_key or norm
        mult = 1.0
        if tier in ("priority", "fast"):
            mult = PRIORITY_MULTIPLIER_BY_MODEL.get(mkey, DEFAULT_PRIORITY_MULTIPLIER)
        elif tier == "ultrafast":
            if mkey in ULTRAFAST_PROMO_MODELS and is_promo:
                mult = 3.0
            else:
                mult = ULTRAFAST_MULTIPLIER_BY_MODEL.get(mkey, ULTRAFAST_MULTIPLIER)
        elif tier == "flex" or tier == "batch":
            mult = FLEX_MULTIPLIER
        res = (price[0], price[1], price[2], price[3], mult)
    if len(_PRICE_MULT_CACHE) < 1024:
        _PRICE_MULT_CACHE[ck] = res
    return res


def estimate_cost(
    model: str,
    input_total: int,
    cached_input: int,
    cache_write: int,
    output_tokens: int,
    service_tier: str = "",
    ts_ms: int | None = None,
) -> float | None:
    ts_sec = (ts_ms / 1000.0) if (ts_ms is not None and ts_ms > 0) else None
    pm = _resolve_price_mult(model, service_tier, ts_sec=ts_sec)
    if pm is None:
        return None
    p_in, p_out, p_cr, p_cw, mult = pm
    uncached = input_total - cached_input
    if uncached < 0:
        uncached = 0
    base_cost = (
        (uncached * p_in)
        + (cached_input * p_cr)
        + (cache_write * p_cw)
        + (output_tokens * p_out)
    ) / 1_000_000.0
    return round(base_cost * mult, 6)


def _sqlite_readonly_uri(resolved_path: Path, immutable: bool) -> str:
    # Properly percent-encode path characters (#, ?, %, spaces) for SQLite URI safety
    encoded = url_quote(str(resolved_path), safe="/:")
    if immutable:
        return f"file:{encoded}?mode=ro&immutable=1"
    return f"file:{encoded}?mode=ro"


def _find_logs_sqlite(codex_home: Path) -> Path | None:
    """Discover highest-version Codex logs_<N>.sqlite (e.g. logs_2.sqlite, logs_3.sqlite, logs_1.sqlite)."""
    best: tuple[int, float, Path] | None = None
    try:
        if codex_home.is_dir():
            for entry in os.scandir(codex_home):
                m = _RE_LOGS_DB_NAME.match(entry.name)
                if not m:
                    continue
                p = Path(entry.path)
                if not p.is_file():
                    continue
                ver = int(m.group(1))
                try:
                    mtime = p.stat().st_mtime
                except OSError:
                    mtime = 0.0
                cand = (ver, mtime, p)
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand
    except OSError:
        pass
    if best is not None:
        return best[2]
    fallback = codex_home / "logs_2.sqlite"
    return fallback if fallback.is_file() else None


def _sqlite_sidecar_state(resolved_db: Path) -> tuple[bool, bool, bool]:
    base = str(resolved_db)
    flags: list[bool] = []
    for suffix in ("-wal", "-shm", "-journal"):
        p = Path(base + suffix)
        try:
            flags.append(p.exists())
        except OSError:
            flags.append(True)
    return flags[0], flags[1], flags[2]


def _sqlite_sidecars_exist(resolved_db: Path) -> bool:
    has_wal, has_shm, has_journal = _sqlite_sidecar_state(resolved_db)
    return has_wal or has_shm or has_journal


def _sqlite_can_open_wal_ro(resolved_db: Path) -> bool:
    """Return True ONLY when opening mode=ro without immutable=1 cannot create any new sidecar files.

    When -wal exists WITHOUT -shm (e.g. after an unclean shutdown or copied directory), SQLite's
    normal mode=ro on a writable directory would create a -shm file; refuse it to guarantee zero writes.
    """
    has_wal, has_shm, has_journal = _sqlite_sidecar_state(resolved_db)
    return (has_wal and has_shm) or has_journal


def _stat_tuple(path: Path) -> tuple[int, int, int, int]:
    st = path.stat()
    return (
        int(getattr(st, "st_dev", 0)),
        int(getattr(st, "st_ino", 0)),
        int(getattr(st, "st_size", 0)),
        int(getattr(st, "st_mtime_ns", 0)),
    )


class SqliteTimingStore:
    """WAL-safe incremental reader for ~/.codex/logs_<N>.sqlite.

    Never writes to ~/.codex/. Holds read snapshots for milliseconds only, immediately
    closing the SQLite connection after fetching bounded rows BEFORE ingestion or disk writes.
    """

    def __init__(self, *, cache_suffix: str = "") -> None:
        sfx = f"-{cache_suffix}" if cache_suffix else ""
        self._cache_path = _cache_dir() / f"sqlite-timing-cache-v{CACHE_VERSION}{sfx}.json"
        self._loaded = False
        self._cache_dirty = False
        self._last_save_mono = 0.0
        self._span_gen = 0
        self._state: dict[str, Any] = self._empty_state()
        self._item_index: dict[str, int] = {}
        self._resp_index: dict[str, int] = {}
        self._thread_index: dict[str, list[int]] = defaultdict(list)
        self._thread_ref_ts: dict[str, list[int]] = defaultdict(list)
        self._thread_sorted: dict[str, bool] = {}

    @staticmethod
    def _empty_state() -> dict[str, Any]:
        return {
            "version": CACHE_VERSION,
            "ingest_rev": SQLITE_TIMING_INGEST_REV,
            "db_id": "",
            "db_dev": 0,
            "db_inode": 0,
            "last_id": 0,
            "spans": [],
            "active_by_thread": {},  # tid -> list[open span dicts]
            "pending_meta_by_thread": {},
            "last_scan_ts": 0.0,
            "wal_mode_used": "disabled",
            "last_error": "",
        }

    @staticmethod
    def _span_resp_rank(sp: dict[str, Any], rid: str) -> int:
        """Quality rank for _resp_index binding: 2=started+prefix-ok, 1=unstarted+prefix-ok, 0=prefix-mismatch."""
        rp = _openai_id_prefix(rid)
        sp_ips = {p for x in (sp.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
        if rp and sp_ips and rp not in sp_ips:
            return 0
        return 2 if sp.get("first_item_ms") is not None else 1

    def _rebuild_indices(self) -> None:
        self._item_index.clear()
        self._resp_index.clear()
        self._thread_index.clear()
        self._thread_ref_ts.clear()
        self._thread_sorted.clear()
        clean_spans: list[dict[str, Any]] = []
        for sp in self._state.get("spans") or []:
            if not isinstance(sp, dict):
                continue
            idx = len(clean_spans)
            clean_spans.append(sp)
            iids = sp.get("item_ids")
            if isinstance(iids, list):
                for iid in iids:
                    if isinstance(iid, str) and iid:
                        self._item_index[iid] = idx
            rid = sp.get("resp_id")
            if isinstance(rid, str) and rid:
                prev_idx = self._resp_index.get(rid)
                if prev_idx is None or self._span_resp_rank(sp, rid) >= self._span_resp_rank(clean_spans[prev_idx], rid):
                    self._resp_index[rid] = idx
            tid = sp.get("thread_id")
            if isinstance(tid, str) and tid:
                ref_v = sp.get("done_ms") or sp.get("last_item_done_ms") or sp.get("first_item_ms")
                ref_i = _safe_int(ref_v, 0) if ref_v is not None else -1
                ts_arr = self._thread_ref_ts[tid]
                if ts_arr and ref_i < ts_arr[-1]:
                    self._thread_sorted[tid] = False
                elif tid not in self._thread_sorted:
                    self._thread_sorted[tid] = True
                self._thread_index[tid].append(idx)
                ts_arr.append(ref_i)
        self._state["spans"] = clean_spans

    def _load_cache(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        _cleanup_stale_tmp_files(self._cache_path.parent)
        try:
            if self._cache_path.is_file():
                raw = json.loads(self._cache_path.read_text(encoding="utf-8"))
                if (
                    isinstance(raw, dict)
                    and raw.get("version") == CACHE_VERSION
                    and _safe_int(raw.get("ingest_rev"), 1) == SQLITE_TIMING_INGEST_REV
                    and isinstance(raw.get("spans"), list)
                ):
                    base = self._empty_state()
                    base["db_id"] = _clean_str(raw.get("db_id") or "", 64)
                    base["db_dev"] = _safe_int(raw.get("db_dev"), 0)
                    base["db_inode"] = _safe_int(raw.get("db_inode"), 0)
                    base["last_id"] = max(0, _safe_int(raw.get("last_id"), 0))
                    base["spans"] = [s for s in raw["spans"] if isinstance(s, dict)]
                    raw_act = raw.get("active_by_thread")
                    if isinstance(raw_act, dict):
                        norm_act: dict[str, list[dict[str, Any]]] = {}
                        for tid, val in raw_act.items():
                            if not isinstance(tid, str) or not tid:
                                continue
                            raw_items = [val] if isinstance(val, dict) else (val if isinstance(val, list) else [])
                            kept_list: list[dict[str, Any]] = []
                            for x in raw_items:
                                norm_sp = self._normalize_active_span(tid, x)
                                if norm_sp is not None:
                                    kept_list.append(norm_sp)
                            if kept_list:
                                norm_act[tid] = kept_list[-4:]
                        base["active_by_thread"] = norm_act
                    raw_pm = raw.get("pending_meta_by_thread")
                    if isinstance(raw_pm, dict):
                        base["pending_meta_by_thread"] = {
                            k: v for k, v in raw_pm.items() if isinstance(k, str) and isinstance(v, dict)
                        }
                    base["last_scan_ts"] = _safe_float(raw.get("last_scan_ts"), 0.0)
                    base["wal_mode_used"] = _clean_str(raw.get("wal_mode_used") or "disabled", 32)
                    base["last_error"] = _clean_str(raw.get("last_error") or "", 140)
                    self._state = base
                    self._rebuild_indices()
        except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError, AttributeError):
            self._state = self._empty_state()
            self._rebuild_indices()

    @staticmethod
    def _normalize_active_span(tid: str, raw: Any) -> dict[str, Any] | None:
        if not isinstance(raw, dict):
            return None
        send_ms = _safe_finite_int(raw.get("send_ms"))
        if send_ms is None or send_ms <= 0:
            return None
        raw_iids = raw.get("item_ids")
        item_ids = [_clean_str(x, 96).strip() for x in raw_iids if isinstance(x, str) and x.strip()][:32] if isinstance(raw_iids, list) else []
        raw_rr = raw.get("reasoning_ranges")
        rr: dict[str, list[int]] = {}
        if isinstance(raw_rr, dict):
            for rk, rv in raw_rr.items():
                if isinstance(rk, str) and isinstance(rv, list) and len(rv) == 2:
                    s_v = _safe_finite_int(rv[0])
                    e_v = _safe_finite_int(rv[1])
                    if s_v is not None and e_v is not None:
                        rr[rk] = [s_v, e_v]
        return {
            "thread_id": _clean_str(raw.get("thread_id") or tid, 64).strip() or tid,
            "send_ms": send_ms,
            "first_item_ms": _safe_finite_int(raw.get("first_item_ms")),
            "first_item_type": _clean_str(raw.get("first_item_type") or "", 32),
            "first_msg_ms": _safe_finite_int(raw.get("first_msg_ms")),
            "reasoning_ranges": rr,
            "reasoning_ms": max(0, _safe_int(raw.get("reasoning_ms"), 0)),
            "last_item_done_ms": _safe_finite_int(raw.get("last_item_done_ms")),
            "exec_ms": _safe_finite_int(raw.get("exec_ms")),
            "done_ms": _safe_finite_int(raw.get("done_ms")),
            "resp_id": _clean_str(raw.get("resp_id") or "", 96),
            "item_ids": item_ids,
            "service_tier": _sanitize_tier(raw.get("service_tier", "")),
            "effort": _sanitize_effort(raw.get("effort", "")),
        }

    def _save_cache(self, *, force: bool = False) -> None:
        self._cache_dirty = True
        now_m = time.monotonic()
        if not force and self._last_save_mono > 0.0 and (now_m - self._last_save_mono) < 15.0 and self._cache_path.is_file():
            return
        try:
            _atomic_write_json(self._cache_path, self._state, pre_sanitized=True)
            self._cache_dirty = False
            self._last_save_mono = now_m
        except (OSError, ValueError, TypeError):
            pass

    def flush_cache(self) -> None:
        if self._cache_dirty:
            self._save_cache(force=True)

    def _prune_spans(self, now_ms: int) -> None:
        cutoff_ms = now_ms - SQLITE_SPAN_RETENTION_SEC * 1000
        spans = self._state["spans"]
        if len(spans) > SQLITE_MAX_SPANS or (spans and _safe_int(spans[0].get("send_ms"), 0) < cutoff_ms):
            kept = [s for s in spans if _safe_int(s.get("send_ms"), 0) >= cutoff_ms]
            if len(kept) > SQLITE_MAX_SPANS:
                kept = kept[-SQLITE_MAX_SPANS:]
            self._state["spans"] = kept
            self._rebuild_indices()
        # Prune stale open spans (> 30 min old)
        active = self._state["active_by_thread"]
        for tid in list(active.keys()):
            lst = active.get(tid)
            if not isinstance(lst, list):
                active.pop(tid, None)
                continue
            still_open: list[dict[str, Any]] = []
            for sp in lst:
                if not isinstance(sp, dict):
                    continue
                if now_ms - _safe_int(sp.get("send_ms"), 0) > 1_800_000:
                    if sp.get("first_item_ms") is not None or sp.get("resp_id"):
                        self._commit_span(sp)
                else:
                    still_open.append(sp)
            if still_open:
                active[tid] = still_open
            else:
                active.pop(tid, None)
        # Prune stale pending metadata (> 60s old) so aborted threads never leak memory
        pending_meta = self._state["pending_meta_by_thread"]
        stale_pm = [
            tid for tid, meta in list(pending_meta.items())
            if not isinstance(meta, dict) or (now_ms - _safe_int(meta.get("ts_ms"), 0) > 60_000)
        ]
        for tid in stale_pm:
            pending_meta.pop(tid, None)

    def _compute_reasoning_ms(self, sp: dict[str, Any]) -> int:
        total = max(0, _safe_int(sp.get("reasoning_ms"), 0))
        ranges = sp.get("reasoning_ranges")
        if isinstance(ranges, dict):
            r_sum = 0
            for pair in ranges.values():
                if isinstance(pair, list) and len(pair) == 2:
                    s0 = _safe_int(pair[0], 0)
                    s1 = _safe_int(pair[1], 0)
                    if s1 >= s0 > 0:
                        r_sum += (s1 - s0)
            if r_sum > total:
                total = r_sum
        return total

    def _commit_span(self, sp: dict[str, Any]) -> None:
        # Store only compact numeric timing metadata (zero text/content)
        reasoning_ms = self._compute_reasoning_ms(sp)
        rec = {
            "thread_id": _clean_str(sp.get("thread_id", ""), 64),
            "send_ms": _safe_finite_int(sp.get("send_ms")),
            "first_item_ms": _safe_finite_int(sp.get("first_item_ms")),
            "first_item_type": _clean_str(sp.get("first_item_type", ""), 32),
            "first_msg_ms": _safe_finite_int(sp.get("first_msg_ms")),
            "reasoning_ms": reasoning_ms,
            "last_item_done_ms": _safe_finite_int(sp.get("last_item_done_ms")),
            "exec_ms": _safe_finite_int(sp.get("exec_ms")),
            "done_ms": _safe_finite_int(sp.get("done_ms") or sp.get("exec_ms") or sp.get("last_item_done_ms")),
            "resp_id": _clean_str(sp.get("resp_id", ""), 96),
            "item_ids": [x for x in list(dict.fromkeys(sp.get("item_ids", []))) if isinstance(x, str) and x][:32],
            "service_tier": _sanitize_tier(sp.get("service_tier", "")),
            "effort": _sanitize_effort(sp.get("effort", "")),
        }
        idx = len(self._state["spans"])
        self._state["spans"].append(rec)
        for iid in rec["item_ids"]:
            self._item_index[iid] = idx
        if rec["resp_id"]:
            rid = rec["resp_id"]
            prev_idx = self._resp_index.get(rid)
            spans_arr = self._state["spans"]
            if (
                prev_idx is None
                or not (0 <= prev_idx < len(spans_arr))
                or self._span_resp_rank(rec, rid) >= self._span_resp_rank(spans_arr[prev_idx], rid)
            ):
                self._resp_index[rid] = idx
        if rec["thread_id"]:
            tid = rec["thread_id"]
            ref_v = rec.get("done_ms") or rec.get("last_item_done_ms") or rec.get("first_item_ms")
            ref_i = ref_v if type(ref_v) is int else (_safe_int(ref_v, 0) if ref_v is not None else -1)
            ts_arr = self._thread_ref_ts[tid]
            if ts_arr and ref_i < ts_arr[-1]:
                self._thread_sorted[tid] = False
            elif tid not in self._thread_sorted:
                self._thread_sorted[tid] = True
            self._thread_index[tid].append(idx)
            ts_arr.append(ref_i)

    def _fetch_batch_once(
        self,
        resolved_db: Path,
        *,
        use_immutable: bool,
        last_id: int,
        cold_cutoff_sec: int,
        allow_existing_sidecars: bool = False,
    ) -> tuple[int, int, list[tuple[Any, ...]], bool]:
        """Execute one short read-only transaction and close SQLite immediately before returning.

        Returns (max_id, window_end_id, rows, trust_snapshot).
        """
        pre_stat = _stat_tuple(resolved_db)
        uri = _sqlite_readonly_uri(resolved_db, immutable=use_immutable)
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=0.6)
            conn.execute("PRAGMA query_only = ON")
            if not use_immutable:
                conn.execute("PRAGMA busy_timeout = 500")
            conn.execute("BEGIN DEFERRED")

            max_row = conn.execute("SELECT MAX(id) FROM logs").fetchone()
            max_id = _safe_int(max_row[0], 0) if (max_row and max_row[0] is not None) else 0
            eff_last_id = last_id
            if max_id < eff_last_id:
                eff_last_id = 0

            # Cold-start optimization: jump directly to retention window via idx_logs_ts!
            if eff_last_id == 0 and max_id > 0:
                try:
                    min_row = conn.execute(
                        "SELECT MIN(id) FROM logs WHERE ts >= ?",
                        (cold_cutoff_sec,),
                    ).fetchone()
                    if min_row and min_row[0] is not None:
                        eff_last_id = max(0, _safe_int(min_row[0], 1) - 1)
                    else:
                        # All rows are older than retention cutoff -> jump to max_id
                        eff_last_id = max_id
                except sqlite3.Error:
                    pass

            rows: list[tuple[Any, ...]] = []
            window_end = eff_last_id
            if max_id > eff_last_id:
                window_end = min(max_id, eff_last_id + SQLITE_ID_SCAN_WINDOW)
                rows = conn.execute(
                    "SELECT id, ts, ts_nanos, thread_id, target, feedback_log_body "
                    "FROM logs "
                    "WHERE id > ? AND id <= ? AND target IN ('feedback_tags', 'codex_core::stream_events_utils') "
                    "ORDER BY id ASC LIMIT ?",
                    (eff_last_id, window_end, SQLITE_MAX_ROWS_PER_SCAN),
                ).fetchall()
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass

        # Post-read TOCTOU verification for immutable=1: if DB changed (or unexpected sidecars appeared), discard!
        trust_snapshot = True
        if use_immutable:
            try:
                post_stat = _stat_tuple(resolved_db)
                if post_stat != pre_stat or (not allow_existing_sidecars and _sqlite_sidecars_exist(resolved_db)):
                    trust_snapshot = False
            except OSError:
                trust_snapshot = False
        return max_id, window_end, rows, trust_snapshot

    def sync_incremental(self, codex_home: Path) -> dict[str, Any]:
        self._load_cache()
        raw_db = _find_logs_sqlite(codex_home)
        if raw_db is None or not raw_db.is_file():
            self._state["wal_mode_used"] = "missing"
            self._state["last_error"] = ""
            return self.status_summary()

        try:
            resolved_db = raw_db.resolve()
            st_dev, st_ino, _st_size, _st_mtime = _stat_tuple(resolved_db)
        except OSError as exc:
            self._state["last_error"] = _safe_error_text(exc)
            return self.status_summary()

        db_id = hashlib.sha256(str(resolved_db).encode("utf-8", "replace")).hexdigest()[:16]
        state_dirty = False

        prev_id = str(self._state.get("db_id") or "")
        prev_dev = _safe_int(self._state.get("db_dev"), 0)
        prev_ino = _safe_int(self._state.get("db_inode"), 0)
        if (prev_id and prev_id != db_id) or (prev_ino and st_ino and (prev_ino != st_ino or (prev_dev and st_dev and prev_dev != st_dev))):
            self._state = self._empty_state()
            self._rebuild_indices()
            self._span_gen += 1
            state_dirty = True
        if self._state.get("db_id") != db_id or self._state.get("db_dev") != st_dev or self._state.get("db_inode") != st_ino:
            self._state["db_id"] = db_id
            self._state["db_dev"] = st_dev
            self._state["db_inode"] = st_ino
            state_dirty = True

        t_budget_start = time.monotonic()
        cold_cutoff_sec = int(time.time()) - SQLITE_SPAN_RETENTION_SEC
        used_mode = self._state.get("wal_mode_used") or "immutable_ro"
        ingested_any = False
        batches_ok = 0

        try:
            for _batch in range(8):
                has_wal, has_shm, has_journal = _sqlite_sidecar_state(resolved_db)
                wal_without_shm = has_wal and not has_shm and not has_journal
                can_wal_ro = (has_wal and has_shm) or has_journal
                use_immutable = not can_wal_ro
                allow_sidecars_imm = wal_without_shm or (has_shm and not has_wal and not has_journal)
                cur_last_id = _safe_int(self._state.get("last_id"), 0)
                try:
                    max_id, window_end, rows, trust = self._fetch_batch_once(
                        resolved_db,
                        use_immutable=use_immutable,
                        last_id=cur_last_id,
                        cold_cutoff_sec=cold_cutoff_sec,
                        allow_existing_sidecars=allow_sidecars_imm,
                    )
                    if use_immutable and not trust:
                        # Re-check sidecars before ever opening without immutable=1 so SQLite never creates -shm in ~/.codex/
                        if _sqlite_can_open_wal_ro(resolved_db):
                            use_immutable = False
                            max_id, window_end, rows, _ = self._fetch_batch_once(
                                resolved_db,
                                use_immutable=False,
                                last_id=cur_last_id,
                                cold_cutoff_sec=cold_cutoff_sec,
                            )
                        else:
                            max_id, window_end, rows, trust2 = self._fetch_batch_once(
                                resolved_db,
                                use_immutable=True,
                                last_id=cur_last_id,
                                cold_cutoff_sec=cold_cutoff_sec,
                                allow_existing_sidecars=allow_sidecars_imm,
                            )
                            if not trust2:
                                if _sqlite_can_open_wal_ro(resolved_db):
                                    use_immutable = False
                                    max_id, window_end, rows, _ = self._fetch_batch_once(
                                        resolved_db,
                                        use_immutable=False,
                                        last_id=cur_last_id,
                                        cold_cutoff_sec=cold_cutoff_sec,
                                    )
                                else:
                                    break
                except sqlite3.DatabaseError as db_exc:
                    if use_immutable and _sqlite_can_open_wal_ro(resolved_db):
                        # Only fall back to standard mode=ro when both -wal and -shm (or -journal) exist (zero-write guarantee)
                        use_immutable = False
                        max_id, window_end, rows, _ = self._fetch_batch_once(
                            resolved_db,
                            use_immutable=False,
                            last_id=cur_last_id,
                            cold_cutoff_sec=cold_cutoff_sec,
                        )
                    elif not use_immutable and any(tok in str(db_exc).lower() for tok in ("readonly", "unable to open")):
                        # Cross-user read-only directory where -shm cannot be mmap-written: safe immutable snapshot fallback
                        use_immutable = True
                        max_id, window_end, rows, trust_fb = self._fetch_batch_once(
                            resolved_db,
                            use_immutable=True,
                            last_id=cur_last_id,
                            cold_cutoff_sec=cold_cutoff_sec,
                            allow_existing_sidecars=True,
                        )
                        if not trust_fb:
                            break
                    else:
                        raise

                batches_ok += 1
                used_mode = "immutable_ro" if use_immutable else "wal_ro_short"

                if max_id < cur_last_id:
                    # In cross-user immutable fallback while live WAL sidecars exist, main DB max_id may lag
                    # behind previously-seen WAL rows; do not discard valid cached spans.
                    if use_immutable and _sqlite_sidecars_exist(resolved_db):
                        break
                    self._state = self._empty_state()
                    self._state["db_id"] = db_id
                    self._state["db_dev"] = st_dev
                    self._state["db_inode"] = st_ino
                    self._rebuild_indices()
                    self._span_gen += 1
                    cur_last_id = 0
                    state_dirty = True

                if rows:
                    if self._ingest_rows(rows):
                        self._span_gen += 1
                    ingested_any = True
                    # If query hit SQLITE_MAX_ROWS_PER_SCAN, advance to last fetched row; else entire window was scanned!
                    new_last_id = _safe_int(rows[-1][0], window_end) if len(rows) >= SQLITE_MAX_ROWS_PER_SCAN else window_end
                else:
                    new_last_id = window_end

                if new_last_id > cur_last_id:
                    self._state["last_id"] = new_last_id
                    state_dirty = True

                if new_last_id >= max_id or (time.monotonic() - t_budget_start) >= SQLITE_SCAN_BUDGET_SEC:
                    break

            if batches_ok > 0:
                self._state["wal_mode_used"] = used_mode
                self._state["last_scan_ts"] = round(time.time(), 3)
                self._state["last_error"] = ""
            else:
                self._state["last_error"] = "sqlite: concurrent modification during immutable read"
            if ingested_any or state_dirty:
                self._prune_spans(int(time.time() * 1000))
                self._save_cache()
        except (sqlite3.Error, OSError) as exc:
            self._state["last_error"] = _safe_error_text(exc, prefix="sqlite: ")
            if state_dirty:
                self._save_cache()
        return self.status_summary()

    def _ingest_rows(self, rows: list[tuple[Any, ...]]) -> bool:
        active: dict[str, list[dict[str, Any]]] = self._state["active_by_thread"]
        pending_meta: dict[str, dict[str, Any]] = self._state["pending_meta_by_thread"]
        mutated = False

        for row in rows:
            if not isinstance(row, (tuple, list)) or len(row) < 6:
                continue
            _rid, ts_sec, ts_nanos, col_tid, target, body = row[:6]
            if not isinstance(body, str) or not body:
                continue
            ts_sec_i = _safe_finite_int(ts_sec)
            if ts_sec_i is None or ts_sec_i <= 0:
                continue
            ts_nanos_i = _safe_int(ts_nanos, 0)
            ts_ms = ts_sec_i * 1000 + max(0, ts_nanos_i) // 1_000_000
            tid = _clean_str(col_tid or "", 64).strip()
            if not tid:
                m_tid = _RE_THREAD_IN_BODY.search(body)
                if m_tid:
                    tid = m_tid.group(1)

            if target == "feedback_tags":
                if 'endpoint="/responses"' in body:
                    if not tid:
                        continue
                    lst = active.setdefault(tid, [])
                    # Commit older open spans in this thread that already started streaming or exceeded 30s
                    kept_open: list[dict[str, Any]] = []
                    for prev in lst:
                        if prev.get("first_item_ms") is not None or prev.get("resp_id"):
                            self._commit_span(prev)
                        elif 0 <= ts_ms - _safe_int(prev.get("send_ms"), 0) <= 30_000:
                            kept_open.append(prev)
                    # Keep pending_meta across rapid HTTP retries (<=15s) until stream starts or commits
                    meta = pending_meta.get(tid) or {}
                    if not isinstance(meta, dict) or ts_ms - _safe_int(meta.get("ts_ms"), 0) > 15_000:
                        pending_meta.pop(tid, None)
                        meta = {}
                    kept_open.append(
                        {
                            "thread_id": tid,
                            "send_ms": ts_ms,
                            "first_item_ms": None,
                            "first_item_type": "",
                            "first_msg_ms": None,
                            "reasoning_ranges": {},
                            "reasoning_ms": 0,
                            "last_item_done_ms": None,
                            "exec_ms": None,
                            "done_ms": None,
                            "resp_id": "",
                            "item_ids": [],
                            "service_tier": _sanitize_tier(meta.get("service_tier", "")),
                            "effort": _sanitize_effort(meta.get("effort", "")),
                        }
                    )
                    active[tid] = kept_open[-4:]
                    mutated = True
                    continue

                if 'last_model_response_id="' in body:
                    m_resp = _RE_LAST_RESP_ID.search(body)
                    if m_resp:
                        resp_id = _clean_str(m_resp.group(1), 96)
                        sp = None
                        if tid and tid in active and active[tid]:
                            # Prefer a span whose item_ids share resp_id's OpenAI prefix, else the oldest started span
                            vlist = active[tid]
                            rp = _openai_id_prefix(resp_id)
                            match_idx = None
                            if rp:
                                for c_idx, cand in enumerate(vlist):
                                    c_ips = {p for x in (cand.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                                    if rp in c_ips:
                                        match_idx = c_idx
                                        break
                            if match_idx is None:
                                for c_idx, cand in enumerate(vlist):
                                    if cand.get("first_item_ms") is not None or cand.get("exec_ms") is not None:
                                        c_ips = {p for x in (cand.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                                        if rp and c_ips and rp not in c_ips:
                                            continue
                                        match_idx = c_idx
                                        break
                            if match_idx is not None:
                                sp = vlist[match_idx]
                                rem = vlist[match_idx + 1 :]
                            else:
                                # Only bind fallback to last unstarted span if resp_id is not a duplicate/late
                                # re-emission for an already-committed span and does not contradict resp_id prefix.
                                tail_ips = {p for x in (vlist[-1].get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                                if resp_id not in self._resp_index and not (rp and tail_ips and rp not in tail_ips):
                                    sp = vlist[-1]
                                    rem = []
                                else:
                                    sp = None
                                    rem = vlist
                            if rem:
                                active[tid] = rem
                            else:
                                active.pop(tid, None)
                        elif not tid:
                            # Bind only to a STARTED active span (first_item_ms or exec_ms present) within <=15s,
                            # never hijacking an unstarted span waiting for TTFT or contradicting OpenAI prefixes!
                            rp = _openai_id_prefix(resp_id)
                            cands = []
                            prefix_cands = []
                            for k, vlist in active.items():
                                if not vlist:
                                    continue
                                m_idx = None
                                matched_prefix = False
                                if rp:
                                    for c_idx, cand in enumerate(vlist):
                                        c_ips = {p for x in (cand.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                                        if rp in c_ips:
                                            m_idx = c_idx
                                            matched_prefix = True
                                            break
                                if m_idx is None:
                                    for c_idx, cand in enumerate(vlist):
                                        if cand.get("first_item_ms") is not None or cand.get("exec_ms") is not None:
                                            m_idx = c_idx
                                            break
                                if m_idx is None:
                                    continue
                                v = vlist[m_idx]
                                v_ips = {p for x in (v.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                                if rp and v_ips and rp not in v_ips:
                                    continue
                                ref_t = _safe_int(v.get("last_item_done_ms") or v.get("send_ms"), 0)
                                if 0 <= ts_ms - ref_t <= 15_000:
                                    entry = (k, m_idx, v)
                                    cands.append(entry)
                                    if matched_prefix:
                                        prefix_cands.append(entry)
                            chosen = prefix_cands if len(prefix_cands) == 1 else (cands if len(cands) == 1 else [])
                            if len(chosen) == 1:
                                k, m_idx, sp = chosen[0]
                                rem = active[k][m_idx + 1 :] if m_idx is not None else []
                                if rem:
                                    active[k] = rem
                                else:
                                    active.pop(k, None)
                        if sp is not None:
                            sp["resp_id"] = resp_id
                            sp["done_ms"] = ts_ms
                            sp_tid_c = sp.get("thread_id") or ""
                            if sp_tid_c:
                                pending_meta.pop(sp_tid_c, None)
                            self._commit_span(sp)
                            mutated = True
                    continue

                if tid and ('model="' in body or "service_tier" in body or "effort=Some(" in body):
                    m_tier = _RE_LOG_TIER.search(body)
                    m_eff = _RE_LOG_EFFORT.search(body)
                    m_mod = _RE_LOG_MODEL.search(body)
                    if m_tier or m_eff or m_mod:
                        tier_val = _sanitize_tier((m_tier.group(1) or m_tier.group(2)) if m_tier else "")
                        eff_val = _sanitize_effort(m_eff.group(1) if m_eff else "")
                        mod_val = _clean_str(m_mod.group(1), 96) if m_mod else ""
                        prev_m = pending_meta.get(tid)
                        if isinstance(prev_m, dict) and 0 <= ts_ms - _safe_int(prev_m.get("ts_ms"), 0) <= 15_000:
                            pending_meta[tid] = {
                                "ts_ms": ts_ms,
                                "service_tier": tier_val or prev_m.get("service_tier", ""),
                                "effort": eff_val or prev_m.get("effort", ""),
                                "model": mod_val or prev_m.get("model", ""),
                            }
                        else:
                            pending_meta[tid] = {
                                "ts_ms": ts_ms,
                                "service_tier": tier_val,
                                "effort": eff_val,
                                "model": mod_val,
                            }
                    continue

            elif target == "codex_core::stream_events_utils":
                m_item = _RE_OUTPUT_ITEM.search(body)
                if m_item:
                    if not tid:
                        continue
                    vlist = active.get(tid)
                    if not vlist:
                        continue
                    itype = _clean_str(m_item.group(1), 32)
                    iid = _clean_str(m_item.group(2), 96)
                    # Prefer an open span that already owns this item_id, else latest active span in thread
                    sp = None
                    if iid:
                        for cand in vlist:
                            if iid in (cand.get("item_ids") or ()):
                                sp = cand
                                break
                    new_ip = _openai_id_prefix(iid) if iid else ""
                    if sp is None and new_ip:
                        for cand in reversed(vlist):
                            c_ips = {p for x in (cand.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                            if not c_ips or new_ip in c_ips:
                                sp = cand
                                break
                    if sp is None:
                        cand_tail = vlist[-1]
                        c_ips = {p for x in (cand_tail.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                        if new_ip and c_ips and new_ip not in c_ips:
                            # Distinct OpenAI response prefix mid-thread (disconnect/retry or unlogged next turn):
                            # commit the stale span instead of merging two distinct responses into one 300s+ span!
                            self._commit_span(cand_tail)
                            vlist.pop()
                            continue
                        sp = cand_tail
                    if ts_ms - _safe_int(sp.get("send_ms"), 0) > 600_000:
                        continue
                    prev_done_sp = _safe_finite_int(sp.get("last_item_done_ms"))
                    if prev_done_sp is not None and (ts_ms - prev_done_sp) > 180_000 and new_ip:
                        c_ips = {p for x in (sp.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                        if c_ips and new_ip not in c_ips:
                            continue
                    if sp.get("first_item_ms") is None:
                        sp["first_item_ms"] = ts_ms
                        sp["first_item_type"] = itype
                        pending_meta.pop(tid, None)
                    if itype == "message" and sp.get("first_msg_ms") is None:
                        sp["first_msg_ms"] = ts_ms
                    if itype == "reasoning" and iid:
                        ranges = sp.setdefault("reasoning_ranges", {})
                        if not isinstance(ranges, dict):
                            ranges = {}
                            sp["reasoning_ranges"] = ranges
                        cur_pair = ranges.get(iid)
                        if not isinstance(cur_pair, list) or len(cur_pair) != 2:
                            ranges[iid] = [ts_ms, ts_ms]
                        else:
                            if ts_ms < cur_pair[0]:
                                cur_pair[0] = ts_ms
                            if ts_ms > cur_pair[1]:
                                cur_pair[1] = ts_ms
                    iids_list = sp.setdefault("item_ids", [])
                    if not isinstance(iids_list, list):
                        iids_list = []
                        sp["item_ids"] = iids_list
                    if iid and iid not in iids_list and len(iids_list) < 32:
                        iids_list.append(iid)
                    sp["last_item_done_ms"] = ts_ms
                    mutated = True
                    continue

                m_exec = _RE_EXEC_THREAD.search(body)
                if m_exec:
                    etid = tid or m_exec.group(1)
                    vlist = active.get(etid)
                    if vlist:
                        sp = vlist[-1]
                        if ts_ms - _safe_int(sp.get("send_ms"), 0) <= 600_000:
                            sp["exec_ms"] = ts_ms
                            sp["last_item_done_ms"] = ts_ms
                            mutated = True
        return mutated

    def lookup_with_id(
        self,
        *,
        item_ids: list[str],
        response_id: str,
        thread_id: str,
        end_ms: int,
        consumed_spans: set[int | tuple[str, int]] | None = None,
        allow_ts_fallback: bool = True,
    ) -> tuple[dict[str, Any] | None, int | tuple[str, int] | None]:
        self._load_cache()
        if self._state.get("wal_mode_used") == "missing":
            return None, None
        spans = self._state["spans"]
        used = consumed_spans if consumed_spans is not None else set()
        rp = _openai_id_prefix(response_id) if response_id else ""

        # 1. Exact response_id match FIRST (highest authority: eliminates mid-stream retry Attempt-1 hijacking!)
        if response_id:
            idx = self._resp_index.get(response_id)
            if idx is not None and 0 <= idx < len(spans) and idx not in used:
                sp = spans[idx]
                sp_tid = sp.get("thread_id") or ""
                if not (thread_id and sp_tid and sp_tid != thread_id):
                    sp_ips = {p for x in (sp.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                    if not (rp and sp_ips and rp not in sp_ips):
                        return sp, idx

        # 2. Exact item_id match in REVERSE order (latest winning attempt first), enforcing OpenAI prefix parity
        #    and preferring spans whose resp_id matches response_id over unlabeled abandoned retry spans.
        unlabeled_fallback: tuple[dict[str, Any], int] | None = None
        for iid in reversed(item_ids):
            if rp:
                ip_i = _openai_id_prefix(iid)
                if ip_i and ip_i != rp:
                    continue
            idx = self._item_index.get(iid)
            if idx is not None and 0 <= idx < len(spans) and idx not in used:
                sp = spans[idx]
                sp_tid = sp.get("thread_id") or ""
                if thread_id and sp_tid and sp_tid != thread_id:
                    continue
                sp_rid = sp.get("resp_id") or ""
                if response_id and sp_rid and sp_rid != response_id:
                    continue
                if rp:
                    sp_ips = {p for x in (sp.get("item_ids") or ()) if (p := _openai_id_prefix(x))}
                    if sp_ips and rp not in sp_ips:
                        continue
                if response_id and not sp_rid:
                    if unlabeled_fallback is None:
                        unlabeled_fallback = (sp, idx)
                    continue
                return sp, idx

        # 3. Check active unclosed spans by item_id (live in-flight turns, newest span first + prefix parity)
        active = self._state.get("active_by_thread") or {}
        if thread_id and thread_id in active:
            vlist = active[thread_id]
            if isinstance(vlist, list):
                valid_iids = [
                    iid for iid in reversed(item_ids)
                    if not (rp and (ip_i := _openai_id_prefix(iid)) and ip_i != rp)
                ]
                for a_idx in range(len(vlist) - 1, -1, -1):
                    asp = vlist[a_idx]
                    if not isinstance(asp, dict):
                        continue
                    active_key: tuple[str, int] = (thread_id, a_idx)
                    if active_key in used:
                        continue
                    asp_rid = asp.get("resp_id") or ""
                    if response_id and asp_rid and asp_rid != response_id:
                        continue
                    asp_items = {x for x in (asp.get("item_ids") or ()) if isinstance(x, str)}
                    if any(iid in asp_items for iid in valid_iids):
                        live_sp = dict(asp)
                        if not live_sp.get("reasoning_ms") and live_sp.get("reasoning_ranges"):
                            live_sp["reasoning_ms"] = self._compute_reasoning_ms(live_sp)
                        return live_sp, active_key

        if unlabeled_fallback is not None:
            return unlabeled_fallback

        # 4. Same thread_id + nearest valid end/done timestamp within ±3.5s (O(log K) bisect when sorted)
        if allow_ts_fallback and thread_id and thread_id in self._thread_index:
            t_idxs = self._thread_index[thread_id]
            t_refs = self._thread_ref_ts[thread_id]
            n_spans = len(spans)
            rec_ips = {p for x in (response_id, *item_ids) if (p := _openai_id_prefix(x))}
            best = None
            best_idx = None
            best_diff = 3501
            if self._thread_sorted.get(thread_id) and len(t_refs) == len(t_idxs):
                lo_t = bisect.bisect_left(t_refs, end_ms - 3500)
                hi_t = bisect.bisect_right(t_refs, end_ms + 3500)
                cand_range = range(lo_t, hi_t)
            else:
                cand_range = range(len(t_idxs))
            for pos in cand_range:
                idx = t_idxs[pos]
                if idx in used or not (0 <= idx < n_spans):
                    continue
                ref_i = t_refs[pos]
                if ref_i < 0:
                    continue
                diff = abs(end_ms - ref_i)
                if diff >= best_diff:
                    continue
                sp = spans[idx]
                sp_rid = sp.get("resp_id") or ""
                # Never steal a span whose known response_id or OpenAI item/resp prefix contradicts this record
                if response_id and sp_rid and sp_rid != response_id:
                    continue
                if rec_ips:
                    sp_ips = {p for x in (sp_rid, *(sp.get("item_ids") or ())) if (p := _openai_id_prefix(x))}
                    if sp_ips and rec_ips.isdisjoint(sp_ips):
                        continue
                s_ms = sp.get("send_ms")
                if s_ms is not None and (type(s_ms) is int or isinstance(s_ms, (int, float))):
                    if s_ms > end_ms:
                        continue
                best_diff = diff
                best = sp
                best_idx = idx
            if best is not None:
                return best, best_idx
        return None, None

    def lookup(
        self,
        *,
        item_ids: list[str],
        response_id: str,
        thread_id: str,
        end_ms: int,
    ) -> dict[str, Any] | None:
        sp, _ = self.lookup_with_id(
            item_ids=item_ids,
            response_id=response_id,
            thread_id=thread_id,
            end_ms=end_ms,
        )
        return sp

    def status_summary(self) -> dict[str, Any]:
        return {
            "mode": str(self._state.get("wal_mode_used") or "disabled"),
            "spans_cached": len(self._state.get("spans") or []),
            "last_id": _safe_int(self._state.get("last_id"), 0),
            "last_scan_ts": _safe_float(self._state.get("last_scan_ts"), 0.0),
            "last_error": _clean_str(self._state.get("last_error") or "", 140),
        }


def _extract_resets_in_seconds(raw: Any) -> int:
    if not isinstance(raw, dict):
        return 0
    v = _safe_int(raw.get("resets_in_seconds"), 0)
    return v if 0 < v <= 40 * 86400 else 0


def _parse_rollout_filename_ts_ms(path: Path) -> int | None:
    m = _RE_ROLLOUT_FILENAME_TS.search(path.name)
    if m is None:
        return None
    try:
        dt = datetime(
            int(m.group(1)),
            int(m.group(2)),
            int(m.group(3)),
            int(m.group(4)),
            int(m.group(5)),
            int(m.group(6)),
        )
        ts_sec = dt.timestamp()
    except (ValueError, OSError, OverflowError):
        return None
    if not (MIN_VALID_TS_SEC <= ts_sec <= MAX_VALID_TS_SEC):
        return None
    return int(round(ts_sec * 1000.0))


class _FlattenedTsTracker:
    """Zero-overhead detector & in-memory recovery helper for rollouts whose internal JSON timestamps
    were flattened to a single timestamp far from the filename date (strictly read-only).
    """

    __slots__ = ("fn_ms", "first_ts", "cand", "total_lines", "cluster_lines", "prev_ris", "off_ms")

    def __init__(self, path: Path) -> None:
        self.fn_ms: int | None = _parse_rollout_filename_ts_ms(path)
        self.first_ts: int | None = None
        self.cand: bool = False
        self.total_lines: int = 0
        self.cluster_lines: int = 0
        self.prev_ris: int | None = None
        self.off_ms: int = 0

    def observe_line_ts(self, ts_ms: int | None) -> None:
        if ts_ms is None or ts_ms <= 0:
            return
        if self.first_ts is None:
            self.first_ts = ts_ms
            self.cand = bool(self.fn_ms is not None and abs(ts_ms - self.fn_ms) >= _FLATTENED_TS_DRIFT_MS)
        if not self.cand:
            return
        self.total_lines += 1
        if ts_ms == self.first_ts:
            self.cluster_lines += 1

    def advance_from_rate_limits(self, rl: Any) -> int:
        """Reconstruct monotonic intra-session elapsed ms from legacy resets_in_seconds countdowns."""
        if not self.cand or not isinstance(rl, dict):
            return self.off_ms
        sec = rl.get("secondary")
        pri = rl.get("primary")
        s_ris = _extract_resets_in_seconds(sec)
        p_ris = _extract_resets_in_seconds(pri)
        if s_ris > 0:
            ris = s_ris
            s_win = _safe_int(sec.get("window_minutes"), 0) if isinstance(sec, dict) else 0
            max_step = max(7 * 86400, s_win * 60 + 3600)
        elif p_ris > 0:
            ris = p_ris
            p_win = _safe_int(pri.get("window_minutes"), 0) if isinstance(pri, dict) else 0
            max_step = max(6 * 3600, p_win * 60 + 1800)
        else:
            return self.off_ms
        if self.prev_ris is not None:
            step = self.prev_ris - ris
            if 0 <= step <= max_step:
                self.off_ms += step * 1000
            elif step < -120:
                # Countdown jumped upward (window reset mid-session); advance 1s so ordering stays strict
                self.off_ms += 1000
        self.prev_ris = ris
        return self.off_ms

    @property
    def is_flattened(self) -> bool:
        return bool(
            self.cand
            and self.fn_ms is not None
            and self.first_ts is not None
            and self.total_lines >= 2
            and (self.cluster_lines / self.total_lines) >= 0.90
        )

    def in_cluster(self, ts_ms: int) -> bool:
        return bool(self.first_ts is not None and ts_ms == self.first_ts)


class _ForkReplayGuard:
    """Single-pass detector for Codex Fork / Subagent (thread_spawn) opening ancestor-replay bursts.

    When Codex forks a thread or spawns a forked subagent, older/desktop builds synchronously dump the
    entire ancestor rollout (ancestor session_meta lines + all historical response_item/token_count/
    rate_limits lines) at the top of the child file within a continuous <=500ms-per-line burst stamped
    to the fork instant. Stripping this opening replay prefix eliminates duplicate turns and stale
    ancestor rate_limits while preserving inherited model/tier context and cumulative token baselines.
    """

    __slots__ = (
        "first_ts",
        "prev_ts",
        "own_tid",
        "is_forked",
        "has_ancestor_meta",
        "burst_active",
        "burst_tc_count",
        "_first_tc_emitted",
        "burst_tur_count",
        "_first_tur_emitted",
        "_meta_seen_count",
    )

    def __init__(self) -> None:
        self.first_ts: int | None = None
        self.prev_ts: int | None = None
        self.own_tid: str = ""
        self.is_forked: bool = False
        self.has_ancestor_meta: bool = False
        self.burst_active: bool = True
        self.burst_tc_count: int = 0
        self._first_tc_emitted: bool = False
        self.burst_tur_count: int = 0
        self._first_tur_emitted: bool = False
        self._meta_seen_count: int = 0

    def observe_line_ts(self, ts_ms: int | None) -> None:
        if not self.burst_active or ts_ms is None or ts_ms <= 0:
            return
        if self.first_ts is None:
            self.first_ts = ts_ms
            self.prev_ts = ts_ms
            return
        # Ancestor replay lines stamped earlier than the child fork header prove replay; never shut off burst on dt < 0!
        if ts_ms < self.first_ts:
            return
        dt_prev = ts_ms - (self.prev_ts if self.prev_ts is not None else ts_ms)
        dt_start = ts_ms - self.first_ts
        if dt_prev > _FORK_REPLAY_LINE_GAP_MS or dt_start > _FORK_REPLAY_MAX_SPAN_MS:
            self.burst_active = False
        if self.prev_ts is None or ts_ms >= self.prev_ts:
            self.prev_ts = ts_ms

    def observe_session_meta(self, sid: str, forked_from_id: str) -> None:
        self._meta_seen_count += 1
        if self._meta_seen_count == 1:
            if sid:
                self.own_tid = sid
            if forked_from_id:
                self.is_forked = True
        elif self.burst_active:
            if sid and self.own_tid and sid != self.own_tid:
                self.has_ancestor_meta = True
            elif forked_from_id and not self.is_forked:
                self.is_forked = True

    @property
    def is_candidate(self) -> bool:
        return bool(self.burst_active and (self.is_forked or self.has_ancestor_meta))

    def check_token_count(self, ts_ms: int | None) -> tuple[bool, bool]:
        """Return (skip_current, pop_speculative_first) for a token_count/rate_limits event."""
        if not self.is_candidate or ts_ms is None or self.first_ts is None:
            return False, False
        self.burst_tc_count += 1
        if self.has_ancestor_meta:
            pop_prev = bool(self._first_tc_emitted)
            self._first_tc_emitted = False
            return True, pop_prev
        if 0 <= (ts_ms - self.first_ts) <= _FORK_REPLAY_INSTANT_TC_MS:
            pop_prev = bool(self._first_tc_emitted)
            self._first_tc_emitted = False
            return True, pop_prev
        if self.burst_tc_count >= 2:
            pop_prev = bool(self.burst_tc_count == 2 and self._first_tc_emitted)
            self._first_tc_emitted = False
            return True, pop_prev
        self._first_tc_emitted = True
        return False, False

    def check_token_usage_record(self, ts_ms: int | None) -> tuple[bool, bool]:
        """Return (skip_current, pop_speculative_first) for a token_usage_record event."""
        if not self.is_candidate or ts_ms is None or self.first_ts is None:
            return False, False
        self.burst_tur_count += 1
        if self.has_ancestor_meta:
            pop_prev = bool(self._first_tur_emitted)
            self._first_tur_emitted = False
            return True, pop_prev
        if 0 <= (ts_ms - self.first_ts) <= _FORK_REPLAY_INSTANT_TC_MS:
            pop_prev = bool(self._first_tur_emitted)
            self._first_tur_emitted = False
            return True, pop_prev
        if self.burst_tur_count >= 2:
            pop_prev = bool(self.burst_tur_count == 2 and self._first_tur_emitted)
            self._first_tur_emitted = False
            return True, pop_prev
        self._first_tur_emitted = True
        return False, False


def _extract_safe_quota_bucket(raw: Any, *, ts_ms: int | None = None) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    used = _safe_float(raw.get("used_percent"), -1.0)
    if used < 0:
        return None
    rst = max(0, _safe_int(raw.get("resets_at"), 0))
    if rst <= 0 and ts_ms is not None and ts_ms > 0:
        ris = _extract_resets_in_seconds(raw)
        if ris > 0:
            rst = _norm_reset_sec(int(round(ts_ms / 1000.0)) + ris)
    return {
        "used_percent": max(0.0, min(100.0, used)),
        "window_minutes": max(0, _safe_int(raw.get("window_minutes"), 0)),
        "resets_at": rst,
    }


def _extract_safe_credits(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not raw.get("has_credits"):
        return None
    bal = _safe_float(raw.get("balance"), -1.0)
    return {
        "has_credits": True,
        "unlimited": bool(raw.get("unlimited")),
        "balance": round(bal, 2) if bal >= 0 else None,
    }


def _default_thread_id_from_path(path: Path) -> str:
    name = path.name
    uuids = _RE_UUID_IN_STEM.findall(name)
    if uuids:
        return uuids[-1]
    for suf in (".jsonl.zst", ".jsonl"):
        if name.endswith(suf):
            name = name[: -len(suf)]
            break
    return _clean_str(name, 96)


# --- Multi-backend read-only streaming Zstandard reader (zero writes to ~/.codex/) ---
class _ZstdInBuffer(ctypes.Structure):
    _fields_ = [("src", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


class _ZstdOutBuffer(ctypes.Structure):
    _fields_ = [("dst", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


_ZSTD_BACKEND_LOCK = threading.Lock()
_ZSTD_BACKEND_INFO: dict[str, Any] | None = None


def _detect_zstd_backend() -> dict[str, Any]:
    global _ZSTD_BACKEND_INFO
    if _ZSTD_BACKEND_INFO is not None:
        return _ZSTD_BACKEND_INFO
    with _ZSTD_BACKEND_LOCK:
        if _ZSTD_BACKEND_INFO is not None:
            return _ZSTD_BACKEND_INFO
        # 1. Python 3.14+ stdlib compression.zstd
        try:
            import compression.zstd as stdlib_zstd  # type: ignore[import-not-found]
            if hasattr(stdlib_zstd, "open"):
                _ZSTD_BACKEND_INFO = {"name": "stdlib_zstd", "mod": stdlib_zstd}
                return _ZSTD_BACKEND_INFO
        except Exception:
            pass
        # 2. Installed python zstandard package
        try:
            import zstandard  # type: ignore[import-not-found]
            if hasattr(zstandard, "ZstdDecompressor"):
                _ZSTD_BACKEND_INFO = {"name": "zstandard", "mod": zstandard}
                return _ZSTD_BACKEND_INFO
        except Exception:
            pass
        # 3. In-process ctypes libzstd streaming (zero subprocess overhead, ~200-350 MB/s)
        candidates: list[str] = []
        found_name = ctypes.util.find_library("zstd")
        if found_name:
            candidates.append(found_name)
        candidates.extend([
            "/opt/homebrew/lib/libzstd.dylib",
            "/usr/local/lib/libzstd.dylib",
            "libzstd.so.1",
            "libzstd.so",
        ])
        for cand in candidates:
            try:
                lib = ctypes.CDLL(cand)
                lib.ZSTD_createDStream.restype = ctypes.c_void_p
                lib.ZSTD_freeDStream.argtypes = [ctypes.c_void_p]
                lib.ZSTD_initDStream.argtypes = [ctypes.c_void_p]
                lib.ZSTD_initDStream.restype = ctypes.c_size_t
                lib.ZSTD_decompressStream.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(_ZstdOutBuffer),
                    ctypes.POINTER(_ZstdInBuffer),
                ]
                lib.ZSTD_decompressStream.restype = ctypes.c_size_t
                lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
                lib.ZSTD_isError.restype = ctypes.c_uint
                _ZSTD_BACKEND_INFO = {"name": "libzstd", "lib": lib}
                return _ZSTD_BACKEND_INFO
            except (OSError, AttributeError):
                continue
        # 4. System zstd CLI streaming pipe
        for cli in (shutil.which("zstd"), "/opt/homebrew/bin/zstd", "/usr/local/bin/zstd", "/usr/bin/zstd"):
            if cli and Path(cli).is_file():
                _ZSTD_BACKEND_INFO = {"name": "zstd_cli", "cli": cli}
                return _ZSTD_BACKEND_INFO
        _ZSTD_BACKEND_INFO = {"name": "unavailable"}
        return _ZSTD_BACKEND_INFO


def _iter_bounded_chunks_to_lines(
    chunks_iter: Iterator[bytes],
    cancel_event: threading.Event | None = None,
    *,
    max_total_bytes: int | None = None,
) -> Iterator[bytes]:
    """Split arbitrary byte chunks on '\\n' with strict per-line and optional total-stream memory/bomb caps.

    Lines exceeding MAX_ROLLOUT_LINE_BYTES keep both their 2048B head and 1024B rolling tail
    joined by a NUL marker so header/tail fast-paths still preserve turn boundaries & timing.
    """
    carry = bytearray()
    overflowing = False
    overflow_head = b""
    overflow_tail = bytearray()
    total_seen = 0

    def _emit_overflow() -> bytes:
        return overflow_head + b"\x00" + bytes(overflow_tail)

    for data in chunks_iter:
        if cancel_event is not None and cancel_event.is_set():
            return
        if not data:
            continue
        if max_total_bytes is not None:
            total_seen += len(data)
            if total_seen > max_total_bytes:
                raise RuntimeError("decompressed rollout exceeds safety limit")
        start = 0
        dlen = len(data)
        while start < dlen:
            nl = data.find(b"\n", start)
            if nl == -1:
                rem = data[start:]
                if overflowing:
                    if len(rem) >= 1024:
                        overflow_tail[:] = rem[-1024:]
                    else:
                        overflow_tail.extend(rem)
                        if len(overflow_tail) > 1024:
                            del overflow_tail[:-1024]
                elif len(carry) + len(rem) > MAX_ROLLOUT_LINE_BYTES:
                    if len(carry) < 2048:
                        carry.extend(rem[: 2048 - len(carry)])
                    overflow_head = bytes(carry[:2048])
                    overflow_tail[:] = rem[-1024:] if len(rem) >= 1024 else (bytes(carry[-1024:]) + rem)[-1024:]
                    carry.clear()
                    overflowing = True
                else:
                    carry.extend(rem)
                break
            part = data[start:nl]
            start = nl + 1
            if overflowing:
                if part:
                    if len(part) >= 1024:
                        overflow_tail[:] = part[-1024:]
                    else:
                        overflow_tail.extend(part)
                        if len(overflow_tail) > 1024:
                            del overflow_tail[:-1024]
                if overflow_head:
                    yield _emit_overflow()
                overflow_head = b""
                overflow_tail.clear()
                overflowing = False
            elif carry:
                if len(carry) + len(part) > MAX_ROLLOUT_LINE_BYTES:
                    if len(carry) < 2048:
                        carry.extend(part[: 2048 - len(carry)])
                    overflow_head = bytes(carry[:2048])
                    overflow_tail[:] = part[-1024:] if len(part) >= 1024 else (bytes(carry[-1024:]) + part)[-1024:]
                    carry.clear()
                    yield _emit_overflow()
                    overflow_head = b""
                    overflow_tail.clear()
                else:
                    carry.extend(part)
                    yield bytes(carry)
                    carry.clear()
            elif part:
                if len(part) > MAX_ROLLOUT_LINE_BYTES:
                    yield part[:2048] + b"\x00" + part[-1024:]
                else:
                    yield part
    if overflowing and overflow_head:
        yield _emit_overflow()
    elif carry:
        yield bytes(carry)


def _iter_zst_chunks_libzstd(
    path: Path,
    lib: Any,
    cancel_event: threading.Event | None = None,
) -> Iterator[bytes]:
    dstream = lib.ZSTD_createDStream()
    if not dstream:
        raise RuntimeError("ZSTD_createDStream failed")
    out_size = 262_144
    out_buf = ctypes.create_string_buffer(out_size)
    out_addr = ctypes.addressof(out_buf)
    saw_bytes = False
    last_ret = 1
    try:
        init_ret = lib.ZSTD_initDStream(dstream)
        if lib.ZSTD_isError(init_ret):
            raise RuntimeError("ZSTD_initDStream failed")
        with path.open("rb") as fh:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    return
                chunk = fh.read(131_072)
                if not chunk:
                    break
                saw_bytes = True
                in_c = ctypes.create_string_buffer(chunk, len(chunk))
                in_b = _ZstdInBuffer(ctypes.addressof(in_c), len(chunk), 0)
                need_flush = False
                while in_b.pos < in_b.size or need_flush:
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    out_b = _ZstdOutBuffer(out_addr, out_size, 0)
                    ret = lib.ZSTD_decompressStream(dstream, ctypes.byref(out_b), ctypes.byref(in_b))
                    if lib.ZSTD_isError(ret):
                        raise RuntimeError("zstd stream decode error")
                    last_ret = int(ret)
                    if out_b.pos > 0:
                        yield out_buf.raw[: out_b.pos]
                    need_flush = (out_b.pos == out_size and last_ret > 0)
        if cancel_event is not None and cancel_event.is_set():
            return
        if not saw_bytes or last_ret != 0:
            raise RuntimeError("truncated or empty zstd frame")
    finally:
        lib.ZSTD_freeDStream(dstream)


def _iter_zst_lines(
    path: Path,
    cancel_event: threading.Event | None = None,
) -> Iterator[bytes]:
    info = _detect_zstd_backend()
    name = info["name"]
    if name == "unavailable":
        raise RuntimeError("no zstd decoder available")

    if name == "libzstd":
        yield from _iter_bounded_chunks_to_lines(
            _iter_zst_chunks_libzstd(path, info["lib"], cancel_event),
            cancel_event,
            max_total_bytes=MAX_ZST_DECOMPRESSED_BYTES,
        )
        return

    if name == "stdlib_zstd":
        def _std_chunks() -> Iterator[bytes]:
            if path.stat().st_size == 0:
                raise RuntimeError("empty zstd file")
            with info["mod"].open(path, "rb") as zfh:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    b = zfh.read(262_144)
                    if not b:
                        break
                    yield b
        yield from _iter_bounded_chunks_to_lines(
            _std_chunks(), cancel_event, max_total_bytes=MAX_ZST_DECOMPRESSED_BYTES
        )
        return

    if name == "zstandard":
        def _zpkg_chunks() -> Iterator[bytes]:
            if path.stat().st_size == 0:
                raise RuntimeError("empty zstd file")
            dctx = info["mod"].ZstdDecompressor()
            with path.open("rb") as raw_fh, dctx.stream_reader(
                raw_fh, read_size=131_072, read_across_frames=True
            ) as rdr:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    b = rdr.read(262_144)
                    if not b:
                        break
                    yield b
        yield from _iter_bounded_chunks_to_lines(
            _zpkg_chunks(), cancel_event, max_total_bytes=MAX_ZST_DECOMPRESSED_BYTES
        )
        return

    # Fallback: controlled zstd -dc pipe (strictly read-only, zero temp files, guaranteed child reap)
    def _cli_chunks() -> Iterator[bytes]:
        # Probe file readability first so EACCES/ENOENT surfaces as transient OSError, not permanent decode failure
        with path.open("rb") as probe_fh:
            if not probe_fh.read(1):
                raise RuntimeError("empty zstd file")
        proc = subprocess.Popen(
            [info["cli"], "-dc", "--", str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            assert proc.stdout is not None
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    return
                b = proc.stdout.read(262_144)
                if not b:
                    break
                yield b
            rc = proc.wait(timeout=5.0)
            if rc != 0:
                raise RuntimeError(f"zstd exited with code {rc}")
        finally:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=0.35)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except OSError:
                    pass

    yield from _iter_bounded_chunks_to_lines(
        _cli_chunks(), cancel_event, max_total_bytes=MAX_ZST_DECOMPRESSED_BYTES
    )


def _iter_plain_jsonl_lines(
    path: Path,
    cancel_event: threading.Event | None = None,
) -> Iterator[bytes]:
    def _chunks() -> Iterator[bytes]:
        with path.open("rb") as fh:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    return
                b = fh.read(262_144)
                if not b:
                    break
                yield b
    yield from _iter_bounded_chunks_to_lines(_chunks(), cancel_event)


def parse_rollout_file(
    path: Path,
    *,
    cancel_event: threading.Event | None = None,
    strip_old_item_ids: bool = False,
    raise_on_error: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Parse one Codex rollout (*.jsonl or *.jsonl.zst) strictly extracting metering & timing metadata (ZERO text).

    Returns (records, quotas_by_limit_id).
    Uses a byte-level prefilter & header-only fast-path on huge response_item/item_completed lines so
    multi-megabyte tool outputs and base64 images are discarded without JSON deserialization.
    """
    is_zst = path.name.endswith(".jsonl.zst")
    try:
        line_iter = _iter_zst_lines(path, cancel_event) if is_zst else _iter_plain_jsonl_lines(path, cancel_event)
        records, quotas = _parse_rollout_bytes_iter(line_iter, path, cancel_event=cancel_event)
    except (OSError, RuntimeError):
        if is_zst or raise_on_error:
            raise
        return [], {}
    if strip_old_item_ids and records:
        cutoff_ms = int((time.time() - (SQLITE_SPAN_RETENTION_SEC + 86400)) * 1000)
        for rec in records:
            if _safe_int(rec.get("ts_ms"), 0) < cutoff_ms:
                rec["item_ids"] = []
    return records, quotas


_DEFAULT_PARSE_ROLLOUT_FILE = parse_rollout_file


def _parse_rollout_file_incremental(
    path: Path,
    prev_tail: tuple[int, int, bytes, dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], tuple[int, int, bytes, dict[str, Any]] | None]:
    """Read-only incremental byte-offset tail parser for append-only active *.jsonl sessions.

    Verifies (st_ino, st_size >= prev_offset, 64-byte tail fingerprint) before resuming; any rotation,
    truncation, or mismatch falls back transparently to a clean byte-0 full parse.
    """
    with path.open("rb") as fh:
        st_fd = os.fstat(fh.fileno())
        resumed = False
        start_off = 0
        state_obj: dict[str, Any] | None = None
        if prev_tail is not None:
            p_ino, p_off, p_tail64, p_state = prev_tail
            if st_fd.st_ino == p_ino and st_fd.st_size >= p_off and not (isinstance(p_state, dict) and p_state.get("_tainted")):
                if p_off == 0:
                    resumed = True
                    start_off = 0
                    state_obj = p_state
                elif p_tail64:
                    fh.seek(max(0, p_off - len(p_tail64)))
                    if fh.read(len(p_tail64)) == p_tail64:
                        resumed = True
                        start_off = p_off
                        state_obj = p_state
        if not resumed:
            fh.seek(0)
            start_off = 0
            state_obj = None

        file_size = st_fd.st_size
        if resumed and file_size == start_off and state_obj is not None:
            tur_r = state_obj["tur_records"]
            tc_r = state_obj["tc_records"]
            return (list(tur_r) if tur_r else list(tc_r)), dict(state_obj["quotas_by_id"]), prev_tail

        # Read appended region (or whole file if not resumed) in 256 KB chunks; stop cleanly at last '\n' when resuming
        # so half-written lines mid-flush by Codex CLI are never partially consumed.
        read_limit = file_size - start_off
        if read_limit <= 0:
            return [], {}, None

        # Find exact newline-terminated boundary when resuming (or check if EOF ends with '\n')
        end_byte = b""
        if file_size > 0:
            fh.seek(file_size - 1)
            end_byte = fh.read(1)
        ends_with_nl = end_byte == b"\n"
        fh.seek(start_off)

        consumed_end = start_off
        tail64_buf = bytearray(prev_tail[2] if (resumed and prev_tail is not None) else b"")
        chunks_to_parse: list[bytes] = []
        if ends_with_nl or not resumed:
            # Fast streaming generator over fh from start_off..file_size while tracking last 64 bytes
            def _stream_chunks() -> Iterator[bytes]:
                nonlocal consumed_end
                rem = read_limit
                while rem > 0:
                    b = fh.read(min(262_144, rem))
                    if not b:
                        break
                    rem -= len(b)
                    consumed_end += len(b)
                    if len(b) >= 64:
                        tail64_buf[:] = b[-64:]
                    else:
                        tail64_buf.extend(b)
                        if len(tail64_buf) > 64:
                            del tail64_buf[:-64]
                    yield b

            line_iter = _iter_bounded_chunks_to_lines(_stream_chunks())
            if state_obj is None:
                state_obj = {}
            state_obj["_tainted"] = True
            recs, quotas = _parse_rollout_bytes_iter(line_iter, path, resume_state=state_obj)
            state_obj.pop("_tainted", None)
            new_tail = (
                (st_fd.st_ino, consumed_end, bytes(tail64_buf), state_obj)
                if (ends_with_nl and consumed_end == file_size and consumed_end > 0 and tail64_buf.endswith(b"\n"))
                else None
            )
            return list(recs), dict(quotas), new_tail
        else:
            # Resumed file has a trailing incomplete line without '\n': locate the last complete '\n'
            # via bounded backward 64KB block scan and stream [start_off, last_nl_off + 1) in O(1) RAM.
            last_nl_off = -1
            scan_hi = start_off + read_limit
            while scan_hi > start_off:
                scan_lo = max(start_off, scan_hi - 65_536)
                fh.seek(scan_lo)
                blk = fh.read(scan_hi - scan_lo)
                if not blk:
                    break
                pos = blk.rfind(b"\n")
                if pos >= 0:
                    last_nl_off = scan_lo + pos
                    break
                scan_hi = scan_lo
            if last_nl_off < start_off:
                assert state_obj is not None
                tur_r = state_obj["tur_records"]
                tc_r = state_obj["tc_records"]
                return (list(tur_r) if tur_r else list(tc_r)), dict(state_obj["quotas_by_id"]), prev_tail
            complete_len = (last_nl_off + 1) - start_off
            fh.seek(start_off)
            consumed_end = start_off

            def _stream_complete_chunks() -> Iterator[bytes]:
                nonlocal consumed_end
                rem = complete_len
                while rem > 0:
                    b = fh.read(min(262_144, rem))
                    if not b:
                        break
                    rem -= len(b)
                    consumed_end += len(b)
                    if len(b) >= 64:
                        tail64_buf[:] = b[-64:]
                    else:
                        tail64_buf.extend(b)
                        if len(tail64_buf) > 64:
                            del tail64_buf[:-64]
                    yield b

            line_iter = _iter_bounded_chunks_to_lines(_stream_complete_chunks())
            assert state_obj is not None
            state_obj["_tainted"] = True
            recs, quotas = _parse_rollout_bytes_iter(line_iter, path, resume_state=state_obj)
            state_obj.pop("_tainted", None)
            new_tail = (
                (st_fd.st_ino, consumed_end, bytes(tail64_buf), state_obj)
                if (consumed_end == start_off + complete_len and consumed_end > 0 and tail64_buf.endswith(b"\n"))
                else None
            )
            return list(recs), dict(quotas), new_tail


def _extract_json_tail_depths(buf: bytes) -> tuple[bytes, bytes, bool]:
    """Reverse JSON-structural scan of a line tail.

    Returns (payload_d2_bytes, item_d3_bytes, reached_nested_d3):
    - payload_d2_bytes: strictly top-level scalar fields inside "payload" (depth 2), skipping all nested {}/[].
    - item_d3_bytes: strictly top-level scalar fields at the tail of the unclosed depth-3 object (e.g. "item").
    - reached_nested_d3: True if the scan entered an unclosed depth >= 3 object (i.e. saw "item"'s closing brace).
    """
    d2_rev: list[int] = []
    d3_rev: list[int] = []
    str_rev: list[int] = []
    in_str = False
    depth = 0
    i = len(buf) - 1
    while i >= 0:
        b = buf[i]
        if b == 34:  # '"'
            # Count consecutive preceding backslashes: even => real quote boundary, odd => escaped \"
            bs = 0
            k = i - 1
            while k >= 0 and buf[k] == 92:  # '\\'
                bs += 1
                k -= 1
            if (bs & 1) == 0:
                if not in_str:
                    in_str = True
                    str_rev.clear()
                    str_rev.append(b)
                else:
                    in_str = False
                    str_rev.append(b)
                    if depth == 2:
                        d2_rev.extend(str_rev)
                    elif depth == 3:
                        d3_rev.extend(str_rev)
                    str_rev.clear()
                i -= 1
                continue
        if in_str:
            if depth == 2 or depth == 3:
                str_rev.append(b)
            i -= 1
            continue
        if b == 125 or b == 93:  # '}' or ']'
            depth += 1
            if depth == 3 and b == 125:
                d3_rev.clear()
        elif b == 123 or b == 91:  # '{' or '['
            if depth == 3:
                # A sibling object/array closed within the tail (e.g. trailing "meta":{...}); discard its d3 bytes
                d3_rev.clear()
            depth -= 1
            if depth < 0:
                break
        else:
            if depth == 2:
                d2_rev.append(b)
            elif depth == 3:
                d3_rev.append(b)
        i -= 1
    d2_rev.reverse()
    d3_rev.reverse()
    return bytes(d2_rev), bytes(d3_rev), (depth >= 3)


def _parse_rollout_bytes_iter(
    lines_iter: Iterator[bytes],
    path: Path,
    *,
    cancel_event: threading.Event | None = None,
    resume_state: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    fallback_tid = _default_thread_id_from_path(path)

    # Separate turn accumulators for authoritative `token_usage_record` vs fallback `token_count`
    def _new_accum() -> dict[str, Any]:
        return {
            "prev_boundary_ms": None,
            "prev_boundary_kind": "",
            "pending_next_boundary_ms": None,
            "pending_next_boundary_kind": "",
            "item_ids": [],
            "item_prefix": "",
            "first_item_ms": None,
            "first_item_type": "",
            "first_msg_ms": None,
            "reasoning_ms": 0,
            "seen_reasoning_iids": set(),
            "has_tool_call": False,
            "has_message": False,
            "has_reasoning": False,
            "last_item_type": "",
            "last_item_done_ms": None,
        }

    is_resumed = resume_state is not None and "tur_records" in resume_state
    ts_tracker = _FlattenedTsTracker(path) if not is_resumed else None
    fork_guard = (
        resume_state.get("fork_guard")
        if (is_resumed and isinstance(resume_state.get("fork_guard"), _ForkReplayGuard))
        else _ForkReplayGuard()
    )
    tc_cand_offs: list[int] = []
    tur_cand_offs: list[int] = []
    q_cand_meta: dict[str, tuple[int, int, int, int]] = {}
    speculative_q_lids: set[str] = (
        resume_state.get("speculative_q_lids")
        if (is_resumed and isinstance(resume_state.get("speculative_q_lids"), set))
        else set()
    )

    if is_resumed:
        tur_records: list[dict[str, Any]] = resume_state["tur_records"]
        tc_records: list[dict[str, Any]] = resume_state["tc_records"]
        quotas_by_id: dict[str, dict[str, Any]] = resume_state["quotas_by_id"]
        thread_id: str = resume_state["thread_id"]
        originator: str = resume_state["originator"]
        cur_model: str = resume_state["cur_model"]
        cur_effort: str = resume_state["cur_effort"]
        cur_tier: str = resume_state["cur_tier"]
        tur_acc: dict[str, Any] = resume_state["tur_acc"]
        tc_acc: dict[str, Any] = resume_state["tc_acc"]
        seen_resp_ids: set[str] = resume_state["seen_resp_ids"]
        tur_step_seq: int = resume_state["tur_step_seq"]
        tc_step_seq: int = resume_state["tc_step_seq"]
        tc_prev_total_tokens: int = resume_state["tc_prev_total_tokens"]
        tc_prev_totals: dict[str, int] | None = resume_state["tc_prev_totals"]
        is_forked: bool = bool(resume_state.get("is_forked", False))
        tc_first_abort_candidate_ts: int | None = resume_state.get("tc_first_abort_candidate_ts")
    else:
        tur_records = []
        tc_records = []
        quotas_by_id = {}
        thread_id = ""
        originator = "Codex"
        cur_model = ""
        cur_effort = ""
        cur_tier = ""
        tur_acc = _new_accum()
        tc_acc = _new_accum()
        seen_resp_ids = set()
        tur_step_seq = 0
        tc_step_seq = 0
        tc_prev_total_tokens = 0
        tc_prev_totals = None
        is_forked = False
        tc_first_abort_candidate_ts = None

    def _reset_turn_items(acc: dict[str, Any]) -> None:
        acc["item_ids"] = []
        acc["item_prefix"] = ""
        acc["first_item_ms"] = None
        acc["first_item_type"] = ""
        acc["first_msg_ms"] = None
        acc["reasoning_ms"] = 0
        acc["seen_reasoning_iids"] = set()
        acc["has_tool_call"] = False
        acc["has_message"] = False
        acc["has_reasoning"] = False
        acc["last_item_type"] = ""
        acc["last_item_done_ms"] = None

    def _maybe_reset_on_prefix_shift(acc: dict[str, Any], iid: str, ts_ms: int | None) -> None:
        """Clear abandoned Attempt-1 stream items when a mid-turn disconnect/retry starts a new OpenAI response prefix."""
        if not iid:
            return
        new_pfx = _openai_id_prefix(iid)
        if not new_pfx:
            return
        cur_pfx = acc.get("item_prefix") or ""
        if cur_pfx and cur_pfx != new_pfx:
            prev_done = acc.get("last_item_done_ms")
            _reset_turn_items(acc)
            if prev_done is not None and (ts_ms is None or prev_done <= ts_ms):
                acc["prev_boundary_ms"] = prev_done
                acc["prev_boundary_kind"] = "retry_reset"
            acc["item_prefix"] = new_pfx
        elif not cur_pfx:
            acc["item_prefix"] = new_pfx

    def _set_boundary(ms: int | None, kind: str, *, clear_items: bool = True) -> None:
        for acc in (tur_acc, tc_acc):
            if ms is not None:
                acc["prev_boundary_ms"] = ms
                acc["prev_boundary_kind"] = kind
            acc["pending_next_boundary_ms"] = None
            acc["pending_next_boundary_kind"] = ""
            if clear_items:
                _reset_turn_items(acc)

    def _on_tool_output(ms: int | None, kind: str) -> None:
        for acc in (tur_acc, tc_acc):
            if acc["has_tool_call"] or acc["item_ids"]:
                if ms is not None:
                    acc["pending_next_boundary_ms"] = ms
                    acc["pending_next_boundary_kind"] = kind
            else:
                if ms is not None:
                    acc["prev_boundary_ms"] = ms
                    acc["prev_boundary_kind"] = kind
                _reset_turn_items(acc)

    def _consume_turn_end(acc: dict[str, Any], ts_ms: int) -> None:
        if acc["pending_next_boundary_ms"] is not None:
            acc["prev_boundary_ms"] = acc["pending_next_boundary_ms"]
            acc["prev_boundary_kind"] = acc["pending_next_boundary_kind"]
            acc["pending_next_boundary_ms"] = None
            acc["pending_next_boundary_kind"] = ""
        else:
            acc["prev_boundary_ms"] = ts_ms
            acc["prev_boundary_kind"] = "prev_turn"
        _reset_turn_items(acc)

    def _handle_response_item_fields(ts_ms: int | None, ptype_s: str, role: str, iid: str) -> None:
        nonlocal tc_first_abort_candidate_ts
        if ptype_s == "message":
            if role == "user":
                _set_boundary(ts_ms, "user_msg", clear_items=True)
            elif role == "assistant":
                tc_first_abort_candidate_ts = None
                for acc in (tur_acc, tc_acc):
                    _maybe_reset_on_prefix_shift(acc, iid, ts_ms)
                    acc["has_message"] = True
                    acc["last_item_type"] = "message"
                    if iid:
                        acc["item_ids"].append(iid)
                    if ts_ms is not None and (acc["last_item_done_ms"] is None or ts_ms > acc["last_item_done_ms"]):
                        acc["last_item_done_ms"] = ts_ms
        elif ptype_s == "reasoning":
            for acc in (tur_acc, tc_acc):
                _maybe_reset_on_prefix_shift(acc, iid, ts_ms)
                acc["has_reasoning"] = True
                acc["last_item_type"] = "reasoning"
                if iid:
                    acc["item_ids"].append(iid)
                if ts_ms is not None and (acc["last_item_done_ms"] is None or ts_ms > acc["last_item_done_ms"]):
                    acc["last_item_done_ms"] = ts_ms
        elif ptype_s.endswith("_call"):
            tc_first_abort_candidate_ts = None
            for acc in (tur_acc, tc_acc):
                _maybe_reset_on_prefix_shift(acc, iid, ts_ms)
                acc["has_tool_call"] = True
                acc["last_item_type"] = "tool_call"
                if iid:
                    acc["item_ids"].append(iid)
                if ts_ms is not None and (acc["last_item_done_ms"] is None or ts_ms > acc["last_item_done_ms"]):
                    acc["last_item_done_ms"] = ts_ms
        elif ptype_s.endswith("_call_output"):
            _on_tool_output(ts_ms, ptype_s)

    def _handle_item_completed_fields(
        ts_ms: int | None,
        itype: str,
        iid: str,
        s_i: int | None,
        c_i: int | None,
    ) -> None:
        nonlocal tc_first_abort_candidate_ts
        if itype == "UserMessage":
            tc_first_abort_candidate_ts = None
            b_ms = c_i if (c_i is not None and c_i > 0) else ts_ms
            _set_boundary(b_ms, "user_msg", clear_items=True)
        elif itype in ("Reasoning", "AgentMessage", "Message"):
            norm_it = "reasoning" if itype == "Reasoning" else "message"
            if norm_it == "message":
                tc_first_abort_candidate_ts = None
            for acc in (tur_acc, tc_acc):
                _maybe_reset_on_prefix_shift(acc, iid, s_i if (s_i is not None and s_i > 0) else ts_ms)
                if iid:
                    acc["item_ids"].append(iid)
                if norm_it == "message":
                    acc["has_message"] = True
                    acc["last_item_type"] = "message"
                else:
                    acc["has_reasoning"] = True
                    acc["last_item_type"] = "reasoning"
                if s_i is not None and s_i > 0:
                    if acc["first_item_ms"] is None or s_i < acc["first_item_ms"]:
                        acc["first_item_ms"] = s_i
                        acc["first_item_type"] = norm_it
                    if norm_it == "message" and (acc["first_msg_ms"] is None or s_i < acc["first_msg_ms"]):
                        acc["first_msg_ms"] = s_i
                    if norm_it == "reasoning" and c_i is not None and c_i >= s_i:
                        rkey = iid or f"{s_i}:{c_i}"
                        if rkey not in acc["seen_reasoning_iids"]:
                            acc["seen_reasoning_iids"].add(rkey)
                            acc["reasoning_ms"] += (c_i - s_i)
                if c_i is not None and c_i > 0 and (acc["last_item_done_ms"] is None or c_i > acc["last_item_done_ms"]):
                    acc["last_item_done_ms"] = c_i
        elif itype == "CommandExecution":
            b_ms = c_i if (c_i is not None and c_i > 0) else ts_ms
            if b_ms is not None:
                _on_tool_output(b_ms, "command_execution")

    def _handle_compacted_event(ts_ms: int | None) -> None:
        nonlocal tc_first_abort_candidate_ts
        tc_first_abort_candidate_ts = None
        if ts_ms is not None:
            for rec_list in (tur_records, tc_records):
                if rec_list:
                    last_r = rec_list[-1]
                    dt = ts_ms - _safe_int(last_r.get("ts_ms"), 0)
                    if (
                        0 <= dt <= 5_000
                        and not last_r.get("has_tool_call")
                        and not last_r.get("has_message")
                        and last_r.get("rollout_first_item_ms") is None
                    ):
                        # Copy-on-write so memoized enrich_record cache (keyed by raw identity) never serves stale speed
                        rec_list[-1] = {**last_r, "is_compaction": True}
        _set_boundary(ts_ms, "compacted", clear_items=True)

    for raw_line in lines_iter:
        if cancel_event is not None and cancel_event.is_set():
            return [], {}
        raw_line = raw_line.strip()
        if not raw_line or raw_line[0] != 123:  # ord('{') == 123
            continue

        # Byte-level prefilter & zero-parse fast-path for huge content/tool lines
        nul_pos = raw_line.find(b"\x00")
        is_overflow = nul_pos != -1
        head_part = raw_line[:nul_pos] if is_overflow else raw_line
        tail_part = raw_line[nul_pos + 1 :] if is_overflow else raw_line
        ln_len = len(raw_line)
        head = head_part[:512]
        m_head = _RE_LINE_HEAD_B.match(head)
        if m_head is not None:
            if fork_guard.burst_active or (ts_tracker is not None and (ts_tracker.first_ts is None or ts_tracker.cand)):
                ts_head = parse_iso_ms(m_head.group(1).decode("ascii", "ignore"))
                if ts_tracker is not None and (ts_tracker.first_ts is None or ts_tracker.cand):
                    ts_tracker.observe_line_ts(ts_head)
                    if ts_tracker.is_flattened:
                        # Confirmed flattened-timestamp files stamp >=90% of lines to one export instant (dt_prev == 0);
                        # never disable ForkReplayGuard on line 1 merely because filename date differs >=48h.
                        fork_guard.burst_active = False
                if fork_guard.burst_active:
                    fork_guard.observe_line_ts(ts_head)
            ev_b = m_head.group(2)
            if ev_b == b"compacted":
                ts_fast = parse_iso_ms(m_head.group(1).decode("ascii", "ignore"))
                _handle_compacted_event(ts_fast)
                continue
            if ev_b not in (b"token_usage_record", b"turn_context", b"session_meta", b"response_item", b"event_msg"):
                continue
            if ev_b == b"response_item" and (ln_len > 4096 or is_overflow):
                ts_fast = parse_iso_ms(m_head.group(1).decode("ascii", "ignore"))
                scan = head_part[:1024]
                mp = _RE_PTYPE_B.search(scan)
                if mp is not None:
                    ptype_s = mp.group(1).decode("ascii", "ignore")
                    if ptype_s.endswith("_call_output"):
                        _handle_response_item_fields(ts_fast, ptype_s, "", "")
                        continue
                    after_pt = scan[mp.end():]
                    mn = _RE_NESTED_PAYLOAD_KEY_B.search(after_pt)
                    top_slice = after_pt[: mn.start()] if mn else after_pt
                    if ptype_s == "message":
                        # Only inspect top-level payload slice (depth 2) so nested "role"/"id" in content/annotations never fools us
                        mr = _RE_ROLE_B.search(top_slice)
                        role_s = mr.group(1).decode("ascii", "ignore").lower() if mr else ""
                        tail_d2 = b""
                        if (not role_s and is_overflow) or is_overflow or ln_len > 262_144:
                            tail_scan = tail_part if is_overflow else tail_part[-4096:]
                            tail_d2, _tail_d3, _ = _extract_json_tail_depths(tail_scan)
                        if not role_s and tail_d2:
                            mr_tail = _RE_ROLE_B.findall(tail_d2)
                            role_s = mr_tail[-1].decode("ascii", "ignore").lower() if mr_tail else ""
                        if role_s in ("system", "developer"):
                            continue
                        if role_s == "user":
                            _handle_response_item_fields(ts_fast, ptype_s, role_s, "")
                            continue
                        if not role_s and not is_overflow:
                            pass  # fall through to json.loads when role is beyond top-level prefix
                        else:
                            iid_s = _extract_pref_id_b(top_slice, last=False)
                            if not iid_s and tail_d2 and (is_overflow or ln_len > 262_144):
                                iid_s = _extract_pref_id_b(tail_d2, last=True)
                            if iid_s or is_overflow or ln_len > 262_144:
                                _handle_response_item_fields(ts_fast, ptype_s, role_s, iid_s)
                                continue
                    elif ptype_s == "reasoning" or ptype_s.endswith("_call"):
                        iid_s = _extract_pref_id_b(top_slice, last=False)
                        if iid_s:
                            _handle_response_item_fields(ts_fast, ptype_s, "", iid_s)
                            continue
                        if is_overflow or ln_len > 262_144:
                            tail_scan = tail_part if is_overflow else tail_part[-4096:]
                            tail_d2, _tail_d3, _ = _extract_json_tail_depths(tail_scan)
                            iid_s = _extract_pref_id_b(tail_d2, last=True) if tail_d2 else ""
                            _handle_response_item_fields(ts_fast, ptype_s, "", iid_s)
                            continue
                        # Medium-sized (4KB..256KB) encrypted_content/tool call: fall back to exact json.loads
                    else:
                        continue
                if is_overflow:
                    continue
            elif ev_b == b"event_msg":
                mp = _RE_PTYPE_B.search(head)
                if mp is not None:
                    pt_b = mp.group(1)
                    if pt_b == b"context_compacted":
                        ts_fast = parse_iso_ms(m_head.group(1).decode("ascii", "ignore"))
                        _handle_compacted_event(ts_fast)
                        continue
                    if pt_b not in (b"item_completed", b"token_count", b"task_started", b"thread_settings_applied", b"turn_aborted"):
                        continue
                    if pt_b == b"item_completed" and (ln_len > 8192 or is_overflow):
                        ts_fast = parse_iso_ms(m_head.group(1).decode("ascii", "ignore"))
                        head_ic = head_part[:1024]
                        tail_ic = tail_part if is_overflow else tail_part[-4096:]
                        mit = _RE_ITEM_TYPE_B.search(head_ic)
                        if mit is not None:
                            itype_s = mit.group(1).decode("ascii", "ignore")
                            iid_s = _extract_pref_item_id_b(head_ic)
                            # Structural reverse scan isolates depth-2 payload fields (timestamps) and depth-3 item tail (id)
                            head_before_item = head_ic[: mit.start()]
                            outer_d2, item_d3, reached_item = _extract_json_tail_depths(tail_ic)
                            if not iid_s and item_d3:
                                iid_s = _extract_pref_id_b(item_d3, last=True)
                            outer_scan = head_before_item + b" " + outer_d2
                            ms_matches = _RE_STARTED_MS_OPT_B.findall(outer_scan)
                            mc_matches = _RE_COMPLETED_MS_OPT_B.findall(outer_scan)
                            s_i = int(ms_matches[-1]) if (ms_matches and ms_matches[-1] != b"null") else None
                            c_i = int(mc_matches[-1]) if (mc_matches and mc_matches[-1] != b"null") else None
                            need_id = itype_s in ("Reasoning", "AgentMessage", "Message")
                            can_trust_tail = reached_item or bool(ms_matches) or bool(mc_matches)
                            if (not need_id or iid_s) and can_trust_tail and (s_i is not None or c_i is not None or itype_s in ("UserMessage", "CommandExecution")):
                                _handle_item_completed_fields(ts_fast, itype_s, iid_s, s_i, c_i)
                                continue
                            if is_overflow or ln_len > 262_144:
                                _handle_item_completed_fields(ts_fast, itype_s, iid_s, s_i, c_i)
                                continue
                        elif is_overflow:
                            continue
        if is_overflow:
            continue

        try:
            obj = json.loads(raw_line.decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue

        ts_ms = parse_iso_ms(obj.get("timestamp"))
        if m_head is None:
            if ts_tracker is not None and (ts_tracker.first_ts is None or ts_tracker.cand):
                ts_tracker.observe_line_ts(ts_ms)
                if ts_tracker.cand:
                    fork_guard.burst_active = False
            if fork_guard.burst_active:
                fork_guard.observe_line_ts(ts_ms)
        ev_type = obj.get("type")
        if ev_type == "compacted":
            _handle_compacted_event(ts_ms)
            continue
        payload = obj.get("payload")
        if not isinstance(payload, dict):
            continue
        ptype = payload.get("type")
        if ev_type == "event_msg" and ptype == "context_compacted":
            _handle_compacted_event(ts_ms)
            continue

        if ev_type == "session_meta":
            sid = _clean_str(payload.get("id") or payload.get("session_id") or "", 96).strip()
            fk_id = _clean_str(payload.get("forked_from_id") or "", 96).strip()
            fork_guard.observe_session_meta(sid, fk_id)
            # Keep the file's own first session_meta id (don't let replayed ancestor session_meta clobber it)
            if sid and not thread_id:
                thread_id = sid
            if fk_id:
                is_forked = True
            orig = _clean_str(payload.get("originator") or "", 64).strip()
            if orig:
                originator = orig
            stier = _sanitize_tier(payload.get("service_tier"))
            if stier:
                cur_tier = stier
            continue

        if ev_type == "turn_context":
            m = _clean_str(payload.get("model") or "", 128).strip()
            if m:
                cur_model = m
            if "effort" in payload:
                cur_effort = _sanitize_effort(payload.get("effort"))
            if "service_tier" in payload:
                cur_tier = _sanitize_tier(payload.get("service_tier"))
            continue

        if ev_type == "event_msg" and ptype == "thread_settings_applied":
            ts_cfg = payload.get("thread_settings")
            if isinstance(ts_cfg, dict):
                if "model" in ts_cfg:
                    m = _clean_str(ts_cfg.get("model") or "", 128).strip()
                    if m:
                        cur_model = m
                if "reasoning_effort" in ts_cfg or "effort" in ts_cfg:
                    raw_eff = ts_cfg.get("reasoning_effort") if "reasoning_effort" in ts_cfg else ts_cfg.get("effort")
                    cur_effort = _sanitize_effort(raw_eff)
                if "service_tier" in ts_cfg:
                    cur_tier = _sanitize_tier(ts_cfg.get("service_tier"))
            continue

        if ev_type == "event_msg" and ptype == "task_started":
            tc_first_abort_candidate_ts = None
            sa = _safe_float(payload.get("started_at"), -1.0)
            if sa > 1e12:
                b_ms = int(round(sa))
            elif sa > 1e9:
                b_ms = int(round(sa * 1000))
            else:
                b_ms = ts_ms
            _set_boundary(b_ms, "task_started", clear_items=True)
            continue

        if ev_type == "event_msg" and ptype == "turn_aborted":
            # On abort during turn 1 of a forked/resumed rollout (e.g. mid-reasoning), Codex flushes
            # the inherited parent/prior-segment token_count right before turn_aborted. Pop that stale
            # first record while keeping tc_prev_total_tokens/tc_prev_totals baselined for later turns.
            popped_fork_abort = False
            if (
                tc_first_abort_candidate_ts is not None
                and len(tc_records) == 1
                and ts_ms is not None
                and 0 <= (ts_ms - tc_first_abort_candidate_ts) <= 5_000
            ):
                tc_records.pop()
                if tc_cand_offs:
                    tc_cand_offs.pop()
                tc_step_seq = max(0, tc_step_seq - 1)
                popped_fork_abort = True
            tc_first_abort_candidate_ts = None
            # Tag any immediately preceding committed turn (<=5s before turn_aborted) as aborted (copy-on-write)
            # so its tokens/cost & full detail timing stay visible while excluding it from avg speed/latency!
            if not popped_fork_abort and ts_ms is not None:
                for rec_list in (tur_records, tc_records):
                    if rec_list:
                        last_r = rec_list[-1]
                        dt_ab = ts_ms - _safe_int(last_r.get("ts_ms"), 0)
                        if 0 <= dt_ab <= 5_000 and not last_r.get("is_aborted"):
                            rec_list[-1] = {**last_r, "is_aborted": True}
            # Always clear abandoned turn items & advance boundary so stale Attempt-1 state never leaks!
            _set_boundary(ts_ms, "turn_aborted", clear_items=True)
            continue

        if ev_type == "response_item":
            ptype_s = str(ptype or "")
            iid = _clean_str(payload.get("id") or payload.get("call_id") or "", 96).strip()
            role = str(payload.get("role") or "").lower()
            _handle_response_item_fields(ts_ms, ptype_s, role, iid)
            continue

        if ev_type == "event_msg" and ptype == "item_completed":
            item = payload.get("item")
            if isinstance(item, dict):
                itype = str(item.get("type") or "")
                iid = _clean_str(item.get("id") or item.get("call_id") or "", 96).strip()
                s_i = _safe_finite_int(payload.get("started_at_ms"))
                c_i = _safe_finite_int(payload.get("completed_at_ms"))
                _handle_item_completed_fields(ts_ms, itype, iid, s_i, c_i)
            continue

        if ev_type == "event_msg" and ptype == "token_count":
            rl = payload.get("rate_limits")
            info = payload.get("info")
            skip_fork_replay, pop_speculative_first = fork_guard.check_token_count(ts_ms)
            if pop_speculative_first:
                if tc_records:
                    tc_records.pop()
                    if tc_cand_offs:
                        tc_cand_offs.pop()
                    tc_step_seq = max(0, tc_step_seq - 1)
                for s_lid in speculative_q_lids:
                    quotas_by_id.pop(s_lid, None)
                    q_cand_meta.pop(s_lid, None)
                speculative_q_lids.clear()
            if skip_fork_replay:
                # Preserve cumulative baseline from ancestor replay so the child's own first turn
                # emits only its real delta (and pre-rollback duplicates with equal totals are skipped).
                if isinstance(info, dict):
                    tot_u_r = info.get("total_token_usage")
                    if isinstance(tot_u_r, dict):
                        tot_tok_r = _safe_int(tot_u_r.get("total_tokens"), 0)
                        if tot_tok_r > 0:
                            tc_prev_total_tokens = tot_tok_r
                            tc_prev_totals = {
                                "in": _safe_int(tot_u_r.get("input_tokens"), 0),
                                "cr": _safe_int(tot_u_r.get("cached_input_tokens"), 0),
                                "cw": _safe_int(tot_u_r.get("cache_write_input_tokens"), 0),
                                "out": _safe_int(tot_u_r.get("output_tokens"), 0),
                                "reas": _safe_int(tot_u_r.get("reasoning_output_tokens"), 0),
                            }
                _reset_turn_items(tc_acc)
                _reset_turn_items(tur_acc)
                tc_first_abort_candidate_ts = None
                continue

            cand_off_ms = 0
            if ts_tracker is not None and ts_tracker.cand:
                cand_off_ms = ts_tracker.advance_from_rate_limits(rl) if isinstance(rl, dict) else ts_tracker.off_ms
            if isinstance(rl, dict) and ts_ms is not None:
                prim_raw_q = rl.get("primary")
                sec_raw_q = rl.get("secondary")
                prim = _extract_safe_quota_bucket(prim_raw_q, ts_ms=ts_ms)
                sec = _extract_safe_quota_bucket(sec_raw_q, ts_ms=ts_ms)
                cred = _extract_safe_credits(rl.get("credits"))
                if prim is not None or sec is not None or cred is not None:
                    lid = _clean_str(rl.get("limit_id") or "codex", 48).strip() or "codex"
                    prev_q = quotas_by_id.get(lid)
                    if prev_q is None or ts_ms >= _safe_int(prev_q.get("ts_ms"), 0):
                        quotas_by_id[lid] = {
                            "ts_ms": ts_ms,
                            "plan_type": _clean_str(rl.get("plan_type") or "", 48).strip(),
                            "limit_id": lid,
                            "primary": prim,
                            "secondary": sec,
                            "credits": cred,
                        }
                        if fork_guard._first_tc_emitted and prev_q is None:
                            speculative_q_lids.add(lid)
                        if ts_tracker is not None and ts_tracker.cand:
                            q_cand_meta[lid] = (
                                ts_ms,
                                cand_off_ms,
                                _extract_resets_in_seconds(prim_raw_q),
                                _extract_resets_in_seconds(sec_raw_q),
                            )
            # Collect legacy token_count fallback independently (only returned if 0 token_usage_record in file)
            if isinstance(info, dict) and ts_ms is not None:
                tot_u = info.get("total_token_usage")
                last_u = info.get("last_token_usage")
                tot_tok = _safe_int(tot_u.get("total_tokens"), 0) if isinstance(tot_u, dict) else 0
                last_tok = 0
                if isinstance(last_u, dict):
                    last_tok = _safe_int(last_u.get("total_tokens"), 0)
                    if last_tok <= 0:
                        last_tok = _safe_int(last_u.get("input_tokens"), 0) + _safe_int(last_u.get("output_tokens"), 0)
                if tot_tok > 0 and tot_tok < tc_prev_total_tokens:
                    tc_prev_total_tokens = 0
                    tc_prev_totals = None

                is_first_tc = (tc_prev_total_tokens == 0 and not tc_records)
                is_inherited_tc = is_forked or (tot_tok > last_tok > 0)
                has_any_asst = bool(tc_acc["has_message"] or tc_acc["has_tool_call"] or tc_acc["has_reasoning"])
                has_completed_asst = bool(tc_acc["has_message"] or tc_acc["has_tool_call"])

                # Forked or resumed/rotated rollouts inherit the parent/prior segment's cumulative
                # token_count. If the very first token_count arrives with zero assistant activity in
                # this file, baseline cumulative totals without emitting a duplicate turn record.
                if is_first_tc and is_inherited_tc and tot_tok > 0 and not has_any_asst:
                    tc_prev_total_tokens = tot_tok
                    if isinstance(tot_u, dict):
                        tc_prev_totals = {
                            "in": _safe_int(tot_u.get("input_tokens"), 0),
                            "cr": _safe_int(tot_u.get("cached_input_tokens"), 0),
                            "cw": _safe_int(tot_u.get("cache_write_input_tokens"), 0),
                            "out": _safe_int(tot_u.get("output_tokens"), 0),
                            "reas": _safe_int(tot_u.get("reasoning_output_tokens"), 0),
                        }
                    continue

                inp = cr = cw = out_t = reas_t = 0
                emit_tc = False
                if isinstance(last_u, dict) and (tot_tok == 0 or tot_tok > tc_prev_total_tokens):
                    inp = _safe_int(last_u.get("input_tokens"), 0)
                    cr = _safe_int(last_u.get("cached_input_tokens"), 0)
                    cw = _safe_int(last_u.get("cache_write_input_tokens"), 0)
                    out_t = _safe_int(last_u.get("output_tokens"), 0)
                    reas_t = _safe_int(last_u.get("reasoning_output_tokens"), 0)
                    if tot_tok > 0:
                        tc_prev_total_tokens = tot_tok
                    if isinstance(tot_u, dict):
                        tc_prev_totals = {
                            "in": _safe_int(tot_u.get("input_tokens"), 0),
                            "cr": _safe_int(tot_u.get("cached_input_tokens"), 0),
                            "cw": _safe_int(tot_u.get("cache_write_input_tokens"), 0),
                            "out": _safe_int(tot_u.get("output_tokens"), 0),
                            "reas": _safe_int(tot_u.get("reasoning_output_tokens"), 0),
                        }
                    emit_tc = (inp > 0 or out_t > 0)
                elif isinstance(tot_u, dict) and tot_tok > tc_prev_total_tokens:
                    cur_tots = {
                        "in": _safe_int(tot_u.get("input_tokens"), 0),
                        "cr": _safe_int(tot_u.get("cached_input_tokens"), 0),
                        "cw": _safe_int(tot_u.get("cache_write_input_tokens"), 0),
                        "out": _safe_int(tot_u.get("output_tokens"), 0),
                        "reas": _safe_int(tot_u.get("reasoning_output_tokens"), 0),
                    }
                    prev_t = tc_prev_totals or {"in": 0, "cr": 0, "cw": 0, "out": 0, "reas": 0}
                    inp = max(0, cur_tots["in"] - prev_t["in"])
                    cr = max(0, cur_tots["cr"] - prev_t["cr"])
                    cw = max(0, cur_tots["cw"] - prev_t["cw"])
                    out_t = max(0, cur_tots["out"] - prev_t["out"])
                    reas_t = max(0, cur_tots["reas"] - prev_t["reas"])
                    tc_prev_total_tokens = tot_tok
                    tc_prev_totals = cur_tots
                    emit_tc = (inp > 0 or out_t > 0)

                if emit_tc:
                    tc_step_seq += 1
                    tc_records.append(
                        _make_raw_record(
                            thread_id=thread_id or fallback_tid,
                            step=tc_step_seq,
                            ts_ms=ts_ms,
                            response_id="",
                            model=cur_model or "unknown",
                            effort=cur_effort,
                            service_tier=cur_tier,
                            originator=originator,
                            inp=inp,
                            cr=cr,
                            cw=cw,
                            out_t=out_t,
                            reas_t=reas_t,
                            prev_boundary_ms=tc_acc["prev_boundary_ms"],
                            prev_boundary_kind=tc_acc["prev_boundary_kind"],
                            first_item_ms=tc_acc["first_item_ms"],
                            first_item_type=tc_acc["first_item_type"],
                            first_msg_ms=tc_acc["first_msg_ms"],
                            reasoning_ms=tc_acc["reasoning_ms"],
                            last_item_done_ms=tc_acc["last_item_done_ms"],
                            has_tool_call=tc_acc["has_tool_call"],
                            has_message=tc_acc["has_message"],
                            trailing_reasoning=(tc_acc.get("last_item_type") == "reasoning"),
                            is_compaction=(
                                tc_acc["prev_boundary_kind"] == "compacted"
                                and tc_acc["prev_boundary_ms"] is not None
                                and 0 <= (ts_ms - tc_acc["prev_boundary_ms"]) <= 2_000
                                and not has_any_asst
                                and tc_acc["first_item_ms"] is None
                            ),
                            item_ids=list(dict.fromkeys(tc_acc["item_ids"])),
                        )
                    )
                    if ts_tracker is not None and ts_tracker.cand:
                        tc_cand_offs.append(cand_off_ms)
                    if is_first_tc and is_inherited_tc and not has_completed_asst:
                        tc_first_abort_candidate_ts = ts_ms
                    else:
                        tc_first_abort_candidate_ts = None
                    _consume_turn_end(tc_acc, ts_ms)
            continue

        if ev_type == "token_usage_record" and ts_ms is not None:
            skip_tur, pop_tur_prev = fork_guard.check_token_usage_record(ts_ms)
            if pop_tur_prev and tur_records:
                popped_tur = tur_records.pop()
                if tur_cand_offs:
                    tur_cand_offs.pop()
                popped_rid = popped_tur.get("response_id")
                if popped_rid:
                    seen_resp_ids.discard(popped_rid)
                tur_step_seq = max(0, tur_step_seq - 1)
            if skip_tur:
                _reset_turn_items(tur_acc)
                continue
            usage = payload.get("usage")
            if not isinstance(usage, dict):
                continue
            resp_id = _clean_str(payload.get("response_id") or "", 96).strip()
            if resp_id and resp_id in seen_resp_ids:
                continue
            if resp_id:
                seen_resp_ids.add(resp_id)
            rec_tid = _clean_str(payload.get("thread_id") or payload.get("session_id") or thread_id or fallback_tid, 96).strip()
            if rec_tid and not thread_id:
                thread_id = rec_tid
            model = _clean_str(payload.get("model") or cur_model or "unknown", 128).strip()
            rec_tier = _sanitize_tier(payload.get("service_tier")) if "service_tier" in payload else cur_tier
            rec_effort = _sanitize_effort(payload.get("effort")) if "effort" in payload else cur_effort
            inp = _safe_int(usage.get("input_tokens"), 0)
            cr = _safe_int(usage.get("cached_input_tokens"), 0)
            cw = _safe_int(usage.get("cache_write_input_tokens"), 0)
            out_t = _safe_int(usage.get("output_tokens"), 0)
            reas_t = _safe_int(usage.get("reasoning_output_tokens"), 0)
            if inp <= 0 and out_t <= 0:
                continue
            tur_step_seq += 1
            # Filter buffered rollout items by response_id OpenAI prefix so abandoned Attempt-1 disconnect
            # items cannot poison Attempt-2's rollout timing or item_ids lookup!
            tur_rp = _openai_id_prefix(resp_id) if resp_id else ""
            tur_cur_pfx = tur_acc.get("item_prefix") or ""
            tur_pfx_mismatch = bool(tur_rp and tur_cur_pfx and tur_cur_pfx != tur_rp)
            tur_iids_raw = list(dict.fromkeys(tur_acc["item_ids"]))
            if tur_rp:
                tur_iids = [
                    x for x in tur_iids_raw
                    if not ((xp := _openai_id_prefix(x)) and xp != tur_rp)
                ]
            else:
                tur_iids = tur_iids_raw
            tur_records.append(
                _make_raw_record(
                    thread_id=rec_tid,
                    step=tur_step_seq,
                    ts_ms=ts_ms,
                    response_id=resp_id,
                    model=model,
                    effort=rec_effort,
                    service_tier=rec_tier,
                    originator=originator,
                    inp=inp,
                    cr=cr,
                    cw=cw,
                    out_t=out_t,
                    reas_t=reas_t,
                    prev_boundary_ms=tur_acc["prev_boundary_ms"],
                    prev_boundary_kind=tur_acc["prev_boundary_kind"],
                    first_item_ms=None if tur_pfx_mismatch else tur_acc["first_item_ms"],
                    first_item_type="" if tur_pfx_mismatch else tur_acc["first_item_type"],
                    first_msg_ms=None if tur_pfx_mismatch else tur_acc["first_msg_ms"],
                    reasoning_ms=0 if tur_pfx_mismatch else tur_acc["reasoning_ms"],
                    last_item_done_ms=None if tur_pfx_mismatch else tur_acc["last_item_done_ms"],
                    has_tool_call=False if tur_pfx_mismatch else tur_acc["has_tool_call"],
                    has_message=False if tur_pfx_mismatch else tur_acc["has_message"],
                    trailing_reasoning=(False if tur_pfx_mismatch else (tur_acc.get("last_item_type") == "reasoning")),
                    is_compaction=(
                        tur_acc["prev_boundary_kind"] == "compacted"
                        and tur_acc["prev_boundary_ms"] is not None
                        and 0 <= (ts_ms - tur_acc["prev_boundary_ms"]) <= 2_000
                        and not (tur_acc["has_tool_call"] or tur_acc["has_message"] or tur_acc["has_reasoning"])
                        and tur_acc["first_item_ms"] is None
                    ),
                    item_ids=tur_iids,
                )
            )
            if ts_tracker is not None and ts_tracker.cand:
                tur_cand_offs.append(ts_tracker.off_ms)
            _consume_turn_end(tur_acc, ts_ms)

    if ts_tracker is not None and ts_tracker.is_flattened and ts_tracker.fn_ms is not None:
        fn_ms_val = ts_tracker.fn_ms
        for recs_list, offs_list in ((tur_records, tur_cand_offs), (tc_records, tc_cand_offs)):
            for idx_r, rec in enumerate(recs_list):
                raw_r_ts = _safe_int(rec.get("ts_ms"), 0)
                if raw_r_ts > 0 and ts_tracker.in_cluster(raw_r_ts):
                    off_v = offs_list[idx_r] if idx_r < len(offs_list) else 0
                    rec["ts_ms"] = fn_ms_val + off_v
                    # Flattened files lost intra-turn timing deltas; clear bogus 0ms anchors
                    rec["prev_boundary_ms"] = None
                    rec["prev_boundary_kind"] = ""
                    rec["rollout_first_item_ms"] = None
                    rec["rollout_first_item_type"] = ""
                    rec["rollout_first_msg_ms"] = None
                    rec["rollout_reasoning_ms"] = 0
                    rec["rollout_last_item_done_ms"] = None
        for lid_q, q_obj in quotas_by_id.items():
            raw_q_ts = _safe_int(q_obj.get("ts_ms"), 0)
            if raw_q_ts > 0 and ts_tracker.in_cluster(raw_q_ts):
                meta_q = q_cand_meta.get(lid_q)
                off_q = meta_q[1] if meta_q is not None else 0
                new_q_ts = fn_ms_val + off_q
                q_obj["ts_ms"] = new_q_ts
                if meta_q is not None:
                    p_ris_q, s_ris_q = meta_q[2], meta_q[3]
                    if p_ris_q > 0 and isinstance(q_obj.get("primary"), dict):
                        q_obj["primary"]["resets_at"] = _norm_reset_sec(int(round(new_q_ts / 1000.0)) + p_ris_q)
                    if s_ris_q > 0 and isinstance(q_obj.get("secondary"), dict):
                        q_obj["secondary"]["resets_at"] = _norm_reset_sec(int(round(new_q_ts / 1000.0)) + s_ris_q)

    if resume_state is not None:
        resume_state["tur_records"] = tur_records
        resume_state["tc_records"] = tc_records
        resume_state["quotas_by_id"] = quotas_by_id
        resume_state["thread_id"] = thread_id
        resume_state["originator"] = originator
        resume_state["cur_model"] = cur_model
        resume_state["cur_effort"] = cur_effort
        resume_state["cur_tier"] = cur_tier
        resume_state["tur_acc"] = tur_acc
        resume_state["tc_acc"] = tc_acc
        resume_state["seen_resp_ids"] = seen_resp_ids
        resume_state["tur_step_seq"] = tur_step_seq
        resume_state["tc_step_seq"] = tc_step_seq
        resume_state["tc_prev_total_tokens"] = tc_prev_total_tokens
        resume_state["tc_prev_totals"] = tc_prev_totals
        resume_state["is_forked"] = is_forked
        resume_state["tc_first_abort_candidate_ts"] = tc_first_abort_candidate_ts
        resume_state["fork_guard"] = fork_guard
        resume_state["speculative_q_lids"] = speculative_q_lids
    return (tur_records if tur_records else tc_records), quotas_by_id


def _make_raw_record(
    *,
    thread_id: str,
    step: int,
    ts_ms: int,
    response_id: str,
    model: str,
    effort: str,
    service_tier: str,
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
    is_compaction: bool = False,
    trailing_reasoning: bool | None = None,
    is_aborted: bool = False,
) -> dict[str, Any]:
    clean_iids = [x for x in item_ids if isinstance(x, str) and x]
    if trailing_reasoning is None:
        tr_flag = bool(clean_iids and clean_iids[-1].startswith("rs_"))
    else:
        tr_flag = bool(trailing_reasoning)
    return {
        "thread_id": _clean_str(thread_id, 96),
        "step": int(step),
        "ts_ms": int(ts_ms),
        "response_id": _clean_str(response_id, 96),
        "raw_model": _clean_str(model, 128),
        "model": normalize_model(model),
        "effort": _sanitize_effort(effort),
        "service_tier": _sanitize_tier(service_tier),
        "originator": _clean_str(originator, 64),
        "input_total": max(0, inp),
        "cache_read": max(0, min(cr, inp)),
        "cache_write": max(0, cw),
        "output": max(0, out_t),
        "reasoning_tokens": max(0, min(reas_t, out_t)),
        "prev_boundary_ms": _safe_finite_int(prev_boundary_ms),
        "prev_boundary_kind": _clean_str(prev_boundary_kind, 48),
        "rollout_first_item_ms": _safe_finite_int(first_item_ms),
        "rollout_first_item_type": _clean_str(first_item_type, 32),
        "rollout_first_msg_ms": _safe_finite_int(first_msg_ms),
        "rollout_reasoning_ms": max(0, _safe_int(reasoning_ms, 0)),
        "rollout_last_item_done_ms": _safe_finite_int(last_item_done_ms),
        "has_tool_call": bool(has_tool_call),
        "has_message": bool(has_message),
        "is_compaction": bool(is_compaction),
        "trailing_reasoning": tr_flag,
        "is_aborted": bool(is_aborted),
        "item_ids": clean_iids[:24],
    }


def enrich_record(
    raw: dict[str, Any],
    sq_span: dict[str, Any] | None,
    *,
    tz_sig: tuple[Any, ...] | None = None,
    source_id: str | None = None,
) -> dict[str, Any]:
    """Compute final TTFT, thinking duration, decode time, speed, and cost with strict invariants."""
    ts_ms = _safe_int(raw.get("ts_ms"), 0)
    time_str, day_str = _format_local_ts_day(ts_ms, tz_sig)
    out_t = max(0, _safe_int(raw.get("output"), 0))
    reas_t = max(0, min(out_t, _safe_int(raw.get("reasoning_tokens"), 0)))
    ans_t = max(0, out_t - reas_t)
    inp_total = max(0, _safe_int(raw.get("input_total"), 0))
    cr = max(0, min(inp_total, _safe_int(raw.get("cache_read"), 0)))
    cw = max(0, _safe_int(raw.get("cache_write"), 0))
    uncached_in = max(0, inp_total - cr)

    service_tier = _sanitize_tier(raw.get("service_tier") or "")
    effort = _sanitize_effort(raw.get("effort") or "")
    is_compaction = bool(raw.get("is_compaction"))
    is_aborted = bool(raw.get("is_aborted"))
    has_tc = bool(raw.get("has_tool_call"))
    has_msg = bool(raw.get("has_message"))
    raw_rid = _clean_str(raw.get("response_id") or "", 96)
    raw_iids = raw.get("item_ids") or ()
    has_trailing_reas = bool(raw.get("trailing_reasoning")) or (
        isinstance(raw_iids, (tuple, list))
        and 0 < len(raw_iids) < 24
        and isinstance(raw_iids[-1], str)
        and raw_iids[-1].startswith("rs_")
    )
    is_trailing_reas_done = bool(has_trailing_reas and (not has_tc or bool(raw_rid)))
    raw_tid = _clean_str(raw.get("thread_id") or "", 64)
    if isinstance(sq_span, dict):
        sq_tid = _clean_str(sq_span.get("thread_id") or "", 64)
        if raw_tid and sq_tid and raw_tid != sq_tid:
            sq_span = None
    send_ms: int | None = None
    first_item_ms: int | None = None
    first_item_type = ""
    first_msg_ms: int | None = None
    thinking_ms = 0
    done_ms = ts_ms
    timing_source = "none"

    # Candidate 1: SQLite exact telemetry (mutually exclusive — never bleeds partial fields into rollout!)
    if not is_compaction and isinstance(sq_span, dict) and sq_span.get("send_ms") is not None:
        s_ms = _safe_finite_int(sq_span.get("send_ms"))
        if s_ms is not None and 0 <= ts_ms - s_ms <= 1_200_000:
            sq_tier = _sanitize_tier(sq_span.get("service_tier") or "")
            if not service_tier and sq_tier:
                service_tier = sq_tier
            if not effort:
                effort = _sanitize_effort(sq_span.get("effort") or "")

            f_ms = _safe_finite_int(sq_span.get("first_item_ms"))
            sq_exec_ms = _safe_finite_int(sq_span.get("exec_ms"))
            sq_resp_done_ms = _safe_finite_int(sq_span.get("done_ms"))
            fm_ms_raw = _safe_finite_int(sq_span.get("first_msg_ms"))
            rl_done_ms = _safe_finite_int(raw.get("rollout_last_item_done_ms"))
            done_cands = [
                iv
                for iv in (
                    sq_exec_ms,
                    _safe_finite_int(sq_span.get("last_item_done_ms")),
                    sq_resp_done_ms,
                    rl_done_ms,
                )
                if iv is not None and s_ms <= iv <= ts_ms + 2000
            ]
            sq_done = min(ts_ms, max(done_cands)) if done_cands else ts_ms
            # If non-exec tool call only recorded item-added timestamp (sq_done == f_ms < ts_ms), use ts_ms!
            if f_ms is not None and sq_done <= f_ms and ts_ms > f_ms:
                sq_done = ts_ms
            # If no explicit completion (in-range exec_ms / resp_id done_ms / non-stale rollout item completion)
            # was recorded, sq_done only reflects an earlier Reasoning completion or OutputItemAdded start;
            # when substantial non-reasoning output finished much later at ts_ms, trust ts_ms instead of truncating.
            sq_fi_type = _clean_str(sq_span.get("first_item_type") or "", 32)
            sq_reas_ms = max(0, _safe_int(sq_span.get("reasoning_ms"), 0))
            rl_reas_ms = max(0, _safe_int(raw.get("rollout_reasoning_ms"), 0))
            eff_reas_ms = max(sq_reas_ms, rl_reas_ms)
            is_stale_reas_done = (
                f_ms is not None
                and sq_fi_type == "reasoning"
                and (
                    sq_done <= f_ms + eff_reas_ms + 50
                    or (fm_ms_raw is not None and sq_done < fm_ms_raw)
                )
            )
            sq_last_item_ms = _safe_finite_int(sq_span.get("last_item_done_ms"))
            sq_exec_valid = (
                sq_exec_ms is not None
                and s_ms <= sq_exec_ms <= ts_ms + 2000
                and (sq_last_item_ms is None or sq_exec_ms >= sq_last_item_ms - 50)
            )
            sq_resp_done_valid = (
                bool(sq_span.get("resp_id"))
                and sq_resp_done_ms is not None
                and s_ms <= sq_resp_done_ms <= ts_ms + 2000
            )
            sq_iids = sq_span.get("item_ids") or ()
            has_unfinished_sq_item = bool(
                sq_iids
                and not sq_exec_valid
                and not sq_resp_done_valid
                and (
                    (len(raw_iids) < 24 and any(isinstance(x, str) and x and x not in raw_iids for x in sq_iids))
                    or (len(sq_iids) > len(raw_iids) and has_trailing_reas)
                )
            )
            is_interrupted_done = (
                (is_trailing_reas_done or has_unfinished_sq_item)
                and not sq_exec_valid
                and not sq_resp_done_valid
            )
            has_explicit_done = (
                sq_exec_valid
                or sq_resp_done_valid
                or (
                    (has_tc or has_msg)
                    and not is_stale_reas_done
                    and rl_done_ms is not None
                    and s_ms <= rl_done_ms <= ts_ms + 2000
                    and (f_ms is None or rl_done_ms > f_ms)
                )
            )
            if (
                (
                    (not has_explicit_done and (fm_ms_raw is None or sq_done <= fm_ms_raw + 500))
                    or is_interrupted_done
                )
                and ans_t >= 20
                and sq_done < ts_ms - 500
            ):
                sq_done = ts_ms

            if f_ms is not None and s_ms <= f_ms <= sq_done + 500:
                # Cross-check against abandoned Attempt-1 SQLite span poisoning (disconnect/retry or merged turns):
                # 1. If SQLite claims reasoning started first while response produced 0 reasoning tokens and resp_id
                #    does not match raw_rid, reject stale span so Rollout Candidate 2 can provide clean timing.
                # 2. If rollout_first_item_ms is valid and SQLite's f_ms is >15s earlier while resp_id doesn't match, reject.
                rl_fi_chk = _safe_finite_int(raw.get("rollout_first_item_ms"))
                sq_rid_matches = bool(raw_rid and (sq_span.get("resp_id") or "") == raw_rid)
                stale_sq_retry = (
                    (not sq_rid_matches and reas_t == 0 and sq_fi_type == "reasoning")
                    or (
                        not sq_rid_matches
                        and rl_fi_chk is not None
                        and s_ms <= rl_fi_chk <= ts_ms
                        and (rl_fi_chk - f_ms) > 15_000
                    )
                )
                if not stale_sq_retry:
                    send_ms = s_ms
                    done_ms = sq_done
                    first_item_ms = f_ms
                    first_item_type = sq_fi_type
                    if fm_ms_raw is not None and s_ms <= fm_ms_raw <= done_ms + 500:
                        first_msg_ms = fm_ms_raw
                    thinking_ms = eff_reas_ms
                    timing_source = "sqlite_log"

    # Candidate 2: Rollout plaintext fallback (only used when SQLite exact span unavailable; never for compaction!)
    if not is_compaction and timing_source == "none":
        prev_b = _safe_finite_int(raw.get("prev_boundary_ms"))
        rf_ms = _safe_finite_int(raw.get("rollout_first_item_ms"))
        # Tighten idle guard when boundary came from previous turn rather than explicit user/tool event
        max_gap = 180_000 if raw.get("prev_boundary_kind") == "prev_turn" else 600_000
        if prev_b is not None and 0 < ts_ms - prev_b <= max_gap:
            send_ms = prev_b
            done_ms = ts_ms
            d_cand = _safe_finite_int(raw.get("rollout_last_item_done_ms"))
            rm_ms = _safe_finite_int(raw.get("rollout_first_msg_ms"))
            thinking_ms = max(0, _safe_int(raw.get("rollout_reasoning_ms"), 0))
            if rf_ms is not None and prev_b <= rf_ms <= ts_ms:
                first_item_ms = rf_ms
                first_item_type = _clean_str(raw.get("rollout_first_item_type") or "", 32)
                timing_source = "rollout"
            if rm_ms is not None and prev_b <= rm_ms <= ts_ms:
                first_msg_ms = rm_ms
            if d_cand is not None and prev_b <= d_cand <= ts_ms:
                done_ms = d_cand
            if first_item_ms is not None and done_ms <= first_item_ms and ts_ms > first_item_ms:
                done_ms = ts_ms
            is_stale_reas_done = (
                first_item_ms is not None
                and first_item_type == "reasoning"
                and (
                    done_ms <= first_item_ms + thinking_ms + 50
                    or (first_msg_ms is not None and done_ms < first_msg_ms)
                )
            )
            if (
                (
                    (((not has_tc and not has_msg) or is_stale_reas_done) and (rm_ms is None or done_ms <= rm_ms + 500))
                    or is_trailing_reas_done
                )
                and ans_t >= 20
                and done_ms < ts_ms - 500
            ):
                done_ms = ts_ms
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
            if ttft_ms > 0 and tt_answer_ms < ttft_ms:
                tt_answer_ms = ttft_ms
            if tt_answer_ms > duration_ms:
                tt_answer_ms = duration_ms
        if thinking_ms > duration_ms:
            thinking_ms = duration_ms

    # Decode speed calculation with compaction, short-tail, buffered-reasoning, and sanity-cap guards
    if not is_compaction and out_t > 0 and duration_ms > 0:
        if ttft_ms > 0 and duration_ms > ttft_ms:
            decode_ms = duration_ms - ttft_ms
            is_buffered_reasoning = (
                decode_ms < BUFFERED_REASONING_MAX_DECODE_MS
                and first_item_type == "reasoning"
                and reas_t > 0
                and reas_t * 20 >= out_t * 3
                and (
                    thinking_ms <= BUFFERED_REASONING_FLUSH_MS
                    or reas_t * 1000 > thinking_ms * BUFFERED_REASONING_BURST_TPS
                )
            )
            is_buffered_burst = (
                ttft_ms * 100 >= duration_ms * MAX_TTFT_RATIO_PCT
                or (
                    decode_ms < BUFFERED_BURST_MAX_DECODE_MS
                    and ttft_ms * 100 >= duration_ms * BUFFERED_BURST_TTFT_RATIO_PCT
                )
                or (
                    first_item_type == "reasoning"
                    and reas_t > 0
                    and thinking_ms <= BUFFERED_REASONING_FLUSH_MS
                    and ttft_ms * 100 >= duration_ms * BUFFERED_REAS_TTFT_RATIO_PCT
                    and (decode_ms < BUFFERED_BURST_MAX_DECODE_MS or ttft_ms >= BUFFERED_STALL_MIN_TTFT_MS)
                )
            )
            is_impossible_reas = (reas_t == 0 and first_item_type == "reasoning")
            is_hung_stall = (
                decode_ms >= HUNG_DECODE_MIN_MS
                and out_t * 1000.0 < HUNG_DECODE_MAX_TPS * decode_ms
            )
            if (
                not is_aborted
                and not is_impossible_reas
                and not is_hung_stall
                and decode_ms >= MIN_STEADY_DECODE_MS
                and out_t >= MIN_STEADY_DECODE_TOKENS
                and not is_buffered_reasoning
                and not is_buffered_burst
            ):
                cand_sp = round(out_t / (decode_ms / 1000.0), 1)
                if cand_sp <= MAX_DECODE_SPEED_TPS:
                    speed = cand_sp
                    speed_kind = "decode"
                elif duration_ms >= 500:
                    e2e_sp = round(out_t / (duration_ms / 1000.0), 1)
                    if e2e_sp <= MAX_DECODE_SPEED_TPS:
                        speed = e2e_sp
                        speed_kind = "e2e"
            elif duration_ms >= 500:
                e2e_sp = round(out_t / (duration_ms / 1000.0), 1)
                if e2e_sp <= MAX_DECODE_SPEED_TPS:
                    speed = e2e_sp
                    speed_kind = "e2e"
        elif duration_ms >= 1000 and out_t >= 30:
            lb_sp = round(out_t / (duration_ms / 1000.0), 1)
            if lb_sp <= MAX_DECODE_SPEED_TPS:
                speed = lb_sp
                speed_kind = "e2e_lower_bound"

    call_kind = (
        "tool"
        if (raw.get("has_tool_call") and not raw.get("has_message"))
        else ("mixed" if raw.get("has_tool_call") else "message")
    )
    model_name = sys.intern(_clean_str(raw.get("model") or "unknown", 128))
    raw_model = sys.intern(_clean_str(raw.get("raw_model") or model_name, 128))
    cost = estimate_cost(model_name, inp_total, cr, cw, out_t, service_tier=service_tier, ts_ms=ts_ms)
    cache_hit = round(cr / inp_total, 4) if inp_total > 0 else 0.0

    # Local thread ID preserved for session grouping inside this loopback-only plugin
    tid = sys.intern(_clean_str(raw.get("thread_id") or "", 96))
    eff_source_id = sys.intern(_clean_str(source_id or raw.get("source_id") or "primary", 32) or "primary")
    return {
        "session_id": tid,
        "source_id": eff_source_id,
        "step": _safe_int(raw.get("step"), 0),
        "response_id": _clean_str(raw.get("response_id") or "", 96),
        "ts": round(ts_ms / 1000.0, 3),
        "ts_ms": ts_ms,
        "time": time_str,
        "day": day_str,
        "model": model_name,
        "raw_model": raw_model,
        "effort": sys.intern(effort),
        "service_tier": sys.intern(service_tier),
        "originator": sys.intern(_clean_str(raw.get("originator") or "Codex", 64)),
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
        "speed_kind": sys.intern(speed_kind),
        "timing_source": sys.intern(timing_source),
        "first_item_type": sys.intern(first_item_type),
        "call_kind": sys.intern(call_kind),
        "is_aborted": is_aborted,
    }


def _relative_cache_key(path: Path, codex_home: Path, *, codex_home_resolved: Path | None = None) -> str:
    """Key rollout cache without storing $HOME or OS usernames on disk (avoiding repeated realpath syscalls)."""
    try:
        return path.relative_to(codex_home).as_posix()
    except ValueError:
        pass
    try:
        base = codex_home_resolved if codex_home_resolved is not None else codex_home.resolve()
        return path.resolve().relative_to(base).as_posix()
    except (OSError, ValueError):
        return "ext:" + hashlib.sha256(str(path).encode("utf-8", "replace")).hexdigest()[:24]


def _source_cache_key(
    source_id: str,
    path: Path,
    source_home: Path,
    *,
    home_resolved: Path | None = None,
) -> str:
    rel = _relative_cache_key(path, source_home, codex_home_resolved=home_resolved)
    if not source_id or source_id == "primary":
        return rel
    return f"src/{source_id}/{rel}"


def _key_source_id(key: str) -> str:
    if key.startswith("src/"):
        parts = key.split("/", 2)
        if len(parts) == 3 and parts[1]:
            return parts[1]
    return "primary"


def _key_rel_within_source(key: str) -> str:
    if key.startswith("src/"):
        parts = key.split("/", 2)
        if len(parts) == 3:
            return parts[2]
    return key


def _is_archived_key(key: str) -> bool:
    return _key_rel_within_source(key).startswith("archived_sessions/")


def _is_strict_int(v: Any) -> bool:
    return type(v) is int


def _is_valid_cached_raw_record(rec: Any) -> bool:
    if not (
        isinstance(rec, dict)
        and _is_strict_int(rec.get("ts_ms"))
        and isinstance(rec.get("model"), str)
        and _is_strict_int(rec.get("output"))
        and _is_strict_int(rec.get("input_total"))
    ):
        return False
    iids = rec.get("item_ids")
    if iids is not None and (not isinstance(iids, list) or not all(isinstance(x, str) for x in iids)):
        return False
    return True


def _zst_shard_month(rel_key: str) -> str:
    inner = _key_rel_within_source(rel_key)
    is_jsonl = inner.endswith(".jsonl") or rel_key.startswith("jsonl-")
    prefix = "jsonl-" if is_jsonl else ""
    m = _RE_ROLLOUT_MONTH.search(inner)
    if m:
        half = ""
        if is_jsonl and m.group(3):
            day_i = int(m.group(3))
            half = "a" if day_i <= 15 else "b"
        elif is_jsonl:
            # Preserve existing jsonl-YYYY-MMa/b suffix when called on a shard filename
            tail = inner[m.end() : m.end() + 1]
            if tail in ("a", "b"):
                half = tail
        cand = f"{prefix}{m.group(1)}-{m.group(2)}{half}"
    else:
        cand = f"{prefix}other"
    return cand if _RE_VALID_SHARD_MONTH.match(cand) else f"{prefix}other"


def _pack_raw_records(recs: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """Pack raw rollout record dicts into compact lossless positional tuples (~7x lower RAM, no repeated keys)."""
    return [
        (
            sys.intern(_clean_str(r.get("thread_id", ""), 96)),
            _safe_int(r.get("step"), 0),
            _safe_int(r.get("ts_ms"), 0),
            _clean_str(r.get("response_id", ""), 96),
            sys.intern(_clean_str(r.get("raw_model", ""), 128)),
            sys.intern(_clean_str(r.get("model", "unknown"), 128)),
            sys.intern(_clean_str(r.get("effort", ""), 32)),
            sys.intern(_clean_str(r.get("service_tier", ""), 32)),
            sys.intern(_clean_str(r.get("originator", "Codex"), 64)),
            _safe_int(r.get("input_total"), 0),
            _safe_int(r.get("cache_read"), 0),
            _safe_int(r.get("cache_write"), 0),
            _safe_int(r.get("output"), 0),
            _safe_int(r.get("reasoning_tokens"), 0),
            _safe_finite_int(r.get("prev_boundary_ms")),
            sys.intern(_clean_str(r.get("prev_boundary_kind", ""), 48)),
            _safe_finite_int(r.get("rollout_first_item_ms")),
            sys.intern(_clean_str(r.get("rollout_first_item_type", ""), 32)),
            _safe_finite_int(r.get("rollout_first_msg_ms")),
            _safe_int(r.get("rollout_reasoning_ms"), 0),
            _safe_finite_int(r.get("rollout_last_item_done_ms")),
            (1 if r.get("has_tool_call") else 0)
            | (2 if r.get("has_message") else 0)
            | (4 if r.get("is_compaction") else 0)
            | (
                8
                if (
                    r.get("trailing_reasoning")
                    if "trailing_reasoning" in r
                    else bool(
                        (iids := r.get("item_ids") or ())
                        and isinstance(iids, (tuple, list))
                        and 0 < len(iids) < 24
                        and isinstance(iids[-1], str)
                        and iids[-1].startswith("rs_")
                    )
                )
                else 0
            )
            | (16 if r.get("is_aborted") else 0),
            tuple(x for x in (r.get("item_ids") or ()) if isinstance(x, str) and x)[:24],
        )
        for r in recs
    ]


_SORT_TS_STEP = operator.itemgetter("ts_ms", "step")


def _validate_packed_rows(
    rows: Any,
    str_cache: dict[str, str] | None = None,
) -> list[tuple[Any, ...]] | None:
    """Validate and intern compact packed rows directly into low-RAM tuples (inline fast ASCII + shared memo)."""
    if type(rows) is not list:
        return None
    out: list[tuple[Any, ...]] = []
    out_append = out.append
    intern = sys.intern
    clean_s = _clean_str
    safe_i = _safe_int
    safe_fi = _safe_finite_int
    sc = str_cache if str_cache is not None else {}
    sc_get = sc.get

    def _intern_slow(val: Any, max_len: int) -> str:
        if type(val) is str:
            s = val if len(val) <= max_len else val[:max_len]
            if not s.isascii():
                s = clean_s(s, max_len)
            s = intern(s)
            if len(val) <= max_len and len(sc) < 8192:
                sc[val] = s
            return s
        return intern(clean_s(val, max_len))

    for row in rows:
        t_row = type(row)
        if (t_row is not list and t_row is not tuple) or len(row) != 23:
            return None
        ts_ms = row[2]
        model = row[5]
        inp = row[9]
        out_t = row[12]
        if not (type(ts_ms) is int and type(model) is str and type(inp) is int and type(out_t) is int):
            return None
        r0 = row[0]
        if type(r0) is str:
            s0 = sc_get(r0)
            if s0 is None:
                s0 = _intern_slow(r0, 96)
        else:
            s0 = _intern_slow(r0, 96)
        r3 = row[3]
        if r3 == "":
            resp_id = ""
        elif type(r3) is str and len(r3) <= 96 and r3.isascii():
            resp_id = r3
        else:
            resp_id = clean_s(r3, 96)
        r4 = row[4]
        if type(r4) is str:
            s4 = sc_get(r4)
            if s4 is None:
                s4 = _intern_slow(r4, 128)
        else:
            s4 = _intern_slow(r4, 128)
        s5 = sc_get(model)
        if s5 is None:
            s5 = _intern_slow(model, 128)
        r6 = row[6]
        if r6 == "":
            s6 = ""
        elif type(r6) is str:
            s6 = sc_get(r6)
            if s6 is None:
                s6 = _intern_slow(r6, 32)
        else:
            s6 = _intern_slow(r6, 32)
        r7 = row[7]
        if r7 == "":
            s7 = ""
        elif type(r7) is str:
            s7 = sc_get(r7)
            if s7 is None:
                s7 = _intern_slow(r7, 32)
        else:
            s7 = _intern_slow(r7, 32)
        r8 = row[8]
        if type(r8) is str:
            s8 = sc_get(r8)
            if s8 is None:
                s8 = _intern_slow(r8, 64)
        else:
            s8 = _intern_slow(r8, 64)
        r15 = row[15]
        if r15 == "":
            s15 = ""
        elif type(r15) is str:
            s15 = sc_get(r15)
            if s15 is None:
                s15 = _intern_slow(r15, 48)
        else:
            s15 = _intern_slow(r15, 48)
        r17 = row[17]
        if r17 == "":
            s17 = ""
        elif type(r17) is str:
            s17 = sc_get(r17)
            if s17 is None:
                s17 = _intern_slow(r17, 32)
        else:
            s17 = _intern_slow(r17, 32)

        r1 = row[1]
        r10 = row[10]
        r11 = row[11]
        r13 = row[13]
        r14 = row[14]
        r16 = row[16]
        r18 = row[18]
        r19 = row[19]
        r20 = row[20]
        r21 = row[21]
        flags = r21 if type(r21) is int else 0
        raw_iids = row[22]
        if raw_iids:
            if type(raw_iids) is list or type(raw_iids) is tuple:
                iids = tuple(x for x in raw_iids if type(x) is str and x)[:24]
            else:
                iids = ()
        else:
            iids = ()
        out_append(
            (
                s0,
                r1 if type(r1) is int else safe_i(r1, 0),
                ts_ms,
                resp_id,
                s4,
                s5,
                s6,
                s7,
                s8,
                inp,
                r10 if type(r10) is int else safe_i(r10, 0),
                r11 if type(r11) is int else safe_i(r11, 0),
                out_t,
                r13 if type(r13) is int else safe_i(r13, 0),
                r14 if (r14 is None or type(r14) is int) else safe_fi(r14),
                s15,
                r16 if (r16 is None or type(r16) is int) else safe_fi(r16),
                s17,
                r18 if (r18 is None or type(r18) is int) else safe_fi(r18),
                r19 if type(r19) is int else safe_i(r19, 0),
                r20 if (r20 is None or type(r20) is int) else safe_fi(r20),
                flags,
                iids,
            )
        )
    return out


def _materialize_display_record(r: dict[str, Any], tz_sig: tuple[Any, ...] | None = None) -> dict[str, Any]:
    """Hydrate lazy display-only fields (time, ts, cache_hit, speed, rounded cost) for paginated rows."""
    if r.get("time"):
        return r
    ts_ms = r["ts_ms"]
    time_str, day_str = _format_local_ts_day(ts_ms, tz_sig)
    inp_total = r["input_total"]
    cr = r["cache_read"]
    out_t = r["output"]
    dur = r["duration_ms"]
    dec = r["decode_ms"]
    sk = r["speed_kind"]
    sp = 0.0
    if out_t > 0:
        if sk == "decode" and dec > 0:
            sp = round(out_t / (dec / 1000.0), 1)
        elif (sk == "e2e" or sk == "e2e_lower_bound") and dur > 0:
            sp = round(out_t / (dur / 1000.0), 1)
    c = r["cost"]
    r["time"] = time_str
    r["day"] = day_str
    r["ts"] = round(ts_ms / 1000.0, 3)
    r["cache_hit"] = round(cr / inp_total, 4) if inp_total > 0 else 0.0
    r["speed"] = sp
    if c is not None:
        r["cost"] = round(c, 6)
    return r


_HIST_SPEED_KINDS: tuple[str, ...] = ("none", "decode", "e2e", "e2e_lower_bound")
_HIST_TIMING_SOURCES: tuple[str, ...] = ("none", "rollout", "rollout_dur_only", "sqlite_log")
_HIST_CALL_KINDS: tuple[str, ...] = ("message", "tool", "mixed")
_MAX_U32 = 0xFFFFFFFF
_MIN_I32 = -2_147_483_648
_MAX_I32 = 2_147_483_647
_MIN_I64 = -(1 << 63)
_MAX_I64 = (1 << 63) - 1


def _hash64_str(s: str) -> int:
    # Pure C in-process 64-bit hash (never persisted; exact string equality verified on every hit)
    return hash(s) & 0xFFFFFFFFFFFFFFFF


def _hash64_fp(ts_ms: int, model: str, inp: int, cr: int, out_t: int, reas_t: int) -> int:
    # Pure C in-process 64-bit hash (never persisted; exact 6-field equality verified on every hit)
    return hash((ts_ms, model, inp, cr, out_t, reas_t)) & 0xFFFFFFFFFFFFFFFF


def _bisect_u64_contains(arr: array, val: int) -> bool:
    if not arr:
        return False
    i = bisect.bisect_left(arr, val)
    return i < len(arr) and arr[i] == val


class HistColumnStore:
    """Ultra-compact C-contiguous columnar store for immutable (>15d) historical Codex records.

    Replaces ~900K 33-key Python dicts (~1.4 GB + heavy GC pressure) with stdlib `array.array`
    columns (~100 MB, zero GC-tracked per-row objects, native C bisect, and O(limit) row materialization).
    """

    __slots__ = (
        "sources", "_src_map",
        "sessions", "_sess_map",
        "days", "_day_map",
        "models", "_mod_map",
        "raw_models", "_rmod_map",
        "efforts", "_eff_map",
        "tiers", "_tier_map",
        "originators", "_orig_map",
        "first_items", "_fi_map",
        "ts_ms", "step", "src_i", "sess_i", "day_i", "mod_i", "rmod_i",
        "eff_i", "tier_i", "orig_i", "fi_i", "flags",
        "inp", "cr", "cw", "out", "reas", "cost",
        "ttft", "tt_ans", "think", "dur", "dec",
        "rid_buf", "rid_off",
        "rid_hashes", "fp_hashes",
        "_last_ts", "_last_step", "_needs_sort",
        "_cap", "_len", "_rid_chunks", "_rid_bytes",
    )

    def __init__(self, capacity: int = 0) -> None:
        self.sources: list[str] = []
        self._src_map: dict[str, int] = {}
        self.sessions: list[str] = []
        self._sess_map: dict[str, int] = {}
        self.days: list[str] = []
        self._day_map: dict[str, int] = {}
        self.models: list[str] = []
        self._mod_map: dict[str, int] = {}
        self.raw_models: list[str] = []
        self._rmod_map: dict[str, int] = {}
        self.efforts: list[str] = [""]
        self._eff_map: dict[str, int] = {"": 0}
        self.tiers: list[str] = [""]
        self._tier_map: dict[str, int] = {"": 0}
        self.originators: list[str] = ["Codex"]
        self._orig_map: dict[str, int] = {"Codex": 0}
        self.first_items: list[str] = [""]
        self._fi_map: dict[str, int] = {"": 0}

        cap = max(0, int(capacity))
        self._cap = cap
        self._len = 0
        if cap > 0:
            self.ts_ms = array("q", [0]) * cap
            self.step = array("i", [0]) * cap
            self.src_i = array("H", [0]) * cap
            self.sess_i = array("I", [0]) * cap
            self.day_i = array("H", [0]) * cap
            self.mod_i = array("H", [0]) * cap
            self.rmod_i = array("H", [0]) * cap
            self.eff_i = array("B", [0]) * cap
            self.tier_i = array("B", [0]) * cap
            self.orig_i = array("H", [0]) * cap
            self.fi_i = array("B", [0]) * cap
            self.flags = array("B", [0]) * cap

            self.inp = array("q", [0]) * cap
            self.cr = array("q", [0]) * cap
            self.cw = array("q", [0]) * cap
            self.out = array("q", [0]) * cap
            self.reas = array("q", [0]) * cap
            self.cost = array("d", [0.0]) * cap

            self.ttft = array("I", [0]) * cap
            self.tt_ans = array("I", [0]) * cap
            self.think = array("I", [0]) * cap
            self.dur = array("I", [0]) * cap
            self.dec = array("I", [0]) * cap
            self.rid_off = array("I", [0]) * (cap + 1)
        else:
            self.ts_ms = array("q")
            self.step = array("i")
            self.src_i = array("H")
            self.sess_i = array("I")
            self.day_i = array("H")
            self.mod_i = array("H")
            self.rmod_i = array("H")
            self.eff_i = array("B")
            self.tier_i = array("B")
            self.orig_i = array("H")
            self.fi_i = array("B")
            self.flags = array("B")

            self.inp = array("q")
            self.cr = array("q")
            self.cw = array("q")
            self.out = array("q")
            self.reas = array("q")
            self.cost = array("d")

            self.ttft = array("I")
            self.tt_ans = array("I")
            self.think = array("I")
            self.dur = array("I")
            self.dec = array("I")
            self.rid_off = array("I", [0])

        self.rid_buf = bytearray()
        self._rid_chunks: list[bytes] = []
        self._rid_bytes = 0
        self.rid_hashes = array("Q")
        self.fp_hashes = array("Q")
        self._last_ts = -1
        self._last_step = -1
        self._needs_sort = False

    def __len__(self) -> int:
        return self._len

    @staticmethod
    def _intern(table: list[str], mapping: dict[str, int], val: str, max_idx: int) -> int:
        idx = mapping.get(val)
        if idx is not None:
            return idx
        idx = len(table)
        if idx > max_idx:
            return 0
        s = sys.intern(val)
        table.append(s)
        mapping[s] = idx
        return idx

    def _matches_fp_at(self, idx: int, ts_ms: int, mod_i: int, inp: int, cr: int, out_t: int, reas_t: int) -> bool:
        return (
            self.ts_ms[idx] == ts_ms
            and self.mod_i[idx] == mod_i
            and self.inp[idx] == inp
            and self.cr[idx] == cr
            and self.out[idx] == out_t
            and self.reas[idx] == reas_t
        )

    def append_packed_rows(
        self,
        rows: list[tuple[Any, ...]] | tuple[tuple[Any, ...], ...],
        tz_sig: tuple[Any, ...],
        source_id: str,
        seen_rids: set[str],
        seen_fp_map: dict[int, int | list[int]],
        *,
        tier_cache: dict[str, str],
        eff_cache: dict[str, str],
        price_cache: dict[tuple[str, str], tuple[float, float, float, float, float] | None],
    ) -> None:
        """Ingest validated 23-tuples directly into columnar arrays with zero per-row dict allocation."""
        if not rows:
            return
        global _TS_SLOT_CACHE_TZ
        if tz_sig != _TS_SLOT_CACHE_TZ:
            _TS_SLOT_CACHE.clear()
            _TS_SLOT_CACHE_TZ = tz_sig

        src_idx = self._intern(self.sources, self._src_map, source_id or "primary", 65535)
        slot_cache = _TS_SLOT_CACHE
        slot_get = slot_cache.get
        max_speed = MAX_DECODE_SPEED_TPS
        min_dec_ms = MIN_STEADY_DECODE_MS
        min_dec_tok = MIN_STEADY_DECODE_TOKENS
        buf_max_dec = BUFFERED_REASONING_MAX_DECODE_MS
        buf_flush_ms = BUFFERED_REASONING_FLUSH_MS
        buf_burst_tps = BUFFERED_REASONING_BURST_TPS
        max_ttft_pct = MAX_TTFT_RATIO_PCT
        buf_burst_dec = BUFFERED_BURST_MAX_DECODE_MS
        buf_burst_pct = BUFFERED_BURST_TTFT_RATIO_PCT
        buf_reas_pct = BUFFERED_REAS_TTFT_RATIO_PCT
        buf_stall_ttft = BUFFERED_STALL_MIN_TTFT_MS
        san_tier = _sanitize_tier
        san_eff = _sanitize_effort
        res_pm = _resolve_price_mult
        fmt_ts_day = _format_local_ts_day
        nan = math.nan

        ts_a = self.ts_ms
        step_a = self.step
        src_a = self.src_i
        sess_a = self.sess_i
        day_a = self.day_i
        mod_a = self.mod_i
        rmod_a = self.rmod_i
        eff_a = self.eff_i
        tier_a = self.tier_i
        orig_a = self.orig_i
        fi_a = self.fi_i
        flg_a = self.flags
        inp_a = self.inp
        cr_a = self.cr
        cw_a = self.cw
        out_a = self.out
        reas_a = self.reas
        cost_a = self.cost
        ttft_a = self.ttft
        tta_a = self.tt_ans
        thk_a = self.think
        dur_a = self.dur
        dec_a = self.dec
        rid_off_a = self.rid_off
        rid_chunks_app = self._rid_chunks.append
        rid_bytes = self._rid_bytes
        cap = self._cap

        sess_tbl, sess_map = self.sessions, self._sess_map
        day_tbl, day_map = self.days, self._day_map
        mod_tbl, mod_map = self.models, self._mod_map
        rmod_tbl, rmod_map = self.raw_models, self._rmod_map
        eff_tbl, eff_map = self.efforts, self._eff_map
        tier_tbl, tier_map = self.tiers, self._tier_map
        orig_tbl, orig_map = self.originators, self._orig_map
        fi_tbl, fi_map = self.first_items, self._fi_map
        intern_fn = self._intern

        last_slot = -1
        last_day_str = ""
        last_day_idx = 0
        last_sess_str: str | None = None
        last_sess_idx = 0
        last_ts = self._last_ts
        last_step = self._last_step
        needs_sort = self._needs_sort
        cur_n = self._len
        rids_add = seen_rids.add
        h64_fp = _hash64_fp

        for row in rows:
            ts_ms: int = row[2]
            if ts_ms < _MIN_I64:
                ts_ms = _MIN_I64
            elif ts_ms > _MAX_I64:
                ts_ms = _MAX_I64
            out_t = row[12]
            if out_t < 0:
                out_t = 0
            elif out_t > _MAX_I64:
                out_t = _MAX_I64
            reas_t = row[13]
            if reas_t < 0:
                reas_t = 0
            elif reas_t > out_t:
                reas_t = out_t
            inp_total = row[9]
            if inp_total < 0:
                inp_total = 0
            elif inp_total > _MAX_I64:
                inp_total = _MAX_I64
            cr = row[10]
            if cr < 0:
                cr = 0
            elif cr > inp_total:
                cr = inp_total
            cw = row[11]
            if cw < 0:
                cw = 0
            elif cw > _MAX_I64:
                cw = _MAX_I64

            model_name = row[5] or "unknown"
            m_idx = mod_map.get(model_name)
            if m_idx is None:
                m_idx = intern_fn(mod_tbl, mod_map, model_name, 65535)

            rid = row[3]
            if rid:
                if rid in seen_rids:
                    continue
                rids_add(rid)
            else:
                fp_h = h64_fp(ts_ms, model_name, inp_total, cr, out_t, reas_t)
                prev_fp = seen_fp_map.get(fp_h)
                if prev_fp is not None:
                    if type(prev_fp) is int:
                        if self._matches_fp_at(prev_fp, ts_ms, m_idx, inp_total, cr, out_t, reas_t):
                            continue
                        seen_fp_map[fp_h] = [prev_fp, cur_n]
                    else:
                        dup = False
                        for pidx in prev_fp:
                            if self._matches_fp_at(pidx, ts_ms, m_idx, inp_total, cr, out_t, reas_t):
                                dup = True
                                break
                        if dup:
                            continue
                        prev_fp.append(cur_n)
                else:
                    seen_fp_map[fp_h] = cur_n

            sec = ts_ms // 1000
            if MIN_VALID_TS_SEC <= sec <= MAX_VALID_TS_SEC:
                slot = sec // 900
                if slot == last_slot:
                    d_idx = last_day_idx
                else:
                    ent = slot_get(slot)
                    if ent is None:
                        _, day_str = fmt_ts_day(ts_ms, tz_sig)
                        ent = slot_get(slot)
                    else:
                        day_str = ent[0]
                    if day_str != last_day_str:
                        di = day_map.get(day_str)
                        if di is None:
                            di = intern_fn(day_tbl, day_map, day_str, 65535)
                        last_day_str = day_str
                        last_day_idx = di
                    if ent is not None:
                        last_slot = slot
                    d_idx = last_day_idx
            else:
                _, day_str = fmt_ts_day(ts_ms, tz_sig)
                di = day_map.get(day_str)
                if di is None:
                    di = intern_fn(day_tbl, day_map, day_str, 65535)
                d_idx = di

            raw_tier = row[7]
            if raw_tier == "":
                service_tier = ""
                t_idx = 0
            else:
                service_tier = tier_cache.get(raw_tier)
                if service_tier is None:
                    service_tier = san_tier(raw_tier)
                    tier_cache[raw_tier] = service_tier
                t_idx = tier_map.get(service_tier)
                if t_idx is None:
                    t_idx = intern_fn(tier_tbl, tier_map, service_tier, 255)

            raw_eff = row[6]
            if raw_eff == "":
                e_idx = 0
            else:
                effort = eff_cache.get(raw_eff)
                if effort is None:
                    effort = san_eff(raw_eff)
                    eff_cache[raw_eff] = effort
                e_idx = eff_map.get(effort)
                if e_idx is None:
                    e_idx = intern_fn(eff_tbl, eff_map, effort, 255)

            rflags: int = row[21]
            has_tc = bool(rflags & 1)
            has_msg = bool(rflags & 2)
            is_compaction = bool(rflags & 4)
            is_aborted = bool(rflags & 16)
            ans_t = out_t - reas_t

            send_ms: int | None = None
            first_item_ms: int | None = None
            first_item_type = ""
            first_msg_ms: int | None = None
            thinking_ms = 0
            done_ms = ts_ms
            tsrc_code = 0  # 0=none, 1=rollout, 2=rollout_dur_only, 3=sqlite_log

            prev_b = row[14]
            if not is_compaction and prev_b is not None:
                max_gap = 180_000 if row[15] == "prev_turn" else 600_000
                gap = ts_ms - prev_b
                if 0 < gap <= max_gap:
                    send_ms = prev_b
                    d_cand = row[20]
                    rm_ms = row[18]
                    rf_ms = row[16]
                    r_ms = row[19]
                    thinking_ms = r_ms if r_ms > 0 else 0
                    if rf_ms is not None and prev_b <= rf_ms <= ts_ms:
                        first_item_ms = rf_ms
                        first_item_type = row[17]
                        tsrc_code = 1
                    if rm_ms is not None and prev_b <= rm_ms <= ts_ms:
                        first_msg_ms = rm_ms
                    if d_cand is not None and prev_b <= d_cand <= ts_ms:
                        done_ms = d_cand
                    if first_item_ms is not None and done_ms <= first_item_ms and ts_ms > first_item_ms:
                        done_ms = ts_ms
                    is_stale_reas_done = (
                        first_item_ms is not None
                        and first_item_type == "reasoning"
                        and (
                            done_ms <= first_item_ms + thinking_ms + 50
                            or (first_msg_ms is not None and done_ms < first_msg_ms)
                        )
                    )
                    row_iids = row[22]
                    has_trailing_reas = bool(rflags & 8) or (
                        isinstance(row_iids, (tuple, list))
                        and 0 < len(row_iids) < 24
                        and isinstance(row_iids[-1], str)
                        and row_iids[-1].startswith("rs_")
                    )
                    is_trailing_reas_done = bool(has_trailing_reas and (not has_tc or bool(row[3])))
                    if (
                        (
                            (((not has_tc and not has_msg) or is_stale_reas_done) and (rm_ms is None or done_ms <= rm_ms + 500))
                            or is_trailing_reas_done
                        )
                        and ans_t >= 20
                        and done_ms < ts_ms - 500
                    ):
                        done_ms = ts_ms
                    if tsrc_code == 0:
                        tsrc_code = 2

            ttft_ms = 0
            tt_answer_ms = 0
            duration_ms = 0
            decode_ms = 0
            sk_code = 0  # 0=none, 1=decode, 2=e2e, 3=e2e_lower_bound

            if send_ms is not None and done_ms >= send_ms:
                duration_ms = done_ms - send_ms
                if duration_ms < 1:
                    duration_ms = 1
                if first_item_ms is not None and first_item_ms >= send_ms:
                    ttft_ms = first_item_ms - send_ms
                    if ttft_ms > duration_ms:
                        duration_ms = ttft_ms
                if first_msg_ms is not None and first_msg_ms >= send_ms:
                    tt_answer_ms = first_msg_ms - send_ms
                    if ttft_ms > 0 and tt_answer_ms < ttft_ms:
                        tt_answer_ms = ttft_ms
                    if tt_answer_ms > duration_ms:
                        tt_answer_ms = duration_ms
                if thinking_ms > duration_ms:
                    thinking_ms = duration_ms

            if not is_compaction and out_t > 0 and duration_ms > 0:
                if ttft_ms > 0 and duration_ms > ttft_ms:
                    decode_ms = duration_ms - ttft_ms
                    is_buf_reas = (
                        decode_ms < buf_max_dec
                        and first_item_type == "reasoning"
                        and reas_t > 0
                        and reas_t * 20 >= out_t * 3
                        and (thinking_ms <= buf_flush_ms or reas_t * 1000 > thinking_ms * buf_burst_tps)
                    )
                    is_buf_burst = (
                        ttft_ms * 100 >= duration_ms * max_ttft_pct
                        or (decode_ms < buf_burst_dec and ttft_ms * 100 >= duration_ms * buf_burst_pct)
                        or (
                            first_item_type == "reasoning"
                            and reas_t > 0
                            and thinking_ms <= buf_flush_ms
                            and ttft_ms * 100 >= duration_ms * buf_reas_pct
                            and (decode_ms < buf_burst_dec or ttft_ms >= buf_stall_ttft)
                        )
                    )
                    is_impossible_reas = (reas_t == 0 and first_item_type == "reasoning")
                    is_hung_stall = (
                        decode_ms >= HUNG_DECODE_MIN_MS
                        and out_t * 1000.0 < HUNG_DECODE_MAX_TPS * decode_ms
                    )
                    if (
                        not is_aborted
                        and not is_impossible_reas
                        and not is_hung_stall
                        and decode_ms >= min_dec_ms
                        and out_t >= min_dec_tok
                        and not is_buf_reas
                        and not is_buf_burst
                    ):
                        if out_t * 1000.0 <= max_speed * decode_ms or round(out_t / (decode_ms / 1000.0), 1) <= max_speed:
                            sk_code = 1
                        elif duration_ms >= 500 and (
                            out_t * 1000.0 <= max_speed * duration_ms or round(out_t / (duration_ms / 1000.0), 1) <= max_speed
                        ):
                            sk_code = 2
                    elif duration_ms >= 500:
                        if out_t * 1000.0 <= max_speed * duration_ms or round(out_t / (duration_ms / 1000.0), 1) <= max_speed:
                            sk_code = 2
                elif duration_ms >= 1000 and out_t >= 30:
                    if out_t * 1000.0 <= max_speed * duration_ms or round(out_t / (duration_ms / 1000.0), 1) <= max_speed:
                        sk_code = 3

            ck_code = 1 if (has_tc and not has_msg) else (2 if has_tc else 0)
            row_flg_byte = (
                sk_code
                | (tsrc_code << 2)
                | (ck_code << 4)
                | (64 if is_aborted else 0)
                | (128 if _is_fast_tier(service_tier) else 0)
            )

            raw_model = row[4] or model_name
            rm_idx = rmod_map.get(raw_model)
            if rm_idx is None:
                rm_idx = intern_fn(rmod_tbl, rmod_map, raw_model, 65535)

            orig_s = row[8] or "Codex"
            o_idx = orig_map.get(orig_s)
            if o_idx is None:
                o_idx = intern_fn(orig_tbl, orig_map, orig_s, 65535)

            if first_item_type == "":
                f_idx = 0
            else:
                f_idx = fi_map.get(first_item_type)
                if f_idx is None:
                    f_idx = intern_fn(fi_tbl, fi_map, first_item_type, 255)

            sess_s = row[0]
            if sess_s == last_sess_str:
                s_idx = last_sess_idx
            else:
                si = sess_map.get(sess_s)
                if si is None:
                    si = intern_fn(sess_tbl, sess_map, sess_s, _MAX_U32)
                last_sess_str = sess_s
                last_sess_idx = si
                s_idx = si

            is_promo_p = ts_ms < int(ULTRAFAST_PROMO_END_TS * 1000)
            pk = (model_name, service_tier, is_promo_p)
            if pk not in price_cache:
                price_cache[pk] = res_pm(model_name, service_tier, ts_sec=(ts_ms / 1000.0) if ts_ms > 0 else None)
            pc = price_cache[pk]
            if pc is None:
                c_val = nan
            else:
                p_in, p_out, p_cr, p_cw, mult = pc
                c_val = ((((inp_total - cr) * p_in) + (cr * p_cr) + (cw * p_cw) + (out_t * p_out)) * 1e-6) * mult

            st_val: int = row[1]
            if st_val < _MIN_I32:
                st_val = _MIN_I32
            elif st_val > _MAX_I32:
                st_val = _MAX_I32

            if ts_ms < last_ts or (ts_ms == last_ts and st_val < last_step):
                needs_sort = True
            last_ts = ts_ms
            last_step = st_val

            if rid:
                rb = rid.encode("utf-8", errors="surrogatepass")
                rid_chunks_app(rb)
                rid_bytes += len(rb)
            if cur_n < cap:
                ts_a[cur_n] = ts_ms
                step_a[cur_n] = st_val
                src_a[cur_n] = src_idx
                sess_a[cur_n] = s_idx
                day_a[cur_n] = d_idx
                mod_a[cur_n] = m_idx
                rmod_a[cur_n] = rm_idx
                eff_a[cur_n] = e_idx
                tier_a[cur_n] = t_idx
                orig_a[cur_n] = o_idx
                fi_a[cur_n] = f_idx
                flg_a[cur_n] = row_flg_byte
                inp_a[cur_n] = inp_total
                cr_a[cur_n] = cr
                cw_a[cur_n] = cw
                out_a[cur_n] = out_t
                reas_a[cur_n] = reas_t
                cost_a[cur_n] = c_val
                ttft_a[cur_n] = ttft_ms if ttft_ms <= _MAX_U32 else _MAX_U32
                tta_a[cur_n] = tt_answer_ms if tt_answer_ms <= _MAX_U32 else _MAX_U32
                thk_a[cur_n] = thinking_ms if thinking_ms <= _MAX_U32 else _MAX_U32
                dur_a[cur_n] = duration_ms if duration_ms <= _MAX_U32 else _MAX_U32
                dec_a[cur_n] = decode_ms if decode_ms <= _MAX_U32 else _MAX_U32
                rid_off_a[cur_n + 1] = rid_bytes
            else:
                ts_a.append(ts_ms)
                step_a.append(st_val)
                src_a.append(src_idx)
                sess_a.append(s_idx)
                day_a.append(d_idx)
                mod_a.append(m_idx)
                rmod_a.append(rm_idx)
                eff_a.append(e_idx)
                tier_a.append(t_idx)
                orig_a.append(o_idx)
                fi_a.append(f_idx)
                flg_a.append(row_flg_byte)
                inp_a.append(inp_total)
                cr_a.append(cr)
                cw_a.append(cw)
                out_a.append(out_t)
                reas_a.append(reas_t)
                cost_a.append(c_val)
                ttft_a.append(ttft_ms if ttft_ms <= _MAX_U32 else _MAX_U32)
                tta_a.append(tt_answer_ms if tt_answer_ms <= _MAX_U32 else _MAX_U32)
                thk_a.append(thinking_ms if thinking_ms <= _MAX_U32 else _MAX_U32)
                dur_a.append(duration_ms if duration_ms <= _MAX_U32 else _MAX_U32)
                dec_a.append(decode_ms if decode_ms <= _MAX_U32 else _MAX_U32)
                rid_off_a.append(rid_bytes)
            cur_n += 1

        self._len = cur_n
        self._rid_bytes = rid_bytes
        self._last_ts = last_ts
        self._last_step = last_step
        self._needs_sort = needs_sort

    def finalize(self, seen_rids: set[str], seen_fp_map: dict[int, int | list[int]]) -> None:
        """Trim excess pre-allocation, sort columnar arrays with zero realloc churn, and seal overlap digests."""
        col_attrs = (
            "ts_ms", "step", "src_i", "sess_i", "day_i", "mod_i", "rmod_i",
            "eff_i", "tier_i", "orig_i", "fi_i", "flags",
            "inp", "cr", "cw", "out", "reas", "cost",
            "ttft", "tt_ans", "think", "dur", "dec",
        )
        n = self._len
        if len(self.ts_ms) > n:
            for attr in col_attrs:
                del getattr(self, attr)[n:]
            del self.rid_off[n + 1 :]
        self._cap = n

        if self._rid_chunks:
            self.rid_buf = bytearray(b"".join(self._rid_chunks))
            self._rid_chunks.clear()

        self.rid_hashes = array("Q", sorted({_hash64_str(r) for r in seen_rids})) if seen_rids else array("Q")
        seen_rids.clear()
        self.fp_hashes = array("Q", sorted(seen_fp_map.keys())) if seen_fp_map else array("Q")
        seen_fp_map.clear()

        if n > 1 and self._needs_sort:
            ts_a = self.ts_ms
            st_a = self.step
            can_pack = n < (1 << 24)
            if can_pack:
                # Verify step fits in 20 unsigned bits and ts_ms >= 0 for fast packed integer Timsort
                for i in range(n):
                    st_v = st_a[i]
                    if st_v < 0 or st_v >= 1_048_576 or ts_a[i] < 0:
                        can_pack = False
                        break
            chunk_sz = 16_384
            if can_pack:
                keys = [(((ts_a[i] << 20) | st_a[i]) << 24) | i for i in range(n)]
                keys.sort()
                order = array("I", [0]) * n
                for s0 in range(0, n, chunk_sz):
                    s1 = s0 + chunk_sz
                    order[s0:s1] = array("I", [k & 0xFFFFFF for k in keys[s0:s1]])
                del keys
            else:
                order = array("I", sorted(range(n), key=lambda i: (ts_a[i], st_a[i])))

            for attr in col_attrs:
                old_a = getattr(self, attr)
                tc = old_a.typecode
                new_a = array(tc, [0.0 if tc == "d" else 0]) * n
                old_get = old_a.__getitem__
                for s0 in range(0, n, chunk_sz):
                    s1 = s0 + chunk_sz
                    new_a[s0:s1] = array(tc, list(map(old_get, order[s0:s1])))
                setattr(self, attr, new_a)
                del old_a

            if self.rid_buf:
                old_buf = self.rid_buf
                old_off = self.rid_off
                new_buf = bytearray(len(old_buf))
                new_off = array("I", [0]) * (n + 1)
                pos = 0
                for j, idx in enumerate(order):
                    a0 = old_off[idx]
                    a1 = old_off[idx + 1]
                    ln = a1 - a0
                    if ln > 0:
                        new_buf[pos : pos + ln] = old_buf[a0:a1]
                        pos += ln
                    new_off[j + 1] = pos
                self.rid_buf = new_buf
                self.rid_off = new_off
                del old_buf, old_off
            else:
                self.rid_off = array("I", [0]) * (n + 1)
            del order
            self._needs_sort = False

        # Re-allocate the small session/table string lists cleanly outside json.loads() pymalloc arenas
        # so zero surviving references pin 256KB temporary shard arenas in RAM.
        if self.sessions:
            fresh_sess = [s.encode("utf-8", errors="surrogatepass").decode("utf-8", errors="surrogatepass") for s in self.sessions]
            self.sessions = fresh_sess
            self._sess_map = {s: idx for idx, s in enumerate(fresh_sess)}

    def get_rid(self, idx: int) -> str:
        a0 = self.rid_off[idx]
        a1 = self.rid_off[idx + 1]
        if a1 <= a0:
            return ""
        return self.rid_buf[a0:a1].decode("utf-8", errors="surrogatepass")

    def materialize_row(self, idx: int, tz_sig: tuple[Any, ...] | None = None) -> dict[str, Any]:
        """Hydrate a single complete 33-key display dict on demand (only called on <=250 paginated rows!)."""
        ts_ms = self.ts_ms[idx]
        time_str, day_str = _format_local_ts_day(ts_ms, tz_sig)
        inp_t = self.inp[idx]
        cr = self.cr[idx]
        cw = self.cw[idx]
        out_t = self.out[idx]
        reas_t = self.reas[idx]
        flg = self.flags[idx]
        sk = _HIST_SPEED_KINDS[flg & 3]
        tsrc = _HIST_TIMING_SOURCES[(flg >> 2) & 3]
        ck = _HIST_CALL_KINDS[(flg >> 4) & 3]
        dur = self.dur[idx]
        dec = self.dec[idx]
        sp = 0.0
        if out_t > 0:
            if sk == "decode" and dec > 0:
                sp = round(out_t / (dec / 1000.0), 1)
            elif (sk == "e2e" or sk == "e2e_lower_bound") and dur > 0:
                sp = round(out_t / (dur / 1000.0), 1)
        c_raw = self.cost[idx]
        cost_out = None if math.isnan(c_raw) else round(c_raw, 6)
        return {
            "session_id": self.sessions[self.sess_i[idx]],
            "source_id": self.sources[self.src_i[idx]],
            "step": self.step[idx],
            "response_id": self.get_rid(idx),
            "ts": round(ts_ms / 1000.0, 3),
            "ts_ms": ts_ms,
            "time": time_str,
            "day": day_str,
            "model": self.models[self.mod_i[idx]],
            "raw_model": self.raw_models[self.rmod_i[idx]],
            "effort": self.efforts[self.eff_i[idx]],
            "service_tier": self.tiers[self.tier_i[idx]],
            "originator": self.originators[self.orig_i[idx]],
            "input_total": inp_t,
            "input_uncached": inp_t - cr,
            "cache_read": cr,
            "cache_write": cw,
            "output": out_t,
            "reasoning_tokens": reas_t,
            "answer_tokens": out_t - reas_t,
            "tokens": inp_t + cw + out_t,
            "cache_hit": round(cr / inp_t, 4) if inp_t > 0 else 0.0,
            "cost": cost_out,
            "ttft_ms": self.ttft[idx],
            "tt_answer_ms": self.tt_ans[idx],
            "thinking_ms": self.think[idx],
            "duration_ms": dur,
            "decode_ms": dec,
            "speed": sp,
            "speed_kind": sk,
            "timing_source": tsrc,
            "first_item_type": self.first_items[self.fi_i[idx]],
            "call_kind": ck,
            "is_aborted": bool(flg & 64),
        }

    def find_overlap_indices(
        self,
        recent_rids: dict[str, int] | set[str],
        recent_fps: set[tuple[int, str, int, int, int, int]],
    ) -> set[int]:
        """O(len(recent) * log N) exact overlap detector against recent records using compact 64-bit digest arrays."""
        hit_rids_by_ts: list[tuple[bytes, int | None]] = []
        hit_rids_all: set[bytes] = set()
        if recent_rids and self.rid_hashes:
            r_arr = self.rid_hashes
            if isinstance(recent_rids, dict):
                for rid, ts_hint in recent_rids.items():
                    if _bisect_u64_contains(r_arr, _hash64_str(rid)):
                        rb = rid.encode("utf-8", errors="surrogatepass")
                        hit_rids_all.add(rb)
                        hit_rids_by_ts.append((rb, ts_hint))
            else:
                for rid in recent_rids:
                    if _bisect_u64_contains(r_arr, _hash64_str(rid)):
                        rb = rid.encode("utf-8", errors="surrogatepass")
                        hit_rids_all.add(rb)
                        hit_rids_by_ts.append((rb, None))
        hit_fps: list[tuple[int, int, int, int, int, int]] = []
        if recent_fps and self.fp_hashes:
            f_arr = self.fp_hashes
            mod_map = self._mod_map
            for fp in recent_fps:
                if _bisect_u64_contains(f_arr, _hash64_fp(*fp)):
                    mi = mod_map.get(fp[1])
                    if mi is not None:
                        hit_fps.append((fp[0], mi, fp[2], fp[3], fp[4], fp[5]))
        if not hit_rids_all and not hit_fps:
            return set()

        excluded: set[int] = set()
        ts_a = self.ts_ms
        n = len(ts_a)
        if hit_rids_all:
            rid_buf = self.rid_buf
            rid_off = self.rid_off
            fallback_rids: set[bytes] = set()
            for rb, ts_hint in hit_rids_by_ts:
                if ts_hint is None:
                    fallback_rids.add(rb)
                    continue
                lo = bisect.bisect_left(ts_a, ts_hint - 5000)
                hi = bisect.bisect_right(ts_a, ts_hint + 5000)
                found_in_win = False
                for i in range(lo, min(hi, n)):
                    a0 = rid_off[i]
                    a1 = rid_off[i + 1]
                    if a1 - a0 == len(rb) and rid_buf[a0:a1] == rb:
                        excluded.add(i)
                        found_in_win = True
                if not found_in_win:
                    # rid_hashes already confirmed a hash match in hist_col -> always fall back even across >5s clock drift
                    fallback_rids.add(rb)
            if fallback_rids:
                for i in range(n):
                    a0 = rid_off[i]
                    a1 = rid_off[i + 1]
                    if a1 > a0 and bytes(rid_buf[a0:a1]) in fallback_rids:
                        excluded.add(i)
        if hit_fps:
            rid_off = self.rid_off
            for fp_t, fp_mi, fp_in, fp_cr, fp_out, fp_reas in hit_fps:
                lo = bisect.bisect_left(ts_a, fp_t)
                hi = bisect.bisect_right(ts_a, fp_t)
                for i in range(lo, min(hi, n)):
                    if rid_off[i + 1] == rid_off[i] and self._matches_fp_at(i, fp_t, fp_mi, fp_in, fp_cr, fp_out, fp_reas):
                        excluded.add(i)
        return excluded

    def build_indices(
        self,
        warm_slot: int,
        *,
        build_by_source: bool = False,
        src_span_hints: dict[str, tuple[int, int]] | None = None,
    ) -> tuple[
        tuple[dict[str, _AggBucket], Any, int] | None,
        dict[str, list[Any]] | None,
        dict[tuple[int, str], list[Any]],
        dict[str, int],
        dict[str, dict[str, Any]],
    ]:
        """Single-pass columnar index builder producing compact array('I') ttft_vals and per-source index arrays."""
        n = len(self.ts_ms)
        if not n:
            return None, None, {}, {}, {}

        ts_a = self.ts_ms
        src_a = self.src_i
        sess_a = self.sess_i
        day_a = self.day_i
        mod_a = self.mod_i
        flg_a = self.flags
        inp_a = self.inp
        cr_a = self.cr
        cw_a = self.cw
        out_a = self.out
        reas_a = self.reas
        cost_a = self.cost
        ttft_a = self.ttft
        tta_a = self.tt_ans
        thk_a = self.think
        dur_a = self.dur
        dec_a = self.dec

        src_tbl = self.sources
        sess_tbl = self.sessions
        day_tbl = self.days
        mod_tbl = self.models
        isnan = math.isnan

        warm_buckets: dict[tuple[int, str], list[Any]] = {}
        wb_get = warm_buckets.get
        do_warm = warm_slot > 0

        if not build_by_source:
            by_model: dict[int, _AggBucket] = {}
            by_day_i: dict[int, list[Any]] = {}
            last_mi = -1
            b: _AggBucket | None = None
            last_si = -1
            last_di_m = -1
            last_di = -1
            d_cell: list[Any] | None = None

            for i in range(n):
                ts = ts_a[i]
                mi = mod_a[i]
                if mi != last_mi:
                    b = by_model.get(mi)
                    if b is None:
                        b = _AggBucket(compact_ttft=True)
                        by_model[mi] = b
                    last_mi = mi
                    last_si = -1
                    last_di_m = -1
                assert b is not None
                inp_v = inp_a[i]
                cr_v = cr_a[i]
                cw_v = cw_a[i]
                out_v = out_a[i]
                reas_v = reas_a[i]
                tok = inp_v + cw_v + out_v
                c_v = cost_a[i]
                has_c = not isnan(c_v)
                tf = ttft_a[i]
                ta = tta_a[i]
                th = thk_a[i]
                dur = dur_a[i]
                flg = flg_a[i]
                is_ab = bool(flg & 64)
                is_dec = (not is_ab) and ((flg & 3) == 1)
                is_fast = bool(flg & 128)
                dms = dec_a[i] if is_dec else 0
                di = day_a[i]

                b.requests += 1
                b.tokens += tok
                b.input_total += inp_v
                b.input_uncached += inp_v - cr_v
                b.cache_read += cr_v
                b.cache_write += cw_v
                b.output += out_v
                b.reasoning_tokens += reas_v
                b.answer_tokens += out_v - reas_v
                if has_c:
                    b.cost += c_v
                    b.cost_known += 1
                else:
                    b.cost_unknown += 1
                if not is_ab:
                    if tf > 0:
                        b.ttft_vals.append(tf)
                        b.ttft_sum += tf
                        tsrc_c = (flg >> 2) & 3
                        if tsrc_c == 3:
                            b.sqlite_ttft_count += 1
                        elif tsrc_c == 1:
                            b.rollout_ttft_count += 1
                    if ta > 0:
                        b.tt_ans_sum += ta
                        b.tt_ans_cnt += 1
                    if th > 0:
                        b.think_sum += th
                        b.think_cnt += 1
                    if dur > 0:
                        b.dur_sum += dur
                        b.dur_cnt += 1
                if is_dec and dms > 0:
                    b.decode_tok += out_v
                    b.decode_ms += dms
                    b.decode_count += 1
                    if is_fast:
                        b.decode_tok_fast += out_v
                        b.decode_ms_fast += dms
                        b.decode_count_fast += 1
                    else:
                        b.decode_tok_std += out_v
                        b.decode_ms_std += dms
                        b.decode_count_std += 1
                si = sess_a[i]
                if si != last_si:
                    b.sessions.add(sess_tbl[si])
                    last_si = si
                if di != last_di_m:
                    b.days.add(day_tbl[di])
                    last_di_m = di

                if di != last_di:
                    d_cell = by_day_i.get(di)
                    if d_cell is None:
                        d_cell = [0, 0, 0.0]
                        by_day_i[di] = d_cell
                    last_di = di
                assert d_cell is not None
                d_cell[0] += 1
                d_cell[1] += tok
                if has_c:
                    d_cell[2] += c_v

                if do_warm:
                    bkey = (ts // warm_slot, mod_tbl[mi])
                    s = wb_get(bkey)
                    if s is None:
                        s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                        warm_buckets[bkey] = s
                    elif ts > s[0]:
                        s[0] = ts
                    s[1] += 1
                    s[2] += tok
                    if has_c:
                        s[3] += c_v
                        s[4] += 1
                    if not is_ab:
                        if tf > 0:
                            s[5] += tf
                            s[6] += 1
                        if ta > 0:
                            s[7] += ta
                            s[8] += 1
                        if th > 0:
                            s[9] += th
                            s[10] += 1
                        if dur > 0:
                            s[11] += dur
                            s[12] += 1
                    if is_dec and dms > 0:
                        s[13] += out_v
                        s[14] += dms
                    s[15] += cr_v
                    s[16] += inp_v

            by_model_str: dict[str, _AggBucket] = {}
            tot_ttft_list: list[int] = []
            tot_ttft_sum = 0
            for mi, mb in by_model.items():
                if mb.ttft_vals:
                    s_vals = sorted(mb.ttft_vals)
                    mb.ttft_vals = array("I", s_vals)
                    tot_ttft_list.extend(s_vals)
                    tot_ttft_sum += mb.ttft_sum
                by_model_str[mod_tbl[mi]] = mb
            tot_ttft_list.sort()
            tot_ttft_arr = array("I", tot_ttft_list)
            del tot_ttft_list
            by_day_str = {day_tbl[di]: cell for di, cell in by_day_i.items()}
            src0 = src_tbl[0] if src_tbl else "primary"
            return (by_model_str, tot_ttft_arr, tot_ttft_sum), by_day_str, warm_buckets, {src0: n}, {}

        # Multi-source fused single pass: update ONLY per-source accumulators, then roll up in <1ms!
        src_slots: dict[int, int] = {}
        if src_span_hints:
            for h_sid, (mn_t, mx_t) in src_span_hints.items():
                h_si = self._src_map.get(h_sid)
                if h_si is not None:
                    sp_ms = max(60_000.0, float(max(0, mx_t - mn_t)))
                    src_slots[h_si] = _choose_series_slot_ms(sp_ms)

        # [0:idx_arr, 1:ts_arr, 2:by_model_i, 3:by_day_i, 4:ser_buckets, 5:s_slot, 6:last_mi, 7:cur_b, 8:last_si, 9:last_di_m, 10:last_di, 11:cur_dc]
        src_states: dict[int, list[Any]] = {}
        ss_get = src_states.get
        last_src_i = -1
        st: list[Any] | None = None

        for i in range(n):
            ts = ts_a[i]
            rsi = src_a[i]
            if rsi != last_src_i:
                st = ss_get(rsi)
                if st is None:
                    s_sl = src_slots.get(rsi, warm_slot)
                    st = [array("I"), array("q"), {}, {}, {}, s_sl, -1, None, -1, -1, -1, None]
                    src_states[rsi] = st
                last_src_i = rsi
            assert st is not None
            st[0].append(i)
            st[1].append(ts)

            mi = mod_a[i]
            if mi != st[6]:
                s_bm: dict[int, _AggBucket] = st[2]
                b = s_bm.get(mi)
                if b is None:
                    b = _AggBucket(compact_ttft=True)
                    s_bm[mi] = b
                st[6] = mi
                st[7] = b
                st[8] = -1
                st[9] = -1
            else:
                b = st[7]
            assert b is not None

            inp_v = inp_a[i]
            cr_v = cr_a[i]
            cw_v = cw_a[i]
            out_v = out_a[i]
            reas_v = reas_a[i]
            tok = inp_v + cw_v + out_v
            c_v = cost_a[i]
            has_c = not isnan(c_v)
            tf = ttft_a[i]
            ta = tta_a[i]
            th = thk_a[i]
            dur = dur_a[i]
            flg = flg_a[i]
            is_ab = bool(flg & 64)
            is_dec = (not is_ab) and ((flg & 3) == 1)
            is_fast = bool(flg & 128)
            dms = dec_a[i] if is_dec else 0
            di = day_a[i]

            b.requests += 1
            b.tokens += tok
            b.input_total += inp_v
            b.input_uncached += inp_v - cr_v
            b.cache_read += cr_v
            b.cache_write += cw_v
            b.output += out_v
            b.reasoning_tokens += reas_v
            b.answer_tokens += out_v - reas_v
            if has_c:
                b.cost += c_v
                b.cost_known += 1
            else:
                b.cost_unknown += 1
            if not is_ab:
                if tf > 0:
                    b.ttft_vals.append(tf)
                    b.ttft_sum += tf
                    tsrc_c = (flg >> 2) & 3
                    if tsrc_c == 3:
                        b.sqlite_ttft_count += 1
                    elif tsrc_c == 1:
                        b.rollout_ttft_count += 1
                if ta > 0:
                    b.tt_ans_sum += ta
                    b.tt_ans_cnt += 1
                if th > 0:
                    b.think_sum += th
                    b.think_cnt += 1
                if dur > 0:
                    b.dur_sum += dur
                    b.dur_cnt += 1
            if is_dec and dms > 0:
                b.decode_tok += out_v
                b.decode_ms += dms
                b.decode_count += 1
                if is_fast:
                    b.decode_tok_fast += out_v
                    b.decode_ms_fast += dms
                    b.decode_count_fast += 1
                else:
                    b.decode_tok_std += out_v
                    b.decode_ms_std += dms
                    b.decode_count_std += 1
            si = sess_a[i]
            if si != st[8]:
                b.sessions.add(sess_tbl[si])
                st[8] = si
            if di != st[9]:
                b.days.add(day_tbl[di])
                st[9] = di

            if di != st[10]:
                s_bd: dict[int, list[Any]] = st[3]
                d_cell = s_bd.get(di)
                if d_cell is None:
                    d_cell = [0, 0, 0.0]
                    s_bd[di] = d_cell
                st[10] = di
                st[11] = d_cell
            else:
                d_cell = st[11]
            assert d_cell is not None
            d_cell[0] += 1
            d_cell[1] += tok
            if has_c:
                d_cell[2] += c_v

            m_name = mod_tbl[mi]
            if do_warm:
                bkey = (ts // warm_slot, m_name)
                s = wb_get(bkey)
                if s is None:
                    s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                    warm_buckets[bkey] = s
                elif ts > s[0]:
                    s[0] = ts
                s[1] += 1
                s[2] += tok
                if has_c:
                    s[3] += c_v
                    s[4] += 1
                if not is_ab:
                    if tf > 0:
                        s[5] += tf
                        s[6] += 1
                    if ta > 0:
                        s[7] += ta
                        s[8] += 1
                    if th > 0:
                        s[9] += th
                        s[10] += 1
                    if dur > 0:
                        s[11] += dur
                        s[12] += 1
                if is_dec and dms > 0:
                    s[13] += out_v
                    s[14] += dms
                s[15] += cr_v
                s[16] += inp_v

            s_sl = st[5]
            if s_sl > 0:
                sb_map: dict[tuple[int, str], list[Any]] = st[4]
                skey = (ts // s_sl, m_name)
                sb_v = sb_map.get(skey)
                if sb_v is None:
                    sb_v = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                    sb_map[skey] = sb_v
                elif ts > sb_v[0]:
                    sb_v[0] = ts
                sb_v[1] += 1
                sb_v[2] += tok
                if has_c:
                    sb_v[3] += c_v
                    sb_v[4] += 1
                if not is_ab:
                    if tf > 0:
                        sb_v[5] += tf
                        sb_v[6] += 1
                    if ta > 0:
                        sb_v[7] += ta
                        sb_v[8] += 1
                    if th > 0:
                        sb_v[9] += th
                        sb_v[10] += 1
                    if dur > 0:
                        sb_v[11] += dur
                        sb_v[12] += 1
                if is_dec and dms > 0:
                    sb_v[13] += out_v
                    sb_v[14] += dms
                sb_v[15] += cr_v
                sb_v[16] += inp_v

        # Roll up per-source buckets into combined by_model & by_day (< 1 ms) with compact array('I') ttfts
        comb_by_model: dict[str, _AggBucket] = {}
        comb_by_day: dict[str, list[Any]] = {}
        comb_ttft_list: list[int] = []
        comb_ttft_sum = 0
        src_counts: dict[str, int] = {}
        by_source_out: dict[str, dict[str, Any]] = {}

        for rsi, st in src_states.items():
            rsid = src_tbl[rsi]
            s_idx_arr, s_ts_arr, s_bm_i, s_bd_i, s_sb, s_sl = st[0], st[1], st[2], st[3], st[4], st[5]
            src_counts[rsid] = len(s_idx_arr)
            s_bm_str: dict[str, _AggBucket] = {}
            s_ttft_list: list[int] = []
            s_ttft_sum = 0
            for mi, mb in s_bm_i.items():
                m_name = mod_tbl[mi]
                if mb.ttft_vals:
                    sv = sorted(mb.ttft_vals)
                    mb.ttft_vals = array("I", sv)
                    s_ttft_list.extend(sv)
                    s_ttft_sum += mb.ttft_sum
                s_bm_str[m_name] = mb
                cm = comb_by_model.get(m_name)
                if cm is None:
                    cm = _AggBucket(compact_ttft=True)
                    comb_by_model[m_name] = cm
                _merge_agg_bucket_into(cm, mb)
            s_ttft_list.sort()
            s_ttft_arr = array("I", s_ttft_list)
            comb_ttft_list.extend(s_ttft_list)
            comb_ttft_sum += s_ttft_sum
            del s_ttft_list

            s_bd_str: dict[str, list[Any]] = {}
            for di, dc in s_bd_i.items():
                d_name = day_tbl[di]
                s_bd_str[d_name] = dc
                cdc = comb_by_day.get(d_name)
                if cdc is None:
                    comb_by_day[d_name] = [dc[0], dc[1], dc[2]]
                else:
                    cdc[0] += dc[0]
                    cdc[1] += dc[1]
                    cdc[2] += dc[2]
            ser_dict: dict[int, dict[tuple[int, str], list[Any]]] = {}
            if s_sl > 0 and len(s_idx_arr) > SERIES_BUCKET_THRESHOLD:
                ser_dict[s_sl] = s_sb
            by_source_out[rsid] = {
                "idx": s_idx_arr,
                "ts": s_ts_arr,
                "agg": (s_bm_str, s_ttft_arr, s_ttft_sum),
                "by_day": s_bd_str,
                "series": ser_dict,
                "min_day": day_tbl[day_a[s_idx_arr[0]]] if s_idx_arr else "",
                "max_day": day_tbl[day_a[s_idx_arr[-1]]] if s_idx_arr else "",
            }

        for cm in comb_by_model.values():
            if cm.ttft_vals:
                cm.ttft_vals = array("I", sorted(cm.ttft_vals))
        comb_ttft_list.sort()
        comb_ttft_arr = array("I", comb_ttft_list)
        del comb_ttft_list
        return (
            (comb_by_model, comb_ttft_arr, comb_ttft_sum),
            comb_by_day,
            warm_buckets,
            src_counts,
            by_source_out,
        )

    def fold_series_buckets_range(
        self,
        slot_ms: int,
        buckets: dict[tuple[int, str], list[Any]],
        *,
        lo: int = 0,
        hi: int | None = None,
        idx_arr: array | None = None,
        excluded: set[int] | None = None,
    ) -> None:
        """Fold historical rows directly from arrays into epoch-aligned 17-element series buckets."""
        ts_a = self.ts_ms
        mod_a = self.mod_i
        mod_tbl = self.models
        inp_a = self.inp
        cr_a = self.cr
        cw_a = self.cw
        out_a = self.out
        cost_a = self.cost
        ttft_a = self.ttft
        tta_a = self.tt_ans
        thk_a = self.think
        dur_a = self.dur
        dec_a = self.dec
        flg_a = self.flags
        isnan = math.isnan
        b_get = buckets.get

        end_pos = (len(idx_arr) if idx_arr is not None else len(ts_a)) if hi is None else hi
        if idx_arr is not None:
            it: Any = (idx_arr[p] for p in range(lo, end_pos))
        else:
            it = range(lo, end_pos)

        for i in it:
            if excluded and i in excluded:
                continue
            ts = ts_a[i]
            m = mod_tbl[mod_a[i]]
            key = (ts // slot_ms, m)
            s = b_get(key)
            if s is None:
                s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                buckets[key] = s
            elif ts > s[0]:
                s[0] = ts
            inp_v = inp_a[i]
            out_v = out_a[i]
            s[1] += 1
            s[2] += inp_v + cw_a[i] + out_v
            c_v = cost_a[i]
            if not isnan(c_v):
                s[3] += c_v
                s[4] += 1
            tf = ttft_a[i]
            if tf > 0:
                s[5] += tf
                s[6] += 1
            ta = tta_a[i]
            if ta > 0:
                s[7] += ta
                s[8] += 1
            th = thk_a[i]
            if th > 0:
                s[9] += th
                s[10] += 1
            dur = dur_a[i]
            if dur > 0:
                s[11] += dur
                s[12] += 1
            if (flg_a[i] & 3) == 1:
                dms = dec_a[i]
                if dms > 0:
                    s[13] += out_v
                    s[14] += dms
            s[15] += cr_a[i]
            s[16] += inp_v

    def aggregate_and_series_window(
        self,
        lo: int,
        hi: int,
        recent_slice: list[dict[str, Any]],
        *,
        idx_arr: array | None = None,
        excluded: set[int] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
        """Aggregate & build series over a historical window [lo, hi) + recent_slice without allocating row dicts."""
        ts_a = self.ts_ms
        mod_a = self.mod_i
        mod_tbl = self.models
        sess_a = self.sess_i
        sess_tbl = self.sessions
        day_a = self.day_i
        day_tbl = self.days
        inp_a = self.inp
        cr_a = self.cr
        cw_a = self.cw
        out_a = self.out
        reas_a = self.reas
        cost_a = self.cost
        ttft_a = self.ttft
        tta_a = self.tt_ans
        thk_a = self.think
        dur_a = self.dur
        dec_a = self.dec
        flg_a = self.flags
        isnan = math.isnan

        # Count active historical rows in slice and find exact [first_ms, last_ms]
        n_hist_raw = 0
        first_ms: int | None = None
        last_ms: int | None = None
        if hi > lo:
            if not excluded:
                n_hist_raw = hi - lo
                i_first = idx_arr[lo] if idx_arr is not None else lo
                i_last = idx_arr[hi - 1] if idx_arr is not None else (hi - 1)
                first_ms = ts_a[i_first]
                last_ms = ts_a[i_last]
            else:
                for p in range(lo, hi):
                    i = idx_arr[p] if idx_arr is not None else p
                    if i in excluded:
                        continue
                    n_hist_raw += 1
                    t = ts_a[i]
                    if first_ms is None:
                        first_ms = t
                    last_ms = t
        if recent_slice:
            rt0 = recent_slice[0]["ts_ms"]
            rt1 = recent_slice[-1]["ts_ms"]
            first_ms = rt0 if (first_ms is None or rt0 < first_ms) else first_ms
            last_ms = rt1 if (last_ms is None or rt1 > last_ms) else last_ms
        n_total = n_hist_raw + len(recent_slice)

        if n_total == 0:
            tot_e, mod_e = _aggregate_records([])
            return tot_e, mod_e, _build_series([], [])

        use_bucket = n_total > SERIES_BUCKET_THRESHOLD
        slot_ms = (
            _choose_series_slot_ms(max(60_000.0, float(max(0, (last_ms or 0) - (first_ms or 0)))))
            if use_bucket
            else 0
        )
        by_model: dict[str, _AggBucket] = {}
        buckets: dict[tuple[int, str], list[Any]] = {}
        b_get = buckets.get

        # 1) Accumulate historical slice directly from arrays
        last_mi = -1
        b: _AggBucket | None = None
        last_si = -1
        last_di = -1
        for p in range(lo, hi):
            i = idx_arr[p] if idx_arr is not None else p
            if excluded and i in excluded:
                continue
            ts = ts_a[i]
            mi = mod_a[i]
            m_name = mod_tbl[mi]
            if mi != last_mi:
                b = by_model.get(m_name)
                if b is None:
                    b = _AggBucket()
                    by_model[m_name] = b
                last_mi = mi
                last_si = -1
                last_di = -1
            assert b is not None
            inp_v = inp_a[i]
            cr_v = cr_a[i]
            cw_v = cw_a[i]
            out_v = out_a[i]
            reas_v = reas_a[i]
            tok = inp_v + cw_v + out_v
            c_v = cost_a[i]
            has_c = not isnan(c_v)
            tf = ttft_a[i]
            ta = tta_a[i]
            th = thk_a[i]
            dur = dur_a[i]
            flg = flg_a[i]
            is_ab = bool(flg & 64)
            is_dec = (not is_ab) and ((flg & 3) == 1)
            is_fast = bool(flg & 128)
            dms = dec_a[i] if is_dec else 0

            b.requests += 1
            b.tokens += tok
            b.input_total += inp_v
            b.input_uncached += inp_v - cr_v
            b.cache_read += cr_v
            b.cache_write += cw_v
            b.output += out_v
            b.reasoning_tokens += reas_v
            b.answer_tokens += out_v - reas_v
            if has_c:
                b.cost += c_v
                b.cost_known += 1
            else:
                b.cost_unknown += 1
            if not is_ab:
                if tf > 0:
                    b.ttft_vals.append(tf)
                    b.ttft_sum += tf
                    tsrc_c = (flg >> 2) & 3
                    if tsrc_c == 3:
                        b.sqlite_ttft_count += 1
                    elif tsrc_c == 1:
                        b.rollout_ttft_count += 1
                if ta > 0:
                    b.tt_ans_sum += ta
                    b.tt_ans_cnt += 1
                if th > 0:
                    b.think_sum += th
                    b.think_cnt += 1
                if dur > 0:
                    b.dur_sum += dur
                    b.dur_cnt += 1
            if is_dec and dms > 0:
                b.decode_tok += out_v
                b.decode_ms += dms
                b.decode_count += 1
                if is_fast:
                    b.decode_tok_fast += out_v
                    b.decode_ms_fast += dms
                    b.decode_count_fast += 1
                else:
                    b.decode_tok_std += out_v
                    b.decode_ms_std += dms
                    b.decode_count_std += 1
            si = sess_a[i]
            if si != last_si:
                b.sessions.add(sess_tbl[si])
                last_si = si
            di = day_a[i]
            if di != last_di:
                b.days.add(day_tbl[di])
                last_di = di

            if use_bucket:
                bkey = (ts // slot_ms, m_name)
                s = b_get(bkey)
                if s is None:
                    s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                    buckets[bkey] = s
                elif ts > s[0]:
                    s[0] = ts
                s[1] += 1
                s[2] += tok
                if has_c:
                    s[3] += c_v
                    s[4] += 1
                if not is_ab:
                    if tf > 0:
                        s[5] += tf
                        s[6] += 1
                    if ta > 0:
                        s[7] += ta
                        s[8] += 1
                    if th > 0:
                        s[9] += th
                        s[10] += 1
                    if dur > 0:
                        s[11] += dur
                        s[12] += 1
                if is_dec and dms > 0:
                    s[13] += out_v
                    s[14] += dms
                s[15] += cr_v
                s[16] += inp_v

        # 2) Fold recent_slice into the same by_model & buckets
        if recent_slice:
            rec_agg = _build_agg_state(recent_slice, sort_ttfts=False)
            for rm, rmb in rec_agg[0].items():
                cm = by_model.get(rm)
                if cm is None:
                    by_model[rm] = rmb
                else:
                    _merge_agg_bucket_into(cm, rmb)
            if use_bucket:
                _fold_series_buckets(recent_slice, slot_ms, buckets)

        tot_ttfts: list[int] = []
        tot_ttft_sum = 0
        for mb in by_model.values():
            if mb.ttft_vals:
                tot_ttfts.extend(mb.ttft_vals)
                tot_ttft_sum += mb.ttft_sum
                mb.ttft_vals.sort()
        if tot_ttfts:
            tot_ttfts.sort()

        totals, models_out = _merge_finalize_agg((by_model, tot_ttfts, tot_ttft_sum), ({}, [], 0))
        model_order = [mo["model"] for mo in models_out]
        if use_bucket:
            series = _emit_bucketed_series(buckets, model_order, n_total)
        else:
            # Small slice (<= 4000 rows): build lossless per-request series
            small_rows: list[dict[str, Any]] = []
            for p in range(lo, hi):
                i = idx_arr[p] if idx_arr is not None else p
                if excluded and i in excluded:
                    continue
                small_rows.append(self.materialize_row(i))
            if recent_slice:
                small_rows.extend(recent_slice)
                small_rows.sort(key=_SORT_TS_STEP)
            series = _build_series(small_rows, model_order)
        return totals, models_out, series

    def paginate_window(
        self,
        lo: int,
        hi: int,
        recent_slice: list[dict[str, Any]],
        *,
        idx_arr: array | None = None,
        excluded: set[int] | None = None,
        m_filter: str = "",
        q_filter: str = "",
        source_label_by_id: dict[str, str] | None = None,
        safe_offset: int = 0,
        safe_limit: int = 250,
        models_out: list[dict[str, Any]] | None = None,
        tz_sig: tuple[Any, ...] | None = None,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Paginate newest-first across historical arrays + recent_slice using two-pointer merge & integer column scans."""
        ts_a = self.ts_ms
        st_a = self.step
        mod_a = self.mod_i
        rmod_a = self.rmod_i
        eff_a = self.eff_i
        tier_a = self.tier_i
        fi_a = self.fi_i
        flg_a = self.flags
        sess_a = self.sess_i
        src_a = self.src_i
        src_labels = source_label_by_id or {}

        # Count active historical rows in [lo, hi)
        if not excluded:
            n_hist = max(0, hi - lo)
        else:
            n_hist = 0
            for p in range(lo, hi):
                i = idx_arr[p] if idx_arr is not None else p
                if i not in excluded:
                    n_hist += 1
        n_rec = len(recent_slice)
        n_sel = n_hist + n_rec

        # Check fast-path chronological separation (recent strictly newer than history -> 99.5% of cases)
        last_h_ts = -1
        if hi > lo:
            for p in range(hi - 1, lo - 1, -1):
                i = idx_arr[p] if idx_arr is not None else p
                if not excluded or i not in excluded:
                    last_h_ts = ts_a[i]
                    break
        recent_after_hist = (n_rec == 0) or (n_hist == 0) or (recent_slice[0]["ts_ms"] > last_h_ts)

        def _iter_desc_merged() -> Iterator[tuple[bool, Any]]:
            """Yield (is_recent, dict_or_hist_idx) strictly newest-first by (ts_ms, step)."""
            rp = n_rec - 1
            hp = hi - 1
            while hp >= lo:
                h_i = idx_arr[hp] if idx_arr is not None else hp
                if excluded and h_i in excluded:
                    hp -= 1
                    continue
                break
            while rp >= 0 and hp >= lo:
                r_obj = recent_slice[rp]
                h_i = idx_arr[hp] if idx_arr is not None else hp
                r_t = r_obj["ts_ms"]
                h_t = ts_a[h_i]
                if r_t > h_t or (r_t == h_t and r_obj["step"] >= st_a[h_i]):
                    yield True, r_obj
                    rp -= 1
                else:
                    yield False, h_i
                    hp -= 1
                    while hp >= lo:
                        cand_i = idx_arr[hp] if idx_arr is not None else hp
                        if excluded and cand_i in excluded:
                            hp -= 1
                            continue
                        break
            while rp >= 0:
                yield True, recent_slice[rp]
                rp -= 1
            while hp >= lo:
                h_i = idx_arr[hp] if idx_arr is not None else hp
                if not excluded or h_i not in excluded:
                    yield False, h_i
                hp -= 1

        # Case 1: Unfiltered (O(limit) direct indexing when separated!)
        if not m_filter and not q_filter:
            if safe_offset >= n_sel:
                return n_sel, []
            page_out: list[dict[str, Any]] = []
            if recent_after_hist and not excluded:
                # Pure O(limit) arithmetic slicing without scanning!
                rem_off = safe_offset
                rem_lim = safe_limit
                if rem_off < n_rec:
                    r_hi = n_rec - rem_off
                    r_lo = max(0, r_hi - rem_lim)
                    chunk = recent_slice[r_lo:r_hi][::-1]
                    page_out.extend(chunk)
                    rem_lim -= len(chunk)
                    rem_off = 0
                else:
                    rem_off -= n_rec
                if rem_lim > 0 and n_hist > 0:
                    h_hi = hi - rem_off
                    h_lo = max(lo, h_hi - rem_lim)
                    for p in range(h_hi - 1, h_lo - 1, -1):
                        i = idx_arr[p] if idx_arr is not None else p
                        page_out.append(self.materialize_row(i, tz_sig))
                return n_sel, page_out
            # Overlapping boundary or rare exclusions: two-pointer merge stopping at safe_offset + safe_limit
            seen = 0
            stop_at = safe_offset + safe_limit
            for is_rec, item in _iter_desc_merged():
                if seen >= safe_offset:
                    page_out.append(item if is_rec else self.materialize_row(item, tz_sig))
                    if len(page_out) >= safe_limit:
                        break
                seen += 1
                if seen >= stop_at:
                    break
            return n_sel, page_out

        # Case 2: Model-only filter (O(1) total from models_out + uint16 mod_i scan + immediate break!)
        if m_filter and not q_filter:
            matched_cnt = 0
            for mo in (models_out or ()):
                if mo["model"].lower() == m_filter:
                    matched_cnt += mo["requests"]
            if matched_cnt <= safe_offset:
                return matched_cnt, []
            target_mod_is = {i for i, m in enumerate(self.models) if m.lower() == m_filter}
            page_out = []
            seen_m = 0
            if recent_after_hist:
                for r in reversed(recent_slice):
                    if r["model"].lower() != m_filter:
                        continue
                    if seen_m >= safe_offset:
                        page_out.append(r)
                        if len(page_out) >= safe_limit:
                            return matched_cnt, page_out
                    seen_m += 1
                if target_mod_is and hi > lo:
                    for p in range(hi - 1, lo - 1, -1):
                        i = idx_arr[p] if idx_arr is not None else p
                        if excluded and i in excluded:
                            continue
                        if mod_a[i] not in target_mod_is:
                            continue
                        if seen_m >= safe_offset:
                            page_out.append(self.materialize_row(i, tz_sig))
                            if len(page_out) >= safe_limit:
                                return matched_cnt, page_out
                        seen_m += 1
                return matched_cnt, page_out
            for is_rec, item in _iter_desc_merged():
                if is_rec:
                    if item["model"].lower() != m_filter:
                        continue
                else:
                    if mod_a[item] not in target_mod_is:
                        continue
                if seen_m >= safe_offset:
                    page_out.append(item if is_rec else self.materialize_row(item, tz_sig))
                    if len(page_out) >= safe_limit:
                        break
                seen_m += 1
            return matched_cnt, page_out

        # Case 3: Keyword search (pre-match string tables in <0.1ms -> pure integer set checks on columns!)
        slice_end = safe_offset + safe_limit
        multi_token = " " in q_filter
        target_mod_is = {i for i, m in enumerate(self.models) if m.lower() == m_filter} if m_filter else None
        hit_src_ids = {sid for sid, slbl in src_labels.items() if slbl and q_filter in slbl}
        hit_src_is = {i for i, sid in enumerate(self.sources) if sid in hit_src_ids}
        hit_mod_is = {i for i, s in enumerate(self.models) if q_filter in s.lower()}
        hit_rmod_is = {i for i, s in enumerate(self.raw_models) if q_filter in s.lower()}
        hit_eff_is = {i for i, s in enumerate(self.efforts) if s and q_filter in s.lower()}
        hit_tier_is = {i for i, s in enumerate(self.tiers) if s and q_filter in s.lower()}
        hit_fi_is = {i for i, s in enumerate(self.first_items) if s and q_filter in s.lower()}
        hit_sess_is = {i for i, s in enumerate(self.sessions) if q_filter in s.lower()}
        hit_flg_set: set[int] = set()
        for tsrc_c, tsrc_s in enumerate(_HIST_TIMING_SOURCES):
            tsrc_hit = q_filter in tsrc_s
            for ck_c, ck_s in enumerate(_HIST_CALL_KINDS):
                if tsrc_hit or (q_filter in ck_s):
                    for sk_c in range(4):
                        hit_flg_set.add(sk_c | (tsrc_c << 2) | (ck_c << 4))

        meta_multi_cache: dict[tuple[int, int, int, int, int, int, int], bool] = {}
        mm_get = meta_multi_cache.get

        def _hist_matches_q(i: int) -> bool:
            if target_mod_is is not None and mod_a[i] not in target_mod_is:
                return False
            if not multi_token:
                return (
                    mod_a[i] in hit_mod_is
                    or src_a[i] in hit_src_is
                    or rmod_a[i] in hit_rmod_is
                    or eff_a[i] in hit_eff_is
                    or tier_a[i] in hit_tier_is
                    or fi_a[i] in hit_fi_is
                    or (flg_a[i] & 63) in hit_flg_set
                    or sess_a[i] in hit_sess_is
                )
            if src_a[i] in hit_src_is or mod_a[i] in hit_mod_is or sess_a[i] in hit_sess_is:
                return True
            mi = mod_a[i]
            rmi = rmod_a[i]
            ei = eff_a[i]
            ti = tier_a[i]
            fii = fi_a[i]
            flg = flg_a[i]
            si_s = src_a[i]
            mk = (mi, rmi, ei, ti, fii, flg, si_s)
            mh = mm_get(mk)
            if mh is None:
                tsrc_s = _HIST_TIMING_SOURCES[(flg >> 2) & 3]
                ck_s = _HIST_CALL_KINDS[(flg >> 4) & 3]
                slbl = src_labels.get(self.sources[si_s], "")
                mh = q_filter in (
                    f"{self.models[mi]} {self.raw_models[rmi]} {self.efforts[ei]} {self.tiers[ti]} {tsrc_s} {self.first_items[fii]} {ck_s} {slbl}"
                ).lower()
                meta_multi_cache[mk] = mh
            return mh

        def _recent_matches_q(r: dict[str, Any]) -> bool:
            rm = r["model"]
            if m_filter and rm.lower() != m_filter:
                return False
            rsid = r.get("source_id", "primary")
            if rsid in hit_src_ids or q_filter in rm.lower():
                return True
            if not multi_token:
                return (
                    q_filter in r["raw_model"].lower()
                    or q_filter in r["effort"].lower()
                    or q_filter in r["service_tier"].lower()
                    or q_filter in r["timing_source"].lower()
                    or q_filter in r["first_item_type"].lower()
                    or q_filter in r["call_kind"].lower()
                    or q_filter in r["session_id"].lower()
                )
            slbl = src_labels.get(rsid, "")
            return q_filter in (
                f"{rm} {r['raw_model']} {r['effort']} {r['service_tier']} {r['timing_source']} {r['first_item_type']} {r['call_kind']} {slbl}"
            ).lower() or q_filter in r["session_id"].lower()

        matched_cnt = 0
        page_out = []
        if recent_after_hist:
            for r in reversed(recent_slice):
                if not _recent_matches_q(r):
                    continue
                if safe_offset <= matched_cnt < slice_end:
                    page_out.append(r)
                matched_cnt += 1
            for p in range(hi - 1, lo - 1, -1):
                i = idx_arr[p] if idx_arr is not None else p
                if excluded and i in excluded:
                    continue
                if not _hist_matches_q(i):
                    continue
                if safe_offset <= matched_cnt < slice_end:
                    page_out.append(self.materialize_row(i, tz_sig))
                matched_cnt += 1
            return matched_cnt, page_out

        for is_rec, item in _iter_desc_merged():
            ok = _recent_matches_q(item) if is_rec else _hist_matches_q(item)
            if not ok:
                continue
            if safe_offset <= matched_cnt < slice_end:
                page_out.append(item if is_rec else self.materialize_row(item, tz_sig))
            matched_cnt += 1
        return matched_cnt, page_out


def _enrich_packed_hist_rows(
    rows: list[tuple[Any, ...]] | tuple[tuple[Any, ...], ...],
    tz_sig: tuple[Any, ...] | None = None,
    *,
    source_id: str = "primary",
    lazy_display: bool = False,
) -> list[dict[str, Any]]:
    """Batch-enrich immutable historical 23-tuples with hoisted local pricing, tier, and 15m slot caches."""
    if not rows:
        return []
    global _TS_SLOT_CACHE_TZ
    out_list: list[dict[str, Any]] = []
    out_append = out_list.append
    tz_key = tz_sig if tz_sig is not None else _current_tz_sig()
    if tz_key != _TS_SLOT_CACHE_TZ:
        _TS_SLOT_CACHE.clear()
        _TS_SLOT_CACHE_TZ = tz_key
    src_intern = sys.intern(source_id or "primary")
    slot_cache = _TS_SLOT_CACHE
    slot_get = slot_cache.get
    tier_cache: dict[str, str] = {}
    eff_cache: dict[str, str] = {}
    price_cache: dict[tuple[str, str], tuple[float, float, float, float, float] | None] = {}
    max_speed = MAX_DECODE_SPEED_TPS
    min_dec_ms = MIN_STEADY_DECODE_MS
    min_dec_tok = MIN_STEADY_DECODE_TOKENS
    buf_max_dec = BUFFERED_REASONING_MAX_DECODE_MS
    buf_flush_ms = BUFFERED_REASONING_FLUSH_MS
    buf_burst_tps = BUFFERED_REASONING_BURST_TPS
    max_ttft_pct = MAX_TTFT_RATIO_PCT
    buf_burst_dec = BUFFERED_BURST_MAX_DECODE_MS
    buf_burst_pct = BUFFERED_BURST_TTFT_RATIO_PCT
    buf_reas_pct = BUFFERED_REAS_TTFT_RATIO_PCT
    buf_stall_ttft = BUFFERED_STALL_MIN_TTFT_MS
    san_tier = _sanitize_tier
    san_eff = _sanitize_effort
    res_pm = _resolve_price_mult
    fmt_ts_day = _format_local_ts_day

    last_slot = -1
    last_base_sec = 0
    last_base_min = 0
    last_day = ""
    last_prefix = ""
    last_tz_off = ""

    for row in rows:
        ts_ms: int = row[2]
        sec = ts_ms // 1000
        if MIN_VALID_TS_SEC <= sec <= MAX_VALID_TS_SEC:
            slot = sec // 900
            if slot == last_slot:
                day_str = last_day
                if not lazy_display:
                    rem = sec - last_base_sec
                    mm = last_base_min + (rem // 60)
                    ss = rem % 60
                    time_str = f"{last_prefix}{mm:02d}:{ss:02d}{last_tz_off}"
                else:
                    time_str = ""
            else:
                ent = slot_get(slot)
                if ent is not None:
                    last_slot = slot
                    last_base_sec = slot * 900
                    last_day, last_prefix, last_base_min, last_tz_off = ent
                    day_str = last_day
                    if not lazy_display:
                        rem = sec - last_base_sec
                        mm = last_base_min + (rem // 60)
                        ss = rem % 60
                        time_str = f"{last_prefix}{mm:02d}:{ss:02d}{last_tz_off}"
                    else:
                        time_str = ""
                else:
                    t_full, day_str = fmt_ts_day(ts_ms, tz_key)
                    time_str = "" if lazy_display else t_full
                    ent = slot_get(slot)
                    if ent is not None:
                        last_slot = slot
                        last_base_sec = slot * 900
                        last_day, last_prefix, last_base_min, last_tz_off = ent
        else:
            t_full, day_str = fmt_ts_day(ts_ms, tz_key)
            time_str = "" if lazy_display else t_full

        out_t = row[12]
        if out_t < 0:
            out_t = 0
        reas_t = row[13]
        if reas_t < 0:
            reas_t = 0
        elif reas_t > out_t:
            reas_t = out_t
        ans_t = out_t - reas_t
        inp_total = row[9]
        if inp_total < 0:
            inp_total = 0
        cr = row[10]
        if cr < 0:
            cr = 0
        elif cr > inp_total:
            cr = inp_total
        cw = row[11]
        if cw < 0:
            cw = 0
        uncached_in = inp_total - cr

        raw_tier = row[7]
        if raw_tier == "":
            service_tier = ""
        else:
            service_tier = tier_cache.get(raw_tier)
            if service_tier is None:
                service_tier = san_tier(raw_tier)
                tier_cache[raw_tier] = service_tier
        raw_eff = row[6]
        if raw_eff == "":
            effort = ""
        else:
            effort = eff_cache.get(raw_eff)
            if effort is None:
                effort = san_eff(raw_eff)
                eff_cache[raw_eff] = effort

        flags: int = row[21]
        has_tc = bool(flags & 1)
        has_msg = bool(flags & 2)
        is_compaction = bool(flags & 4)
        is_aborted = bool(flags & 16)

        send_ms: int | None = None
        first_item_ms: int | None = None
        first_item_type = ""
        first_msg_ms: int | None = None
        thinking_ms = 0
        done_ms = ts_ms
        timing_source = "none"

        prev_b = row[14]
        if not is_compaction and prev_b is not None:
            max_gap = 180_000 if row[15] == "prev_turn" else 600_000
            gap = ts_ms - prev_b
            if 0 < gap <= max_gap:
                send_ms = prev_b
                d_cand = row[20]
                rm_ms = row[18]
                rf_ms = row[16]
                r_ms = row[19]
                thinking_ms = r_ms if r_ms > 0 else 0
                if rf_ms is not None and prev_b <= rf_ms <= ts_ms:
                    first_item_ms = rf_ms
                    first_item_type = row[17]
                    timing_source = "rollout"
                if rm_ms is not None and prev_b <= rm_ms <= ts_ms:
                    first_msg_ms = rm_ms
                if d_cand is not None and prev_b <= d_cand <= ts_ms:
                    done_ms = d_cand
                if first_item_ms is not None and done_ms <= first_item_ms and ts_ms > first_item_ms:
                    done_ms = ts_ms
                is_stale_reas_done = (
                    first_item_ms is not None
                    and first_item_type == "reasoning"
                    and (
                        done_ms <= first_item_ms + thinking_ms + 50
                        or (first_msg_ms is not None and done_ms < first_msg_ms)
                    )
                )
                row_iids = row[22]
                has_trailing_reas = bool(flags & 8) or (
                    isinstance(row_iids, (tuple, list))
                    and 0 < len(row_iids) < 24
                    and isinstance(row_iids[-1], str)
                    and row_iids[-1].startswith("rs_")
                )
                is_trailing_reas_done = bool(has_trailing_reas and (not has_tc or bool(row[3])))
                if (
                    (
                        (((not has_tc and not has_msg) or is_stale_reas_done) and (rm_ms is None or done_ms <= rm_ms + 500))
                        or is_trailing_reas_done
                    )
                    and ans_t >= 20
                    and done_ms < ts_ms - 500
                ):
                    done_ms = ts_ms
                if timing_source == "none":
                    timing_source = "rollout_dur_only"

        ttft_ms = 0
        tt_answer_ms = 0
        duration_ms = 0
        decode_ms = 0
        speed = 0.0
        speed_kind = "none"

        if send_ms is not None and done_ms >= send_ms:
            duration_ms = done_ms - send_ms
            if duration_ms < 1:
                duration_ms = 1
            if first_item_ms is not None and first_item_ms >= send_ms:
                ttft_ms = first_item_ms - send_ms
                if ttft_ms > duration_ms:
                    duration_ms = ttft_ms
            if first_msg_ms is not None and first_msg_ms >= send_ms:
                tt_answer_ms = first_msg_ms - send_ms
                if ttft_ms > 0 and tt_answer_ms < ttft_ms:
                    tt_answer_ms = ttft_ms
                if tt_answer_ms > duration_ms:
                    tt_answer_ms = duration_ms
            if thinking_ms > duration_ms:
                thinking_ms = duration_ms

        if not is_compaction and out_t > 0 and duration_ms > 0:
            if ttft_ms > 0 and duration_ms > ttft_ms:
                decode_ms = duration_ms - ttft_ms
                is_buf_reas = (
                    decode_ms < buf_max_dec
                    and first_item_type == "reasoning"
                    and reas_t > 0
                    and reas_t * 20 >= out_t * 3
                    and (thinking_ms <= buf_flush_ms or reas_t * 1000 > thinking_ms * buf_burst_tps)
                )
                is_buf_burst = (
                    ttft_ms * 100 >= duration_ms * max_ttft_pct
                    or (decode_ms < buf_burst_dec and ttft_ms * 100 >= duration_ms * buf_burst_pct)
                    or (
                        first_item_type == "reasoning"
                        and reas_t > 0
                        and thinking_ms <= buf_flush_ms
                        and ttft_ms * 100 >= duration_ms * buf_reas_pct
                        and (decode_ms < buf_burst_dec or ttft_ms >= buf_stall_ttft)
                    )
                )
                is_impossible_reas = (reas_t == 0 and first_item_type == "reasoning")
                is_hung_stall = (
                    decode_ms >= HUNG_DECODE_MIN_MS
                    and out_t * 1000.0 < HUNG_DECODE_MAX_TPS * decode_ms
                )
                if (
                    not is_aborted
                    and not is_impossible_reas
                    and not is_hung_stall
                    and decode_ms >= min_dec_ms
                    and out_t >= min_dec_tok
                    and not is_buf_reas
                    and not is_buf_burst
                ):
                    if lazy_display:
                        if out_t * 1000.0 <= max_speed * decode_ms or round(out_t / (decode_ms / 1000.0), 1) <= max_speed:
                            speed_kind = "decode"
                        elif duration_ms >= 500 and (
                            out_t * 1000.0 <= max_speed * duration_ms or round(out_t / (duration_ms / 1000.0), 1) <= max_speed
                        ):
                            speed_kind = "e2e"
                    else:
                        cand_sp = round(out_t / (decode_ms / 1000.0), 1)
                        if cand_sp <= max_speed:
                            speed = cand_sp
                            speed_kind = "decode"
                        elif duration_ms >= 500:
                            e2e_sp = round(out_t / (duration_ms / 1000.0), 1)
                            if e2e_sp <= max_speed:
                                speed = e2e_sp
                                speed_kind = "e2e"
                elif duration_ms >= 500:
                    if lazy_display:
                        if out_t * 1000.0 <= max_speed * duration_ms or round(out_t / (duration_ms / 1000.0), 1) <= max_speed:
                            speed_kind = "e2e"
                    else:
                        e2e_sp = round(out_t / (duration_ms / 1000.0), 1)
                        if e2e_sp <= max_speed:
                            speed = e2e_sp
                            speed_kind = "e2e"
            elif duration_ms >= 1000 and out_t >= 30:
                if lazy_display:
                    if out_t * 1000.0 <= max_speed * duration_ms or round(out_t / (duration_ms / 1000.0), 1) <= max_speed:
                        speed_kind = "e2e_lower_bound"
                else:
                    lb_sp = round(out_t / (duration_ms / 1000.0), 1)
                    if lb_sp <= max_speed:
                        speed = lb_sp
                        speed_kind = "e2e_lower_bound"

        call_kind = "tool" if (has_tc and not has_msg) else ("mixed" if has_tc else "message")
        model_name = row[5] or "unknown"
        raw_model = row[4] or model_name
        is_promo_p = ts_ms < int(ULTRAFAST_PROMO_END_TS * 1000)
        pk = (model_name, service_tier, is_promo_p)
        if pk not in price_cache:
            price_cache[pk] = res_pm(model_name, service_tier, ts_sec=(ts_ms / 1000.0) if ts_ms > 0 else None)
        pc = price_cache[pk]
        if pc is None:
            cost = None
        else:
            p_in, p_out, p_cr, p_cw, mult = pc
            raw_c = (((uncached_in * p_in) + (cr * p_cr) + (cw * p_cw) + (out_t * p_out)) * 1e-6) * mult
            cost = raw_c if lazy_display else round(raw_c, 6)
        if lazy_display:
            out_append(
                {
                    "session_id": row[0],
                    "source_id": src_intern,
                    "step": row[1],
                    "response_id": row[3],
                    "ts": 0.0,
                    "ts_ms": ts_ms,
                    "time": "",
                    "day": day_str,
                    "model": model_name,
                    "raw_model": raw_model,
                    "effort": effort,
                    "service_tier": service_tier,
                    "originator": row[8] or "Codex",
                    "input_total": inp_total,
                    "input_uncached": uncached_in,
                    "cache_read": cr,
                    "cache_write": cw,
                    "output": out_t,
                    "reasoning_tokens": reas_t,
                    "answer_tokens": ans_t,
                    "tokens": inp_total + cw + out_t,
                    "cache_hit": 0.0,
                    "cost": cost,
                    "ttft_ms": ttft_ms,
                    "tt_answer_ms": tt_answer_ms,
                    "thinking_ms": thinking_ms,
                    "duration_ms": duration_ms,
                    "decode_ms": decode_ms,
                    "speed": 0.0,
                    "speed_kind": speed_kind,
                    "timing_source": timing_source,
                    "first_item_type": first_item_type,
                    "call_kind": call_kind,
                    "is_aborted": is_aborted,
                }
            )
        else:
            cache_hit = round(cr / inp_total, 4) if inp_total > 0 else 0.0
            out_append(
                {
                    "session_id": row[0],
                    "source_id": src_intern,
                    "step": row[1],
                    "response_id": row[3],
                    "ts": round(ts_ms / 1000.0, 3),
                    "ts_ms": ts_ms,
                    "time": time_str,
                    "day": day_str,
                    "model": model_name,
                    "raw_model": raw_model,
                    "effort": effort,
                    "service_tier": service_tier,
                    "originator": row[8] or "Codex",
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
                    "is_aborted": is_aborted,
                }
            )
    return out_list


def _enrich_packed_hist_row(
    row: tuple[Any, ...],
    tz_sig: tuple[Any, ...] | None = None,
    *,
    source_id: str = "primary",
) -> dict[str, Any]:
    """Directly enrich an already-validated historical 23-tuple without allocating an intermediate raw dict."""
    ts_ms: int = row[2]
    time_str, day_str = _format_local_ts_day(ts_ms, tz_sig)
    out_t = row[12]
    if out_t < 0:
        out_t = 0
    reas_t = row[13]
    if reas_t < 0:
        reas_t = 0
    elif reas_t > out_t:
        reas_t = out_t
    ans_t = out_t - reas_t
    inp_total = row[9]
    if inp_total < 0:
        inp_total = 0
    cr = row[10]
    if cr < 0:
        cr = 0
    elif cr > inp_total:
        cr = inp_total
    cw = row[11]
    if cw < 0:
        cw = 0
    uncached_in = inp_total - cr

    service_tier = _sanitize_tier(row[7])
    effort = _sanitize_effort(row[6])

    flags: int = row[21]
    has_tc = bool(flags & 1)
    has_msg = bool(flags & 2)
    is_compaction = bool(flags & 4)
    is_aborted = bool(flags & 16)

    send_ms: int | None = None
    first_item_ms: int | None = None
    first_item_type = ""
    first_msg_ms: int | None = None
    thinking_ms = 0
    done_ms = ts_ms
    timing_source = "none"

    prev_b = row[14]
    if not is_compaction and prev_b is not None:
        max_gap = 180_000 if row[15] == "prev_turn" else 600_000
        gap = ts_ms - prev_b
        if 0 < gap <= max_gap:
            send_ms = prev_b
            d_cand = row[20]
            rm_ms = row[18]
            rf_ms = row[16]
            r_ms = row[19]
            thinking_ms = r_ms if r_ms > 0 else 0
            if rf_ms is not None and prev_b <= rf_ms <= ts_ms:
                first_item_ms = rf_ms
                first_item_type = row[17]
                timing_source = "rollout"
            if rm_ms is not None and prev_b <= rm_ms <= ts_ms:
                first_msg_ms = rm_ms
            if d_cand is not None and prev_b <= d_cand <= ts_ms:
                done_ms = d_cand
            if first_item_ms is not None and done_ms <= first_item_ms and ts_ms > first_item_ms:
                done_ms = ts_ms
            is_stale_reas_done = (
                first_item_ms is not None
                and first_item_type == "reasoning"
                and (
                    done_ms <= first_item_ms + thinking_ms + 50
                    or (first_msg_ms is not None and done_ms < first_msg_ms)
                )
            )
            row_iids = row[22]
            has_trailing_reas = bool(flags & 8) or (
                isinstance(row_iids, (tuple, list))
                and 0 < len(row_iids) < 24
                and isinstance(row_iids[-1], str)
                and row_iids[-1].startswith("rs_")
            )
            is_trailing_reas_done = bool(has_trailing_reas and (not has_tc or bool(row[3])))
            if (
                (
                    (((not has_tc and not has_msg) or is_stale_reas_done) and (rm_ms is None or done_ms <= rm_ms + 500))
                    or is_trailing_reas_done
                )
                and ans_t >= 20
                and done_ms < ts_ms - 500
            ):
                done_ms = ts_ms
            if timing_source == "none":
                timing_source = "rollout_dur_only"

    ttft_ms = 0
    tt_answer_ms = 0
    duration_ms = 0
    decode_ms = 0
    speed = 0.0
    speed_kind = "none"

    if send_ms is not None and done_ms >= send_ms:
        duration_ms = done_ms - send_ms
        if duration_ms < 1:
            duration_ms = 1
        if first_item_ms is not None and first_item_ms >= send_ms:
            ttft_ms = first_item_ms - send_ms
            if ttft_ms > duration_ms:
                duration_ms = ttft_ms
        if first_msg_ms is not None and first_msg_ms >= send_ms:
            tt_answer_ms = first_msg_ms - send_ms
            if ttft_ms > 0 and tt_answer_ms < ttft_ms:
                tt_answer_ms = ttft_ms
            if tt_answer_ms > duration_ms:
                tt_answer_ms = duration_ms
        if thinking_ms > duration_ms:
            thinking_ms = duration_ms

    if not is_compaction and out_t > 0 and duration_ms > 0:
        if ttft_ms > 0 and duration_ms > ttft_ms:
            decode_ms = duration_ms - ttft_ms
            is_buf_reas = (
                decode_ms < BUFFERED_REASONING_MAX_DECODE_MS
                and first_item_type == "reasoning"
                and reas_t > 0
                and reas_t * 20 >= out_t * 3
                and (
                    thinking_ms <= BUFFERED_REASONING_FLUSH_MS
                    or reas_t * 1000 > thinking_ms * BUFFERED_REASONING_BURST_TPS
                )
            )
            is_buf_burst = (
                ttft_ms * 100 >= duration_ms * MAX_TTFT_RATIO_PCT
                or (
                    decode_ms < BUFFERED_BURST_MAX_DECODE_MS
                    and ttft_ms * 100 >= duration_ms * BUFFERED_BURST_TTFT_RATIO_PCT
                )
                or (
                    first_item_type == "reasoning"
                    and reas_t > 0
                    and thinking_ms <= BUFFERED_REASONING_FLUSH_MS
                    and ttft_ms * 100 >= duration_ms * BUFFERED_REAS_TTFT_RATIO_PCT
                    and (decode_ms < BUFFERED_BURST_MAX_DECODE_MS or ttft_ms >= BUFFERED_STALL_MIN_TTFT_MS)
                )
            )
            is_impossible_reas = (reas_t == 0 and first_item_type == "reasoning")
            is_hung_stall = (
                decode_ms >= HUNG_DECODE_MIN_MS
                and out_t * 1000.0 < HUNG_DECODE_MAX_TPS * decode_ms
            )
            if (
                not is_aborted
                and not is_impossible_reas
                and not is_hung_stall
                and decode_ms >= MIN_STEADY_DECODE_MS
                and out_t >= MIN_STEADY_DECODE_TOKENS
                and not is_buf_reas
                and not is_buf_burst
            ):
                cand_sp = round(out_t / (decode_ms / 1000.0), 1)
                if cand_sp <= MAX_DECODE_SPEED_TPS:
                    speed = cand_sp
                    speed_kind = "decode"
                elif duration_ms >= 500:
                    e2e_sp = round(out_t / (duration_ms / 1000.0), 1)
                    if e2e_sp <= MAX_DECODE_SPEED_TPS:
                        speed = e2e_sp
                        speed_kind = "e2e"
            elif duration_ms >= 500:
                e2e_sp = round(out_t / (duration_ms / 1000.0), 1)
                if e2e_sp <= MAX_DECODE_SPEED_TPS:
                    speed = e2e_sp
                    speed_kind = "e2e"
        elif duration_ms >= 1000 and out_t >= 30:
            lb_sp = round(out_t / (duration_ms / 1000.0), 1)
            if lb_sp <= MAX_DECODE_SPEED_TPS:
                speed = lb_sp
                speed_kind = "e2e_lower_bound"

    call_kind = "tool" if (has_tc and not has_msg) else ("mixed" if has_tc else "message")
    model_name = row[5] or "unknown"
    raw_model = row[4] or model_name
    cost = estimate_cost(model_name, inp_total, cr, cw, out_t, service_tier=service_tier, ts_ms=ts_ms)
    cache_hit = round(cr / inp_total, 4) if inp_total > 0 else 0.0
    return {
        "session_id": row[0],
        "source_id": sys.intern(source_id or "primary"),
        "step": row[1],
        "response_id": row[3],
        "ts": round(ts_ms / 1000.0, 3),
        "ts_ms": ts_ms,
        "time": time_str,
        "day": day_str,
        "model": model_name,
        "raw_model": raw_model,
        "effort": effort,
        "service_tier": service_tier,
        "originator": row[8] or "Codex",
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
        "is_aborted": is_aborted,
    }


def _unpack_raw_record_one(row: tuple[Any, ...] | list[Any]) -> dict[str, Any]:
    flags = row[21] if _is_strict_int(row[21]) else 0
    return {
        "thread_id": row[0],
        "step": row[1],
        "ts_ms": row[2],
        "response_id": row[3],
        "raw_model": row[4],
        "model": row[5],
        "effort": row[6],
        "service_tier": row[7],
        "originator": row[8],
        "input_total": row[9],
        "cache_read": row[10],
        "cache_write": row[11],
        "output": row[12],
        "reasoning_tokens": row[13],
        "prev_boundary_ms": row[14],
        "prev_boundary_kind": row[15],
        "rollout_first_item_ms": row[16],
        "rollout_first_item_type": row[17],
        "rollout_first_msg_ms": row[18],
        "rollout_reasoning_ms": row[19],
        "rollout_last_item_done_ms": row[20],
        "has_tool_call": bool(flags & 1),
        "has_message": bool(flags & 2),
        "is_compaction": bool(flags & 4),
        "trailing_reasoning": bool(flags & 8),
        "is_aborted": bool(flags & 16),
        "item_ids": list(row[22]) if row[22] else [],
    }


def _unpack_raw_records(rows: Any) -> list[dict[str, Any]] | None:
    validated = _validate_packed_rows(rows)
    if validated is None:
        return None
    return [_unpack_raw_record_one(r) for r in validated]


class ZstRolloutCache:
    """Monthly-sharded, non-blocking, low-impact background cache for compressed *.jsonl.zst sessions.

    Zero-damage guarantees:
    - Strictly read-only on ~/.codex/; never creates or modifies files inside ~/.codex/.
    - Never blocks foreground queries; returns already-indexed shards immediately while a single
      cooperatively-paced daemon thread incrementally indexes uncached .jsonl.zst newest-first.
    - Stores compact packed tuples in RAM (~7x lower footprint than raw dicts) and persists only
      dirty YYYY-MM shards atomically (0600, gzip level 1), self-healing corrupt shards.
    """

    def __init__(self, *, allow_background: bool = False) -> None:
        self._shard_dir = _cache_dir() / f"zst-cache-v{CACHE_VERSION}"
        self._allow_bg = allow_background
        self._lock = threading.RLock()
        self._init_lock = threading.Lock()
        self._shard_write_lock = threading.Lock()
        self._manifest_lock = threading.Lock()
        self._loaded_disk = False
        self._loaded_zst_disk = False
        self._loaded_jsonl_disk = False
        self._retain_rows_since_ms = 0
        self._unloaded_months: set[str] = set()
        self._enabled_epoch = 0
        self._evict_gen = 0
        self._home_sig = ""
        # rel_key -> {"sig", "month", "max_ts", "rows": list[tuple], "quotas": dict}
        self._entries: dict[str, dict[str, Any]] = {}
        # Permanent corrupt/decode failures persisted per shard: rel_key -> sig
        self._failed_sigs: dict[str, str] = {}
        # Non-retryable PermissionError (e.g. cross-user 0600 files): rel_key -> sig (auto-clears if file becomes readable)
        self._unreadable_sigs: dict[str, str] = {}
        # Transient OSError retries (in-memory backoff): rel_key -> (sig, count, next_retry_mono)
        self._transient_fails: dict[str, tuple[str, int, float]] = {}
        self._zst_gen = 0
        self._disc_key: tuple[Any, ...] | None = None
        self._disc_ts = 0.0
        self._disc_files: list[tuple[str, Path, str, str, bool]] = []  # (rel_key, path, sig, source_id, is_zst)
        self._disc_cache: dict[tuple[Any, ...], tuple[float, list[tuple[str, Path, str, str, bool]]]] = {}
        self._stop_event = threading.Event()
        self._cancel_event = threading.Event()
        self._wake_event = threading.Event()
        self._bg_thread: threading.Thread | None = None
        self._bg_running = False
        self._bg_pending_count = 0
        self._bg_target: tuple[Any, ...] | None = None
        self._enabled = True

    def request_stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._cancel_event.set()
        self._wake_event.set()

    def stop(self) -> None:
        self.request_stop()
        t = self._bg_thread
        if t is not None and t.is_alive():
            t.join(timeout=1.2)

    def is_bg_indexing(self) -> bool:
        with self._lock:
            return bool(self._bg_running and self._bg_thread is not None and self._bg_thread.is_alive())

    def invalidate_discovery(self) -> None:
        with self._lock:
            self._disc_key = None
            self._disc_ts = 0.0
            self._disc_cache.clear()

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            if not enabled:
                was_enabled = self._enabled
                self._enabled = False
                # Release .jsonl.zst RAM immediately when user turns off .jsonl.zst indexing;
                # keep cold plain .jsonl entries intact (separate jsonl-* shards never clobber .zst shards).
                drop_zst = [k for k in self._entries.keys() if not k.endswith(".jsonl")]
                drop_tf = [k for k in self._transient_fails.keys() if not k.endswith(".jsonl")]
                drop_um = [m for m in self._unloaded_months if not m.startswith("jsonl-")]
                if drop_zst or drop_tf or drop_um or self._loaded_zst_disk or was_enabled:
                    self._enabled_epoch += 1
                    self._cancel_event.set()
                    for k in drop_zst:
                        self._entries.pop(k, None)
                    for k in drop_tf:
                        self._transient_fails.pop(k, None)
                    for m in drop_um:
                        self._unloaded_months.discard(m)
                    self._loaded_zst_disk = False
                    if not self._entries:
                        self._loaded_jsonl_disk = False
                        self._loaded_disk = False
                    self._zst_gen += 1
            else:
                self._enabled = True
                if not self._stop_event.is_set() and self._cancel_event.is_set():
                    # Allocate a fresh per-epoch cancel event so any older in-flight epoch stays cancelled!
                    self._cancel_event = threading.Event()

    def _reset_if_home_changed(self, codex_home: Path) -> None:
        hsig = str(codex_home)
        with self._lock:
            if self._home_sig and self._home_sig != hsig:
                self._enabled_epoch += 1
                self._cancel_event.set()
                if not self._stop_event.is_set():
                    self._cancel_event = threading.Event()
                self._entries.clear()
                self._failed_sigs.clear()
                self._unreadable_sigs.clear()
                self._transient_fails.clear()
                self._unloaded_months.clear()
                self._disc_key = None
                self._disc_ts = 0.0
                self._disc_files = []
                self._disc_cache.clear()
                self._loaded_disk = False
                self._loaded_zst_disk = False
                self._loaded_jsonl_disk = False
                self._zst_gen += 1
            self._home_sig = hsig

    @staticmethod
    def _normalize_sources(
        codex_home: Path,
        sources: list[dict[str, Any]] | tuple[tuple[str, Path, Path], ...] | None,
    ) -> tuple[tuple[str, Path, Path], ...]:
        if sources is None:
            try:
                res = codex_home.resolve()
            except OSError:
                res = codex_home
            return (("primary", codex_home, res),)
        out: list[tuple[str, Path, Path]] = []
        for s in sources:
            if isinstance(s, tuple) and len(s) == 3:
                out.append((str(s[0]), Path(s[1]), Path(s[2])))
            elif isinstance(s, dict) and s.get("enabled", True):
                sp = Path(s["path"])
                sr = Path(s.get("resolved") or sp)
                out.append((str(s["id"]), sp, sr))
        if not out:
            try:
                res = codex_home.resolve()
            except OSError:
                res = codex_home
            return (("primary", codex_home, res),)
        return tuple(out)

    @staticmethod
    def _parse_shard_file(sp: Path) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
        raw = json.loads(_read_bounded_gzip(sp).decode("utf-8"))
        loaded: dict[str, dict[str, Any]] = {}
        loaded_failed: dict[str, str] = {}
        if not isinstance(raw, dict) or raw.get("version") != CACHE_VERSION or not isinstance(raw.get("files"), dict):
            return loaded, loaded_failed
        shard_rev = _safe_int(raw.get("parser_rev"), 1)
        raw_month = _clean_str(raw.get("month") or sp.name[:-8], 16)
        if not _RE_VALID_SHARD_MONTH.match(raw_month):
            raw_month = _zst_shard_month(sp.name)
        raw_files = raw.pop("files")
        fmap = raw.pop("failed", None)
        del raw
        shared_str_cache: dict[str, str] = {}
        for k in list(raw_files.keys()):
            ent = raw_files.pop(k, None)
            if not isinstance(k, str) or not isinstance(ent, dict):
                continue
            sig = ent.get("sig")
            if not isinstance(sig, str):
                continue
            if "r" in ent:
                raw_r = ent.pop("r", None)
                rows = _validate_packed_rows(raw_r, str_cache=shared_str_cache)
                del raw_r
                if rows is None:
                    continue
            else:
                recs = ent.pop("records", None)
                if not isinstance(recs, list) or not all(_is_valid_cached_raw_record(r) for r in recs):
                    continue
                rows = _pack_raw_records(recs)
                del recs
            # Selective migration:
            # - rev < 4: re-parse older legacy token_count files (empty response_id)
            # - rev < 5: re-parse only files containing candidate server-side compaction records
            # - rev 4..5: re-parse empty entries (flattened-ts forked rollouts previously wiped by ForkReplayGuard)
            if shard_rev < 4 and rows and not rows[0][3]:
                continue
            if shard_rev < 5 and rows and any(
                (r[21] & 3) == 0 and r[16] is None and r[13] == 0 and r[12] >= 1000 and r[9] >= 50_000
                for r in rows
            ):
                continue
            if 4 <= shard_rev < 6 and not rows:
                continue
            if shard_rev < 6 and rows and any(
                r[15] == "compacted"
                and (r[21] & 7) == 0
                and r[16] is None
                and r[14] is not None
                and 0 <= (r[2] - r[14]) <= 2_000
                for r in rows
            ):
                continue
            if shard_rev < 7 and rows and any(
                (r[13] == 0 and r[17] == "reasoning")
                or ((r[21] & 8) == 0 and len(r[22]) >= 24)
                or (
                    len(r[22]) >= 2
                    and len({p for x in r[22] if (p := _openai_id_prefix(x))}) > 1
                )
                for r in rows
            ):
                continue
            quotas = ent.get("quotas")
            if not isinstance(quotas, dict):
                quotas = {}
            min_ts = min((r[2] for r in rows), default=0)
            max_ts = max((r[2] for r in rows), default=0)
            loaded[k] = {
                "sig": sig,
                "month": raw_month,
                "min_ts": min_ts,
                "max_ts": max_ts,
                "row_count": len(rows),
                "rows": rows,
                "quotas": quotas,
            }
        del raw_files
        if isinstance(fmap, dict):
            for fk, fsig in fmap.items():
                if isinstance(fk, str) and isinstance(fsig, str):
                    loaded_failed[fk] = fsig
        return loaded, loaded_failed

    @property
    def _manifest_path(self) -> Path:
        return self._shard_dir / "manifest.json"

    def _read_manifest_disk(self) -> dict[str, Any]:
        mp = self._manifest_path
        if not mp.is_file():
            return {}
        try:
            raw = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            return {}
        if (
            not isinstance(raw, dict)
            or raw.get("version") != CACHE_VERSION
            or _safe_int(raw.get("parser_rev"), 0) != PARSER_REV
            or not isinstance(raw.get("shards"), dict)
        ):
            return {}
        return raw["shards"]

    def _write_manifest_disk(self, shards_map: dict[str, Any]) -> None:
        try:
            _atomic_write_json(
                self._manifest_path,
                {"version": CACHE_VERSION, "parser_rev": PARSER_REV, "shards": shards_map},
                pre_sanitized=True,
            )
        except (OSError, TypeError, ValueError):
            pass

    @staticmethod
    def _manifest_entry_from_parsed(
        shard_sig: str,
        s_files: dict[str, dict[str, Any]],
        s_failed: dict[str, str],
    ) -> dict[str, Any]:
        return {
            "sig": shard_sig,
            "files": {
                k: {
                    "sig": v["sig"],
                    "month": v["month"],
                    "min_ts": _safe_int(v.get("min_ts"), 0),
                    "max_ts": _safe_int(v.get("max_ts"), 0),
                    "row_count": _safe_int(v.get("row_count"), len(v.get("rows") or ())),
                    "quotas": v.get("quotas") or {},
                }
                for k, v in s_files.items()
            },
            "failed": dict(s_failed),
        }

    def get_shard_sigs(self) -> tuple[tuple[str, int, int], ...]:
        if not self._shard_dir.is_dir():
            return ()
        out: list[tuple[str, int, int]] = []
        try:
            with os.scandir(self._shard_dir) as it:
                for e in it:
                    if e.name.endswith(".json.gz") and not e.name.startswith(".tmp-") and e.is_file():
                        try:
                            st = e.stat()
                            out.append((e.name, st.st_size, st.st_mtime_ns))
                        except OSError:
                            continue
        except OSError:
            return ()
        out.sort()
        return tuple(out)

    def stream_entries_rows(
        self,
        tagged_entries: list[tuple[str, dict[str, Any], str]],
        on_entry: Any,
    ) -> None:
        """Stream rows for tagged_entries ONE shard at a time so primary always wins dedup without pinning 400MB in RAM."""
        if not tagged_entries:
            return
        # Split primary vs extra so primary files are ALWAYS ingested before extra sources (deterministic dedup!)
        pri_items: list[tuple[str, dict[str, Any], str]] = []
        ext_items: list[tuple[str, dict[str, Any], str]] = []
        for item in tagged_entries:
            if item[2] == "primary":
                pri_items.append(item)
            else:
                ext_items.append(item)

        def _load_shard_raw(month: str) -> tuple[dict[str, Any] | None, int, bool, str, str]:
            sp = self._shard_dir / f"{month}.json.gz"
            try:
                st_sp = sp.stat()
            except FileNotFoundError:
                return None, PARSER_REV, False, "", "missing"
            except OSError:
                return None, PARSER_REV, False, "", "transient"
            if not sp.is_file():
                return None, PARSER_REV, False, "", "missing"
            shard_sig = f"{st_sp.st_size}:{st_sp.st_mtime_ns}"
            big = st_sp.st_size >= 1_500_000
            try:
                raw_bytes = _read_bounded_gzip(sp)
            except (gzip.BadGzipFile, EOFError, zlib.error, ValueError):
                return None, PARSER_REV, big, shard_sig, "corrupt"
            except OSError:
                return None, PARSER_REV, big, shard_sig, "transient"
            try:
                raw_obj = json.loads(raw_bytes.decode("utf-8"))
                del raw_bytes
                if (
                    isinstance(raw_obj, dict)
                    and raw_obj.get("version") == CACHE_VERSION
                    and isinstance(raw_obj.get("files"), dict)
                ):
                    s_rev = _safe_int(raw_obj.get("parser_rev"), 1)
                    r_files = raw_obj.pop("files")
                    del raw_obj
                    return r_files, s_rev, big, shard_sig, "ok"
                del raw_obj
                return None, PARSER_REV, big, shard_sig, "corrupt"
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, KeyError, TypeError):
                return None, PARSER_REV, big, shard_sig, "corrupt"

        def _process_group(items: list[tuple[str, dict[str, Any], str]]) -> None:
            if not items:
                return
            by_month: dict[str, list[tuple[str, dict[str, Any], str]]] = defaultdict(list)
            for it in items:
                m = str(it[1].get("month") or _zst_shard_month(it[0]))
                by_month[m].append(it)
            for month in sorted(by_month.keys()):
                grp = by_month[month]
                need_disk = any(ent.get("rows") is None for _zk, ent, _sid in grp)
                raw_files: dict[str, Any] | None = None
                shard_rev = PARSER_REV
                shard_big = False
                shard_stat_sig = ""
                shard_status = "ok"
                disk_loaded_once = False
                disk_retried = False
                ghost_evict: list[tuple[str, str]] = []
                corrupt_shard = False
                if need_disk:
                    raw_files, shard_rev, shard_big, shard_stat_sig, shard_status = _load_shard_raw(month)
                    disk_loaded_once = True
                shared_str_cache: dict[str, str] = {}
                for zk, ent, z_sid in grp:
                    rows = ent.get("rows")
                    from_disk = False
                    if rows is None:
                        if raw_files is None and not disk_loaded_once:
                            raw_files, shard_rev, big_now, shard_stat_sig, shard_status = _load_shard_raw(month)
                            shard_big = shard_big or big_now
                            disk_loaded_once = True
                        raw_ent = raw_files.pop(zk, None) if raw_files is not None else None
                        if raw_ent is None and disk_loaded_once and not disk_retried and shard_status != "corrupt":
                            # Retry AT MOST ONCE per month, and only if the shard file changed (or was missing/transient)
                            disk_retried = True
                            should_retry = shard_status in ("missing", "transient")
                            if not should_retry:
                                try:
                                    st_cur = (self._shard_dir / f"{month}.json.gz").stat()
                                    should_retry = f"{st_cur.st_size}:{st_cur.st_mtime_ns}" != shard_stat_sig
                                except OSError:
                                    should_retry = True
                            if should_retry:
                                rf_retry, rev_retry, big_retry, sig_retry, st_retry = _load_shard_raw(month)
                                shard_big = shard_big or big_retry
                                shard_stat_sig = sig_retry
                                shard_status = st_retry
                                if rf_retry is not None:
                                    raw_ent = rf_retry.pop(zk, None)
                                    if raw_ent is not None:
                                        raw_files = rf_retry
                                        shard_rev = rev_retry
                                    else:
                                        rf_retry.clear()
                        if isinstance(raw_ent, dict):
                            if "r" in raw_ent:
                                raw_r = raw_ent.pop("r", None)
                                rows = _validate_packed_rows(raw_r, str_cache=shared_str_cache)
                                del raw_r
                            else:
                                recs = raw_ent.pop("records", None)
                                if isinstance(recs, list) and all(_is_valid_cached_raw_record(r) for r in recs):
                                    rows = _pack_raw_records(recs)
                                del recs
                            if rows and (
                                (shard_rev < 4 and not rows[0][3])
                                or (
                                    shard_rev < 5
                                    and any(
                                        (r[21] & 3) == 0 and r[16] is None and r[13] == 0 and r[12] >= 1000 and r[9] >= 50_000
                                        for r in rows
                                    )
                                )
                                or (
                                    shard_rev < 6
                                    and any(
                                        r[15] == "compacted"
                                        and (r[21] & 7) == 0
                                        and r[16] is None
                                        and r[14] is not None
                                        and 0 <= (r[2] - r[14]) <= 2_000
                                        for r in rows
                                    )
                                )
                            ):
                                rows = None
                            from_disk = True
                        elif shard_status != "transient":
                            ghost_evict.append((zk, str(ent.get("sig") or "")))
                            if shard_status == "corrupt":
                                corrupt_shard = True
                        del raw_ent
                    if rows:
                        on_entry(zk, z_sid, rows)
                    if from_disk:
                        del rows
                # Self-heal permanently missing/corrupt evicted ghost entries so next snapshot re-indexes cleanly
                if corrupt_shard:
                    sp_bad = self._shard_dir / f"{month}.json.gz"
                    with self._shard_write_lock:
                        try:
                            if sp_bad.is_file():
                                sp_bad.unlink()
                        except OSError:
                            pass
                        with self._manifest_lock:
                            cm = self._read_manifest_disk()
                            if cm.pop(sp_bad.name, None) is not None:
                                self._write_manifest_disk(cm)
                    # Evict ALL disk-backed (rows is None) sibling entries from this deleted corrupt month shard
                    with self._lock:
                        corrupt_evicted = False
                        for ek in list(self._entries.keys()):
                            e_obj = self._entries.get(ek)
                            if e_obj is not None and e_obj.get("rows") is None and str(e_obj.get("month") or "") == month:
                                self._entries.pop(ek, None)
                                corrupt_evicted = True
                        if corrupt_evicted:
                            self._zst_gen += 1
                if ghost_evict:
                    evicted_any = False
                    with self._lock:
                        for gk, gsig in ghost_evict:
                            cur_ent = self._entries.get(gk)
                            if cur_ent is not None and cur_ent.get("rows") is None and str(cur_ent.get("sig") or "") == gsig:
                                self._entries.pop(gk, None)
                                evicted_any = True
                        if evicted_any:
                            self._zst_gen += 1
                    if evicted_any and not corrupt_shard:
                        shard_name = f"{month}.json.gz"
                        with self._manifest_lock:
                            cm = self._read_manifest_disk()
                            m_obj = cm.get(shard_name)
                            if isinstance(m_obj, dict) and isinstance(m_obj.get("files"), dict):
                                m_changed = False
                                for gk, _gsig in ghost_evict:
                                    if m_obj["files"].pop(gk, None) is not None:
                                        m_changed = True
                                if not m_obj["files"] and not m_obj.get("failed"):
                                    cm.pop(shard_name, None)
                                    m_changed = True
                                if m_changed:
                                    self._write_manifest_disk(cm)
                # Drop remaining unused entries in this shard immediately before loading the next month
                if raw_files is not None:
                    raw_files.clear()
                    del raw_files
                shared_str_cache.clear()
                if shard_big:
                    gc.collect(0)
                    _release_freed_os_memory()

        _process_group(pri_items)
        _process_group(ext_items)

    def _load_disk_shards(
        self,
        *,
        load_zst: bool = True,
        load_jsonl: bool = True,
        retain_rows_since_ms: int | None = None,
    ) -> None:
        with self._lock:
            if retain_rows_since_ms is not None and retain_rows_since_ms > 0:
                self._retain_rows_since_ms = retain_rows_since_ms
            need_zst = bool(load_zst and self._enabled and not self._loaded_zst_disk)
            need_jsonl = bool(load_jsonl and not self._loaded_jsonl_disk)
            if not need_zst and not need_jsonl:
                return
            my_epoch = self._enabled_epoch
        with self._init_lock:
            with self._lock:
                need_zst = bool(load_zst and self._enabled and not self._loaded_zst_disk)
                need_jsonl = bool(load_jsonl and not self._loaded_jsonl_disk)
                if (not need_zst and not need_jsonl) or (need_zst and self._enabled_epoch != my_epoch):
                    return
            _cleanup_stale_tmp_files(self._shard_dir)
            loaded: dict[str, dict[str, Any]] = {}
            loaded_failed: dict[str, str] = {}
            unloaded_months: set[str] = set()
            with self._lock:
                eff_retain = (
                    retain_rows_since_ms
                    if (retain_rows_since_ms is not None and retain_rows_since_ms > 0)
                    else self._retain_rows_since_ms
                )
            evict_before = eff_retain if eff_retain > 0 else 0
            if evict_before > 0:
                with self._manifest_lock:
                    manifest_shards = self._read_manifest_disk()
            else:
                manifest_shards = {}
            manifest_updates: dict[str, Any] = {}
            manifest_removals: set[str] = set()
            live_shard_names: set[str] = set()

            if self._shard_dir.is_dir():
                try:
                    shard_paths = sorted(
                        p
                        for p in self._shard_dir.iterdir()
                        if p.is_file()
                        and not p.name.startswith(".tmp-")
                        and p.name.endswith(".json.gz")
                    )
                except OSError:
                    # Do NOT mark loaded when iterdir() failed transiently (would risk wiping unread shards!)
                    return
                for sp in shard_paths:
                    live_shard_names.add(sp.name)
                    is_jsonl_shard = sp.name.startswith("jsonl-")
                    if is_jsonl_shard and not need_jsonl:
                        continue
                    if not is_jsonl_shard and not need_zst:
                        continue
                    shard_sig = ""
                    if evict_before > 0:
                        try:
                            st_sp = sp.stat()
                            shard_sig = f"{st_sp.st_size}:{st_sp.st_mtime_ns}"
                        except OSError:
                            unloaded_months.add(_zst_shard_month(sp.name[:-8]))
                            continue
                        m_ent = manifest_shards.get(sp.name)
                        if (
                            isinstance(m_ent, dict)
                            and m_ent.get("sig") == shard_sig
                            and isinstance(m_ent.get("files"), dict)
                        ):
                            m_files = m_ent["files"]
                            # Only skip decompressing if EVERY file in this shard is strictly historical (< evict_before)
                            all_hist = all(
                                isinstance(fv, dict) and _safe_int(fv.get("max_ts"), 0) < evict_before
                                for fv in m_files.values()
                            )
                            if all_hist:
                                for fk, fv in m_files.items():
                                    if isinstance(fk, str) and isinstance(fv, dict) and isinstance(fv.get("sig"), str):
                                        loaded[fk] = {
                                            "sig": fv["sig"],
                                            "month": str(fv.get("month") or _zst_shard_month(sp.name[:-8])),
                                            "min_ts": _safe_int(fv.get("min_ts"), 0),
                                            "max_ts": _safe_int(fv.get("max_ts"), 0),
                                            "row_count": _safe_int(fv.get("row_count"), 0),
                                            "rows": None,
                                            "quotas": fv.get("quotas") if isinstance(fv.get("quotas"), dict) else {},
                                        }
                                m_fail = m_ent.get("failed")
                                if isinstance(m_fail, dict):
                                    for fk, fsig in m_fail.items():
                                        if isinstance(fk, str) and isinstance(fsig, str):
                                            loaded_failed[fk] = fsig
                                continue
                    try:
                        s_files, s_failed = self._parse_shard_file(sp)
                        if evict_before > 0:
                            if shard_sig:
                                manifest_updates[sp.name] = self._manifest_entry_from_parsed(shard_sig, s_files, s_failed)
                            for v in s_files.values():
                                if _safe_int(v.get("max_ts"), 0) < evict_before:
                                    v["rows"] = None
                        loaded.update(s_files)
                        loaded_failed.update(s_failed)
                    except (gzip.BadGzipFile, EOFError, zlib.error, json.JSONDecodeError, ValueError, KeyError):
                        # Self-heal corrupt shard so it never crashes subsequent queries or restarts
                        try:
                            sp.unlink()
                        except OSError:
                            pass
                        manifest_removals.add(sp.name)
                        continue
                    except OSError:
                        # Transient I/O / permission / EMFILE error: skip without deleting AND mark month unloaded so saves never overwrite it
                        unloaded_months.add(_zst_shard_month(sp.name[:-8]))
                        continue
                if evict_before > 0 and (manifest_updates or manifest_removals or manifest_shards):
                    with self._manifest_lock:
                        cur_manifest = self._read_manifest_disk()
                        dirty_m = False
                        for rm_name in manifest_removals:
                            if cur_manifest.pop(rm_name, None) is not None:
                                dirty_m = True
                        for sn in list(cur_manifest.keys()):
                            if sn not in live_shard_names and not (self._shard_dir / sn).is_file():
                                cur_manifest.pop(sn, None)
                                dirty_m = True
                        if manifest_updates:
                            cur_manifest.update(manifest_updates)
                            dirty_m = True
                        if dirty_m:
                            self._write_manifest_disk(cur_manifest)
                    if manifest_updates:
                        gc.collect(0)
                        _release_freed_os_memory()
            with self._lock:
                allow_zst = bool(need_zst and self._enabled and self._enabled_epoch == my_epoch)
                changed = False
                for k, v in loaded.items():
                    is_jl = k.endswith(".jsonl") or str(v.get("month") or "").startswith("jsonl-")
                    if not is_jl and not allow_zst:
                        continue
                    if k not in self._entries:
                        self._entries[k] = v
                        changed = True
                for fk, fsig in loaded_failed.items():
                    is_jl = fk.endswith(".jsonl")
                    if not is_jl and not allow_zst:
                        continue
                    if fk not in self._entries and fk not in self._failed_sigs:
                        self._failed_sigs[fk] = fsig
                for um in unloaded_months:
                    if um.startswith("jsonl-") or allow_zst:
                        self._unloaded_months.add(um)
                if allow_zst:
                    self._loaded_zst_disk = True
                if need_jsonl:
                    self._loaded_jsonl_disk = True
                if self._loaded_zst_disk or self._loaded_jsonl_disk:
                    self._loaded_disk = True
                if changed:
                    self._zst_gen += 1

    def _save_dirty_months(self, months: set[str], *, expected_epoch: int | None = None) -> None:
        if not months:
            return
        # Serialize all disk shard writes so concurrent fg eviction & bg indexing never clobber each other,
        # while still keeping self._lock released during gzip compression and disk I/O!
        with self._shard_write_lock:
            manifest_updates: dict[str, Any] = {}
            manifest_removals: set[str] = set()
            for month in sorted(months):
                if not _RE_VALID_SHARD_MONTH.match(month):
                    continue
                is_jsonl_month = month.startswith("jsonl-")
                shard_path = self._shard_dir / f"{month}.json.gz"
                with self._lock:
                    family_loaded = self._loaded_jsonl_disk if is_jsonl_month else self._loaded_zst_disk
                    if not family_loaded:
                        continue
                    if not is_jsonl_month and not self._enabled:
                        continue
                    if expected_epoch is not None and not is_jsonl_month and self._enabled_epoch != expected_epoch:
                        continue
                    is_unloaded = month in self._unloaded_months
                    need_disk_rows = any(
                        ent.get("month") == month and ent.get("rows") is None
                        for ent in self._entries.values()
                    )
                disk_rows_map: dict[str, list[tuple[Any, ...]]] = {}
                if is_unloaded or need_disk_rows:
                    # Load the shard from disk to preserve unloaded entries and any evicted historical rows
                    if shard_path.is_file():
                        try:
                            s_files, s_failed = self._parse_shard_file(shard_path)
                        except (gzip.BadGzipFile, EOFError, zlib.error, json.JSONDecodeError, ValueError, TypeError, KeyError, AttributeError):
                            s_files, s_failed = {}, {}
                        except OSError:
                            continue
                        for dk, dv in s_files.items():
                            if dv.get("rows") is not None:
                                disk_rows_map[dk] = dv["rows"]
                        if is_unloaded:
                            with self._lock:
                                family_loaded_u = self._loaded_jsonl_disk if is_jsonl_month else self._loaded_zst_disk
                                if not family_loaded_u:
                                    continue
                                if not is_jsonl_month and (not self._enabled or (expected_epoch is not None and self._enabled_epoch != expected_epoch)):
                                    continue
                                for k, v in s_files.items():
                                    if k not in self._entries:
                                        self._entries[k] = v
                                for fk, fsig in s_failed.items():
                                    if fk not in self._entries and fk not in self._failed_sigs:
                                        self._failed_sigs[fk] = fsig
                                self._unloaded_months.discard(month)
                    elif is_unloaded:
                        with self._lock:
                            self._unloaded_months.discard(month)
                with self._lock:
                    family_loaded_w = self._loaded_jsonl_disk if is_jsonl_month else self._loaded_zst_disk
                    if not family_loaded_w:
                        continue
                    if not is_jsonl_month and (not self._enabled or (expected_epoch is not None and self._enabled_epoch != expected_epoch)):
                        continue
                    retain_ms = self._retain_rows_since_ms
                    shard_files: dict[str, dict[str, Any]] = {}
                    month_meta: dict[str, dict[str, Any]] = {}
                    missing_evicted: list[str] = []
                    for k, ent in list(self._entries.items()):
                        if ent.get("month") != month:
                            continue
                        rws = ent.get("rows")
                        if rws is None:
                            rws = disk_rows_map.get(k)
                            if rws is None:
                                # Evicted rows missing from corrupt/missing/migrated disk shard -> drop ghost entry so indexer self-heals!
                                missing_evicted.append(k)
                                continue
                        shard_files[k] = {"sig": ent["sig"], "r": rws, "quotas": ent["quotas"]}
                        month_meta[k] = {
                            "sig": ent["sig"],
                            "month": month,
                            "min_ts": _safe_int(ent.get("min_ts"), 0),
                            "max_ts": _safe_int(ent.get("max_ts"), 0),
                            "row_count": len(rws),
                            "quotas": ent["quotas"],
                        }
                    if missing_evicted:
                        for mk in missing_evicted:
                            self._entries.pop(mk, None)
                        self._zst_gen += 1
                    shard_failed = {
                        fk: fsig
                        for fk, fsig in self._failed_sigs.items()
                        if _zst_shard_month(fk) == month
                    }
                try:
                    if shard_files or shard_failed:
                        payload = {
                            "version": CACHE_VERSION,
                            "parser_rev": PARSER_REV,
                            "month": month,
                            "files": shard_files,
                            "failed": shard_failed,
                        }
                        _atomic_write_json_gz(shard_path, payload, pre_sanitized=True)
                        try:
                            st_w = shard_path.stat()
                            manifest_updates[shard_path.name] = {
                                "sig": f"{st_w.st_size}:{st_w.st_mtime_ns}",
                                "files": month_meta,
                                "failed": dict(shard_failed),
                            }
                        except OSError:
                            pass
                        if retain_ms > 0:
                            with self._lock:
                                evicted_any = False
                                for k, m_ent in month_meta.items():
                                    ent_live = self._entries.get(k)
                                    # Copy-on-evict + sig verification: never mutate dicts already handed to foreground readers!
                                    if (
                                        ent_live is not None
                                        and ent_live.get("rows") is not None
                                        and ent_live.get("sig") == m_ent["sig"]
                                        and _safe_int(ent_live.get("max_ts"), 0) < retain_ms
                                    ):
                                        self._entries[k] = {**ent_live, "rows": None}
                                        evicted_any = True
                                if evicted_any:
                                    self._evict_gen += 1
                    elif shard_path.is_file():
                        shard_path.unlink()
                        manifest_removals.add(shard_path.name)
                except (OSError, ValueError, TypeError):
                    pass
            if manifest_updates or manifest_removals:
                with self._manifest_lock:
                    cur_manifest = self._read_manifest_disk()
                    for rm_name in manifest_removals:
                        cur_manifest.pop(rm_name, None)
                    cur_manifest.update(manifest_updates)
                    self._write_manifest_disk(cur_manifest)

    def _discover_zst(
        self,
        codex_home: Path,
        include_archived: bool,
        *,
        force: bool = False,
        sources: tuple[tuple[str, Path, Path], ...] | None = None,
        include_zst: bool = True,
        cold_cutoff_sec: int | None = None,
        cold_jsonl_override: list[tuple[str, Path, str, str]] | None = None,
    ) -> tuple[list[tuple[str, Path, str, str, bool]], bool]:
        now = time.monotonic()
        src_tuple = self._normalize_sources(codex_home, sources)
        src_sig = tuple((sid, str(sp)) for sid, sp, _sr in src_tuple)
        dkey = (src_sig, bool(include_zst), bool(include_archived))
        cached_zst: list[tuple[str, Path, str, str, bool]] | None = None
        did_scan = False
        if not force:
            with self._lock:
                if self._disc_key is None:
                    self._disc_cache.clear()
                else:
                    disc_hit = self._disc_cache.get(dkey)
                    if disc_hit is not None and (now - disc_hit[0]) < ZST_DISCOVERY_TTL_SEC:
                        cached_zst = [x for x in disc_hit[1] if x[4]]
                    elif self._disc_key == dkey and (now - self._disc_ts) < ZST_DISCOVERY_TTL_SEC:
                        cached_zst = [x for x in self._disc_files if x[4]]

        if cached_zst is None:
            zst_found: list[tuple[str, Path, str, str, bool]] = []
            if include_zst:
                for sid, s_home, s_res in src_tuple:
                    ordered_roots = [s_home / "sessions"]
                    if include_archived:
                        ordered_roots.append(s_home / "archived_sessions")
                    for root in ordered_roots:
                        if not root.is_dir():
                            continue
                        bucket = _scan_files_by_suffix(root, ".jsonl.zst")
                        # Newest-first by filename so recent months index first!
                        bucket.sort(key=lambda pair: pair[0].name, reverse=True)
                        for p, st in bucket:
                            sig = f"{st.st_size}:{st.st_mtime_ns}"
                            ckey = _source_cache_key(sid, p, s_home, home_resolved=s_res)
                            zst_found.append((ckey, p, sig, sid, True))
            did_scan = True
        else:
            zst_found = cached_zst

        cold_found: list[tuple[str, Path, str, str, bool]] = []
        if cold_jsonl_override is not None:
            for ckey, p, sig, sid in cold_jsonl_override:
                cold_found.append((ckey, p, sig, sid, False))
        elif cold_cutoff_sec is not None:
            raw_cold: list[tuple[str, Path, str, str, bool]] = []
            for sid, s_home, s_res in src_tuple:
                ordered_roots = [s_home / "sessions"]
                if include_archived:
                    ordered_roots.append(s_home / "archived_sessions")
                for root in ordered_roots:
                    if not root.is_dir():
                        continue
                    bucket = _scan_files_by_suffix(root, ".jsonl")
                    bucket.sort(key=lambda pair: pair[0].name, reverse=True)
                    for p, st in bucket:
                        if st.st_mtime < cold_cutoff_sec:
                            sig = f"{st.st_size}:{st.st_mtime_ns}"
                            ckey = _source_cache_key(sid, p, s_home, home_resolved=s_res)
                            raw_cold.append((ckey, p, sig, sid, False))
            if len(raw_cold) > COLD_JSONL_THRESHOLD:
                cold_found = raw_cold
            did_scan = True

        # Keep primary files ahead of extra sources for deterministic dedup, while sorting newest-first within each group
        combined = zst_found + cold_found
        with self._lock:
            if not self._home_sig or self._home_sig == str(codex_home):
                prev_ent = self._disc_cache.get(dkey)
                entry_ts = now if did_scan else (prev_ent[0] if prev_ent is not None else now)
                if len(self._disc_cache) >= 4 and dkey not in self._disc_cache:
                    oldest_k = min(self._disc_cache, key=lambda k: self._disc_cache[k][0])
                    self._disc_cache.pop(oldest_k, None)
                self._disc_cache[dkey] = (entry_ts, combined)
                if now >= self._disc_ts:
                    self._disc_key = dkey
                    if did_scan:
                        self._disc_ts = now
                    self._disc_files = combined
        return list(combined), did_scan

    def _evict_deleted_keys(
        self,
        codex_home: Path,
        include_archived: bool,
        active_keys: set[str],
        *,
        expected_epoch: int | None = None,
        sources: tuple[tuple[str, Path, Path], ...] | None = None,
        include_zst: bool = True,
        has_cold_jsonl: bool = False,
    ) -> set[str]:
        """Evict cached entries whose underlying archive files truly disappeared from disk."""
        dirty_months: set[str] = set()
        src_tuple = self._normalize_sources(codex_home, sources)
        src_homes = {sid: sp for sid, sp, _sr in src_tuple}
        with self._lock:
            if expected_epoch is not None and self._enabled_epoch != expected_epoch:
                return dirty_months
            dead_entries = [k for k in self._entries.keys() if k not in active_keys]
            dead_failed = [k for k in self._failed_sigs.keys() if k not in active_keys]
            dead_transient = [k for k in self._transient_fails.keys() if k not in active_keys]

        def _should_drop(k: str) -> bool:
            if not include_archived and _is_archived_key(k):
                return False
            is_zst_k = k.endswith(".jsonl.zst")
            if is_zst_k and not include_zst:
                return False
            if not is_zst_k and not has_cold_jsonl:
                return False
            sid = _key_source_id(k)
            shome = src_homes.get(sid)
            if shome is None or not shome.is_dir():
                # Extra source temporarily disabled or offline/unmounted -> preserve warm disk shards!
                return False
            rel = _key_rel_within_source(k)
            if not rel.startswith("ext:") and (shome / rel).is_file():
                return False
            return True

        to_drop_entries = [k for k in dead_entries if _should_drop(k)]
        to_drop_failed = [k for k in dead_failed if _should_drop(k)]
        to_drop_transient = [k for k in dead_transient if _should_drop(k)]
        if not to_drop_entries and not to_drop_failed and not to_drop_transient:
            return dirty_months
        with self._lock:
            if expected_epoch is not None and self._enabled_epoch != expected_epoch:
                return dirty_months
            changed = False
            for k in to_drop_entries:
                ent = self._entries.pop(k, None)
                if ent is not None:
                    dirty_months.add(ent.get("month") or _zst_shard_month(k))
                    changed = True
            for k in to_drop_failed:
                if self._failed_sigs.pop(k, None) is not None:
                    dirty_months.add(_zst_shard_month(k))
            for k in to_drop_transient:
                self._transient_fails.pop(k, None)
            if changed:
                self._zst_gen += 1
        return dirty_months

    def _ensure_bg_thread(
        self,
        codex_home: Path,
        include_archived: bool,
        *,
        sources: tuple[tuple[str, Path, Path], ...] | None = None,
        include_zst: bool = True,
        cold_cutoff_sec: int | None = None,
    ) -> None:
        if not self._allow_bg or self._stop_event.is_set():
            return
        src_tuple = self._normalize_sources(codex_home, sources)
        with self._lock:
            if not self._enabled and cold_cutoff_sec is None:
                return
            if self._cancel_event.is_set() and not self._stop_event.is_set():
                self._cancel_event = threading.Event()
            self._bg_target = (codex_home, src_tuple, bool(include_zst), bool(include_archived), cold_cutoff_sec)
            if self._bg_thread is None or not self._bg_thread.is_alive():
                t = threading.Thread(target=self._bg_loop, name="codex-zst-indexer", daemon=True)
                self._bg_thread = t
                t.start()
            self._wake_event.set()

    def _bg_loop(self) -> None:
        while not self._stop_event.is_set():
            wait_timeout: float | None = None
            backend_ok = _detect_zstd_backend()["name"] != "unavailable"
            with self._lock:
                if self._bg_target is not None and self._transient_fails:
                    _ch, _srcs, inc_zst, inc_arch, cold_cut = self._bg_target
                    retry_times = [
                        tf[2]
                        for k, tf in self._transient_fails.items()
                        if tf[1] < ZST_MAX_TRANSIENT_RETRIES
                        and (inc_arch or not _is_archived_key(k))
                        and ((k.endswith(".jsonl") and cold_cut is not None) or (k.endswith(".jsonl.zst") and inc_zst and self._enabled and backend_ok))
                    ]
                    if retry_times:
                        wait_timeout = max(0.5, min(retry_times) - time.monotonic())
            # Sleep indefinitely in steady state (zero idle wakeups); wake cleanly once if an eligible transient backoff expires
            self._wake_event.wait(timeout=wait_timeout)
            self._wake_event.clear()
            if self._stop_event.is_set():
                return
            with self._lock:
                target = self._bg_target
            if target is None:
                continue
            codex_home, src_tuple, include_zst, include_archived, cold_cutoff_sec = target
            if not include_zst and cold_cutoff_sec is None:
                continue
            self.index_pending_sync(
                codex_home,
                include_archived,
                budget_sec=None,
                cooperative=True,
                sources=src_tuple,
                include_zst=include_zst,
                cold_cutoff_sec=cold_cutoff_sec,
            )

    def index_pending_sync(
        self,
        codex_home: Path,
        include_archived: bool,
        *,
        budget_sec: float | None = None,
        cooperative: bool = False,
        sources: list[dict[str, Any]] | tuple[tuple[str, Path, Path], ...] | None = None,
        include_zst: bool = True,
        cold_cutoff_sec: int | None = None,
        cold_jsonl_override: list[tuple[str, Path, str, str]] | None = None,
    ) -> dict[str, Any]:
        """Incrementally decode uncached .jsonl.zst & cold .jsonl files newest-first and flush dirty monthly shards."""
        self._reset_if_home_changed(codex_home)
        src_tuple = self._normalize_sources(codex_home, sources)
        want_zst = bool(include_zst and (self._enabled or not cooperative))
        want_jsonl = bool(cold_cutoff_sec is not None or cold_jsonl_override)
        default_retain_ms = (int(time.time() // 86400) * 86400 - (SQLITE_SPAN_RETENTION_SEC + 86400)) * 1000
        self._load_disk_shards(
            load_zst=want_zst,
            load_jsonl=want_jsonl,
            retain_rows_since_ms=self._retain_rows_since_ms or default_retain_ms,
        )
        with self._lock:
            run_epoch = self._enabled_epoch
            cancel_ev = self._cancel_event if cooperative else None
            can_zst = bool(want_zst and self._loaded_zst_disk and (self._enabled or not cooperative))
            can_jsonl = bool(want_jsonl and self._loaded_jsonl_disk)
            if not can_zst and not can_jsonl:
                return {} if cooperative else self.get_status(
                    codex_home, include_archived, enabled=include_zst, sources=src_tuple, cold_cutoff_sec=cold_cutoff_sec
                )
        backend = _detect_zstd_backend()["name"]
        if backend == "unavailable" and not can_jsonl:
            return {} if cooperative else self.get_status(
                codex_home, include_archived, enabled=include_zst, sources=src_tuple, cold_cutoff_sec=cold_cutoff_sec
            )

        discovered, _did_scan = self._discover_zst(
            codex_home,
            include_archived,
            force=True,
            sources=src_tuple,
            include_zst=can_zst,
            cold_cutoff_sec=(cold_cutoff_sec if can_jsonl else None),
            cold_jsonl_override=(cold_jsonl_override if can_jsonl else None),
        )
        has_cold = bool(can_jsonl and any(not item[4] for item in discovered))
        active_keys = {item[0] for item in discovered}
        evicted_months = self._evict_deleted_keys(
            codex_home,
            include_archived,
            active_keys,
            expected_epoch=run_epoch,
            sources=src_tuple,
            include_zst=can_zst,
            has_cold_jsonl=has_cold,
        )

        now_mono = time.monotonic()
        with self._lock:
            if cooperative and (not self._enabled and not has_cold):
                return {}
            # Prune non-discovered transient entries so _bg_loop never spin-loops on un-retried keys
            for tk in list(self._transient_fails.keys()):
                if tk not in active_keys and (include_archived or not _is_archived_key(tk)):
                    self._transient_fails.pop(tk, None)
            pending: list[tuple[str, Path, str, str, bool]] = []
            for k, p, sig, sid, is_zst in discovered:
                if is_zst and (backend == "unavailable" or (cooperative and not self._enabled)):
                    continue
                ent = self._entries.get(k)
                if ent is not None and ent.get("sig") == sig:
                    self._transient_fails.pop(k, None)
                    self._unreadable_sigs.pop(k, None)
                    continue
                if self._failed_sigs.get(k) == sig:
                    self._transient_fails.pop(k, None)
                    continue
                if self._unreadable_sigs.get(k) == sig:
                    if not os.access(p, os.R_OK):
                        continue
                    self._unreadable_sigs.pop(k, None)
                tf = self._transient_fails.get(k)
                if tf is not None and tf[0] == sig and (tf[1] >= ZST_MAX_TRANSIENT_RETRIES or now_mono < tf[2]):
                    continue
                pending.append((k, p, sig, sid, is_zst))
            # Index newest filenames first across all sources so recent data appears first
            pending.sort(key=lambda item: item[1].name, reverse=True)
            self._bg_running = bool(pending)
            self._bg_pending_count = len(pending)

        if not pending:
            if evicted_months:
                self._save_dirty_months(evicted_months, expected_epoch=run_epoch)
            return {} if cooperative else self.get_status(
                codex_home, include_archived, enabled=include_zst, sources=src_tuple, cold_cutoff_sec=cold_cutoff_sec
            )

        t_start = time.monotonic()
        dirty_months: set[str] = set(evicted_months)
        batch_count = 0
        last_flush = t_start
        remaining = len(pending)
        cur_bg_key = (codex_home, src_tuple, bool(include_zst), bool(include_archived), cold_cutoff_sec)

        try:
            for rel_key, path, sig, _sid, is_zst in pending:
                if self._stop_event.is_set():
                    break
                if cooperative:
                    with self._lock:
                        if is_zst and (not self._enabled or self._enabled_epoch != run_epoch):
                            continue
                        if self._bg_target is not None and self._bg_target != cur_bg_key:
                            # Target changed mid-scan (e.g. include_archived or extra dirs toggled) -> re-discover promptly
                            self._wake_event.set()
                            break
                if budget_sec is not None and (time.monotonic() - t_start) >= budget_sec:
                    break
                ft0 = time.monotonic()
                try:
                    recs, qmap = parse_rollout_file(
                        path,
                        cancel_event=cancel_ev,
                        strip_old_item_ids=True,
                        raise_on_error=True,
                    )
                except PermissionError:
                    if cancel_ev is not None and cancel_ev.is_set():
                        break
                    with self._lock:
                        if is_zst and self._enabled_epoch != run_epoch:
                            continue
                        self._unreadable_sigs[rel_key] = sig
                        self._transient_fails.pop(rel_key, None)
                        remaining = max(0, remaining - 1)
                        self._bg_pending_count = remaining
                    continue
                except OSError:
                    if cancel_ev is not None and cancel_ev.is_set():
                        break
                    with self._lock:
                        if is_zst and self._enabled_epoch != run_epoch:
                            continue
                        prev_tf = self._transient_fails.get(rel_key)
                        cnt = (prev_tf[1] + 1) if (prev_tf and prev_tf[0] == sig) else 1
                        self._transient_fails[rel_key] = (sig, cnt, time.monotonic() + ZST_TRANSIENT_RETRY_SEC)
                        remaining = max(0, remaining - 1)
                        self._bg_pending_count = remaining
                    continue
                except Exception:
                    if cancel_ev is not None and cancel_ev.is_set():
                        break
                    month = _zst_shard_month(rel_key)
                    with self._lock:
                        if is_zst and (self._enabled_epoch != run_epoch or (cooperative and not self._enabled)):
                            continue
                        self._failed_sigs[rel_key] = sig
                        self._transient_fails.pop(rel_key, None)
                        remaining = max(0, remaining - 1)
                        self._bg_pending_count = remaining
                    dirty_months.add(month)
                    continue

                if cancel_ev is not None and cancel_ev.is_set():
                    break

                month = _zst_shard_month(rel_key)
                rows = _pack_raw_records(recs)
                min_ts = min((r[2] for r in rows), default=0)
                max_ts = max((r[2] for r in rows), default=0)
                with self._lock:
                    if is_zst and (self._enabled_epoch != run_epoch or (cooperative and not self._enabled)):
                        continue
                    self._entries[rel_key] = {
                        "sig": sig,
                        "month": month,
                        "min_ts": min_ts,
                        "max_ts": max_ts,
                        "row_count": len(rows),
                        "rows": rows,
                        "quotas": qmap,
                    }
                    self._failed_sigs.pop(rel_key, None)
                    self._transient_fails.pop(rel_key, None)
                    self._zst_gen += 1
                    remaining = max(0, remaining - 1)
                    self._bg_pending_count = remaining
                dirty_months.add(month)
                batch_count += 1

                now = time.monotonic()
                if batch_count >= ZST_BG_FLUSH_FILES or (now - last_flush) >= ZST_BG_FLUSH_SEC:
                    self._save_dirty_months(dirty_months, expected_epoch=run_epoch)
                    dirty_months.clear()
                    batch_count = 0
                    last_flush = now

                if cooperative:
                    # Gentle cooperative pacing (~20% yield) so Codex & UI stay zero-lag
                    file_dt = max(0.0, time.monotonic() - ft0)
                    pause = min(0.08, max(0.005, file_dt * 0.20))
                    if cancel_ev is not None and cancel_ev.wait(timeout=pause):
                        break
        finally:
            if dirty_months:
                self._save_dirty_months(dirty_months, expected_epoch=run_epoch)
            with self._lock:
                self._bg_running = False
                self._bg_pending_count = 0

        # Never call get_status(enabled=True) from background cooperative runs (would re-enable & re-wake!)
        if cooperative:
            return {}
        return self.get_status(
            codex_home, include_archived, enabled=include_zst, sources=src_tuple, cold_cutoff_sec=cold_cutoff_sec
        )

    def get_snapshot(
        self,
        codex_home: Path,
        include_archived: bool,
        *,
        enabled: bool,
        sources: list[dict[str, Any]] | tuple[tuple[str, Path, Path], ...] | None = None,
        cold_jsonl_files: list[tuple[str, Path, str, str]] | None = None,
        cold_cutoff_sec: int | None = None,
        retain_rows_since_ms: int | None = None,
    ) -> tuple[list[tuple[str, dict[str, Any]]], int, dict[str, Any]]:
        """Non-blocking snapshot of all currently cached archive entries (.zst + cold .jsonl) + status."""
        self._reset_if_home_changed(codex_home)
        src_tuple = self._normalize_sources(codex_home, sources)
        has_cold_override = bool(cold_jsonl_files)
        may_have_cold = has_cold_override or (cold_cutoff_sec is not None)
        if not enabled:
            self.set_enabled(False)
            if not may_have_cold:
                return [], 0, {
                    "enabled": False,
                    "backend": "disabled",
                    "total_files": 0,
                    "indexed_files": 0,
                    "pending_files": 0,
                    "indexing": False,
                    "failed_files": 0,
                    "unreadable_files": 0,
                    "zst_files": 0,
                    "cold_jsonl_files": 0,
                    "by_source": {},
                }
        else:
            self.set_enabled(True)

        self._load_disk_shards(load_zst=enabled, load_jsonl=may_have_cold, retain_rows_since_ms=retain_rows_since_ms)
        with self._lock:
            snap_epoch = self._enabled_epoch
            eff_cold_cut = cold_cutoff_sec if may_have_cold else None
            self._bg_target = (codex_home, src_tuple, bool(enabled), bool(include_archived), eff_cold_cut)
        backend = _detect_zstd_backend()["name"] if enabled else "disabled"
        discovered, did_scan = self._discover_zst(
            codex_home,
            include_archived,
            sources=src_tuple,
            include_zst=enabled,
            cold_cutoff_sec=cold_cutoff_sec if cold_jsonl_files is None else None,
            cold_jsonl_override=cold_jsonl_files,
        )
        has_cold = any(not item[4] for item in discovered)
        if not enabled and not has_cold:
            return [], 0, {
                "enabled": False,
                "backend": "disabled",
                "total_files": 0,
                "indexed_files": 0,
                "pending_files": 0,
                "indexing": False,
                "failed_files": 0,
                "unreadable_files": 0,
                "zst_files": 0,
                "cold_jsonl_files": 0,
                "by_source": {},
            }
        if did_scan or has_cold_override:
            active_keys = {item[0] for item in discovered}
            evicted_months = self._evict_deleted_keys(
                codex_home,
                include_archived,
                active_keys,
                expected_epoch=snap_epoch,
                sources=src_tuple,
                include_zst=enabled,
                has_cold_jsonl=has_cold,
            )
            if evicted_months:
                self._save_dirty_months(evicted_months, expected_epoch=snap_epoch)

        now_mono = time.monotonic()
        indexed_entries: list[tuple[str, dict[str, Any]]] = []
        ready_pending_cnt = 0
        backoff_pending_cnt = 0
        failed_cnt = 0
        unreadable_cnt = 0
        zst_files_cnt = 0
        cold_jsonl_cnt = 0
        by_source: dict[str, dict[str, int]] = {}
        with self._lock:
            for k, p, sig, sid, is_zst in discovered:
                if is_zst:
                    zst_files_cnt += 1
                else:
                    cold_jsonl_cnt += 1
                sb = by_source.get(sid)
                if sb is None:
                    sb = {"total": 0, "indexed": 0, "pending": 0, "unreadable": 0}
                    by_source[sid] = sb
                sb["total"] += 1
                ent = self._entries.get(k)
                if ent is not None and ent.get("sig") == sig:
                    indexed_entries.append((k, ent))
                    sb["indexed"] += 1
                elif self._failed_sigs.get(k) == sig:
                    failed_cnt += 1
                elif not os.access(p, os.R_OK):
                    self._unreadable_sigs[k] = sig
                    unreadable_cnt += 1
                    sb["unreadable"] += 1
                else:
                    if k in self._unreadable_sigs:
                        self._unreadable_sigs.pop(k, None)
                    tf = self._transient_fails.get(k)
                    if tf is not None and tf[0] == sig and tf[1] >= ZST_MAX_TRANSIENT_RETRIES:
                        failed_cnt += 1
                    elif tf is not None and tf[0] == sig and now_mono < tf[2]:
                        backoff_pending_cnt += 1
                        sb["pending"] += 1
                    elif is_zst and backend == "unavailable":
                        backoff_pending_cnt += 1
                        sb["pending"] += 1
                    else:
                        ready_pending_cnt += 1
                        sb["pending"] += 1
            zgen = self._zst_gen
            is_running = self._bg_running

        pending_cnt = ready_pending_cnt + backoff_pending_cnt
        can_index = (ready_pending_cnt > 0) and self._allow_bg and not self._stop_event.is_set()
        if can_index:
            self._ensure_bg_thread(
                codex_home,
                include_archived,
                sources=src_tuple,
                include_zst=enabled,
                cold_cutoff_sec=cold_cutoff_sec if has_cold else None,
            )
            is_running = True

        status = {
            "enabled": bool(enabled or has_cold),
            "backend": backend if enabled else ("plain_jsonl" if has_cold else "disabled"),
            "total_files": len(discovered),
            "indexed_files": len(indexed_entries),
            "pending_files": pending_cnt,
            "indexing": bool(is_running and ready_pending_cnt > 0 and not self._stop_event.is_set()),
            "failed_files": failed_cnt,
            "unreadable_files": unreadable_cnt,
            "zst_files": zst_files_cnt,
            "cold_jsonl_files": cold_jsonl_cnt,
            "by_source": by_source,
        }
        return indexed_entries, zgen, status

    def get_status(
        self,
        codex_home: Path,
        include_archived: bool,
        *,
        enabled: bool,
        sources: list[dict[str, Any]] | tuple[tuple[str, Path, Path], ...] | None = None,
        cold_cutoff_sec: int | None = None,
    ) -> dict[str, Any]:
        _entries, _gen, status = self.get_snapshot(
            codex_home,
            include_archived,
            enabled=enabled,
            sources=sources,
            cold_cutoff_sec=cold_cutoff_sec,
        )
        return status


def _no_rid_fp_enriched(rec: dict[str, Any]) -> tuple[int, str, int, int, int, int]:
    """Session-agnostic deduplication fingerprint for legacy token_count records without response_id."""
    return (
        rec["ts_ms"],
        rec["model"],
        rec["input_total"],
        rec["cache_read"],
        rec["output"],
        rec["reasoning_tokens"],
    )


def _no_rid_fp_raw(raw: dict[str, Any]) -> tuple[int, str, int, int, int, int]:
    inp = max(0, _safe_int(raw.get("input_total"), 0))
    cr = max(0, min(inp, _safe_int(raw.get("cache_read"), 0)))
    out_t = max(0, _safe_int(raw.get("output"), 0))
    reas_t = max(0, min(out_t, _safe_int(raw.get("reasoning_tokens"), 0)))
    model = _clean_str(raw.get("model") or "unknown", 128)
    return (_safe_int(raw.get("ts_ms"), 0), model, inp, cr, out_t, reas_t)


def _scan_files_by_suffix(root: Path, suffix: str) -> list[tuple[Path, os.stat_result]]:
    """Fast recursive os.scandir file walker (avoids pathlib.rglob Python generator overhead)."""
    out: list[tuple[Path, os.stat_result]] = []
    stack: list[str] = [str(root)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.name.endswith(suffix) and entry.is_file():
                            out.append((Path(entry.path), entry.stat()))
                    except OSError:
                        continue
        except OSError:
            continue
    return out


# --- Strictly read-only historical quota & credits timeline cache + reconciliation engine ---

def _norm_reset_sec(val: Any) -> int:
    n = max(0, _safe_int(val, 0))
    if n > 100_000_000_000:
        n = n // 1000
    return n if MIN_VALID_TS_SEC <= n <= MAX_VALID_TS_SEC else 0


def _extract_quota_transitions_from_file(
    path: Path,
    *,
    is_zst: bool,
    cancel_event: threading.Event | None = None,
) -> list[list[Any]]:
    """Strictly read-only streaming extractor for compact rate_limits transitions in one rollout file.

    Returns compact privacy-safe lists (zero paths, zero prompts, zero secrets):
      [ts_ms, lid, plan, p_used, p_win, p_rst, s_used, s_win, s_rst, cred_bal]
    """
    events: list[list[Any]] = []
    last_emitted_by_lid: dict[str, list[Any]] = {}
    last_seen_by_lid: dict[str, list[Any]] = {}
    ts_tracker = _FlattenedTsTracker(path)
    fork_guard = _ForkReplayGuard()
    line_num = 0
    cand_raw_rows: list[tuple[int, int, str, str, float | None, int, int, int, float | None, int, int, int, float | None]] = []

    def _emit_transition(
        ts_ms: int,
        lid: str,
        plan: str,
        p_used: float | None,
        p_win: int,
        p_rst: int,
        s_used: float | None,
        s_win: int,
        s_rst: int,
        cred_bal: float | None,
    ) -> None:
        rec = [ts_ms, lid, plan, p_used, p_win, p_rst, s_used, s_win, s_rst, cred_bal]
        prev_em = last_emitted_by_lid.get(lid)
        prev_seen = last_seen_by_lid.get(lid)
        if prev_em is None:
            events.append(rec)
            last_emitted_by_lid[lid] = rec
            last_seen_by_lid[lid] = rec
            return

        cred_changed = prev_em[9] != cred_bal
        changed = (
            prev_em[2] != plan
            or prev_em[3] != p_used
            or prev_em[4] != p_win
            or (p_rst > 0 and prev_em[5] > 0 and abs(p_rst - prev_em[5]) > 300)
            or (bool(p_rst) != bool(prev_em[5]))
            or prev_em[6] != s_used
            or prev_em[7] != s_win
            or (s_rst > 0 and prev_em[8] > 0 and abs(s_rst - prev_em[8]) > 300)
            or (bool(s_rst) != bool(prev_em[8]))
            or cred_changed
            or (ts_ms - prev_em[0]) >= QUOTA_HEARTBEAT_MS
        )
        if changed:
            # When credits balance drops after a quiet stretch, emit the immediately preceding flat anchor
            # so (anchor_ts, drop_ts] brackets only the turn(s) that actually consumed credits.
            if cred_changed and prev_seen is not None and prev_seen[0] > prev_em[0] and prev_seen[0] < ts_ms:
                events.append(prev_seen)
            events.append(rec)
            last_emitted_by_lid[lid] = rec
        last_seen_by_lid[lid] = rec

    def _consume_line(raw: bytes) -> None:
        nonlocal line_num
        line_num += 1
        need_head_ts = (
            ts_tracker.first_ts is None
            or ts_tracker.cand
            or fork_guard.burst_active
        )
        if need_head_ts:
            m_head = _RE_LINE_HEAD_B.match(raw[:256])
            ts_fast: int | None = None
            ev_fast: bytes | None = None
            if m_head is not None:
                ts_fast = parse_iso_ms(m_head.group(1).decode("ascii", "ignore"))
                ev_fast = m_head.group(2)
            elif b'"timestamp"' in raw[:512] and len(raw) <= MAX_ROLLOUT_LINE_BYTES:
                try:
                    head_obj = json.loads(raw)
                    if isinstance(head_obj, dict):
                        ts_fast = parse_iso_ms(head_obj.get("timestamp"))
                        if head_obj.get("type") == "session_meta":
                            ev_fast = b"session_meta"
                except (ValueError, UnicodeDecodeError):
                    pass
            if ts_tracker.first_ts is None or ts_tracker.cand:
                ts_tracker.observe_line_ts(ts_fast)
                if ts_tracker.is_flattened:
                    # Confirmed flattened-timestamp rollouts stamp >=90% of lines to one export instant (dt_prev == 0);
                    # never disable ForkReplayGuard on line 1 merely because filename date differs >=48h.
                    fork_guard.burst_active = False
            if fork_guard.burst_active:
                fork_guard.observe_line_ts(ts_fast)
                if ev_fast == b"session_meta" and len(raw) <= MAX_ROLLOUT_LINE_BYTES:
                    try:
                        sm_obj = json.loads(raw)
                        sm_p = sm_obj.get("payload") if isinstance(sm_obj, dict) else None
                        if isinstance(sm_p, dict):
                            fork_guard.observe_session_meta(
                                _clean_str(sm_p.get("id") or sm_p.get("session_id") or "", 96).strip(),
                                _clean_str(sm_p.get("forked_from_id") or "", 96).strip(),
                            )
                    except (ValueError, UnicodeDecodeError):
                        pass
        if b'"rate_limits"' not in raw:
            return
        if len(raw) > MAX_ROLLOUT_LINE_BYTES:
            return
        try:
            obj = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return
        if not isinstance(obj, dict):
            return
        payload = obj.get("payload")
        if not isinstance(payload, dict):
            return
        rl = payload.get("rate_limits")
        if not isinstance(rl, dict):
            return
        ts_ms = parse_iso_ms(obj.get("timestamp"))
        if ts_ms is None or ts_ms <= 0:
            return
        if fork_guard.is_candidate:
            skip_fork_replay, pop_speculative_first = fork_guard.check_token_count(ts_ms)
            if pop_speculative_first:
                if ts_tracker.cand:
                    if cand_raw_rows:
                        cand_raw_rows.pop()
                elif events:
                    popped = events.pop()
                    p_lid = popped[1]
                    if last_emitted_by_lid.get(p_lid) is popped:
                        last_emitted_by_lid.pop(p_lid, None)
                    if last_seen_by_lid.get(p_lid) is popped:
                        last_seen_by_lid.pop(p_lid, None)
            if skip_fork_replay:
                return
        prim_raw = rl.get("primary")
        sec_raw = rl.get("secondary")
        cred_raw = rl.get("credits")
        p_used: float | None = None
        p_win = 0
        p_rst = 0
        p_ris = 0
        if isinstance(prim_raw, dict):
            pu = _safe_float(prim_raw.get("used_percent"), -1.0)
            if pu >= 0.0:
                p_used = round(max(0.0, min(100.0, pu)), 2)
                p_win = max(0, _safe_int(prim_raw.get("window_minutes"), 0))
                p_rst = _norm_reset_sec(prim_raw.get("resets_at"))
                if p_rst == 0:
                    p_ris = _extract_resets_in_seconds(prim_raw)
        s_used: float | None = None
        s_win = 0
        s_rst = 0
        s_ris = 0
        if isinstance(sec_raw, dict):
            su = _safe_float(sec_raw.get("used_percent"), -1.0)
            if su >= 0.0:
                s_used = round(max(0.0, min(100.0, su)), 2)
                s_win = max(0, _safe_int(sec_raw.get("window_minutes"), 0))
                s_rst = _norm_reset_sec(sec_raw.get("resets_at"))
                if s_rst == 0:
                    s_ris = _extract_resets_in_seconds(sec_raw)
        cred_bal: float | None = None
        if isinstance(cred_raw, dict) and cred_raw.get("has_credits"):
            cb = _safe_float(cred_raw.get("balance"), -1.0)
            if cb >= 0.0:
                cred_bal = round(cb, 6)
        if p_used is None and s_used is None and cred_bal is None:
            return

        lid = _clean_str(rl.get("limit_id") or "codex", 48).strip() or "codex"
        plan = _clean_str(rl.get("plan_type") or "", 32).strip().lower()
        if ts_tracker.cand:
            off_ms = ts_tracker.advance_from_rate_limits(rl)
            cand_raw_rows.append((ts_ms, off_ms, lid, plan, p_used, p_win, p_rst, p_ris, s_used, s_win, s_rst, s_ris, cred_bal))
            return

        if p_rst == 0 and p_ris > 0:
            p_rst = _norm_reset_sec(int(round(ts_ms / 1000.0)) + p_ris)
        if s_rst == 0 and s_ris > 0:
            s_rst = _norm_reset_sec(int(round(ts_ms / 1000.0)) + s_ris)
        _emit_transition(ts_ms, lid, plan, p_used, p_win, p_rst, s_used, s_win, s_rst, cred_bal)

    if is_zst:
        for raw in _iter_zst_lines(path, cancel_event=cancel_event):
            if cancel_event is not None and cancel_event.is_set():
                return []
            _consume_line(raw)
    else:
        for raw in _iter_plain_jsonl_lines(path, cancel_event=cancel_event):
            if cancel_event is not None and cancel_event.is_set():
                return []
            _consume_line(raw)

    if cand_raw_rows:
        use_remap = ts_tracker.is_flattened and ts_tracker.fn_ms is not None
        fn_ms_val = ts_tracker.fn_ms or 0
        for (raw_ts, off_ms, lid, plan, p_used, p_win, p_rst, p_ris, s_used, s_win, s_rst, s_ris, cred_bal) in cand_raw_rows:
            eff_ts = (fn_ms_val + off_ms) if (use_remap and ts_tracker.in_cluster(raw_ts)) else raw_ts
            eff_p_rst = p_rst if p_rst > 0 else (_norm_reset_sec(int(round(eff_ts / 1000.0)) + p_ris) if p_ris > 0 else 0)
            eff_s_rst = s_rst if s_rst > 0 else (_norm_reset_sec(int(round(eff_ts / 1000.0)) + s_ris) if s_ris > 0 else 0)
            _emit_transition(eff_ts, lid, plan, p_used, p_win, eff_p_rst, s_used, s_win, eff_s_rst, cred_bal)

    # Always keep the final observation per limit_id so flat tails extend to end-of-session
    for lid, tail_rec in last_seen_by_lid.items():
        em = last_emitted_by_lid.get(lid)
        if em is not None and tail_rec[0] > em[0]:
            events.append(tail_rec)
    return events


def _file_could_overlap_quota_range(
    rel_key: str,
    mtime_sec: float,
    cutoff_ms: int | None,
    end_ms_excl: int | None,
    *,
    lead_in_days: int = 35,
) -> bool:
    if cutoff_ms is not None and mtime_sec > 0:
        # 35-day lead-in captures active 7d/30d quota windows and pre-cutoff credit baselines spanning cutoff_ms
        if int(mtime_sec * 1000) < cutoff_ms - max(8, lead_in_days) * 86400_000:
            return False
    if end_ms_excl is not None:
        m = _RE_ROLLOUT_MONTH.search(rel_key)
        if m and m.group(3):
            try:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                # Rollout filename date is session creation date; skip files created >=2 days after end_ms_excl
                f_ms = _local_midnight_ms(y, mo, d)
                if f_ms >= end_ms_excl + 2 * 86400_000:
                    return False
            except (ValueError, OSError):
                pass
    return True


def _validate_quota_cache_events(raw_ev: Any) -> list[list[Any]] | None:
    if type(raw_ev) is not list:
        return None
    out: list[list[Any]] = []
    append = out.append
    isfinite = math.isfinite
    for item in raw_ev:
        if type(item) is not list or len(item) != 10:
            return None
        i0, i1, i2, i3, i4, i5, i6, i7, i8, i9 = item
        # Fast path for already-sanitized cached entries from our own quota-timeline-v1.json.gz
        if (
            type(i0) is int and i0 > 0
            and type(i1) is str and 0 < len(i1) <= 48
            and type(i2) is str and len(i2) <= 32
            and (i3 is None or (type(i3) in (int, float) and 0.0 <= i3 <= 100.0))
            and type(i4) is int and i4 >= 0
            and type(i5) is int and (i5 == 0 or MIN_VALID_TS_SEC <= i5 <= MAX_VALID_TS_SEC)
            and (i6 is None or (type(i6) in (int, float) and 0.0 <= i6 <= 100.0))
            and type(i7) is int and i7 >= 0
            and type(i8) is int and (i8 == 0 or MIN_VALID_TS_SEC <= i8 <= MAX_VALID_TS_SEC)
            and (i9 is None or (type(i9) in (int, float) and isfinite(i9) and i9 >= 0.0))
        ):
            append(item)
            continue
        ts_ms = _safe_finite_int(i0)
        if ts_ms is None or ts_ms <= 0:
            return None
        lid = _clean_str(i1 or "codex", 48).strip() or "codex"
        plan = _clean_str(i2 or "", 32).strip().lower()
        pu = None if i3 is None else round(max(0.0, min(100.0, _safe_float(i3, 0.0))), 2)
        pw = max(0, _safe_int(i4, 0))
        pr = _norm_reset_sec(i5)
        su = None if i6 is None else round(max(0.0, min(100.0, _safe_float(i6, 0.0))), 2)
        sw = max(0, _safe_int(i7, 0))
        sr = _norm_reset_sec(i8)
        cb = None if i9 is None else round(max(0.0, _safe_float(i9, 0.0)), 6)
        append([ts_ms, lid, plan, pu, pw, pr, su, sw, sr, cb])
    return out


class QuotaTimelineCache:
    """Strictly on-demand, privacy-safe, read-only cache of Codex rate_limits transitions.

    Never loaded, scanned, or threaded during Overview/Requests/Settings queries.
    """

    def __init__(self, *, allow_background: bool = False) -> None:
        self._allow_background = allow_background
        self._lock = threading.Lock()
        self._init_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._loaded_disk = False
        self._home_sig = ""
        # rel_key -> {"sig": str, "sid": str, "min_ts": int, "max_ts": int, "ev": list[list[Any]]}
        self._entries: dict[str, dict[str, Any]] = {}
        self._failed_sigs: dict[str, str] = {}
        self._unreadable_sigs: dict[str, str] = {}
        self._dirty = False
        self._gen = 0
        self._stop_event = threading.Event()
        self._cancel_event = threading.Event()
        self._wake_event = threading.Event()
        self._bg_thread: threading.Thread | None = None
        self._bg_running = False
        self._bg_queue: deque[tuple[str, Path, str, str, bool]] = deque()
        self._bg_total = 0

    @property
    def _cache_path(self) -> Path:
        return _cache_dir() / f"quota-timeline-v{QUOTA_TIMELINE_CACHE_VERSION}.json.gz"

    def request_stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._cancel_event.set()
        self._wake_event.set()

    def stop(self) -> None:
        self.request_stop()
        with self._lock:
            t = self._bg_thread
        if t is not None and t.is_alive():
            t.join(timeout=1.2)
        with self._lock:
            need_flush = self._dirty
        if need_flush:
            self._save_disk()

    def is_bg_indexing(self) -> bool:
        with self._lock:
            return bool(self._bg_running and self._bg_thread is not None and self._bg_thread.is_alive())

    def _reset_if_home_changed(self, codex_home: Path) -> None:
        hsig = f"{codex_home}|{_cache_dir()}"
        with self._lock:
            if self._home_sig and self._home_sig != hsig:
                self._cancel_event.set()
                if not self._stop_event.is_set():
                    self._cancel_event = threading.Event()
                self._entries.clear()
                self._failed_sigs.clear()
                self._unreadable_sigs.clear()
                self._bg_queue.clear()
                self._bg_total = 0
                self._loaded_disk = False
                self._dirty = False
                self._gen += 1
            self._home_sig = hsig

    def _ensure_loaded_disk(self) -> None:
        with self._lock:
            if self._loaded_disk:
                return
        with self._init_lock:
            with self._lock:
                if self._loaded_disk:
                    return
                expected_hsig = self._home_sig
            cp = self._cache_path
            _cleanup_stale_tmp_files(cp.parent)
            _cleanup_obsolete_cache_files(cp.parent)
            loaded_entries: dict[str, dict[str, Any]] = {}
            loaded_failed: dict[str, str] = {}
            if cp.is_file():
                try:
                    raw = json.loads(_read_bounded_gzip(cp, max_bytes=QUOTA_TIMELINE_MAX_DECOMPRESSED_BYTES).decode("utf-8"))
                except (OSError, ValueError, zlib.error, EOFError):
                    raw = None
                if (
                    isinstance(raw, dict)
                    and _safe_int(raw.get("version"), 0) == QUOTA_TIMELINE_CACHE_VERSION
                    and isinstance(raw.get("files"), dict)
                ):
                    for k, ent in raw["files"].items():
                        if not isinstance(k, str) or not isinstance(ent, dict):
                            continue
                        sig = ent.get("sig")
                        if not isinstance(sig, str):
                            continue
                        ev = _validate_quota_cache_events(ent.get("ev"))
                        if ev is None:
                            continue
                        sid = _clean_str(ent.get("sid") or _key_source_id(k), 32) or "primary"
                        min_ts = _safe_int(ent.get("min_ts"), ev[0][0] if ev else 0)
                        max_ts = _safe_int(ent.get("max_ts"), ev[-1][0] if ev else 0)
                        loaded_entries[k] = {"sig": sig, "sid": sid, "min_ts": min_ts, "max_ts": max_ts, "ev": ev}
                    fmap = raw.get("failed")
                    if isinstance(fmap, dict):
                        for fk, fsig in fmap.items():
                            if isinstance(fk, str) and isinstance(fsig, str):
                                loaded_failed[fk] = fsig
            with self._lock:
                if self._home_sig != expected_hsig or self._loaded_disk:
                    return
                for k, v in loaded_entries.items():
                    if k not in self._entries:
                        self._entries[k] = v
                for fk, fsig in loaded_failed.items():
                    if fk not in self._failed_sigs and fk not in self._entries:
                        self._failed_sigs[fk] = fsig
                self._loaded_disk = True

    def _save_disk(self) -> None:
        with self._write_lock:
            with self._lock:
                if not self._dirty:
                    return
                payload = {
                    "version": QUOTA_TIMELINE_CACHE_VERSION,
                    "files": {
                        k: {
                            "sig": v["sig"],
                            "sid": v["sid"],
                            "min_ts": v["min_ts"],
                            "max_ts": v["max_ts"],
                            "ev": v["ev"],
                        }
                        for k, v in self._entries.items()
                    },
                    "failed": dict(self._failed_sigs),
                }
                self._dirty = False
            try:
                _atomic_write_json_gz(self._cache_path, payload, pre_sanitized=True)
            except (OSError, TypeError, ValueError):
                with self._lock:
                    self._dirty = True

    def _index_one_file(
        self,
        rel_key: str,
        path: Path,
        sig: str,
        sid: str,
        is_zst: bool,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        try:
            ev = _extract_quota_transitions_from_file(path, is_zst=is_zst, cancel_event=cancel_event)
            if cancel_event is not None and cancel_event.is_set():
                return False
        except PermissionError:
            with self._lock:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                self._unreadable_sigs[rel_key] = sig
            return False
        except OSError:
            return False
        except Exception:
            # Isolate corrupt/truncated .jsonl.zst (including stdlib compression.zstd.ZstdError & zstandard.ZstdError)
            with self._lock:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                self._failed_sigs[rel_key] = sig
                self._dirty = True
            return False
        min_ts = ev[0][0] if ev else 0
        max_ts = ev[-1][0] if ev else 0
        with self._lock:
            if cancel_event is not None and cancel_event.is_set():
                return False
            self._entries[rel_key] = {"sig": sig, "sid": sid, "min_ts": min_ts, "max_ts": max_ts, "ev": ev}
            self._failed_sigs.pop(rel_key, None)
            self._unreadable_sigs.pop(rel_key, None)
            self._dirty = True
            self._gen += 1
        return True

    def _ensure_bg_thread_locked(self) -> None:
        if not self._allow_background or self._stop_event.is_set():
            return
        if self._bg_running and self._bg_thread is not None and self._bg_thread.is_alive():
            self._wake_event.set()
            return
        self._bg_running = True
        self._bg_thread = threading.Thread(
            target=self._bg_loop,
            name="codex-quota-timeline-bg",
            daemon=True,
        )
        self._bg_thread.start()

    def _bg_loop(self) -> None:
        last_flush = time.monotonic()
        try:
            while not self._stop_event.is_set():
                with self._lock:
                    cancel_ev = self._cancel_event
                    item = self._bg_queue.popleft() if self._bg_queue else None
                if item is None:
                    if self._dirty:
                        self._save_disk()
                    with self._lock:
                        if not self._bg_queue:
                            return
                    continue
                if cancel_ev.is_set():
                    return
                rel_key, path, sig, sid, is_zst = item
                with self._lock:
                    cur = self._entries.get(rel_key)
                    skip = (
                        (cur is not None and cur.get("sig") == sig)
                        or self._failed_sigs.get(rel_key) == sig
                        or self._unreadable_sigs.get(rel_key) == sig
                    )
                if not skip:
                    self._index_one_file(rel_key, path, sig, sid, is_zst, cancel_event=cancel_ev)
                    now_m = time.monotonic()
                    if (now_m - last_flush) >= QUOTA_TIMELINE_FLUSH_SEC:
                        self._save_disk()
                        last_flush = now_m
                    # Yield gently so foreground queries and Codex stay smooth
                    time.sleep(0.002)
        finally:
            if self._dirty:
                self._save_disk()
            with self._lock:
                if self._bg_thread is threading.current_thread():
                    self._bg_running = False
                    self._bg_thread = None
                    if self._bg_queue and not self._stop_event.is_set() and not self._cancel_event.is_set():
                        self._ensure_bg_thread_locked()

    def collect_events(
        self,
        codex_home: Path,
        files: list[tuple[str, Path, str, str, bool, float]],
        *,
        cutoff_ms: int | None,
        end_ms_excl: int | None,
        sync_budget_sec: float = QUOTA_TIMELINE_SYNC_BUDGET_SEC,
        prune_scope: tuple[Any, ...] | None = None,
    ) -> tuple[list[tuple[Any, ...]], dict[str, Any], int]:
        """Collect quota transition events overlapping [cutoff_ms, end_ms_excl] without blocking on huge archives."""
        self._reset_if_home_changed(codex_home)
        self._ensure_loaded_disk()
        with self._lock:
            cancel_ev = self._cancel_event

        if prune_scope is not None:
            mounted_sids = prune_scope[0]
            include_arch = bool(prune_scope[1])
            include_zst_p = bool(prune_scope[2]) if len(prune_scope) >= 3 else True
            live_all = {item[0] for item in files}
            pruned_any = False
            with self._lock:
                for map_obj, marks_dirty in (
                    (self._entries, True),
                    (self._failed_sigs, True),
                    (self._unreadable_sigs, False),
                ):
                    for dead_k in list(map_obj.keys()):
                        if dead_k in live_all:
                            continue
                        if not include_arch and _is_archived_key(dead_k):
                            continue
                        if not include_zst_p and dead_k.endswith(".jsonl.zst"):
                            continue
                        if _key_source_id(dead_k) not in mounted_sids:
                            continue
                        map_obj.pop(dead_k, None)
                        if marks_dirty:
                            self._dirty = True
                            pruned_any = True
                if pruned_any:
                    self._gen += 1
            if pruned_any:
                self._save_disk()

        relevant: list[tuple[str, Path, str, str, bool, float]] = []
        for item in files:
            rel_key, _fp, _sig, _sid, _is_zst, mt = item
            if _file_could_overlap_quota_range(rel_key, mt, cutoff_ms, end_ms_excl):
                relevant.append(item)

        uncached: list[tuple[str, Path, str, str, bool, float]] = []
        unread_recheck: list[tuple[str, Path, str, str, bool, float]] = []
        with self._lock:
            for item in relevant:
                rel_key, _fp, sig, _sid, _is_zst, _mt = item
                ent = self._entries.get(rel_key)
                if ent is not None and ent.get("sig") == sig:
                    continue
                if self._failed_sigs.get(rel_key) == sig:
                    continue
                if self._unreadable_sigs.get(rel_key) == sig:
                    unread_recheck.append(item)
                    continue
                uncached.append(item)

        if unread_recheck:
            recovered_keys: list[str] = []
            for item in unread_recheck:
                rel_key, fp, _sig, _sid, _is_zst, _mt = item
                try:
                    if os.access(fp, os.R_OK):
                        recovered_keys.append(rel_key)
                        uncached.append(item)
                except OSError:
                    pass
            if recovered_keys:
                with self._lock:
                    for rk in recovered_keys:
                        self._unreadable_sigs.pop(rk, None)

        # Index newest files first so recent windows are complete immediately.
        # When the background indexer is already running, hand off uncached files to _bg_queue without
        # stalling the single-threaded IPC worker for 3s or duplicating decompression on the same newest files.
        uncached.sort(key=lambda x: x[5], reverse=True)
        with self._lock:
            bg_already_active = bool(
                self._allow_background
                and self._bg_running
                and self._bg_thread is not None
                and self._bg_thread.is_alive()
            )
        synced = 0
        remaining: list[tuple[str, Path, str, str, bool]] = []
        if uncached and bg_already_active:
            remaining = [(x[0], x[1], x[2], x[3], x[4]) for x in uncached]
        else:
            deadline = time.monotonic() + max(0.1, sync_budget_sec)
            for idx, (rel_key, fp, sig, sid, is_zst, _mt) in enumerate(uncached):
                if synced > 0 and time.monotonic() >= deadline:
                    remaining = [(x[0], x[1], x[2], x[3], x[4]) for x in uncached[idx:]]
                    break
                self._index_one_file(rel_key, fp, sig, sid, is_zst, cancel_event=cancel_ev)
                synced += 1

        if synced > 0:
            self._save_disk()

        if remaining and self._allow_background:
            with self._lock:
                # Merge newly-needed items ahead of existing queued items without dropping older queued work
                rem_keys = {item[0] for item in remaining}
                preserved = [item for item in self._bg_queue if item[0] not in rem_keys]
                self._bg_queue = deque(remaining + preserved)
                self._bg_total = max(self._bg_total, len(relevant))
                self._ensure_bg_thread_locked()

        # Gather all cached transitions from relevant files
        all_events: list[tuple[Any, ...]] = []
        indexed_cnt = 0
        failed_cnt = 0
        unread_cnt = 0
        with self._lock:
            cur_gen = self._gen
            bg_active = bool(self._bg_running and self._bg_thread is not None and self._bg_thread.is_alive())
            ev_extend = all_events.append
            for rel_key, _fp, sig, sid, _is_zst, _mt in relevant:
                ent = self._entries.get(rel_key)
                if ent is not None and ent.get("sig") == sig:
                    indexed_cnt += 1
                    evs = ent.get("ev") or []
                    if evs:
                        e_sid = ent.get("sid") or sid
                        for e in evs:
                            ev_extend((e[0], e[1], e[2], e[3], e[4], e[5], e[6], e[7], e[8], e[9], e_sid))
                elif self._failed_sigs.get(rel_key) == sig:
                    failed_cnt += 1
                elif self._unreadable_sigs.get(rel_key) == sig:
                    unread_cnt += 1

        pending_cnt = max(0, len(relevant) - indexed_cnt - failed_cnt - unread_cnt)
        status = {
            "indexing": bool(bg_active and pending_cnt > 0),
            "total_files": len(relevant),
            "indexed_files": indexed_cnt,
            "pending_files": pending_cnt,
            "failed_files": failed_cnt,
            "unreadable_files": unread_cnt,
        }
        return all_events, status, cur_gen


def _model_matches_codex_limit_id(model: str, limit_id: str) -> bool:
    # Unify Codex & Codex Spark into a single Codex usage pool (never split Spark out of Codex totals)
    return True


def _codex_limit_display_name(limit_id: str) -> str:
    lid = (limit_id or "codex").strip()
    lid_low = lid.lower()
    if lid_low == "codex":
        return "Codex"
    if "bengalfox" in lid_low or "spark" in lid_low:
        return "Codex Spark"
    return lid


def _codex_pool_label(limit_id: str, plan_type: str) -> str:
    base = _codex_limit_display_name(limit_id)
    plan = (plan_type or "").strip()
    return f"{base} · {plan}" if plan else base


def _resolve_codex_unknown_plans(
    quota_events: list[tuple[Any, ...]],
    end_ms_excl: int | None = None,
) -> list[str]:
    """Backfill missing/unknown plan_type on legacy Codex rate_limits events using strict, non-guessing signals.

    Tier 1: Exact same (limit_id, resets_at +-60s) window already carries a known plan_type.
    Tier 2: Unambiguous single known plan_type on the same (limit_id, source, day), (source, day), or day.
    Tier 3: Strictly bracketed within +-48h by the exact same known plan_type on both sides.
    """
    n = len(quota_events)
    resolved = [""] * n
    # Index known plans
    known_by_rst: dict[tuple[str, int], dict[str, int]] = {}
    known_by_lid_src_day: dict[tuple[str, str, int], set[str]] = {}
    known_by_src_day: dict[tuple[str, int], set[str]] = {}
    known_by_day: dict[int, set[str]] = {}
    known_ts_by_lid: dict[str, list[tuple[int, str]]] = defaultdict(list)
    known_ts_all: list[tuple[int, str]] = []
    has_unknown = False

    def _bump_rst(lid_k: str, rst_s: int, plan_k: str) -> None:
        b0 = rst_s // 60
        for b in (b0 - 1, b0, b0 + 1):
            key = (lid_k, b)
            cnt = known_by_rst.get(key)
            if cnt is None:
                known_by_rst[key] = {plan_k: 1}
            else:
                cnt[plan_k] = cnt.get(plan_k, 0) + 1

    for i, ev in enumerate(quota_events):
        ts_ms, lid, plan, _pu, _pw, p_rst, _su, _sw, s_rst, _cb, sid = ev
        if end_ms_excl is not None and ts_ms >= end_ms_excl:
            continue
        p_clean = (plan or "").strip().lower()
        if p_clean and p_clean != "unknown":
            resolved[i] = p_clean
            day_i = int(ts_ms // 86_400_000)
            if p_rst > 0:
                _bump_rst(lid, int(p_rst), p_clean)
            if s_rst > 0:
                _bump_rst(lid, int(s_rst), p_clean)
            known_by_lid_src_day.setdefault((lid, sid, day_i), set()).add(p_clean)
            known_by_src_day.setdefault((sid, day_i), set()).add(p_clean)
            known_by_day.setdefault(day_i, set()).add(p_clean)
            known_ts_by_lid[lid].append((ts_ms, p_clean))
            known_ts_all.append((ts_ms, p_clean))
        else:
            has_unknown = True

    if not has_unknown or not known_ts_all:
        return [p or "unknown" for p in resolved]

    for lid_k in known_ts_by_lid:
        known_ts_by_lid[lid_k].sort(key=operator.itemgetter(0))
    known_ts_all.sort(key=operator.itemgetter(0))
    known_ts_lid_keys = {k: [x[0] for x in v] for k, v in known_ts_by_lid.items()}
    known_ts_all_keys = [x[0] for x in known_ts_all]
    BRACKET_MAX_MS = 48 * 3600 * 1000

    def _single_plan(cands: set[str] | None, *, is_spark: bool) -> str:
        if not cands:
            return ""
        eff = {p for p in cands if not (is_spark and p == "free")}
        return next(iter(eff)) if len(eff) == 1 else ""

    def _bracket_plan(ts_ms: int, arr: list[tuple[int, str]], keys: list[int], *, is_spark: bool) -> str:
        if not arr:
            return ""
        pos = bisect.bisect_left(keys, ts_ms)
        # Find nearest valid known plan before and after within +-48h
        prev_p = ""
        j = pos - 1
        while j >= 0 and (ts_ms - keys[j]) <= BRACKET_MAX_MS:
            cand_p = arr[j][1]
            if not (is_spark and cand_p == "free"):
                prev_p = cand_p
                break
            j -= 1
        if not prev_p:
            return ""
        next_p = ""
        k = pos
        n_arr = len(arr)
        while k < n_arr and (keys[k] - ts_ms) <= BRACKET_MAX_MS:
            cand_p = arr[k][1]
            if not (is_spark and cand_p == "free"):
                next_p = cand_p
                break
            k += 1
        return prev_p if next_p == prev_p else ""

    for i, ev in enumerate(quota_events):
        if resolved[i]:
            continue
        ts_ms, lid, _plan, _pu, _pw, p_rst, _su, _sw, s_rst, _cb, sid = ev
        if end_ms_excl is not None and ts_ms >= end_ms_excl:
            continue
        lid_low = (lid or "").lower()
        is_spark = ("bengalfox" in lid_low) or ("spark" in lid_low)
        # Tier 1: exact (limit_id, resets_at +-60s) window match
        matched = ""
        for rst_s in (s_rst, p_rst):
            if rst_s > 0:
                cnt = known_by_rst.get((lid, int(rst_s) // 60))
                if cnt:
                    matched = max(cnt.items(), key=lambda kv: (kv[1], kv[0]))[0]
                    break
        if matched:
            resolved[i] = matched
            continue
        # Tier 2: unambiguous same (lid, sid, day) -> (sid, day) -> day
        day_i = int(ts_ms // 86_400_000)
        matched = (
            _single_plan(known_by_lid_src_day.get((lid, sid, day_i)), is_spark=is_spark)
            or _single_plan(known_by_src_day.get((sid, day_i)), is_spark=is_spark)
            or _single_plan(known_by_day.get(day_i), is_spark=is_spark)
        )
        if matched:
            resolved[i] = matched
            continue
        # Tier 3: strictly bracketed within +-48h by identical known plan on both sides
        lid_arr = known_ts_by_lid.get(lid)
        if lid_arr:
            matched = _bracket_plan(ts_ms, lid_arr, known_ts_lid_keys[lid], is_spark=is_spark)
        if not matched:
            matched = _bracket_plan(ts_ms, known_ts_all, known_ts_all_keys, is_spark=is_spark)
        resolved[i] = matched or "unknown"

    return [p or "unknown" for p in resolved]


def _downsample_recon_points(pts: list[list[Any]], max_points: int = 400) -> list[list[Any]]:
    """Preserve exact curtain-brush sums and pricing-class separation while guaranteeing <=max_points output."""
    n = len(pts)
    if n <= max_points:
        return pts

    def _step_cls(pt: list[Any]) -> int:
        reqs_p = int(pt[4])
        priced_p = int(pt[6])
        if reqs_p <= 0:
            return 0  # unaccounted / zero-call
        return 2 if priced_p == reqs_p else 1  # 2=fully priced, 1=partial priced

    def _fold_pass(seq: list[list[Any]], stride: int, *, respect_cls: bool = True) -> list[list[Any]]:
        m = len(seq)
        res: list[list[Any]] = []
        i = 0
        while i < m:
            p = seq[i]
            is_boundary = (i == 0 or i == m - 1 or bool(p[11]))
            if is_boundary:
                res.append(p)
                i += 1
                continue
            win_id = p[7]
            p_cls = _step_cls(p)
            acc_drop = float(p[2])
            acc_cost = float(p[3])
            acc_reqs = int(p[4])
            acc_toks = int(p[5])
            acc_priced = int(p[6])
            acc_fast = float(p[12])
            last_p = p
            j = i + 1
            while (
                j < m - 1
                and (j - i) < stride
                and not bool(seq[j][11])
                and seq[j][7] == win_id
                and (not respect_cls or _step_cls(seq[j]) == p_cls)
            ):
                q = seq[j]
                acc_drop += float(q[2])
                acc_cost += float(q[3])
                acc_reqs += int(q[4])
                acc_toks += int(q[5])
                acc_priced += int(q[6])
                acc_fast += float(q[12])
                last_p = q
                j += 1
            res.append([
                last_p[0],
                last_p[1],
                round(acc_drop, 2),
                round(acc_cost, 6),
                acc_reqs,
                acc_toks,
                acc_priced,
                win_id,
                last_p[8],
                last_p[9],
                last_p[10],
                False,
                round(acc_fast, 6),
            ])
            i = j
        return res

    n_bound = sum(1 for idx, p in enumerate(pts) if idx == 0 or idx == n - 1 or bool(p[11]))
    avail = max(1, max_points - min(n_bound, max_points - 1))
    stride0 = max(2, math.ceil(max(1, n - n_bound) / avail))
    out = _fold_pass(pts, stride0, respect_cls=True)
    # Escalate stride within same window & pricing class if alternating runs still exceed max_points
    if len(out) > max_points:
        for mult in (2, 4, 8, 32):
            out = _fold_pass(out, max(2, stride0 * mult), respect_cls=True)
            if len(out) <= max_points:
                break
    # Class-pure chunk compaction for pathological alternating runs (e.g., 0,2,0,2,...):
    # folds each chunk into <=1 point per pricing class (never mixing unaccounted cls=0 into priced cls=2!)
    if len(out) > max_points:
        non_b = [p for idx, p in enumerate(out) if not (idx == 0 or idx == len(out) - 1 or bool(p[11]))]
        if non_b:
            chunk_sz = max(4, math.ceil(len(out) / max(1, (max_points - min(n_bound, max_points // 2)) // 3)))
            compacted: list[list[Any]] = []
            i = 0
            m = len(out)
            while i < m:
                p = out[i]
                if i == 0 or i == m - 1 or bool(p[11]):
                    compacted.append(p)
                    i += 1
                    continue
                win_id = p[7]
                # Collect up to chunk_sz non-boundary points in the same window and group by pricing class
                by_cls: dict[int, list[Any]] = {}
                j = i
                while j < m - 1 and (j - i) < chunk_sz and not bool(out[j][11]) and out[j][7] == win_id:
                    q = out[j]
                    c_id = _step_cls(q)
                    agg = by_cls.get(c_id)
                    if agg is None:
                        by_cls[c_id] = [
                            q[0], q[1], float(q[2]), float(q[3]), int(q[4]), int(q[5]), int(q[6]),
                            win_id, q[8], q[9], q[10], False, float(q[12]),
                        ]
                    else:
                        agg[0] = q[0]
                        agg[1] = q[1]
                        agg[2] += float(q[2])
                        agg[3] += float(q[3])
                        agg[4] += int(q[4])
                        agg[5] += int(q[5])
                        agg[6] += int(q[6])
                        agg[8] = q[8]
                        agg[9] = q[9]
                        agg[10] = q[10]
                        agg[12] += float(q[12])
                    j += 1
                # Emit grouped class buckets ordered by their last timestamp (preserving monotonicity & class purity)
                for agg in sorted(by_cls.values(), key=operator.itemgetter(0)):
                    agg[2] = round(agg[2], 2)
                    agg[3] = round(agg[3], 6)
                    agg[12] = round(agg[12], 6)
                    compacted.append(agg)
                i = j
            out = compacted
    if len(out) > max_points:
        # Extreme >max_points reset boundaries: collapse oldest boundary runs while keeping pricing class pure
        excess = len(out) - max_points
        head_slice = out[: min(len(out) - 1, excess + 1)]
        tail_slice = out[min(len(out) - 1, excess + 1) :]
        by_cls_h: dict[int, list[Any]] = {}
        for q in head_slice:
            c_id = _step_cls(q)
            agg = by_cls_h.get(c_id)
            if agg is None:
                by_cls_h[c_id] = [
                    q[0], q[1], float(q[2]), float(q[3]), int(q[4]), int(q[5]), int(q[6]),
                    q[7], q[8], q[9], q[10], bool(q[11]), float(q[12]),
                ]
            else:
                agg[0] = q[0]
                agg[1] = q[1]
                agg[2] += float(q[2])
                agg[3] += float(q[3])
                agg[4] += int(q[4])
                agg[5] += int(q[5])
                agg[6] += int(q[6])
                agg[7] = q[7]
                agg[8] = q[8]
                agg[9] = q[9]
                agg[10] = q[10]
                agg[12] += float(q[12])
        merged_prefix = []
        for agg in sorted(by_cls_h.values(), key=operator.itemgetter(0)):
            agg[2] = round(agg[2], 2)
            agg[3] = round(agg[3], 6)
            agg[12] = round(agg[12], 6)
            merged_prefix.append(agg)
        out = (merged_prefix + tail_slice)[-max_points:]
    return out


def _downsample_credit_points(pts: list[list[Any]], max_points: int = 400) -> list[list[Any]]:
    """Preserve exact credit spend, cost, request/token sums, and top-up boundaries when >max_points."""
    n = len(pts)
    if n <= max_points:
        return pts

    def _cred_cls(pt: list[Any]) -> int:
        dc = float(pt[2] or 0.0)
        if dc <= 0.0:
            return 0  # flat anchor/tail
        if pt[4] is not None and float(pt[3] or 0.0) > 0.0:
            return 2  # fully priced deduction
        return 1  # unpriced / unaccounted deduction

    out: list[list[Any]] = []
    stride = max(2, math.ceil(n / (max_points - 40)))
    i = 0
    while i < n:
        p = pts[i]
        if i == 0 or i == n - 1 or bool(p[7]):
            out.append(p)
            i += 1
            continue
        p_cls = _cred_cls(p)
        acc_dc = float(p[2] or 0.0)
        acc_cost = float(p[3] or 0.0)
        acc_reqs = int(p[5] or 0)
        acc_toks = int(p[6] or 0)
        last_p = p
        j = i + 1
        while (
            j < n - 1
            and (j - i) < stride
            and not bool(pts[j][7])
            and _cred_cls(pts[j]) == p_cls
        ):
            q = pts[j]
            acc_dc += float(q[2] or 0.0)
            acc_cost += float(q[3] or 0.0)
            acc_reqs += int(q[5] or 0)
            acc_toks += int(q[6] or 0)
            last_p = q
            j += 1
        eff_upc = round(acc_cost / acc_dc, 5) if (p_cls == 2 and acc_dc > 1e-4 and acc_cost > 0.0) else None
        out.append([
            last_p[0],
            last_p[1],
            round(acc_dc, 4),
            round(acc_cost, 5),
            eff_upc,
            acc_reqs,
            acc_toks,
            False,
        ])
        i = j
    return out


RECON_HIST_VERSION = 1
RECON_HIST_MAGIC = b"CXRH01" + (b"<" if sys.byteorder == "little" else b">") + b"\x00"
RECON_HIST_MAX_DECOMPRESSED = 256 * 1024 * 1024
_RECON_POOL_NAMES = ("codex", "codex_bengalfox")


class ReconHistStore:
    """Compact binary C-array prefix-sum cache of historical usage strictly for Codex quota reconciliation.

    Partitioned into the two disjoint quota pools (`codex` vs `codex_bengalfox`) so zero rows are duplicated.
    Loads 900k+ rows in ~65ms via zlib + array.frombytes without instantiating Python tuples or HistColumnStore.
    """

    __slots__ = ("models", "sources", "pools")

    def __init__(
        self,
        models: list[str],
        sources: list[str],
        pools: dict[str, tuple[Any, ...]],
    ) -> None:
        self.models = models
        self.sources = sources
        # pool_name -> (ts_q, p_cost_d, p_priced_I, p_toks_q, p_out_q, p_fast_d, mod_H, src_H)
        self.pools = pools

    @classmethod
    def from_hist_col(
        cls,
        hist_col: HistColumnStore,
        *,
        excluded_hist: set[int] | None = None,
    ) -> ReconHistStore:
        n_all = len(hist_col)
        models = list(hist_col.models)
        sources = list(hist_col.sources)
        if n_all == 0:
            return cls(models, sources, {})

        spark_mod_is = {i for i, m in enumerate(models) if "spark" in (m or "").lower()}
        fast_tier_is = {i for i, t in enumerate(hist_col.tiers) if t in ("priority", "fast", "ultrafast")}

        h_ts = hist_col.ts_ms
        h_cost = hist_col.cost
        h_inp = hist_col.inp
        h_cw = hist_col.cw
        h_out = hist_col.out
        h_mod_i = hist_col.mod_i
        h_src_i = hist_col.src_i
        h_tier_i = hist_col.tier_i
        isnan = math.isnan

        # Pre-size pools cleanly with exact running prefix sums
        p_ts = {"codex": array("q"), "codex_bengalfox": array("q")}
        p_cost = {"codex": array("d", [0.0]), "codex_bengalfox": array("d", [0.0])}
        p_priced = {"codex": array("I", [0]), "codex_bengalfox": array("I", [0])}
        p_toks = {"codex": array("q", [0]), "codex_bengalfox": array("q", [0])}
        p_out = {"codex": array("q", [0]), "codex_bengalfox": array("q", [0])}
        p_fast = {"codex": array("d", [0.0]), "codex_bengalfox": array("d", [0.0])}
        p_mod = {"codex": array("H"), "codex_bengalfox": array("H")}
        p_src = {"codex": array("H"), "codex_bengalfox": array("H")}
        acc = {
            "codex": [0.0, 0, 0, 0, 0.0],
            "codex_bengalfox": [0.0, 0, 0, 0, 0.0],
        }
        has_ex = bool(excluded_hist)
        ex_set = excluded_hist or set()

        for idx in range(n_all):
            if has_ex and idx in ex_set:
                continue
            mi = h_mod_i[idx]
            pk = "codex_bengalfox" if mi in spark_mod_is else "codex"
            a = acc[pk]
            c_raw = h_cost[idx]
            if not isnan(c_raw):
                a[0] += c_raw
                a[1] += 1
                if h_tier_i[idx] in fast_tier_is:
                    a[4] += c_raw
            tok = h_inp[idx] + h_cw[idx] + h_out[idx]
            a[2] += tok
            a[3] += h_out[idx]
            p_ts[pk].append(h_ts[idx])
            p_cost[pk].append(a[0])
            p_priced[pk].append(a[1])
            p_toks[pk].append(a[2])
            p_out[pk].append(a[3])
            p_fast[pk].append(a[4])
            p_mod[pk].append(mi)
            p_src[pk].append(h_src_i[idx])

        pools: dict[str, tuple[Any, ...]] = {}
        for pk in _RECON_POOL_NAMES:
            if len(p_ts[pk]) > 0:
                pools[pk] = (
                    p_ts[pk],
                    p_cost[pk],
                    p_priced[pk],
                    p_toks[pk],
                    p_out[pk],
                    p_fast[pk],
                    p_mod[pk],
                    p_src[pk],
                )
        return cls(models, sources, pools)

    def save(self, path: Path, summary_hash: str) -> bool:
        if len(self.models) > 65535 or len(self.sources) > 65535:
            return False
        pool_counts: dict[str, int] = {}
        chunks: list[bytes] = []
        for pk in _RECON_POOL_NAMES:
            tup = self.pools.get(pk)
            if not tup:
                pool_counts[pk] = 0
                continue
            cnt = len(tup[0])
            if cnt >= 0xFFFF_FFFF:
                return False
            pool_counts[pk] = cnt
            for arr in tup:
                chunks.append(arr.tobytes())
        hdr_bytes = json.dumps(
            {
                "version": RECON_HIST_VERSION,
                "cache_version": CACHE_VERSION,
                "parser_rev": PARSER_REV,
                "key": summary_hash,
                "models": self.models,
                "sources": self.sources,
                "pools": pool_counts,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        comp = zlib.compress(b"".join(chunks), 1)
        payload = RECON_HIST_MAGIC + struct.pack("<I", len(hdr_bytes)) + hdr_bytes + comp
        tmp_name: str | None = None
        fd = -1
        fh = None
        try:
            existed_before = path.parent.exists()
            path.parent.mkdir(parents=True, exist_ok=True)
            if _should_chmod_private_dir(path.parent, created_new=not existed_before):
                try:
                    os.chmod(path.parent, 0o700)
                except OSError:
                    pass
            fd, tmp_name = tempfile.mkstemp(prefix=".tmp-recon-hist-", suffix=".bin", dir=str(path.parent))
            fh = os.fdopen(fd, "wb")
            fd = -1
            try:
                os.fchmod(fh.fileno(), 0o600)
            except (OSError, AttributeError):
                pass
            fh.write(payload)
            fh.flush()
            fh.close()
            fh = None
            os.replace(tmp_name, path)
            return True
        except OSError:
            if fh is not None:
                try:
                    fh.close()
                except OSError:
                    pass
            elif fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            return False

    @classmethod
    def load(cls, path: Path, expected_hash: str) -> ReconHistStore | None:
        if not path.is_file():
            return None
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        if len(raw) < 12 or raw[:8] != RECON_HIST_MAGIC:
            return None
        hdr_len = struct.unpack("<I", raw[8:12])[0]
        if hdr_len <= 0 or hdr_len > 2 * 1024 * 1024 or 12 + hdr_len > len(raw):
            return None
        try:
            hdr = json.loads(raw[12 : 12 + hdr_len].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            return None
        if (
            not isinstance(hdr, dict)
            or hdr.get("version") != RECON_HIST_VERSION
            or hdr.get("cache_version") != CACHE_VERSION
            or _safe_int(hdr.get("parser_rev"), 0) != PARSER_REV
            or hdr.get("key") != expected_hash
        ):
            return None
        models = hdr.get("models")
        sources = hdr.get("sources")
        pool_counts = hdr.get("pools")
        if (
            not isinstance(models, list)
            or not all(isinstance(x, str) for x in models)
            or not isinstance(sources, list)
            or not all(isinstance(x, str) for x in sources)
            or not isinstance(pool_counts, dict)
        ):
            return None

        # Compute exact expected uncompressed byte size before decompressing (zip-bomb protection)
        q_sz = array("q").itemsize
        d_sz = array("d").itemsize
        i_sz = array("I").itemsize
        h_sz = array("H").itemsize
        expected_bytes = 0
        counts_clean: dict[str, int] = {}
        for pk in _RECON_POOL_NAMES:
            c = _safe_int(pool_counts.get(pk), -1)
            if c < 0 or c > 50_000_000:
                return None
            counts_clean[pk] = c
            if c > 0:
                expected_bytes += c * (q_sz + 2 * h_sz) + (c + 1) * (2 * d_sz + i_sz + 2 * q_sz)
        if expected_bytes > RECON_HIST_MAX_DECOMPRESSED:
            return None
        try:
            decomp = zlib.decompressobj()
            dec = decomp.decompress(raw[12 + hdr_len :], RECON_HIST_MAX_DECOMPRESSED + 1)
            if decomp.unconsumed_tail or len(dec) != expected_bytes:
                return None
        except zlib.error:
            return None

        mv = memoryview(dec)
        off = 0

        def _take(code: str, cnt: int) -> Any:
            nonlocal off
            arr = array(code)
            nbytes = cnt * arr.itemsize
            arr.frombytes(mv[off : off + nbytes])
            off += nbytes
            return arr

        pools: dict[str, tuple[Any, ...]] = {}
        for pk in _RECON_POOL_NAMES:
            c = counts_clean[pk]
            if c <= 0:
                continue
            pools[pk] = (
                _take("q", c),
                _take("d", c + 1),
                _take("I", c + 1),
                _take("q", c + 1),
                _take("q", c + 1),
                _take("d", c + 1),
                _take("H", c),
                _take("H", c),
            )
        return cls(models, sources, pools)

    def _pool_keys_for_lid(self, lid: str) -> tuple[str, ...]:
        # Unify Codex & Spark historical rows so all Codex models reconcile together without a split pool
        return _RECON_POOL_NAMES

    def query_range(
        self,
        lid: str,
        t0: int,
        t1: int,
        *,
        allowed_sources: set[str] | None = None,
    ) -> tuple[int, float, int, int, int, float]:
        reqs = 0
        cost = 0.0
        priced = 0
        toks = 0
        out_t = 0
        fast_c = 0.0
        allowed_idx: set[int] | None = None
        if allowed_sources is not None:
            allowed_idx = {i for i, s in enumerate(self.sources) if s in allowed_sources}
            if not allowed_idx:
                return 0, 0.0, 0, 0, 0, 0.0
        for pk in self._pool_keys_for_lid(lid):
            tup = self.pools.get(pk)
            if not tup:
                continue
            ts_a, pc, pp, pt, po, pf, _mi, si_a = tup
            lo = bisect.bisect_right(ts_a, t0)
            hi = bisect.bisect_right(ts_a, t1)
            if hi <= lo:
                continue
            if allowed_idx is None:
                reqs += hi - lo
                cost += pc[hi] - pc[lo]
                priced += pp[hi] - pp[lo]
                toks += pt[hi] - pt[lo]
                out_t += po[hi] - po[lo]
                fast_c += pf[hi] - pf[lo]
            else:
                for idx in range(lo, hi):
                    if si_a[idx] in allowed_idx:
                        reqs += 1
                        cost += pc[idx + 1] - pc[idx]
                        priced += pp[idx + 1] - pp[idx]
                        toks += pt[idx + 1] - pt[idx]
                        out_t += po[idx + 1] - po[idx]
                        fast_c += pf[idx + 1] - pf[idx]
        return reqs, cost, priced, toks, out_t, fast_c

    def accumulate_slice(
        self,
        lid: str,
        t0: int,
        t1: int,
        by_m: dict[str, list[Any]],
        by_s: dict[str, list[Any]],
        *,
        allowed_sources: set[str] | None = None,
    ) -> None:
        mods = self.models
        srcs = self.sources
        allowed_idx: set[int] | None = None
        if allowed_sources is not None:
            allowed_idx = {i for i, s in enumerate(srcs) if s in allowed_sources}
            if not allowed_idx:
                return
        for pk in self._pool_keys_for_lid(lid):
            tup = self.pools.get(pk)
            if not tup:
                continue
            ts_a, pc, _pp, pt, _po, _pf, mi_a, si_a = tup
            lo = bisect.bisect_right(ts_a, t0)
            hi = bisect.bisect_right(ts_a, t1)
            if hi <= lo:
                continue
            for idx in range(lo, hi):
                if allowed_idx is not None and si_a[idx] not in allowed_idx:
                    continue
                m_name = mods[mi_a[idx]]
                s_id = srcs[si_a[idx]]
                c = pc[idx + 1] - pc[idx]
                tok = pt[idx + 1] - pt[idx]
                bm = by_m.get(m_name)
                if bm is None:
                    by_m[m_name] = [1, tok, c]
                else:
                    bm[0] += 1
                    bm[1] += tok
                    bm[2] += c
                bs = by_s.get(s_id)
                if bs is None:
                    by_s[s_id] = [1, tok, c]
                else:
                    bs[0] += 1
                    bs[1] += tok
                    bs[2] += c


def _denoise_quota_series_points(
    raw_pts: list[tuple[int, float, int, int, float | None, str]],
) -> list[tuple[int, float, int, int, float | None, str]]:
    """Filter stale expired snapshots and transient phantom 0% / superseded-window spikes without
    disturbing genuine manual quota resets or freshly-reset current tail windows.
    """
    # 1. Defensive stale-snapshot filter: drop points recorded >1h past their own resets_at
    pts = [p for p in raw_pts if not (p[2] > 0 and p[0] > (p[2] + 3600) * 1000)]
    if len(pts) < 3:
        return pts

    jitter = QUOTA_RESET_JITTER_SEC
    # Track maximum observed used_percent per resets_at cluster in O(N) via integer buckets
    rst_buckets: dict[int, list[list[Any]]] = defaultdict(list)  # bucket -> [[rst_s, max_used], ...]
    for p in pts:
        r = p[2]
        if r <= 0:
            continue
        u = p[1]
        bk = r // jitter
        matched = False
        for nb in (bk - 1, bk, bk + 1):
            for cl in rst_buckets.get(nb, ()):
                if abs(cl[0] - r) <= jitter:
                    if u > cl[1]:
                        cl[1] = u
                    matched = True
                    break
            if matched:
                break
        if not matched:
            rst_buckets[bk].append([r, u])

    def _cluster_max_used(r: int) -> float:
        if r <= 0:
            return 100.0
        bk = r // jitter
        for nb in (bk - 1, bk, bk + 1):
            for cl in rst_buckets.get(nb, ()):
                if abs(cl[0] - r) <= jitter:
                    return float(cl[1])
        return 100.0

    # 2. Iteratively drop transient glitches so newly adjacent runs from the same window coalesce cleanly
    for _ in range(4):
        runs: list[tuple[int, list[tuple[int, float, int, int, float | None, str]]]] = []
        for p in pts:
            r = p[2]
            if runs and r > 0 and runs[-1][0] > 0 and abs(r - runs[-1][0]) <= jitter:
                runs[-1][1].append(p)
            elif runs and r == 0 and runs[-1][0] == 0:
                runs[-1][1].append(p)
            else:
                runs.append((r, [p]))
        if len(runs) < 3:
            break
        keep_mask = [True] * len(runs)
        dropped_any = False
        for i in range(1, len(runs) - 1):
            r_cur, p_cur = runs[i]
            r_prev, p_prev = runs[i - 1]
            r_next, p_next = runs[i + 1]
            if r_cur <= 0 or r_prev <= 0 or r_next <= 0:
                continue
            cur_max_u = max(x[1] for x in p_cur)
            cur_span_ms = p_cur[-1][0] - p_cur[0][0]
            same_flank = abs(r_prev - r_next) <= jitter
            cur_cluster_zero = _cluster_max_used(r_cur) <= 0.01

            # (a) Direct A -> 0% -> A bounce-back within 30m (preserve genuine new 0% window if its cluster later progresses)
            if (
                cur_max_u <= 0.01
                and len(p_cur) <= 3
                and cur_span_ms <= 120_000
                and same_flank
                and max(x[1] for x in p_prev) >= 5.0
                and p_next[0][1] >= p_prev[-1][1] - 1.0
                and (p_next[0][0] - p_prev[-1][0]) <= 30 * 60_000
                and (cur_cluster_zero or (len(p_next) >= 2 and p_next[-1][1] < 99.5))
            ):
                keep_mask[i] = False
                dropped_any = True
                continue

            # (b) Sandwiched phantom 0% (never-used 0% resets_at jumping forward then immediately back to earlier active window)
            if (
                cur_max_u <= 0.01
                and cur_cluster_zero
                and r_next < r_cur - jitter
                and p_next[0][1] >= 1.0
                and (p_next[0][0] - p_cur[-1][0]) <= 30 * 60_000
            ):
                keep_mask[i] = False
                dropped_any = True
                continue

            # (c) Superseded old-window stale flush sandwiched between the same newer active window.
            # Never drop an unexpired parallel window that recurs later OR progressed on a disjoint source!
            cur_sids = {str(x[5] or "primary") for x in p_cur}
            flank_sids = {str(x[5] or "primary") for x in p_prev} | {str(x[5] or "primary") for x in p_next}
            is_disjoint_source = bool(cur_sids and flank_sids and cur_sids.isdisjoint(flank_sids))
            unexpired_parallel_acct = (
                r_cur * 1000 > p_cur[-1][0]
                and (
                    any(abs(r_k - r_cur) <= jitter for r_k, _p_k in runs[i + 1 :])
                    or (
                        is_disjoint_source
                        and any(
                            abs(r_k - r_cur) <= jitter and max(x[1] for x in p_k) < cur_max_u
                            for r_k, p_k in runs[:i]
                        )
                    )
                )
            )
            if (
                same_flank
                and r_cur < r_prev - jitter
                and not unexpired_parallel_acct
                and len(p_cur) <= 3
                and cur_span_ms <= 15 * 60_000
                and (p_next[0][0] - p_prev[-1][0]) <= 8 * 3600_000
                and (cur_max_u >= 90.0 or p_next[0][1] >= p_prev[-1][1] - 1.0)
            ):
                keep_mask[i] = False
                dropped_any = True
                continue

        if not dropped_any:
            break
        pts = [x for idx, (_r, plst) in enumerate(runs) if keep_mask[idx] for x in plst]
    return pts


def build_codex_reconciliation(
    *,
    quota_events: list[tuple[Any, ...]],
    records_compact: list[tuple[int, float | None, int, int, str, str, bool]],
    source_labels: dict[str, str],
    cutoff_ms: int | None,
    end_ms_excl: int | None,
    now_ms: int,
    hist_store: ReconHistStore | None = None,
    source_filter: str = "",
) -> dict[str, Any]:
    """Reconcile read-only Codex historical rate_limits & credits transitions against local usage records."""
    base_allowed_sources: set[str] | None = {source_filter} if source_filter else None
    # Pre-build O(log N) prefix-sum index per limit_id on recent/compact records
    pool_index_cache: dict[str, tuple[list[tuple[Any, ...]], list[int], list[float], list[int], list[int], list[int], list[float]]] = {}

    def _get_pool_index(lid: str) -> tuple[list[tuple[Any, ...]], list[int], list[float], list[int], list[int], list[int], list[float]]:
        cached = pool_index_cache.get(lid)
        if cached is not None:
            return cached
        if lid == "__all__":
            recs = records_compact
        else:
            model_ok: dict[str, bool] = {}
            recs = []
            r_append = recs.append
            for r in records_compact:
                m_str = r[4]
                ok = model_ok.get(m_str)
                if ok is None:
                    ok = _model_matches_codex_limit_id(m_str, lid)
                    model_ok[m_str] = ok
                if ok:
                    r_append(r)
        n = len(recs)
        ts_arr = [r[0] for r in recs]
        p_cost = [0.0] * (n + 1)
        p_priced = [0] * (n + 1)
        p_toks = [0] * (n + 1)
        p_out = [0] * (n + 1)
        p_fast_cost = [0.0] * (n + 1)
        ac = 0.0
        ap = 0
        at = 0
        ao = 0
        af = 0.0
        for i, r in enumerate(recs):
            c = r[1]
            if c is not None:
                ac += c
                ap += 1
                if r[6]:
                    af += c
            at += r[2]
            ao += r[3]
            nxt = i + 1
            p_cost[nxt] = ac
            p_priced[nxt] = ap
            p_toks[nxt] = at
            p_out[nxt] = ao
            p_fast_cost[nxt] = af
        res = (recs, ts_arr, p_cost, p_priced, p_toks, p_out, p_fast_cost)
        pool_index_cache[lid] = res
        return res

    def _query_range(
        lid: str,
        t0: int,
        t1: int,
        *,
        allowed_sources: set[str] | None = None,
    ) -> tuple[int, float, int, int, int, float]:
        eff_sources = allowed_sources if allowed_sources is not None else base_allowed_sources
        recs, ts_arr, pc, pp, pt, po, pf = _get_pool_index(lid)
        reqs_n = 0
        cost_s = 0.0
        priced_n = 0
        toks_n = 0
        out_n = 0
        fast_s = 0.0
        if ts_arr:
            lo = bisect.bisect_right(ts_arr, t0)
            hi = bisect.bisect_right(ts_arr, t1)
            if hi > lo:
                if allowed_sources is None:
                    reqs_n = hi - lo
                    cost_s = pc[hi] - pc[lo]
                    priced_n = pp[hi] - pp[lo]
                    toks_n = pt[hi] - pt[lo]
                    out_n = po[hi] - po[lo]
                    fast_s = pf[hi] - pf[lo]
                else:
                    for i_r in range(lo, hi):
                        rr = recs[i_r]
                        if rr[5] in allowed_sources:
                            reqs_n += 1
                            c_r = rr[1]
                            if c_r is not None:
                                cost_s += c_r
                                priced_n += 1
                                if rr[6]:
                                    fast_s += c_r
                            toks_n += rr[2]
                            out_n += rr[3]
        if hist_store is not None:
            hr, hc, hp, ht, ho, hf = hist_store.query_range(lid, t0, t1, allowed_sources=eff_sources)
            reqs_n += hr
            cost_s += hc
            priced_n += hp
            toks_n += ht
            out_n += ho
            fast_s += hf
        return reqs_n, cost_s, priced_n, toks_n, out_n, fast_s

    def _summarize_range(
        lid: str,
        t0: int,
        t1: int,
        *,
        allowed_sources: set[str] | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        eff_sources = allowed_sources if allowed_sources is not None else base_allowed_sources
        by_m: dict[str, list[Any]] = {}
        by_s: dict[str, list[Any]] = {}
        if hist_store is not None:
            hist_store.accumulate_slice(lid, t0, t1, by_m, by_s, allowed_sources=eff_sources)
        recs, ts_arr, _pc, _pp, _pt, _po, _pf = _get_pool_index(lid)
        if ts_arr:
            lo = bisect.bisect_right(ts_arr, t0)
            hi = bisect.bisect_right(ts_arr, t1)
            for i in range(lo, hi):
                r = recs[i]
                s_id = r[5]
                if allowed_sources is not None and s_id not in allowed_sources:
                    continue
                m_name = r[4]
                c = r[1] or 0.0
                tok = r[2]
                bm = by_m.get(m_name)
                if bm is None:
                    by_m[m_name] = [1, tok, c]
                else:
                    bm[0] += 1
                    bm[1] += tok
                    bm[2] += c
                bs = by_s.get(s_id)
                if bs is None:
                    by_s[s_id] = [1, tok, c]
                else:
                    bs[0] += 1
                    bs[1] += tok
                    bs[2] += c
        if not by_m and not by_s:
            return [], []
        models_out = [
            {"model": mk, "requests": mv[0], "tokens": mv[1], "cost": round(mv[2], 4)}
            for mk, mv in sorted(by_m.items(), key=lambda kv: (-kv[1][2], -kv[1][0]))[:8]
        ]
        sources_out = [
            {
                "id": sk,
                "label": source_labels.get(sk, sk),
                "requests": sv[0],
                "tokens": sv[1],
                "cost": round(sv[2], 4),
            }
            for sk, sv in sorted(by_s.items(), key=lambda kv: (-kv[1][2], -kv[1][0]))
        ]
        return models_out, sources_out

    # 1. Partition raw quota transitions into contiguous subscription eras and credits timeline
    # Event tuple: (ts_ms, lid, plan, p_used, p_win, p_rst, s_used, s_win, s_rst, cred_bal, sid)
    resolved_plans = _resolve_codex_unknown_plans(quota_events, end_ms_excl=end_ms_excl)
    has_primary_codex = any(
        ev[1] == "codex" and (end_ms_excl is None or ev[0] < end_ms_excl)
        for ev in quota_events
    )

    # First collect eligible events per (limit_id, plan_type) so we can split non-contiguous subscription periods
    # (either >14 days inactivity gap OR >=2 days gap with a different known subscription plan active strictly in between).
    ERA_MAX_GAP_MS = 14 * 86_400_000
    ERA_INTERVENE_GAP_MS = 2 * 86_400_000
    ERA_INTERVENE_PAD_MS = 12 * 3_600_000

    eligible_window_events: list[tuple[int, str, str, tuple[Any, ...]]] = []
    known_plan_ts_by_lid_src: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    credit_raw: list[tuple[int, float, str, str, str]] = []

    for idx_ev, ev in enumerate(quota_events):
        ts_ms, lid, _plan, p_used, p_win, p_rst, s_used, s_win, s_rst, cred_bal, sid = ev
        if end_ms_excl is not None and ts_ms >= end_ms_excl:
            continue
        plan_eff = resolved_plans[idx_ev] or "unknown"
        if cred_bal is not None:
            credit_raw.append((ts_ms, float(cred_bal), plan_eff, lid, sid))
        # Do not split auxiliary rate-limit buckets (e.g. codex_bengalfox / base_model_inference) into separate UI pools
        # when primary `codex` quota transitions exist, while keeping primary `codex` percentages uncorrupted.
        if has_primary_codex and lid != "codex":
            continue
        eligible_window_events.append((ts_ms, lid, plan_eff, ev))
        if plan_eff != "unknown":
            known_plan_ts_by_lid_src[(lid, sid)].append((ts_ms, plan_eff))

    # Build sorted known-plan timestamps per (limit_id, source_id) so concurrent multi-account sources
    # running different plans never shatter each other's continuous subscription eras.
    known_ts_keys_by_lid_src: dict[tuple[str, str], list[int]] = {}
    for ls_k, pairs in known_plan_ts_by_lid_src.items():
        pairs.sort(key=operator.itemgetter(0))
        known_ts_keys_by_lid_src[ls_k] = [p[0] for p in pairs]

    def _has_other_plan_between(lid_k: str, prev_sid: str, cur_sid: str, my_plan: str, t0: int, t1: int) -> bool:
        lo_t = t0 + ERA_INTERVENE_PAD_MS
        hi_t = t1 - ERA_INTERVENE_PAD_MS
        if hi_t <= lo_t:
            return False
        sids_to_check = (prev_sid,) if prev_sid == cur_sid else (prev_sid, cur_sid)
        for sid_c in sids_to_check:
            ls_k = (lid_k, sid_c)
            pairs = known_plan_ts_by_lid_src.get(ls_k)
            if not pairs:
                continue
            keys = known_ts_keys_by_lid_src[ls_k]
            idx = bisect.bisect_left(keys, lo_t)
            n_p = len(pairs)
            while idx < n_p and keys[idx] <= hi_t:
                if pairs[idx][1] != my_plan:
                    return True
                idx += 1
        return False

    events_by_lp: dict[tuple[str, str], list[tuple[int, tuple[Any, ...]]]] = defaultdict(list)
    for ts_ms, lid, plan_eff, ev in eligible_window_events:
        events_by_lp[(lid, plan_eff)].append((ts_ms, ev))

    by_series_raw: dict[tuple[str, str, int, str], list[tuple[int, float, int, int, float | None, str]]] = defaultdict(list)
    era_start_ts: dict[tuple[str, str, int], int] = {}

    for (lid, plan_eff), lp_evs in events_by_lp.items():
        lp_evs.sort(key=operator.itemgetter(0))
        era_idx = 0
        prev_t: int | None = None
        prev_sid = ""
        for ts_ms, ev in lp_evs:
            cur_sid = str(ev[10] or "primary")
            if prev_t is not None:
                dt = ts_ms - prev_t
                if dt > ERA_MAX_GAP_MS or (
                    dt >= ERA_INTERVENE_GAP_MS
                    and _has_other_plan_between(lid, prev_sid, cur_sid, plan_eff, prev_t, ts_ms)
                ):
                    era_idx += 1
            ek = (lid, plan_eff, era_idx)
            if ek not in era_start_ts:
                era_start_ts[ek] = ts_ms
            prev_t = ts_ms
            prev_sid = cur_sid
            _ts, _l, _p, p_used, p_win, p_rst, s_used, s_win, s_rst, cred_bal, sid = ev
            for used_v, win_m, rst_s in ((p_used, p_win, p_rst), (s_used, s_win, s_rst)):
                if used_v is not None and 0.0 <= used_v <= 100.0 and win_m > 0:
                    if win_m >= 40000:
                        w_key = "30d"
                    elif win_m >= 10000:
                        w_key = "weekly"
                    elif 240 <= win_m <= 360:
                        w_key = "5h"
                    else:
                        w_key = f"{win_m}m"
                    by_series_raw[(lid, plan_eff, era_idx, w_key)].append((ts_ms, float(used_v), int(rst_s), int(win_m), cred_bal, sid))

    # 2. Build Credits Ledger & detect confirmed credit-overage intervals
    credit_raw.sort(key=operator.itemgetter(0))
    credit_deduct_spans: list[tuple[int, int]] = []
    credits_ledger: dict[str, Any] | None = None

    if credit_raw:
        c_pts: list[list[Any]] = []
        c_eps: list[dict[str, Any]] = []
        # Detect concurrent multi-account divergent credit balances across disjoint sources so two
        # accounts running simultaneously never create phantom deductions/top-ups against each other!
        credit_by_src: dict[str, list[tuple[int, float, str, str, str]]] = defaultdict(list)
        for pt_c in credit_raw:
            credit_by_src[str(pt_c[4] or "primary")].append(pt_c)
        split_credits_by_src = False
        if len(credit_by_src) > 1 and not source_filter:
            # Check if two distinct sources report balances differing by >5.0 credits within <=24h
            for i_c in range(1, len(credit_raw)):
                prev_c = credit_raw[i_c - 1]
                cur_c = credit_raw[i_c]
                if prev_c[4] != cur_c[4] and (cur_c[0] - prev_c[0]) <= 86400_000 and abs(cur_c[1] - prev_c[1]) > 5.0:
                    split_credits_by_src = True
                    break

        credit_groups: list[tuple[set[str] | None, list[tuple[int, float, str, str, str]]]] = (
            [({sid_k}, pts_k) for sid_k, pts_k in credit_by_src.items()]
            if split_credits_by_src
            else [(None, credit_raw)]
        )

        latest_bal: float = credit_raw[-1][1]
        latest_bal_ts: int = credit_raw[-1][0]
        latest_eff_lwm: float | None = None
        latest_eff_lwm_ts: int = -1
        total_cred_spent = 0.0
        total_cred_cost = 0.0
        total_cred_priced_cost = 0.0
        total_cred_priced_spent = 0.0
        total_cred_reqs = 0
        total_cred_toks = 0
        upc_samples: list[float] = []

        # Build pre-cutoff LWM baseline (immune to lagging concurrent-session stale high snapshots)
        # and filter transient upward balance bounces that snap back <= lwm + 0.5 within <= 30m.
        def _is_transient_credit_bounce(seq: list[tuple[int, float, str, str, str]], idx_b: int, base_lwm: float) -> bool:
            t_b = seq[idx_b][0]
            end_k = min(len(seq), idx_b + 5)
            for k_b in range(idx_b + 1, end_k):
                if seq[k_b][0] - t_b > 30 * 60_000:
                    break
                if seq[k_b][1] <= base_lwm + 0.5:
                    return True
            return False

        for grp_sids, grp_raw in credit_groups:
            lwm_bal: float | None = None
            last_anchor_ts: int = 0
            grp_pts: list[list[Any]] = []
            pre_cut_pt: tuple[int, float, str, str, str] | None = None
            c_filtered: list[tuple[int, float, str, str, str]] = []
            if cutoff_ms is not None:
                pre_raw = [pt for pt in grp_raw if pt[0] < cutoff_ms]
                c_filtered = [pt for pt in grp_raw if pt[0] >= cutoff_ms]
                if pre_raw:
                    pre_lwm: float | None = None
                    pre_anchor: tuple[int, float, str, str, str] | None = None
                    for p_i, pt in enumerate(pre_raw):
                        pt_ts, pt_bal = pt[0], pt[1]
                        if pre_lwm is None:
                            pre_lwm = pt_bal
                            pre_anchor = pt
                        elif pt_bal > pre_lwm + 1.0:
                            if not _is_transient_credit_bounce(pre_raw, p_i, pre_lwm):
                                snap_after = any(
                                    (fp[0] - pt_ts) <= 30 * 60_000 and fp[1] <= pre_lwm + 0.5
                                    for fp in c_filtered[:4]
                                )
                                if not snap_after:
                                    pre_lwm = pt_bal
                                    pre_anchor = pt
                        elif pt_bal <= pre_lwm + 1e-6:
                            pre_lwm = pt_bal
                            pre_anchor = pt
                    pre_cut_pt = pre_anchor
            else:
                c_filtered = list(grp_raw)

            c_seq = ([pre_cut_pt] + c_filtered) if (pre_cut_pt is not None and c_filtered) else c_filtered
            if not c_seq:
                continue

            for c_idx, (ts_ms, bal, plan_eff, _lid, _sid) in enumerate(c_seq):
                if lwm_bal is None:
                    lwm_bal = bal
                    last_anchor_ts = ts_ms
                    plot_ts0 = max(ts_ms, cutoff_ms) if (cutoff_ms is not None and ts_ms < cutoff_ms) else ts_ms
                    grp_pts.append([plot_ts0, round(bal, 4), 0.0, 0.0, None, 0, 0, False])
                    continue
                if bal > lwm_bal + 1.0:
                    if _is_transient_credit_bounce(c_seq, c_idx, lwm_bal):
                        continue
                    delta_up = round(bal - lwm_bal, 4)
                    grp_pts.append([ts_ms, round(bal, 4), round(-delta_up, 4), 0.0, None, 0, 0, True])
                    if cutoff_ms is None or ts_ms >= cutoff_ms:
                        c_eps.append({
                            "kind": "topup",
                            "t0": last_anchor_ts,
                            "t1": ts_ms,
                            "from_balance": round(lwm_bal, 4),
                            "to_balance": round(bal, 4),
                            "delta_credits": round(-delta_up, 4),
                            "requests": 0,
                            "tokens": 0,
                            "cost": 0.0,
                            "usd_per_credit": None,
                            "plan": plan_eff,
                            "models": [],
                            "sources": [],
                        })
                    lwm_bal = bal
                    last_anchor_ts = ts_ms
                    continue
                if bal >= lwm_bal - 1e-6:
                    if abs(bal - lwm_bal) <= 1e-6 and ts_ms > last_anchor_ts:
                        last_anchor_ts = ts_ms
                    continue

                # Genuine credit deduction
                delta_c = lwm_bal - bal
                t0 = last_anchor_ts
                t1 = ts_ms
                credit_deduct_spans.append((t0, t1))
                in_range = (cutoff_ms is None or t1 >= cutoff_ms)
                reqs_n, cost_s, priced_n, toks_n, _out_c, _fast_c = _query_range(
                    "__all__", t0, t1, allowed_sources=grp_sids
                )
                fully_priced = reqs_n > 0 and priced_n == reqs_n
                upc = round(cost_s / delta_c, 5) if (fully_priced and delta_c > 1e-4 and cost_s > 0) else None

                if in_range:
                    total_cred_spent += delta_c
                    total_cred_reqs += reqs_n
                    total_cred_toks += toks_n
                    total_cred_cost += cost_s
                    if fully_priced and cost_s > 0:
                        total_cred_priced_cost += cost_s
                        total_cred_priced_spent += delta_c
                        if delta_c >= 0.05 and upc is not None:
                            upc_samples.append(upc)
                    grp_pts.append([ts_ms, round(bal, 4), round(delta_c, 4), round(cost_s, 5), upc, reqs_n, toks_n, False])
                    c_eps.append({
                        "kind": "deduct",
                        "t0": t0,
                        "t1": t1,
                        "from_balance": round(lwm_bal, 4),
                        "to_balance": round(bal, 4),
                        "delta_credits": round(delta_c, 4),
                        "requests": reqs_n,
                        "tokens": toks_n,
                        "cost": round(cost_s, 4),
                        "priced_requests": priced_n,
                        "usd_per_credit": upc,
                        "status": "matched" if reqs_n > 0 else "unaccounted",
                        "plan": plan_eff,
                        "_needs_summary": True,
                        "_allowed_sids": grp_sids,
                        "models": [],
                        "sources": [],
                    })
                lwm_bal = bal
                last_anchor_ts = ts_ms

            if c_seq and grp_pts and c_seq[-1][0] > grp_pts[-1][0]:
                grp_pts.append([c_seq[-1][0], round(lwm_bal if lwm_bal is not None else grp_raw[-1][1], 4), 0.0, 0.0, None, 0, 0, False])
            c_pts.extend(grp_pts)
            if lwm_bal is not None and c_seq[-1][0] >= latest_eff_lwm_ts:
                latest_eff_lwm_ts = c_seq[-1][0]
                latest_eff_lwm = lwm_bal

        if split_credits_by_src:
            c_pts.sort(key=operator.itemgetter(0))
            c_eps.sort(key=lambda e: (e["t0"], e["t1"]))

        if total_cred_spent > 1e-6 or c_eps:
            avg_upc = round(total_cred_priced_cost / total_cred_priced_spent, 5) if (total_cred_priced_spent > 1e-4 and total_cred_priced_cost > 0) else None
            med_upc = round(_percentile(sorted(upc_samples), 0.5), 5) if upc_samples else avg_upc
            eff_upc = med_upc or avg_upc
            eff_latest_bal = latest_eff_lwm if latest_eff_lwm is not None else latest_bal
            if len(c_pts) > 400:
                c_pts = _downsample_credit_points(c_pts, max_points=400)
            c_eps_rev = list(reversed(c_eps[-200:]))
            for ep_c in c_eps_rev:
                ep_sids = ep_c.pop("_allowed_sids", None)
                if ep_c.pop("_needs_summary", False):
                    mods_c, srcs_c = _summarize_range("__all__", ep_c["t0"], ep_c["t1"], allowed_sources=ep_sids)
                    ep_c["models"] = mods_c
                    ep_c["sources"] = srcs_c
            credits_ledger = {
                "key": "credits",
                "total_credits_spent": round(total_cred_spent, 4),
                "matched_requests": total_cred_reqs,
                "matched_tokens": total_cred_toks,
                "matched_cost": round(total_cred_cost, 4),
                "avg_usd_per_credit": avg_upc,
                "median_usd_per_credit": med_upc,
                "latest_balance": round(eff_latest_bal, 4),
                "latest_ts_ms": latest_bal_ts,
                "est_balance_usd": round(eff_latest_bal * eff_upc, 2) if (eff_upc is not None and eff_latest_bal >= 0) else None,
                "deduction_count": sum(1 for e in c_eps if e["kind"] == "deduct"),
                "points": c_pts,
                "episodes": c_eps_rev,
            }

    # Pre-sort credit deduction spans for fast O(log K) overage filtering
    credit_deduct_spans.sort()
    credit_span_starts = [s[0] for s in credit_deduct_spans]

    def _overlaps_credit_overage(t0: int, t1: int) -> bool:
        if not credit_deduct_spans:
            return False
        idx = bisect.bisect_right(credit_span_starts, t1) - 1
        while idx >= 0:
            s0, s1 = credit_deduct_spans[idx]
            if s1 < t0:
                break
            if s0 <= t1 and s1 >= t0:
                return True
            idx -= 1
        return False

    # 3. Build per-(limit_id, plan_type, era_idx, window) reconciliation series
    series_out: list[dict[str, Any]] = []
    total_unaccounted_episodes = 0

    for (lid, plan_eff, era_idx, w_key), raw_pts in by_series_raw.items():
        if not raw_pts:
            continue
        raw_pts.sort(key=operator.itemgetter(0))
        raw_pts = _denoise_quota_series_points(raw_pts)
        if not raw_pts:
            continue

        win_dur_ms = (raw_pts[-1][3] or (10080 if w_key == "weekly" else 300)) * 60_000
        # Partition into logical windows using resets_at cluster matching across open windows
        # so alternating concurrent accounts on the same plan do not shatter each other with fake resets!
        windows: list[dict[str, Any]] = []
        for ts_ms, used_v, rst_s, win_m, c_bal, sid in raw_pts:
            if not windows:
                windows.append({"rst": rst_s, "win_m": win_m, "pts": [(ts_ms, used_v, rst_s, c_bal, sid)]})
                continue
            matched_win: dict[str, Any] | None = None
            if rst_s > 0:
                for cand_w in reversed(windows):
                    w_rst = cand_w["rst"]
                    if w_rst > 0 and abs(rst_s - w_rst) <= QUOTA_RESET_JITTER_SEC:
                        if (ts_ms - cand_w["pts"][-1][0]) <= int(win_dur_ms * 1.1):
                            matched_win = cand_w
                            break
            if matched_win is not None:
                matched_win["pts"].append((ts_ms, used_v, rst_s, c_bal, sid))
                continue
            cur_w = windows[-1]
            prev_ts, prev_used, prev_rst, _pb, _ps = cur_w["pts"][-1]
            w_rst = cur_w["rst"]
            new_win = False
            if rst_s > 0 and w_rst > 0:
                if abs(rst_s - w_rst) > QUOTA_RESET_JITTER_SEC:
                    new_win = True
            elif (prev_used - used_v) >= 20.0:
                new_win = True
            elif (ts_ms - prev_ts) > int(win_dur_ms * 1.1):
                new_win = True
            if new_win:
                windows.append({"rst": rst_s, "win_m": win_m, "pts": [(ts_ms, used_v, rst_s, c_bal, sid)]})
            else:
                if cur_w["rst"] == 0 and rst_s > 0:
                    cur_w["rst"] = rst_s
                cur_w["pts"].append((ts_ms, used_v, rst_s, c_bal, sid))

        windows.sort(key=lambda w: (w["pts"][0][0], w["pts"][-1][0]))

        # Detect concurrent time-overlapping windows from disjoint sources (multi-account same-plan)
        # so overlapping accounts attribute only their own source's API cost without affecting single-account multi-device merges.
        win_scoped_sids: list[set[str] | None] = [None] * len(windows)
        if len(windows) > 1 and not source_filter:
            win_spans_sids = [
                (w["pts"][0][0], w["pts"][-1][0], {str(p[4] or "primary") for p in w["pts"]})
                for w in windows
            ]
            for wi in range(len(windows)):
                s0_i, s1_i, sids_i = win_spans_sids[wi]
                for wj in range(len(windows)):
                    if wi == wj:
                        continue
                    s0_j, s1_j, sids_j = win_spans_sids[wj]
                    if s0_i <= s1_j and s1_i >= s0_j and sids_i.isdisjoint(sids_j):
                        win_scoped_sids[wi] = sids_i
                        break

        # Reconcile each logical window using monotonic high-water mark (eliminates concurrent-session stale dips)
        step_points: list[list[Any]] = []
        episodes: list[dict[str, Any]] = []
        active_windows = 0
        reset_count = 0
        tot_drop_pct = 0.0
        matched_drop_pct = 0.0
        priced_drop_pct = 0.0
        unacc_drop_pct = 0.0
        tot_reqs = 0
        tot_toks = 0
        tot_out = 0
        tot_cost = 0.0
        tot_priced_cost = 0.0
        tot_fast_cost = 0.0
        last_rem_pct = 100.0
        last_resets_at = 0
        last_ts_ms = 0
        latest_win_tail_ts = -1
        in_range_snap_count = 0
        prev_win_end_rem: float | None = None
        prev_win_end_ts: int = 0
        has_overlapping_wins = False

        for win_id, win in enumerate(windows):
            w_pts = win["pts"]
            if not w_pts:
                continue
            win_allowed_sids = win_scoped_sids[win_id]
            # Check if this window intersects [cutoff_ms, end_ms_excl]
            if cutoff_ms is not None and w_pts[-1][0] < cutoff_ms:
                if w_pts[-1][0] >= prev_win_end_ts:
                    prev_win_end_rem = round(max(0.0, 100.0 - max(p[1] for p in w_pts)), 2)
                    prev_win_end_ts = w_pts[-1][0]
                continue

            # Monotonic high-water mark steps inside this logical window
            hwm = -1.0
            mono_steps: list[tuple[int, float]] = []
            for p_ts, p_used, _p_rst, _p_cb, _p_sid in w_pts:
                if p_used > hwm:
                    mono_steps.append((p_ts, p_used))
                    hwm = p_used
            win_tail_ts = w_pts[-1][0]
            win_tail_rem = round(max(0.0, 100.0 - hwm), 2)
            in_range_snap_count += sum(1 for p in w_pts if cutoff_ms is None or p[0] >= cutoff_ms)
            if win_tail_ts >= latest_win_tail_ts:
                latest_win_tail_ts = win_tail_ts
                last_rem_pct = win_tail_rem
                last_resets_at = win["rst"]
                last_ts_ms = win_tail_ts

            if not mono_steps:
                continue
            active_windows += 1

            # Emit window reset marker ONLY for genuine chronological succession (never negative-duration t1 < t0!)
            win_first_ts, win_first_used = mono_steps[0]
            win_first_rem = round(max(0.0, 100.0 - win_first_used), 2)
            if step_points and win_first_ts < step_points[-1][0]:
                has_overlapping_wins = True
            is_win_reset = (
                prev_win_end_rem is not None
                and prev_win_end_ts > 0
                and win_first_ts >= prev_win_end_ts
                and (cutoff_ms is None or win_first_ts >= cutoff_ms)
            )
            if is_win_reset:
                reset_count += 1
                episodes.append({
                    "kind": "reset",
                    "win_id": win_id,
                    "t0": prev_win_end_ts,
                    "t1": win_first_ts,
                    "from_rem": prev_win_end_rem,
                    "to_rem": win_first_rem,
                    "drop_pct": 0.0,
                    "requests": 0,
                    "tokens": 0,
                    "output": 0,
                    "cost": 0.0,
                    "priced_requests": 0,
                    "fast_ratio": 0.0,
                    "cost_per_pct": None,
                    "implied_full": None,
                    "status": "reset",
                    "models": [],
                    "sources": [],
                    "sub_intervals": [],
                })

            # Total drop inside this window (used to pick clean threshold for implied_full curve)
            win_total_drop = mono_steps[-1][1] - mono_steps[0][1]
            min_cum_for_curve = 3.0 if win_total_drop >= 5.0 else 2.0

            # Compute per-step usage match & running window cumulative totals
            cum_win_cost = 0.0
            cum_win_drop = 0.0
            cum_win_priced_drop = 0.0
            cum_win_priced_cost = 0.0

            # Clip starting baseline when window began before cutoff_ms
            start_idx = 0
            if cutoff_ms is not None:
                for si, (s_ts, _s_u) in enumerate(mono_steps):
                    if s_ts < cutoff_ms:
                        start_idx = si
                    else:
                        break

            # Emit starting anchor point of this window (clamp visual timestamp to cutoff_ms on clipped periods
            # while keeping true a0_ts in mono_steps[start_idx] for exact usage attribution)
            a0_ts, a0_u = mono_steps[start_idx]
            a0_plot_ts = max(a0_ts, cutoff_ms) if (cutoff_ms is not None and a0_ts < cutoff_ms) else a0_ts
            a0_rem = round(max(0.0, 100.0 - a0_u), 2)
            step_points.append([
                a0_plot_ts,
                a0_rem,
                0.0,
                0.0,
                0,
                0,
                0,
                win_id,
                0.0,
                0.0,
                None,
                bool(is_win_reset),
                0.0,
            ])

            # Episode accumulator inside this window (folds noisy 1% steps into clean >=5% or >=15m-idle segments)
            ep_acc: dict[str, Any] | None = None

            def _flush_episode(acc: dict[str, Any] | None) -> None:
                nonlocal total_unaccounted_episodes
                if acc is None or acc["drop_pct"] <= 0:
                    return
                dp = round(acc["drop_pct"], 2)
                reqs_n = acc["reqs"]
                priced_n = acc["priced"]
                cost_v = acc["cost"]
                fully_p = reqs_n > 0 and priced_n == reqs_n
                cpp = round(cost_v / dp, 4) if (fully_p and dp >= 0.5 and cost_v > 0) else None
                imp_full = round(cpp * 100.0, 2) if cpp is not None else None
                if reqs_n == 0 and dp >= 2.0:
                    status = "unaccounted"
                    total_unaccounted_episodes += 1
                elif reqs_n == 0:
                    status = "minor_unaccounted"
                elif not fully_p:
                    status = "partial_priced"
                else:
                    status = "matched"
                episodes.append({
                    "kind": "drop",
                    "win_id": win_id,
                    "t0": acc["t0"],
                    "t1": acc["t1"],
                    "from_rem": round(acc["from_rem"], 2),
                    "to_rem": round(acc["to_rem"], 2),
                    "drop_pct": dp,
                    "requests": reqs_n,
                    "tokens": acc["tokens"],
                    "output": acc["output"],
                    "cost": round(cost_v, 4),
                    "priced_requests": priced_n,
                    "fast_ratio": round(acc["fast_cost"] / cost_v, 3) if cost_v > 0 else 0.0,
                    "cost_per_pct": cpp,
                    "implied_full": imp_full,
                    "status": status,
                    "_needs_summary": True,
                    "_allowed_sids": win_allowed_sids,
                    "models": [],
                    "sources": [],
                    "sub_intervals": acc["subs"],
                })

            for k in range(start_idx + 1, len(mono_steps)):
                prev_ts, prev_u = mono_steps[k - 1]
                curr_ts, curr_u = mono_steps[k]
                step_drop = round(curr_u - prev_u, 2)
                if step_drop <= 0:
                    continue
                # Exclude turns billed to Credits overage if window hit 100% during a credit-deduction span
                if curr_u >= 100.0 and prev_u >= 99.0 and _overlaps_credit_overage(prev_ts, curr_ts):
                    reqs_n = priced_n = toks_n = out_n = 0
                    cost_s = fast_s = 0.0
                else:
                    reqs_n, cost_s, priced_n, toks_n, out_n, fast_s = _query_range(
                        lid, prev_ts, curr_ts, allowed_sources=win_allowed_sids
                    )

                fully_priced = reqs_n > 0 and priced_n == reqs_n
                cum_win_drop += step_drop
                cum_win_cost += cost_s
                if fully_priced and cost_s > 0:
                    cum_win_priced_drop += step_drop
                    cum_win_priced_cost += cost_s

                in_range = (cutoff_ms is None or curr_ts >= cutoff_ms)
                if in_range:
                    tot_drop_pct += step_drop
                    if reqs_n > 0:
                        matched_drop_pct += step_drop
                        tot_reqs += reqs_n
                        tot_toks += toks_n
                        tot_out += out_n
                        tot_cost += cost_s
                        tot_fast_cost += fast_s
                        if fully_priced and cost_s > 0:
                            priced_drop_pct += step_drop
                            tot_priced_cost += cost_s
                    else:
                        unacc_drop_pct += step_drop

                implied_full: float | None = None
                if cum_win_priced_drop >= min_cum_for_curve and cum_win_priced_cost > 0:
                    implied_full = round((cum_win_priced_cost / cum_win_priced_drop) * 100.0, 2)

                curr_rem = round(max(0.0, 100.0 - curr_u), 2)
                prev_rem = round(max(0.0, 100.0 - prev_u), 2)
                step_points.append([
                    curr_ts,
                    curr_rem,
                    step_drop,
                    round(cost_s, 6),
                    reqs_n,
                    toks_n,
                    priced_n,
                    win_id,
                    round(cum_win_cost, 4),
                    round(cum_win_drop, 2),
                    implied_full,
                    False,
                    round(fast_s, 6),
                ])

                if not in_range:
                    continue

                # Isolate >=2% zero-call unaccounted jumps cleanly so they never taint matched episodes
                is_unacc_jump = (reqs_n == 0 and step_drop >= 2.0)
                if is_unacc_jump:
                    _flush_episode(ep_acc)
                    ep_acc = None
                    _flush_episode({
                        "t0": prev_ts,
                        "t1": curr_ts,
                        "from_rem": prev_rem,
                        "to_rem": curr_rem,
                        "drop_pct": step_drop,
                        "reqs": 0,
                        "priced": 0,
                        "tokens": 0,
                        "output": 0,
                        "cost": 0.0,
                        "fast_cost": 0.0,
                        "subs": [],
                    })
                    continue

                if ep_acc is not None and (curr_ts - ep_acc["t1"]) >= QUOTA_EPISODE_IDLE_MS:
                    _flush_episode(ep_acc)
                    ep_acc = None

                sub_entry = [
                    prev_ts,
                    curr_ts,
                    prev_rem,
                    curr_rem,
                    step_drop,
                    reqs_n,
                    toks_n,
                    round(cost_s, 4),
                ]
                if ep_acc is None:
                    ep_acc = {
                        "t0": prev_ts,
                        "t1": curr_ts,
                        "from_rem": prev_rem,
                        "to_rem": curr_rem,
                        "drop_pct": step_drop,
                        "reqs": reqs_n,
                        "priced": priced_n,
                        "tokens": toks_n,
                        "output": out_n,
                        "cost": cost_s,
                        "fast_cost": fast_s,
                        "subs": [sub_entry],
                    }
                else:
                    ep_acc["t1"] = curr_ts
                    ep_acc["to_rem"] = curr_rem
                    ep_acc["drop_pct"] += step_drop
                    ep_acc["reqs"] += reqs_n
                    ep_acc["priced"] += priced_n
                    ep_acc["tokens"] += toks_n
                    ep_acc["output"] += out_n
                    ep_acc["cost"] += cost_s
                    ep_acc["fast_cost"] += fast_s
                    ep_acc["subs"].append(sub_entry)

                if ep_acc["drop_pct"] >= QUOTA_EPISODE_STEP_PCT:
                    _flush_episode(ep_acc)
                    ep_acc = None

            _flush_episode(ep_acc)

            # Extend flat tail to last observed timestamp of this window
            if win_tail_ts > step_points[-1][0]:
                step_points.append([
                    win_tail_ts,
                    win_tail_rem,
                    0.0,
                    0.0,
                    0,
                    0,
                    0,
                    win_id,
                    round(cum_win_cost, 4),
                    round(cum_win_drop, 2),
                    step_points[-1][10],
                    False,
                    0.0,
                ])
            if win_tail_ts >= prev_win_end_ts:
                prev_win_end_rem = win_tail_rem
                prev_win_end_ts = win_tail_ts

        if not step_points:
            continue
        if has_overlapping_wins:
            step_points.sort(key=lambda p: (p[0], p[7]))
            episodes.sort(key=lambda e: (e["t0"], e["t1"]))

        avg_cpp = round(tot_priced_cost / priced_drop_pct, 4) if (priced_drop_pct > 0 and tot_priced_cost > 0) else None
        est_full = round(avg_cpp * 100.0, 2) if avg_cpp is not None else None
        avg_tpp = round(tot_toks / matched_drop_pct) if (matched_drop_pct > 0 and tot_toks > 0) else None

        # Robust episode-level median / IQR (filter out tiny <2% boundary episodes when >=2% samples exist)
        ep_drops = [e for e in episodes if e["kind"] == "drop" and e["status"] == "matched" and e["cost_per_pct"] is not None]
        ep_clean_cpp = sorted(float(e["cost_per_pct"]) for e in ep_drops if e["drop_pct"] >= 2.0)
        if not ep_clean_cpp:
            ep_clean_cpp = sorted(float(e["cost_per_pct"]) for e in ep_drops if e["drop_pct"] >= 1.0)
        med_cpp = round(_percentile(ep_clean_cpp, 0.5), 4) if ep_clean_cpp else None
        p25_cpp = round(_percentile(ep_clean_cpp, 0.25), 4) if len(ep_clean_cpp) >= 2 else None
        p75_cpp = round(_percentile(ep_clean_cpp, 0.75), 4) if len(ep_clean_cpp) >= 2 else None

        # Bound sub_intervals on older episodes and summarize models/sources ONLY for retained <=200 episodes
        eps_rev = list(reversed(episodes[-200:]))
        for ei, ep_obj in enumerate(eps_rev):
            ep_allowed_sids = ep_obj.pop("_allowed_sids", None)
            if ep_obj.pop("_needs_summary", False):
                mods, srcs = _summarize_range(lid, ep_obj["t0"], ep_obj["t1"], allowed_sources=ep_allowed_sids)
                ep_obj["models"] = mods
                ep_obj["sources"] = srcs
            subs = ep_obj.get("sub_intervals")
            if isinstance(subs, list):
                cap = 25 if ei < 20 else 10
                if len(subs) > cap:
                    ep_obj["sub_intervals"] = subs[-cap:]

        reset_iso = ""
        if MIN_VALID_TS_SEC <= last_resets_at <= MAX_VALID_TS_SEC:
            try:
                reset_iso = datetime.fromtimestamp(last_resets_at, tz=timezone.utc).astimezone().isoformat(timespec="seconds")
            except (OSError, ValueError, OverflowError):
                reset_iso = ""

        pool_key = f"{lid}:{plan_eff}"
        series_out.append({
            "key": f"{lid}:{plan_eff}:{w_key}",
            "pool_key": pool_key,
            "pool_label": _codex_pool_label(lid, plan_eff),
            "limit_id": lid,
            "limit_label": _codex_limit_display_name(lid),
            "plan_type": plan_eff,
            "_era_idx": era_idx,
            "_era_start_ts": era_start_ts.get((lid, plan_eff, era_idx), int(step_points[0][0]) if step_points else last_ts_ms),
            "window": w_key,
            "snapshot_count": in_range_snap_count,
            "window_count": active_windows,
            "reset_count": reset_count,
            "current_rem_pct": last_rem_pct,
            "current_resets_at": last_resets_at,
            "current_reset_time": reset_iso,
            "first_ts_ms": int(step_points[0][0]) if step_points else last_ts_ms,
            "last_ts_ms": last_ts_ms,
            "total_drop_pct": round(tot_drop_pct, 2),
            "matched_drop_pct": round(matched_drop_pct, 2),
            "priced_drop_pct": round(priced_drop_pct, 2),
            "unaccounted_drop_pct": round(unacc_drop_pct, 2),
            "unaccounted_episodes": sum(1 for e in episodes if e.get("status") == "unaccounted"),
            "reconciled_requests": tot_reqs,
            "reconciled_tokens": tot_toks,
            "reconciled_output": tot_out,
            "reconciled_cost": round(tot_cost, 4),
            "fast_cost_ratio": round(tot_fast_cost / tot_cost, 4) if tot_cost > 0 else 0.0,
            "avg_cost_per_pct": avg_cpp,
            "est_full_window_cost": est_full,
            "median_cost_per_pct": med_cpp,
            "median_est_full_window_cost": round(med_cpp * 100.0, 2) if med_cpp is not None else None,
            "p25_est_full_window_cost": round(p25_cpp * 100.0, 2) if p25_cpp is not None else None,
            "p75_est_full_window_cost": round(p75_cpp * 100.0, 2) if p75_cpp is not None else None,
            "avg_tokens_per_pct": avg_tpp,
            "est_full_window_tokens": round(avg_tpp * 100) if avg_tpp is not None else None,
            "points": _downsample_recon_points(step_points, max_points=400),
            "episodes": eps_rev,
        })

    # Drop isolated 1-snapshot noise pools (e.g. experimental 1-point limit_id with 0 episodes/drops)
    # whenever at least one substantive series exists.
    non_noise = [
        s for s in series_out
        if not (s["snapshot_count"] <= 1 and len(s["episodes"]) == 0 and s["total_drop_pct"] <= 0.0)
    ]
    if non_noise:
        series_out = non_noise

    # Assign stable era-qualified pool_key/key ONLY when a (limit_id, plan_type) spans >=2 non-contiguous eras
    eras_per_lp: dict[tuple[str, str], set[int]] = defaultdict(set)
    for s in series_out:
        eras_per_lp[(s["limit_id"], s["plan_type"])].add(int(s["_era_idx"]))

    used_era_keys: dict[tuple[str, str, int], str] = {}
    seen_pk_names: set[str] = set()
    for s in series_out:
        lid_s = s["limit_id"]
        plan_s = s["plan_type"]
        e_idx = int(s.pop("_era_idx"))
        e_start = int(s.pop("_era_start_ts"))
        if len(eras_per_lp[(lid_s, plan_s)]) > 1:
            ek = (lid_s, plan_s, e_idx)
            pk = used_era_keys.get(ek)
            if pk is None:
                try:
                    ymd = datetime.fromtimestamp(e_start / 1000.0).astimezone().strftime("%Y-%m-%d")
                except (OSError, ValueError, OverflowError):
                    ymd = f"e{e_idx}"
                cand_pk = f"{lid_s}:{plan_s}@{ymd}"
                if cand_pk in seen_pk_names:
                    cand_pk = f"{cand_pk}-{e_idx}"
                seen_pk_names.add(cand_pk)
                used_era_keys[ek] = cand_pk
                pk = cand_pk
            s["pool_key"] = pk
            s["key"] = f"{pk}:{s['window']}"

    # Sort series: most recently active pool first (primary codex before spark on tie), weekly before 5h before 30d
    pool_latest: dict[str, int] = {}
    pool_earliest: dict[str, int] = {}
    pool_snaps: dict[str, int] = {}
    for s in series_out:
        pk = s["pool_key"]
        if s["last_ts_ms"] > pool_latest.get(pk, 0):
            pool_latest[pk] = s["last_ts_ms"]
        f_ts = int(s.get("first_ts_ms") or s["last_ts_ms"] or 0)
        if f_ts > 0 and (pk not in pool_earliest or f_ts < pool_earliest[pk]):
            pool_earliest[pk] = f_ts
        pool_snaps[pk] = pool_snaps.get(pk, 0) + int(s.get("snapshot_count") or 0)

    def _win_rank(w: str) -> int:
        if w == "weekly":
            return 0
        if w == "5h":
            return 1
        if w == "30d":
            return 2
        return 3

    series_out.sort(
        key=lambda s: (
            -pool_latest.get(s["pool_key"], 0),
            0 if s["limit_id"] == "codex" else 1,
            _win_rank(s["window"]),
            s["key"],
        )
    )

    pools_out: list[dict[str, Any]] = []
    seen_pools: set[str] = set()
    for s in series_out:
        pk = s["pool_key"]
        if pk in seen_pools:
            continue
        seen_pools.add(pk)
        p_wins = [x["window"] for x in series_out if x["pool_key"] == pk]
        pools_out.append({
            "key": pk,
            "label": s["pool_label"],
            "limit_id": s["limit_id"],
            "limit_label": s["limit_label"],
            "plan_type": s["plan_type"],
            "windows": p_wins,
            "first_ts_ms": pool_earliest.get(pk, 0),
            "last_ts_ms": pool_latest.get(pk, 0),
            "snapshot_count": pool_snaps.get(pk, 0),
            "has_unaccounted": any(x["unaccounted_episodes"] > 0 for x in series_out if x["pool_key"] == pk),
        })

    return {
        "has_data": bool(series_out or credits_ledger),
        "total_unaccounted_episodes": total_unaccounted_episodes,
        "pools": pools_out,
        "series": series_out,
        "credits_ledger": credits_ledger,
    }


class CodexUsageStore:
    """Incremental file-cached read-only store for Codex sessions (.jsonl + .jsonl.zst) + WAL-safe logs_<N>.sqlite."""

    def __init__(self, *, allow_bg_zst: bool = False) -> None:
        self._allow_bg_zst = bool(allow_bg_zst)
        self._file_cache_path = _cache_dir() / f"rollout-cache-v{CACHE_VERSION}.json"
        self._file_entries: dict[str, dict[str, Any]] = {}
        self._plain_tail_state: dict[str, tuple[int, int, bytes, dict[str, Any]]] = {}
        self._plain_disk_dirty = False
        self._last_plain_disk_save = 0.0
        self._loaded_disk = False
        self._home_sig = ""
        self._cache_gen = 0
        self._hist_key: tuple[Any, ...] | None = None
        self._hist_cutoff_ms: int = 0
        self._hist_col: HistColumnStore | None = None
        self._hist_agg: tuple[dict[str, _AggBucket], Any, int] | None = None
        self._hist_by_day: dict[str, list[Any]] | None = None
        self._hist_source_counts: dict[str, int] = {}
        self._hist_series_cache: dict[int, dict[tuple[int, str], list[Any]]] = {}
        self._hist_by_source_cache: dict[str, dict[str, Any]] = {}
        self._hist_summary_hash: str = ""
        self._hist_summary_data: dict[str, Any] | None = None
        self._hist_summary_scope: tuple[Any, ...] = ()
        self._hist_overlap_cache: dict[
            tuple[Any, ...],
            tuple[dict[str, list[Any]], dict[str, dict[str, list[Any]]], dict[str, int]],
        ] = {}
        self._hist_file_tz: tuple[Any, ...] = ()
        self._recent_zst_unpacked: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        self._recent_enrich_cache: dict[tuple[int, int, tuple[Any, ...]], tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]]] = {}
        self._enriched_key: tuple[Any, ...] | None = None
        self._enriched_cache: tuple[list[dict[str, Any]], list[int], dict[str, dict[str, Any]], dict[str, Any]] | None = None
        self._report_cache: dict[tuple[Any, ...], tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]] = {}
        self._heatmap_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._source_counts_key: tuple[Any, ...] | None = None
        self._source_counts_all: dict[str, int] = {}
        self._source_slice_key: tuple[Any, ...] | None = None
        self._source_slice_cache: dict[str, tuple[list[dict[str, Any]], list[int]]] = {}
        self._zst_meta_key: tuple[Any, ...] | None = None
        self._zst_meta_val: tuple[list[tuple[str, dict[str, Any], str]], dict[str, dict[str, Any]], dict[str, dict[str, dict[str, Any]]], set[str]] | None = None
        self._extra_scan_cache: dict[tuple[str, str, bool, int], tuple[float, list[tuple[str, Path, str, str, float]], bool]] = {}
        self._primary_dir_cache: tuple[Any, ...] | None = None
        self._sqlite_store = SqliteTimingStore()
        self._extra_sqlite_stores: dict[str, SqliteTimingStore] = {}
        self._zst_cache = ZstRolloutCache(allow_background=allow_bg_zst)
        self._quota_cache = QuotaTimelineCache(allow_background=allow_bg_zst)
        self._reconcile_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._recon_hist_key: str = ""
        self._recon_hist_store: ReconHistStore | None = None
        self._recon_hist_mem_key: tuple[Any, ...] | None = None
        self._recon_hist_mem_store: ReconHistStore | None = None

    def is_bg_indexing(self) -> bool:
        return self._zst_cache.is_bg_indexing() or self._quota_cache.is_bg_indexing()

    def _clear_hist_state(self) -> None:
        self._hist_key = None
        self._hist_col = None
        self._hist_agg = None
        self._hist_by_day = None
        self._hist_source_counts.clear()
        self._hist_series_cache.clear()
        self._hist_by_source_cache.clear()
        self._hist_summary_hash = ""
        self._hist_summary_data = None
        self._hist_summary_scope = ()
        self._hist_overlap_cache.clear()
        self._recent_zst_unpacked.clear()
        self._recon_hist_key = ""
        self._recon_hist_store = None
        self._recon_hist_mem_key = None
        self._recon_hist_mem_store = None

    def _hist_summary_path(self) -> Path:
        return self._zst_cache._shard_dir / f"hist-summary-v{CACHE_VERSION}.json"

    def _recon_hist_path(self) -> Path:
        return self._zst_cache._shard_dir / f"reconcile-hist-v{CACHE_VERSION}.bin"

    def _try_load_recon_hist(self, summary_hash: str) -> ReconHistStore | None:
        if not summary_hash:
            return None
        if self._recon_hist_key == summary_hash and self._recon_hist_store is not None:
            return self._recon_hist_store
        loaded = ReconHistStore.load(self._recon_hist_path(), summary_hash)
        if loaded is not None:
            self._recon_hist_key = summary_hash
            self._recon_hist_store = loaded
        return loaded

    def _save_recon_hist(self, summary_hash: str, hist_col: HistColumnStore, *, persist_disk: bool = True) -> ReconHistStore:
        rh = ReconHistStore.from_hist_col(hist_col)
        if persist_disk and summary_hash:
            rh.save(self._recon_hist_path(), summary_hash)
            self._recon_hist_key = summary_hash
            self._recon_hist_store = rh
        return rh

    @staticmethod
    def _is_valid_day_map(raw_map: Any) -> bool:
        if not isinstance(raw_map, dict):
            return False
        for k, v in raw_map.items():
            if not isinstance(k, str) or not isinstance(v, list) or len(v) < 3:
                return False
            if (
                isinstance(v[0], bool)
                or not isinstance(v[0], int)
                or isinstance(v[1], bool)
                or not isinstance(v[1], int)
                or isinstance(v[2], bool)
                or not isinstance(v[2], (int, float))
                or not math.isfinite(float(v[2]))
            ):
                return False
        return True

    def _try_load_hist_summary(self, summary_hash: str) -> dict[str, Any] | None:
        if self._hist_summary_hash == summary_hash and self._hist_summary_data is not None:
            return self._hist_summary_data
        sp = self._hist_summary_path()
        if not sp.is_file():
            return None
        try:
            raw = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            return None
        if (
            not isinstance(raw, dict)
            or raw.get("version") != CACHE_VERSION
            or _safe_int(raw.get("parser_rev"), 0) != PARSER_REV
            or raw.get("key") != summary_hash
            or not self._is_valid_day_map(raw.get("by_day"))
            or not isinstance(raw.get("source_counts"), dict)
        ):
            return None
        for sk, sv in raw["source_counts"].items():
            if not isinstance(sk, str) or isinstance(sv, bool) or not isinstance(sv, int) or sv < 0:
                return None
        bd_by_src = raw.get("by_day_by_source")
        if bd_by_src is not None:
            if not isinstance(bd_by_src, dict):
                return None
            for sk, dm in bd_by_src.items():
                if not isinstance(sk, str) or not self._is_valid_day_map(dm):
                    return None
        bnds = raw.get("bounds_by_source")
        if bnds is not None:
            if not isinstance(bnds, dict):
                return None
            for sk, bv in bnds.items():
                if (
                    not isinstance(sk, str)
                    or not isinstance(bv, dict)
                    or not isinstance(bv.get("min_day", ""), str)
                    or not isinstance(bv.get("max_day", ""), str)
                ):
                    return None
        self._hist_summary_hash = summary_hash
        self._hist_summary_data = raw
        return raw

    def _save_hist_summary(self, summary_hash: str, data: dict[str, Any]) -> None:
        payload = {
            "version": CACHE_VERSION,
            "parser_rev": PARSER_REV,
            "key": summary_hash,
            **data,
        }
        self._hist_summary_hash = summary_hash
        self._hist_summary_data = payload
        try:
            _atomic_write_json(self._hist_summary_path(), payload, pre_sanitized=True)
        except (OSError, TypeError, ValueError):
            pass

    def invalidate_sources_cache(self) -> None:
        self._extra_scan_cache.clear()
        self._primary_dir_cache = None
        self._zst_meta_key = None
        self._zst_meta_val = None
        self._zst_cache.invalidate_discovery()
        self._hist_summary_hash = ""
        self._hist_summary_data = None
        self._hist_summary_scope = ()
        self._hist_overlap_cache.clear()
        self._enriched_key = None
        self._enriched_cache = None
        self._report_cache.clear()
        self._heatmap_cache.clear()
        self._source_counts_key = None
        self._source_slice_key = None
        self._source_slice_cache.clear()
        self._reconcile_cache.clear()
        self._recon_hist_mem_key = None
        self._recon_hist_mem_store = None

    def request_stop(self) -> None:
        self._zst_cache.request_stop()
        self._quota_cache.request_stop()

    def stop(self) -> None:
        if self._plain_disk_dirty:
            self._save_disk_cache()
            self._plain_disk_dirty = False
            self._last_plain_disk_save = time.monotonic()
        self._sqlite_store.flush_cache()
        for esq in self._extra_sqlite_stores.values():
            esq.flush_cache()
        self._zst_cache.stop()
        self._quota_cache.stop()

    def set_zst_enabled(self, enabled: bool) -> None:
        self._zst_cache.set_enabled(enabled)
        self._reconcile_cache.clear()
        if not enabled:
            self._clear_hist_state()
            self._recent_enrich_cache.clear()
            self._enriched_key = None
            self._enriched_cache = None
            self._report_cache.clear()
            self._heatmap_cache.clear()
            self._source_counts_key = None

    def index_zst_now(self, *, include_archived: bool = False, budget_sec: float | None = None) -> dict[str, Any]:
        settings = load_ui_settings()
        all_sources = _configured_codex_sources(settings)
        enabled_sources = [s for s in all_sources if s["enabled"]]
        cold_cutoff_sec = int(time.time() // 86400) * 86400 - COLD_JSONL_AGE_SEC
        return self._zst_cache.index_pending_sync(
            _codex_home(),
            include_archived,
            budget_sec=budget_sec,
            cooperative=False,
            sources=enabled_sources,
            include_zst=bool(settings.get("include_zst", True)),
            cold_cutoff_sec=cold_cutoff_sec,
        )

    def _load_disk_cache(self) -> None:
        if self._loaded_disk:
            return
        self._loaded_disk = True
        _cleanup_stale_tmp_files(self._file_cache_path.parent)
        _cleanup_obsolete_cache_files(self._file_cache_path.parent)
        try:
            if self._file_cache_path.is_file():
                raw = json.loads(self._file_cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("version") == CACHE_VERSION and isinstance(raw.get("files"), dict):
                    cache_rev = _safe_int(raw.get("parser_rev"), 1)
                    valid_files: dict[str, dict[str, Any]] = {}
                    for k, ent in raw["files"].items():
                        if not isinstance(k, str) or not isinstance(ent, dict):
                            continue
                        sig = ent.get("sig")
                        recs = ent.get("records")
                        if not isinstance(sig, str) or not isinstance(recs, list):
                            continue
                        if not all(_is_valid_cached_raw_record(r) for r in recs):
                            continue
                        if cache_rev < 4 and recs and not recs[0].get("response_id"):
                            continue
                        if cache_rev < 5 and recs and any(
                            not r.get("has_tool_call")
                            and not r.get("has_message")
                            and r.get("rollout_first_item_ms") is None
                            and _safe_int(r.get("output"), 0) >= 200
                            for r in recs
                        ):
                            continue
                        if 4 <= cache_rev < 6 and not recs:
                            continue
                        if cache_rev < 7:
                            continue
                        quotas = ent.get("quotas")
                        if not isinstance(quotas, dict):
                            quotas = {}
                        valid_files[k] = {"sig": sig, "records": recs, "quotas": quotas}
                    self._file_entries = valid_files
        except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError, AttributeError):
            self._file_entries = {}

    def _save_disk_cache(self) -> None:
        try:
            _atomic_write_json(
                self._file_cache_path,
                {"version": CACHE_VERSION, "parser_rev": PARSER_REV, "files": self._file_entries},
                pre_sanitized=True,
            )
        except (OSError, ValueError, TypeError):
            pass

    def _discover_rollout_files(self, codex_home: Path, include_archived: bool) -> list[Path]:
        # Always prioritize active `sessions/` ahead of `archived_sessions/` so active files win dedup!
        ordered_roots = [codex_home / "sessions"]
        if include_archived:
            ordered_roots.append(codex_home / "archived_sessions")
        found: list[Path] = []
        for root in ordered_roots:
            if not root.is_dir():
                continue
            bucket = [p for p, _st in _scan_files_by_suffix(root, ".jsonl")]
            bucket.sort(key=lambda p: str(p))
            found.extend(bucket)
        return found

    def _scan_source_plain_jsonl(
        self,
        src: dict[str, Any],
        include_archived: bool,
        cold_cutoff_sec: int,
    ) -> list[tuple[str, Path, str, str, float]]:
        """Scan one source's plain *.jsonl files returning (cache_key, path, sig, source_id, mtime)."""
        sid = src["id"]
        shome: Path = src["path"]
        sres: Path = src["resolved"]
        is_primary = bool(src["is_primary"])
        now_mono = time.monotonic()
        ck = (sid, str(shome), bool(include_archived), cold_cutoff_sec)
        if not is_primary:
            cached = self._extra_scan_cache.get(ck)
            if cached is not None and not cached[2] and (now_mono - cached[0]) < EXTRA_COLD_SCAN_TTL_SEC:
                return cached[1]
        else:
            # On primary ~/.codex with 100+ historical date dirs, cache the full tree walk for 4s while ALWAYS
            # re-statting every known .jsonl AND scanning today's YYYY/MM/DD dir on every call (~0.08ms vs ~10ms)!
            pdc = self._primary_dir_cache
            if pdc is not None and pdc[0] == ck and (now_mono - pdc[1]) < 4.0:
                cached_paths, today_rel = pdc[2], pdc[3]
                cur_today_rel = datetime.now().strftime("%Y/%m/%d")
                if cur_today_rel == today_rel:
                    path_set = set(cached_paths)
                    today_dir = shome / "sessions" / today_rel
                    try:
                        if today_dir.is_dir():
                            with os.scandir(today_dir) as it_td:
                                for e_td in it_td:
                                    if e_td.name.endswith(".jsonl") and e_td.is_file():
                                        path_set.add(Path(e_td.path))
                    except OSError:
                        pass
                    out_fast: list[tuple[str, Path, str, str, float]] = []
                    sess_prefix = str(shome / "sessions") + os.sep
                    for p in sorted(path_set, key=lambda x: (0 if str(x).startswith(sess_prefix) else 1, str(x))):
                        try:
                            st = p.stat()
                        except OSError:
                            continue
                        sig = f"{st.st_size}:{st.st_mtime_ns}"
                        key = _source_cache_key(sid, p, shome, home_resolved=sres)
                        out_fast.append((key, p, sig, sid, float(st.st_mtime)))
                    return out_fast
        ordered_roots = [shome / "sessions"]
        if include_archived:
            ordered_roots.append(shome / "archived_sessions")
        out: list[tuple[str, Path, str, str, float]] = []
        has_hot = False
        dir_count = 0
        for root in ordered_roots:
            if not root.is_dir():
                continue
            bucket = _scan_files_by_suffix(root, ".jsonl")
            if is_primary and root.name == "sessions":
                try:
                    # Only enable tree cache when primary has many historical subdirs (unit tests have <= 4)
                    year_dirs = [e for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
                    for yd in year_dirs:
                        for md in os.scandir(yd.path):
                            if md.is_dir(follow_symlinks=False):
                                dir_count += 1
                except OSError:
                    dir_count = 0
            bucket.sort(key=lambda pair: str(pair[0]))
            for p, st in bucket:
                sig = f"{st.st_size}:{st.st_mtime_ns}"
                mt = float(st.st_mtime)
                if mt >= cold_cutoff_sec:
                    has_hot = True
                key = _source_cache_key(sid, p, shome, home_resolved=sres)
                out.append((key, p, sig, sid, mt))
        if not is_primary:
            if len(self._extra_scan_cache) >= 32:
                self._extra_scan_cache.clear()
            self._extra_scan_cache[ck] = (now_mono, out, has_hot)
        elif dir_count >= 3:
            self._primary_dir_cache = (ck, now_mono, [item[1] for item in out], datetime.now().strftime("%Y/%m/%d"))
        else:
            self._primary_dir_cache = None
        return out

    def load(
        self,
        settings: dict[str, Any],
        *,
        need_hist: bool = True,
        sq_cutoff_ms: int | None = None,
    ) -> tuple[list[dict[str, Any]], list[int], dict[str, Any] | None, dict[str, Any]]:
        all_sources = _configured_codex_sources(settings)
        enabled_sources = [s for s in all_sources if s["enabled"]]
        codex_home: Path = enabled_sources[0]["path"]
        hsig = str(codex_home)
        if self._home_sig and self._home_sig != hsig:
            self._file_entries.clear()
            self._plain_tail_state.clear()
            self._plain_disk_dirty = False
            self._last_plain_disk_save = 0.0
            self._loaded_disk = False
            self._clear_hist_state()
            self._recent_enrich_cache.clear()
            self._extra_scan_cache.clear()
            self._enriched_key = None
            self._enriched_cache = None
            self._report_cache.clear()
            self._heatmap_cache.clear()
            self._source_counts_key = None
            self._cache_gen += 1
        self._home_sig = hsig
        self._load_disk_cache()
        use_sqlite = bool(settings.get("use_logs_sqlite", True))
        include_zst = bool(settings.get("include_zst", True))
        include_archived = bool(settings.get("include_archived", False))
        tz_sig = _current_tz_sig()
        source_exists: dict[str, bool] = {s["id"]: s["path"].is_dir() for s in all_sources}
        codex_home_exists = source_exists.get("primary", False)
        enabled_src_ids = {s["id"] for s in enabled_sources}
        sources_sig = tuple((s["id"], str(s["path"]), s["label"], bool(s["enabled"])) for s in all_sources)

        cold_cutoff_sec = int(time.time() // 86400) * 86400 - COLD_JSONL_AGE_SEC
        all_plain_discovered: list[tuple[str, Path, str, str, float]] = []
        cold_candidates: list[tuple[str, Path, str, str, float]] = []
        for src in enabled_sources:
            if not source_exists.get(src["id"], False):
                continue
            src_plain = self._scan_source_plain_jsonl(src, include_archived, cold_cutoff_sec)
            all_plain_discovered.extend(src_plain)
            for item in src_plain:
                if item[4] < cold_cutoff_sec:
                    cold_candidates.append(item)

        if len(cold_candidates) > COLD_JSONL_THRESHOLD:
            # UTC midnight rollover guard: keep warm files already in _file_entries inside fg_plain_items
            # until ZstRolloutCache confirms they are indexed in shards so midnight cutoff never drops a session!
            with self._zst_cache._lock:
                zst_indexed_sigs = {
                    ck: ent.get("sig") for ck, ent in self._zst_cache._entries.items()
                }
                zst_failed_sigs = dict(self._zst_cache._failed_sigs)
                zst_unreadable_sigs = dict(self._zst_cache._unreadable_sigs)
            cold_keys_set: set[str] = set()
            for item in cold_candidates:
                ck, _cp, csig, _csid, _cmt = item
                already_in_shard = (
                    zst_indexed_sigs.get(ck) == csig
                    or zst_failed_sigs.get(ck) == csig
                    or zst_unreadable_sigs.get(ck) == csig
                )
                if already_in_shard or ck not in self._file_entries:
                    cold_keys_set.add(ck)
            fg_plain_items = [item for item in all_plain_discovered if item[0] not in cold_keys_set]
            archive_cold_plain = [(k, p, sig, sid) for (k, p, sig, sid, _mt) in cold_candidates]
        else:
            fg_plain_items = all_plain_discovered
            archive_cold_plain = []

        active_keys: set[str] = set()
        dirty = False
        plain_raws: list[tuple[str, dict[str, Any]]] = []
        merged_quotas: dict[str, dict[str, Any]] = {}
        quotas_by_source: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        fg_plain_by_source: dict[str, int] = defaultdict(int)

        for key, p, sig, sid, _mt in fg_plain_items:
            active_keys.add(key)
            fg_plain_by_source[sid] += 1
            cached = self._file_entries.get(key)
            if cached and cached.get("sig") == sig:
                recs = cached.get("records") or []
                qmap = cached.get("quotas") or {}
            else:
                try:
                    if parse_rollout_file is _DEFAULT_PARSE_ROLLOUT_FILE:
                        recs, qmap, new_tail = _parse_rollout_file_incremental(p, self._plain_tail_state.get(key))
                        if new_tail is not None:
                            self._plain_tail_state[key] = new_tail
                        else:
                            self._plain_tail_state.pop(key, None)
                    else:
                        recs, qmap = parse_rollout_file(p, raise_on_error=True)
                        self._plain_tail_state.pop(key, None)
                except OSError:
                    # Transient read error: drop possibly half-mutated tail state and skip caching empty records
                    self._plain_tail_state.pop(key, None)
                    continue
                self._file_entries[key] = {"sig": sig, "records": recs, "quotas": qmap}
                dirty = True
            for rec in recs:
                plain_raws.append((sid, rec))
            if isinstance(qmap, dict):
                sq_map = quotas_by_source[sid]
                for lid, qv in qmap.items():
                    if not isinstance(qv, dict):
                        continue
                    qv_ts = _safe_int(qv.get("ts_ms"), 0)
                    prev_q = merged_quotas.get(lid)
                    if prev_q is None or qv_ts > _safe_int(prev_q.get("ts_ms"), 0):
                        merged_quotas[lid] = qv
                    prev_sq = sq_map.get(lid)
                    if prev_sq is None or qv_ts > _safe_int(prev_sq.get("ts_ms"), 0):
                        sq_map[lid] = qv

        # Evict files that disappeared from disk or moved to cold shard cache; keep archived/disabled/offline-source entries warm!
        for dead in list(self._file_entries.keys()):
            if dead in active_keys:
                continue
            if not include_archived and _is_archived_key(dead):
                continue
            dead_sid = _key_source_id(dead)
            if dead_sid not in enabled_src_ids or not source_exists.get(dead_sid, False):
                continue
            self._file_entries.pop(dead, None)
            self._plain_tail_state.pop(dead, None)
            dirty = True

        if dirty:
            self._cache_gen += 1
            self._plain_disk_dirty = True
        if self._plain_disk_dirty:
            now_mono = time.monotonic()
            if self._last_plain_disk_save == 0.0 or (now_mono - self._last_plain_disk_save) >= 15.0:
                self._save_disk_cache()
                self._plain_disk_dirty = False
                self._last_plain_disk_save = now_mono

        # Quantize SQLite historical cutoff to UTC day boundary so entries never vanish across time drift!
        if sq_cutoff_ms is None:
            sq_cutoff_ms = (int(time.time() // 86400) * 86400 - (SQLITE_SPAN_RETENTION_SEC + 86400)) * 1000

        # Non-blocking snapshot of compressed *.jsonl.zst & cold historical *.jsonl sessions (evicts >15d raw tuples!)
        zst_entries, zst_gen, zst_status = self._zst_cache.get_snapshot(
            codex_home,
            include_archived,
            enabled=include_zst,
            sources=enabled_sources,
            cold_jsonl_files=archive_cold_plain,
            cold_cutoff_sec=cold_cutoff_sec if archive_cold_plain else None,
            retain_rows_since_ms=sq_cutoff_ms,
        )
        # In synchronous CLI mode (allow_bg_zst=False), if cold plain *.jsonl files were routed to shard
        # cache but have not been indexed yet, index them synchronously once so CLI never drops cold plain sessions!
        if archive_cold_plain and not self._allow_bg_zst:
            with self._zst_cache._lock:
                has_pending_cold = any(
                    (
                        (self._zst_cache._entries.get(ck) is None or self._zst_cache._entries[ck].get("sig") != csig)
                        and self._zst_cache._failed_sigs.get(ck) != csig
                        and self._zst_cache._unreadable_sigs.get(ck) != csig
                    )
                    for ck, _cp, csig, _csid in archive_cold_plain
                )
            if has_pending_cold:
                self._zst_cache.index_pending_sync(
                    codex_home,
                    include_archived,
                    cooperative=False,
                    sources=enabled_sources,
                    include_zst=False,
                    cold_cutoff_sec=cold_cutoff_sec,
                    cold_jsonl_override=archive_cold_plain,
                )
                zst_entries, zst_gen, zst_status = self._zst_cache.get_snapshot(
                    codex_home,
                    include_archived,
                    enabled=include_zst,
                    sources=enabled_sources,
                    cold_jsonl_files=archive_cold_plain,
                    cold_cutoff_sec=cold_cutoff_sec,
                    retain_rows_since_ms=sq_cutoff_ms,
                )
        if not include_zst and not archive_cold_plain and (self._hist_col is not None or self._hist_summary_data is not None):
            self._clear_hist_state()

        # Cache per-(zst_gen, evict_gen) sorted entries, pre-parsed source_ids, quotas, and recent extra-source set
        # so warm polls never re-sort 2,800+ entries AND evicted historical rows are released immediately after shard flush!
        zst_evict_gen = self._zst_cache._evict_gen
        zst_meta_key = (zst_gen, zst_evict_gen, len(zst_entries), sources_sig, include_zst, include_archived, sq_cutoff_ms)
        if self._zst_meta_key == zst_meta_key and self._zst_meta_val is not None:
            zst_entries_tagged, zst_q_all, zst_q_by_src, zst_recent_extra_sids = self._zst_meta_val
        else:
            src_rank = {s["id"]: idx for idx, s in enumerate(enabled_sources)}
            zst_entries_tagged = [(zk, ent, _key_source_id(zk)) for zk, ent in zst_entries]
            if len(enabled_sources) > 1 and zst_entries_tagged:
                zst_entries_tagged.sort(key=lambda item: src_rank.get(item[2], 999))
            zst_q_all = {}
            zst_q_by_src = defaultdict(dict)
            zst_recent_extra_sids = set()
            for _zk, ent, z_sid in zst_entries_tagged:
                if z_sid != "primary" and _safe_int(ent.get("max_ts"), 0) >= sq_cutoff_ms:
                    zst_recent_extra_sids.add(z_sid)
                qmap = ent.get("quotas")
                if isinstance(qmap, dict) and qmap:
                    sq_map = zst_q_by_src[z_sid]
                    for lid, qv in qmap.items():
                        if not isinstance(qv, dict):
                            continue
                        qv_ts = _safe_int(qv.get("ts_ms"), 0)
                        prev_q = zst_q_all.get(lid)
                        if prev_q is None or qv_ts > _safe_int(prev_q.get("ts_ms"), 0):
                            zst_q_all[lid] = qv
                        prev_sq = sq_map.get(lid)
                        if prev_sq is None or qv_ts > _safe_int(prev_sq.get("ts_ms"), 0):
                            sq_map[lid] = qv
            zst_q_by_src = dict(zst_q_by_src)
            self._zst_meta_key = zst_meta_key
            self._zst_meta_val = (zst_entries_tagged, zst_q_all, zst_q_by_src, zst_recent_extra_sids)

        for lid, qv in zst_q_all.items():
            qv_ts = _safe_int(qv.get("ts_ms"), 0)
            prev_q = merged_quotas.get(lid)
            if prev_q is None or qv_ts > _safe_int(prev_q.get("ts_ms"), 0):
                merged_quotas[lid] = qv
        for z_sid, sq_z in zst_q_by_src.items():
            sq_map = quotas_by_source[z_sid]
            for lid, qv in sq_z.items():
                qv_ts = _safe_int(qv.get("ts_ms"), 0)
                prev_sq = sq_map.get(lid)
                if prev_sq is None or qv_ts > _safe_int(prev_sq.get("ts_ms"), 0):
                    sq_map[lid] = qv

        sqlite_status = (
            self._sqlite_store.sync_incremental(codex_home)
            if use_sqlite
            else {"mode": "disabled", "spans_cached": 0, "last_id": 0, "last_scan_ts": 0.0, "last_error": ""}
        )

        # Sync per-source SQLite ONLY for extra sources that actually have recent records within SQLite retention!
        extra_sq_sig_parts: list[tuple[Any, ...]] = []
        if use_sqlite and len(enabled_sources) > 1:
            recent_extra_sids: set[str] = set(zst_recent_extra_sids)
            for sid, raw in plain_raws:
                if sid != "primary" and _safe_int(raw.get("ts_ms"), 0) >= sq_cutoff_ms:
                    recent_extra_sids.add(sid)
            for src in enabled_sources:
                sid = src["id"]
                if sid == "primary" or sid not in recent_extra_sids:
                    continue
                esq = self._extra_sqlite_stores.get(sid)
                if esq is None:
                    esq = SqliteTimingStore(cache_suffix=sid)
                    self._extra_sqlite_stores[sid] = esq
                st_extra = esq.sync_incremental(src["path"])
                extra_sq_sig_parts.append((sid, st_extra.get("mode"), esq._span_gen, st_extra.get("spans_cached")))
        # Prune disabled or removed extra SQLite stores so memory/cache handles never leak
        for dead_esid in [k for k in self._extra_sqlite_stores.keys() if k not in enabled_src_ids]:
            old_esq = self._extra_sqlite_stores.pop(dead_esid, None)
            if old_esq is not None:
                try:
                    old_esq.flush_cache()
                except Exception:
                    pass
        extra_sq_sig = tuple(extra_sq_sig_parts)

        # Pick primary quota: prefer "codex" bucket if available, else newest non-empty bucket
        latest_quota: dict[str, Any] | None = merged_quotas.get("codex")
        if latest_quota is None and merged_quotas:
            latest_quota = max(merged_quotas.values(), key=lambda x: _safe_int(x.get("ts_ms"), 0))

        zst_by_source = zst_status.get("by_source") or {}
        sources_meta: list[dict[str, Any]] = []
        for s in all_sources:
            sid = s["id"]
            zb = zst_by_source.get(sid) or {}
            fg_cnt = fg_plain_by_source.get(sid, 0)
            arch_idx = int(zb.get("indexed", 0))
            arch_pend = int(zb.get("pending", 0))
            sources_meta.append(
                {
                    "id": sid,
                    "label": s["label"],
                    "path": "" if s["is_primary"] else s["path_str"],
                    "is_primary": bool(s["is_primary"]),
                    "enabled": bool(s["enabled"]),
                    "exists": bool(source_exists.get(sid, False)),
                    "files": fg_cnt + arch_idx,
                    "indexed_files": fg_cnt + arch_idx,
                    "pending_files": arch_pend,
                }
            )

        total_files_count = len(fg_plain_items) + zst_status["indexed_files"]
        # Determine whether columnar history is already loaded or must be built now
        if self._hist_file_tz != tz_sig:
            self._clear_hist_state()
            self._hist_file_tz = tz_sig
        has_hist_candidates = any(_safe_int(item[1].get("max_ts"), 0) < sq_cutoff_ms for item in zst_entries_tagged)
        hist_key = (zst_gen, len(zst_entries_tagged), sources_sig, include_zst, include_archived, sq_cutoff_ms, tz_sig)
        hist_col_ready = bool(self._hist_col is not None and self._hist_key == hist_key)
        want_col_loaded = bool((need_hist and has_hist_candidates) or hist_col_ready)

        memo_key = (
            self._cache_gen,
            zst_gen,
            bool(zst_status.get("indexing")),
            sources_sig,
            codex_home_exists,
            include_zst,
            include_archived,
            total_files_count,
            sq_cutoff_ms,
            use_sqlite,
            sqlite_status.get("mode"),
            self._sqlite_store._span_gen if use_sqlite else 0,
            sqlite_status.get("spans_cached"),
            extra_sq_sig,
            tz_sig,
            want_col_loaded,
        )
        if self._enriched_key == memo_key and self._enriched_cache is not None and (
            not need_hist or not has_hist_candidates or hist_col_ready or self._hist_key == hist_key
        ):
            cached_rec, cached_rts, _cached_qmap, cached_meta = self._enriched_cache
            return cached_rec, cached_rts, latest_quota, {
                **cached_meta,
                "sqlite": sqlite_status,
                "zst": zst_status,
                "sources_meta": sources_meta,
                "quotas_by_source": dict(quotas_by_source),
                "memo_key": memo_key,
            }

        # Partition archive entries into immutable historical (< sq_cutoff_ms) vs recent (>= sq_cutoff_ms)
        hist_tagged: list[tuple[str, dict[str, Any], str]] = []
        recent_zst_tagged: list[tuple[str, dict[str, Any], str]] = []
        for item in zst_entries_tagged:
            if _safe_int(item[1].get("max_ts"), 0) < sq_cutoff_ms:
                hist_tagged.append(item)
            else:
                recent_zst_tagged.append(item)

        # Unpack ONLY recent (>= sq_cutoff_ms) archive files, preserving primary-before-extra dedup order!
        recent_zst_by_zk: dict[str, list[dict[str, Any]]] = {}
        live_recent_zks: set[str] = set()
        missing_recent_rows: list[tuple[str, dict[str, Any], str]] = []
        for zk, ent, z_sid in recent_zst_tagged:
            live_recent_zks.add(zk)
            zsig = str(ent.get("sig") or "")
            cached_ru = self._recent_zst_unpacked.get(zk)
            if cached_ru is not None and cached_ru[0] == zsig:
                recent_zst_by_zk[zk] = cached_ru[1]
            else:
                rws = ent.get("rows")
                if rws is None:
                    missing_recent_rows.append((zk, ent, z_sid))
                else:
                    unpacked = [_unpack_raw_record_one(row) for row in rws]
                    self._recent_zst_unpacked[zk] = (zsig, unpacked)
                    recent_zst_by_zk[zk] = unpacked
        if missing_recent_rows:
            missing_sig_by_zk = {zk: str(ent.get("sig") or "") for zk, ent, _sid in missing_recent_rows}

            def _on_recent_rows(zk: str, z_sid: str, rows: list[tuple[Any, ...]]) -> None:
                unpacked = [_unpack_raw_record_one(row) for row in rows]
                self._recent_zst_unpacked[zk] = (missing_sig_by_zk.get(zk, ""), unpacked)
                recent_zst_by_zk[zk] = unpacked

            self._zst_cache.stream_entries_rows(missing_recent_rows, _on_recent_rows)

        recent_zst_raws: list[tuple[str, dict[str, Any]]] = []
        for zk, _ent, z_sid in recent_zst_tagged:
            unpacked = recent_zst_by_zk.get(zk)
            if unpacked:
                for ur in unpacked:
                    recent_zst_raws.append((z_sid, ur))

        if len(self._recent_zst_unpacked) > len(live_recent_zks):
            for dead_rzk in list(self._recent_zst_unpacked.keys()):
                if dead_rzk not in live_recent_zks:
                    self._recent_zst_unpacked.pop(dead_rzk, None)

        # Deduplicate recent/active records FIRST (strictly prioritizing primary plain -> primary recent_zst -> extra plain -> extra recent_zst)
        pri_plain_raws = [it for it in plain_raws if it[0] == "primary"]
        ext_plain_raws = [it for it in plain_raws if it[0] != "primary"]
        pri_rzst_raws = [it for it in recent_zst_raws if it[0] == "primary"]
        ext_rzst_raws = [it for it in recent_zst_raws if it[0] != "primary"]
        unique_recent: list[tuple[str, dict[str, Any]]] = []
        seen_rids: dict[str, int] = {}
        seen_fps: set[tuple[int, str, int, int, int, int]] = set()
        old_recent_items: list[tuple[int, str, tuple[int, str, int, int, int, int] | None]] = []
        for sid, raw in (*pri_plain_raws, *pri_rzst_raws, *ext_plain_raws, *ext_rzst_raws):
            ts_r = _safe_int(raw.get("ts_ms"), 0)
            rid = str(raw.get("response_id") or "")
            fp: tuple[int, str, int, int, int, int] | None = None
            if rid:
                if rid in seen_rids:
                    continue
                seen_rids[rid] = ts_r
            else:
                fp = _no_rid_fp_raw(raw)
                if fp in seen_fps:
                    continue
                seen_fps.add(fp)
            unique_recent.append((sid, raw))
            if ts_r < sq_cutoff_ms + 60_000:
                old_recent_items.append((ts_r, rid, fp))

        # Build or reuse compact HistColumnStore (or serve 1h/today/7d from ~18KB hist-summary-v3.json!)
        hist_summary_data: dict[str, Any] | None = None
        excluded_hist: set[int] = set()
        excluded_day_deltas: dict[str, list[Any]] = {}
        excluded_day_deltas_by_src: dict[str, dict[str, list[Any]]] = {}
        excluded_src_counts: dict[str, int] = {}

        def _compute_hist_overlap(hc: HistColumnStore) -> None:
            nonlocal excluded_hist, excluded_day_deltas, excluded_day_deltas_by_src, excluded_src_counts
            if len(hc) == 0 or not (seen_rids or seen_fps):
                return
            excluded_hist = hc.find_overlap_indices(seen_rids, seen_fps)
            if not excluded_hist:
                return
            for ex_i in excluded_hist:
                ex_sid = hc.sources[hc.src_i[ex_i]]
                excluded_src_counts[ex_sid] = excluded_src_counts.get(ex_sid, 0) + 1
                d_ex = hc.days[hc.day_i[ex_i]]
                tok_ex = hc.inp[ex_i] + hc.cw[ex_i] + hc.out[ex_i]
                c_ex = hc.cost[ex_i]
                c_add = 0.0 if math.isnan(c_ex) else c_ex
                dc = excluded_day_deltas.get(d_ex)
                if dc is None:
                    excluded_day_deltas[d_ex] = [1, tok_ex, c_add]
                else:
                    dc[0] += 1
                    dc[1] += tok_ex
                    dc[2] += c_add
                s_map = excluded_day_deltas_by_src.get(ex_sid)
                if s_map is None:
                    s_map = {}
                    excluded_day_deltas_by_src[ex_sid] = s_map
                sdc = s_map.get(d_ex)
                if sdc is None:
                    s_map[d_ex] = [1, tok_ex, c_add]
                else:
                    sdc[0] += 1
                    sdc[1] += tok_ex
                    sdc[2] += c_add

        def _compute_surgical_summary_overlap(summary_hash_key: str, loaded_sum: dict[str, Any] | None, *, persist_ok: bool) -> None:
            """Stream ONLY the bisect-matched hist_tagged entries intersecting old_recent timestamps (disk + RAM memoized!)."""
            nonlocal excluded_day_deltas, excluded_day_deltas_by_src, excluded_src_counts
            if not old_recent_items or not hist_tagged:
                return
            ov_hasher = hashlib.sha256()
            ov_rids: set[str] = set()
            ov_fps: set[tuple[int, str, int, int, int, int]] = set()
            ov_ts_sorted: list[int] = []
            for ts_o, rid_o, fp_o in old_recent_items:
                ov_ts_sorted.append(ts_o)
                if rid_o:
                    ov_rids.add(rid_o)
                    ov_hasher.update(f"r:{ts_o}:{rid_o}\n".encode("utf-8", "replace"))
                elif fp_o is not None:
                    ov_fps.add(fp_o)
                    ov_hasher.update(f"f:{fp_o}\n".encode("utf-8", "replace"))
            ov_ts_sorted.sort()
            ov_digest = ov_hasher.hexdigest()
            ov_cache_key = (summary_hash_key, len(old_recent_items), ov_digest)
            cached_ov = self._hist_overlap_cache.get(ov_cache_key)
            if cached_ov is not None:
                excluded_day_deltas, excluded_day_deltas_by_src, excluded_src_counts = cached_ov
                return
            # Check persisted privacy-safe overlap cache inside hist-summary-v3.json (0 shards read on cold boot!)
            disk_ov_key = f"{len(old_recent_items)}:{ov_digest}"
            if isinstance(loaded_sum, dict):
                disk_ov_map = loaded_sum.get("overlap_cache")
                disk_ent = disk_ov_map.get(disk_ov_key) if isinstance(disk_ov_map, dict) else None
                if (
                    isinstance(disk_ent, dict)
                    and self._is_valid_day_map(disk_ent.get("d"))
                    and isinstance(disk_ent.get("ds"), dict)
                    and all(isinstance(sk, str) and self._is_valid_day_map(sv) for sk, sv in disk_ent["ds"].items())
                    and isinstance(disk_ent.get("sc"), dict)
                    and all(isinstance(sk, str) and not isinstance(sv, bool) and isinstance(sv, int) for sk, sv in disk_ent["sc"].items())
                ):
                    excluded_day_deltas = {dk: [int(dv[0]), int(dv[1]), float(dv[2])] for dk, dv in disk_ent["d"].items()}
                    excluded_day_deltas_by_src = {
                        sk: {dk: [int(dv[0]), int(dv[1]), float(dv[2])] for dk, dv in sv.items()}
                        for sk, sv in disk_ent["ds"].items()
                    }
                    excluded_src_counts = {sk: int(sv) for sk, sv in disk_ent["sc"].items()}
                    if len(self._hist_overlap_cache) >= 4:
                        self._hist_overlap_cache.clear()
                    self._hist_overlap_cache[ov_cache_key] = (
                        excluded_day_deltas,
                        excluded_day_deltas_by_src,
                        excluded_src_counts,
                    )
                    return

            ov_hist_entries: list[tuple[str, dict[str, Any], str]] = []
            for item in hist_tagged:
                ent_h = item[1]
                e_min = _safe_int(ent_h.get("min_ts"), 0)
                e_max = _safe_int(ent_h.get("max_ts"), 0)
                bi = bisect.bisect_left(ov_ts_sorted, e_min - 60_000)
                if bi < len(ov_ts_sorted) and ov_ts_sorted[bi] <= e_max + 60_000:
                    ov_hist_entries.append(item)

            if ov_hist_entries:
                seen_oh_rids: set[str] = set()
                seen_oh_fps: set[tuple[int, str, int, int, int, int]] = set()
                tier_c: dict[str, str] = {}
                price_c: dict[tuple[str, str], tuple[float, float, float, float, float] | None] = {}
                day_c: dict[int, str] = {}

                def _on_ov_entry(_zk: str, z_sid: str, rows: list[tuple[Any, ...]]) -> None:
                    for row in rows:
                        ts_h: int = row[2]
                        if ts_h < _MIN_I64:
                            ts_h = _MIN_I64
                        elif ts_h > _MAX_I64:
                            ts_h = _MAX_I64
                        out_h: int = row[12]
                        if out_h < 0:
                            out_h = 0
                        elif out_h > _MAX_I64:
                            out_h = _MAX_I64
                        reas_h: int = row[13]
                        if reas_h < 0:
                            reas_h = 0
                        elif reas_h > out_h:
                            reas_h = out_h
                        inp_h: int = row[9]
                        if inp_h < 0:
                            inp_h = 0
                        elif inp_h > _MAX_I64:
                            inp_h = _MAX_I64
                        cr_h: int = row[10]
                        if cr_h < 0:
                            cr_h = 0
                        elif cr_h > inp_h:
                            cr_h = inp_h
                        cw_h: int = row[11]
                        if cw_h < 0:
                            cw_h = 0
                        elif cw_h > _MAX_I64:
                            cw_h = _MAX_I64
                        model_h = row[5] or "unknown"
                        rid_h = row[3]
                        if rid_h:
                            if rid_h not in ov_rids:
                                continue
                            if rid_h in seen_oh_rids:
                                continue
                            seen_oh_rids.add(rid_h)
                        else:
                            if not ov_fps:
                                continue
                            fp_h = (ts_h, model_h, inp_h, cr_h, out_h, reas_h)
                            if fp_h not in ov_fps:
                                continue
                            if fp_h in seen_oh_fps:
                                continue
                            seen_oh_fps.add(fp_h)
                        excluded_src_counts[z_sid] = excluded_src_counts.get(z_sid, 0) + 1
                        slot_h = (ts_h // 1000) // 900
                        d_ex = day_c.get(slot_h)
                        if d_ex is None:
                            _, d_ex = _format_local_ts_day(ts_h, tz_sig)
                            day_c[slot_h] = d_ex
                        tok_ex = inp_h + cw_h + out_h
                        raw_tier = row[7]
                        if raw_tier == "":
                            service_tier = ""
                        else:
                            service_tier = tier_c.get(raw_tier)
                            if service_tier is None:
                                service_tier = _sanitize_tier(raw_tier)
                                tier_c[raw_tier] = service_tier
                        pk = (model_h, service_tier)
                        if pk not in price_c:
                            price_c[pk] = _resolve_price_mult(model_h, service_tier)
                        pc = price_c[pk]
                        if pc is None:
                            c_add = 0.0
                        else:
                            p_in, p_out, p_cr, p_cw, mult = pc
                            c_add = ((((inp_h - cr_h) * p_in) + (cr_h * p_cr) + (cw_h * p_cw) + (out_h * p_out)) * 1e-6) * mult
                        dc = excluded_day_deltas.get(d_ex)
                        if dc is None:
                            excluded_day_deltas[d_ex] = [1, tok_ex, c_add]
                        else:
                            dc[0] += 1
                            dc[1] += tok_ex
                            dc[2] += c_add
                        s_map = excluded_day_deltas_by_src.get(z_sid)
                        if s_map is None:
                            s_map = {}
                            excluded_day_deltas_by_src[z_sid] = s_map
                        sdc = s_map.get(d_ex)
                        if sdc is None:
                            s_map[d_ex] = [1, tok_ex, c_add]
                        else:
                            sdc[0] += 1
                            sdc[1] += tok_ex
                            sdc[2] += c_add

                self._zst_cache.stream_entries_rows(ov_hist_entries, _on_ov_entry)
                gc.collect()
                _release_freed_os_memory()

            if len(self._hist_overlap_cache) >= 4:
                self._hist_overlap_cache.clear()
            self._hist_overlap_cache[ov_cache_key] = (
                excluded_day_deltas,
                excluded_day_deltas_by_src,
                excluded_src_counts,
            )
            if persist_ok and isinstance(loaded_sum, dict) and loaded_sum.get("key") == summary_hash_key:
                prev_ov = loaded_sum.get("overlap_cache")
                next_ov = dict(prev_ov) if isinstance(prev_ov, dict) else {}
                if len(next_ov) >= 4:
                    next_ov = {}
                next_ov[disk_ov_key] = {
                    "d": excluded_day_deltas,
                    "ds": excluded_day_deltas_by_src,
                    "sc": excluded_src_counts,
                }
                updated_sum = {k: v for k, v in loaded_sum.items() if k not in ("version", "parser_rev", "key")}
                updated_sum["overlap_cache"] = next_ov
                self._save_hist_summary(summary_hash_key, updated_sum)

        hist_summary_is_stale = False
        if not hist_tagged:
            self._hist_key = hist_key
            self._hist_cutoff_ms = sq_cutoff_ms
            self._hist_col = None
            self._hist_agg = None
            self._hist_by_day = None
            self._hist_source_counts = {}
            self._hist_series_cache.clear()
            self._hist_by_source_cache.clear()
            self._hist_summary_hash = ""
            self._hist_summary_data = None
            self._hist_summary_scope = ()
            self._hist_overlap_cache.clear()
        elif self._hist_col is not None and self._hist_key == hist_key:
            hist_summary_data = self._hist_summary_data
            _compute_hist_overlap(self._hist_col)
        else:
            # Compute deterministic privacy-safe summary hash covering shards, sources, flags, cutoff, pricing, and TZ
            shard_sigs = self._zst_cache.get_shard_sigs()
            pricing_digest = _current_pricing_digest()
            summary_scope = (
                tuple((s_id, bool(s_en)) for s_id, _sp, _sl, s_en in sources_sig),
                bool(include_zst),
                bool(include_archived),
                sq_cutoff_ms,
                str(tz_sig),
                pricing_digest,
            )
            key_blob = json.dumps(
                [
                    [[s_id, bool(s_en)] for s_id, _sp, _sl, s_en in sources_sig],
                    bool(include_zst),
                    bool(include_archived),
                    sq_cutoff_ms,
                    str(tz_sig),
                    pricing_digest,
                    len(hist_tagged),
                    shard_sigs,
                ],
                separators=(",", ":"),
            ).encode("utf-8")
            summary_hash = hashlib.sha256(key_blob).hexdigest()

            loaded_summary = None
            hist_summary_is_stale = False
            if not need_hist:
                loaded_summary = self._try_load_hist_summary(summary_hash)
                if loaded_summary is not None:
                    self._hist_summary_scope = summary_scope
                # While background indexing is actively flushing shards every 4s, reuse previous in-memory summary
                # on 1h/today/7d polls ONLY when sources/flags/cutoff/TZ/pricing scope still matches identically!
                if (
                    loaded_summary is None
                    and zst_status.get("indexing")
                    and self._hist_summary_data is not None
                    and self._hist_summary_scope == summary_scope
                ):
                    loaded_summary = self._hist_summary_data
                    hist_summary_is_stale = True
            if loaded_summary is not None:
                # Lazy fast-path: zero full historical scan (~18KB summary + surgical bisect overlap check!)
                self._hist_col = None
                self._hist_agg = None
                self._hist_series_cache.clear()
                self._hist_by_source_cache.clear()
                self._hist_by_day = loaded_summary.get("by_day") or {}
                self._hist_source_counts = {
                    str(k): int(v) for k, v in (loaded_summary.get("source_counts") or {}).items()
                }
                hist_summary_data = loaded_summary
                _compute_surgical_summary_overlap(
                    self._hist_summary_hash or summary_hash,
                    loaded_summary,
                    persist_ok=bool(self._hist_summary_hash == summary_hash and not zst_status.get("indexing")),
                )
            else:
                # Stream historical shards ONE at a time directly into pre-sized array-backed HistColumnStore!
                est_hist_rows = sum(_safe_int(ent.get("row_count"), 0) for _zk, ent, _sid in hist_tagged)
                hist_col = HistColumnStore(capacity=est_hist_rows)
                seen_h_rids: set[str] = set()
                seen_h_fps: dict[int, int | list[int]] = {}
                tier_cache: dict[str, str] = {}
                eff_cache: dict[str, str] = {}
                price_cache: dict[tuple[str, str], tuple[float, float, float, float, float] | None] = {}

                def _on_hist_entry(_zk: str, z_sid: str, rows: list[tuple[Any, ...]]) -> None:
                    hist_col.append_packed_rows(
                        rows,
                        tz_sig,
                        z_sid,
                        seen_h_rids,
                        seen_h_fps,
                        tier_cache=tier_cache,
                        eff_cache=eff_cache,
                        price_cache=price_cache,
                    )

                self._zst_cache.stream_entries_rows(hist_tagged, _on_hist_entry)
                hist_col.finalize(seen_h_rids, seen_h_fps)
                del seen_h_rids, seen_h_fps

                self._hist_key = hist_key
                self._hist_cutoff_ms = sq_cutoff_ms
                self._hist_col = hist_col
                self._hist_series_cache.clear()
                self._hist_by_source_cache.clear()

                if len(hist_col) > 0:
                    now_ms_est = int(time.time() * 1000)
                    warm_slot = (
                        _choose_series_slot_ms(max(60_000.0, float(max(0, now_ms_est - hist_col.ts_ms[0]))))
                        if len(hist_col) > SERIES_BUCKET_THRESHOLD
                        else 0
                    )
                    multi_src = len(enabled_sources) > 1
                    src_span_hints: dict[str, tuple[int, int]] = {}
                    if multi_src:
                        for _zk, ent, z_sid in zst_entries_tagged:
                            mn_t = _safe_int(ent.get("min_ts"), 0)
                            mx_t = _safe_int(ent.get("max_ts"), mn_t)
                            if mn_t <= 0 and mx_t <= 0:
                                continue
                            if mn_t <= 0:
                                mn_t = mx_t
                            prev_sp = src_span_hints.get(z_sid)
                            if prev_sp is None:
                                src_span_hints[z_sid] = (mn_t, mx_t)
                            else:
                                src_span_hints[z_sid] = (mn_t if mn_t < prev_sp[0] else prev_sp[0], mx_t if mx_t > prev_sp[1] else prev_sp[1])
                        for sid_p, _raw_p in plain_raws:
                            prev_sp = src_span_hints.get(sid_p)
                            if prev_sp is not None and now_ms_est > prev_sp[1]:
                                src_span_hints[sid_p] = (prev_sp[0], now_ms_est)
                    (
                        self._hist_agg,
                        self._hist_by_day,
                        warm_buckets,
                        self._hist_source_counts,
                        self._hist_by_source_cache,
                    ) = hist_col.build_indices(
                        warm_slot,
                        build_by_source=multi_src,
                        src_span_hints=src_span_hints,
                    )
                    if warm_slot and warm_buckets:
                        self._hist_series_cache[warm_slot] = warm_buckets

                    # Compute exact overlap deltas BEFORE optional column release so 1h/today/7d never double-count!
                    _compute_hist_overlap(hist_col)

                    # Persist lightweight 18KB post-dedup summary so subsequent 1h/today/7d boots skip full scan!
                    h_min_day = hist_col.days[hist_col.day_i[0]]
                    h_max_day = hist_col.days[hist_col.day_i[-1]]
                    by_day_by_src = (
                        {sid: ent["by_day"] for sid, ent in self._hist_by_source_cache.items()}
                        if self._hist_by_source_cache
                        else {
                            (hist_col.sources[0] if hist_col.sources else "primary"): (self._hist_by_day or {})
                        }
                    )
                    bounds_by_src = (
                        {
                            sid: {"min_day": ent["min_day"], "max_day": ent["max_day"]}
                            for sid, ent in self._hist_by_source_cache.items()
                        }
                        if self._hist_by_source_cache
                        else {
                            (hist_col.sources[0] if hist_col.sources else "primary"): {
                                "min_day": h_min_day,
                                "max_day": h_max_day,
                            }
                        }
                    )
                    summary_payload = {
                        "by_day": self._hist_by_day or {},
                        "by_day_by_source": by_day_by_src,
                        "source_counts": dict(self._hist_source_counts),
                        "min_day": h_min_day,
                        "max_day": h_max_day,
                        "bounds_by_source": bounds_by_src,
                    }
                    self._save_hist_summary(summary_hash, summary_payload)
                    self._hist_summary_scope = summary_scope
                    hist_summary_data = self._hist_summary_data
                    if not zst_status.get("indexing"):
                        self._save_recon_hist(summary_hash, hist_col, persist_disk=True)

                    # If caller only asked for 1h/today/7d and history is large, release column arrays immediately!
                    if not need_hist and len(hist_col) > 50_000:
                        self._hist_col = None
                        self._hist_agg = None
                        self._hist_series_cache.clear()
                        self._hist_by_source_cache.clear()
                        self._hist_key = None
                        del hist_col
                    # Reclaim temporary shard/sort buffers immediately so RSS stays low with zero deferred GC pause
                    gc.collect()
                    _release_freed_os_memory()
                else:
                    self._hist_col = None
                    self._hist_agg = None
                    self._hist_by_day = None
                    self._hist_source_counts = {}
                    self._hist_summary_hash = ""
                    self._hist_summary_data = None
                    self._hist_summary_scope = ()
                    self._hist_overlap_cache.clear()

        # Two-pass SQLite span join strictly on recent/active turns per source (O(recent), never touches 100k+ history!)
        matched_spans: list[dict[str, Any] | None] = [None] * len(unique_recent)
        matched_sids: list[int | tuple[str, int] | None] = [None] * len(unique_recent)
        consumed_by_src: dict[str, set[int | tuple[str, int]]] = defaultdict(set)
        if use_sqlite and unique_recent:
            primary_sq_ok = sqlite_status.get("mode") != "missing"
            all_sq_stores: list[tuple[str, SqliteTimingStore]] = []
            if primary_sq_ok:
                all_sq_stores.append(("primary", self._sqlite_store))
            for esid, estore in self._extra_sqlite_stores.items():
                if estore is not None:
                    all_sq_stores.append((esid, estore))
            for idx, (src_id, raw) in enumerate(unique_recent):
                if raw.get("is_compaction"):
                    continue
                sq_store = self._sqlite_store if (src_id == "primary" and primary_sq_ok) else self._extra_sqlite_stores.get(src_id)
                sp = None
                sid = None
                matched_store_src = src_id
                if sq_store is not None:
                    cons = consumed_by_src[src_id]
                    sp, sid = sq_store.lookup_with_id(
                        item_ids=raw.get("item_ids") or [],
                        response_id=str(raw.get("response_id") or ""),
                        thread_id=str(raw.get("thread_id") or ""),
                        end_ms=_safe_int(raw.get("ts_ms"), 0),
                        consumed_spans=cons,
                        allow_ts_fallback=False,
                    )
                if sp is None and len(all_sq_stores) > 1:
                    # Cross-home exact fallback (item_id/response_id + matching thread_id only) for copied rollouts
                    for fb_sid, fb_store in all_sq_stores:
                        if fb_sid == src_id:
                            continue
                        fb_cons = consumed_by_src[fb_sid]
                        sp, sid = fb_store.lookup_with_id(
                            item_ids=raw.get("item_ids") or [],
                            response_id=str(raw.get("response_id") or ""),
                            thread_id=str(raw.get("thread_id") or ""),
                            end_ms=_safe_int(raw.get("ts_ms"), 0),
                            consumed_spans=fb_cons,
                            allow_ts_fallback=False,
                        )
                        if sp is not None:
                            matched_store_src = fb_sid
                            break
                if sp is not None:
                    matched_spans[idx] = sp
                    matched_sids[idx] = sid
                    if sid is not None:
                        consumed_by_src[matched_store_src].add(sid)
            for idx, (src_id, raw) in enumerate(unique_recent):
                if matched_spans[idx] is not None or raw.get("is_compaction"):
                    continue
                sq_store = self._sqlite_store if (src_id == "primary" and primary_sq_ok) else self._extra_sqlite_stores.get(src_id)
                if sq_store is None:
                    continue
                cons = consumed_by_src[src_id]
                sp, sid = sq_store.lookup_with_id(
                    item_ids=raw.get("item_ids") or [],
                    response_id=str(raw.get("response_id") or ""),
                    thread_id=str(raw.get("thread_id") or ""),
                    end_ms=_safe_int(raw.get("ts_ms"), 0),
                    consumed_spans=cons,
                    allow_ts_fallback=True,
                )
                if sp is not None:
                    matched_spans[idx] = sp
                    matched_sids[idx] = sid
                    if sid is not None:
                        cons.add(sid)

        # Incremental memoized enrichment for committed recent turns (holds strong refs to raw & sp so id() can never alias)
        prev_rc = self._recent_enrich_cache
        next_rc: dict[tuple[Any, ...], tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any]]] = {}
        recent_enriched: list[dict[str, Any]] = []
        for i, (src_id, raw) in enumerate(unique_recent):
            sp = matched_spans[i]
            sid_i = matched_sids[i]
            if sid_i is None or type(sid_i) is int:
                ekey = (id(raw), id(sp) if sp is not None else 0, src_id, tz_sig)
                hit = prev_rc.get(ekey)
                if hit is not None and hit[0] is raw and hit[1] is sp:
                    cached_e = hit[2]
                else:
                    cached_e = enrich_record(raw, sp, tz_sig=tz_sig, source_id=src_id)
                next_rc[ekey] = (raw, sp, cached_e)
                recent_enriched.append(cached_e)
            else:
                # Active in-flight span: always enrich fresh
                recent_enriched.append(enrich_record(raw, sp, tz_sig=tz_sig, source_id=src_id))
        self._recent_enrich_cache = next_rc
        recent_enriched.sort(key=_SORT_TS_STEP)
        recent_ts = [r["ts_ms"] for r in recent_enriched]

        hist_clean = (not excluded_hist) and (not excluded_src_counts)

        actual_col_loaded = bool(self._hist_col is not None or (need_hist and has_hist_candidates and self._hist_key == hist_key))
        final_memo_key = (*memo_key[:-1], actual_col_loaded)
        meta = {
            "files": total_files_count,
            "plain_files": len(fg_plain_items),
            "codex_home_exists": codex_home_exists,
            "sqlite": sqlite_status,
            "zst": zst_status,
            "sources_meta": sources_meta,
            "quotas_by_source": dict(quotas_by_source),
            "memo_key": final_memo_key,
            "hist_clean": hist_clean,
            "excluded_hist": excluded_hist,
            "excluded_day_deltas": excluded_day_deltas,
            "excluded_day_deltas_by_src": excluded_day_deltas_by_src,
            "excluded_src_counts": excluded_src_counts,
            "hist_summary": hist_summary_data,
            "hist_summary_hash": "" if (hist_tagged and hist_summary_is_stale) else self._hist_summary_hash,
            "has_hist_candidates": bool(hist_tagged),
            "recent_enriched": recent_enriched,
        }
        self._enriched_key = final_memo_key
        self._enriched_cache = (recent_enriched, recent_ts, merged_quotas, meta)
        self._report_cache.clear()
        self._heatmap_cache.clear()
        self._source_counts_key = None
        self._source_slice_key = None
        self._source_slice_cache.clear()
        return recent_enriched, recent_ts, latest_quota, meta

    def query_report(
        self,
        *,
        period: str = "default",
        start: str = "",
        end: str = "",
        model: str = "",
        q: str = "",
        source: str = "",
        limit: int = 250,
        offset: int = 0,
    ) -> dict[str, Any]:
        settings = load_ui_settings()

        now_local = datetime.now().astimezone()
        today_date = now_local.date()
        today_str = today_date.isoformat()

        parsed_start = parse_local_date(start)
        parsed_end = parse_local_date(end)
        eff_period = settings["default_period"] if period == "default" else period
        if parsed_start is not None or parsed_end is not None:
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
            cutoff_ms = _local_midnight_ms(today_date.year, today_date.month, today_date.day)
            start_date = today_str
            end_date = today_str
        elif eff_period == "7d":
            d0 = today_date - timedelta(days=6)
            cutoff_ms = _local_midnight_ms(d0.year, d0.month, d0.day)
            start_date = d0.isoformat()
            end_date = today_str
        elif eff_period == "30d":
            d0 = today_date - timedelta(days=29)
            cutoff_ms = _local_midnight_ms(d0.year, d0.month, d0.day)
            start_date = d0.isoformat()
            end_date = today_str
        elif eff_period == "custom":
            if parsed_start is None and parsed_end is None:
                parsed_start = (today_date.year, today_date.month, today_date.day)
                parsed_end = parsed_start
            elif parsed_start is None:
                parsed_start = parsed_end
            elif parsed_end is None:
                parsed_end = parsed_start
            assert parsed_start is not None and parsed_end is not None
            if parsed_end < parsed_start:
                parsed_start, parsed_end = parsed_end, parsed_start
            start_date = f"{parsed_start[0]:04d}-{parsed_start[1]:02d}-{parsed_start[2]:02d}"
            end_date = f"{parsed_end[0]:04d}-{parsed_end[1]:02d}-{parsed_end[2]:02d}"
            cutoff_ms = _local_midnight_ms(*parsed_start)
            end_next = datetime(parsed_end[0], parsed_end[1], parsed_end[2]).date() + timedelta(days=1)
            end_ms_excl = _local_midnight_ms(end_next.year, end_next.month, end_next.day)

        sq_cutoff_ms = (int(time.time() // 86400) * 86400 - (SQLITE_SPAN_RETENTION_SEC + 86400)) * 1000
        need_hist = (cutoff_ms is None) or (cutoff_ms < sq_cutoff_ms)
        recent_all, recent_ts_all, latest_quota, meta = self.load(settings, need_hist=need_hist, sq_cutoff_ms=sq_cutoff_ms)

        # Resolve optional source filter ("" or "all" = all enabled sources combined)
        sources_meta: list[dict[str, Any]] = meta.get("sources_meta") or []
        enabled_src_ids = {s["id"] for s in sources_meta if s.get("enabled")}
        raw_src = source.strip()
        source_filter = raw_src if (raw_src and raw_src != "all" and raw_src in enabled_src_ids) else ""

        hist_col = self._hist_col
        excluded_hist: set[int] = meta.get("excluded_hist") or set()
        excluded_day_deltas: dict[str, list[Any]] = meta.get("excluded_day_deltas") or {}
        excluded_day_deltas_by_src: dict[str, dict[str, list[Any]]] = meta.get("excluded_day_deltas_by_src") or {}
        excluded_src_counts: dict[str, int] = meta.get("excluded_src_counts") or {}
        hist_clean = bool(meta.get("hist_clean"))
        hist_summary: dict[str, Any] | None = meta.get("hist_summary")
        data_memo = meta.get("memo_key")

        # O(log N) binary-search window bounds on both hist_col and recent_all
        r_lo_all = bisect.bisect_left(recent_ts_all, cutoff_ms) if cutoff_ms is not None else 0
        r_hi_all = bisect.bisect_left(recent_ts_all, end_ms_excl) if end_ms_excl is not None else len(recent_all)
        recent_win_all = recent_all[r_lo_all:r_hi_all]

        if hist_col is not None and len(hist_col) > 0:
            h_lo_all = bisect.bisect_left(hist_col.ts_ms, cutoff_ms) if cutoff_ms is not None else 0
            h_hi_all = bisect.bisect_left(hist_col.ts_ms, end_ms_excl) if end_ms_excl is not None else len(hist_col)
        else:
            h_lo_all, h_hi_all = 0, 0

        is_full_slice = (
            cutoff_ms is None
            and end_ms_excl is None
        )

        # Compute per-source request counts (all-time & current window) in O(log N) without scanning 900K rows!
        if len(enabled_src_ids) <= 1:
            hist_cnt_all = (
                (len(hist_col) - len(excluded_hist))
                if hist_col is not None
                else max(0, sum(self._hist_source_counts.values()) - sum(excluded_src_counts.values()))
            )
            tot_all_cnt = hist_cnt_all + len(recent_all)
            if h_hi_all > h_lo_all and hist_col is not None:
                if not excluded_hist:
                    h_win_cnt = h_hi_all - h_lo_all
                else:
                    h_win_cnt = sum(1 for i in range(h_lo_all, h_hi_all) if i not in excluded_hist)
            else:
                h_win_cnt = 0
            src_all_counts = {"primary": tot_all_cnt}
            src_win_counts = {"primary": h_win_cnt + len(recent_win_all)}
        else:
            if self._source_counts_key != data_memo:
                c_all = dict(self._hist_source_counts)
                if excluded_src_counts:
                    for ex_sid, ex_n in excluded_src_counts.items():
                        c_all[ex_sid] = max(0, c_all.get(ex_sid, 0) - ex_n)
                elif excluded_hist and hist_col is not None:
                    for ex_i in excluded_hist:
                        ex_sid = hist_col.sources[hist_col.src_i[ex_i]]
                        c_all[ex_sid] = max(0, c_all.get(ex_sid, 0) - 1)
                for r in recent_all:
                    rsid = r.get("source_id", "primary")
                    c_all[rsid] = c_all.get(rsid, 0) + 1
                self._source_counts_all = c_all
                self._source_counts_key = data_memo
            src_all_counts = self._source_counts_all
            if is_full_slice:
                src_win_counts = src_all_counts
            else:
                c_win: dict[str, int] = {}
                if hist_col is not None and h_hi_all > h_lo_all:
                    if hist_clean and self._hist_by_source_cache:
                        for sid_k, s_ent in self._hist_by_source_cache.items():
                            s_ts = s_ent["ts"]
                            slo = bisect.bisect_left(s_ts, cutoff_ms) if cutoff_ms is not None else 0
                            shi = bisect.bisect_left(s_ts, end_ms_excl) if end_ms_excl is not None else len(s_ts)
                            if shi > slo:
                                c_win[sid_k] = c_win.get(sid_k, 0) + (shi - slo)
                    else:
                        src_a = hist_col.src_i
                        src_tbl = hist_col.sources
                        for i in range(h_lo_all, h_hi_all):
                            if excluded_hist and i in excluded_hist:
                                continue
                            sid_k = src_tbl[src_a[i]]
                            c_win[sid_k] = c_win.get(sid_k, 0) + 1
                for r in recent_win_all:
                    rsid = r.get("source_id", "primary")
                    c_win[rsid] = c_win.get(rsid, 0) + 1
                src_win_counts = c_win

        sources_out = [
            {
                **s,
                "requests": src_win_counts.get(s["id"], 0),
                "requests_all": src_all_counts.get(s["id"], 0),
            }
            for s in sources_meta
        ]
        source_label_by_id = {s["id"]: (s["label"] or "").lower() for s in sources_meta}

        def _combine_bounds(d1_min: str, d1_max: str, d2_min: str, d2_max: str) -> dict[str, str]:
            mins = [d for d in (d1_min, d2_min) if d]
            maxs = [d for d in (d1_max, d2_max) if d]
            return {"min_day": min(mins) if mins else "", "max_day": max(maxs) if maxs else ""}

        # Resolve active window (hist slice + recent slice + bounds) for combined or single source
        src_hist_entry: dict[str, Any] | None = None
        active_idx_arr: array | None = None
        if source_filter:
            if self._source_slice_key != data_memo:
                self._source_slice_cache.clear()
                self._source_slice_key = data_memo
            cached_src_rec = self._source_slice_cache.get(source_filter)
            if cached_src_rec is None:
                src_recent_all = [r for r in recent_all if r.get("source_id", "primary") == source_filter]
                src_recent_ts = [r["ts_ms"] for r in src_recent_all]
                self._source_slice_cache[source_filter] = (src_recent_all, src_recent_ts)
            else:
                src_recent_all, src_recent_ts = cached_src_rec
            r_lo = bisect.bisect_left(src_recent_ts, cutoff_ms) if cutoff_ms is not None else 0
            r_hi = bisect.bisect_left(src_recent_ts, end_ms_excl) if end_ms_excl is not None else len(src_recent_all)
            selected_recent = src_recent_all[r_lo:r_hi]

            if hist_col is not None and len(hist_col) > 0:
                src_hist_entry = self._hist_by_source_cache.get(source_filter)
                if src_hist_entry is None:
                    # Single-source repo or filtered source with 0 historical rows
                    src_i_code = hist_col._src_map.get(source_filter)
                    if src_i_code is not None and len(hist_col.sources) == 1:
                        src_hist_entry = {
                            "idx": None,
                            "ts": hist_col.ts_ms,
                            "agg": self._hist_agg,
                            "by_day": self._hist_by_day or {},
                            "series": self._hist_series_cache,
                            "min_day": hist_col.days[hist_col.day_i[0]],
                            "max_day": hist_col.days[hist_col.day_i[-1]],
                        }
                if src_hist_entry is not None:
                    active_idx_arr = src_hist_entry["idx"]
                    sh_ts = src_hist_entry["ts"]
                    h_lo = bisect.bisect_left(sh_ts, cutoff_ms) if cutoff_ms is not None else 0
                    h_hi = bisect.bisect_left(sh_ts, end_ms_excl) if end_ms_excl is not None else len(sh_ts)
                    h_min_d = src_hist_entry.get("min_day", "")
                    h_max_d = src_hist_entry.get("max_day", "")
                else:
                    h_lo, h_hi = 0, 0
                    h_min_d, h_max_d = "", ""
            else:
                h_lo, h_hi = 0, 0
                sb_sum = ((hist_summary or {}).get("bounds_by_source") or {}).get(source_filter) or {}
                h_min_d = str(sb_sum.get("min_day") or "")
                h_max_d = str(sb_sum.get("max_day") or "")

            bounds = _combine_bounds(
                h_min_d,
                h_max_d,
                src_recent_all[0]["day"] if src_recent_all else "",
                src_recent_all[-1]["day"] if src_recent_all else "",
            )
            rep_bounds_key = (h_lo, h_hi, r_lo, r_hi)
            active_recent_all = src_recent_all
        else:
            selected_recent = recent_win_all
            h_lo, h_hi = h_lo_all, h_hi_all
            if hist_col is not None and len(hist_col) > 0:
                h_min_d = hist_col.days[hist_col.day_i[0]]
                h_max_d = hist_col.days[hist_col.day_i[-1]]
            else:
                h_min_d = str((hist_summary or {}).get("min_day") or "")
                h_max_d = str((hist_summary or {}).get("max_day") or "")
            bounds = _combine_bounds(
                h_min_d,
                h_max_d,
                recent_all[0]["day"] if recent_all else "",
                recent_all[-1]["day"] if recent_all else "",
            )
            rep_bounds_key = (h_lo, h_hi, r_lo_all, r_hi_all)
            active_recent_all = recent_all

        if hist_col is not None and h_hi > h_lo:
            if not excluded_hist:
                n_hist_sel = h_hi - h_lo
            else:
                n_hist_sel = sum(
                    1
                    for p in range(h_lo, h_hi)
                    if (active_idx_arr[p] if active_idx_arr is not None else p) not in excluded_hist
                )
        else:
            n_hist_sel = 0
        n_sel = n_hist_sel + len(selected_recent)

        # Memoize (totals, models_out, series) across pagination/filter/poll on identical data slice
        rep_key = (data_memo, source_filter, eff_period, start_date, end_date, rep_bounds_key)
        cached_rep = self._report_cache.get(rep_key)

        if cached_rep is not None:
            totals, models_out, series = cached_rep
        else:
            if n_hist_sel == 0:
                # Pure recent window (1h / today / 7d / recent custom): zero historical touch!
                if len(selected_recent) > SERIES_BUCKET_THRESHOLD:
                    totals, models_out, series = _aggregate_and_bucket_series(selected_recent)
                else:
                    totals, models_out = _aggregate_records(selected_recent)
                    series = _build_series(selected_recent, [m["model"] for m in models_out])
            elif not source_filter and is_full_slice and hist_clean and self._hist_agg is not None and hist_col is not None:
                # Exact O(recent + log(hist)) merge for combined period="all"!
                recent_agg = _build_agg_state(selected_recent, sort_ttfts=True)
                totals, models_out = _merge_finalize_agg(self._hist_agg, recent_agg)
                model_order = [m["model"] for m in models_out]
                if n_sel > SERIES_BUCKET_THRESHOLD:
                    first_t = hist_col.ts_ms[0]
                    last_t = hist_col.ts_ms[-1]
                    if selected_recent:
                        if selected_recent[0]["ts_ms"] < first_t:
                            first_t = selected_recent[0]["ts_ms"]
                        if selected_recent[-1]["ts_ms"] > last_t:
                            last_t = selected_recent[-1]["ts_ms"]
                    span_ms = max(60_000.0, float(max(0, last_t - first_t)))
                    slot_ms = _choose_series_slot_ms(span_ms)
                    hist_ser_buckets = self._hist_series_cache.get(slot_ms)
                    if hist_ser_buckets is None:
                        hist_ser_buckets = {}
                        hist_col.fold_series_buckets_range(slot_ms, hist_ser_buckets)
                        if len(self._hist_series_cache) >= 4:
                            self._hist_series_cache.clear()
                        self._hist_series_cache[slot_ms] = hist_ser_buckets
                    merged_buckets = {k: v[:] for k, v in hist_ser_buckets.items()}
                    _fold_series_buckets(selected_recent, slot_ms, merged_buckets)
                    series = _emit_bucketed_series(merged_buckets, model_order, n_sel)
                else:
                    _, _, series = hist_col.aggregate_and_series_window(h_lo, h_hi, selected_recent)
            elif (
                source_filter
                and is_full_slice
                and hist_clean
                and src_hist_entry is not None
                and src_hist_entry.get("agg") is not None
                and hist_col is not None
            ):
                # Exact O(recent_for_src + log(hist_for_src)) merge for single-source period="all"!
                recent_agg = _build_agg_state(selected_recent, sort_ttfts=True)
                totals, models_out = _merge_finalize_agg(src_hist_entry["agg"], recent_agg)
                model_order = [m["model"] for m in models_out]
                if n_sel > SERIES_BUCKET_THRESHOLD:
                    sh_ts = src_hist_entry["ts"]
                    first_t = sh_ts[0]
                    last_t = sh_ts[-1]
                    if selected_recent:
                        if selected_recent[0]["ts_ms"] < first_t:
                            first_t = selected_recent[0]["ts_ms"]
                        if selected_recent[-1]["ts_ms"] > last_t:
                            last_t = selected_recent[-1]["ts_ms"]
                    span_ms = max(60_000.0, float(max(0, last_t - first_t)))
                    slot_ms = _choose_series_slot_ms(span_ms)
                    s_ser_cache: dict[int, dict[tuple[int, str], list[Any]]] = src_hist_entry["series"]
                    hist_ser_buckets = s_ser_cache.get(slot_ms)
                    if hist_ser_buckets is None:
                        hist_ser_buckets = {}
                        hist_col.fold_series_buckets_range(slot_ms, hist_ser_buckets, idx_arr=active_idx_arr)
                        if len(s_ser_cache) >= 4:
                            s_ser_cache.clear()
                        s_ser_cache[slot_ms] = hist_ser_buckets
                    merged_buckets = {k: v[:] for k, v in hist_ser_buckets.items()}
                    _fold_series_buckets(selected_recent, slot_ms, merged_buckets)
                    series = _emit_bucketed_series(merged_buckets, model_order, n_sel)
                else:
                    _, _, series = hist_col.aggregate_and_series_window(h_lo, h_hi, selected_recent, idx_arr=active_idx_arr)
            else:
                assert hist_col is not None
                totals, models_out, series = hist_col.aggregate_and_series_window(
                    h_lo,
                    h_hi,
                    selected_recent,
                    idx_arr=active_idx_arr,
                    excluded=excluded_hist if not hist_clean else None,
                )
            if len(self._report_cache) >= 12:
                self._report_cache.clear()
            self._report_cache[rep_key] = (totals, models_out, series)

        # Build 32-week heatmap from pre-aggregated hist_by_day (or hist_summary) + active_recent_all!
        hm_key = (data_memo, today_str, source_filter)
        heatmap = self._heatmap_cache.get(hm_key)
        if heatmap is None:
            if not source_filter:
                h_bd = self._hist_by_day if self._hist_by_day is not None else ((hist_summary or {}).get("by_day") or {})
            elif src_hist_entry is not None and src_hist_entry.get("by_day") is not None:
                h_bd = src_hist_entry["by_day"]
            else:
                h_bd = ((hist_summary or {}).get("by_day_by_source") or {}).get(source_filter) or {}

            active_day_deltas = (
                excluded_day_deltas_by_src.get(source_filter)
                if source_filter
                else excluded_day_deltas
            )
            if not hist_clean and active_day_deltas:
                # Subtract the rare overlapping historical rows using precomputed day deltas (works even when hist_col was released!)
                adj_bd = {d: [v[0], v[1], v[2]] for d, v in h_bd.items()}
                for d_ex, d_sub in active_day_deltas.items():
                    cell = adj_bd.get(d_ex)
                    if cell is not None:
                        cell[0] = max(0, cell[0] - d_sub[0])
                        cell[1] = max(0, cell[1] - d_sub[1])
                        cell[2] = max(0.0, cell[2] - d_sub[2])
                h_bd = adj_bd
            elif not hist_clean and excluded_hist and hist_col is not None:
                adj_bd = {d: [v[0], v[1], v[2]] for d, v in h_bd.items()}
                src_i_filter = hist_col._src_map.get(source_filter) if source_filter else None
                for ex_i in excluded_hist:
                    if src_i_filter is not None and hist_col.src_i[ex_i] != src_i_filter:
                        continue
                    d_ex = hist_col.days[hist_col.day_i[ex_i]]
                    cell = adj_bd.get(d_ex)
                    if cell is not None:
                        cell[0] = max(0, cell[0] - 1)
                        cell[1] = max(0, cell[1] - (hist_col.inp[ex_i] + hist_col.cw[ex_i] + hist_col.out[ex_i]))
                        c_ex = hist_col.cost[ex_i]
                        if not math.isnan(c_ex):
                            cell[2] = max(0.0, cell[2] - c_ex)
                h_bd = adj_bd
            heatmap = _build_heatmap_merged(h_bd, active_recent_all, now_local)
            if len(self._heatmap_cache) >= 8:
                self._heatmap_cache.clear()
            self._heatmap_cache[hm_key] = heatmap

        # Filter & paginate requests table (newest first) directly over columnar arrays + recent_slice!
        safe_limit = max(1, min(2000, _safe_int(limit, 250)))
        safe_offset = max(0, _safe_int(offset, 0))
        m_filter = model.strip().lower()
        q_filter = q.strip().lower()
        tz_cur = _current_tz_sig()

        if hist_col is not None and n_hist_sel > 0:
            matched_cnt, page_slice = hist_col.paginate_window(
                h_lo,
                h_hi,
                selected_recent,
                idx_arr=active_idx_arr,
                excluded=excluded_hist if not hist_clean else None,
                m_filter=m_filter,
                q_filter=q_filter,
                source_label_by_id=source_label_by_id,
                safe_offset=safe_offset,
                safe_limit=safe_limit,
                models_out=models_out,
                tz_sig=tz_cur,
            )
        elif m_filter and not q_filter:
            matched_cnt = 0
            for mo in models_out:
                if mo["model"].lower() == m_filter:
                    matched_cnt += mo["requests"]
            page_slice = []
            if matched_cnt > safe_offset:
                seen_m = 0
                for r in reversed(selected_recent):
                    if r["model"].lower() != m_filter:
                        continue
                    if seen_m >= safe_offset:
                        page_slice.append(r)
                        if len(page_slice) >= safe_limit:
                            break
                    seen_m += 1
        elif q_filter:
            matched_cnt = 0
            page_slice = []
            slice_end = safe_offset + safe_limit
            multi_token = " " in q_filter
            matched_sources = {sid for sid, slbl in source_label_by_id.items() if slbl and q_filter in slbl}
            matched_models = {mo["model"] for mo in models_out if q_filter in mo["model"].lower()}
            for r in reversed(selected_recent):
                rm = r["model"]
                if m_filter and rm.lower() != m_filter:
                    continue
                rsid = r.get("source_id", "primary")
                is_match = (rm in matched_models) or (rsid in matched_sources)
                if not is_match:
                    if not multi_token:
                        is_match = (
                            q_filter in r["raw_model"].lower()
                            or q_filter in r["effort"].lower()
                            or q_filter in r["service_tier"].lower()
                            or q_filter in r["timing_source"].lower()
                            or q_filter in r["first_item_type"].lower()
                            or q_filter in r["call_kind"].lower()
                            or q_filter in r["session_id"].lower()
                        )
                    else:
                        rs_lbl = source_label_by_id.get(rsid, "")
                        is_match = (
                            q_filter
                            in f"{rm} {r['raw_model']} {r['effort']} {r['service_tier']} {r['timing_source']} {r['first_item_type']} {r['call_kind']} {rs_lbl}".lower()
                            or q_filter in r["session_id"].lower()
                        )
                if not is_match:
                    continue
                if safe_offset <= matched_cnt < slice_end:
                    page_slice.append(r)
                matched_cnt += 1
        else:
            matched_cnt = len(selected_recent)
            if safe_offset >= matched_cnt:
                page_slice = []
            else:
                hi_r = matched_cnt - safe_offset
                lo_r = max(0, hi_r - safe_limit)
                page_slice = selected_recent[lo_r:hi_r][::-1]

        if page_slice:
            page_slice = [_materialize_display_record(r, tz_cur) for r in page_slice]

        eff_quota_raw = latest_quota
        if source_filter:
            sq_for_src = (meta.get("quotas_by_source") or {}).get(source_filter) or {}
            eff_quota_raw = sq_for_src.get("codex")
            if eff_quota_raw is None and sq_for_src:
                eff_quota_raw = max(sq_for_src.values(), key=lambda x: _safe_int(x.get("ts_ms"), 0))
        quota_out = None
        if settings.get("show_quota", True) and eff_quota_raw:
            quota_out = _format_quota(eff_quota_raw, now_sec=now_local.timestamp())

        files_out = (
            next((s["files"] for s in sources_out if s["id"] == source_filter), meta["files"])
            if source_filter
            else meta["files"]
        )

        return {
            "generated_at": now_local.isoformat(timespec="seconds"),
            "period": eff_period,
            "start_date": start_date,
            "end_date": end_date,
            "files": files_out,
            "codex_home_exists": meta["codex_home_exists"],
            "source_filter": source_filter,
            "sources": sources_out,
            "sqlite": meta["sqlite"],
            "zst": meta["zst"],
            "data_bounds": bounds,
            "settings": settings,
            "quota": quota_out,
            "totals": totals,
            "models": models_out,
            "series": series,
            "heatmap": heatmap,
            "requests_total": n_sel,
            "requests_matched": matched_cnt,
            "requests_offset": safe_offset,
            "requests_limit": safe_limit,
            "requests_filter": {"model": model.strip(), "q": q.strip(), "source": source_filter},
            "requests": page_slice,
        }

    def query_reconcile(
        self,
        *,
        period: str = "default",
        start: str = "",
        end: str = "",
        source: str = "",
    ) -> dict[str, Any]:
        """Build read-only historical quota & credits reconciliation strictly on demand."""
        settings = load_ui_settings()
        now_local = datetime.now().astimezone()
        today_date = now_local.date()
        today_str = today_date.isoformat()

        parsed_start = parse_local_date(start)
        parsed_end = parse_local_date(end)
        eff_period = settings["default_period"] if period == "default" else period
        if parsed_start is not None or parsed_end is not None:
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
            cutoff_ms = _local_midnight_ms(today_date.year, today_date.month, today_date.day)
            start_date = today_str
            end_date = today_str
        elif eff_period == "7d":
            d0 = today_date - timedelta(days=6)
            cutoff_ms = _local_midnight_ms(d0.year, d0.month, d0.day)
            start_date = d0.isoformat()
            end_date = today_str
        elif eff_period == "30d":
            d0 = today_date - timedelta(days=29)
            cutoff_ms = _local_midnight_ms(d0.year, d0.month, d0.day)
            start_date = d0.isoformat()
            end_date = today_str
        elif eff_period == "custom":
            if parsed_start is None and parsed_end is None:
                parsed_start = (today_date.year, today_date.month, today_date.day)
                parsed_end = parsed_start
            elif parsed_start is None:
                parsed_start = parsed_end
            elif parsed_end is None:
                parsed_end = parsed_start
            assert parsed_start is not None and parsed_end is not None
            if parsed_end < parsed_start:
                parsed_start, parsed_end = parsed_end, parsed_start
            start_date = f"{parsed_start[0]:04d}-{parsed_start[1]:02d}-{parsed_start[2]:02d}"
            end_date = f"{parsed_end[0]:04d}-{parsed_end[1]:02d}-{parsed_end[2]:02d}"
            cutoff_ms = _local_midnight_ms(*parsed_start)
            end_next = datetime(parsed_end[0], parsed_end[1], parsed_end[2]).date() + timedelta(days=1)
            end_ms_excl = _local_midnight_ms(end_next.year, end_next.month, end_next.day)

        codex_home = _codex_home()
        all_sources = _configured_codex_sources(settings)
        enabled_sources = [s for s in all_sources if s["enabled"]]
        enabled_src_ids = {s["id"] for s in enabled_sources}
        mounted_src_ids = {s["id"] for s in enabled_sources if s["path"].is_dir()}
        raw_src_arg = (source or "").strip()
        source_filter = raw_src_arg if (raw_src_arg and raw_src_arg != "all" and raw_src_arg in enabled_src_ids) else ""
        scan_sources = [s for s in enabled_sources if s["id"] == source_filter] if source_filter else enabled_sources
        include_zst = bool(settings.get("include_zst", True))
        include_archived = bool(settings.get("include_archived", False))

        cold_cutoff_sec = int(time.time() // 86400) * 86400 - COLD_JSONL_AGE_SEC
        cand_files: list[tuple[str, Path, str, str, bool, float]] = []
        seen_keys: set[str] = set()
        for src in scan_sources:
            if not src["path"].is_dir():
                continue
            for rel_key, fp, sig, sid, mt in self._scan_source_plain_jsonl(src, include_archived, cold_cutoff_sec):
                if rel_key not in seen_keys:
                    seen_keys.add(rel_key)
                    cand_files.append((rel_key, fp, sig, sid, False, mt))
        if include_zst:
            zst_disc, _ = self._zst_cache._discover_zst(
                codex_home,
                include_archived,
                sources=tuple((s["id"], s["path"], s["resolved"]) for s in scan_sources),
                include_zst=True,
                cold_cutoff_sec=None,
            )
            for rel_key, fp, sig, sid, is_z in zst_disc:
                if not is_z or rel_key in seen_keys:
                    continue
                seen_keys.add(rel_key)
                try:
                    mt = float(int(sig.split(":", 1)[1])) / 1e9
                except (ValueError, IndexError):
                    mt = 0.0
                cand_files.append((rel_key, fp, sig, sid, True, mt))

        quota_events, q_status, q_gen = self._quota_cache.collect_events(
            codex_home,
            cand_files,
            cutoff_ms=cutoff_ms,
            end_ms_excl=end_ms_excl,
            sync_budget_sec=QUOTA_TIMELINE_SYNC_BUDGET_SEC,
            prune_scope=None if source_filter else (mounted_src_ids, include_archived, include_zst),
        )

        # Dynamically extend usage lookback beyond 8d when a clipped period contains an active 30d window
        # or a pre-cutoff credit baseline older than cutoff_ms - 8d.
        recon_usage_cutoff_ms = (cutoff_ms - 8 * 86400_000) if cutoff_ms is not None else None
        if cutoff_ms is not None and recon_usage_cutoff_ms is not None and quota_events:
            has_30d_win = False
            latest_pre_cred_ts = 0
            for qev in quota_events:
                q_ts = qev[0]
                if end_ms_excl is not None and q_ts >= end_ms_excl:
                    continue
                if qev[4] >= 40000 or qev[7] >= 40000:
                    has_30d_win = True
                if qev[9] is not None and q_ts < cutoff_ms and q_ts > latest_pre_cred_ts:
                    latest_pre_cred_ts = q_ts
            if has_30d_win:
                recon_usage_cutoff_ms = min(recon_usage_cutoff_ms, cutoff_ms - 35 * 86400_000)
            if latest_pre_cred_ts > 0 and latest_pre_cred_ts < recon_usage_cutoff_ms:
                recon_usage_cutoff_ms = max(latest_pre_cred_ts, cutoff_ms - 90 * 86400_000)

        sq_cutoff_ms = (int(time.time() // 86400) * 86400 - (SQLITE_SPAN_RETENTION_SEC + 86400)) * 1000
        need_hist = (recon_usage_cutoff_ms is None) or (recon_usage_cutoff_ms < sq_cutoff_ms)
        # Always start with lazy load(need_hist=False) so cached ReconHistStore binary arrays (~65ms) skip
        # loading 30+ JSON shards and building full HistColumnStore indices (~9.4s / 400MB RAM)!
        had_hist_col_before = self._hist_col is not None
        recent_all, recent_ts_all, _latest_quota, meta = self.load(
            settings, need_hist=False, sq_cutoff_ms=sq_cutoff_ms
        )

        recon_hist: ReconHistStore | None = None
        has_hist_cands = bool(meta.get("has_hist_candidates"))
        hist_summary_hash = str(meta.get("hist_summary_hash") or "")
        hist_clean = bool(meta.get("hist_clean", True))
        # Key ReconHistStore RAM cache ONLY on history hash + old-tail overlap records (near sq_cutoff_ms),
        # NOT on _cache_gen / SQLite state, so active chat messages today never trigger a 9.4s full rebuild!
        ov_hi = bisect.bisect_left(recent_ts_all, sq_cutoff_ms + 86400_000)
        old_tail_sig = (
            ov_hi,
            hash(tuple(
                (r["ts_ms"], r.get("response_id", ""), r["model"], r["input_total"], r["output"])
                for r in recent_all[:ov_hi]
            )),
        )
        recon_mem_key = (
            hist_summary_hash,
            hist_clean,
            old_tail_sig,
            sq_cutoff_ms,
            bool(settings.get("include_zst", True)),
            bool(settings.get("include_archived", False)),
        )

        if need_hist and has_hist_cands:
            if self._recon_hist_mem_key == recon_mem_key and self._recon_hist_mem_store is not None and hist_summary_hash:
                recon_hist = self._recon_hist_mem_store
            elif self._hist_col is not None and len(self._hist_col) > 0:
                excluded_hist_pre: set[int] = meta.get("excluded_hist") or set()
                if not excluded_hist_pre and hist_summary_hash:
                    recon_hist = self._try_load_recon_hist(hist_summary_hash)
                    if recon_hist is None:
                        recon_hist = self._save_recon_hist(
                            hist_summary_hash,
                            self._hist_col,
                            persist_disk=not bool((meta.get("zst") or {}).get("indexing")),
                        )
                else:
                    recon_hist = ReconHistStore.from_hist_col(self._hist_col, excluded_hist=excluded_hist_pre)
            elif hist_clean and hist_summary_hash:
                recon_hist = self._try_load_recon_hist(hist_summary_hash)

            if recon_hist is None:
                # First-time binary cache build (or mid-indexing / cross-boundary overlap): materialize once, save binary/RAM cache,
                # and release full HistColumnStore immediately if it wasn't loaded before this reconcile call!
                recent_all, recent_ts_all, _latest_quota, meta = self.load(
                    settings, need_hist=True, sq_cutoff_ms=sq_cutoff_ms
                )
                hist_summary_hash = str(meta.get("hist_summary_hash") or "")
                hist_clean = bool(meta.get("hist_clean", True))
                ov_hi2 = bisect.bisect_left(recent_ts_all, sq_cutoff_ms + 86400_000)
                old_tail_sig2 = (
                    ov_hi2,
                    hash(tuple(
                        (r["ts_ms"], r.get("response_id", ""), r["model"], r["input_total"], r["output"])
                        for r in recent_all[:ov_hi2]
                    )),
                )
                recon_mem_key = (
                    hist_summary_hash,
                    hist_clean,
                    old_tail_sig2,
                    sq_cutoff_ms,
                    bool(settings.get("include_zst", True)),
                    bool(settings.get("include_archived", False)),
                )
                excluded_hist_full: set[int] = meta.get("excluded_hist") or set()
                if self._hist_col is not None and len(self._hist_col) > 0:
                    if not excluded_hist_full and hist_summary_hash:
                        recon_hist = self._try_load_recon_hist(hist_summary_hash)
                        if recon_hist is None:
                            recon_hist = self._save_recon_hist(
                                hist_summary_hash,
                                self._hist_col,
                                persist_disk=not bool((meta.get("zst") or {}).get("indexing")),
                            )
                    else:
                        recon_hist = ReconHistStore.from_hist_col(self._hist_col, excluded_hist=excluded_hist_full)
                    if not had_hist_col_before and len(self._hist_col) > 50_000:
                        self._hist_col = None
                        self._hist_agg = None
                        self._hist_series_cache.clear()
                        self._hist_by_source_cache.clear()
                        self._hist_key = None
                        self._enriched_key = None
                        self._enriched_cache = None
                        gc.collect()
                        _release_freed_os_memory()
            if recon_hist is not None and hist_summary_hash:
                self._recon_hist_mem_key = recon_mem_key
                self._recon_hist_mem_store = recon_hist

        sources_meta: list[dict[str, Any]] = meta.get("sources_meta") or []
        source_labels = {s["id"]: (s.get("label") or s["id"]) for s in sources_meta}

        data_memo = meta.get("memo_key")
        stable_data_memo = data_memo[:-1] if isinstance(data_memo, tuple) else data_memo
        rolling_bucket = (cutoff_ms // 30_000) if (eff_period == "1h" and cutoff_ms is not None) else 0
        recon_cache_key = (
            eff_period,
            start_date,
            end_date,
            source_filter,
            rolling_bucket,
            stable_data_memo,
            hist_summary_hash if recon_hist is not None else "",
            q_gen,
            bool(q_status.get("indexing")),
            int(q_status.get("indexed_files") or 0),
        )
        cached_recon = self._reconcile_cache.get(recon_cache_key)
        if cached_recon is not None:
            return cached_recon

        records_compact: list[tuple[int, float | None, int, int, str, str, bool]] = []
        r_lo = bisect.bisect_left(recent_ts_all, recon_usage_cutoff_ms) if recon_usage_cutoff_ms is not None else 0
        r_hi = bisect.bisect_left(recent_ts_all, end_ms_excl) if end_ms_excl is not None else len(recent_all)
        rc_append = records_compact.append
        for idx in range(r_lo, r_hi):
            r = recent_all[idx]
            r_sid = r.get("source_id", "primary")
            if source_filter and r_sid != source_filter:
                continue
            rc_append((
                r["ts_ms"],
                r["cost"],
                r["tokens"],
                r["output"],
                r["model"],
                r_sid,
                r.get("service_tier", "") in ("priority", "fast", "ultrafast"),
            ))

        recon_body = build_codex_reconciliation(
            quota_events=quota_events,
            records_compact=records_compact,
            source_labels=source_labels,
            cutoff_ms=cutoff_ms,
            end_ms_excl=end_ms_excl,
            now_ms=int(now_local.timestamp() * 1000),
            hist_store=recon_hist,
            source_filter=source_filter,
        )

        enabled_src_out = [
            {
                "id": s["id"],
                "label": s.get("label") or s["id"],
                "is_primary": bool(s.get("is_primary")),
                "files": int(s.get("files") or 0),
                "exists": bool(s.get("exists", True)),
            }
            for s in sources_meta
            if s.get("enabled", True)
        ]

        result = {
            "generated_at": now_local.isoformat(timespec="seconds"),
            "period": eff_period,
            "start_date": start_date,
            "end_date": end_date,
            "source_filter": source_filter,
            "sources": enabled_src_out,
            "timeline_status": q_status,
            **recon_body,
        }
        if len(self._reconcile_cache) >= 8:
            self._reconcile_cache.clear()
        self._reconcile_cache[recon_cache_key] = result
        return result


def _percentile(sorted_vals: list[int] | list[float], p: float) -> float:
    n = len(sorted_vals)
    if not n:
        return 0.0
    if n == 1:
        return float(sorted_vals[0])
    k = (n - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(sorted_vals[int(k)])
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def _kth_two_sorted(a: list[int], b: list[int], k: int) -> int:
    """Exact k-th smallest element across two sorted lists in O(log(min(|a|, |b|))) with zero allocation."""
    if len(a) > len(b):
        a, b = b, a
    m, n = len(a), len(b)
    if m == 0:
        return b[k]
    target = k + 1
    lo = target - n if target > n else 0
    hi = m if m < target else target
    neg_inf = float("-inf")
    pos_inf = float("inf")
    while lo <= hi:
        i = (lo + hi) >> 1
        j = target - i
        a_left = a[i - 1] if i > 0 else neg_inf
        a_right = a[i] if i < m else pos_inf
        b_left = b[j - 1] if j > 0 else neg_inf
        b_right = b[j] if j < n else pos_inf
        if a_left <= b_right and b_left <= a_right:
            return int(a_left if a_left >= b_left else b_left)
        if a_left > b_right:
            hi = i - 1
        else:
            lo = i + 1
    return a[0] if a else b[0]


def _percentile_two_sorted(a: list[int], b: list[int], p: float) -> float:
    """Bit-for-bit exact percentile over sorted(a + b) in O(log N) without copying or sorting."""
    n = len(a) + len(b)
    if not n:
        return 0.0
    if not a:
        return _percentile(b, p)
    if not b:
        return _percentile(a, p)
    if n == 1:
        return float(a[0] if a else b[0])
    k = (n - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    vf = _kth_two_sorted(a, b, f)
    if f == c:
        return float(vf)
    vc = _kth_two_sorted(a, b, c)
    return vf * (c - k) + vc * (k - f)


class _AggBucket:
    __slots__ = (
        "requests", "tokens", "input_total", "input_uncached", "cache_read", "cache_write",
        "output", "reasoning_tokens", "answer_tokens", "cost", "cost_known", "cost_unknown",
        "ttft_vals", "ttft_sum", "tt_ans_sum", "tt_ans_cnt", "think_sum", "think_cnt",
        "dur_sum", "dur_cnt", "decode_tok", "decode_ms", "decode_count",
        "decode_tok_fast", "decode_ms_fast", "decode_count_fast",
        "decode_tok_std", "decode_ms_std", "decode_count_std",
        "sqlite_ttft_count", "rollout_ttft_count", "sessions", "days",
    )

    def __init__(self, *, compact_ttft: bool = False) -> None:
        self.requests = 0
        self.tokens = 0
        self.input_total = 0
        self.input_uncached = 0
        self.cache_read = 0
        self.cache_write = 0
        self.output = 0
        self.reasoning_tokens = 0
        self.answer_tokens = 0
        self.cost = 0.0
        self.cost_known = 0
        self.cost_unknown = 0
        self.ttft_vals: Any = array("I") if compact_ttft else []
        self.ttft_sum = 0
        self.tt_ans_sum = 0
        self.tt_ans_cnt = 0
        self.think_sum = 0
        self.think_cnt = 0
        self.dur_sum = 0
        self.dur_cnt = 0
        self.decode_tok = 0
        self.decode_ms = 0
        self.decode_count = 0
        self.decode_tok_fast = 0
        self.decode_ms_fast = 0
        self.decode_count_fast = 0
        self.decode_tok_std = 0
        self.decode_ms_std = 0
        self.decode_count_std = 0
        self.sqlite_ttft_count = 0
        self.rollout_ttft_count = 0
        self.sessions: set[str] = set()
        self.days: set[str] = set()


def _merge_agg_bucket_into(dst: _AggBucket, src: _AggBucket) -> None:
    dst.requests += src.requests
    dst.tokens += src.tokens
    dst.input_total += src.input_total
    dst.input_uncached += src.input_uncached
    dst.cache_read += src.cache_read
    dst.cache_write += src.cache_write
    dst.output += src.output
    dst.reasoning_tokens += src.reasoning_tokens
    dst.answer_tokens += src.answer_tokens
    dst.cost += src.cost
    dst.cost_known += src.cost_known
    dst.cost_unknown += src.cost_unknown
    if src.ttft_vals:
        dst.ttft_vals.extend(src.ttft_vals)
        dst.ttft_sum += src.ttft_sum
    dst.tt_ans_sum += src.tt_ans_sum
    dst.tt_ans_cnt += src.tt_ans_cnt
    dst.think_sum += src.think_sum
    dst.think_cnt += src.think_cnt
    dst.dur_sum += src.dur_sum
    dst.dur_cnt += src.dur_cnt
    dst.decode_tok += src.decode_tok
    dst.decode_ms += src.decode_ms
    dst.decode_count += src.decode_count
    dst.decode_tok_fast += src.decode_tok_fast
    dst.decode_ms_fast += src.decode_ms_fast
    dst.decode_count_fast += src.decode_count_fast
    dst.decode_tok_std += src.decode_tok_std
    dst.decode_ms_std += src.decode_ms_std
    dst.decode_count_std += src.decode_count_std
    dst.sqlite_ttft_count += src.sqlite_ttft_count
    dst.rollout_ttft_count += src.rollout_ttft_count
    dst.sessions.update(src.sessions)
    dst.days.update(src.days)


def _build_hist_indices_fused(
    hist_list: list[dict[str, Any]],
    warm_slot: int,
    now_ms_est: int,
    *,
    build_by_source: bool = False,
    src_span_hints: dict[str, tuple[int, int]] | None = None,
) -> tuple[
    list[int],
    tuple[dict[str, _AggBucket], list[int], int] | None,
    dict[str, list[Any]] | None,
    dict[tuple[int, str], list[Any]],
    dict[str, int],
    dict[str, dict[str, Any]],
]:
    """Single-pass fused builder for historical ts_list, agg, day_counts, warm series, and per-source indices.

    When build_by_source is True, updates ONLY per-source buckets inside the hot loop (zero double-updates!)
    and rolls up the ~2 sources' model/day buckets into the combined index in <1ms afterward.
    """
    ts_list: list[int] = []
    ts_append = ts_list.append
    warm_buckets: dict[tuple[int, str], list[Any]] = {}
    wb_get = warm_buckets.get
    do_warm = warm_slot > 0

    if not build_by_source:
        by_model: dict[str, _AggBucket] = {}
        by_day: dict[str, list[Any]] = {}
        last_m: str | None = None
        b: _AggBucket | None = None
        last_sess: str | None = None
        last_day_m = ""
        last_d = ""
        d_cell: list[Any] | None = None

        for r in hist_list:
            ts = r["ts_ms"]
            ts_append(ts)
            m = r["model"]
            if m != last_m:
                b = by_model.get(m)
                if b is None:
                    b = _AggBucket()
                    by_model[m] = b
                last_m = m
                last_sess = None
                last_day_m = ""
            assert b is not None
            tok = r["tokens"]
            inp = r["input_total"]
            cr = r["cache_read"]
            out_t = r["output"]
            c = r["cost"]
            tf = r["ttft_ms"]
            ta = r["tt_answer_ms"]
            th = r["thinking_ms"]
            dur = r["duration_ms"]
            is_ab = bool(r.get("is_aborted"))
            is_dec = (not is_ab) and (r["speed_kind"] == "decode")
            dms = r["decode_ms"] if is_dec else 0
            day = r["day"]

            b.requests += 1
            b.tokens += tok
            b.input_total += inp
            b.input_uncached += r["input_uncached"]
            b.cache_read += cr
            b.cache_write += r["cache_write"]
            b.output += out_t
            b.reasoning_tokens += r["reasoning_tokens"]
            b.answer_tokens += r["answer_tokens"]
            if c is not None:
                b.cost += c
                b.cost_known += 1
            else:
                b.cost_unknown += 1
            if not is_ab:
                if tf > 0:
                    b.ttft_vals.append(tf)
                    b.ttft_sum += tf
                    tsrc = r["timing_source"]
                    if tsrc == "sqlite_log":
                        b.sqlite_ttft_count += 1
                    elif tsrc == "rollout":
                        b.rollout_ttft_count += 1
                if ta > 0:
                    b.tt_ans_sum += ta
                    b.tt_ans_cnt += 1
                if th > 0:
                    b.think_sum += th
                    b.think_cnt += 1
                if dur > 0:
                    b.dur_sum += dur
                    b.dur_cnt += 1
            if is_dec and dms > 0:
                b.decode_tok += out_t
                b.decode_ms += dms
                b.decode_count += 1
                if _is_fast_tier(r.get("service_tier", "")):
                    b.decode_tok_fast += out_t
                    b.decode_ms_fast += dms
                    b.decode_count_fast += 1
                else:
                    b.decode_tok_std += out_t
                    b.decode_ms_std += dms
                    b.decode_count_std += 1
            sid = r["session_id"]
            if sid != last_sess:
                b.sessions.add(sid)
                last_sess = sid
            if day != last_day_m:
                b.days.add(day)
                last_day_m = day

            if day != last_d:
                d_cell = by_day.get(day)
                if d_cell is None:
                    d_cell = [0, 0, 0.0]
                    by_day[day] = d_cell
                last_d = day
            assert d_cell is not None
            d_cell[0] += 1
            d_cell[1] += tok
            if c is not None:
                d_cell[2] += c

            if do_warm:
                bkey = (ts // warm_slot, m)
                s = wb_get(bkey)
                if s is None:
                    s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                    warm_buckets[bkey] = s
                elif ts > s[0]:
                    s[0] = ts
                s[1] += 1
                s[2] += tok
                if c is not None:
                    s[3] += c
                    s[4] += 1
                if not is_ab:
                    if tf > 0:
                        s[5] += tf
                        s[6] += 1
                    if ta > 0:
                        s[7] += ta
                        s[8] += 1
                    if th > 0:
                        s[9] += th
                        s[10] += 1
                    if dur > 0:
                        s[11] += dur
                        s[12] += 1
                if is_dec and dms > 0:
                    s[13] += out_t
                    s[14] += dms
                s[15] += cr
                s[16] += inp

        tot_ttfts: list[int] = []
        tot_ttft_sum = 0
        for mb in by_model.values():
            if mb.ttft_vals:
                tot_ttfts.extend(mb.ttft_vals)
                tot_ttft_sum += mb.ttft_sum
                mb.ttft_vals.sort()
        if tot_ttfts:
            tot_ttfts.sort()
        return (
            ts_list,
            (by_model, tot_ttfts, tot_ttft_sum),
            by_day,
            warm_buckets,
            {"primary": len(hist_list)},
            {},
        )

    # Multi-source fused single pass: update ONLY per-source accumulators in the hot loop, then roll up!
    src_slots: dict[str, int] = {}
    if src_span_hints:
        for h_sid, (mn_t, mx_t) in src_span_hints.items():
            sp_ms = max(60_000.0, float(max(0, mx_t - mn_t)))
            src_slots[h_sid] = _choose_series_slot_ms(sp_ms)

    # Per-source state tuple: [recs, ts_arr, by_model, by_day, ser_buckets, s_slot, last_m, cur_b, last_sess, last_day_m, last_d, cur_dc]
    src_states: dict[str, list[Any]] = {}
    ss_get = src_states.get
    last_src = ""
    st: list[Any] | None = None

    for r in hist_list:
        ts = r["ts_ms"]
        ts_append(ts)
        rsid = r["source_id"]
        if rsid != last_src:
            st = ss_get(rsid)
            if st is None:
                s_sl = src_slots.get(rsid, warm_slot)
                st = [[], [], {}, {}, {}, s_sl, None, None, None, "", "", None]
                src_states[rsid] = st
            last_src = rsid
        assert st is not None
        st[0].append(r)
        st[1].append(ts)

        m = r["model"]
        if m != st[6]:
            s_bm: dict[str, _AggBucket] = st[2]
            b = s_bm.get(m)
            if b is None:
                b = _AggBucket()
                s_bm[m] = b
            st[6] = m
            st[7] = b
            st[8] = None
            st[9] = ""
        else:
            b = st[7]
        assert b is not None

        tok = r["tokens"]
        inp = r["input_total"]
        cr = r["cache_read"]
        out_t = r["output"]
        c = r["cost"]
        tf = r["ttft_ms"]
        ta = r["tt_answer_ms"]
        th = r["thinking_ms"]
        dur = r["duration_ms"]
        is_ab = bool(r.get("is_aborted"))
        is_dec = (not is_ab) and (r["speed_kind"] == "decode")
        dms = r["decode_ms"] if is_dec else 0
        day = r["day"]

        b.requests += 1
        b.tokens += tok
        b.input_total += inp
        b.input_uncached += r["input_uncached"]
        b.cache_read += cr
        b.cache_write += r["cache_write"]
        b.output += out_t
        b.reasoning_tokens += r["reasoning_tokens"]
        b.answer_tokens += r["answer_tokens"]
        if c is not None:
            b.cost += c
            b.cost_known += 1
        else:
            b.cost_unknown += 1
        if not is_ab:
            if tf > 0:
                b.ttft_vals.append(tf)
                b.ttft_sum += tf
                tsrc = r["timing_source"]
                if tsrc == "sqlite_log":
                    b.sqlite_ttft_count += 1
                elif tsrc == "rollout":
                    b.rollout_ttft_count += 1
            if ta > 0:
                b.tt_ans_sum += ta
                b.tt_ans_cnt += 1
            if th > 0:
                b.think_sum += th
                b.think_cnt += 1
            if dur > 0:
                b.dur_sum += dur
                b.dur_cnt += 1
        if is_dec and dms > 0:
            b.decode_tok += out_t
            b.decode_ms += dms
            b.decode_count += 1
            if _is_fast_tier(r.get("service_tier", "")):
                b.decode_tok_fast += out_t
                b.decode_ms_fast += dms
                b.decode_count_fast += 1
            else:
                b.decode_tok_std += out_t
                b.decode_ms_std += dms
                b.decode_count_std += 1
        sess_id = r["session_id"]
        if sess_id != st[8]:
            b.sessions.add(sess_id)
            st[8] = sess_id
        if day != st[9]:
            b.days.add(day)
            st[9] = day

        if day != st[10]:
            s_bd: dict[str, list[Any]] = st[3]
            d_cell = s_bd.get(day)
            if d_cell is None:
                d_cell = [0, 0, 0.0]
                s_bd[day] = d_cell
            st[10] = day
            st[11] = d_cell
        else:
            d_cell = st[11]
        assert d_cell is not None
        d_cell[0] += 1
        d_cell[1] += tok
        if c is not None:
            d_cell[2] += c

        if do_warm:
            bkey = (ts // warm_slot, m)
            s = wb_get(bkey)
            if s is None:
                s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                warm_buckets[bkey] = s
            elif ts > s[0]:
                s[0] = ts
            s[1] += 1
            s[2] += tok
            if c is not None:
                s[3] += c
                s[4] += 1
            if not is_ab:
                if tf > 0:
                    s[5] += tf
                    s[6] += 1
                if ta > 0:
                    s[7] += ta
                    s[8] += 1
                if th > 0:
                    s[9] += th
                    s[10] += 1
                if dur > 0:
                    s[11] += dur
                    s[12] += 1
            if is_dec and dms > 0:
                s[13] += out_t
                s[14] += dms
            s[15] += cr
            s[16] += inp

        s_sl = st[5]
        if s_sl > 0:
            sb_map: dict[tuple[int, str], list[Any]] = st[4]
            skey = (ts // s_sl, m)
            sb_v = sb_map.get(skey)
            if sb_v is None:
                sb_v = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
                sb_map[skey] = sb_v
            elif ts > sb_v[0]:
                sb_v[0] = ts
            sb_v[1] += 1
            sb_v[2] += tok
            if c is not None:
                sb_v[3] += c
                sb_v[4] += 1
            if not is_ab:
                if tf > 0:
                    sb_v[5] += tf
                    sb_v[6] += 1
                if ta > 0:
                    sb_v[7] += ta
                    sb_v[8] += 1
                if th > 0:
                    sb_v[9] += th
                    sb_v[10] += 1
                if dur > 0:
                    sb_v[11] += dur
                    sb_v[12] += 1
            if is_dec and dms > 0:
                sb_v[13] += out_t
                sb_v[14] += dms
            sb_v[15] += cr
            sb_v[16] += inp

    # Roll up per-source buckets into combined by_model & by_day (< 1 ms!)
    comb_by_model: dict[str, _AggBucket] = {}
    comb_by_day: dict[str, list[Any]] = {}
    comb_ttfts: list[int] = []
    comb_ttft_sum = 0
    src_counts: dict[str, int] = {}
    by_source_out: dict[str, dict[str, Any]] = {}

    for rsid, st in src_states.items():
        s_recs, s_ts, s_bm, s_bd, s_sb, s_sl = st[0], st[1], st[2], st[3], st[4], st[5]
        src_counts[rsid] = len(s_recs)
        s_ttfts: list[int] = []
        s_ttft_sum = 0
        for m_name, mb in s_bm.items():
            if mb.ttft_vals:
                s_ttfts.extend(mb.ttft_vals)
                s_ttft_sum += mb.ttft_sum
                mb.ttft_vals.sort()
            cm = comb_by_model.get(m_name)
            if cm is None:
                cm = _AggBucket()
                comb_by_model[m_name] = cm
            _merge_agg_bucket_into(cm, mb)
        if s_ttfts:
            s_ttfts.sort()
            comb_ttfts.extend(s_ttfts)
            comb_ttft_sum += s_ttft_sum
        for d_name, dc in s_bd.items():
            cdc = comb_by_day.get(d_name)
            if cdc is None:
                comb_by_day[d_name] = [dc[0], dc[1], dc[2]]
            else:
                cdc[0] += dc[0]
                cdc[1] += dc[1]
                cdc[2] += dc[2]
        ser_dict: dict[int, dict[tuple[int, str], list[Any]]] = {}
        if s_sl > 0 and len(s_recs) > SERIES_BUCKET_THRESHOLD:
            ser_dict[s_sl] = s_sb
        by_source_out[rsid] = {
            "recs": s_recs,
            "ts": s_ts,
            "agg": (s_bm, s_ttfts, s_ttft_sum),
            "by_day": s_bd,
            "series": ser_dict,
        }

    for cm in comb_by_model.values():
        if cm.ttft_vals:
            cm.ttft_vals.sort()
    if comb_ttfts:
        comb_ttfts.sort()
    return (
        ts_list,
        (comb_by_model, comb_ttfts, comb_ttft_sum),
        comb_by_day,
        warm_buckets,
        src_counts,
        by_source_out,
    )


def _build_agg_state(
    records: list[dict[str, Any]],
    *,
    sort_ttfts: bool = False,
) -> tuple[dict[str, _AggBucket], list[int], int]:
    """Single-pass per-model aggregation (updates ONLY by_model[m] in the hot loop, never double-updates tot)."""
    by_model: dict[str, _AggBucket] = {}
    last_m: str | None = None
    b: _AggBucket | None = None
    last_sess: str | None = None
    last_day = ""

    for r in records:
        m = r["model"]
        if m != last_m:
            b = by_model.get(m)
            if b is None:
                b = _AggBucket()
                by_model[m] = b
            last_m = m
            last_sess = None
            last_day = ""
        assert b is not None
        b.requests += 1
        b.tokens += r["tokens"]
        b.input_total += r["input_total"]
        b.input_uncached += r["input_uncached"]
        b.cache_read += r["cache_read"]
        b.cache_write += r["cache_write"]
        out_t = r["output"]
        b.output += out_t
        b.reasoning_tokens += r["reasoning_tokens"]
        b.answer_tokens += r["answer_tokens"]
        c = r["cost"]
        if c is not None:
            b.cost += c
            b.cost_known += 1
        else:
            b.cost_unknown += 1
        is_ab = bool(r.get("is_aborted"))
        if not is_ab:
            tf = r["ttft_ms"]
            if tf > 0:
                b.ttft_vals.append(tf)
                b.ttft_sum += tf
                tsrc = r["timing_source"]
                if tsrc == "sqlite_log":
                    b.sqlite_ttft_count += 1
                elif tsrc == "rollout":
                    b.rollout_ttft_count += 1
            ta = r["tt_answer_ms"]
            if ta > 0:
                b.tt_ans_sum += ta
                b.tt_ans_cnt += 1
            th = r["thinking_ms"]
            if th > 0:
                b.think_sum += th
                b.think_cnt += 1
            dur = r["duration_ms"]
            if dur > 0:
                b.dur_sum += dur
                b.dur_cnt += 1
            if r["speed_kind"] == "decode":
                dms = r["decode_ms"]
                if dms > 0:
                    b.decode_tok += out_t
                    b.decode_ms += dms
                    b.decode_count += 1
                    if _is_fast_tier(r.get("service_tier", "")):
                        b.decode_tok_fast += out_t
                        b.decode_ms_fast += dms
                        b.decode_count_fast += 1
                    else:
                        b.decode_tok_std += out_t
                        b.decode_ms_std += dms
                        b.decode_count_std += 1
        sid = r["session_id"]
        if sid != last_sess:
            b.sessions.add(sid)
            last_sess = sid
        day = r["day"]
        if day != last_day:
            b.days.add(day)
            last_day = day

    tot_ttfts: list[int] = []
    tot_ttft_sum = 0
    for mb in by_model.values():
        if mb.ttft_vals:
            tot_ttfts.extend(mb.ttft_vals)
            tot_ttft_sum += mb.ttft_sum
            if sort_ttfts:
                mb.ttft_vals.sort()
    if sort_ttfts and tot_ttfts:
        tot_ttfts.sort()
    return by_model, tot_ttfts, tot_ttft_sum


def _finalize_bucket_pair(
    b1: _AggBucket | None,
    b2: _AggBucket | None,
    *,
    name: str | None = None,
    tot_ttft_a: list[int] | None = None,
    tot_ttft_b: list[int] | None = None,
    tot_ttft_sum_override: int | None = None,
) -> dict[str, Any]:
    if b1 is None and b2 is None:
        b1 = _AggBucket()
    reqs = (b1.requests if b1 else 0) + (b2.requests if b2 else 0)
    tokens = (b1.tokens if b1 else 0) + (b2.tokens if b2 else 0)
    inp_tot = (b1.input_total if b1 else 0) + (b2.input_total if b2 else 0)
    inp_unc = (b1.input_uncached if b1 else 0) + (b2.input_uncached if b2 else 0)
    cr = (b1.cache_read if b1 else 0) + (b2.cache_read if b2 else 0)
    cw = (b1.cache_write if b1 else 0) + (b2.cache_write if b2 else 0)
    out_t = (b1.output if b1 else 0) + (b2.output if b2 else 0)
    reas_t = (b1.reasoning_tokens if b1 else 0) + (b2.reasoning_tokens if b2 else 0)
    ans_t = (b1.answer_tokens if b1 else 0) + (b2.answer_tokens if b2 else 0)
    cost = (b1.cost if b1 else 0.0) + (b2.cost if b2 else 0.0)
    cost_k = (b1.cost_known if b1 else 0) + (b2.cost_known if b2 else 0)
    cost_u = (b1.cost_unknown if b1 else 0) + (b2.cost_unknown if b2 else 0)
    tt_ans_s = (b1.tt_ans_sum if b1 else 0) + (b2.tt_ans_sum if b2 else 0)
    tt_ans_n = (b1.tt_ans_cnt if b1 else 0) + (b2.tt_ans_cnt if b2 else 0)
    think_s = (b1.think_sum if b1 else 0) + (b2.think_sum if b2 else 0)
    think_n = (b1.think_cnt if b1 else 0) + (b2.think_cnt if b2 else 0)
    dur_s = (b1.dur_sum if b1 else 0) + (b2.dur_sum if b2 else 0)
    dur_n = (b1.dur_cnt if b1 else 0) + (b2.dur_cnt if b2 else 0)
    dec_tok = (b1.decode_tok if b1 else 0) + (b2.decode_tok if b2 else 0)
    dec_ms = (b1.decode_ms if b1 else 0) + (b2.decode_ms if b2 else 0)
    dec_cnt = (b1.decode_count if b1 else 0) + (b2.decode_count if b2 else 0)
    dec_tok_f = (b1.decode_tok_fast if b1 else 0) + (b2.decode_tok_fast if b2 else 0)
    dec_ms_f = (b1.decode_ms_fast if b1 else 0) + (b2.decode_ms_fast if b2 else 0)
    dec_cnt_f = (b1.decode_count_fast if b1 else 0) + (b2.decode_count_fast if b2 else 0)
    dec_tok_s = (b1.decode_tok_std if b1 else 0) + (b2.decode_tok_std if b2 else 0)
    dec_ms_s = (b1.decode_ms_std if b1 else 0) + (b2.decode_ms_std if b2 else 0)
    dec_cnt_s = (b1.decode_count_std if b1 else 0) + (b2.decode_count_std if b2 else 0)
    sq_cnt = (b1.sqlite_ttft_count if b1 else 0) + (b2.sqlite_ttft_count if b2 else 0)
    ro_cnt = (b1.rollout_ttft_count if b1 else 0) + (b2.rollout_ttft_count if b2 else 0)

    if b1 and b2:
        sess_cnt = len(b1.sessions | b2.sessions)
        days_cnt = len(b1.days | b2.days)
    elif b1:
        sess_cnt = len(b1.sessions)
        days_cnt = len(b1.days)
    else:
        assert b2 is not None
        sess_cnt = len(b2.sessions)
        days_cnt = len(b2.days)

    ta_list = tot_ttft_a if tot_ttft_a is not None else (b1.ttft_vals if b1 else [])
    tb_list = tot_ttft_b if tot_ttft_b is not None else (b2.ttft_vals if b2 else [])
    ttft_cnt = len(ta_list) + len(tb_list)
    if ttft_cnt:
        t_sum = (
            tot_ttft_sum_override
            if tot_ttft_sum_override is not None
            else ((b1.ttft_sum if b1 else 0) + (b2.ttft_sum if b2 else 0))
        )
        avg_ttft = round(t_sum / ttft_cnt)
        p50_ttft = round(_percentile_two_sorted(ta_list, tb_list, 0.50))
        p95_ttft = round(_percentile_two_sorted(ta_list, tb_list, 0.95))
    else:
        avg_ttft = 0
        p50_ttft = 0
        p95_ttft = 0

    out = {
        "requests": reqs,
        "tokens": tokens,
        "input_total": inp_tot,
        "input_uncached": inp_unc,
        "cache_read": cr,
        "cache_write": cw,
        "output": out_t,
        "reasoning_tokens": reas_t,
        "answer_tokens": ans_t,
        "cache_hit": round(cr / inp_tot, 4) if inp_tot > 0 else 0.0,
        "cost": round(cost, 4),
        "cost_known": cost_k,
        "cost_unknown": cost_u,
        "ttft_count": ttft_cnt,
        "ttft_coverage": round(ttft_cnt / reqs, 4) if reqs > 0 else 0.0,
        "sqlite_ttft_count": sq_cnt,
        "rollout_ttft_count": ro_cnt,
        "avg_ttft_ms": avg_ttft,
        "p50_ttft_ms": p50_ttft,
        "p95_ttft_ms": p95_ttft,
        "avg_tt_answer_ms": round(tt_ans_s / tt_ans_n) if tt_ans_n else 0,
        "avg_thinking_ms": round(think_s / think_n) if think_n else 0,
        "avg_duration_ms": round(dur_s / dur_n) if dur_n else 0,
        "avg_speed": round(dec_tok / (dec_ms / 1000.0), 1) if dec_ms > 0 else 0.0,
        "speed_count": dec_cnt,
        "avg_speed_fast": round(dec_tok_f / (dec_ms_f / 1000.0), 1) if dec_ms_f > 0 else 0.0,
        "speed_count_fast": dec_cnt_f,
        "avg_speed_std": round(dec_tok_s / (dec_ms_s / 1000.0), 1) if dec_ms_s > 0 else 0.0,
        "speed_count_std": dec_cnt_s,
        "sessions": sess_cnt,
        "active_days": days_cnt,
    }
    if name is not None:
        out["model"] = name
    return out


def _sum_model_buckets(by_model: dict[str, _AggBucket]) -> _AggBucket:
    tot = _AggBucket()
    for mb in by_model.values():
        tot.requests += mb.requests
        tot.tokens += mb.tokens
        tot.input_total += mb.input_total
        tot.input_uncached += mb.input_uncached
        tot.cache_read += mb.cache_read
        tot.cache_write += mb.cache_write
        tot.output += mb.output
        tot.reasoning_tokens += mb.reasoning_tokens
        tot.answer_tokens += mb.answer_tokens
        tot.cost += mb.cost
        tot.cost_known += mb.cost_known
        tot.cost_unknown += mb.cost_unknown
        tot.ttft_sum += mb.ttft_sum
        tot.tt_ans_sum += mb.tt_ans_sum
        tot.tt_ans_cnt += mb.tt_ans_cnt
        tot.think_sum += mb.think_sum
        tot.think_cnt += mb.think_cnt
        tot.dur_sum += mb.dur_sum
        tot.dur_cnt += mb.dur_cnt
        tot.decode_tok += mb.decode_tok
        tot.decode_ms += mb.decode_ms
        tot.decode_count += mb.decode_count
        tot.decode_tok_fast += mb.decode_tok_fast
        tot.decode_ms_fast += mb.decode_ms_fast
        tot.decode_count_fast += mb.decode_count_fast
        tot.decode_tok_std += mb.decode_tok_std
        tot.decode_ms_std += mb.decode_ms_std
        tot.decode_count_std += mb.decode_count_std
        tot.sqlite_ttft_count += mb.sqlite_ttft_count
        tot.rollout_ttft_count += mb.rollout_ttft_count
        tot.sessions.update(mb.sessions)
        tot.days.update(mb.days)
    return tot


def _merge_finalize_agg(
    state_a: tuple[dict[str, _AggBucket], list[int], int],
    state_b: tuple[dict[str, _AggBucket], list[int], int],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_a, ttft_a, sum_a = state_a
    by_b, ttft_b, sum_b = state_b
    all_models = set(by_a.keys()) | set(by_b.keys())
    models_out = [_finalize_bucket_pair(by_a.get(m), by_b.get(m), name=m) for m in all_models]
    models_out.sort(key=lambda x: (-x["tokens"], -x["requests"], x["model"]))
    tot_a = _sum_model_buckets(by_a)
    tot_b = _sum_model_buckets(by_b)
    tot_out = _finalize_bucket_pair(
        tot_a,
        tot_b,
        tot_ttft_a=ttft_a,
        tot_ttft_b=ttft_b,
        tot_ttft_sum_override=sum_a + sum_b,
    )
    return tot_out, models_out


def _aggregate_and_bucket_series(
    records: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Fused single-pass aggregation + series bucketing for large slices (> SERIES_BUCKET_THRESHOLD)."""
    n_raw = len(records)
    span_ms = max(60_000.0, float(max(0, records[-1]["ts_ms"] - records[0]["ts_ms"])))
    slot_ms = _choose_series_slot_ms(span_ms)
    by_model: dict[str, _AggBucket] = {}
    buckets: dict[tuple[int, str], list[Any]] = {}
    buckets_get = buckets.get
    last_m: str | None = None
    b: _AggBucket | None = None
    last_sess: str | None = None
    last_day = ""

    for r in records:
        ts = r["ts_ms"]
        m = r["model"]
        if m != last_m:
            b = by_model.get(m)
            if b is None:
                b = _AggBucket()
                by_model[m] = b
            last_m = m
            last_sess = None
            last_day = ""
        assert b is not None
        tok = r["tokens"]
        inp = r["input_total"]
        cr = r["cache_read"]
        out_t = r["output"]
        c = r["cost"]
        tf = r["ttft_ms"]
        ta = r["tt_answer_ms"]
        th = r["thinking_ms"]
        dur = r["duration_ms"]
        is_ab = bool(r.get("is_aborted"))
        is_dec = (not is_ab) and (r["speed_kind"] == "decode")
        dms = r["decode_ms"] if is_dec else 0

        b.requests += 1
        b.tokens += tok
        b.input_total += inp
        b.input_uncached += r["input_uncached"]
        b.cache_read += cr
        b.cache_write += r["cache_write"]
        b.output += out_t
        b.reasoning_tokens += r["reasoning_tokens"]
        b.answer_tokens += r["answer_tokens"]
        if c is not None:
            b.cost += c
            b.cost_known += 1
        else:
            b.cost_unknown += 1
        if not is_ab:
            if tf > 0:
                b.ttft_vals.append(tf)
                b.ttft_sum += tf
                tsrc = r["timing_source"]
                if tsrc == "sqlite_log":
                    b.sqlite_ttft_count += 1
                elif tsrc == "rollout":
                    b.rollout_ttft_count += 1
            if ta > 0:
                b.tt_ans_sum += ta
                b.tt_ans_cnt += 1
            if th > 0:
                b.think_sum += th
                b.think_cnt += 1
            if dur > 0:
                b.dur_sum += dur
                b.dur_cnt += 1
        if is_dec and dms > 0:
            b.decode_tok += out_t
            b.decode_ms += dms
            b.decode_count += 1
            if _is_fast_tier(r.get("service_tier", "")):
                b.decode_tok_fast += out_t
                b.decode_ms_fast += dms
                b.decode_count_fast += 1
            else:
                b.decode_tok_std += out_t
                b.decode_ms_std += dms
                b.decode_count_std += 1
        sid = r["session_id"]
        if sid != last_sess:
            b.sessions.add(sid)
            last_sess = sid
        day = r["day"]
        if day != last_day:
            b.days.add(day)
            last_day = day

        bkey = (ts // slot_ms, m)
        s = buckets_get(bkey)
        if s is None:
            s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
            buckets[bkey] = s
        elif ts > s[0]:
            s[0] = ts
        s[1] += 1
        s[2] += tok
        if c is not None:
            s[3] += c
            s[4] += 1
        if not is_ab:
            if tf > 0:
                s[5] += tf
                s[6] += 1
            if ta > 0:
                s[7] += ta
                s[8] += 1
            if th > 0:
                s[9] += th
                s[10] += 1
            if dur > 0:
                s[11] += dur
                s[12] += 1
        if is_dec and dms > 0:
            s[13] += out_t
            s[14] += dms
        s[15] += cr
        s[16] += inp

    tot_ttfts: list[int] = []
    tot_ttft_sum = 0
    for mb in by_model.values():
        if mb.ttft_vals:
            tot_ttfts.extend(mb.ttft_vals)
            tot_ttft_sum += mb.ttft_sum
            mb.ttft_vals.sort()
    if tot_ttfts:
        tot_ttfts.sort()

    totals, models_out = _merge_finalize_agg((by_model, tot_ttfts, tot_ttft_sum), ({}, [], 0))
    series = _emit_bucketed_series(buckets, [mo["model"] for mo in models_out], n_raw)
    return totals, models_out, series


def _aggregate_records(records: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_model, tot_ttfts, tot_ttft_sum = _build_agg_state(records, sort_ttfts=True)
    models_out = [_finalize_bucket_pair(b, None, name=m) for m, b in by_model.items()]
    models_out.sort(key=lambda x: (-x["tokens"], -x["requests"], x["model"]))
    tot_b = _sum_model_buckets(by_model)
    tot_out = _finalize_bucket_pair(
        tot_b,
        None,
        tot_ttft_a=tot_ttfts,
        tot_ttft_b=[],
        tot_ttft_sum_override=tot_ttft_sum,
    )
    return tot_out, models_out


def _choose_series_slot_ms(span_ms: float) -> int:
    raw_slot = max(60_000.0, span_ms / float(SERIES_TARGET_TIME_SLOTS))
    for step in _NICE_SERIES_SLOTS_MS:
        if step >= raw_slot:
            return step
    return int(math.ceil(raw_slot / 86_400_000.0)) * 86_400_000


def _fold_series_buckets(
    records: list[dict[str, Any]],
    slot_ms: int,
    buckets: dict[tuple[int, str], list[Any]],
) -> None:
    """Fold records into epoch-aligned compact 17-element list buckets keyed by (ts_ms // slot_ms, model)."""
    for r in records:
        ts = r["ts_ms"]
        m = r["model"]
        key = (ts // slot_ms, m)
        s = buckets.get(key)
        if s is None:
            s = [ts, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
            buckets[key] = s
        elif ts > s[0]:
            s[0] = ts
        s[1] += 1
        s[2] += r["tokens"]
        c = r["cost"]
        if c is not None:
            s[3] += c
            s[4] += 1
        is_ab = bool(r.get("is_aborted"))
        if not is_ab:
            tf = r["ttft_ms"]
            if tf > 0:
                s[5] += tf
                s[6] += 1
            ta = r["tt_answer_ms"]
            if ta > 0:
                s[7] += ta
                s[8] += 1
            th = r["thinking_ms"]
            if th > 0:
                s[9] += th
                s[10] += 1
            dur = r["duration_ms"]
            if dur > 0:
                s[11] += dur
                s[12] += 1
            if r["speed_kind"] == "decode":
                dms = r["decode_ms"]
                if dms > 0:
                    s[13] += r["output"]
                    s[14] += dms
        s[15] += r["cache_read"]
        s[16] += r["input_total"]


def _emit_bucketed_series(
    buckets: dict[tuple[int, str], list[Any]],
    model_order: list[str],
    n_raw: int,
) -> dict[str, Any]:
    eff_models = list(model_order)
    model_idx = {name: i for i, name in enumerate(eff_models)}
    items: list[tuple[int, int, list[Any]]] = []
    for (_b_idx, m_name), s in buckets.items():
        mi = model_idx.get(m_name)
        if mi is None:
            mi = len(eff_models)
            model_idx[m_name] = mi
            eff_models.append(m_name)
        items.append((s[0], mi, s))
    items.sort(key=lambda x: (x[0], x[1]))
    t0 = items[0][0]
    prev = t0
    dt_a, m_a, tok_a, cost_a, tf_a, ta_a, th_a, dur_a, sp_a, ch_a, rc_a = (
        [], [], [], [], [], [], [], [], [], [], []
    )
    for ts, mi, s in items:
        d = ts - prev
        if d < 0:
            d = 0
        prev += d
        dt_a.append(d)
        m_a.append(mi)
        tok_a.append(s[2])
        cost_a.append(round(s[3] * 100_000) if s[4] > 0 else -1)
        tf_a.append(round(s[5] / s[6]) if s[6] > 0 else 0)
        ta_a.append(round(s[7] / s[8]) if s[8] > 0 else 0)
        th_a.append(round(s[9] / s[10]) if s[10] > 0 else 0)
        dur_a.append(round(s[11] / s[12]) if s[12] > 0 else 0)
        sp_a.append(round(s[13] / (s[14] / 1000.0)) if s[14] > 0 else 0)
        ch_a.append(round(s[15] * 10_000 / s[16]) if s[16] > 0 else -1)
        rc_a.append(s[1])
    return {
        "mode": "per_request",
        "bucketed": True,
        "raw_count": n_raw,
        "models": eff_models,
        "t0": t0,
        "count": len(items),
        "dt": dt_a, "m": m_a, "tok": tok_a, "cost": cost_a,
        "tf": tf_a, "ta": ta_a, "th": th_a, "dur": dur_a,
        "sp": sp_a, "ch": ch_a, "rc": rc_a,
    }


def _build_series(selected_asc: list[dict[str, Any]], model_order: list[str]) -> dict[str, Any]:
    if not selected_asc:
        return {
            "mode": "per_request",
            "bucketed": False,
            "raw_count": 0,
            "models": list(model_order),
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

    n_raw = len(selected_asc)
    first_ms = selected_asc[0]["ts_ms"]
    last_ms = selected_asc[-1]["ts_ms"]

    if n_raw > SERIES_BUCKET_THRESHOLD:
        span_ms = max(60_000.0, float(max(0, last_ms - first_ms)))
        slot_ms = _choose_series_slot_ms(span_ms)
        buckets: dict[tuple[int, str], list[Any]] = {}
        _fold_series_buckets(selected_asc, slot_ms, buckets)
        return _emit_bucketed_series(buckets, model_order, n_raw)

    eff_models = list(model_order)
    model_idx = {name: i for i, name in enumerate(eff_models)}
    t0 = first_ms
    prev = t0
    dt_a, m_a, tok_a, cost_a, tf_a, ta_a, th_a, dur_a, sp_a, ch_a, rc_a = (
        [], [], [], [], [], [], [], [], [], [], []
    )
    for r in selected_asc:
        ts = r["ts_ms"]
        d = ts - prev
        if d < 0:
            d = 0
        prev += d
        dt_a.append(d)
        m = r["model"]
        mi = model_idx.get(m)
        if mi is None:
            mi = len(eff_models)
            model_idx[m] = mi
            eff_models.append(m)
        m_a.append(mi)
        tok_a.append(r["tokens"])
        c = r["cost"]
        cost_a.append(round(c * 100_000) if c is not None else -1)
        is_ab = bool(r.get("is_aborted"))
        tf_a.append(0 if is_ab else r["ttft_ms"])
        ta_a.append(0 if is_ab else r["tt_answer_ms"])
        th_a.append(0 if is_ab else r["thinking_ms"])
        dur_a.append(0 if is_ab else r["duration_ms"])
        if not is_ab and r["speed_kind"] == "decode":
            sp_v = r["speed"]
            if sp_v > 0:
                sp_a.append(round(sp_v))
            elif r["decode_ms"] > 0:
                sp_a.append(round(r["output"] / (r["decode_ms"] / 1000.0)))
            else:
                sp_a.append(0)
        else:
            sp_a.append(0)
        inp_t = r["input_total"]
        ch_a.append(round(r["cache_read"] * 10_000 / inp_t) if inp_t > 0 else -1)
        rc_a.append(1)
    return {
        "mode": "per_request",
        "bucketed": False,
        "raw_count": n_raw,
        "models": eff_models,
        "t0": t0,
        "count": n_raw,
        "dt": dt_a, "m": m_a, "tok": tok_a, "cost": cost_a,
        "tf": tf_a, "ta": ta_a, "th": th_a, "dur": dur_a,
        "sp": sp_a, "ch": ch_a, "rc": rc_a,
    }


def _build_day_counts(records: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """Aggregate per-day [requests, tokens, cost] compactly."""
    by_day: dict[str, list[Any]] = {}
    last_d = ""
    cell: list[Any] | None = None
    for r in records:
        d = r["day"]
        if d != last_d:
            cell = by_day.get(d)
            if cell is None:
                cell = [0, 0, 0.0]
                by_day[d] = cell
            last_d = d
        assert cell is not None
        cell[0] += 1
        cell[1] += r["tokens"]
        c = r["cost"]
        if c is not None:
            cell[2] += c
    return by_day


def _emit_heatmap_from_days(by_day: dict[str, list[Any]], start_d: Any, end_d: Any) -> dict[str, Any]:
    days = []
    cur = start_d
    while cur <= end_d:
        ds = cur.isoformat()
        c = by_day.get(ds)
        days.append(
            {
                "day": ds,
                "requests": c[0] if c else 0,
                "tokens": c[1] if c else 0,
                "cost": round(c[2], 4) if c else 0.0,
            }
        )
        cur += timedelta(days=1)
    return {
        "weeks": HEATMAP_WEEKS,
        "start_day": start_d.isoformat(),
        "end_day": end_d.isoformat(),
        "days": days,
    }


def _build_heatmap_merged(
    hist_by_day: dict[str, list[Any]],
    recent_records: list[dict[str, Any]],
    now_local: datetime,
) -> dict[str, Any]:
    end_d = now_local.date()
    start_d = end_d - timedelta(days=HEATMAP_DAYS - 1)
    rec_by_day = _build_day_counts(recent_records)
    days = []
    cur = start_d
    while cur <= end_d:
        ds = cur.isoformat()
        hc = hist_by_day.get(ds)
        rc = rec_by_day.get(ds)
        if hc and rc:
            days.append({
                "day": ds,
                "requests": hc[0] + rc[0],
                "tokens": hc[1] + rc[1],
                "cost": round(hc[2] + rc[2], 4),
            })
        elif hc:
            days.append({"day": ds, "requests": hc[0], "tokens": hc[1], "cost": round(hc[2], 4)})
        elif rc:
            days.append({"day": ds, "requests": rc[0], "tokens": rc[1], "cost": round(rc[2], 4)})
        else:
            days.append({"day": ds, "requests": 0, "tokens": 0, "cost": 0.0})
        cur += timedelta(days=1)
    return {
        "weeks": HEATMAP_WEEKS,
        "start_day": start_d.isoformat(),
        "end_day": end_d.isoformat(),
        "days": days,
    }


def _build_heatmap(
    all_records: list[dict[str, Any]],
    now_local: datetime,
    *,
    ts_list: list[int] | None = None,
) -> dict[str, Any]:
    # Align 24-week calendar cleanly to today-ending 168 days, slicing via bisect when sorted ts_list is available
    end_d = now_local.date()
    start_d = end_d - timedelta(days=HEATMAP_DAYS - 1)
    start_ms = _local_midnight_ms(start_d.year, start_d.month, start_d.day)
    if ts_list is not None and len(ts_list) == len(all_records):
        lo = bisect.bisect_left(ts_list, start_ms)
        window_recs = all_records[lo:]
    else:
        window_recs = all_records
    by_day = _build_day_counts(window_recs)
    return _emit_heatmap_from_days(by_day, start_d, end_d)


def _format_quota(q: dict[str, Any], *, now_sec: float | None = None) -> dict[str, Any]:
    now_s = time.time() if now_sec is None else float(now_sec)
    ts_ms = _safe_int(q.get("ts_ms"), 0)
    dt_iso = _safe_local_dt_from_ms(ts_ms).isoformat(timespec="seconds") if ts_ms > 0 else ""
    buckets = []
    for key in ("primary", "secondary"):
        b = q.get(key)
        if not isinstance(b, dict):
            continue
        raw_used = _safe_float(b.get("used_percent"), -1.0)
        if raw_used < 0:
            continue
        used = max(0.0, min(100.0, raw_used))
        rem = max(0.0, min(100.0, 100.0 - used))
        win_m = max(0, _safe_int(b.get("window_minutes"), 0))
        win_label = "30d" if win_m >= 40000 else ("weekly" if win_m >= 10000 else ("5h" if 240 <= win_m <= 360 else (f"{win_m}m" if win_m > 0 else key)))
        resets_at = max(0, _safe_int(b.get("resets_at"), 0))
        # Normalize millisecond epoch if Codex ever emits ms instead of sec
        if resets_at > 100_000_000_000:
            resets_at = resets_at // 1000
        reset_iso = ""
        if MIN_VALID_TS_SEC <= resets_at <= MAX_VALID_TS_SEC:
            try:
                reset_iso = datetime.fromtimestamp(resets_at, tz=timezone.utc).astimezone().isoformat(timespec="seconds")
            except (OSError, ValueError, OverflowError):
                reset_iso = ""
        expired = bool(resets_at > 0 and resets_at <= now_s)
        buckets.append(
            {
                "id": key,
                "window": win_label,
                "window_minutes": win_m,
                "used_percent": round(used, 2),
                "remaining_percent": round(rem, 2),
                "resets_at": resets_at,
                "reset_time": reset_iso,
                "expired": expired,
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
        "plan_type": _clean_str(q.get("plan_type") or "", 48),
        "limit_id": _clean_str(q.get("limit_id") or "codex", 48),
        "buckets": buckets,
        "credits": credits_out,
    }


def _dump_ipc_line(obj: Any) -> str:
    # ensure_ascii=True guarantees safe UTF-8/ASCII stdio across any locale and escapes \u2028/\u2029
    return json.dumps(_sanitize_json_obj(obj), ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def _write_ipc_line(obj: Any) -> bool:
    try:
        payload = (_dump_ipc_line(obj) + "\n").encode("ascii")
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()
        return True
    except (BrokenPipeError, OSError):
        return False


def run_worker() -> None:
    # Reduce CPython cyclic-GC full-heap pauses over 500k+ acyclic historical record dicts
    try:
        gc.set_threshold(50_000, 20, 20)
    except (ValueError, RuntimeError):
        pass
    store = CodexUsageStore(allow_bg_zst=True)
    stdin_buf = sys.stdin.buffer
    stop_requested = False
    in_readline = False
    in_shutdown = False

    def _on_signal(_signum: int, _frame: Any) -> None:
        # Strictly signal-safe: NEVER acquire locks or call threading.Event.set() inside a signal handler!
        nonlocal stop_requested
        stop_requested = True
        if in_readline and not in_shutdown:
            raise SystemExit(0)

    try:
        signal.signal(signal.SIGTERM, _on_signal)
        signal.signal(signal.SIGINT, _on_signal)
    except (ValueError, OSError):
        pass

    try:
        while not stop_requested:
            try:
                in_readline = True
                if stop_requested:
                    return
                raw_line = stdin_buf.readline(MAX_WORKER_STDIN_BYTES + 1)
            except (OSError, SystemExit):
                return
            finally:
                in_readline = False
            if stop_requested or not raw_line:
                return
            if len(raw_line) > MAX_WORKER_STDIN_BYTES:
                if not raw_line.endswith(b"\n"):
                    try:
                        in_readline = True
                        while not stop_requested:
                            chunk = stdin_buf.readline(MAX_WORKER_STDIN_BYTES)
                            if not chunk or chunk.endswith(b"\n"):
                                break
                    except (OSError, SystemExit):
                        return
                    finally:
                        in_readline = False
                    if stop_requested:
                        return
                if not _write_ipc_line({"id": None, "ok": False, "error": "request line too large"}):
                    return
                continue
            if not raw_line.strip():
                continue

            req_id = None
            try:
                text = raw_line.decode("utf-8", errors="strict").strip()
                req = json.loads(text)
                if not isinstance(req, dict):
                    raise ValueError("request must be a JSON object")
                req_id = req.get("id")
                cmd = req.get("cmd")
                if cmd == "query":
                    data = store.query_report(
                        period=str(req.get("period") or "default"),
                        start=str(req.get("start") or ""),
                        end=str(req.get("end") or ""),
                        model=str(req.get("model") or ""),
                        q=str(req.get("q") or ""),
                        source=str(req.get("source") or ""),
                        limit=_safe_int(req.get("limit"), 250),
                        offset=_safe_int(req.get("offset"), 0),
                    )
                    out = {"id": req_id, "ok": True, "data": data}
                elif cmd == "reconcile":
                    data = store.query_reconcile(
                        period=str(req.get("period") or "default"),
                        start=str(req.get("start") or ""),
                        end=str(req.get("end") or ""),
                        source=str(req.get("source") or ""),
                    )
                    out = {"id": req_id, "ok": True, "data": data}
                elif cmd == "get_settings":
                    out = {"id": req_id, "ok": True, "data": load_ui_settings()}
                elif cmd == "zst_status":
                    out = {"id": req_id, "ok": True, "data": {"indexing": store.is_bg_indexing()}}
                elif cmd == "save_settings":
                    raw_patch = req.get("settings")
                    if raw_patch is not None and not isinstance(raw_patch, dict):
                        raise ValueError("invalid settings object")
                    saved = save_ui_settings(raw_patch, reset=(req.get("reset") is True))
                    store.set_zst_enabled(bool(saved.get("include_zst", True)))
                    store.invalidate_sources_cache()
                    out = {"id": req_id, "ok": True, "data": saved}
                else:
                    safe_cmd = _clean_str(cmd, 32)
                    out = {"id": req_id, "ok": False, "error": f"unknown command: {safe_cmd}"}
            except SystemExit:
                return
            except Exception as exc:
                out = {"id": req_id, "ok": False, "error": _safe_error_text(exc)}
            if not _write_ipc_line(out):
                return
    finally:
        # Disarm signals during shutdown so SIGTERM never interrupts store.stop() shard flush!
        in_shutdown = True
        try:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        except (ValueError, OSError):
            pass
        store.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only local Codex GPT telemetry engine")
    parser.add_argument("--worker", action="store_true", help="Run persistent JSON-lines stdin/stdout worker")
    parser.add_argument("--index-zst", action="store_true", help="Synchronously index uncached historical *.jsonl.zst sessions before reporting")
    parser.add_argument("--index-zst-budget", type=float, default=0.0, help="Optional time budget in seconds for --index-zst (0 = unlimited)")
    parser.add_argument("--period", default="default", choices=["default", "1h", "today", "7d", "30d", "all", "custom"])
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--q", default="")
    parser.add_argument("--source", default="")
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--reconcile", action="store_true", help="Output read-only historical quota & credits reconciliation")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    if args.worker:
        run_worker()
        return

    store = CodexUsageStore(allow_bg_zst=False)
    if args.index_zst:
        cfg = load_ui_settings()
        budget = args.index_zst_budget if args.index_zst_budget > 0 else None
        store.index_zst_now(include_archived=bool(cfg.get("include_archived", False)), budget_sec=budget)
    if args.reconcile:
        recon = store.query_reconcile(
            period=args.period,
            start=args.start,
            end=args.end,
            source=args.source,
        )
        if args.json:
            print(json.dumps(_sanitize_json_obj(recon), ensure_ascii=False, indent=2, allow_nan=False))
            return
        print(f"Codex Quota Reconciliation ({recon['period']}) · {len(recon.get('series') or [])} quota series")
        for s in recon.get("series") or []:
            est = f"${s['est_full_window_cost']:.2f}" if s.get("est_full_window_cost") is not None else "—"
            med = f" (med ${s['median_est_full_window_cost']:.2f})" if s.get("median_est_full_window_cost") is not None else ""
            print(
                f"  {s['pool_label']} [{s['window']}]: -{s['total_drop_pct']:.0f}% across {s['window_count']} win(s) | "
                f"{s['reconciled_requests']} reqs | ${s['reconciled_cost']:.2f} | implied full={est}{med}"
            )
        cl = recon.get("credits_ledger")
        if cl and cl.get("total_credits_spent", 0) > 0:
            upc = f"${cl['avg_usd_per_credit']:.4f}/credit" if cl.get("avg_usd_per_credit") is not None else "—"
            print(f"  Credits: -{cl['total_credits_spent']:.2f} credits | ${cl['matched_cost']:.2f} | {upc}")
        return
    report = store.query_report(
        period=args.period,
        start=args.start,
        end=args.end,
        model=args.model,
        q=args.q,
        source=args.source,
        limit=args.limit,
    )
    if args.json:
        print(json.dumps(_sanitize_json_obj(report), ensure_ascii=False, indent=2, allow_nan=False))
        return

    tot = report["totals"]
    zst = report.get("zst") or {}
    zst_note = (
        f" · Zst={zst.get('indexed_files', 0)}/{zst.get('total_files', 0)} ({zst.get('backend', 'disabled')})"
        if zst.get("total_files")
        else ""
    )
    print(f"Codex GPT Telemetry ({report['period']}) · {report['files']} session files · SQLite={report['sqlite']['mode']}{zst_note}")
    cost_suffix = "+" if tot.get("cost_unknown") else ""
    print(
        f"Requests: {tot['requests']} | Tokens: {tot['tokens']:,} | Cache Hit: {tot['cache_hit']*100:.2f}% | "
        f"Est. Cost: ${tot['cost']:.3f}{cost_suffix}"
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

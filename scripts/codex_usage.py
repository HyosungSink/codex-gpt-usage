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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote as url_quote

CACHE_VERSION = 2
SERIES_BUCKET_THRESHOLD = 4000
SERIES_TARGET_TIME_SLOTS = 1200
SQLITE_MAX_ROWS_PER_SCAN = 30000
SQLITE_ID_SCAN_WINDOW = 200_000
SQLITE_SCAN_BUDGET_SEC = 0.45
SQLITE_SPAN_RETENTION_SEC = 14 * 86400
SQLITE_MAX_SPANS = 30000
MAX_WORKER_STDIN_BYTES = 65_536
MAX_DECODE_SPEED_TPS = 2000.0
MIN_VALID_TS_SEC = 946_684_800  # 2000-01-01T00:00:00Z
MAX_VALID_TS_SEC = 4_102_444_800  # 2100-01-01T00:00:00Z

DEFAULT_UI_SETTINGS: dict[str, Any] = {
    "lang": "auto",  # "auto" | "zh" | "en"
    "default_period": "today",  # "1h" | "today" | "7d" | "30d" | "all"
    "rows_per_page": 20,  # 1..500
    "auto_refresh_sec": 10,  # 0 | 5 | 10 | 30
    "default_x_scale": "active",  # "active" | "linear"
    "default_additive_mode": "cumulative",  # "cumulative" | "per_call"
    "semantic_colors": True,
    "use_logs_sqlite": True,  # WAL-safe incremental read of logs_<N>.sqlite (False = pure plaintext rollout mode)
    "include_archived": False,  # Also scan ~/.codex/archived_sessions
    "show_quota": True,  # Show official rate_limits embedded in local rollout logs
}

VALID_LANGS = {"auto", "zh", "en"}
VALID_DEFAULT_PERIODS = {"1h", "today", "7d", "30d", "all"}
VALID_AUTO_REFRESH_SECS = {0, 5, 10, 30}
VALID_X_SCALES = {"active", "linear"}
VALID_ADDITIVE_MODES = {"cumulative", "per_call"}

# Reference list pricing ($ per 1M tokens): (uncached_input, output, cache_read, cache_write)
# Priority / fast / ultrafast / flex service tiers apply tier multipliers where noted.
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

PRIORITY_MULTIPLIER_BY_MODEL: dict[str, float] = {
    "gpt-6-astra": 2.5,
}
DEFAULT_PRIORITY_MULTIPLIER = 2.0
ULTRAFAST_MULTIPLIER = 6.0
FLEX_MULTIPLIER = 0.5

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
_RE_LOG_MODEL = re.compile(r'\bmodel="([^"]+)"')
_RE_LOG_EFFORT = re.compile(r'\beffort=Some\(([^)]+)\)')
_RE_LOG_TIER = re.compile(r'(?:"service_tier"\s*:\s*"([^"]+)"|\bservice_tier=Some\("?([A-Za-z0-9_-]+)"?\))')
_RE_EXEC_THREAD = re.compile(r'\bexec thread_id=([0-9a-fA-F-]{36})')
_RE_LOGS_DB_NAME = re.compile(r"^logs_(\d+)\.sqlite$")
_RE_ISO_PARTS = re.compile(r"^(\d{4}-\d{2}-\d{2})[Tt ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?(.*)$")
_RE_TZ_COMPACT = re.compile(r"^([+-]\d{2})(\d{2})$")
_RE_TZ_HOUR = re.compile(r"^([+-]\d{2})$")
_RE_ABS_PATH = re.compile(r"(?:/(?:Users|home|private|var|tmp|opt|etc)/[^\s:'\",)]+|[A-Za-z]:\\[^\s:'\",)]+)")


def _clean_str(val: Any, max_len: int = 256) -> str:
    if val is None:
        return ""
    s = str(val)
    if len(s) > max_len:
        s = s[:max_len]
    # Replace lone UTF-16 surrogates so JSON/UTF-8 encoding never raises UnicodeEncodeError
    try:
        s.encode("utf-8")
        return s
    except UnicodeEncodeError:
        return s.encode("utf-8", "replace").decode("utf-8")


def _sanitize_effort(val: Any) -> str:
    s = _clean_str(val, 32).strip().strip('"').strip("'").lower()
    return s if _RE_EFFORT_SAFE.match(s) else ""


def _sanitize_tier(val: Any) -> str:
    s = _clean_str(val, 32).strip().strip('"').strip("'").lower()
    return s if _RE_TIER_SAFE.match(s) else ""


def _safe_error_text(exc: BaseException, prefix: str = "") -> str:
    """Return a compact, path-redacted error description safe for JSON responses & logs."""
    raw = _clean_str(str(exc), 160).replace("\r", " ").replace("\n", " ").strip()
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


def _should_chmod_private_dir(parent: Path) -> bool:
    """Only chmod 0700 directories dedicated to this app, never $HOME, /tmp, or root."""
    try:
        resolved = parent.resolve()
        home_resolved = Path.home().resolve()
        tmp_resolved = Path(tempfile.gettempdir()).resolve()
        if resolved in (resolved.parent, home_resolved, tmp_resolved, Path("/tmp").resolve()):
            return False
        return resolved.name in ("codex-gpt-usage", "cache") or (
            resolved == _cache_dir().resolve() or resolved == _settings_path().parent.resolve()
        )
    except OSError:
        return False


def _cleanup_stale_tmp_files(directory: Path, max_age_sec: float = 300.0) -> None:
    try:
        if not directory.is_dir():
            return
        cutoff = time.time() - max_age_sec
        for entry in os.scandir(directory):
            if entry.is_file() and entry.name.startswith(".tmp-") and entry.name.endswith(".json"):
                try:
                    if entry.stat().st_mtime < cutoff:
                        os.unlink(entry.path)
                except OSError:
                    pass
    except OSError:
        pass


def _atomic_write_json(path: Path, data: Any) -> None:
    existed_before = path.parent.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not existed_before or _should_chmod_private_dir(path.parent):
        if _should_chmod_private_dir(path.parent):
            try:
                os.chmod(path.parent, 0o700)
            except OSError:
                pass
    clean = _sanitize_json_obj(data)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=str(path.parent))
    fh = None
    try:
        fh = os.fdopen(fd, "w", encoding="utf-8")
        try:
            os.fchmod(fh.fileno(), 0o600)
        except (OSError, AttributeError):
            pass
        json.dump(clean, fh, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        fh.flush()
        fh.close()
        fh = None
        os.replace(tmp_name, path)
    except Exception:
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
        else:
            try:
                os.close(fd)
            except OSError:
                pass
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
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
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


def estimate_cost(
    model: str,
    input_total: int,
    cached_input: int,
    cache_write: int,
    output_tokens: int,
    service_tier: str = "",
) -> float | None:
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
        return None
    p_in, p_out, p_cr, p_cw = price
    uncached = max(0, input_total - cached_input)
    base_cost = (
        (uncached * p_in)
        + (cached_input * p_cr)
        + (cache_write * p_cw)
        + (output_tokens * p_out)
    ) / 1_000_000.0
    tier = _sanitize_tier(service_tier)
    mult = 1.0
    if tier in ("priority", "fast"):
        mult = PRIORITY_MULTIPLIER_BY_MODEL.get(matched_key or norm, DEFAULT_PRIORITY_MULTIPLIER)
    elif tier == "ultrafast":
        mult = ULTRAFAST_MULTIPLIER
    elif tier in ("flex", "batch"):
        mult = FLEX_MULTIPLIER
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


def _sqlite_sidecars_exist(resolved_db: Path) -> bool:
    base = str(resolved_db)
    for suffix in ("-wal", "-shm", "-journal"):
        p = Path(base + suffix)
        try:
            if p.exists():
                return True
        except OSError:
            return True
    return False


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

    def __init__(self) -> None:
        self._cache_path = _cache_dir() / f"sqlite-timing-cache-v{CACHE_VERSION}.json"
        self._loaded = False
        self._state: dict[str, Any] = self._empty_state()
        self._item_index: dict[str, int] = {}
        self._resp_index: dict[str, int] = {}
        self._thread_index: dict[str, list[int]] = defaultdict(list)

    @staticmethod
    def _empty_state() -> dict[str, Any]:
        return {
            "version": CACHE_VERSION,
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

    def _rebuild_indices(self) -> None:
        self._item_index.clear()
        self._resp_index.clear()
        self._thread_index.clear()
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
                self._resp_index[rid] = idx
            tid = sp.get("thread_id")
            if isinstance(tid, str) and tid:
                self._thread_index[tid].append(idx)
        self._state["spans"] = clean_spans

    def _load_cache(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        _cleanup_stale_tmp_files(self._cache_path.parent)
        try:
            if self._cache_path.is_file():
                raw = json.loads(self._cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("version") == CACHE_VERSION and isinstance(raw.get("spans"), list):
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
                            if isinstance(val, dict):
                                norm_act[tid] = [val]
                            elif isinstance(val, list):
                                kept_list = [x for x in val if isinstance(x, dict)]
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

    def _save_cache(self) -> None:
        try:
            _atomic_write_json(self._cache_path, self._state)
        except (OSError, ValueError, TypeError):
            pass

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
            self._resp_index[rec["resp_id"]] = idx
        if rec["thread_id"]:
            self._thread_index[rec["thread_id"]].append(idx)

    def _fetch_batch_once(
        self,
        resolved_db: Path,
        *,
        use_immutable: bool,
        last_id: int,
        cold_cutoff_sec: int,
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

        # Post-read TOCTOU verification for immutable=1: if DB changed or any sidecar appeared, discard!
        trust_snapshot = True
        if use_immutable:
            try:
                post_stat = _stat_tuple(resolved_db)
                if post_stat != pre_stat or _sqlite_sidecars_exist(resolved_db):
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
            state_dirty = True
        if self._state.get("db_id") != db_id or self._state.get("db_dev") != st_dev or self._state.get("db_inode") != st_ino:
            self._state["db_id"] = db_id
            self._state["db_dev"] = st_dev
            self._state["db_inode"] = st_ino
            state_dirty = True

        t_budget_start = time.monotonic()
        cold_cutoff_sec = int(time.time()) - SQLITE_SPAN_RETENTION_SEC
        used_mode = "immutable_ro"
        ingested_any = False

        try:
            for _batch in range(8):
                has_sidecar = _sqlite_sidecars_exist(resolved_db)
                use_immutable = not has_sidecar
                cur_last_id = _safe_int(self._state.get("last_id"), 0)
                try:
                    max_id, window_end, rows, trust = self._fetch_batch_once(
                        resolved_db,
                        use_immutable=use_immutable,
                        last_id=cur_last_id,
                        cold_cutoff_sec=cold_cutoff_sec,
                    )
                    if use_immutable and not trust:
                        # Sidecar appeared or DB mutated mid-read -> retry once with non-immutable mode=ro
                        use_immutable = False
                        max_id, window_end, rows, _ = self._fetch_batch_once(
                            resolved_db,
                            use_immutable=False,
                            last_id=cur_last_id,
                            cold_cutoff_sec=cold_cutoff_sec,
                        )
                except sqlite3.DatabaseError:
                    if use_immutable:
                        # Fallback to standard mode=ro if immutable=1 hit a concurrent write/checkpoint
                        use_immutable = False
                        max_id, window_end, rows, _ = self._fetch_batch_once(
                            resolved_db,
                            use_immutable=False,
                            last_id=cur_last_id,
                            cold_cutoff_sec=cold_cutoff_sec,
                        )
                    else:
                        raise

                used_mode = "immutable_ro" if use_immutable else "wal_ro_short"

                if max_id < cur_last_id:
                    self._state = self._empty_state()
                    self._state["db_id"] = db_id
                    self._state["db_dev"] = st_dev
                    self._state["db_inode"] = st_ino
                    self._rebuild_indices()
                    cur_last_id = 0
                    state_dirty = True

                if rows:
                    self._ingest_rows(rows)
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

            self._state["wal_mode_used"] = used_mode
            self._state["last_scan_ts"] = round(time.time(), 3)
            self._state["last_error"] = ""
            if ingested_any or state_dirty:
                self._prune_spans(int(time.time() * 1000))
                self._save_cache()
        except sqlite3.Error as exc:
            self._state["last_error"] = _safe_error_text(exc, prefix="sqlite: ")
            if state_dirty:
                self._save_cache()
        return self.status_summary()

    def _ingest_rows(self, rows: list[tuple[Any, ...]]) -> None:
        active: dict[str, list[dict[str, Any]]] = self._state["active_by_thread"]
        pending_meta: dict[str, dict[str, Any]] = self._state["pending_meta_by_thread"]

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
                    meta = pending_meta.pop(tid, None) or {}
                    if not isinstance(meta, dict) or ts_ms - _safe_int(meta.get("ts_ms"), 0) > 15_000:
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
                    continue

                if 'last_model_response_id="' in body:
                    m_resp = _RE_LAST_RESP_ID.search(body)
                    if m_resp:
                        resp_id = _clean_str(m_resp.group(1), 96)
                        sp = None
                        if tid and tid in active and active[tid]:
                            # Pop the oldest open span in this thread (FIFO matches turn completion order)
                            sp = active[tid].pop(0)
                            if not active[tid]:
                                active.pop(tid, None)
                        elif not tid:
                            # Bind only when uniquely matching a single active thread's recent span (<= 15s)
                            cands = []
                            for k, vlist in active.items():
                                if len(vlist) == 1:
                                    v = vlist[0]
                                    ref_t = _safe_int(v.get("last_item_done_ms") or v.get("send_ms"), 0)
                                    if 0 <= ts_ms - ref_t <= 15_000:
                                        cands.append((k, v))
                            if len(cands) == 1:
                                k, sp = cands[0]
                                active.pop(k, None)
                        if sp is not None:
                            sp["resp_id"] = resp_id
                            sp["done_ms"] = ts_ms
                            self._commit_span(sp)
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
                    if sp is None:
                        sp = vlist[-1]
                    if ts_ms - _safe_int(sp.get("send_ms"), 0) > 600_000:
                        continue
                    if sp["first_item_ms"] is None:
                        sp["first_item_ms"] = ts_ms
                        sp["first_item_type"] = itype
                    if itype == "message" and sp["first_msg_ms"] is None:
                        sp["first_msg_ms"] = ts_ms
                    if itype == "reasoning" and iid:
                        ranges = sp.setdefault("reasoning_ranges", {})
                        cur_pair = ranges.get(iid)
                        if not isinstance(cur_pair, list) or len(cur_pair) != 2:
                            ranges[iid] = [ts_ms, ts_ms]
                        else:
                            if ts_ms < cur_pair[0]:
                                cur_pair[0] = ts_ms
                            if ts_ms > cur_pair[1]:
                                cur_pair[1] = ts_ms
                    if iid and iid not in sp["item_ids"] and len(sp["item_ids"]) < 32:
                        sp["item_ids"].append(iid)
                    sp["last_item_done_ms"] = ts_ms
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

    def lookup_with_id(
        self,
        *,
        item_ids: list[str],
        response_id: str,
        thread_id: str,
        end_ms: int,
        consumed_spans: set[int] | None = None,
        allow_ts_fallback: bool = True,
    ) -> tuple[dict[str, Any] | None, int | None]:
        self._load_cache()
        if self._state.get("wal_mode_used") == "missing":
            return None, None
        spans = self._state["spans"]
        used = consumed_spans if consumed_spans is not None else set()

        # 1. Exact item_id match (highest precision: globally unique rs_/msg_/ctc_/fc_ IDs)
        for iid in item_ids:
            idx = self._item_index.get(iid)
            if idx is not None and 0 <= idx < len(spans) and idx not in used:
                return spans[idx], idx

        # 2. Check active unclosed spans by item_id (live in-flight turns)
        active = self._state.get("active_by_thread") or {}
        if thread_id and thread_id in active:
            vlist = active[thread_id]
            if isinstance(vlist, list):
                for a_idx, asp in enumerate(vlist):
                    if not isinstance(asp, dict):
                        continue
                    active_key = -(a_idx + 1) - (hash(thread_id) & 0xFFFF) * 16
                    if active_key in used:
                        continue
                    asp_items = set(asp.get("item_ids") or ())
                    if any(iid in asp_items for iid in item_ids):
                        return asp, active_key

        # 3. Exact response_id match
        if response_id:
            idx = self._resp_index.get(response_id)
            if idx is not None and 0 <= idx < len(spans) and idx not in used:
                return spans[idx], idx

        # 4. Same thread_id + nearest valid end/done timestamp within ±3.5s
        if allow_ts_fallback and thread_id and thread_id in self._thread_index:
            best = None
            best_idx = None
            best_diff = 3501
            for idx in self._thread_index[thread_id]:
                if idx in used or not (0 <= idx < len(spans)):
                    continue
                sp = spans[idx]
                sp_rid = str(sp.get("resp_id") or "")
                # Never steal a span whose known response_id contradicts this record's response_id
                if response_id and sp_rid and sp_rid != response_id:
                    continue
                s_ms = _safe_finite_int(sp.get("send_ms"))
                if s_ms is not None and s_ms > end_ms:
                    continue
                ref = sp.get("done_ms") or sp.get("last_item_done_ms") or sp.get("first_item_ms")
                if ref is None:
                    continue
                diff = abs(end_ms - _safe_int(ref, 0))
                if diff < best_diff:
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


def _extract_safe_quota_bucket(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    used = _safe_float(raw.get("used_percent"), -1.0)
    if used < 0:
        return None
    return {
        "used_percent": max(0.0, min(100.0, used)),
        "window_minutes": max(0, _safe_int(raw.get("window_minutes"), 0)),
        "resets_at": max(0, _safe_int(raw.get("resets_at"), 0)),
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
    m = _RE_UUID_IN_STEM.search(path.stem)
    return m.group(1) if m else _clean_str(path.stem, 96)


def parse_rollout_file(path: Path) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Parse one Codex rollout-*.jsonl strictly extracting metering & timing metadata (ZERO text).

    Returns (records, quotas_by_limit_id).
    Collects authoritative `token_usage_record` events and legacy `event_msg:token_count` fallback
    events in separate buckets so mixed ordering or empty `response_id` can never double-count turns.
    """
    tur_records: list[dict[str, Any]] = []
    tc_records: list[dict[str, Any]] = []
    quotas_by_id: dict[str, dict[str, Any]] = {}

    fallback_tid = _default_thread_id_from_path(path)
    thread_id = ""
    originator = "Codex"
    cur_model = ""
    cur_effort = ""
    cur_tier = ""

    # Separate turn accumulators for authoritative `token_usage_record` vs fallback `token_count`
    def _new_accum() -> dict[str, Any]:
        return {
            "prev_boundary_ms": None,
            "prev_boundary_kind": "",
            "pending_next_boundary_ms": None,
            "pending_next_boundary_kind": "",
            "item_ids": [],
            "first_item_ms": None,
            "first_item_type": "",
            "first_msg_ms": None,
            "reasoning_ms": 0,
            "seen_reasoning_iids": set(),
            "has_tool_call": False,
            "has_message": False,
            "last_item_done_ms": None,
        }

    tur_acc = _new_accum()
    tc_acc = _new_accum()

    def _reset_turn_items(acc: dict[str, Any]) -> None:
        acc["item_ids"] = []
        acc["first_item_ms"] = None
        acc["first_item_type"] = ""
        acc["first_msg_ms"] = None
        acc["reasoning_ms"] = 0
        acc["seen_reasoning_iids"] = set()
        acc["has_tool_call"] = False
        acc["has_message"] = False
        acc["last_item_done_ms"] = None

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
            # If the turn's tool call has not yet been flushed by a usage record, defer boundary shift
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

    seen_resp_ids: set[str] = set()
    tur_step_seq = 0
    tc_step_seq = 0
    tc_prev_total_tokens = 0
    tc_prev_totals: dict[str, int] | None = None

    try:
        fh = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return [], {}

    with fh:
        for line in fh:
            line = line.strip()
            if not line or line[0] != "{":
                continue
            try:
                obj = json.loads(line)
            except (json.JSONDecodeError, ValueError):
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
                sid = _clean_str(payload.get("id") or payload.get("session_id") or "", 96).strip()
                if sid:
                    thread_id = sid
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

            if ev_type == "event_msg" and ptype == "task_started":
                sa = _safe_float(payload.get("started_at"), -1.0)
                if sa > 1e12:
                    b_ms = int(round(sa))
                elif sa > 1e9:
                    b_ms = int(round(sa * 1000))
                else:
                    b_ms = ts_ms
                _set_boundary(b_ms, "task_started", clear_items=True)
                continue

            if ev_type == "response_item":
                ptype_s = str(ptype or "")
                iid = _clean_str(payload.get("id") or payload.get("call_id") or "", 96).strip()
                if ptype_s == "message":
                    role = str(payload.get("role") or "").lower()
                    if role == "user":
                        _set_boundary(ts_ms, "user_msg", clear_items=True)
                    elif role == "assistant":
                        for acc in (tur_acc, tc_acc):
                            acc["has_message"] = True
                            if iid:
                                acc["item_ids"].append(iid)
                            if ts_ms is not None:
                                acc["last_item_done_ms"] = ts_ms
                elif ptype_s == "reasoning":
                    for acc in (tur_acc, tc_acc):
                        if iid:
                            acc["item_ids"].append(iid)
                        if ts_ms is not None:
                            acc["last_item_done_ms"] = ts_ms
                elif ptype_s.endswith("_call"):
                    for acc in (tur_acc, tc_acc):
                        acc["has_tool_call"] = True
                        if iid:
                            acc["item_ids"].append(iid)
                        if ts_ms is not None:
                            acc["last_item_done_ms"] = ts_ms
                elif ptype_s.endswith("_call_output"):
                    _on_tool_output(ts_ms, ptype_s)
                continue

            if ev_type == "event_msg" and ptype == "item_completed":
                item = payload.get("item")
                if isinstance(item, dict):
                    itype = str(item.get("type") or "")
                    iid = _clean_str(item.get("id") or item.get("call_id") or "", 96).strip()
                    s_i = _safe_finite_int(payload.get("started_at_ms"))
                    c_i = _safe_finite_int(payload.get("completed_at_ms"))
                    if itype == "UserMessage":
                        b_ms = c_i if (c_i is not None and c_i > 0) else ts_ms
                        _set_boundary(b_ms, "user_msg", clear_items=True)
                    elif itype in ("Reasoning", "AgentMessage", "Message"):
                        norm_it = "reasoning" if itype == "Reasoning" else "message"
                        for acc in (tur_acc, tc_acc):
                            if iid:
                                acc["item_ids"].append(iid)
                            if norm_it == "message":
                                acc["has_message"] = True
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
                            if c_i is not None and c_i > 0:
                                acc["last_item_done_ms"] = c_i
                    elif itype == "CommandExecution":
                        b_ms = c_i if (c_i is not None and c_i > 0) else ts_ms
                        if b_ms is not None:
                            _on_tool_output(b_ms, "command_execution")
                continue

            if ev_type == "event_msg" and ptype == "token_count":
                rl = payload.get("rate_limits")
                if isinstance(rl, dict) and ts_ms is not None:
                    prim = _extract_safe_quota_bucket(rl.get("primary"))
                    sec = _extract_safe_quota_bucket(rl.get("secondary"))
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
                # Collect legacy token_count fallback independently (only returned if 0 token_usage_record in file)
                info = payload.get("info")
                if isinstance(info, dict) and ts_ms is not None:
                    tot_u = info.get("total_token_usage")
                    last_u = info.get("last_token_usage")
                    tot_tok = _safe_int(tot_u.get("total_tokens"), 0) if isinstance(tot_u, dict) else 0
                    # Handle compaction/rollback where cumulative total_tokens resets downward
                    if tot_tok > 0 and tot_tok < tc_prev_total_tokens:
                        tc_prev_total_tokens = 0
                        tc_prev_totals = None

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
                        emit_tc = (inp > 0 or out_t > 0)
                    elif isinstance(tot_u, dict) and tot_tok > tc_prev_total_tokens:
                        # Fallback delta computation if last_token_usage omitted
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
                                item_ids=list(dict.fromkeys(tc_acc["item_ids"])),
                            )
                        )
                        _consume_turn_end(tc_acc, ts_ms)
                continue

            if ev_type == "token_usage_record" and ts_ms is not None:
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
                rec_tier = _sanitize_tier(payload.get("service_tier")) or cur_tier
                rec_effort = _sanitize_effort(payload.get("effort")) or cur_effort
                inp = _safe_int(usage.get("input_tokens"), 0)
                cr = _safe_int(usage.get("cached_input_tokens"), 0)
                cw = _safe_int(usage.get("cache_write_input_tokens"), 0)
                out_t = _safe_int(usage.get("output_tokens"), 0)
                reas_t = _safe_int(usage.get("reasoning_output_tokens"), 0)
                if inp <= 0 and out_t <= 0:
                    continue
                tur_step_seq += 1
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
                        first_item_ms=tur_acc["first_item_ms"],
                        first_item_type=tur_acc["first_item_type"],
                        first_msg_ms=tur_acc["first_msg_ms"],
                        reasoning_ms=tur_acc["reasoning_ms"],
                        last_item_done_ms=tur_acc["last_item_done_ms"],
                        has_tool_call=tur_acc["has_tool_call"],
                        has_message=tur_acc["has_message"],
                        item_ids=list(dict.fromkeys(tur_acc["item_ids"])),
                    )
                )
                _consume_turn_end(tur_acc, ts_ms)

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
) -> dict[str, Any]:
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
        "item_ids": [x for x in item_ids if isinstance(x, str) and x][:24],
    }


def enrich_record(raw: dict[str, Any], sq_span: dict[str, Any] | None) -> dict[str, Any]:
    """Compute final TTFT, thinking duration, decode time, speed, and cost with strict invariants."""
    ts_ms = _safe_int(raw.get("ts_ms"), 0)
    dt_local = _safe_local_dt_from_ms(ts_ms)
    out_t = max(0, _safe_int(raw.get("output"), 0))
    reas_t = max(0, min(out_t, _safe_int(raw.get("reasoning_tokens"), 0)))
    ans_t = max(0, out_t - reas_t)
    inp_total = max(0, _safe_int(raw.get("input_total"), 0))
    cr = max(0, min(inp_total, _safe_int(raw.get("cache_read"), 0)))
    cw = max(0, _safe_int(raw.get("cache_write"), 0))
    uncached_in = max(0, inp_total - cr)

    service_tier = _sanitize_tier(raw.get("service_tier") or "")
    effort = _sanitize_effort(raw.get("effort") or "")
    send_ms: int | None = None
    first_item_ms: int | None = None
    first_item_type = ""
    first_msg_ms: int | None = None
    thinking_ms = 0
    done_ms = ts_ms
    timing_source = "none"

    # Candidate 1: SQLite exact telemetry (mutually exclusive — never bleeds partial fields into rollout!)
    if isinstance(sq_span, dict) and sq_span.get("send_ms") is not None:
        s_ms = _safe_finite_int(sq_span.get("send_ms"))
        if s_ms is not None and 0 <= ts_ms - s_ms <= 1_200_000:
            sq_tier = _sanitize_tier(sq_span.get("service_tier") or "")
            if sq_tier:
                service_tier = sq_tier
            if not effort:
                effort = _sanitize_effort(sq_span.get("effort") or "")

            f_ms = _safe_finite_int(sq_span.get("first_item_ms"))
            done_cands = [
                iv
                for iv in (
                    _safe_finite_int(sq_span.get("exec_ms")),
                    _safe_finite_int(sq_span.get("last_item_done_ms")),
                    _safe_finite_int(sq_span.get("done_ms")),
                    _safe_finite_int(raw.get("rollout_last_item_done_ms")),
                )
                if iv is not None and s_ms <= iv <= ts_ms + 2000
            ]
            sq_done = min(ts_ms, max(done_cands)) if done_cands else ts_ms
            # If non-exec tool call only recorded item-added timestamp (sq_done == f_ms < ts_ms), use ts_ms!
            if f_ms is not None and sq_done <= f_ms and ts_ms > f_ms:
                sq_done = ts_ms

            if f_ms is not None and s_ms <= f_ms <= sq_done + 500:
                send_ms = s_ms
                done_ms = sq_done
                first_item_ms = f_ms
                first_item_type = _clean_str(sq_span.get("first_item_type") or "", 32)
                fm_ms = _safe_finite_int(sq_span.get("first_msg_ms"))
                if fm_ms is not None and s_ms <= fm_ms <= done_ms + 500:
                    first_msg_ms = fm_ms
                thinking_ms = max(0, _safe_int(sq_span.get("reasoning_ms"), 0))
                timing_source = "sqlite_log"

    # Candidate 2: Rollout plaintext fallback (only used when SQLite exact span unavailable)
    if timing_source == "none":
        prev_b = _safe_finite_int(raw.get("prev_boundary_ms"))
        rf_ms = _safe_finite_int(raw.get("rollout_first_item_ms"))
        # Tighten idle guard when boundary came from previous turn rather than explicit user/tool event
        max_gap = 180_000 if raw.get("prev_boundary_kind") == "prev_turn" else 600_000
        if prev_b is not None and 0 < ts_ms - prev_b <= max_gap:
            send_ms = prev_b
            done_ms = ts_ms
            d_cand = _safe_finite_int(raw.get("rollout_last_item_done_ms"))
            if d_cand is not None and prev_b <= d_cand <= ts_ms:
                done_ms = d_cand
            if rf_ms is not None and prev_b <= rf_ms <= ts_ms:
                first_item_ms = rf_ms
                first_item_type = _clean_str(raw.get("rollout_first_item_type") or "", 32)
                timing_source = "rollout"
            rm_ms = _safe_finite_int(raw.get("rollout_first_msg_ms"))
            if rm_ms is not None and prev_b <= rm_ms <= ts_ms:
                first_msg_ms = rm_ms
            thinking_ms = max(0, _safe_int(raw.get("rollout_reasoning_ms"), 0))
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

    # Decode speed calculation with short-tail, tool-only, and sanity-cap guards
    if out_t > 0 and duration_ms > 0:
        if ttft_ms > 0 and duration_ms > ttft_ms:
            decode_ms = duration_ms - ttft_ms
            if decode_ms >= 400 and out_t >= 12:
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
    model_name = _clean_str(raw.get("model") or "unknown", 128)
    raw_model = _clean_str(raw.get("raw_model") or model_name, 128)
    cost = estimate_cost(model_name, inp_total, cr, cw, out_t, service_tier=service_tier)
    cache_hit = round(cr / inp_total, 4) if inp_total > 0 else 0.0

    # Local thread ID preserved for session grouping inside this loopback-only plugin
    tid = _clean_str(raw.get("thread_id") or "", 96)
    return {
        "session_id": tid,
        "step": _safe_int(raw.get("step"), 0),
        "response_id": _clean_str(raw.get("response_id") or "", 96),
        "ts": round(ts_ms / 1000.0, 3),
        "ts_ms": ts_ms,
        "time": dt_local.isoformat(timespec="seconds"),
        "day": dt_local.strftime("%Y-%m-%d"),
        "model": model_name,
        "raw_model": raw_model,
        "effort": effort,
        "service_tier": service_tier,
        "originator": _clean_str(raw.get("originator") or "Codex", 64),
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


def _relative_cache_key(path: Path, codex_home: Path) -> str:
    """Key rollout cache without storing $HOME or OS usernames on disk."""
    try:
        rel = path.resolve().relative_to(codex_home.resolve())
        return rel.as_posix()
    except (OSError, ValueError):
        return "ext:" + hashlib.sha256(str(path).encode("utf-8", "replace")).hexdigest()[:24]


def _is_valid_cached_raw_record(rec: Any) -> bool:
    return (
        isinstance(rec, dict)
        and isinstance(rec.get("ts_ms"), int)
        and isinstance(rec.get("model"), str)
        and isinstance(rec.get("output"), int)
        and isinstance(rec.get("input_total"), int)
    )


class CodexUsageStore:
    """Incremental file-cached read-only store for Codex sessions + WAL-safe logs_<N>.sqlite."""

    def __init__(self) -> None:
        self._file_cache_path = _cache_dir() / f"rollout-cache-v{CACHE_VERSION}.json"
        self._file_entries: dict[str, dict[str, Any]] = {}
        self._loaded_disk = False
        self._cache_gen = 0
        self._enriched_key: tuple[Any, ...] | None = None
        self._enriched_cache: tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]] | None = None
        self._sqlite_store = SqliteTimingStore()

    def _load_disk_cache(self) -> None:
        if self._loaded_disk:
            return
        self._loaded_disk = True
        _cleanup_stale_tmp_files(self._file_cache_path.parent)
        try:
            if self._file_cache_path.is_file():
                raw = json.loads(self._file_cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and raw.get("version") == CACHE_VERSION and isinstance(raw.get("files"), dict):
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
                {"version": CACHE_VERSION, "files": self._file_entries},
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
            bucket: list[Path] = []
            try:
                for p in root.rglob("*.jsonl"):
                    if p.is_file():
                        bucket.append(p)
            except OSError:
                continue
            bucket.sort(key=lambda p: str(p))
            found.extend(bucket)
        return found

    def load(self, settings: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any]]:
        self._load_disk_cache()
        codex_home = _codex_home()
        use_sqlite = bool(settings.get("use_logs_sqlite", True))
        include_archived = bool(settings.get("include_archived", False))
        tz_sig = _current_tz_sig()

        files = self._discover_rollout_files(codex_home, include_archived)
        active_keys: set[str] = set()
        dirty = False
        raw_records: list[dict[str, Any]] = []
        merged_quotas: dict[str, dict[str, Any]] = {}

        for p in files:
            key = _relative_cache_key(p, codex_home)
            active_keys.add(key)
            try:
                st = p.stat()
                sig = f"{st.st_size}:{st.st_mtime_ns}"
            except OSError:
                continue
            cached = self._file_entries.get(key)
            if cached and cached.get("sig") == sig:
                recs = cached.get("records") or []
                qmap = cached.get("quotas") or {}
            else:
                recs, qmap = parse_rollout_file(p)
                self._file_entries[key] = {"sig": sig, "records": recs, "quotas": qmap}
                dirty = True
            raw_records.extend(recs)
            if isinstance(qmap, dict):
                for lid, qv in qmap.items():
                    if not isinstance(qv, dict):
                        continue
                    prev_q = merged_quotas.get(lid)
                    if prev_q is None or _safe_int(qv.get("ts_ms"), 0) > _safe_int(prev_q.get("ts_ms"), 0):
                        merged_quotas[lid] = qv

        # Evict only files that actually disappeared from disk (keep archived cache warm when toggled off!)
        for dead in list(self._file_entries.keys()):
            if dead in active_keys:
                continue
            if not include_archived and dead.startswith("archived_sessions/"):
                if (codex_home / dead).is_file():
                    continue
            self._file_entries.pop(dead, None)
            dirty = True

        if dirty:
            self._cache_gen += 1
            self._save_disk_cache()

        sqlite_status = (
            self._sqlite_store.sync_incremental(codex_home)
            if use_sqlite
            else {"mode": "disabled", "spans_cached": 0, "last_id": 0, "last_scan_ts": 0.0, "last_error": ""}
        )

        # Pick primary quota: prefer "codex" bucket if available, else newest non-empty bucket
        latest_quota: dict[str, Any] | None = merged_quotas.get("codex")
        if latest_quota is None and merged_quotas:
            latest_quota = max(merged_quotas.values(), key=lambda x: _safe_int(x.get("ts_ms"), 0))

        memo_key = (
            self._cache_gen,
            str(codex_home),
            include_archived,
            len(files),
            use_sqlite,
            sqlite_status.get("mode"),
            sqlite_status.get("last_id"),
            sqlite_status.get("spans_cached"),
            tz_sig,
        )
        if self._enriched_key == memo_key and self._enriched_cache is not None:
            cached_recs, _cached_qmap, cached_meta = self._enriched_cache
            return cached_recs, latest_quota, {**cached_meta, "sqlite": sqlite_status}

        # Deduplicate across files (by response_id when present, else deterministic content-free fingerprint)
        unique_raws: list[dict[str, Any]] = []
        seen_rids: set[str] = set()
        seen_fps: set[tuple[str, int, int, int]] = set()
        for raw in raw_records:
            rid = str(raw.get("response_id") or "")
            if rid:
                if rid in seen_rids:
                    continue
                seen_rids.add(rid)
            else:
                fp = (
                    str(raw.get("thread_id") or ""),
                    _safe_int(raw.get("ts_ms"), 0),
                    _safe_int(raw.get("input_total"), 0),
                    _safe_int(raw.get("output"), 0),
                )
                if fp in seen_fps:
                    continue
                seen_fps.add(fp)
            unique_raws.append(raw)

        # Two-pass SQLite span join with exclusive span consumption so nearby turns never collide
        matched_spans: list[dict[str, Any] | None] = [None] * len(unique_raws)
        consumed_spans: set[int] = set()
        if use_sqlite and sqlite_status.get("mode") != "missing":
            # Pass 1: exact item_id / active item_id / response_id matches
            for idx, raw in enumerate(unique_raws):
                sp, sid = self._sqlite_store.lookup_with_id(
                    item_ids=raw.get("item_ids") or [],
                    response_id=str(raw.get("response_id") or ""),
                    thread_id=str(raw.get("thread_id") or ""),
                    end_ms=_safe_int(raw.get("ts_ms"), 0),
                    consumed_spans=consumed_spans,
                    allow_ts_fallback=False,
                )
                if sp is not None:
                    matched_spans[idx] = sp
                    if sid is not None:
                        consumed_spans.add(sid)
            # Pass 2: timestamp fallback (±3.5s) strictly among unconsumed spans
            for idx, raw in enumerate(unique_raws):
                if matched_spans[idx] is not None:
                    continue
                sp, sid = self._sqlite_store.lookup_with_id(
                    item_ids=[],
                    response_id=str(raw.get("response_id") or ""),
                    thread_id=str(raw.get("thread_id") or ""),
                    end_ms=_safe_int(raw.get("ts_ms"), 0),
                    consumed_spans=consumed_spans,
                    allow_ts_fallback=True,
                )
                if sp is not None:
                    matched_spans[idx] = sp
                    if sid is not None:
                        consumed_spans.add(sid)

        deduped = [enrich_record(raw, matched_spans[i]) for i, raw in enumerate(unique_raws)]
        deduped.sort(key=lambda r: (r["ts_ms"], r["step"]))
        meta = {
            "files": len(files),
            "codex_home_exists": codex_home.is_dir(),
            "sqlite": sqlite_status,
        }
        self._enriched_key = memo_key
        self._enriched_cache = (deduped, merged_quotas, meta)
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
                    hay = (
                        f"{r['model']} {r['raw_model']} {r['effort']} {r['service_tier']} "
                        f"{r['session_id']} {r['timing_source']} {r['first_item_type']} {r['call_kind']}"
                    ).lower()
                    if q_filter not in hay:
                        continue
                filtered.append(r)
        else:
            filtered = req_desc

        safe_limit = max(1, min(2000, _safe_int(limit, 250)))
        safe_offset = max(0, _safe_int(offset, 0))
        page_slice = filtered[safe_offset : safe_offset + safe_limit]

        quota_out = None
        if settings.get("show_quota", True) and latest_quota:
            quota_out = _format_quota(latest_quota, now_sec=now_local.timestamp())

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

    eff_models = list(model_order)
    model_idx = {name: i for i, name in enumerate(eff_models)}
    for r in selected_asc:
        m = r["model"]
        if m not in model_idx:
            model_idx[m] = len(eff_models)
            eff_models.append(m)

    n_raw = len(selected_asc)
    first_ms = selected_asc[0]["ts_ms"]
    last_ms = selected_asc[-1]["ts_ms"]

    if n_raw > SERIES_BUCKET_THRESHOLD:
        span_ms = max(60_000.0, float(max(0, last_ms - first_ms)))
        slot_ms = max(60_000.0, span_ms / float(SERIES_TARGET_TIME_SLOTS))
        buckets: dict[tuple[int, int], dict[str, Any]] = {}
        for r in selected_asc:
            b_idx = int(max(0, r["ts_ms"] - first_ms) // slot_ms) if last_ms > first_ms else 0
            mi = model_idx[r["model"]]
            key = (b_idx, mi)
            s = buckets.get(key)
            if s is None:
                s = {
                    "ts_ms": r["ts_ms"], "mi": mi, "rc": 0, "tok": 0,
                    "cost": 0.0, "cost_known": 0,
                    "tf_s": 0, "tf_n": 0, "ta_s": 0, "ta_n": 0,
                    "th_s": 0, "th_n": 0, "dur_s": 0, "dur_n": 0,
                    "dec_tok": 0, "dec_ms": 0, "cr": 0, "inp": 0,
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
            if r["speed_kind"] == "decode" and r["decode_ms"] > 0:
                s["dec_tok"] += r["output"]
                s["dec_ms"] += r["decode_ms"]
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
            sp_a.append(round(s["dec_tok"] / (s["dec_ms"] / 1000.0)) if s["dec_ms"] > 0 else 0)
            ch_a.append(round(s["cr"] * 10_000 / s["inp"]) if s["inp"] > 0 else -1)
            rc_a.append(s["rc"])
        return {
            "mode": "per_request",
            "bucketed": True,
            "raw_count": n_raw,
            "models": eff_models,
            "t0": t0,
            "count": len(ordered),
            "dt": dt_a, "m": m_a, "tok": tok_a, "cost": cost_a,
            "tf": tf_a, "ta": ta_a, "th": th_a, "dur": dur_a,
            "sp": sp_a, "ch": ch_a, "rc": rc_a,
        }

    t0 = first_ms
    prev = t0
    dt_a, m_a, tok_a, cost_a, tf_a, ta_a, th_a, dur_a, sp_a, ch_a, rc_a = (
        [], [], [], [], [], [], [], [], [], [], []
    )
    for r in selected_asc:
        d = max(0, r["ts_ms"] - prev)
        prev += d
        dt_a.append(d)
        m_a.append(model_idx[r["model"]])
        tok_a.append(r["tokens"])
        cost_a.append(round(r["cost"] * 100_000) if r["cost"] is not None else -1)
        tf_a.append(r["ttft_ms"])
        ta_a.append(r["tt_answer_ms"])
        th_a.append(r["thinking_ms"])
        dur_a.append(r["duration_ms"])
        sp_a.append(round(r["speed"]) if r["speed_kind"] == "decode" else 0)
        ch_a.append(round(r["cache_hit"] * 10_000) if r["input_total"] > 0 else -1)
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


def _build_heatmap(all_records: list[dict[str, Any]], now_local: datetime) -> dict[str, Any]:
    # Align 12-week calendar cleanly to full Sunday-ending or today-ending 84 days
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
        win_label = "weekly" if win_m >= 10000 else ("5h" if 240 <= win_m <= 360 else (f"{win_m}m" if win_m > 0 else key))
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
    store = CodexUsageStore()
    stdin_buf = sys.stdin.buffer
    while True:
        try:
            raw_line = stdin_buf.readline(MAX_WORKER_STDIN_BYTES + 1)
        except OSError:
            return
        if not raw_line:
            return
        if len(raw_line) > MAX_WORKER_STDIN_BYTES and not raw_line.endswith(b"\n"):
            # Drain remainder of oversized line so framing stays synchronized
            while True:
                chunk = stdin_buf.readline(MAX_WORKER_STDIN_BYTES)
                if not chunk or chunk.endswith(b"\n"):
                    break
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
                    limit=_safe_int(req.get("limit"), 250),
                    offset=_safe_int(req.get("offset"), 0),
                )
                out = {"id": req_id, "ok": True, "data": data}
            elif cmd == "get_settings":
                out = {"id": req_id, "ok": True, "data": load_ui_settings()}
            elif cmd == "save_settings":
                raw_patch = req.get("settings")
                if raw_patch is not None and not isinstance(raw_patch, dict):
                    raise ValueError("invalid settings object")
                saved = save_ui_settings(raw_patch, reset=(req.get("reset") is True))
                out = {"id": req_id, "ok": True, "data": saved}
            else:
                safe_cmd = _clean_str(cmd, 32)
                out = {"id": req_id, "ok": False, "error": f"unknown command: {safe_cmd}"}
        except Exception as exc:
            out = {"id": req_id, "ok": False, "error": _safe_error_text(exc)}
        if not _write_ipc_line(out):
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
        print(json.dumps(_sanitize_json_obj(report), ensure_ascii=False, indent=2, allow_nan=False))
        return

    tot = report["totals"]
    print(f"Codex GPT Telemetry ({report['period']}) · {report['files']} session files · SQLite={report['sqlite']['mode']}")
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

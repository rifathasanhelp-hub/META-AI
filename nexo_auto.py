from __future__ import annotations

import argparse
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
import sys
import threading
import time
from typing import Any

# Prefer standard `requests` for NEXO REST API (lighter on Android/Termux);
# fall back to `curl_cffi.requests` if `requests` is not installed.
try:
    import requests as _http_requests
    _HTTP_BACKEND = "requests"
except ImportError:
    try:
        from curl_cffi import requests as _http_requests  # type: ignore[no-redef]
        _HTTP_BACKEND = "curl_cffi"
    except ImportError:
        _http_requests = None
        _HTTP_BACKEND = "none"

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(env_path: Path) -> None:
    """Minimal dependency-free .env loader (env vars already set take priority)."""
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, val)
    except Exception:
        pass


_load_dotenv(BASE_DIR / ".env")


def _env_int(name: str, default: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# Import StellaBloksClient lazily/safely so NEXO read-only CLI commands work
# standalone on Termux/PC even when stella_client.py is not yet present.
try:
    from stella_client import (
        DEFAULT_INIT_PROXY_FILE,
        DEFAULT_LAST_PROXY_FILE,
        StellaBloksClient,
        _proxy_label,
        generate_unique_password,
        generate_unique_username,
        pick_proxy,
        resolve_country_iso2,
        rewrite_proxy_country,
    )
    _STELLA_AVAILABLE = True
    _STELLA_IMPORT_ERR: Exception | None = None
except Exception as _stella_exc:
    _STELLA_AVAILABLE = False
    _STELLA_IMPORT_ERR = _stella_exc
    DEFAULT_INIT_PROXY_FILE = BASE_DIR / "init_proxy.txt"
    DEFAULT_LAST_PROXY_FILE = BASE_DIR / "last_proxy.txt"
    StellaBloksClient = None  # type: ignore[assignment,misc]

    def _proxy_label(proxy: str | None) -> str:
        return proxy or "direct"

    def generate_unique_password() -> str:
        raise RuntimeError(f"stella_client.py is required: {_STELLA_IMPORT_ERR}")

    def generate_unique_username() -> str:
        raise RuntimeError(f"stella_client.py is required: {_STELLA_IMPORT_ERR}")

    def pick_proxy(_path: Any) -> str | None:
        raise RuntimeError(f"stella_client.py is required: {_STELLA_IMPORT_ERR}")

    def resolve_country_iso2(_phone: str, _country: str | None = None) -> str | None:
        return None

    def rewrite_proxy_country(proxy: str | None, _iso2: str) -> str | None:
        return proxy


# ==================== NEXO REST API v1.0 CONFIG ====================
NEXO_BASE_URL = os.getenv("NEXO_BASE_URL", "https://nexaotpservice.us.ci/api/v1").rstrip("/")
DEFAULT_NEXO_KEY_FILE = BASE_DIR / "nexo_api_key.txt"

DEFAULT_LOG_FILE = BASE_DIR / "nexo_accounts.jsonl"
DEFAULT_SESSIONS_DIR = BASE_DIR / "sessions"
DEFAULT_RANGES_CACHE = BASE_DIR / "nexo_ranges.json"
DEFAULT_WORKING_RANGES = BASE_DIR / "working_ranges.txt"
DEFAULT_RANGECHECK_LOG = BASE_DIR / "rangecheck_results.jsonl"

# ==================== TELEGRAM CONFIG (Cross-Platform + Env) ====================
TG_API_ID = _env_int("TG_API_ID", 0)
TG_API_HASH = os.getenv("TG_API_HASH", "").strip()
DEFAULT_TG_SESSION = Path(os.getenv("TG_SESSION_1", str(BASE_DIR / "tg_ar.session")))

TG_API_ID_2 = _env_int("TG_API_ID_2", 0)
TG_API_HASH_2 = os.getenv("TG_API_HASH_2", "").strip()
DEFAULT_TG_SESSION_2 = Path(os.getenv("TG_SESSION_2", str(BASE_DIR / "tg_mo_acc2.session")))

MO_BOT_USERNAME = os.getenv("MO_BOT_USERNAME", "MO_Number_OfficialBot")
MO_OTP_GROUP = os.getenv("MO_OTP_GROUP", "MO_OTP_Receive")
MO_DEFAULT_SERVICE = os.getenv("MO_DEFAULT_SERVICE", "কলা বাবা")
MO_DEFAULT_COUNTRY = os.getenv("MO_DEFAULT_COUNTRY", "NIGERIA")
MO_GET_NUMBER_TEXT = "𝙂𝙚𝙩 𝙉𝙪𝙢𝙗𝙚𝙧"

_PRINT_LOCK = threading.Lock()
_FILE_LOCK = threading.Lock()
_USED_PHONES_LOCK = threading.Lock()
_USED_PHONES: set[str] | None = None
_DEFAULT_USED_LOG: Path = DEFAULT_LOG_FILE
_DEFAULT_USED_SESSIONS: Path = DEFAULT_SESSIONS_DIR
_THREAD_LOCAL = threading.local()


class RangeUnavailableError(RuntimeError):
    """Raised when NEXO reports no matching number is in stock (HTTP 409)."""


def _log(msg: str) -> None:
    text = str(msg)
    with _PRINT_LOCK:
        try:
            print(text, flush=True)
        except UnicodeEncodeError:
            print(text.encode("ascii", "replace").decode("ascii"), flush=True)


def _get_http_session() -> Any:
    if _http_requests is None:
        raise RuntimeError("No HTTP client available. Install requests: pip install requests")
    sess = getattr(_THREAD_LOCAL, "http_session", None)
    if sess is None:
        sess = _http_requests.Session()
        _THREAD_LOCAL.http_session = sess
    return sess


def load_nexo_api_key(key_arg: str | None = None, key_file: Path = DEFAULT_NEXO_KEY_FILE) -> str:
    if key_arg and key_arg.strip():
        return key_arg.strip()
    env_key = os.getenv("NEXO_API_KEY", "").strip()
    if env_key:
        return env_key
    if key_file.is_file():
        for line in key_file.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                return s
    raise FileNotFoundError(
        f"NEXO API key not found. Set NEXO_API_KEY in env/.env, pass --nexo-key, or create {key_file}"
    )


def _nexo_headers(api_key: str) -> dict[str, str]:
    return {
        "X-API-Key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _nexo_request(
    method: str,
    path: str,
    api_key: str,
    *,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 20.0,
    retries: int = 3,
) -> dict[str, Any]:
    """Rate-limit-aware HTTP helper for NEXO REST API v1.0 (220 req / 60s)."""
    url = path if path.startswith("http") else f"{NEXO_BASE_URL}/{path.lstrip('/')}"
    sess = _get_http_session()
    last_err: Exception | None = None

    for attempt in range(retries):
        try:
            resp = sess.request(
                method,
                url,
                headers=_nexo_headers(api_key),
                json=json_body,
                params=params,
                timeout=timeout,
            )

            # Respect rate-limit headers proactively
            rem_raw = resp.headers.get("X-RateLimit-Remaining")
            reset_raw = resp.headers.get("X-RateLimit-Reset")
            if resp.status_code == 429:
                retry_raw = resp.headers.get("Retry-After") or reset_raw or "5"
                try:
                    wait_s = max(1.0, float(retry_raw))
                except ValueError:
                    wait_s = 5.0
                _log(f"[NEXO 429] Rate limit hit; waiting {wait_s:.1f}s before retry...")
                time.sleep(wait_s)
                continue

            if rem_raw is not None:
                try:
                    if int(rem_raw) <= 2 and reset_raw:
                        pace_s = min(5.0, max(0.5, float(reset_raw)))
                        time.sleep(pace_s)
                except ValueError:
                    pass

            if resp.status_code == 401:
                raise PermissionError(
                    f"NEXO Unauthorized (401): Check X-API-Key ({resp.text[:160]})"
                )
            if resp.status_code == 403:
                raise PermissionError(
                    f"NEXO Forbidden (403): {resp.text[:200]}"
                )
            if resp.status_code == 409:
                raise RangeUnavailableError(
                    f"No matching number in stock (409): {resp.text[:180]}"
                )
            if resp.status_code == 400:
                raise RuntimeError(f"NEXO Bad Request (400): {resp.text[:200]}")
            if resp.status_code == 404:
                raise RuntimeError(f"NEXO Not Found (404): {resp.text[:200]}")
            if resp.status_code >= 500:
                raise RuntimeError(f"NEXO Server Error (HTTP {resp.status_code}): {resp.text[:200]}")

            if not (200 <= resp.status_code < 300):
                raise RuntimeError(f"NEXO unexpected HTTP {resp.status_code}: {resp.text[:200]}")

            try:
                data = resp.json()
            except ValueError as exc:
                raise RuntimeError(f"NEXO invalid JSON response: {resp.text[:200]}") from exc
            if not isinstance(data, dict):
                raise RuntimeError(f"NEXO unexpected payload type: {type(data).__name__}")
            return data
        except (PermissionError, RangeUnavailableError):
            raise
        except Exception as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.2 * (attempt + 1))

    raise last_err or RuntimeError(f"NEXO request failed: {method} {url}")


# ==================== NEXO ENDPOINT WRAPPERS ====================
def fetch_nexo_ranges(
    api_key: str,
    *,
    service: str | None = None,
    country_filter: str | None = None,
    only_in_stock: bool = True,
    cache_path: Path = DEFAULT_RANGES_CACHE,
    use_cache: bool = False,
) -> list[dict[str, Any]]:
    """Load live ranges from GET /api/v1/liveaccess (deduplicated)."""
    if use_cache and cache_path.is_file():
        raw_list = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        payload = _nexo_request("GET", "/liveaccess", api_key, timeout=25.0)
        raw_list = payload.get("data") or []
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(raw_list, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    svc_l = service.strip().lower() if service and service.strip() else None
    ctry_l = country_filter.strip().lower() if country_filter and country_filter.strip() else None

    seen: dict[str, dict[str, Any]] = {}
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        stock = int(item.get("stock") or 0)
        stock_status = str(item.get("stock_status") or "").strip().lower()
        if only_in_stock and (stock <= 0 or stock_status == "out_of_stock"):
            continue
        svc = str(item.get("service") or "").strip()
        recent_hits = [str(x) for x in (item.get("recent_hits") or [])]
        if svc_l:
            hits_match = any(svc_l in h.lower() for h in recent_hits)
            if svc_l not in svc.lower() and not hits_match:
                continue
        ctry = str(item.get("country") or "").strip()
        ctry_code = str(item.get("country_code") or "").strip()
        if ctry_l and ctry_l not in ctry.lower() and ctry_l != ctry_code.lower():
            continue

        rg = str(item.get("range") or "").strip()
        rg_id = str(item.get("range_id") or "").strip()
        dedup_key = rg_id or rg
        if not dedup_key or dedup_key in seen:
            continue
        seen[dedup_key] = {
            "range_id": rg_id or None,
            "range": rg,
            "country": ctry,
            "country_code": ctry_code,
            "dial_code": str(item.get("dial_code") or "").strip(),
            "service": svc,
            "operator": svc,
            "rate": item.get("rate"),
            "stock": stock,
            "stock_status": item.get("stock_status"),
            "recent_hits": recent_hits,
        }
    return list(seen.values())


def allocate_nexo_number(
    api_key: str,
    *,
    number_range: str | None = None,
    range_id: str | None = None,
    service: str | None = None,
    country: str | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Reserve an exclusive number for 30 minutes via POST /api/v1/numbers/allocate."""
    body: dict[str, Any] = {}
    if range_id:
        body["range_id"] = range_id
    elif number_range:
        body["range"] = number_range
    if service:
        body["service"] = service
    if country:
        body["country"] = country

    res = _nexo_request("POST", "/numbers/allocate", api_key, json_body=body, timeout=timeout)
    d = res.get("data")
    if res.get("success") is False or not isinstance(d, dict):
        msg = res.get("message") or res.get("error") or str(res)
        raise RangeUnavailableError(f"Allocation failed: {msg}")
    raw_phone = d.get("number") or d.get("national_number")
    if not raw_phone:
        raise RangeUnavailableError(f"Allocation returned empty number: {res}")
    phone = str(raw_phone) if str(raw_phone).startswith("+") else f"+{raw_phone}"
    return {
        "phone": phone,
        "national_number": d.get("national_number"),
        "orderId": d.get("id"),
        "range": d.get("range"),
        "country": d.get("country"),
        "operator": d.get("service"),
        "service": d.get("service"),
        "rate": d.get("rate"),
        "expires_at": d.get("expires_at"),
        "raw": res,
    }


def poll_nexo_batch_otps(api_key: str, ids: list[str], timeout: float = 15.0) -> list[dict[str, Any]]:
    """Poll up to 100 allocated number IDs per request via POST /api/v1/numbers/batch-otps."""
    clean_ids = [str(x).strip() for x in ids if str(x).strip()]
    results: list[dict[str, Any]] = []
    for i in range(0, len(clean_ids), 100):
        chunk = clean_ids[i : i + 100]
        res = _nexo_request("POST", "/numbers/batch-otps", api_key, json_body={"ids": chunk}, timeout=timeout)
        rows = res.get("data") or []
        if isinstance(rows, list):
            results.extend(rows)
    return results


def get_nexo_number_otps(api_key: str, allocation_id: str, timeout: float = 15.0) -> dict[str, Any]:
    """Read OTPs for a single allocated number via GET /api/v1/numbers/:id/otps."""
    res = _nexo_request("GET", f"/numbers/{allocation_id}/otps", api_key, timeout=timeout)
    return res.get("data") or {}


def get_nexo_active_numbers(api_key: str, timeout: float = 15.0) -> list[dict[str, Any]]:
    """List currently held active numbers via GET /api/v1/numbers/active."""
    res = _nexo_request("GET", "/numbers/active", api_key, timeout=timeout)
    return res.get("data") or []


def get_nexo_success_otps(
    api_key: str,
    *,
    limit: int = 50,
    since: str | None = None,
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    """List recent successful OTPs via GET /api/v1/success-otp."""
    params: dict[str, Any] = {"limit": max(1, min(200, int(limit)))}
    if since:
        params["since"] = since
    res = _nexo_request("GET", "/success-otp", api_key, params=params, timeout=timeout)
    return res.get("data") or []


def get_nexo_bulk_messages(
    api_key: str,
    *,
    since: str | None = None,
    after_id: str | None = None,
    limit: int = 50,
    order: str = "DESC",
    number: str | None = None,
    numbers: str | list[str] | None = None,
    cli: str | None = None,
    range_code: str | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Fetch bulk number messages via GET /api/v1/bulk-messages."""
    params: dict[str, Any] = {
        "limit": max(1, min(200, int(limit))),
        "order": "ASC" if str(order).upper() == "ASC" else "DESC",
    }
    if since:
        params["since"] = since
    if after_id:
        params["after_id"] = after_id
    if number:
        params["number"] = number
    if numbers:
        params["numbers"] = ",".join(numbers) if isinstance(numbers, list) else str(numbers)
    if cli:
        params["cli"] = cli
    if range_code:
        params["range"] = range_code
    return _nexo_request("GET", "/bulk-messages", api_key, params=params, timeout=timeout)


def get_nexo_balance(api_key: str, timeout: float = 15.0) -> dict[str, Any]:
    """Read wallet balance and stats via GET /api/v1/wallet/balance."""
    res = _nexo_request("GET", "/wallet/balance", api_key, timeout=timeout)
    return res.get("data") or {}


class NexoBatchOtpCache:
    """Thread-safe, memory-bounded batch poller for POST /api/v1/numbers/batch-otps."""

    def __init__(self, api_key: str, min_interval: float = 2.5, max_cache: int = 2000) -> None:
        self.api_key = api_key
        self.min_interval = max(1.0, float(min_interval))
        self.max_cache = max(200, int(max_cache))
        self._lock = threading.Lock()
        self._refresh_in_flight = False
        self._last_fetch = 0.0
        self._pending_ids: set[str] = set()
        self._results: dict[str, dict[str, Any]] = {}

    def register(self, allocation_id: str | None) -> None:
        if not allocation_id:
            return
        oid = str(allocation_id).strip()
        if not oid:
            return
        with self._lock:
            existing = self._results.get(oid)
            if existing and (existing.get("otp") or existing.get("status") == "received"):
                return
            self._pending_ids.add(oid)

    def _prune_locked(self) -> None:
        if len(self._results) <= self.max_cache:
            return
        excess = len(self._results) - (self.max_cache // 2)
        removed = 0
        for key in list(self._results.keys()):
            if key not in self._pending_ids:
                self._results.pop(key, None)
                removed += 1
                if removed >= excess:
                    break

    def refresh_if_stale(self) -> None:
        with self._lock:
            now = time.time()
            if (
                self._refresh_in_flight
                or not self._pending_ids
                or (now - self._last_fetch) < self.min_interval
            ):
                return
            ids = list(self._pending_ids)
            self._refresh_in_flight = True
            self._last_fetch = now

        try:
            rows = poll_nexo_batch_otps(self.api_key, ids, timeout=15.0)
            with self._lock:
                for item in rows:
                    oid = str(item.get("id") or "").strip()
                    if not oid:
                        continue
                    self._results[oid] = item
                    if item.get("otp") or item.get("status") == "received":
                        self._pending_ids.discard(oid)
                self._prune_locked()
        except Exception:
            pass
        finally:
            with self._lock:
                self._refresh_in_flight = False

    def lookup(self, allocation_id: str | None) -> dict[str, Any] | None:
        if not allocation_id:
            return None
        self.refresh_if_stale()
        with self._lock:
            return self._results.get(str(allocation_id).strip())

    def wait_for_otp(
        self,
        allocation_id: str | None,
        timeout: float = 30.0,
        stop_event: threading.Event | None = None,
    ) -> dict[str, Any] | None:
        if not allocation_id:
            return None
        oid = str(allocation_id).strip()
        self.register(oid)
        deadline = time.time() + max(0.0, timeout)
        while True:
            if stop_event and stop_event.is_set():
                return None
            item = self.lookup(oid)
            if item and (item.get("otp") or item.get("status") == "received"):
                return item
            remaining = deadline - time.time()
            if remaining <= 0:
                return None
            sleep_s = min(self.min_interval, max(0.25, remaining))
            if stop_event:
                if stop_event.wait(timeout=sleep_s):
                    return None
            else:
                time.sleep(sleep_s)


# ==================== LOGGING & PHONE DEDUP ====================
def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False)
    with _FILE_LOCK:
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def _load_used_phones(
    log_path: Path | None = None,
    sessions_dir: Path | None = None,
) -> set[str]:
    """Load previously attempted phone numbers from JSONL logs and session files."""
    global _USED_PHONES
    target_log = Path(log_path) if log_path is not None else _DEFAULT_USED_LOG
    target_sess = Path(sessions_dir) if sessions_dir is not None else _DEFAULT_USED_SESSIONS
    with _USED_PHONES_LOCK:
        if _USED_PHONES is not None:
            return set(_USED_PHONES)
        used: set[str] = set()
        if target_log.is_file():
            try:
                for line in target_log.read_text(encoding="utf-8", errors="replace").splitlines():
                    if not line.strip():
                        continue
                    try:
                        rec = json.loads(line)
                        ph = re.sub(r"\D", "", str(rec.get("phone") or ""))
                        if ph:
                            used.add(ph)
                    except Exception:
                        continue
            except Exception:
                pass
        if target_sess.is_dir():
            for fp in target_sess.glob("trial_*.json"):
                digits = re.sub(r"\D", "", fp.stem)
                if digits:
                    used.add(digits)
        _USED_PHONES = used
        return set(_USED_PHONES)


def _mark_phone_used(phone: str) -> None:
    digits = re.sub(r"\D", "", str(phone or ""))
    if not digits:
        return
    with _USED_PHONES_LOCK:
        if _USED_PHONES is not None:
            _USED_PHONES.add(digits)


# ==================== TELEGRAM HELPERS & BOT CLIENT ====================
def _load_tg_string_session(session_path: Path) -> str:
    """Read Telethon .session SQLite without locking concurrent scripts (PC & Termux safe)."""
    if not session_path.is_file():
        raise FileNotFoundError(f"Telegram session not found: {session_path}")
    if session_path.suffix.lower() == ".txt":
        return session_path.read_text(encoding="utf-8").strip()
    uri = f"{session_path.resolve().as_uri()}?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True)
    try:
        row = conn.execute(
            "SELECT dc_id, server_address, port, auth_key FROM sessions LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    if not row or not row[3]:
        raise RuntimeError(f"Invalid Telethon session (missing auth_key): {session_path}")
    dc_id, server_addr, port, auth_key = row
    ip_bytes = ipaddress.ip_address(server_addr).packed
    data = struct.pack(">B", int(dc_id)) + ip_bytes + struct.pack(">H", int(port)) + bytes(auth_key)
    return "1" + base64.urlsafe_b64encode(data).decode("ascii")


def _extract_tg_buttons(msg: Any) -> list[dict[str, Any]]:
    buttons: list[dict[str, Any]] = []
    markup = getattr(msg, "reply_markup", None)
    if not markup or not hasattr(markup, "rows"):
        return buttons
    for row in markup.rows:
        for btn in row.buttons:
            raw_data = getattr(btn, "data", None)
            data_str = raw_data.decode("utf-8", "replace") if isinstance(raw_data, bytes) else raw_data
            buttons.append(
                {
                    "text": str(getattr(btn, "text", "") or ""),
                    "data_bytes": raw_data if isinstance(raw_data, bytes) else None,
                    "data_str": str(data_str or ""),
                    "copy_text": str(getattr(btn, "copy_text", "") or ""),
                    "url": str(getattr(btn, "url", "") or ""),
                }
            )
    return buttons


def _extract_mo_numbers(msg: Any) -> list[str]:
    """Extract normalized international digit strings from @MO_Number_OfficialBot card."""
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        for m in re.finditer(r"(?<!\d)\+?(\d{8,15})(?!\d)", str(raw or "")):
            digits = m.group(1)
            if digits not in seen:
                seen.add(digits)
                found.append(digits)

    for btn in _extract_tg_buttons(msg):
        if btn["copy_text"]:
            _add(btn["copy_text"])
        if btn["text"] and re.fullmatch(r"\+?\d{8,15}", btn["text"].strip()):
            _add(btn["text"])
        if btn["data_str"] and re.fullmatch(r"\+?\d{8,15}", btn["data_str"].strip()):
            _add(btn["data_str"])

    raw_text = str(getattr(msg, "raw_text", None) or getattr(msg, "text", None) or "")
    for line in raw_text.splitlines():
        if re.search(r"(?:\+\d{8,15}|\b\d{9,15}\b)", line):
            _add(line)
    return found


def _phone_matches_masked_token(full_digits: str, token: str) -> bool:
    """Match phone digits against exact or emoji/star masked tokens (e.g. `2347🕸1315`)."""
    full_digits = re.sub(r"\D", "", str(full_digits or ""))
    tok = str(token or "").strip().lstrip("+")
    if not full_digits or not tok:
        return False
    tok_digits_only = re.sub(r"[\s\-()]+", "", tok)
    if tok_digits_only.isdigit():
        return len(tok_digits_only) >= 7 and (
            full_digits == tok_digits_only or full_digits.endswith(tok_digits_only)
        )
    visible = re.sub(r"\D", "", tok)
    if len(visible) < 4:
        return False
    parts = [re.escape(p) for p in re.split(r"\D+", tok) if p]
    if len(parts) < 2:
        return False
    rx_str = r"^\d*" + r"\d*".join(parts) + r"$" if not tok[0].isdigit() else r"^" + r"\d*".join(parts) + r"$"
    try:
        return bool(re.match(rx_str, full_digits))
    except re.error:
        return False


def _extract_mo_otp_match(text: str, pending_phones: list[str]) -> list[tuple[str, str]]:
    """Parse `@MO_OTP_Receive` or `@MO_Number_OfficialBot` message for `(phone, otp)` pairs."""
    if not text or not pending_phones:
        return []
    otp_code = None
    for pat in (
        r"(?:🔑\s*OTP|OTP|CODE|PIN|VERIFICATION\s*CODE)\s*[:=\-]*\s*[`*_\"'<\[]*(\d{4,8})\b",
        r"`(\d{4,8})`",
    ):
        m = re.search(pat, text, flags=re.I)
        if m:
            otp_code = m.group(1)
            break
    if not otp_code:
        cleaned = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", text)
        m2 = re.search(r"(?<!\d)(\d{5,6})(?!\d)", cleaned)
        if m2:
            otp_code = m2.group(1)
    if not otp_code:
        return []

    matched: list[tuple[str, str]] = []
    num_tokens: list[str] = []
    m_num_line = re.search(r"(?:NUMBER|PHONE|NUM)\s*[:=\-]\s*([^\n]+)", text, flags=re.I)
    if m_num_line:
        num_tokens.append(m_num_line.group(1).strip())
    for m in re.finditer(r"\+?\d[\d\W*xX•_]{3,20}\d", text):
        tok = m.group(0).strip()
        if tok != otp_code and tok not in num_tokens:
            num_tokens.append(tok)

    for ph in pending_phones:
        for tok in num_tokens:
            if _phone_matches_masked_token(ph, tok):
                matched.append((ph, otp_code))
                break
    return matched


class MoNumberBotClient:
    """Thread-safe controller for `@MO_Number_OfficialBot` + OTP monitor."""

    def __init__(
        self,
        *,
        bot_username: str = MO_BOT_USERNAME,
        otp_group: str = MO_OTP_GROUP,
        session_path: Path = DEFAULT_TG_SESSION,
        service_hint: str = MO_DEFAULT_SERVICE,
        country_hint: str = MO_DEFAULT_COUNTRY,
        api_id: int = TG_API_ID,
        api_hash: str = TG_API_HASH,
        account_label: str = "TG-1",
    ) -> None:
        self.bot_username = bot_username.lstrip("@")
        self.otp_group = otp_group.lstrip("@")
        self.session_path = Path(session_path)
        self.service_hint = service_hint
        self.country_hint = country_hint
        self.api_id = api_id
        self.api_hash = api_hash
        self.account_label = account_label
        self.me_label = ""

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready_ev = threading.Event()
        self._init_err: Exception | None = None
        self._fetch_lock = threading.Lock()
        self._busy = False
        self._busy_lock = threading.Lock()
        self._waiter_lock = threading.Lock()
        self._waiters: dict[str, dict[str, Any]] = {}
        self._watch_entities: dict[int, Any] = {}
        self._watermarks: dict[int, int] = {}
        self._client: Any = None
        self._bot_entity: Any = None
        self._card_msg_id: int | None = None
        self._buffered_nums: list[str] = []
        self._poller_task: Any = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if not self.api_id or not self.api_hash:
            raise RuntimeError(
                f"[{self.account_label}] Missing Telegram API credentials. "
                "Set TG_API_ID/TG_API_HASH (or TG_API_ID_2/TG_API_HASH_2) in env or .env file."
            )
        self._ready_ev.clear()
        self._init_err = None
        self._thread = threading.Thread(target=self._run_loop, name=f"MoBot-{self.account_label}", daemon=True)
        self._thread.start()
        if not self._ready_ev.wait(timeout=30.0):
            raise TimeoutError(f"Timed out connecting Telegram client ({self.account_label})")
        if self._init_err is not None:
            raise RuntimeError(f"Telegram connection failed: {self._init_err}") from self._init_err

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._async_connect())
            self._poller_task = loop.create_task(self._otp_poll_loop())
            self._ready_ev.set()
            loop.run_forever()
        except Exception as exc:
            self._init_err = exc
            self._ready_ev.set()
        finally:
            try:
                if self._poller_task and not self._poller_task.done():
                    self._poller_task.cancel()
                if self._client and self._client.is_connected():
                    loop.run_until_complete(self._client.disconnect())
            except Exception:
                pass
            loop.close()

    def _run_coro(self, coro: Any, timeout: float = 40.0) -> Any:
        if not self._loop:
            raise RuntimeError("MoNumberBotClient loop is not running")
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=timeout)

    async def _async_connect(self) -> None:
        from telethon import TelegramClient, events
        from telethon.sessions import StringSession

        ss = _load_tg_string_session(self.session_path)
        client = TelegramClient(StringSession(ss), self.api_id, self.api_hash)
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError(f"Telegram session is not authorized: {self.session_path}")

        self._client = client
        me = await client.get_me()
        self.me_label = f"{getattr(me, 'phone', '') or getattr(me, 'id', '')}"
        self._bot_entity = await client.get_entity(self.bot_username)
        self._watch_entities[int(self._bot_entity.id)] = self._bot_entity
        if self.otp_group:
            await self._ensure_group(self.otp_group)

        @client.on(events.NewMessage)
        @client.on(events.MessageEdited)
        async def _on_msg(event: Any) -> None:
            msg = getattr(event, "message", None)
            if not msg or getattr(msg, "out", False):
                return
            cid = getattr(event, "chat_id", None)
            if not self._is_watched(cid):
                return
            self._dispatch_otp_msg(msg)

        _log(
            f"[{self.account_label}] Connected (+{self.me_label}) -> "
            f"@{self.bot_username} ({self.service_hint} -> {self.country_hint})"
        )

    def _is_watched(self, chat_id: int | None) -> bool:
        if chat_id is None:
            return False
        try:
            cid_int = int(chat_id)
        except (TypeError, ValueError):
            return False
        abs_id = abs(cid_int)
        for wid in list(self._watch_entities.keys()):
            if wid == cid_int or abs(wid) == abs_id or str(abs_id).endswith(str(abs(wid))):
                return True
        return False

    async def _ensure_group(self, slug_or_url: str) -> None:
        from telethon.tl.functions.channels import JoinChannelRequest

        target = str(slug_or_url or "").strip()
        if not target:
            return
        try:
            ent = await self._client.get_entity(target)
            if getattr(ent, "left", False):
                try:
                    await self._client(JoinChannelRequest(ent))
                except Exception:
                    pass
            self._watch_entities[int(ent.id)] = ent
            latest = await self._client.get_messages(ent, limit=1)
            if latest:
                self._watermarks[int(ent.id)] = max(self._watermarks.get(int(ent.id), 0), latest[0].id)
        except Exception:
            pass

    def _dispatch_otp_msg(self, msg: Any) -> None:
        text = str(getattr(msg, "raw_text", None) or getattr(msg, "text", None) or "").strip()
        if not text:
            return
        with self._waiter_lock:
            pending = [p for p, info in self._waiters.items() if not info["event"].is_set()]
        if not pending:
            return
        for phone, otp in _extract_mo_otp_match(text, pending):
            with self._waiter_lock:
                entry = self._waiters.get(phone)
                if entry and not entry["event"].is_set():
                    entry["otp"] = otp
                    entry["raw_text"] = text
                    entry["event"].set()
                    _log(f"[TG OTP] +{phone} -> OTP: {otp}")

    async def _otp_poll_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(2.0)
                with self._waiter_lock:
                    has_pending = any(not info["event"].is_set() for info in self._waiters.values())
                if not has_pending or not self._client:
                    continue
                for wid, ent in list(self._watch_entities.items()):
                    min_id = self._watermarks.get(wid, 0)
                    try:
                        msgs = await self._client.get_messages(ent, limit=15, min_id=min_id)
                    except Exception:
                        continue
                    for m in reversed(msgs):
                        if m.id > self._watermarks.get(wid, 0):
                            self._watermarks[wid] = m.id
                        if not getattr(m, "out", False):
                            self._dispatch_otp_msg(m)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(2.0)

    def _pick_btn(
        self,
        buttons: list[dict[str, Any]],
        hint: str,
        skip: tuple[str, ...] = ("back", "close"),
    ) -> dict[str, Any] | None:
        cands = [
            b for b in buttons
            if b["data_bytes"] and b["data_str"] != "ignore"
            and not any(s in b["text"].lower() or s in b["data_str"].lower() for s in skip)
        ]
        h_low = hint.lower().strip()
        for b in cands:
            if h_low == b["text"].lower().strip() or b["data_str"].lower().endswith(f"_{h_low}"):
                return b
        for b in cands:
            if h_low in b["text"].lower() or h_low in b["data_str"].lower():
                return b
        return None

    async def _wait_msg_update(self, msg_id: int, prev_sig: str, timeout: float = 8.0) -> Any:
        deadline = time.time() + timeout
        latest = None
        while time.time() < deadline:
            await asyncio.sleep(0.6)
            m = await self._client.get_messages(self._bot_entity, ids=msg_id)
            if not m:
                continue
            latest = m
            sig = f"{m.raw_text}|{[b['text'] + ':' + b['data_str'] for b in _extract_tg_buttons(m)]}"
            if sig != prev_sig:
                return m
        return latest

    def _is_target_card(self, btns: list[dict[str, Any]]) -> dict[str, Any] | None:
        s_low = self.service_hint.lower()
        c_low = self.country_hint.lower()
        for b in btns:
            d = b["data_str"].lower()
            if d.startswith("c_n_") and s_low in d and c_low in d:
                return b
        return None

    async def _navigate_to_target_card(self) -> Any:
        sent_msg = await self._client.send_message(self._bot_entity, MO_GET_NUMBER_TEXT)
        card = None
        for _ in range(12):
            await asyncio.sleep(0.7)
            msgs = await self._client.get_messages(self._bot_entity, limit=6, min_id=sent_msg.id)
            for m in msgs:
                if not m.out and m.reply_markup:
                    card = m
                    break
            if card:
                break
        if not card:
            raise RuntimeError(f"@{self.bot_username} did not respond after '{MO_GET_NUMBER_TEXT}'")

        btns = _extract_tg_buttons(card)
        if self._is_target_card(btns):
            self._card_msg_id = card.id
            return card

        is_number_card = any(
            b["data_str"].startswith(("c_n_", "toggle_cc")) or b["data_str"] == "ignore"
            for b in btns
        ) or "expired" in str(getattr(card, "raw_text", "") or "").lower()
        if is_number_card:
            chg_country = next(
                (b for b in btns if b["data_str"].startswith("g_s_") or b["data_str"] == "back_to_services"),
                None,
            )
            if chg_country:
                prev_sig = f"{card.raw_text}|{[b['text'] + ':' + b['data_str'] for b in btns]}"
                await card.click(data=chg_country["data_bytes"])
                updated = await self._wait_msg_update(card.id, prev_sig, timeout=7.0)
                if not updated:
                    raise RuntimeError(f"@{self.bot_username} card disappeared after Change Country")
                card = updated
                btns = _extract_tg_buttons(card)
                if any(b["data_str"].startswith("g_c_") for b in btns) and not self._pick_btn(btns, self.country_hint):
                    back_btn = next((b for b in btns if b["data_str"] == "back_to_services"), None)
                    if back_btn:
                        prev_sig = f"{card.raw_text}|{[b['text'] + ':' + b['data_str'] for b in btns]}"
                        await card.click(data=back_btn["data_bytes"])
                        updated = await self._wait_msg_update(card.id, prev_sig, timeout=7.0)
                        if not updated:
                            raise RuntimeError(f"@{self.bot_username} card disappeared after Back")
                        card = updated
                        btns = _extract_tg_buttons(card)

        if any(b["data_str"].startswith("g_s_") for b in btns):
            svc_btn = self._pick_btn(btns, self.service_hint)
            if not svc_btn:
                raise RuntimeError(
                    f"Service '{self.service_hint}' not found on @{self.bot_username}: {[b['text'] for b in btns]}"
                )
            prev_sig = f"{card.raw_text}|{[b['text'] + ':' + b['data_str'] for b in btns]}"
            await card.click(data=svc_btn["data_bytes"])
            updated = await self._wait_msg_update(card.id, prev_sig, timeout=7.0)
            if not updated:
                raise RuntimeError(f"@{self.bot_username} card disappeared after selecting service")
            card = updated
            btns = _extract_tg_buttons(card)

        if any(b["data_str"].startswith("g_c_") for b in btns):
            ctry_btn = self._pick_btn(btns, self.country_hint)
            if not ctry_btn:
                raise RuntimeError(
                    f"Country '{self.country_hint}' not found under '{self.service_hint}': {[b['text'] for b in btns]}"
                )
            prev_sig = f"{card.raw_text}|{[b['text'] + ':' + b['data_str'] for b in btns]}"
            await card.click(data=ctry_btn["data_bytes"])
            updated = await self._wait_msg_update(card.id, prev_sig, timeout=8.0)
            if not updated:
                raise RuntimeError(f"@{self.bot_username} card disappeared after selecting country")
            card = updated

        self._card_msg_id = card.id
        return card

    def has_buffered(self) -> bool:
        return bool(self._buffered_nums)

    async def _fetch_batch_async(self, count: int, exclude_phones: set[str]) -> list[str]:
        collected: list[str] = []
        seen: set[str] = set(exclude_phones)
        while self._buffered_nums and len(collected) < count:
            cand = self._buffered_nums.pop(0)
            if cand not in seen:
                seen.add(cand)
                collected.append(cand)

        for attempt in range(5):
            if len(collected) >= count:
                break
            if not self._card_msg_id:
                card = await self._navigate_to_target_card()
            else:
                card = await self._client.get_messages(self._bot_entity, ids=self._card_msg_id)
                btns = _extract_tg_buttons(card) if card else []
                chg_btn = self._is_target_card(btns)
                if not card or not chg_btn:
                    self._card_msg_id = None
                    card = await self._navigate_to_target_card()
                else:
                    prev_nums = _extract_mo_numbers(card)
                    prev_sig = f"{card.raw_text}|{[b['text'] + ':' + b['data_str'] for b in btns]}"
                    res = await card.click(data=chg_btn["data_bytes"])
                    alert_msg = str(getattr(res, "message", "") or "")
                    if alert_msg and any(w in alert_msg.lower() for w in ("wait", "slow", "second", "limit")):
                        await asyncio.sleep(3.0)
                        await card.click(data=chg_btn["data_bytes"])
                    updated = await self._wait_msg_update(self._card_msg_id, prev_sig, timeout=8.0)
                    if updated:
                        card = updated
                    if card and _extract_mo_numbers(card) == prev_nums:
                        await asyncio.sleep(2.0)
                        await card.click(data=chg_btn["data_bytes"])
                        updated2 = await self._wait_msg_update(self._card_msg_id, prev_sig, timeout=6.0)
                        if updated2:
                            card = updated2

            if not card:
                continue

            for btn in _extract_tg_buttons(card):
                if btn["url"] and "t.me/" in btn["url"]:
                    await self._ensure_group(btn["url"])

            fresh_nums = [num for num in _extract_mo_numbers(card) if num not in seen]
            for num in fresh_nums:
                seen.add(num)
                if len(collected) < count:
                    collected.append(num)
                else:
                    self._buffered_nums.append(num)
            if len(collected) < count:
                _log(
                    f"[{self.account_label}] @{self.bot_username} returned {len(collected)}/{count} "
                    f"fresh numbers, clicking Change Number ({attempt + 1}/5)..."
                )

        if not collected:
            raise RuntimeError(f"[{self.account_label}] Could not obtain fresh unused numbers from @{self.bot_username}")
        return collected

    def fetch_batch(self, count: int = 2, exclude_phones: set[str] | None = None) -> list[dict[str, Any]]:
        """Thread-safely fetch up to `count` fresh numbers from `@MO_Number_OfficialBot`."""
        with self._fetch_lock:
            self.start()
            excluded = _load_used_phones()
            if exclude_phones:
                excluded.update(re.sub(r"\D", "", p) for p in exclude_phones)
            digits_list = self._run_coro(self._fetch_batch_async(max(1, count), excluded), timeout=50.0)
            results: list[dict[str, Any]] = []
            for digits in digits_list:
                _mark_phone_used(digits)
                results.append(
                    {
                        "phone": f"+{digits}",
                        "orderId": f"mobot:{self.account_label}",
                        "range": f"mobot:{self.service_hint}:{self.country_hint}",
                        "country": self.country_hint.title(),
                        "operator": self.service_hint,
                        "tg_account": self.account_label,
                    }
                )
            return results

    def fetch_number(self, exclude_phones: set[str] | None = None) -> dict[str, Any]:
        return self.fetch_batch(count=1, exclude_phones=exclude_phones)[0]

    def register_waiter(self, phone: str, *, force: bool = False) -> None:
        self.start()
        digits = re.sub(r"\D", "", str(phone or ""))
        if not digits:
            return
        with self._waiter_lock:
            if not force and digits in self._waiters:
                return
            self._waiters[digits] = {"event": threading.Event(), "otp": None, "raw_text": ""}

    def wait_for_otp(self, phone: str, timeout: float = 20.0) -> str | None:
        digits = re.sub(r"\D", "", str(phone or ""))
        with self._waiter_lock:
            entry = self._waiters.get(digits)
        if not entry:
            return None
        try:
            if entry["event"].wait(timeout=max(0.0, timeout)):
                return entry.get("otp")
            return None
        finally:
            with self._waiter_lock:
                if self._waiters.get(digits) is entry:
                    self._waiters.pop(digits, None)

    def try_acquire_slot(self) -> bool:
        with self._busy_lock:
            if self._busy:
                return False
            self._busy = True
            return True

    def release_slot(self) -> None:
        with self._busy_lock:
            self._busy = False

    def close(self) -> None:
        if self._loop and self._loop.is_running():
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)


class MoNumberBotPool:
    """Manages multiple Telegram accounts simultaneously for parallel `@MO_Number_OfficialBot` fetches."""

    def __init__(
        self,
        accounts: list[dict[str, Any]],
        *,
        service_hint: str = MO_DEFAULT_SERVICE,
        country_hint: str = MO_DEFAULT_COUNTRY,
    ) -> None:
        self.accounts = accounts
        self.service_hint = service_hint
        self.country_hint = country_hint
        self.clients: list[MoNumberBotClient] = []
        self._shared_waiter_lock = threading.Lock()
        self._shared_waiters: dict[str, dict[str, Any]] = {}
        self._rr_lock = threading.Lock()
        self._rr_idx = 0

    def start(self) -> None:
        if self.clients:
            return
        active: list[MoNumberBotClient] = []
        for acc in self.accounts:
            sess_path = Path(acc["session_path"])
            label = str(acc.get("label") or sess_path.stem)
            if not sess_path.is_file():
                _log(f"[{label}] Session file not found ({sess_path}); skipping. Run --mo-login to add it.")
                continue
            cli = MoNumberBotClient(
                session_path=sess_path,
                api_id=int(acc["api_id"]),
                api_hash=str(acc["api_hash"]),
                service_hint=self.service_hint,
                country_hint=self.country_hint,
                account_label=label,
            )
            cli._waiter_lock = self._shared_waiter_lock
            cli._waiters = self._shared_waiters
            try:
                cli.start()
                active.append(cli)
            except Exception as exc:
                _log(f"[{label}] Could not connect ({exc}); skipping this account.")
                cli.close()
        if not active:
            raise RuntimeError("No authorized Telegram accounts available. Set TG_API_ID/TG_API_HASH or run --mo-login.")
        self.clients = active
        _log(f"[TG POOL] Ready with {len(self.clients)} active account(s): {[c.account_label for c in self.clients]}")

    def fetch_concurrent_batch(
        self,
        per_account: int = 2,
        max_total: int | None = None,
        exclude_phones: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        if not self.clients:
            self.start()
        n = len(self.clients)
        counts: list[int] = [per_account] * n
        if max_total is not None and max_total > 0 and max_total < sum(counts):
            counts = [0] * n
            rem = max_total
            idx = 0
            while rem > 0:
                counts[idx % n] += 1
                rem -= 1
                idx += 1

        batch: list[dict[str, Any]] = []
        active_jobs = [(cli, cnt) for cli, cnt in zip(self.clients, counts) if cnt > 0]
        if len(active_jobs) == 1:
            cli, cnt = active_jobs[0]
            batch.extend(cli.fetch_batch(count=cnt, exclude_phones=exclude_phones))
        else:
            with ThreadPoolExecutor(max_workers=len(active_jobs)) as ex:
                futs = [
                    (cli, ex.submit(cli.fetch_batch, cnt, exclude_phones))
                    for cli, cnt in active_jobs
                ]
                for cli, fut in futs:
                    try:
                        batch.extend(fut.result())
                    except Exception as exc:
                        _log(f"[{cli.account_label}] Batch fetch failed: {exc}")

        for item in batch:
            self.register_waiter(item["phone"])
        return batch

    def fetch_number(self, exclude_phones: set[str] | None = None) -> dict[str, Any]:
        if not self.clients:
            self.start()
        chosen: MoNumberBotClient | None = None
        acquired_slot = False
        with self._rr_lock:
            n = len(self.clients)
            for offset in range(n):
                cand = self.clients[(self._rr_idx + offset) % n]
                if cand.has_buffered() and cand.try_acquire_slot():
                    chosen = cand
                    acquired_slot = True
                    self._rr_idx = (self._rr_idx + offset + 1) % n
                    break
            if chosen is None:
                for offset in range(n):
                    cand = self.clients[(self._rr_idx + offset) % n]
                    if cand.try_acquire_slot():
                        chosen = cand
                        acquired_slot = True
                        self._rr_idx = (self._rr_idx + offset + 1) % n
                        break
            if chosen is None:
                chosen = self.clients[self._rr_idx % n]
                self._rr_idx = (self._rr_idx + 1) % n
        try:
            return chosen.fetch_number(exclude_phones=exclude_phones)
        finally:
            if acquired_slot:
                chosen.release_slot()

    def register_waiter(self, phone: str, *, force: bool = False) -> None:
        if not self.clients:
            self.start()
        self.clients[0].register_waiter(phone, force=force)

    def wait_for_otp(self, phone: str, timeout: float = 20.0) -> str | None:
        if not self.clients:
            return None
        return self.clients[0].wait_for_otp(phone, timeout=timeout)

    def close(self) -> None:
        for c in self.clients:
            c.close()


def login_tg_account_interactive(
    session_path: Path = DEFAULT_TG_SESSION_2,
    api_id: int = TG_API_ID_2,
    api_hash: str = TG_API_HASH_2,
    phone_arg: str | None = None,
) -> int:
    """Interactive Telethon login to save a Telegram account session."""
    if not api_id or not api_hash:
        raise RuntimeError(
            "Missing TG_API_ID_2 / TG_API_HASH_2. Set them in your terminal or .env file first."
        )
    from telethon import TelegramClient

    async def _login() -> None:
        session_path.parent.mkdir(parents=True, exist_ok=True)
        client = TelegramClient(str(session_path), api_id, api_hash)
        if phone_arg:
            await client.start(phone=lambda: phone_arg)
        else:
            await client.start()
        me = await client.get_me()
        try:
            bot = await client.get_entity(MO_BOT_USERNAME)
            await client.send_message(bot, "/start")
        except Exception:
            pass
        try:
            from telethon.tl.functions.channels import JoinChannelRequest
            grp = await client.get_entity(MO_OTP_GROUP)
            if getattr(grp, "left", False):
                await client(JoinChannelRequest(grp))
        except Exception:
            pass
        _log(
            f"[+] Logged in Telegram account: +{getattr(me, 'phone', '')} "
            f"(@{getattr(me, 'username', '') or me.id}) -> saved to {session_path}"
        )
        await client.disconnect()

    asyncio.run(_login())
    return 0


# ==================== CORE JOB RUNNER ====================
def run_one_job(
    job_idx: Any,
    args: argparse.Namespace,
    *,
    nexo_api_key: str = "",
    nexo_otp_cache: NexoBatchOtpCache | None = None,
    number_range: str | None = None,
    range_id: str | None = None,
    country_hint: str | None = None,
    service_hint: str | None = None,
    forced_phone: str | None = None,
    mobot_client: MoNumberBotPool | MoNumberBotClient | None = None,
    prefetched_info: dict[str, Any] | None = None,
    wait_otp: bool = True,
    stop_event: threading.Event | None = None,
) -> dict[str, Any]:
    if not _STELLA_AVAILABLE:
        raise RuntimeError(f"stella_client.py is required for account jobs: {_STELLA_IMPORT_ERR}")

    ts = datetime.now(timezone.utc).isoformat()
    if forced_phone:
        alloc_info: dict[str, Any] = {
            "phone": forced_phone if forced_phone.startswith("+") else f"+{forced_phone}",
            "orderId": None,
            "range": number_range or args.range or "manual",
            "country": country_hint or args.country,
            "operator": service_hint or args.service,
        }
    elif prefetched_info is not None:
        alloc_info = prefetched_info
        if mobot_client is not None:
            mobot_client.register_waiter(alloc_info["phone"])
    elif mobot_client is not None:
        alloc_info = mobot_client.fetch_number()
        mobot_client.register_waiter(alloc_info["phone"])
    else:
        alloc_info = allocate_nexo_number(
            nexo_api_key,
            number_range=number_range or args.range,
            range_id=range_id or args.range_id,
            service=service_hint if service_hint is not None else (args.service or None),
            country=country_hint or args.country or None,
            timeout=args.timeout,
        )
        if nexo_otp_cache is not None and alloc_info.get("orderId"):
            nexo_otp_cache.register(str(alloc_info["orderId"]))

    rng = str(
        alloc_info.get("range")
        or (f"mobot:{args.mo_service}:{args.mo_country}" if mobot_client is not None and not number_range else (number_range or args.range or "auto"))
    )
    phone = str(alloc_info["phone"])
    _mark_phone_used(phone)
    iso2 = resolve_country_iso2(phone, alloc_info.get("country") or country_hint)

    def _pick_init_proxy() -> tuple[str | None, str | None]:
        if args.no_proxy:
            return None, None
        base_p = pick_proxy(args.init_proxy_file)
        if not getattr(args, "no_geo_proxy", False) and iso2:
            return rewrite_proxy_country(base_p, iso2), base_p
        return base_p, None

    last_proxy = None if args.no_proxy else pick_proxy(args.last_proxy_file)
    password = generate_unique_password()
    username_arg = None if args.server_username else generate_unique_username()

    init_proxy: str | None = None
    fallback_proxy: str | None = None
    session: dict[str, Any] | None = None
    resends: list[dict[str, Any]] = []
    prof = None
    used_did = ""

    for preflight_try in range(2):
        init_proxy, fallback_proxy = _pick_init_proxy()
        with StellaBloksClient(
            random_device=True,
            adb_serial=args.adb_serial,
            proxy=init_proxy,
            fallback_proxy=fallback_proxy,
            timeout=args.timeout,
        ) as cli:
            prof = cli.device_profile
            used_did = cli.device_id
            if preflight_try == 0:
                _log(
                    f"[#{job_idx}] [{rng}] Fetched {phone} (id={alloc_info.get('orderId')}, "
                    f"op={alloc_info.get('operator')}, iso={iso2 or '-'}) | "
                    f"Device={prof.manufacturer} {prof.model} "
                    f"(Android {prof.android_version}/API {prof.api_level}, GPU={prof.gpu_memory_mb}MB, "
                    f"TLS={prof.impersonate}, did={cli.device_id}) | init_proxy={_proxy_label(init_proxy)}"
                )
            try:
                session = cli.create_account(
                    phone,
                    password=password,
                    username=username_arg,
                )
            except Exception as exc:
                msg = str(exc)
                is_transient = "1891224" in msg or not isinstance(exc, RuntimeError)
                if is_transient and preflight_try == 0:
                    _log(f"[#{job_idx}] [{rng}] Transient error ({msg[:100]}), retrying with fresh device/proxy...")
                    continue
                status = "skipped_existing" if "did not route to registration" in msg else "error"
                rec = {
                    "ts": ts,
                    "status": status,
                    "range": rng,
                    "phone": phone,
                    "orderId": alloc_info.get("orderId"),
                    "country": alloc_info.get("country") or country_hint,
                    "iso2": iso2,
                    "operator": alloc_info.get("operator"),
                    "rate": alloc_info.get("rate"),
                    "error": msg,
                    "device_id": used_did,
                    "device_profile": prof.to_dict(),
                    "init_proxy": _proxy_label(init_proxy),
                }
                _append_jsonl(Path(args.log_file), rec)
                _log(f"[#{job_idx}] [{rng}] [{status.upper()}] {phone}: {msg}")
                return rec

            for i in range(args.resend_count):
                if stop_event and stop_event.is_set():
                    break
                if args.resend_delay > 0:
                    time.sleep(args.resend_delay)
                if args.no_proxy:
                    stage = "direct"
                    target_proxy = None
                elif i < args.init_resends:
                    stage = "init_proxy"
                    target_proxy = cli.proxy
                else:
                    stage = "last_proxy"
                    target_proxy = last_proxy
                    session["last_proxy"] = last_proxy
                cli.set_proxy(target_proxy)
                r = cli.resend_code(session["resend_qid"], session["resend_context_data"])
                resends.append({"index": i + 1, "stage": stage, "proxy": _proxy_label(target_proxy), **r})
            break

    otp_code: str | None = None
    otp_message: str | None = None
    if wait_otp:
        if mobot_client is not None and getattr(args, "mo_otp_wait", 0.0) > 0:
            otp_code = mobot_client.wait_for_otp(phone, timeout=float(args.mo_otp_wait))
        elif nexo_otp_cache is not None and alloc_info.get("orderId") and getattr(args, "nexo_otp_wait", 0.0) > 0:
            otp_res = nexo_otp_cache.wait_for_otp(
                str(alloc_info["orderId"]),
                timeout=float(args.nexo_otp_wait),
                stop_event=stop_event,
            )
            if otp_res:
                otp_code = otp_res.get("otp")
                otp_message = otp_res.get("message")

    assert session is not None and prof is not None
    digits = re.sub(r"\D", "", phone) or "unknown"
    sess_dir = Path(args.sessions_dir)
    sess_dir.mkdir(parents=True, exist_ok=True)
    sess_file = sess_dir / f"trial_{digits}.json"
    full_session = {
        **session,
        "range": rng,
        "iso2": iso2,
        "orderId": alloc_info.get("orderId"),
        "country": alloc_info.get("country") or country_hint,
        "operator": alloc_info.get("operator"),
        "rate": alloc_info.get("rate"),
        "expires_at": alloc_info.get("expires_at"),
        "otp": otp_code,
        "otp_message": otp_message,
        "resends": resends,
    }
    sess_file.write_text(json.dumps(full_session, indent=2, ensure_ascii=False), encoding="utf-8")

    rec = {
        "ts": ts,
        "status": "ok",
        "range": rng,
        "phone": phone,
        "orderId": alloc_info.get("orderId"),
        "country": alloc_info.get("country") or country_hint,
        "iso2": iso2,
        "operator": alloc_info.get("operator"),
        "rate": alloc_info.get("rate"),
        "expires_at": alloc_info.get("expires_at"),
        "otp": otp_code,
        "otp_message": otp_message,
        "created_userid": session["created_userid"],
        "username": session["username"],
        "password": session["password"],
        "birthday": session["birthday"],
        "device_id": session["device_id"],
        "zca2": session["zca2"],
        "device_model": f"{prof.manufacturer} {prof.model}",
        "android": f"{prof.android_version}/API{prof.api_level}",
        "tls": prof.impersonate,
        "init_proxy": _proxy_label(init_proxy),
        "last_proxy": _proxy_label(last_proxy),
        "resends_ok": sum(1 for x in resends if x.get("success")),
        "resends_total": len(resends),
        "session_file": str(sess_file),
    }
    _append_jsonl(Path(args.log_file), rec)
    otp_suffix = f" otp={otp_code}" if otp_code else ""
    _log(
        f"[#{job_idx}] [{rng}] [SENT] {phone} ({iso2 or '-'}) -> uid={session['created_userid']} "
        f"user={session['username']} resends={rec['resends_ok']}/{rec['resends_total']}{otp_suffix}"
    )
    return rec


def _write_working_ranges_files(out_path: Path, working: list[dict[str, Any]]) -> None:
    clean_path = out_path.with_name(f"{out_path.stem}_clean{out_path.suffix}")
    lines = [
        f"{w['range']} | {w['country']} | {w['operator']} | stock={w.get('stock', '-')} | "
        f"rate={w.get('rate', '-')} | otp={w['otp_hits']}/{w['sent_count']} | sample_otp={w['otps'][0]}"
        for w in working
    ]
    clean_lines = [w["range"] for w in working]
    with _FILE_LOCK:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        clean_path.write_text("\n".join(clean_lines) + ("\n" if clean_lines else ""), encoding="utf-8")


def run_rangecheck(args: argparse.Namespace, api_key: str) -> int:
    effective_service = args.service if args.service is not None else "Facebook"
    ranges = fetch_nexo_ranges(
        api_key,
        service=effective_service,
        country_filter=args.country,
        only_in_stock=not args.include_oos,
        use_cache=args.use_cache,
    )
    if args.limit_ranges > 0:
        ranges = ranges[: args.limit_ranges]

    per_range = max(1, args.per_range)
    concurrent_ranges = max(1, args.workers // per_range)
    inner_workers = min(per_range, args.workers)
    _log(
        f"[*] NEXO RangeCheck started: {len(ranges)} live '{effective_service or 'ALL'}' range(s) | "
        f"per_range={per_range} | workers={args.workers} ({concurrent_ranges} concurrent ranges) | "
        f"otp_wait={args.otp_wait}s | output={args.out_ranges}"
    )
    if not ranges:
        _log("[!] No matching live ranges found on NEXO /liveaccess.")
        return 0

    sync_cache = NexoBatchOtpCache(api_key, min_interval=2.5)
    working_list: list[dict[str, Any]] = []
    working_lock = threading.Lock()
    out_path = Path(args.out_ranges)
    results_log = Path(args.rangecheck_log)
    stop_event = threading.Event()

    def process_single_range(idx: int, item: dict[str, Any]) -> None:
        if stop_event.is_set():
            return
        rg = str(item.get("range") or "")
        rg_id = item.get("range_id")
        ctry = str(item.get("country") or "")
        op = str(item.get("operator") or item.get("service") or "")
        _log(
            f"\n[Range {idx}/{len(ranges)}] >>> Testing {rg} "
            f"({ctry} / {op} | stock={item.get('stock')} | rate={item.get('rate')}) <<<"
        )

        def run_attempt(slot: int) -> dict[str, Any] | None:
            tries = 1 + max(0, args.skip_retries)
            for t in range(tries):
                if stop_event.is_set():
                    return None
                try:
                    rec = run_one_job(
                        f"R{idx}-{slot}",
                        args,
                        nexo_api_key=api_key,
                        nexo_otp_cache=sync_cache,
                        number_range=rg,
                        range_id=rg_id,
                        country_hint=ctry,
                        service_hint=effective_service or None,
                        wait_otp=False,
                        stop_event=stop_event,
                    )
                except RangeUnavailableError as exc:
                    _log(f"[Range {idx}-{slot}] [{rg}] [UNAVAILABLE] {exc}")
                    return {"status": "unavailable", "range": rg, "error": str(exc)}
                except PermissionError:
                    stop_event.set()
                    raise
                except Exception as exc:
                    _log(f"[Range {idx}-{slot}] [{rg}] [ERR] {exc}")
                    return {"status": "error", "range": rg, "error": str(exc)}
                if rec.get("status") == "ok":
                    return rec
                if rec.get("status") == "skipped_existing" and t + 1 < tries:
                    continue
                return rec
            return None

        records: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=inner_workers) as inner_pool:
            futs = [inner_pool.submit(run_attempt, s + 1) for s in range(per_range)]
            for f in futs:
                r = f.result()
                if r:
                    records.append(r)

        sent_ok = [r for r in records if r.get("status") == "ok" and r.get("orderId")]
        for rec in sent_ok:
            sync_cache.register(str(rec["orderId"]))

        otps: list[dict[str, Any]] = []
        if sent_ok and not stop_event.is_set():
            deadline = time.time() + max(5.0, args.otp_wait)
            found_ids: set[str] = set()
            while time.time() < deadline and len(found_ids) < len(sent_ok) and not stop_event.is_set():
                for rec in sent_ok:
                    oid = str(rec.get("orderId") or "")
                    if oid in found_ids:
                        continue
                    item_otp = sync_cache.lookup(oid)
                    if item_otp and (item_otp.get("otp") or item_otp.get("status") == "received"):
                        found_ids.add(oid)
                        otps.append(
                            {
                                "phone": rec["phone"],
                                "orderId": oid,
                                "otp": item_otp.get("otp"),
                                "fullMessage": item_otp.get("message"),
                                "received_at": item_otp.get("received_at"),
                            }
                        )
                if len(found_ids) < len(sent_ok) and time.time() < deadline:
                    stop_event.wait(timeout=2.5)

        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "range": rg,
            "range_id": rg_id,
            "country": ctry,
            "operator": op,
            "stock": item.get("stock"),
            "rate": item.get("rate"),
            "sent_count": len(sent_ok),
            "otp_hits": len(otps),
            "otps": [x.get("otp") for x in otps],
            "details": otps,
            "statuses": [r.get("status") for r in records],
        }
        _append_jsonl(results_log, entry)

        if otps:
            _log(
                f"[Range {idx}/{len(ranges)}] [OTP RECEIVED!] {rg} ({ctry} / {op}) -> "
                f"{len(otps)}/{len(sent_ok)} OTPs: {entry['otps']}"
            )
            with working_lock:
                working_list.append(entry)
                working_list.sort(key=lambda x: (-x["otp_hits"], -x["sent_count"], x["range"]))
                _write_working_ranges_files(out_path, working_list)
        else:
            _log(
                f"[Range {idx}/{len(ranges)}] [NO OTP] {rg} ({ctry} / {op}) | "
                f"sent={len(sent_ok)} statuses={entry['statuses']}"
            )

    try:
        with ThreadPoolExecutor(max_workers=concurrent_ranges) as pool:
            futs = [pool.submit(process_single_range, i + 1, item) for i, item in enumerate(ranges)]
            for f in futs:
                f.result()
    except KeyboardInterrupt:
        stop_event.set()
        _log("\n[!] RangeCheck stopped by user (Ctrl+C).")

    _log("\n==================== WORKING RANGES SUMMARY ====================")
    if not working_list:
        _log(f"No OTPs received across tested ranges. Full details in {results_log}")
    else:
        _write_working_ranges_files(out_path, working_list)
        for w in working_list:
            _log(
                f"  [WORKING] {w['range']} | {w['country']} | {w['operator']} | "
                f"otp={w['otp_hits']}/{w['sent_count']} | {w['otps']}"
            )
        _log(f"Saved working ranges to: {out_path} and {out_path.with_name(out_path.stem + '_clean' + out_path.suffix)}")
    return 0


# ==================== CLI ENTRYPOINT ====================
def main() -> int:
    global _DEFAULT_USED_LOG, _DEFAULT_USED_SESSIONS

    ap = argparse.ArgumentParser(description="NEXO REST API v1.0 & Telegram Bot cross-platform runner (Phone/Termux + PC)")

    # Quick standalone NEXO utility commands
    ap.add_argument("--balance", action="store_true", help="Print NEXO wallet balance and exit")
    ap.add_argument("--ranges", action="store_true", help="List live NEXO ranges (/liveaccess) and exit")
    ap.add_argument("--active", action="store_true", help="List currently held active numbers (/numbers/active) and exit")
    ap.add_argument("--success-otp", action="store_true", help="List recent successful OTPs (/success-otp) and exit")
    ap.add_argument("--bulk-messages", action="store_true", help="Fetch bulk messages (/bulk-messages) and exit")
    ap.add_argument("--check-id", default=None, help="Check OTPs for a single allocated UUID (/numbers/:id/otps)")

    # NEXO API options
    ap.add_argument("--nexo", action="store_true", help="Allocate numbers from NEXO API v1.0 instead of @MO_Number_OfficialBot")
    ap.add_argument("--nexo-key", default=None, help="NEXO X-API-Key (overrides NEXO_API_KEY env & nexo_api_key.txt)")
    ap.add_argument("--nexo-key-file", default=str(DEFAULT_NEXO_KEY_FILE), help="Path to file containing NEXO X-API-Key")
    ap.add_argument("--range", default=None, help="NEXO range code (e.g. 393780XXX or 393780XXX-NEXO-ITA-5)")
    ap.add_argument("--range-id", default=None, help="NEXO range_id UUID")
    ap.add_argument("--service", default=None, help="Service filter/value (e.g. Facebook). Defaults to Facebook in --rangecheck")
    ap.add_argument("--country", default=None, help="Optional country filter/name")
    ap.add_argument("--nexo-otp-wait", type=float, default=30.0, help="Seconds to batch-poll NEXO OTP after resends (default: 30, 0 to skip)")
    ap.add_argument("--include-oos", action="store_true", help="Include out-of-stock ranges in --ranges / --rangecheck")
    ap.add_argument("--use-cache", action="store_true", help="Read cached nexo_ranges.json instead of fetching live")

    # Bulk / Success OTP filter options
    ap.add_argument("--limit", type=int, default=50, help="Result limit for --success-otp / --bulk-messages (1-200)")
    ap.add_argument("--since", default=None, help="ISO timestamp filter (?since=) for --success-otp / --bulk-messages")
    ap.add_argument("--after-id", default=None, help="Cursor UUID (?after_id=) for --bulk-messages")
    ap.add_argument("--order", default="DESC", choices=["ASC", "DESC"], help="Sort order for --bulk-messages")
    ap.add_argument("--bulk-number", default=None, help="Single number filter (?number=) for --bulk-messages")
    ap.add_argument("--bulk-numbers", default=None, help="Comma-separated numbers (?numbers=) for --bulk-messages")
    ap.add_argument("--cli", default=None, help="Sender/service filter (?cli=) for --bulk-messages")

    # RangeCheck options
    ap.add_argument("--rangecheck", action="store_true", help="Scan live ranges from NEXO /liveaccess")
    ap.add_argument("--per-range", type=int, default=2, help="Numbers to test per range (default: 2)")
    ap.add_argument("--skip-retries", type=int, default=5, help="Extra fetches if number already registered (default: 5)")
    ap.add_argument("--otp-wait", type=float, default=45.0, help="Extra seconds to poll NEXO batch-otps after resends (default: 45)")
    ap.add_argument("--limit-ranges", type=int, default=0, help="Optional cap on how many ranges to scan (0 = all)")
    ap.add_argument("--out-ranges", default=str(DEFAULT_WORKING_RANGES), help="Output .txt path for working ranges")
    ap.add_argument("--rangecheck-log", default=str(DEFAULT_RANGECHECK_LOG), help="JSONL log for range check results")

    # Runner & Proxy options
    ap.add_argument("--count", type=int, default=None, help="Numbers to process (default: 0=continuous in TG mode, 1 in NEXO mode)")
    ap.add_argument("--workers", type=int, default=None, help="Parallel workers (default: 2 per TG account, or 1 in NEXO mode)")
    ap.add_argument("--delay", type=float, default=1.5, help="Delay seconds between jobs per worker (default: 1.5)")
    ap.add_argument("--resend-count", type=int, default=4, help="Resends after account creation (default: 4)")
    ap.add_argument("--init-resends", type=int, default=2, help="Initial resends using init_proxy (default: 2)")
    ap.add_argument("--resend-delay", type=float, default=3.0, help="Seconds between resends (default: 3.0)")
    ap.add_argument("--init-proxy-file", default=str(DEFAULT_INIT_PROXY_FILE), help="init_proxy.txt path")
    ap.add_argument("--last-proxy-file", default=str(DEFAULT_LAST_PROXY_FILE), help="last_proxy.txt path")
    ap.add_argument("--no-proxy", action="store_true", help="Disable proxies")
    ap.add_argument("--no-geo-proxy", action="store_true", help="Keep init_proxy country instead of matching number country")
    ap.add_argument("--adb-serial", default=None, help="Optional ADB serial fallback for zca2")
    ap.add_argument("--server-username", action="store_true", help="Use server prefill username instead of local CSPRNG")
    ap.add_argument("--phone", default=None, help="Manual single phone override")
    ap.add_argument("--timeout", type=float, default=30.0, help="HTTP timeout seconds (default: 30)")

    # Telegram Bot options
    ap.add_argument("--mobot", "--mo", action="store_true", help=f"Fetch numbers from @{MO_BOT_USERNAME}")
    ap.add_argument("--mo-service", default=MO_DEFAULT_SERVICE, help=f"@{MO_BOT_USERNAME} service (default: {MO_DEFAULT_SERVICE})")
    ap.add_argument("--mo-country", default=MO_DEFAULT_COUNTRY, help=f"@{MO_BOT_USERNAME} country (default: {MO_DEFAULT_COUNTRY})")
    ap.add_argument("--mo-otp-wait", type=float, default=20.0, help="Seconds to wait for TG OTP after resends (default: 20, 0 to skip)")
    ap.add_argument("--tg-session", default=str(DEFAULT_TG_SESSION), help="Primary Telethon .session path")
    ap.add_argument("--tg-session2", default=str(DEFAULT_TG_SESSION_2), help="2nd Telethon .session path")
    ap.add_argument("--mo-login", action="store_true", help="Interactive login for 2nd Telegram session (uses TG_API_ID_2/TG_API_HASH_2)")
    ap.add_argument("--login-phone", default=None, help="Optional phone number (e.g. +880...) for --mo-login")

    ap.add_argument("--log-file", default=str(DEFAULT_LOG_FILE), help="JSONL log file path")
    ap.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_DIR), help="Directory for per-account JSON files")
    args = ap.parse_args()

    _DEFAULT_USED_LOG = Path(args.log_file)
    _DEFAULT_USED_SESSIONS = Path(args.sessions_dir)

    if args.mo_login:
        return login_tg_account_interactive(
            session_path=Path(args.tg_session2),
            api_id=TG_API_ID_2,
            api_hash=TG_API_HASH_2,
            phone_arg=args.login_phone,
        )

    # Standalone NEXO CLI utilities
    if args.balance or args.ranges or args.active or args.success_otp or args.bulk_messages or args.check_id:
        api_key = load_nexo_api_key(args.nexo_key, Path(args.nexo_key_file))
        if args.balance:
            bal = get_nexo_balance(api_key, timeout=args.timeout)
            _log(
                f"[NEXO WALLET] Balance: {bal.get('balance')} {bal.get('currency', 'USD')} | "
                f"Total Earned: {bal.get('total_earned')} | Total OTPs: {bal.get('total_otps')} | "
                f"Custom Rate: {bal.get('custom_rate')}"
            )
            return 0
        if args.ranges:
            rows = fetch_nexo_ranges(
                api_key,
                service=args.service,
                country_filter=args.country,
                only_in_stock=not args.include_oos,
                use_cache=args.use_cache,
            )
            _log(f"[NEXO RANGES] Found {len(rows)} range(s):")
            for r in rows:
                _log(
                    f"  {r['range']} | {r['country']} ({r['country_code']}) | {r['service']} | "
                    f"stock={r['stock']} ({r['stock_status']}) | rate={r['rate']} | id={r['range_id']}"
                )
            return 0
        if args.active:
            rows = get_nexo_active_numbers(api_key, timeout=args.timeout)
            _log(f"[NEXO ACTIVE] {len(rows)} active number(s):")
            for r in rows:
                _log(
                    f"  {r.get('number')} | {r.get('range')} | {r.get('service')} | "
                    f"status={r.get('status')} | otp={r.get('otp')} | left={r.get('seconds_left')}s | id={r.get('id')}"
                )
            return 0
        if args.success_otp:
            rows = get_nexo_success_otps(api_key, limit=args.limit, since=args.since, timeout=args.timeout)
            _log(f"[NEXO SUCCESS OTP] {len(rows)} record(s):")
            for r in rows:
                _log(
                    f"  {r.get('received_at')} | {r.get('number')} | {r.get('service')} | "
                    f"otp={r.get('otp')} | payout={r.get('payout')} | {r.get('range')}"
                )
            return 0
        if args.bulk_messages:
            res = get_nexo_bulk_messages(
                api_key,
                since=args.since,
                after_id=args.after_id,
                limit=args.limit,
                order=args.order,
                number=args.bulk_number,
                numbers=args.bulk_numbers,
                cli=args.cli,
                range_code=args.range,
                timeout=args.timeout,
            )
            msgs = res.get("messages") or []
            _log(f"[NEXO BULK] count={res.get('count', len(msgs))} nextCursor={res.get('nextCursor')}")
            for m in msgs:
                _log(
                    f"  {m.get('receivedAt')} | {m.get('fullNumber')} | {m.get('service')} | "
                    f"otp={m.get('otpCode')} | earned={m.get('earnedAmount')} | {m.get('body')}"
                )
            return 0
        if args.check_id:
            data = get_nexo_number_otps(api_key, args.check_id, timeout=args.timeout)
            _log(json.dumps(data, indent=2, ensure_ascii=False))
            return 0

    explicit_nexo_arg = any(
        a in ("--range", "--range-id") or a.startswith(("--range=", "--range-id="))
        for a in sys.argv[1:]
    )
    use_nexo = args.nexo or args.rangecheck or explicit_nexo_arg
    use_mobot = args.mobot or (not use_nexo and not args.phone)

    nexo_api_key = ""
    if use_nexo:
        nexo_api_key = load_nexo_api_key(args.nexo_key, Path(args.nexo_key_file))

    if args.rangecheck:
        args.workers = max(1, int(args.workers or 1))
        return run_rangecheck(args, nexo_api_key)

    _load_used_phones(Path(args.log_file), Path(args.sessions_dir))

    mobot_client: MoNumberBotPool | None = None
    if use_mobot:
        accounts = [
            {"label": "TG-1", "session_path": Path(args.tg_session), "api_id": TG_API_ID, "api_hash": TG_API_HASH},
            {"label": "TG-2", "session_path": Path(args.tg_session2), "api_id": TG_API_ID_2, "api_hash": TG_API_HASH_2},
        ]
        mobot_client = MoNumberBotPool(
            accounts,
            service_hint=args.mo_service,
            country_hint=args.mo_country,
        )
        mobot_client.start()

    nexo_otp_cache = NexoBatchOtpCache(nexo_api_key, min_interval=2.5) if (use_nexo and nexo_api_key) else None

    if args.workers is None:
        args.workers = (len(mobot_client.clients) * 2) if mobot_client is not None else 1

    total = (0 if use_mobot else 1) if args.count is None else args.count
    stop_event = threading.Event()
    counter_lock = threading.Lock()
    issued = 0

    def next_job_id() -> int | None:
        nonlocal issued
        with counter_lock:
            if stop_event.is_set():
                return None
            if total > 0 and issued >= total:
                return None
            issued += 1
            return issued

    def worker() -> None:
        while not stop_event.is_set():
            jid = next_job_id()
            if jid is None:
                return
            try:
                run_one_job(
                    jid,
                    args,
                    nexo_api_key=nexo_api_key,
                    nexo_otp_cache=nexo_otp_cache,
                    forced_phone=args.phone if jid == 1 else None,
                    mobot_client=mobot_client,
                    stop_event=stop_event,
                )
            except PermissionError as exc:
                _log(f"[FATAL AUTH] {exc}")
                stop_event.set()
                return
            except Exception as exc:
                _log(f"[#{jid}] [ERR] {exc}")
            if args.delay > 0 and not stop_event.is_set():
                stop_event.wait(timeout=args.delay)

    workers = max(1, min(args.workers, total) if total > 0 else args.workers)
    try:
        if mobot_client is not None and not args.phone:
            num_tg = max(1, len(mobot_client.clients))
            per_acc = max(1, (args.workers + num_tg - 1) // num_tg)
            batch_idx = 0
            while not stop_event.is_set():
                if total > 0 and issued >= total:
                    break
                remaining = (total - issued) if total > 0 else None
                batch_idx += 1
                batch = mobot_client.fetch_concurrent_batch(per_account=per_acc, max_total=remaining)
                if not batch:
                    _log(f"[BATCH #{batch_idx}] No numbers received; retrying in 3s...")
                    stop_event.wait(timeout=3.0)
                    continue
                _log(
                    f"[BATCH #{batch_idx}] Concurrent send ({len(batch)} numbers across {num_tg} TG account(s)): "
                    f"{[x['phone'] for x in batch]}"
                )
                with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                    futs = []
                    for item in batch:
                        jid = next_job_id()
                        if jid is None:
                            break
                        futs.append(
                            pool.submit(
                                run_one_job,
                                jid,
                                args,
                                nexo_api_key=nexo_api_key,
                                nexo_otp_cache=nexo_otp_cache,
                                mobot_client=mobot_client,
                                prefetched_info=item,
                                stop_event=stop_event,
                            )
                        )
                    for f in futs:
                        try:
                            f.result()
                        except PermissionError as exc:
                            _log(f"[FATAL AUTH] {exc}")
                            stop_event.set()
                        except Exception as exc:
                            _log(f"[BATCH #{batch_idx}] [ERR] {exc}")
                if args.delay > 0 and not stop_event.is_set() and (total == 0 or issued < total):
                    stop_event.wait(timeout=args.delay)
        elif workers == 1:
            worker()
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(worker) for _ in range(workers)]
                for f in futs:
                    f.result()
    except KeyboardInterrupt:
        stop_event.set()
        _log("\n[!] Stopped by user (Ctrl+C).")
    finally:
        if mobot_client is not None:
            mobot_client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

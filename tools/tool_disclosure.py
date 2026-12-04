"""Remote-tool disclosure acknowledgement store (PROMPT 17/19).

Separate from provider acknowledgement (`privacy-acknowledgement.ts`). Local
JSON under BEAM_HOME. Stores only {kind, version, destination digest} — never
content, credentials, or raw query/fragment-bearing URLs.

Destination identity (PROMPT 19):
- URLs canonicalized by `canonical_destination()`: scheme + lower(hostname) +
  effective port + path; userinfo/query/fragment stripped. No secrets persisted.
- Key is `tool|sha256(canonical)|v1` (digest avoids storing raw hosts).
- Profile isolation: path resolves via `get_beam_home()` (override → env →
  default), so Profile A and B use different files. No in-memory cache →
  no cross-profile aliasing.
"""
from __future__ import annotations

import hashlib
import json
import threading
import urllib.parse
from pathlib import Path

DISCLOSURE_VERSION = "v1"
ACK_FILENAME = "privacy-acks.json"

_FILE_LOCK = threading.Lock()


def _path() -> Path:
    from beam_constants import get_beam_home

    return get_beam_home() / ".privacy" / ACK_FILENAME


def _load() -> dict:
    p = _path()
    try:
        return json.loads(p.read_text(encoding="utf-8-sig")) or {}
    except Exception:
        return {}


def _save_locked(data: dict) -> None:
    p = _path()
    from beam_constants import mkdir_under_beam_home

    mkdir_under_beam_home(p.parent)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(p)


def _save(data: dict) -> None:
    with _FILE_LOCK:
        _save_locked(data)


def canonical_destination(destination: str) -> str:
    raw = (destination or "").strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlparse(raw)
        if parsed.hostname:
            host = parsed.hostname.lower()
            default_port = {"http": 80, "https": 443}.get(parsed.scheme.lower())
            port = parsed.port
            port_part = f":{port}" if port and port != default_port else ""
            path = parsed.path or "/"
            return f"{parsed.scheme.lower()}://{host}{port_part}{path}"
    except Exception:
        pass
    return " ".join(raw.lower().split())


def _digest(canonical: str) -> str:
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def key_for(kind: str, destination: str, scope: str = "") -> str:
    name = (kind or "").strip().lower()
    canonical = canonical_destination(destination)
    digest = _digest(canonical) if canonical else _digest("unknown")
    scope_part = (scope or "").strip().lower()
    return f"{name}|{scope_part}|sha256:{digest}|{DISCLOSURE_VERSION}"


def needs_tool_disclosure(tool_name: str, classification: str, destination: str, scope: str = "") -> bool:
    if classification in ("LOCAL",):
        return False
    record = _load().get(key_for(tool_name, destination, scope))
    if record is None:
        return True
    if classification == "UNKNOWN":
        ts = record.get("ts")
        if not isinstance(ts, (int, float)):
            return True
        import time

        return time.time() - ts > 24 * 60 * 60
    return False


def acknowledge_tool(tool_name: str, classification: str, destination: str, scope: str = "") -> None:
    import time

    with _FILE_LOCK:
        from tools.skill_usage import skill_file_lock

        lock = _path().parent / "privacy-acks.lock"
        with skill_file_lock(lock):
            data = _load()
            data[key_for(tool_name, destination, scope)] = {
                "version": DISCLOSURE_VERSION,
                "classification": classification,
                "ts": time.time(),
            }
            _save_locked(data)


def read_all_tool_acks() -> dict:
    return dict(_load())

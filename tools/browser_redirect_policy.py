"""Cross-origin redirect privacy policy (PROMPT 21).

Pure helper for browser_navigate post-redirect evaluation. CDP Fetch
interception for true pre-flight withholding is not available in the current
architecture (Fetch.enable is scoped to the dialog bridge); this helper is the
testable policy core used by _post_redirect_block.

Same-origin redirects proceed. Cross-origin redirects require an existing
navigation acknowledgement for the destination origin (checked by the caller).
"""
from __future__ import annotations

import urllib.parse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "[::1]"}


def _origin(url: str) -> str:
    try:
        p = urllib.parse.urlparse(url)
    except Exception:
        return ""
    if not p.hostname or p.scheme.lower() not in ("http", "https"):
        return ""
    host = p.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default = {"http": 80, "https": 443}.get(p.scheme.lower())
    port = p.port
    port_part = f":{port}" if port and port != default else ""
    return f"{p.scheme.lower()}://{host}{port_part}"


def resolve_redirect_destination(base: str, location: str) -> str:
    try:
        return urllib.parse.urljoin(base, location)
    except Exception:
        return ""


def redirect_decision(initial_url: str, final_url: str) -> tuple[str, str]:
    """Return (decision, reason): 'allow' or 'require_ack'.

    Cross-origin (scheme/host/effective-port change) requires ack. Same-origin
    redirects proceed. Non-http(s) finals require ack (unknown).
    """
    a = _origin(initial_url)
    b = _origin(final_url)
    if not a or not b:
        return "require_ack", "unparseable or non-http destination"
    if a == b:
        return "allow", "same origin"
    return "require_ack", f"cross-origin {a} -> {b}"


def safe_destination_display(url: str) -> str:
    o = _origin(url)
    return o or "unknown destination"

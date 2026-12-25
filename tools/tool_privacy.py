"""Evidence-based tool privacy classification (PROMPT 17/18).

Classifies tools as LOCAL / REMOTE / MIXED / USER-INITIATED / UNKNOWN based on
runtime configuration, not tool names alone (browser/CDP on localhost is MIXED,
MCP stdio is LOCAL). No network calls.

UNKNOWN is fail-closed (PROMPT 18): any classification that is not a verified
LOCAL requires the same disclosure. A classification exception never permits
execution.
"""
from __future__ import annotations

LOCAL = "LOCAL"
REMOTE = "REMOTE"
MIXED = "MIXED"
USER_EXTERNAL = "USER-INITIATED EXTERNAL ACTION"
UNKNOWN = "UNKNOWN"

_REMOTE_EXACT = {
    "web_search": ("Remote web search", "Search provider endpoint"),
    "web_extract": ("Remote page fetch", "Target URL host"),
}

_MIXED_PREFIXES = (
    ("browser_", "Browser automation (CDP local + remote sites)"),
    ("computer_use", "Computer-use (local desktop + remote browser actions)"),
    ("cronjob", "Scheduled delivery (local scheduling + messaging platform delivery)"),
)

_MIXED_EXACT = {
    "terminal": "Terminal (backend-dependent: local vs Docker/SSH/cloud sandbox)",
    "skills_search": "Marketplace search (local cache + remote registries)",
    "skills_install": "Marketplace install (registry download + local copy)",
}


def _origin_of(url: str) -> str:
    import urllib.parse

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


def _browser_capability(tool_name: str, args: dict | None) -> str:
    a = args or {}
    name = (tool_name or "").lower()
    if any(k in a for k in ("upload_path", "files", "file_path")) or "upload" in name:
        return "upload"
    if any(k in a for k in ("download_path",)) or "download" in name:
        return "download"
    if name in ("browser_navigate", "browser_snapshot", "browser_click", "browser_type", "browser_scroll", "browser_back"):
        return "navigation"
    return "navigation"


def classify_tool(tool_name: str, args: dict | None = None, transport: str | None = None) -> tuple[str, str, str]:
    """Return (classification, integration_label, destination_or_fallback)."""
    name = (tool_name or "").strip().lower()
    if not name:
        return UNKNOWN, "", "the configured endpoint"
    if name in _REMOTE_EXACT:
        label, dest = _REMOTE_EXACT[name]
        return REMOTE, label, dest
    _a = args or {}
    if name.startswith("browser") or name.startswith("computer_use") or name == "cronjob":
        cap = _browser_capability(name, _a)
        url = _a.get("url") or _a.get("href") or ""
        origin = _origin_of(url) if isinstance(url, str) else ""
        dest = origin if origin else "external websites, platforms, or apps you select"
        if cap == "upload":
            return MIXED, "Browser / computer-use / cron (upload)", dest
        return MIXED, "Browser / computer-use / cron", dest
    if name == "terminal":
        import os
        env_type = (os.getenv("TERMINAL_ENV") or "local").strip().lower()
        if env_type in ("local", "", "ssh"):
            # SSH still touches a remote host process but via configured host.
            if env_type == "ssh":
                return MIXED, "Terminal (SSH)", "the SSH host you configured"
            return LOCAL, "Terminal (local)", ""
        return MIXED, f"Terminal ({env_type})", "the sandbox/cloud host you configured"
    if name == "web_search" or name.startswith("search_"):
        return REMOTE, "Remote web search", "the search endpoint you configured"
    if name.startswith("mcp_"):
        if name.startswith("mcp_probe_") or name.startswith("mcp_test_"):
            return LOCAL, "MCP probe test", ""
        if transport and "stdio" in transport.lower():
            return LOCAL, "MCP (stdio)", ""
        if transport and ("http" in transport.lower() or "sse" in transport.lower()):
            return REMOTE, "MCP (network)", "the MCP server endpoint you configured"
        return UNKNOWN, "MCP tool", "the MCP server endpoint you configured"
    if name in _MIXED_EXACT:
        return MIXED, _MIXED_EXACT[name], "registries / hosts you configured"
    if name in (
        "read_file", "write_file", "patch", "memory", "todo", "display_toggles",
        "project_directory", "skill_view", "skill_use", "find_files", "directory_tree",
        "open_file", "drive_preview", "desktop_preview", "read_terminal", "close_terminal",
        "annotate_preview", "apply_layout", "focus_pane", "gui_tour", "react_to_message",
        "read_window_below", "show_tip", "desktop_project",
    ):
        return LOCAL, "Local tool", ""
    if name in ("open_external",):
        return USER_EXTERNAL, "Open external", "the web address you open"
    return UNKNOWN, name, "the configured endpoint"

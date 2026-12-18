"""Repository-level policy test enforcing strict Nous/Hermes URL isolation.

Only ``https://hermes-agent.nousresearch.com`` (and its documented GitHub Pages
marketplace mirror ``https://nousresearch.github.io``) is permitted, and
exclusively inside the Skills/Plugins Marketplace catalogue integration.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

SKIP_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "audit-results",
    "dist",
    "dist-electron",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "build",
}

SCAN_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".json", ".yml", ".yaml",
    ".toml", ".sh", ".ps1", ".bat", ".html",
}

APPROVED_MARKETPLACE_FILES = {
    "apps/desktop/electron/hub-iframe-policy.ts",
    "apps/desktop/electron/main.ts",
    "apps/desktop/src/app/capabilities/index.test.tsx",
    "apps/desktop/src/app/capabilities/plugins/plugins-tab.test.tsx",
    "apps/desktop/src/app/capabilities/skills/embedded-hub-picker.tsx",
    "apps/desktop/src/lib/plugin-catalog.ts",
    "apps/desktop/src/plugins/beam-bots/skills-hub-picker.test.tsx",
    "apps/desktop/src/plugins/beam-bots/skills-hub.tsx",
    "beam_cli/plugin_catalog.py",
}

NOUS_HOST_RE = re.compile(r"https?://([a-z0-9.-]*nousresearch\.(?:com|github\.io)|nousresearch\.github\.io)\b", re.IGNORECASE)


def _iter_maintained_files():
    for dirpath, dirnames, filenames in os.walk(REPO_ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".dist-")]
        for fname in filenames:
            p = Path(dirpath) / fname
            if p.suffix.lower() not in SCAN_EXTS:
                continue
            rel = p.relative_to(REPO_ROOT).as_posix()
            if rel.startswith(("plugin-catalog/", "docs/", "evals/", "tests/fixtures/")):
                continue
            if rel == "tests/beam_cli/test_marketplace_url_policy.py":
                continue
            yield rel, p


def test_no_prohibited_nous_urls_and_marketplace_isolation() -> None:
    violations: list[str] = []
    for rel, path in _iter_maintained_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for lineno, line in enumerate(text.splitlines(), 1):
            for m in NOUS_HOST_RE.finditer(line):
                host = m.group(1).lower()
                if ".evil." in line.lower():
                    continue
                if host == "hermes-agent.nousresearch.com":
                    if rel not in APPROVED_MARKETPLACE_FILES:
                        violations.append(f"{rel}:{lineno}: marketplace host {host} outside approved files")
                else:
                    violations.append(f"{rel}:{lineno}: prohibited Nous host {host}")
    assert not violations, "Prohibited Nous/Hermes URLs found:\n" + "\n".join(violations)


def test_backend_imports_without_nous_marketplace() -> None:
    import beam_cli.plugins
    import beam_cli.skills_hub
    import beam_cli.web_server

    assert beam_cli.web_server.app is not None
    assert hasattr(beam_cli.plugins, "discover_plugins")
    assert hasattr(beam_cli.skills_hub, "__name__")

"""Idle scratch-directory pruning and process reaping helpers."""

from __future__ import annotations

import logging
import os
import shutil
import signal
import subprocess
from pathlib import Path

logger = logging.getLogger("beam_constants")

_PRUNE_LOG_MAX_BYTES = 1024 * 1024


def _escape_log_path(path: Path | str | bytes) -> str:
    text = os.fsdecode(path) if isinstance(path, bytes) else str(path)
    return text.encode("unicode_escape").decode("ascii", errors="replace")


def _append_prune_log(log_file: Path | None, line: str) -> None:
    if log_file is None:
        return
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            if log_file.exists() and log_file.stat().st_size >= _PRUNE_LOG_MAX_BYTES:
                rotated = log_file.with_name(f"{log_file.name}.1")
                try:
                    os.rename(log_file, rotated)
                except FileNotFoundError:
                    pass
                except OSError:
                    pass
        except OSError:
            pass
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(line.rstrip("\n") + "\n")
    except OSError:
        pass


def subtree_touched_since(path: Path, cutoff: float) -> bool:
    """Return True if *path* or any descendant was modified at or after *cutoff*.

    Fails closed (returns True) on permission/stat/scandir errors so unreadable
    subtrees are never deleted.
    """
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if st.st_mtime >= cutoff:
        return True
    if not os.path.isdir(path):
        return False
    stack = [str(path)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        est = entry.stat(follow_symlinks=False)
                    except OSError:
                        return True
                    if est.st_mtime >= cutoff:
                        return True
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                    except OSError:
                        return True
        except OSError:
            return True
    return False


def reap_processes_rooted_in(entry: Path, log_file: Path | None = None) -> int:
    """Best-effort terminate any OS processes whose cwd is inside *entry*."""
    killed = 0
    try:
        target = os.path.realpath(entry)
    except OSError:
        return 0
    if os.name == "posix":
        proc_dir = Path("/proc")
        if proc_dir.is_dir():
            for pid_dir in proc_dir.iterdir():
                if not pid_dir.name.isdigit():
                    continue
                pid = int(pid_dir.name)
                if pid == os.getpid():
                    continue
                try:
                    cwd = os.path.realpath(pid_dir / "cwd")
                except OSError:
                    continue
                if cwd == target or cwd.startswith(target + os.sep):
                    try:
                        os.kill(pid, signal.SIGTERM)
                        killed += 1
                        _append_prune_log(log_file, f"sent TERM pid={pid} cwd={cwd!r}")
                    except OSError:
                        pass
    elif os.name == "nt":
        try:
            import psutil  # type: ignore[import-untyped]
            for proc in psutil.process_iter(["pid"]):
                if proc.pid == os.getpid():
                    continue
                try:
                    cwd = os.path.realpath(proc.cwd())
                except Exception:
                    continue
                if cwd == target or cwd.startswith(target + os.sep):
                    try:
                        proc.terminate()
                        killed += 1
                        _append_prune_log(log_file, f"sent TERM pid={proc.pid} cwd={cwd!r}")
                    except Exception:
                        pass
        except ImportError:
            pass
    return killed


def _release_git_worktrees(entry: Path) -> None:
    if not entry.is_dir():
        return
    try:
        git_files = [p for p in entry.rglob(".git") if p.is_file()]
    except OSError:
        return
    for git_file in git_files:
        try:
            text = git_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if line.startswith("gitdir:"):
                gitdir = Path(line.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = (git_file.parent / gitdir).resolve()
                # Walk up to repo .git if this is .git/worktrees/<name>
                if gitdir.parent.name == "worktrees":
                    repo_git = gitdir.parent.parent
                    try:
                        subprocess.run(
                            ["git", f"--git-dir={repo_git}", "worktree", "prune"],
                            capture_output=True,
                            check=False,
                            stdin=subprocess.DEVNULL,
                            timeout=5,
                        )
                    except Exception:
                        pass
                    shutil.rmtree(gitdir, ignore_errors=True)
                break


def prune_idle_entries(
    root: Path,
    max_idle_hours: float,
    skip_names: frozenset[str] = frozenset(),
    log_file: Path | None = None,
) -> int:
    """Remove top-level entries under *root* idle for at least *max_idle_hours*."""
    import time

    if not root.is_dir():
        return 0
    cutoff = time.time() - (max_idle_hours * 3600)
    removed = 0
    try:
        entries = list(root.iterdir())
    except OSError:
        return 0
    for entry in entries:
        if entry.name in skip_names:
            continue
        if subtree_touched_since(entry, cutoff):
            continue
        reap_processes_rooted_in(entry, log_file)
        _release_git_worktrees(entry)
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            if entry.exists():
                raise PermissionError("entry still exists")
            removed += 1
            _append_prune_log(log_file, f"removed '{_escape_log_path(entry)}' (idle)")
        except OSError as exc:
            _append_prune_log(log_file, f"could not fully remove '{_escape_log_path(entry)}': {exc}")
    return removed

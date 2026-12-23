"""BeamCLI facade + cli.py-owned state.

``BeamCLI`` (REPL loop, config, slash dispatch) itself lives here; behaviour is
implemented in the ``beam_cli/cli_*_mixin.py`` mixins bound onto the class. Every
module-level helper owned by a topical sibling is re-exported so existing
``from cli import ...`` sites keep resolving.
"""

from __future__ import annotations

import atexit
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from beam_cli.cli_init_mixin import CLIInitMixin
from beam_cli.cli_commands_mixin import CLICommandsMixin
from beam_cli.cli_chat_turn_mixin import CLIChatTurnMixin
from beam_cli.cli_session_mixin import CLISessionMixin
from beam_cli.cli_stream_mixin import CLIStreamMixin
from beam_cli.cli_terminal_mixin import CLITerminalMixin
from beam_cli.cli_tui_mixin import CLITuiMixin
from beam_cli.cli_tui_runtime_mixin import CLITuiRuntimeMixin
from beam_cli.cli_voice_mixin import CLIVoiceMixin
from beam_cli.cli_info_mixin import CLIInfoMixin
from beam_cli.cli_modal_mixin import CLIModalMixin
from beam_cli.cli_loops_mixin import CLILoopsMixin
from beam_cli.cli_model_switch_mixin import CLIModelSwitchMixin
from beam_cli.cli_agent_setup_mixin import CLIAgentSetupMixin
from beam_cli.cli_process_notifications import CLIProcessNotificationsMixin
from beam_cli.cli_status_bar_mixin import CLIStatusBarMixin

# Log-record parity with the origin module.
logger = logging.getLogger("cli")

# Central registry / platform helpers used by dispatch.
from beam_cli.commands import COMMAND_REGISTRY, resolve_command
from agent.i18n import t

# ─── Re-exports from topical siblings ──────────────────────────────────────────
from agent.markdown_tables import realign_markdown_tables
from agent.skill_bundles import get_skill_bundles
from agent.skill_commands import get_skill_commands, build_preloaded_skills_prompt
from agent.usage_pricing import format_duration_compact, format_token_count_compact
from beam_cli.banner import _DIM, _RST
from beam_cli.cli_auto_maintenance import (
    _run_checkpoint_auto_maintenance,
    _run_state_db_auto_maintenance,
)
from beam_cli.cli_config_load import (
    _AUXILIARY_TASK_ENV,
    _CWD_PLACEHOLDERS,
    _TERMINAL_ENV_MAPPINGS,
    _cli_config_defaults,
    _init_logging_and_display_from_config,
    _load_prefill_messages,
    _merge_file_config,
    _mirror_config_to_env,
    _parse_reasoning_config,
    _parse_service_tier_config,
    _resolve_prefill_messages_file,
    load_cli_config,
)
from beam_cli.cli_render import (
    ChatConsole,
    _ACCENT,
    _ACCENT_ANSI_DEFAULT,
    _BOLD,
    _DA1_REPLY_RE,
    _FALSE_RE,
    _LIGHT_DEFAULT_TERM_PROGRAMS,
    _LIGHT_MODE_REMAP_UPPER,
    _REASONING_TAGS,
    _STREAM_PAD,
    _STREAM_PARTIAL_PREVIEW_LEN,
    _TOOL_CALL_TAGS,
    _TRUE_RE,
    _WINDOWS_PATH_WITH_DOT_SEGMENT_RE,
    _accent_hex,
    _append_blank_panel_line,
    _append_panel_line,
    _assistant_content_as_text,
    _assistant_copy_text,
    _build_compact_banner,
    _clear_output_history,
    _cli_visible_print,
    _cprint,
    _heal_cooked_mode_drift,
    _hex_to_ansi,
    _install_skin_light_mode_hook,
    _luminance_from_hex,
    _maybe_remap_for_light_mode,
    _output_history_recording,
    _panel_box_width,
    _post_stream_transform_output,
    _prepend_note_to_message,
    _preserve_windows_dot_segments_for_markdown,
    _pt_app_is_running,
    _pt_print_ansi,
    _query_osc11_background,
    _record_output_history,
    _record_output_history_entry,
    _render_final_assistant_content,
    _rich_text_from_ansi,
    _set_chrome_floor,
    _strip_markdown_syntax,
    _strip_reasoning_tags,
    _terminal_columns,
    _terminal_reflows,
    _terminal_width_for_streaming,
    _wrap_panel_text,
    _wrap_panel_text_keep_ws,
)
from beam_cli.cli_single_query import _run_single_query_mode
import shutil
from beam_cli.worktree_ops import (
    _git_repo_root,
    _prune_stale_worktrees,
    _repo_is_shallow,
    _setup_worktree,
    _worktree_has_unpushed_commits,
    release_lsp_clients,
)
try:
    from prompt_toolkit.patch_stdout import patch_stdout
except ImportError:
    patch_stdout = None  # type: ignore[assignment]
from beam_cli.cli_shutdown import (
    _CLEANUP_STEPS,
    _arm_exit_watchdog,
    _emit_interrupted_session_end,
    _exit_watchdog_timeout,
    _finalize_single_query,
    _float_env,
    _flush_logging_and_stdio,
    _flush_one_shot_session_store,
    _invoke_interrupted_session_end,
    _interrupt_async_delegations,
    _notify_session_finalize,
    _notify_single_query_session_finalize,
    _oneshot_agent_and_session,
    _shutdown_agent_memory_provider,
    _shutdown_cached_aux_clients,
    _shutdown_mcp_servers,
    _should_emit_cleanup_session_finalize,
    _stop_cli_wake_word,
    _sync_process_session_id,
    _wait_for_oneshot_background_completions,
)
from beam_cli.cli_single_query import (
    _TERMINAL_PROVIDER_REASONS,
    _TRANSIENT_PROVIDER_REASONS,
    _collect_kanban_task_images,
    _configure_quiet_agent,
    _int_or,
    _interrupt_agent_for_signal,
    _route_single_query_images,
    _run_kanban_goal_loop_chat,
    _run_kanban_goal_loop_q,
    _run_quiet_single_query,
    _single_query_exit_code,
    _sync_cli_session_id_from_agent,
)
from beam_cli.cli_terminal_input import (
    _BACKSLASH_LINE_CONTINUATION_RE,
    _DSR_CPR_ESC_RE,
    _DSR_CPR_VISIBLE_RE,
    _EXTENDED_ENTER_KEYS_SEQ,
    _IMAGE_EXTENSIONS,
    _MODIFY_OTHER_KEYS_SEQ,
    _SGR_MOUSE_BARE_RE,
    _SGR_MOUSE_ESC_RE,
    _SGR_MOUSE_VISIBLE_RE,
    _TERMINAL_INPUT_MODE_RESET_SEQ,
    _apply_backslash_line_continuation,
    _bind_prompt_submit_keys,
    _build_cpr_disabled_output,
    _cli_multiline_shortcuts_enabled,
    _collect_query_images,
    _detect_file_drop,
    _disable_prompt_toolkit_cpr_warning,
    _enable_extended_enter_keys,
    _estimate_tui_input_height,
    _file_drop_result,
    _format_image_attachment_badges,
    _is_backslash_line_continuation,
    _is_ghostty_terminal,
    _preserve_ctrl_enter_newline,
    _resolve_attachment_path,
    _select_classic_cli_pt_output,
    _should_auto_attach_clipboard_image_on_paste,
    _split_path_input,
    _status_bar_visible_from_display_config,
    _strip_leaked_terminal_responses_with_meta,
    _terminal_may_leak_cpr,
    _terminal_supports_extended_enter_keys,
    _termux_example_image_path,
)
from beam_cli.worktree_ops import _maintain_pack_health


def _cleanup_worktree(wt_info: dict | None) -> None:
    """Clean up an interactive/session worktree on exit unless it has unsaved work."""
    if not wt_info:
        return
    wt_path = wt_info.get("path")
    branch = wt_info.get("branch")
    repo_root = wt_info.get("repo_root")
    if not wt_path or not repo_root or not os.path.exists(wt_path):
        return
    release_lsp_clients(wt_path)
    from beam_cli.worktree_ops import _git, _git_quiet, _worktree_is_dirty
    from beam_constants import noninteractive_git_env

    dirty = _worktree_is_dirty(wt_path, repo_root)
    if dirty or _worktree_has_unpushed_commits(wt_path):
        reason = "uncommitted changes" if dirty else "unpushed commits"
        _cprint(f"  Worktree preserved ({reason}): {wt_path}")
        return
    _git_quiet(["worktree", "unlock", wt_path], repo_root)
    res = _git(["worktree", "remove", wt_path], repo_root, timeout=15)
    if res.returncode != 0:
        import shutil
        shutil.rmtree(wt_path, ignore_errors=True)
        _git_quiet(["worktree", "prune"], repo_root)
    if branch:
        del_res = _git(["branch", "-d", branch], repo_root,
                       stdin=subprocess.DEVNULL, env=noninteractive_git_env())
        if del_res.returncode != 0:
            _git_quiet(["branch", "-D", branch], repo_root,
                       stdin=subprocess.DEVNULL, env=noninteractive_git_env())
    _cprint(f"  Worktree cleaned up: {wt_path}")
from model_tools import get_tool_definitions
from tools.skills_tool import set_secret_capture_callback
from tools.terminal_tool import set_approval_callback, set_sudo_password_callback
from toolsets import validate_toolset

# Imported late-binding aliases for names whose defining module may be absent in
# partial exports; re-export only when importable.
try:
    from beam_cli.gateway_windows import _beam_home as _windows_beam_home
except Exception:
    _windows_beam_home = None  # type: ignore

# ─── cli.py-owned mutable module state (see AGENTS.md: these stay in cli.py) ───
from beam_constants import get_beam_home as _get_beam_home

_beam_home = Path(_get_beam_home())
CLI_CONFIG = load_cli_config()

_LIGHT_MODE_CACHE = None  # sticky light/dark detection result
_OUTPUT_HISTORY = deque(maxlen=200)
_OUTPUT_HISTORY_ENABLED = True
_OUTPUT_HISTORY_SUPPRESSED = 0
_OUTPUT_HISTORY_REPLAYING = False
_cleanup_done = False
_cleanup_in_progress = False
_active_agent_ref = None
_signal_watchdog_armed = False
_single_query_finalize_attempted_session_ids = set()
_handed_off_session_ids = set()
_cli_wake_owner = None
_tui_input_modes_active = False
_session_end_messages = []
_skill_commands = {}

# prompt_toolkit print/input bindings (rebound on every import/reload).
try:
    from prompt_toolkit import print_formatted_text as _pt_print
except Exception:
    def _pt_print(*args, **kwargs):  # type: ignore[no-redef]
        print(*args, **kwargs)

try:
    from prompt_toolkit.formatted_text import ANSI as _PT_ANSI
except Exception:
    _PT_ANSI = str  # type: ignore

try:
    from prompt_toolkit.enums import EditingMode
except Exception:
    EditingMode = None  # type: ignore

try:
    from prompt_toolkit.cursor_shapes import CursorShape as _CursorShape
    _STEADY_CURSOR = _CursorShape.BLOCK
except Exception:
    _STEADY_CURSOR = None

_COMMAND_SPINNER_FRAMES = list("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏")

_OSC_ESCAPE_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_PASTE_REF_RE = re.compile(
    r"\[Pasted text #\d+: \d+ lines(?:\s*(?:→|->)\s*.+?)?\]"
)


def _cli():
    import cli as _self

    return _self


def _normalize_moa_model(model):
    """Map a ``moa:<preset>`` model string to (``moa``, preset).

    Non-MoA strings pass through as (``None``, original); ``None`` as (``None``, ``None``)."""
    if model is None:
        return (None, None)
    if not isinstance(model, str):
        return (None, model)
    if model.startswith("moa:"):
        return ("moa", model[4:])
    return (None, model)


def _split_model_config_default(value):
    """Split a config ``model.default`` value into (model, provider|None).

    A dict carries its own provider; a string is provider-less."""
    if isinstance(value, dict):
        model = value.get("model") or value.get("default") or ""
        provider = value.get("provider") or None
        return (str(model), str(provider) if provider else None)
    return (str(value or ""), None)


def _looks_like_slash_command(text) -> bool:
    """Whether *text* opens with a slash command token (``/name``)."""
    if not isinstance(text, str):
        return False
    s = text.lstrip()
    return len(s) >= 2 and s[0] == "/" and (s[1].isalnum() or s[1] in "_-")


def _slash_args(cmd_original: str) -> str:
    """Argument text after the slash command word (``/queue add x`` -> ``add x``)."""
    if not isinstance(cmd_original, str):
        return ""
    s = cmd_original.lstrip()
    if not s.startswith("/"):
        return s.strip()
    parts = s.split(None, 1)
    return parts[1] if len(parts) > 1 else ""


def _reverse_alias_for_display(model_name: str) -> str:
    """User's short alias for a model id, or the id unchanged when unaliased."""
    try:
        from beam_cli.model_switch import _load_direct_aliases

        for alias_name, alias in _load_direct_aliases().items():
            alias_model = getattr(alias, "model", "") or ""
            provider = getattr(alias, "provider", "") or ""
            if not alias_model:
                continue
            if model_name == alias_model or (provider and model_name == f"{provider}/{alias_model}"):
                return alias_name
    except Exception:
        pass
    return model_name


def _strip_leaked_bracketed_paste_wrappers(text):
    """Strip leaked bracketed-paste wrappers, preserving multiline content.

    Handles canonical (ESC [200~ … ESC[201~), visible (``^[[200~``), degraded
    (``[200~`` / ``[201~``) and fragment (``00~`` / ``01~``) wrappers."""
    if not isinstance(text, str) or not text:
        return text
    text = re.sub(r"\x1b\[200~", "", text)
    text = re.sub(r"\x1b\[201~", "", text)
    text = re.sub(r"\^\[\[200~", "", text)
    text = re.sub(r"\^\[\[201~", "", text)
    text = re.sub(r"(?:^|(?<=\s))\[200~", "", text)
    text = re.sub(r"\[201~(?=\s|$)", "", text)
    text = re.sub(r"(?:^|(?<=\s))00~", "", text)
    text = re.sub(r"01~(?=\s|$|[^\w])", "", text)
    return text


def _should_seed_interactive(query, image, quiet: bool = False, oneshot: bool = False) -> bool:
    """Whether ``-q`` should seed an interactive session (real TTY only)."""
    if quiet or oneshot:
        return False
    if not (query or image):
        return False
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except Exception:
        return False


def _detect_light_mode() -> bool:
    """Sticky light/dark detection (cached in ``_LIGHT_MODE_CACHE``)."""
    global _LIGHT_MODE_CACHE
    if _LIGHT_MODE_CACHE is not None:
        return _LIGHT_MODE_CACHE
    try:
        from beam_cli.cli_render import _detect_light_mode_uncached

        _LIGHT_MODE_CACHE = bool(_detect_light_mode_uncached())
    except Exception:
        _LIGHT_MODE_CACHE = False
    return _LIGHT_MODE_CACHE


def save_config_value(key: str, value) -> bool:
    """Persist one dotted config key via the atomic round-trip YAML writer.

    Resolves the target live via ``get_beam_home()`` (never the repo template);
    returns True/False and never raises."""
    try:
        from beam_constants import get_beam_home

        config_path = Path(get_beam_home()) / "config.yaml"
        from utils import atomic_roundtrip_yaml_update

        atomic_roundtrip_yaml_update(config_path, key, value)
        return True
    except Exception:
        return False


# ─── Output history (replay buffer for Ctrl+L / resize redraws) ─────────────────
def _configure_output_history(enabled: bool = True, max_lines: int = 200) -> None:
    """(Re)build the replay buffer; disabling clears it."""
    global _OUTPUT_HISTORY, _OUTPUT_HISTORY_ENABLED
    _OUTPUT_HISTORY_ENABLED = bool(enabled)
    try:
        n = int(max_lines)
    except (TypeError, ValueError):
        n = 200
    _OUTPUT_HISTORY = deque(maxlen=n if n > 0 else 200)
    if not enabled:
        _OUTPUT_HISTORY.clear()


@contextmanager
def _suspend_output_history():
    """Suppress history recording inside the block (nested-safe)."""
    global _OUTPUT_HISTORY_SUPPRESSED
    _OUTPUT_HISTORY_SUPPRESSED += 1
    try:
        yield
    finally:
        _OUTPUT_HISTORY_SUPPRESSED -= 1


def _replay_output_history(fit=None, output=None) -> None:
    """Replay recorded output rows (callable entries are re-rendered at current width)."""
    global _OUTPUT_HISTORY_REPLAYING
    if _OUTPUT_HISTORY_REPLAYING:
        return
    _OUTPUT_HISTORY_REPLAYING = True
    try:
        for entry in list(_OUTPUT_HISTORY):
            if callable(entry):
                try:
                    rendered = entry()
                except Exception:
                    continue
                if isinstance(rendered, list):
                    text = "\n".join(str(line) for line in rendered)
                elif rendered is None:
                    continue
                else:
                    text = str(rendered)
            else:
                text = entry if isinstance(entry, str) else str(entry)
            _pt_print(_PT_ANSI(text))
    finally:
        _OUTPUT_HISTORY_REPLAYING = False


def _ensure_skill_commands() -> dict:
    """Current skill slash commands mapping (cached in ``_skill_commands``)."""
    global _skill_commands
    try:
        cmds = get_skill_commands()
        if isinstance(cmds, dict) and cmds:
            _skill_commands = cmds
    except Exception:
        pass
    return dict(_skill_commands) if isinstance(_skill_commands, dict) else {}


def _prepare_deferred_agent_startup() -> None:
    """Hook point for deferred agent startup (runs before the first agent build)."""
    return


class _ChatTurn:
    """Mutable per-turn carrier threaded through the chat-turn phases."""

    def __init__(self, **fields):
        self.mute_notification_reply = False
        self.box_opened = False
        self.result = None
        self.split = None
        self.stop_event = None
        self.stream_callback = None
        self.text_queue = None
        self.thinking_started = False
        self.tts_normal_exit = False
        self.tts_thread = None
        self.use_streaming_tts = False
        self.voice_prefix = ""
        for key, value in fields.items():
            setattr(self, key, value)


class _VoiceInputMessage(str):
    """A str carrying spoken-transcript text (``.text``); flagged as voice input."""

    __slots__ = ("text",)

    def __new__(cls, text=""):
        text = "" if text is None else str(text)
        obj = str.__new__(cls, text)
        obj.text = text
        return obj


class _SeededQueryMessage:
    """A ``-q`` prompt seeded into an interactive session (literal first turn)."""

    __slots__ = ("images", "text")

    def __init__(self, text, images=None):
        self.text = "" if text is None else str(text)
        self.images = images


# ─── Terminal / browser teardown steps for _run_cleanup ───────────────────────
def _cleanup_all_terminals() -> None:
    try:
        from tools.terminal_tool_lifecycle import cleanup_all_environments

        cleanup_all_environments()
    except Exception:
        try:
            from tools.terminal_tool_lifecycle import cleanup_vm

            cleanup_vm()
        except Exception:
            pass


def _cleanup_all_browsers() -> None:
    try:
        from tools.browser_tool_lifecycle import cleanup_all_browsers

        cleanup_all_browsers()
    except Exception:
        pass


def _reset_terminal_input_modes_on_exit() -> None:
    """Emit the terminal input-mode reset as cleanup's first step (never raises)."""
    global _tui_input_modes_active
    if not _tui_input_modes_active:
        return
    _tui_input_modes_active = False
    try:
        if sys.stdout.isatty():
            sys.stdout.write(_TERMINAL_INPUT_MODE_RESET_SEQ)
            sys.stdout.flush()
            return
    except Exception:
        pass
    try:
        with open("/dev/tty", "w") as tty:
            tty.write(_TERMINAL_INPUT_MODE_RESET_SEQ)
    except Exception:
        pass


def _arm_exit_watchdog_on_shutdown_signal() -> None:
    """Arm the exit watchdog from SIGTERM/SIGHUP handlers (idempotent, never raises)."""
    global _signal_watchdog_armed
    if _signal_watchdog_armed:
        return
    _signal_watchdog_armed = True
    try:
        _arm_exit_watchdog(timeout_s=2 * _exit_watchdog_timeout(), from_signal=True)
    except Exception:
        pass


def _run_cleanup(notify_session_finalize: bool = True) -> None:
    """Once-only shutdown teardown (also wired to ``atexit``).

    Terminal-mode reset runs first (even when a later step raises), then the
    ordered ``_CLEANUP_STEPS``, memory-provider shutdown, and the session
    finalize banner (handed-off sessions are skipped by the finalize guard)."""
    global _cleanup_done, _cleanup_in_progress
    if _cleanup_done:
        return
    _cleanup_done = True
    _cleanup_in_progress = True
    try:
        _reset_terminal_input_modes_on_exit()
    except Exception:
        pass
    try:
        _arm_exit_watchdog()
    except Exception:
        pass
    for name, exc_type in _CLEANUP_STEPS:
        fn = globals().get(name)
        if fn is None:
            continue
        try:
            fn()
        except exc_type:
            logger.debug("cleanup step %s failed", name, exc_info=True)
        except BaseException:
            logger.debug("cleanup step %s failed", name, exc_info=True)
    try:
        _shutdown_agent_memory_provider(_active_agent_ref)
    except Exception:
        logger.debug("memory provider shutdown failed", exc_info=True)
    if notify_session_finalize and _active_agent_ref is not None:
        try:
            session_id = getattr(_active_agent_ref, "session_id", None)
            if _should_emit_cleanup_session_finalize(session_id):
                platform = getattr(_active_agent_ref, "platform", None) or "cli"
                messages = _notify_session_finalize(
                    session_id=session_id, platform=platform, reason="shutdown"
                )
                if messages:
                    _session_end_messages.extend(messages)
        except Exception:
            logger.debug("session finalize failed", exc_info=True)


_active_worktree: dict | None = None

class BeamCLI(
    CLICommandsMixin,
    CLIInitMixin,
    CLISessionMixin,
    CLIChatTurnMixin,
    CLIStreamMixin,
    CLITerminalMixin,
    CLITuiMixin,
    CLITuiRuntimeMixin,
    CLIVoiceMixin,
    CLIInfoMixin,
    CLIModalMixin,
    CLILoopsMixin,
    CLIModelSwitchMixin,
    CLIAgentSetupMixin,
    CLIProcessNotificationsMixin,
    CLIStatusBarMixin,
):
    """The interactive Beam CLI (REPL + slash dispatch + TUI)."""

    disabled_toolsets: list[str] = []
    _slash_metrics_surface: str | None = None

    @classmethod
    def _slash_handler(cls, name: str):
        return cls._SLASH_DISPATCH.get(name)

    def _claim_active_session(self, surface: str = "cli", *, stderr: bool = False) -> bool:
        from beam_cli.active_sessions import try_acquire_active_session

        lease, refusal = try_acquire_active_session(
            session_id=getattr(self, "session_id", "") or "",
            surface=surface,
            config=getattr(self, "config", None) or CLI_CONFIG,
        )
        self._active_session_lease = lease
        if refusal is not None:
            msg = str(refusal)
            if stderr:
                print(msg, file=sys.stderr)
                reason = getattr(refusal, "reason", None)
                if reason:
                    print(f"beam-refusal-reason: {reason}", file=sys.stderr)
            else:
                self._console_print(f"[red]{msg}[/]")
            return False
        return True

    def _release_active_session(self) -> None:
        lease = getattr(self, "_active_session_lease", None)
        if lease is not None:
            try:
                lease.release()
            finally:
                self._active_session_lease = None

    _SLASH_DISPATCH = {
        "quit": ("_cmd_exit", True),
        "config": ("show_config", False),
        "model": ("_handle_model_switch", True),
        "moa": ("_cmd_moa", True),
        "queue": ("_cmd_queue", True),
        "yolo": ("_toggle_yolo", False),
    }

    def __init__(
        self,
        model=None,
        toolsets=None,
        provider=None,
        reasoning=None,
        api_key=None,
        base_url=None,
        max_turns=None,
        run_budget=None,
        checkpoints=None,
        pass_session_id=None,
        ignore_rules=None,
        resume=None,
        compact=None,
        verbose=None,
        **kwargs,
    ):
        if resume is None and kwargs.get("session_id"):
            resume = kwargs["session_id"]
        self.is_slash_worker = False
        self._slash_metrics_surface = None
        self._init_display_options(verbose, compact)
        self._init_model_routing(
            model, toolsets, provider, reasoning, api_key, base_url,
            max_turns, run_budget, checkpoints, pass_session_id, ignore_rules,
        )
        self._init_runtime_state(resume)

    def finalize_preloaded_skills(self) -> None:
        """Join the background --skills preload thread and fold prompt into system_prompt."""
        if getattr(self, "_preload_skills_finalized", False):
            return
        thread = getattr(self, "_preload_skills_thread", None)
        if thread is not None and thread.is_alive():
            thread.join()
        err = getattr(self, "_preload_skills_error", None)
        if err is not None:
            raise err
        res = getattr(self, "_preload_skills_result", None)
        if res is not None:
            prompt_text, loaded_names, unknown_names = res
            if unknown_names and not loaded_names:
                raise ValueError(f"Unknown skill(s): {', '.join(unknown_names)}")
            if prompt_text:
                base_prompt = getattr(self, "system_prompt", "") or ""
                self.system_prompt = f"{base_prompt}\n\n{prompt_text}".strip()
            if loaded_names:
                self.preloaded_skills = list(loaded_names)
        self._preload_skills_finalized = True

    def _install_tool_callbacks(self) -> None:
        """Register CLI approval and secret capture callbacks on the tools."""
        try:
            from tools.terminal_tool import set_approval_callback, set_sudo_password_callback
            from tools.skills_tool import set_secret_capture_callback
            if hasattr(self, "_sudo_password_callback"):
                set_sudo_password_callback(self._sudo_password_callback)
            if hasattr(self, "_approval_callback"):
                set_approval_callback(self._approval_callback)
            if hasattr(self, "_secret_capture_callback"):
                set_secret_capture_callback(self._secret_capture_callback)
        except Exception:
            pass

    def show_config(self) -> None:
        from beam_cli.config import show_config as _show_config

        _show_config()

    def _dispatch_to_target(self, canonical: str, cmd_original: str) -> bool:
        import inspect

        entry = getattr(type(self), "_SLASH_DISPATCH", BeamCLI._SLASH_DISPATCH).get(canonical)
        if entry is not None:
            method_name = entry[0]
        elif callable(getattr(self, f"_cmd_{canonical}", None)):
            method_name = f"_cmd_{canonical}"
        elif callable(getattr(self, f"_handle_{canonical}_command", None)):
            method_name = f"_handle_{canonical}_command"
        else:
            return self._process_unregistered_slash(cmd_original, cmd_original)
        target = getattr(self, method_name, None)
        if target is None or not callable(target):
            return self._process_unregistered_slash(cmd_original, cmd_original)
        takes_arg = True
        forced = entry[1] if entry is not None else None
        if forced is not None:
            takes_arg = bool(forced)
        else:
            import types

            if isinstance(target, types.MethodType) or inspect.isfunction(target):
                try:
                    params = [
                        p for p in inspect.signature(target).parameters.values()
                        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
                    ]
                    # ``target`` is bound, so only methods declaring a real arg positional slot count.
                    takes_arg = bool(params)
                except (TypeError, ValueError):
                    takes_arg = True
            else:
                # Mock objects and other callables: pass the raw command through.
                takes_arg = True
        result = target(cmd_original) if takes_arg else target()
        return result is not False

    def process_command(self, cmd_original: str) -> bool:
        """Dispatch one slash command; False means the REPL should exit."""
        if not isinstance(cmd_original, str):
            return True
        stripped = cmd_original.strip()
        if not stripped.startswith("/") or len(stripped) < 2:
            return True
        parts = stripped.split(None, 1)
        name_token = parts[0][1:]
        typed = name_token.lower()
        args_raw = parts[1] if len(parts) > 1 else ""

        cmd_def = resolve_command(typed)
        canonical = None
        if cmd_def is not None:
            canonical = cmd_def.name
        else:
            canonical = self._prefix_match_or_ambiguous(typed, cmd_original)
            if canonical == "__skill__":
                return True
            if canonical is None:
                return self._process_unregistered_slash(cmd_original, cmd_original)

        if canonical != "resume":
            try:
                self._pending_resume_sessions = None
            except Exception:
                pass

        try:
            from beam_cli import plugins as _plugins

            _plugins.fire_pre_command_hook(
                surface="cli",
                command=canonical,
                alias_used=typed,
                args_raw=args_raw,
                session_key=getattr(self, "session_id", None),
            )
        except Exception:
            pass
        if hasattr(self, "_dispatch_to_target"):
            return self._dispatch_to_target(canonical, cmd_original)
        return BeamCLI._dispatch_to_target(self, canonical, cmd_original)

    def _prefix_match_or_ambiguous(self, typed: str, cmd_original: str):
        """Resolve a typed prefix to a canonical name ('__skill__' / None when handled)."""
        if not typed:
            return None
        candidates = []  # (len, kind, target)
        for cmd_def in COMMAND_REGISTRY:
            names = (cmd_def.name, *cmd_def.aliases)
            for nm in names:
                if nm.startswith(typed) and nm != typed:
                    candidates.append((len(nm), "cmd", cmd_def.name, nm))
        try:
            skills = _skill_commands or _ensure_skill_commands()
        except Exception:
            skills = {}
        for key in skills:
            nm = key.lstrip("/")
            if nm == typed:
                return self._dispatch_skill_command(key, cmd_original) or "__skill__"
            if nm.startswith(typed):
                candidates.append((len(nm), "skill", key, nm))
        if not candidates:
            return None
        shortest_len = min(c[0] for c in candidates)
        shortest = [c for c in candidates if c[0] == shortest_len]
        if len(shortest) > 1:
            names = sorted({"/" + c[3] for c in shortest})
            _cprint(f"  Ambiguous command: {cmd_original}. Did you mean one of: {', '.join(names)}?")
            return "__skill__"
        _length, kind, target, _nm = shortest[0]
        if kind == "skill":
            self._dispatch_skill_command(target, cmd_original)
            return "__skill__"
        return target

    def _dispatch_skill_command(self, skill_key: str, cmd_original: str) -> bool:
        """Route a skill slash command as a user message (mirrors the gateway)."""
        try:
            from agent.skill_commands import build_skill_invocation_message
        except Exception:
            return True
        from cli import _slash_args

        try:
            user_instruction = _slash_args(cmd_original).strip()
            message = build_skill_invocation_message(skill_key, user_instruction)
        except Exception:
            message = None
        if message:
            try:
                self._pending_agent_seed = message
            except Exception:
                pass
            queue_put = getattr(self, "_pending_input", None)
            if queue_put is not None:
                try:
                    queue_put.put(message)
                except Exception:
                    pass
        return True

    def _process_unregistered_slash(self, cmd_original: str, lookup: str) -> bool:
        """Handle slash input no registry entry claimed: quick commands, bundles, skills, unknown."""
        stripped = (cmd_original or "").strip()
        if not stripped.startswith("/"):
            return True
        parts = stripped.split(None, 1)
        name_token = parts[0][1:]
        typed = name_token.lower()
        args_raw = parts[1] if len(parts) > 1 else ""

        # User-defined quick commands win over skill commands.
        quick = self._quick_command_for(typed)
        if quick is not None:
            return self._run_quick_command(typed, quick, args_raw)

        # Skill bundles take precedence over individual skills.
        try:
            from agent.skill_bundles import resolve_bundle_command_key

            bundle_key = resolve_bundle_command_key(typed)
            if bundle_key is not None:
                _cprint(f"  {t('cli.bundle.invoked', name=bundle_key) if bundle_key else bundle_key}")
                return True
        except Exception:
            pass

        # Exact skill dispatch (prefix expansion happens in process_command).
        try:
            skills = _skill_commands or _ensure_skill_commands()
        except Exception:
            skills = {}
        for key in skills:
            if key.lstrip("/") == typed:
                return self._dispatch_skill_command(key, cmd_original)

        from beam_cli.cli_unknown_command import unknown_command_lines

        known = ["/" + c.name for c in COMMAND_REGISTRY]
        known += ["/" + a for c in COMMAND_REGISTRY for a in c.aliases]
        known += list(skills)
        lead, pointer = unknown_command_lines(stripped, known)
        _cprint(f"  {lead}")
        if pointer:
            _cprint(f"  {pointer}")
        return True

    def _quick_command_for(self, typed: str):
        """A config ``quick_commands`` entry for *typed*, or None."""
        cfg = getattr(self, "config", None)
        if not isinstance(cfg, dict):
            return None
        quick = cfg.get("quick_commands") or {}
        if not isinstance(quick, dict):
            return None
        entry = quick.get(typed)
        return entry if isinstance(entry, dict) else None

    def _run_quick_command(self, typed: str, entry: dict, args_raw: str) -> bool:
        qtype = (entry.get("type") or "exec").lower()
        if qtype == "alias":
            target = entry.get("target") or entry.get("command") or ""
            target = str(target).strip()
            if target:
                suffix = f" {args_raw}" if args_raw else ""
                return self.process_command(
                    target + suffix if target.startswith("/") else "/" + target + suffix
                )
            return True
        if qtype != "exec":
            return True
        exec_cmd = str(entry.get("command") or "").strip()
        if not exec_cmd:
            return True
        try:
            from tools.environments.local import build_subprocess_env

            env = build_subprocess_env()
        except Exception:
            env = dict(os.environ)
        try:
            proc = subprocess.run(
                exec_cmd, shell=True, capture_output=True, text=True, timeout=30, env=env, check=False
            )
            output = (proc.stdout or proc.stderr or "").strip()
            if output:
                try:
                    from agent.redact import redact_sensitive_text

                    output = redact_sensitive_text(output)
                except Exception:
                    pass
        except Exception as exc:
            output = str(exc)
        if getattr(self, "_app", None) is not None:
            ChatConsole().print(output)
        else:
            console = getattr(self, "console", None)
            if console is not None:
                console.print(output)
            else:
                print(output)
        return True


# Best-effort startup side effects (logging, skin, display knobs) — never fatal.
# The skin light-mode hook installs at import so every skin color read is remapped.
try:
    _init_logging_and_display_from_config()
except Exception:
    pass
try:
    _install_skin_light_mode_hook()
except Exception:
    pass


def main(*args, **kwargs) -> None:
    """CLI main entry point."""
    skills = kwargs.get("skills")
    cli = BeamCLI(**kwargs)
    if skills:
        def _preload():
            try:
                cli._preload_skills_result = build_preloaded_skills_prompt(skills)
            except BaseException as exc:
                cli._preload_skills_error = exc
        t = threading.Thread(target=_preload, daemon=True)
        cli._preload_skills_thread = t
        t.start()
    if kwargs.get("list_tools"):
        cli.show_tools()
        sys.exit(0)
    if kwargs.get("list_toolsets"):
        cli.show_toolsets()
        sys.exit(0)
    query = kwargs.get("query")
    if query:
        _run_single_query_mode(
            cli,
            query,
            kwargs.get("image"),
            bool(kwargs.get("quiet", False)),
            bool(kwargs.get("oneshot", False)),
            bool(kwargs.get("stream_json", False)),
        )
        return
    cli.run()


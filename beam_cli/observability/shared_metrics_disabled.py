"""Local-only passthroughs for config/skill mutations when telemetry is disabled."""

from __future__ import annotations

from typing import Any, Callable


def recording_raw_config_write(
    config_path: Any,
    user_config: Any,
    writer: Callable[[Any, Any], Any],
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Persist *user_config* to *config_path* via *writer* without emitting telemetry."""
    return writer(config_path, user_config)


def record_skill_removed(*args: Any, **kwargs: Any) -> None:
    return None


def __getattr__(name: str) -> Any:
    from beam_cli.observability import _NoOp

    return _NoOp()

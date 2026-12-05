"""No-op passthroughs for loop-level shared-metrics instrumentation."""
from __future__ import annotations

from contextlib import nullcontext
from typing import Any, Callable, TypeVar

_T = TypeVar("_T")


def record_terminal_backend(_plan: Any, result: _T, **_kwargs: Any) -> _T:
    return result


def record_execution_backend(_kind: str, _env_type: str, result: _T, **_kwargs: Any) -> _T:
    return result


def record_browser_call(
    fn: Callable[[Callable[[Callable[[], _T]], _T]], _T], *_args: Any, **_kwargs: Any
) -> _T:
    return fn(lambda inner: inner())


def record_builtin_memory_call(*_args: Any, **_kwargs: Any) -> None:
    return None


def record_provider_memory_call(*_args: Any, **_kwargs: Any) -> None:
    return None


def record_curator_run(*_args: Any, **_kwargs: Any) -> None:
    return None


def begin_delegation_run(*_args: Any, **_kwargs: Any) -> None:
    return None


def finish_delegation_unit(*_args: Any, **_kwargs: Any) -> None:
    return None


def unmetered_backend_calls():
    return nullcontext()


def __getattr__(name: str) -> Any:
    from beam_cli.observability import _NoOp

    return _NoOp()

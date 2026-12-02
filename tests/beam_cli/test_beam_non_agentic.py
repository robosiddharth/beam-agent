"""Tests for the Beam-Beam-3/4 non-agentic warning detector.

Prior to this check, the warning fired on any model whose name contained
``"beam"`` anywhere (case-insensitive). That false-positived on unrelated
local Modelfiles such as ``beam-brain:qwen3-14b-ctx16k`` — a tool-capable
Qwen3 wrapper that happens to live under the "beam" tag namespace.

``is_beam_beam_non_agentic`` should only match the actual Beam
Beam-3 / Beam-4 chat family.
"""

from __future__ import annotations

import pytest

from beam_cli.model_switch import (
    _BEAM_MODEL_WARNING,
    _check_beam_model_warning,
    is_beam_beam_non_agentic,
)


@pytest.mark.parametrize(
    "model_name",
    [
        "Beam/Beam-3-Llama-3.1-70B",
        "Beam/Beam-3-Llama-3.1-405B",
        "beam-3",
        "Beam-3",
        "beam-4",
        "beam-4-405b",
        "beam_4_70b",
        "openrouter/beam3:70b",
        "openrouter/beam/beam-4-405b",
        "Beam/Beam3",
        "beam-3.1",
    ],
)
def test_matches_real_beam_beam_chat_models(model_name: str) -> None:
    assert is_beam_beam_non_agentic(model_name), (
        f"expected {model_name!r} to be flagged as Beam Beam 3/4"
    )
    assert _check_beam_model_warning(model_name) == _BEAM_MODEL_WARNING



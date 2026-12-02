"""Regression suite for the sovereign Beam system-prompt assembly contract.

The system prompt is the one surface every session shares, so its identity,
vocabulary and size envelope are behavioural contracts rather than snapshots:

* the prompt must open on ``[BEAM SYSTEM SPECIFICATION]`` and name Beam;
* no legacy identity token may survive anywhere in the assembled prompt;
* a representative desktop capability set must assemble inside the prompt
  budget the prompt-caching and cost model assumes;
* tool schemas and the skills index must serialise through the same entry
  points the live agent uses, without raising.

The fixtures below pin the host-dependent inputs (SOUL.md, environment probes,
project context, the live git workspace snapshot) so the assertions describe
the renderer's output, not the checkout the test happens to run from. The
agent-less ``build_system_prompt`` delegates to the same assembler as the
agent path, so both entry points are covered.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agent.prompt_builder import (
    BEAM_SYSTEM_SPECIFICATION_HEADING,
    DEFAULT_AGENT_IDENTITY,
    build_skills_system_prompt,
    build_system_prompt as build_standalone_prompt,
)
from agent.system_prompt import build_system_prompt, format_tools_for_system_message

# The marketplace endpoints are the only approved carriers of the upstream
# repository name; everything else in the prompt must be Beam-sovereign.
APPROVED_CATALOG_URLS = (
    "docs/",
    "docs/",
)

FORBIDDEN_IDENTITY_TOKENS = ("beam", "beam", "beam")

FIXTURE_TOOL_NAMES = (
    "read_file",
    "terminal",
    "skill_view",
    "skills_list",
)

# A neutral model id keeps the model-gated guidance blocks out of the fixture:
# those blocks are real prompt content, but they are capability/model profiles
# of their own and would make the size assertion describe the model catalogue
# instead of the assembler.
FIXTURE_MODEL = "neutral-model"


def _write_fixture_skills(home: Path, count: int = 3) -> Path:
    """Create a deterministic skills index under *home* and return its dir."""
    skills_dir = home / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)
    for index in range(count):
        skill_dir = skills_dir / f"fixture-skill-{index}"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\n"
            f"name: fixture-skill-{index}\n"
            f"description: Fixture skill {index} exercising deterministic prompt assembly.\n"
            "---\n\nFixture body.\n",
            encoding="utf-8",
        )
    return skills_dir


@pytest.fixture
def beam_home(tmp_path, monkeypatch):
    """Isolated BEAM_HOME whose skills dir drives the procedural-workflow index."""
    home = tmp_path / "beam-home"
    _write_fixture_skills(home)
    monkeypatch.setenv("BEAM_HOME", str(home))
    return home


@pytest.fixture
def deterministic_env():
    """Pin every host-dependent input the assembler would otherwise probe."""
    with (
        patch("agent.prompt_builder.load_soul_md", return_value=""),
        patch("agent.prompt_builder.build_environment_hints", return_value=""),
        patch("agent.prompt_builder.build_context_files_prompt", return_value=""),
        patch(
            "agent.coding_context.coding_system_prompt_parts",
            return_value=([], [], []),
        ),
    ):
        yield


def _make_agent(beam_home: Path) -> SimpleNamespace:
    """An agent shaped like the desktop session, scoped to the fixture home."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": f"Fixture operation {name}.",
                "parameters": {"type": "object", "properties": {}},
            },
        }
        for name in FIXTURE_TOOL_NAMES
    ]
    return SimpleNamespace(
        load_soul_identity=False,
        skip_context_files=False,
        valid_tool_names=list(FIXTURE_TOOL_NAMES),
        _task_completion_guidance=True,
        _parallel_tool_call_guidance=True,
        _tool_use_enforcement="auto",
        _execution_guidance="auto",
        _environment_probe=False,
        _kanban_worker_guidance="",
        _memory_store=None,
        _memory_manager=None,
        _memory_enabled=True,
        _user_profile_enabled=True,
        _session_db=SimpleNamespace(db_path=str(beam_home / "state.db")),
        model=FIXTURE_MODEL,
        provider="opencode",
        platform="desktop",
        pass_session_id=False,
        session_id="sess-beam-prompt-regression",
        _emit_status=lambda *_args, **_kwargs: None,
        tools=tools,
    )


def _strip_approved_urls(prompt: str) -> str:
    for url in APPROVED_CATALOG_URLS:
        prompt = prompt.replace(url, "")
    return prompt


def test_beam_system_prompt_header_and_sovereignty(beam_home, deterministic_env):
    """Both assembly entry points open on the Beam specification, not an identity."""
    standalone = build_standalone_prompt(tools=[])
    assert standalone.startswith(BEAM_SYSTEM_SPECIFICATION_HEADING)
    assert DEFAULT_AGENT_IDENTITY in standalone
    assert "Beam" in standalone

    assembled = build_system_prompt(_make_agent(beam_home))
    assert assembled.startswith(BEAM_SYSTEM_SPECIFICATION_HEADING)
    assert "You are Beam" in assembled


def test_beam_system_prompt_no_legacy_tokens(beam_home, deterministic_env):
    """No legacy identity vocabulary survives outside the approved catalogue URLs."""
    prompt = _strip_approved_urls(build_system_prompt(_make_agent(beam_home)))
    lowered = prompt.lower()

    for token in FORBIDDEN_IDENTITY_TOKENS:
        assert token not in lowered, f"legacy token {token!r} leaked into the prompt"

    # The whitelist is narrow: the URLs themselves may carry the upstream name,
    # but the assembled text must not hide a second copy behind them.
    assert "beam agent" not in lowered
    assert "beam" not in lowered


def test_beam_prompt_assembly_bounds(beam_home, deterministic_env):
    """A representative desktop capability set stays inside the prompt budget.

    The band is a guardrail, not a snapshot: it catches an accidental doubling
    of the scaffold (cache-hostile, cost-bearing) and a truncation that would
    silently drop guidance. Model-gated blocks are exercised by their own tests.
    """
    assembled = build_system_prompt(_make_agent(beam_home))

    assert 5_000 <= len(assembled) <= 12_000, (
        f"prompt assembly left the 5,000-12,000 character budget: {len(assembled)}"
    )
    # The specification must remain the largest single identity block: if a
    # capability block outgrows it, the prompt has stopped being Beam-first.
    assert len(assembled) > len(build_standalone_prompt(tools=[]))


def test_beam_tool_and_skill_blocks_serialize(beam_home, deterministic_env):
    """Tool schemas and the skills index render through the live entry points."""
    agent = _make_agent(beam_home)

    payload = format_tools_for_system_message(agent)
    rendered_tools = json.loads(payload)
    assert [row["name"] for row in rendered_tools] == list(FIXTURE_TOOL_NAMES)

    index = build_skills_system_prompt(
        available_tools=set(FIXTURE_TOOL_NAMES),
        skills_dir_override=beam_home / "skills",
    )
    assert index
    for index_entry in range(3):
        assert f"fixture-skill-{index_entry}" in index

    assembled = build_system_prompt(agent)
    for index_entry in range(3):
        assert f"fixture-skill-{index_entry}" in assembled

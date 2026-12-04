"""Application Intelligence and Reusable Procedural Skills Memory for BCIE.

Maintains application-specific interaction profiles (Excel, Chrome, Slack, VS Code,
Terminal, Explorer), a registry of curated high-speed interaction skills, and an
autonomous procedural skill learner that compiles verified multi-action executions
into reusable, parameterized action templates.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.computer_use.bcie.action_ir import ActionPostcondition, ActionPrecondition, BeamAction, RiskLevel
from tools.computer_use.bcie.verification import VerificationVerdict
from tools.computer_use.bcie.world_model import ComputerState

logger = logging.getLogger(__name__)


def _substitute_template(val: Any, parameters: dict[str, Any]) -> Any:
    """Recursively substitute {{param}} placeholders in strings, dicts, and lists without JSON escape issues."""
    if isinstance(val, str):
        res = val
        for k, v in parameters.items():
            token = f"{{{{{k}}}}}"
            if token in res:
                if res == token:
                    return v
                res = res.replace(token, str(v))
        return res
    elif isinstance(val, dict):
        return {k: _substitute_template(v, parameters) for k, v in val.items()}
    elif isinstance(val, list):
        return [_substitute_template(item, parameters) for item in val]
    return val


@dataclass
class AppProfile:
    """Operational profile and interaction characteristics of a desktop application."""

    app_id: str                          # e.g. "chrome", "excel", "code", "explorer"
    display_name: str
    aliases: list[str]                   # e.g. ["google chrome", "chrome.exe"]
    process_names: list[str]             # e.g. ["chrome.exe", "google-chrome"]
    primary_window_roles: list[str]      # e.g. ["window", "browser_window"]
    keymap: dict[str, str] = field(default_factory=dict)
    preferred_interaction_source: str = "accessibility"  # "dom", "accessibility", "native_api", "vision"
    quirks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_id": self.app_id,
            "display_name": self.display_name,
            "aliases": self.aliases,
            "process_names": self.process_names,
            "primary_window_roles": self.primary_window_roles,
            "keymap": self.keymap,
            "preferred_interaction_source": self.preferred_interaction_source,
            "quirks": self.quirks,
        }


@dataclass
class ProceduralSkill:
    """A parameterized, reusable sequence of actions with verified pre- and post-conditions."""

    skill_id: str
    name: str
    description: str
    target_app: str
    tags: list[str]
    parameters_schema: dict[str, dict[str, Any]]     # param_name -> {"type": "str", "required": True, "default": ...}
    preconditions: list[dict[str, Any]]
    action_templates: list[dict[str, Any]]           # Templated action dicts with {{param}} placeholders
    postconditions: list[dict[str, Any]]
    source: str = "builtin"                          # "builtin" or "learned"
    execution_count: int = 0
    success_count: int = 0
    success_rate: float = 1.0
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "name": self.name,
            "description": self.description,
            "target_app": self.target_app,
            "tags": self.tags,
            "parameters_schema": self.parameters_schema,
            "preconditions": self.preconditions,
            "action_templates": self.action_templates,
            "postconditions": self.postconditions,
            "source": self.source,
            "execution_count": self.execution_count,
            "success_count": self.success_count,
            "success_rate": self.success_rate,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProceduralSkill:
        return cls(
            skill_id=data["skill_id"],
            name=data["name"],
            description=data.get("description", ""),
            target_app=data.get("target_app", "general"),
            tags=data.get("tags", []),
            parameters_schema=data.get("parameters_schema", {}),
            preconditions=data.get("preconditions", []),
            action_templates=data.get("action_templates", []),
            postconditions=data.get("postconditions", []),
            source=data.get("source", "builtin"),
            execution_count=data.get("execution_count", 0),
            success_count=data.get("success_count", 0),
            success_rate=data.get("success_rate", 1.0),
            created_at=data.get("created_at", time.time()),
            updated_at=data.get("updated_at", time.time()),
        )

    def instantiate(self, parameters: dict[str, Any], task_id: str = "skill_task", epoch: int = 0) -> list[BeamAction]:
        """Hydrate action templates into concrete BeamAction instances."""
        # Validate required parameters
        for pname, spec in self.parameters_schema.items():
            if spec.get("required", False) and pname not in parameters:
                if "default" in spec:
                    parameters[pname] = spec["default"]
                else:
                    raise ValueError(f"Missing required parameter '{pname}' for skill '{self.skill_id}'")

        concrete_actions: list[BeamAction] = []
        for idx, tmpl in enumerate(self.action_templates):
            # Render templates using recursive Python object substitution
            hydrated = _substitute_template(tmpl, parameters)

            preconditions = [ActionPrecondition.from_dict(p) for p in hydrated.get("preconditions", [])]
            postconditions = [ActionPostcondition.from_dict(p) for p in hydrated.get("postconditions", [])]

            act = BeamAction(
                action_id=f"act_{self.skill_id}_{uuid.uuid4().hex[:6]}_{idx+1}",
                task_id=task_id,
                epoch=epoch,
                operation=hydrated.get("operation", "click"),
                target=hydrated.get("target", {}),
                arguments=hydrated.get("arguments", {}),
                preconditions=preconditions,
                postconditions=postconditions,
                risk_level=RiskLevel(hydrated.get("risk_level", "low")),
            )
            concrete_actions.append(act)

        return concrete_actions


# ==============================================================================
# Builtin Desktop Application Profiles
# ==============================================================================

DEFAULT_APP_PROFILES: dict[str, AppProfile] = {
    "chrome": AppProfile(
        app_id="chrome",
        display_name="Google Chrome",
        aliases=["google chrome", "chrome.exe", "browser"],
        process_names=["chrome.exe", "google-chrome", "chrome"],
        primary_window_roles=["window", "browser_window"],
        keymap={
            "address_bar": "ctrl+l",
            "new_tab": "ctrl+t",
            "close_tab": "ctrl+w",
            "reopen_tab": "ctrl+shift+t",
            "find": "ctrl+f",
            "refresh": "ctrl+r",
            "developer_tools": "f12",
            "downloads": "ctrl+j",
        },
        preferred_interaction_source="dom",
        quirks=["Requires focus on viewport before scrolling", "Modal dialogs decouple focus"],
    ),
    "excel": AppProfile(
        app_id="excel",
        display_name="Microsoft Excel",
        aliases=["microsoft excel", "excel.exe", "spreadsheet"],
        process_names=["excel.exe"],
        primary_window_roles=["window", "spreadsheet_window"],
        keymap={
            "save": "ctrl+s",
            "save_as": "f12",
            "new_sheet": "shift+f11",
            "find": "ctrl+f",
            "goto": "ctrl+g",
        },
        preferred_interaction_source="accessibility",
        quirks=["Save dialog may block main event loop", "Modal cells trap keyboard inputs in edit mode"],
    ),
    "code": AppProfile(
        app_id="code",
        display_name="Visual Studio Code",
        aliases=["vs code", "vscode", "code.exe"],
        process_names=["code.exe", "code"],
        primary_window_roles=["window"],
        keymap={
            "command_palette": "ctrl+shift+p",
            "quick_open": "ctrl+p",
            "terminal_toggle": "ctrl+`",
            "save": "ctrl+s",
            "save_all": "ctrl+k s",
            "open_folder": "ctrl+k ctrl+o",
        },
        preferred_interaction_source="accessibility",
        quirks=["Command palette dominates accessibility tree when active"],
    ),
    "explorer": AppProfile(
        app_id="explorer",
        display_name="Windows File Explorer",
        aliases=["file explorer", "explorer.exe", "my computer"],
        process_names=["explorer.exe"],
        primary_window_roles=["window", "cabinetwclass"],
        keymap={
            "address_bar": "ctrl+l",
            "search": "ctrl+e",
            "new_folder": "ctrl+shift+n",
            "properties": "alt+enter",
            "refresh": "f5",
        },
        preferred_interaction_source="accessibility",
        quirks=["Address bar can be directly written via alt+d or ctrl+l"],
    ),
    "terminal": AppProfile(
        app_id="terminal",
        display_name="Windows Terminal / PowerShell",
        aliases=["powershell", "cmd", "terminal", "powershell.exe", "windowsterminal.exe"],
        process_names=["windowsterminal.exe", "powershell.exe", "cmd.exe"],
        primary_window_roles=["window"],
        keymap={
            "copy": "ctrl+shift+c",
            "paste": "ctrl+shift+v",
            "clear": "ctrl+l",
            "new_tab": "ctrl+shift+t",
            "close_pane": "ctrl+shift+w",
        },
        preferred_interaction_source="accessibility",
        quirks=["Rich accessibility tree may be sparse; console output best retrieved via text stream or file"],
    ),
    "notepad": AppProfile(
        app_id="notepad",
        display_name="Notepad",
        aliases=["notepad.exe", "text editor"],
        process_names=["notepad.exe"],
        primary_window_roles=["window"],
        keymap={
            "save": "ctrl+s",
            "save_as": "ctrl+shift+s",
            "find": "ctrl+f",
            "new": "ctrl+n",
        },
        preferred_interaction_source="accessibility",
        quirks=["Direct typing into Edit control is fast and reliable"],
    ),
}


# ==============================================================================
# Builtin Curated Desktop Skills
# ==============================================================================

DEFAULT_BUILTIN_SKILLS: list[ProceduralSkill] = [
    ProceduralSkill(
        skill_id="chrome_navigate_url",
        name="Chrome: Navigate to URL",
        description="Focuses address bar, types destination URL, presses Enter, and waits for page load.",
        target_app="chrome",
        tags=["browser", "chrome", "navigate", "web", "url", "open"],
        parameters_schema={
            "url": {"type": "string", "required": True},
        },
        preconditions=[
            {"type": "app_active", "app": "chrome"},
        ],
        action_templates=[
            {
                "operation": "hotkey",
                "target": {"app": "chrome"},
                "arguments": {"hotkey": "ctrl+l"},
                "risk_level": "low",
            },
            {
                "operation": "type",
                "target": {"app": "chrome"},
                "arguments": {"text": "{{url}}", "clear_first": False},
                "risk_level": "low",
            },
            {
                "operation": "key",
                "target": {"app": "chrome"},
                "arguments": {"key": "Enter"},
                "risk_level": "low",
                "postconditions": [
                    {"type": "state_changed"},
                ],
            },
        ],
        postconditions=[
            {"type": "state_changed"},
        ],
        source="builtin",
    ),
    ProceduralSkill(
        skill_id="file_save_as_path",
        name="Application: Save File As Destination Path",
        description="Triggers Save As shortcut, populates target path into dialog, and submits.",
        target_app="general",
        tags=["file", "save", "save_as", "export", "disk"],
        parameters_schema={
            "file_path": {"type": "string", "required": True},
            "save_shortcut": {"type": "string", "required": False, "default": "ctrl+s"},
        },
        preconditions=[],
        action_templates=[
            {
                "operation": "hotkey",
                "target": {},
                "arguments": {"hotkey": "{{save_shortcut}}"},
                "risk_level": "low",
            },
            {
                "operation": "type",
                "target": {"role": "text_field"},
                "arguments": {"text": "{{file_path}}", "clear_first": True},
                "risk_level": "low",
            },
            {
                "operation": "key",
                "target": {},
                "arguments": {"key": "Enter"},
                "risk_level": "low",
                "postconditions": [
                    {"type": "file_exists", "file_path": "{{file_path}}"},
                ],
            },
        ],
        postconditions=[
            {"type": "file_exists", "file_path": "{{file_path}}"},
        ],
        source="builtin",
    ),
    ProceduralSkill(
        skill_id="explorer_navigate_directory",
        name="File Explorer: Navigate to Directory",
        description="Focuses address bar in File Explorer and navigates directly to folder.",
        target_app="explorer",
        tags=["explorer", "files", "folder", "directory", "navigate", "open"],
        parameters_schema={
            "directory_path": {"type": "string", "required": True},
        },
        preconditions=[
            {"type": "app_active", "app": "explorer"},
        ],
        action_templates=[
            {
                "operation": "hotkey",
                "target": {"app": "explorer"},
                "arguments": {"hotkey": "ctrl+l"},
                "risk_level": "low",
            },
            {
                "operation": "type",
                "target": {"app": "explorer"},
                "arguments": {"text": "{{directory_path}}", "clear_first": True},
                "risk_level": "low",
            },
            {
                "operation": "key",
                "target": {"app": "explorer"},
                "arguments": {"key": "Enter"},
                "risk_level": "low",
            },
        ],
        postconditions=[
            {"type": "window_title_contains", "expected": "{{directory_path}}"},
        ],
        source="builtin",
    ),
    ProceduralSkill(
        skill_id="vscode_open_workspace",
        name="VS Code: Open Folder or Workspace",
        description="Opens target workspace folder via VS Code shortcut.",
        target_app="code",
        tags=["vscode", "code", "workspace", "folder", "open", "developer"],
        parameters_schema={
            "folder_path": {"type": "string", "required": True},
        },
        preconditions=[
            {"type": "app_active", "app": "code"},
        ],
        action_templates=[
            {
                "operation": "hotkey",
                "target": {"app": "code"},
                "arguments": {"hotkey": "ctrl+k ctrl+o"},
                "risk_level": "low",
            },
            {
                "operation": "type",
                "target": {"role": "text_field"},
                "arguments": {"text": "{{folder_path}}", "clear_first": True},
                "risk_level": "low",
            },
            {
                "operation": "key",
                "target": {},
                "arguments": {"key": "Enter"},
                "risk_level": "low",
            },
        ],
        postconditions=[
            {"type": "app_active", "app": "code"},
        ],
        source="builtin",
    ),
]


# ==============================================================================
# Persistent Procedural Skills Registry & Learner
# ==============================================================================


def _get_skills_store_path() -> Path:
    try:
        from beam_constants import get_beam_home
        base = Path(get_beam_home())
    except Exception:
        base = Path.home() / ".beam"
    return base / "computer_use" / "bcie_skills.json"


class SkillRegistry:
    """Manages application profiles, curated skills, and learned procedural routines."""

    def __init__(self, storage_path: Optional[Path] = None) -> None:
        self.storage_path = storage_path or _get_skills_store_path()
        self.app_profiles: dict[str, AppProfile] = dict(DEFAULT_APP_PROFILES)
        self.skills: dict[str, ProceduralSkill] = {s.skill_id: s for s in DEFAULT_BUILTIN_SKILLS}
        self._load_learned_skills()

    def _load_learned_skills(self) -> None:
        """Load user-learned procedural skills from disk."""
        if not self.storage_path.exists():
            return
        try:
            with open(self.storage_path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            for s_dict in data.get("skills", []):
                skill = ProceduralSkill.from_dict(s_dict)
                self.skills[skill.skill_id] = skill
        except Exception as exc:
            logger.warning("Failed to load learned BCIE skills: %s", exc)

    def save_learned_skills(self) -> None:
        """Persist learned procedural skills to disk."""
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            learned_list = [s.to_dict() for s in self.skills.values() if s.source == "learned"]
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump({"skills": learned_list, "updated_at": time.time()}, f, indent=2)
        except Exception as exc:
            logger.error("Failed to save learned BCIE skills: %s", exc)

    def get_app_profile(self, app_name_or_alias: str) -> Optional[AppProfile]:
        """Lookup an application profile by exact name or alias."""
        query = (app_name_or_alias or "").lower().strip()
        if query in self.app_profiles:
            return self.app_profiles[query]

        for profile in self.app_profiles.values():
            if query == profile.display_name.lower():
                return profile
            if any(query == a.lower() for a in profile.aliases):
                return profile
            if any(query in p.lower() for p in profile.process_names):
                return profile
        return None

    def find_skills(
        self,
        *,
        app: Optional[str] = None,
        intent_query: Optional[str] = None,
        min_success_rate: float = 0.5,
    ) -> list[ProceduralSkill]:
        """Query matching skills based on target app, keywords, and calibration score."""
        results: list[ProceduralSkill] = []
        app_normalized = (app or "").lower().strip()
        query_tokens = set(re.findall(r"\w+", (intent_query or "").lower()))

        for skill in self.skills.values():
            if skill.success_rate < min_success_rate:
                continue

            # Check app match ("general" matches any app)
            if app_normalized and skill.target_app != "general":
                if skill.target_app != app_normalized:
                    # Also check app profile aliases
                    profile = self.get_app_profile(app_normalized)
                    if not profile or profile.app_id != skill.target_app:
                        continue

            # Check keyword relevance
            if query_tokens:
                skill_tokens = set(re.findall(r"\w+", f"{skill.name} {skill.description} {' '.join(skill.tags)}".lower()))
                overlap = query_tokens.intersection(skill_tokens)
                if not overlap:
                    continue

            results.append(skill)

        # Sort by success rate descending, then execution count
        results.sort(key=lambda s: (s.success_rate, s.execution_count), reverse=True)
        return results

    def register_skill(self, skill: ProceduralSkill) -> None:
        """Register a new or learned skill and persist if learned."""
        self.skills[skill.skill_id] = skill
        if skill.source == "learned":
            self.save_learned_skills()

    def record_skill_execution(self, skill_id: str, success: bool) -> None:
        """Update calibration statistics for an executed skill."""
        skill = self.skills.get(skill_id)
        if not skill:
            return

        skill.execution_count += 1
        if success:
            skill.success_count += 1

        skill.success_rate = round(skill.success_count / max(1, skill.execution_count), 3)
        skill.updated_at = time.time()

        if skill.source == "learned":
            self.save_learned_skills()


class ProceduralSkillLearner:
    """Synthesizes reusable, parameterized skills from successfully verified action traces."""

    @staticmethod
    def generalize_trace(
        *,
        name: str,
        target_app: str,
        tags: list[str],
        verified_actions: list[BeamAction],
        parameters_schema: Optional[dict[str, dict[str, Any]]] = None,
        inferred_variables: Optional[dict[str, str]] = None,
    ) -> ProceduralSkill:
        """Convert a concrete execution trace of BeamActions into a templated ProceduralSkill.

        Args:
            name: Human-readable skill name.
            target_app: Target application ID.
            tags: Descriptive search tags.
            verified_actions: The sequential list of actions that succeeded.
            parameters_schema: Explicit schema of parameters or inferred automatically.
            inferred_variables: Dict mapping raw literal values to parameter names, e.g.
                                {"https://example.com": "url", "C:\\out.txt": "file_path"}
        """
        inferred_vars = inferred_variables or {}
        param_schema = dict(parameters_schema or {})

        action_templates: list[dict[str, Any]] = []

        for act in verified_actions:
            act_dict = act.to_dict()
            raw_json = json.dumps(act_dict)

            # Replace literal occurrences with {{param_name}}
            for literal_val, param_name in inferred_vars.items():
                encoded_val = json.dumps(literal_val)[1:-1]
                found = False
                if encoded_val in raw_json:
                    raw_json = raw_json.replace(encoded_val, f"{{{{{param_name}}}}}")
                    found = True
                elif literal_val in raw_json:
                    raw_json = raw_json.replace(literal_val, f"{{{{{param_name}}}}}")
                    found = True

                if found and param_name not in param_schema:
                    param_schema[param_name] = {"type": "string", "required": True}

            templated_dict = json.loads(raw_json)
            # Remove action_id from template so it is freshly generated upon instantiation
            templated_dict.pop("action_id", None)
            templated_dict.pop("idempotency_key", None)
            action_templates.append(templated_dict)

        skill_id = f"learned_{target_app}_{uuid.uuid4().hex[:8]}"
        return ProceduralSkill(
            skill_id=skill_id,
            name=name,
            description=f"Auto-learned procedural workflow with {len(verified_actions)} actions.",
            target_app=target_app,
            tags=tags,
            parameters_schema=param_schema,
            preconditions=[p.to_dict() for p in (verified_actions[0].preconditions if verified_actions else [])],
            action_templates=action_templates,
            postconditions=[p.to_dict() for p in (verified_actions[-1].postconditions if verified_actions else [])],
            source="learned",
            execution_count=1,
            success_count=1,
            success_rate=1.0,
        )

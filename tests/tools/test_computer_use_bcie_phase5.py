"""Tests for BCIE Phase 5: Application Intelligence & Reusable Procedural Skills Memory."""

import json
import pytest
from pathlib import Path

from tools.computer_use.bcie.action_ir import ActionPostcondition, BeamAction, RiskLevel
from tools.computer_use.bcie.contract import IntentCompiler, TaskContract
from tools.computer_use.bcie.planner import HierarchicalPlanner, Milestone
from tools.computer_use.bcie.skills_memory import (
    AppProfile,
    ProceduralSkill,
    ProceduralSkillLearner,
    SkillRegistry,
)
from tools.computer_use.bcie.world_model import ApplicationContext, ComputerState


# ==============================================================================
# 1. Application Profile Resolution Tests
# ==============================================================================


def test_app_profile_resolution(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    # By exact app_id
    chrome_prof = registry.get_app_profile("chrome")
    assert chrome_prof is not None
    assert chrome_prof.display_name == "Google Chrome"
    assert chrome_prof.keymap.get("address_bar") == "ctrl+l"

    # By alias
    alias_prof = registry.get_app_profile("browser")
    assert alias_prof is not None
    assert alias_prof.app_id == "chrome"

    # By process name
    proc_prof = registry.get_app_profile("excel.exe")
    assert proc_prof is not None
    assert proc_prof.app_id == "excel"
    assert proc_prof.keymap.get("save") == "ctrl+s"

    # Unknown returns None
    assert registry.get_app_profile("non_existent_app_xyz") is None


# ==============================================================================
# 2. Builtin Skill Instantiation & Validation Tests
# ==============================================================================


def test_builtin_skill_instantiation(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    skill = registry.skills.get("chrome_navigate_url")
    assert skill is not None

    # Missing required parameter raises ValueError
    with pytest.raises(ValueError, match="Missing required parameter 'url'"):
        skill.instantiate({})

    # Instantiate with valid parameter
    actions = skill.instantiate(
        {"url": "https://dashboard.example.com"},
        task_id="task_nav_101",
        epoch=1,
    )
    assert len(actions) == 3
    assert actions[0].operation == "hotkey"
    assert actions[0].arguments["hotkey"] == "ctrl+l"
    assert actions[1].operation == "type"
    assert actions[1].arguments["text"] == "https://dashboard.example.com"
    assert actions[2].operation == "key"
    assert actions[2].arguments["key"] == "Enter"
    assert actions[0].task_id == "task_nav_101"
    assert actions[0].epoch == 1


# ==============================================================================
# 3. Skill Registry Search & Tag Querying
# ==============================================================================


def test_skill_registry_search(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    # Find by app and intent
    matches = registry.find_skills(app="chrome", intent_query="open url in browser")
    assert len(matches) >= 1
    assert any(m.skill_id == "chrome_navigate_url" for m in matches)

    # General skill matches any app query
    file_skills = registry.find_skills(app="excel", intent_query="save file to disk")
    assert len(file_skills) >= 1
    assert any(m.skill_id == "file_save_as_path" for m in file_skills)

    # Filtering by minimum success rate
    low_rate_skill = ProceduralSkill(
        skill_id="flakey_skill",
        name="Flakey Skill",
        description="Fails often",
        target_app="chrome",
        tags=["flakey"],
        parameters_schema={},
        preconditions=[],
        action_templates=[],
        postconditions=[],
        success_rate=0.2,
    )
    registry.register_skill(low_rate_skill)

    filtered = registry.find_skills(app="chrome", intent_query="flakey", min_success_rate=0.5)
    assert not any(s.skill_id == "flakey_skill" for s in filtered)


# ==============================================================================
# 4. Dynamic Procedural Skill Learning & Persistence Tests
# ==============================================================================


def test_procedural_skill_learning_and_persistence(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    # Trace of verified actions executed by agent
    act1 = BeamAction(
        action_id="act_1",
        task_id="task_live",
        operation="hotkey",
        arguments={"hotkey": "ctrl+o"},
    )
    act2 = BeamAction(
        action_id="act_2",
        task_id="task_live",
        operation="type",
        target={"role": "text_field"},
        arguments={"text": "C:\\reports\\data_2026.csv", "clear_first": True},
    )
    act3 = BeamAction(
        action_id="act_3",
        task_id="task_live",
        operation="key",
        arguments={"key": "Enter"},
        postconditions=[
            ActionPostcondition(check_type="app_switched", target={"app": "excel"}),
        ],
    )

    learned = ProceduralSkillLearner.generalize_trace(
        name="Open CSV Report in Excel",
        target_app="excel",
        tags=["excel", "open", "csv", "data"],
        verified_actions=[act1, act2, act3],
        inferred_variables={"C:\\reports\\data_2026.csv": "csv_path"},
    )

    assert learned.source == "learned"
    assert "csv_path" in learned.parameters_schema
    assert "{{csv_path}}" in learned.action_templates[1]["arguments"]["text"]

    # Register into registry and check persistence to disk
    registry.register_skill(learned)
    assert store_file.exists()

    # Re-instantiate from fresh registry
    fresh_registry = SkillRegistry(store_file)
    restored = fresh_registry.skills.get(learned.skill_id)
    assert restored is not None
    assert restored.name == "Open CSV Report in Excel"

    # Instantiate the restored learned skill
    instantiated = restored.instantiate(
        {"csv_path": "D:\\quarterly.csv"},
        task_id="task_test_learned",
        epoch=2,
    )
    assert len(instantiated) == 3
    assert instantiated[1].arguments["text"] == "D:\\quarterly.csv"


# ==============================================================================
# 5. Skill Calibration Tracking Tests
# ==============================================================================


def test_skill_calibration_tracking(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    test_skill = ProceduralSkill(
        skill_id="calib_test",
        name="Calibration Test",
        description="Testing stats",
        target_app="chrome",
        tags=["calib"],
        parameters_schema={},
        preconditions=[],
        action_templates=[],
        postconditions=[],
        source="learned",
        execution_count=0,
        success_count=0,
        success_rate=0.0,
    )
    registry.register_skill(test_skill)

    # 1 success
    registry.record_skill_execution("calib_test", success=True)
    assert registry.skills["calib_test"].execution_count == 1
    assert registry.skills["calib_test"].success_count == 1
    assert registry.skills["calib_test"].success_rate == 1.0

    # 1 failure
    registry.record_skill_execution("calib_test", success=False)
    assert registry.skills["calib_test"].execution_count == 2
    assert registry.skills["calib_test"].success_count == 1
    assert registry.skills["calib_test"].success_rate == 0.5


# ==============================================================================
# 6. Planner Integration & Milestone Skill Matching Tests
# ==============================================================================


def test_planner_skill_matching_and_instantiation(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    contract = IntentCompiler.compile("""
1. Navigate to URL https://service.internal/status in Google Chrome
2. Verify page displays operational
""")
    planner = HierarchicalPlanner(contract, skill_registry=registry)

    current_m = planner.get_current_milestone()
    assert current_m is not None

    matched_skills = planner.find_skills_for_milestone(current_m, app="chrome")
    assert len(matched_skills) >= 1
    best_skill = matched_skills[0]
    assert best_skill.skill_id == "chrome_navigate_url"

    # Instantiate plan directly through planner
    actions = planner.instantiate_skill(best_skill, {"url": "https://service.internal/status"})
    assert len(actions) == 3
    assert actions[1].arguments["text"] == "https://service.internal/status"
    assert actions[0].task_id == contract.task_id


# ==============================================================================
# 7. Planner Adaptive Recovery Using App Profile Shortcuts Tests
# ==============================================================================


def test_planner_adaptive_recovery_with_app_shortcuts(tmp_path):
    store_file = tmp_path / "bcie_skills.json"
    registry = SkillRegistry(store_file)

    contract = IntentCompiler.compile("1. Save workbook in Excel")
    planner = HierarchicalPlanner(contract, skill_registry=registry)

    failed_click = BeamAction(
        action_id="act_fail_click_save",
        task_id=contract.task_id,
        operation="click",
        target={"app": "excel", "label": "Save Button"},
        risk_level=RiskLevel.MEDIUM,
    )

    # Recover with application state
    recovery = planner.handle_action_failure(
        failed_click,
        reason="Target coordinate click missed control",
        world_state=ComputerState(active_app=ApplicationContext(app_name="excel")),
    )

    # Should recover by picking up Excel's 'save' shortcut (ctrl+s) from AppProfile!
    assert len(recovery) == 1
    assert recovery[0].operation == "hotkey"
    assert recovery[0].arguments["hotkey"] == "ctrl+s"

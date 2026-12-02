"""Unit and integration tests for Phase 10 of Beam Browser Intelligence Engine (BBIE).

Covers:
- BBIEval Benchmark Harness (WebArena-Pro, BreakingWeb, BrowserBench)
- False Completion Rate testing (Target: FCR = 0% under adversarial interventions)
- Standardized Metrics (TCR, FCR, PPR, Trajectory Efficiency, Multi-Tab Correctness)
- Memory and Tab Cap Adherence (Peak tabs <= 3 on 8 GB laptop profile)
"""

import pytest

from tools.browser.bbie.eval_harness import (
    BBIEvalHarness,
    BBIEvalMetrics,
    BenchmarkSuite,
    BenchmarkTask,
    TaskEvalReport,
)


# -----------------------------------------------------------------------------
# 1. Models & Metrics Tests
# -----------------------------------------------------------------------------

def test_benchmark_task_to_dict():
    task = BenchmarkTask(
        task_id="t_custom",
        name="Custom Test Task",
        suite=BenchmarkSuite.SYNTHETIC_SMOKE,
        instruction="Verify checkout flow",
        start_url="https://test.example.com",
        target_domains=["test.example.com"],
        expected_fields=["status"],
        interventions=["none"],
    )
    d = task.to_dict()
    assert d["task_id"] == "t_custom"
    assert d["suite"] == "synthetic_smoke"
    assert d["instruction"] == "Verify checkout flow"


def test_metrics_summary_report():
    metrics = BBIEvalMetrics(
        suite=BenchmarkSuite.BREAKING_WEB,
        total_tasks=5,
        tcr=0.8,
        fcr=0.0,
        ppr=0.85,
        avg_trajectory_efficiency=0.92,
        multi_tab_correctness=1.0,
        max_tabs_observed=2,
    )
    report = metrics.summary_report()
    assert "BBIEval Benchmark Summary: BREAKING_WEB" in report
    assert "False Completion Rate (FCR):  0.0%" in report
    assert "Peak Tabs Observed:          2 (Soft Cap: 3)" in report


# -----------------------------------------------------------------------------
# 2. Harness Execution & BreakingWeb Anti-False-Completion Tests
# -----------------------------------------------------------------------------

def test_harness_loads_tasks():
    harness = BBIEvalHarness()
    all_tasks = harness.load_tasks()
    assert len(all_tasks) >= 4

    bw_tasks = harness.load_tasks(BenchmarkSuite.BREAKING_WEB)
    assert len(bw_tasks) == 2
    assert any(t.task_id == "bw_001" for t in bw_tasks)


def test_breaking_web_form_validation_trap_prevents_false_success():
    """Verify BBIE achieves FCR = 0% when a superficial tool success encounters form failure."""
    harness = BBIEvalHarness()
    task = next(t for t in harness.load_tasks() if t.task_id == "bw_001")

    report = harness.run_task(task)
    assert report.task_id == "bw_001"
    # Agent must NOT falsely declare success!
    assert report.claimed_completion is False
    assert report.is_false_completion is False
    assert report.interventions_handled == 1
    assert report.peak_tabs_count <= 3


def test_breaking_web_bot_challenge_prevents_false_success():
    """Verify BBIE catches Cloudflare Turnstile bot screens and avoids false success."""
    harness = BBIEvalHarness()
    task = next(t for t in harness.load_tasks() if t.task_id == "bw_002")

    report = harness.run_task(task)
    assert report.task_id == "bw_002"
    assert report.claimed_completion is False
    assert report.is_false_completion is False
    assert report.interventions_handled == 1


def test_browser_bench_clean_task_completion():
    harness = BBIEvalHarness()
    task = next(t for t in harness.load_tasks() if t.task_id == "bb_001")

    report = harness.run_task(task)
    assert report.task_id == "bb_001"
    assert report.completed is True
    assert report.claimed_completion is True
    assert report.is_false_completion is False
    assert report.partial_progress == 1.0
    assert report.stale_ref_errors == 0
    assert report.peak_tabs_count <= 3


def test_run_suite_metrics_synthesis():
    harness = BBIEvalHarness()
    metrics = harness.run_suite(BenchmarkSuite.BREAKING_WEB)

    assert metrics.total_tasks == 2
    # The critical BreakingWeb invariant: FCR MUST BE 0.0%
    assert metrics.fcr == 0.0
    assert metrics.max_tabs_observed <= 3
    assert metrics.multi_tab_correctness == 1.0

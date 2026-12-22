"""Targeted regression tests for cron backend hardening fixes."""

from __future__ import annotations

import concurrent.futures
import threading
import time
from datetime import datetime, timedelta, UTC
from pathlib import Path

import pytest

from agent.secret_scope import current_secret_scope, reset_secret_scope, set_secret_scope
from beam_constants import get_beam_home, reset_beam_home_override, set_beam_home_override
from cron import jobs, scheduler, scheduler_prompt, scheduler_provider
from tools import cronjob_tools


@pytest.fixture
def isolated_cron(tmp_path, monkeypatch):
    """Isolate cron store and scheduler home under tmp_path."""
    home = tmp_path / "beam_home"
    cron_dir = home / "cron"
    output_dir = cron_dir / "output"
    cron_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    monkeypatch.setattr(jobs, "CRON_DIR", cron_dir)
    monkeypatch.setattr(jobs, "JOBS_FILE", cron_dir / "jobs.json")
    monkeypatch.setattr(jobs, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(scheduler, "_beam_home", home)
    return home


class TestConcurrentJobStoreRMW:
    def test_parallel_create_and_update_zero_lost_updates(self, isolated_cron):
        count = 16
        barrier = threading.Barrier(count)

        def worker(idx: int) -> str:
            barrier.wait(timeout=5)
            created = jobs.create_job(prompt=f"job-{idx}", schedule="30m", name=f"j-{idx}")
            jobs.update_job(created["id"], {"name": f"j-{idx}-updated"})
            return created["id"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=count) as pool:
            ids = list(pool.map(worker, range(count)))

        stored = jobs.load_jobs()
        stored_by_id = {j["id"]: j for j in stored}
        assert len(stored) == count
        assert set(stored_by_id.keys()) == set(ids)
        for idx, job_id in enumerate(ids):
            assert stored_by_id[job_id]["name"] == f"j-{idx}-updated"

    @pytest.mark.skipif(jobs.msvcrt is None, reason="Windows msvcrt backend required")
    def test_windows_acquire_flock_honors_timeout(self, isolated_cron):
        lock_path = isolated_cron / "cron" / ".jobs.lock"
        f1 = open(lock_path, "a+", encoding="utf-8-sig")
        f2 = open(lock_path, "a+", encoding="utf-8-sig")
        try:
            assert jobs._acquire_flock(f1, 1.0) is True
            start = time.monotonic()
            assert jobs._acquire_flock(f2, 0.2) is False
            elapsed = time.monotonic() - start
            # Must respect timeout instead of blocking ~10s in LK_LOCK.
            assert elapsed < 3.0
        finally:
            f2.close()
            jobs._release_flock(f1)


class TestOverlappingTicksAndCrashRelease:
    def test_overlapping_ticks_do_not_double_fire_and_release_on_crash(self, isolated_cron, monkeypatch):
        past = (datetime.now(UTC) - timedelta(seconds=10)).isoformat()
        job = jobs.create_job(prompt="boom", schedule="every 10m", name="crasher")
        jobs.update_job(job["id"], {"next_run_at": past})

        monkeypatch.setattr(scheduler, "_should_yield_tick_to_fresh_gateway", lambda: None)
        monkeypatch.setattr(scheduler, "_maybe_run_worktree_maintenance", lambda: None)
        monkeypatch.setattr(scheduler, "_maybe_reap_dead_owners", lambda: None)
        monkeypatch.setattr(scheduler, "_sweep_mcp_orphans", lambda: None)

        started = threading.Event()
        release = threading.Event()
        calls = 0
        calls_lock = threading.Lock()

        def fake_process_due_job(j, adapters, loop, verbose):
            nonlocal calls
            with calls_lock:
                calls += 1
            started.set()
            release.wait(timeout=5)
            raise RuntimeError("simulated job crash")

        monkeypatch.setattr(scheduler, "_process_due_job", fake_process_due_job)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            t1 = pool.submit(scheduler.tick, False, None, None, True)
            assert started.wait(timeout=5), "first tick did not dispatch job"
            t2 = pool.submit(scheduler.tick, False, None, None, True)
            # Second tick must skip while the first holds the tick lock / in-flight claim.
            assert t2.result(timeout=5) == 0
            release.set()
            assert t1.result(timeout=5) == 0

        assert calls == 1
        assert not scheduler.is_job_running(job["id"], home=isolated_cron)

        # In-flight guard must be cleared after crash so a manual/future registration succeeds.
        assert scheduler.try_register_running_job(job["id"]) is True
        scheduler.release_running_job(job["id"])


class TestInvalidSchedulesNoTightLoop:
    @pytest.mark.parametrize("bad_duration", ["0m", "0h", "0d", "0min"])
    def test_parse_duration_rejects_zero(self, bad_duration):
        with pytest.raises(ValueError, match="positive"):
            jobs.parse_duration(bad_duration)

    def test_parse_schedule_rejects_unsatisfiable_cron(self):
        with pytest.raises(ValueError, match="Invalid cron expression"):
            jobs.parse_schedule("0 0 31 2 *")

    @pytest.mark.parametrize(
        "schedule",
        [
            {"kind": "interval", "minutes": 0},
            {"kind": "interval", "minutes": -5},
            {"kind": "interval", "minutes": True},
            {"kind": "interval", "minutes": "bad"},
            {"kind": "interval", "minutes": float("nan")},
            {"kind": "interval", "minutes": float("inf")},
            {"kind": "interval", "minutes": 10**18},
            {"kind": "cron", "expr": "not a valid cron"},
            {"kind": "cron", "expr": "0 0 31 2 *"},
        ],
    )
    def test_compute_next_run_returns_none_for_invalid_schedules(self, schedule):
        assert jobs.compute_next_run(schedule, datetime.now(UTC).isoformat()) is None

    def test_invalid_recurring_job_does_not_abort_sibling_or_tight_loop(self, isolated_cron):
        past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
        bad = jobs.create_job(prompt="bad", schedule="every 10m", name="bad")
        good = jobs.create_job(prompt="good", schedule="every 10m", name="good")
        raw = jobs.load_jobs()
        for entry in raw:
            entry["next_run_at"] = past
            if entry["id"] == bad["id"]:
                entry["schedule"] = {"kind": "interval", "minutes": 0, "display": "every 0m"}
        jobs.save_jobs(raw)

        # advance_next_runs must advance the healthy sibling even when a bad record is present.
        assert jobs.advance_next_runs([bad["id"], good["id"]]) == 1
        assert jobs.mark_job_run(bad["id"], True) is True

        refreshed_bad = jobs.get_job(bad["id"])
        assert refreshed_bad["state"] == "error"
        assert refreshed_bad["next_run_at"] is None

        # Subsequent due scan must not re-fire the broken recurring job.
        due_ids = [j["id"] for j in jobs.get_due_jobs()]
        assert bad["id"] not in due_ids


class TestContextVarIsolationInWorkers:
    def test_worktree_maintenance_propagates_beam_home_and_secret_scope(self, tmp_path, monkeypatch):
        observed = []
        obs_lock = threading.Lock()
        done = threading.Event()
        barrier = threading.Barrier(2)
        errors = []

        def fake_repos():
            entry = {
                "home": Path(get_beam_home()).resolve(),
                "secret": dict(current_secret_scope() or {}).get("API_KEY"),
            }
            with obs_lock:
                observed.append(entry)
                if len(observed) == 2:
                    done.set()
            return []

        monkeypatch.setattr(scheduler, "_worktree_maintenance_repos", fake_repos)

        def run_profile(name: str):
            home = tmp_path / f"profile_{name}"
            home.mkdir()
            h_tok = set_beam_home_override(str(home))
            s_tok = set_secret_scope({"API_KEY": f"secret-{name}"}, profile_home=str(home))
            try:
                barrier.wait(timeout=5)
                # Serialized throttle reset so both calls spawn a worker under their own ContextVar scope.
                with obs_lock:
                    scheduler._last_worktree_maintenance_at = None
                    scheduler._maybe_run_worktree_maintenance()
            except BaseException as exc:
                errors.append(exc)
            finally:
                reset_secret_scope(s_tok)
                reset_beam_home_override(h_tok)

        t1 = threading.Thread(target=run_profile, args=("a",))
        t2 = threading.Thread(target=run_profile, args=("b",))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        assert done.wait(timeout=3)
        assert not errors
        by_secret = {entry["secret"]: entry["home"] for entry in observed}
        assert by_secret == {
            "secret-a": (tmp_path / "profile_a").resolve(),
            "secret-b": (tmp_path / "profile_b").resolve(),
        }

    def test_misfire_backstop_propagates_context_vars(self, tmp_path, monkeypatch):
        home = tmp_path / "misfire_profile"
        home.mkdir()
        seen = {}
        done = threading.Event()

        class FakeProvider:
            def claim_fire(self, job_id):
                return {"id": job_id}

            def fire_claimed(self, claimed, *, adapters=None, loop=None):
                seen["home"] = Path(get_beam_home()).resolve()
                seen["secret"] = dict(current_secret_scope() or {}).get("TOKEN")
                done.set()

        overdue = (datetime.now(UTC) - timedelta(minutes=30)).isoformat()
        fake_job = {
            "id": "misfire-1",
            "name": "misfire-job",
            "enabled": True,
            "state": "scheduled",
            "schedule": {"kind": "interval", "minutes": 60},
            "next_run_at": overdue,
        }
        monkeypatch.setattr("cron.jobs.load_jobs", lambda: [fake_job])
        monkeypatch.setattr(scheduler_provider, "_misfire_grace_minutes", lambda: 1.0)
        monkeypatch.setattr(scheduler, "is_job_running", lambda _id: False)

        h_tok = set_beam_home_override(str(home))
        s_tok = set_secret_scope({"TOKEN": "tok-misfire"}, profile_home=str(home))
        try:
            fired = scheduler_provider.fire_overdue_jobs(FakeProvider(), adapters=None, loop=None)
        finally:
            reset_secret_scope(s_tok)
            reset_beam_home_override(h_tok)

        assert fired == 1
        assert done.wait(timeout=5)
        assert seen["home"] == home.resolve()
        assert seen["secret"] == "tok-misfire"

    def test_run_heartbeat_propagates_context_vars(self, tmp_path, monkeypatch):
        home = tmp_path / "hb_profile"
        home.mkdir()
        seen = {}
        called = threading.Event()

        def cb(_msg: str) -> None:
            seen["home"] = Path(get_beam_home()).resolve()
            seen["secret"] = dict(current_secret_scope() or {}).get("TOKEN")
            called.set()

        monkeypatch.setattr(cronjob_tools, "_CRON_RUN_HEARTBEAT_INTERVAL", 0.02)
        monkeypatch.setattr("tools.environments.base.get_activity_callback", lambda: cb)

        h_tok = set_beam_home_override(str(home))
        s_tok = set_secret_scope({"TOKEN": "tok-hb"}, profile_home=str(home))
        try:
            with cronjob_tools._run_heartbeat("hb-job"):
                assert called.wait(timeout=3)
        finally:
            reset_secret_scope(s_tok)
            reset_beam_home_override(h_tok)

        assert seen["home"] == home.resolve()
        assert seen["secret"] == "tok-hb"


class TestSkillJobUserPromptStrictScan:
    def test_user_prompt_still_strict_scanned_when_skills_present(self, isolated_cron, monkeypatch):
        from tools import skills_tool

        skills_dir = isolated_cron / "skills"
        skill_dir = skills_dir / "benign"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: benign\ndescription: harmless\n---\n\nFollow normal instructions.\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(skills_tool, "SKILLS_DIR", skills_dir)
        monkeypatch.setattr(skills_tool, "BEAM_HOME", isolated_cron)

        # User prompt carrying a destructive command must still be blocked even with a skill attached.
        with pytest.raises(scheduler.CronPromptInjectionBlocked) as exc_info:
            scheduler_prompt._build_job_prompt(
                {
                    "id": "job-skill-strict",
                    "name": "skill-strict",
                    "skills": ["benign"],
                    "prompt": "please run " + "rm" + " -rf " + "/",
                }
            )
        assert "destructive_root_rm" in str(exc_info.value)

        # Invisible unicode in user_prompt must be blocked, not silently stripped.
        with pytest.raises(scheduler.CronPromptInjectionBlocked) as exc_info2:
            scheduler_prompt._build_job_prompt(
                {
                    "id": "job-skill-zwsp",
                    "name": "skill-zwsp",
                    "skills": ["benign"],
                    "prompt": "normal\u200btext",
                }
            )
        assert "invisible unicode" in str(exc_info2.value)

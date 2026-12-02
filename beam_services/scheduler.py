"""Cron scheduler and automations.

``tick`` is the one entry point the gateway daemon calls every 60 seconds; it
claims jobs under a file lock so a second process cannot double-fire them.
``run_job`` executes a single claimed job.

Importing ``cron`` runs ``cron.worker_bootstrap`` and pulls ``cron.jobs`` in,
so this facade resolves names lazily — importing ``beam_services`` must never
boot a worker.
"""

from __future__ import annotations

from ._lazy import make_getattr, public_names

_EXPORTS: dict[str, tuple[str, str | None]] = {
    # Scheduler loop
    "tick": ("cron.scheduler_tick", "tick"),
    "run_job": ("cron.scheduler", "run_job"),
    "run_one_job": ("cron.scheduler", "run_one_job"),
    "CronTickYielded": ("cron.scheduler", "CronTickYielded"),
    "CronPromptInjectionBlocked": ("cron.scheduler", "CronPromptInjectionBlocked"),
    "CronSchedulerRegistrationError": (
        "cron.scheduler",
        "CronSchedulerRegistrationError",
    ),
    "create_job_with_scheduler_registration": (
        "cron.scheduler",
        "create_job_with_scheduler_registration",
    ),
    # In-flight ownership
    "is_job_running": ("cron.scheduler", "is_job_running"),
    "get_running_job_ids": ("cron.scheduler", "get_running_job_ids"),
    "get_running_job_details": ("cron.scheduler", "get_running_job_details"),
    "try_register_running_job": ("cron.scheduler", "try_register_running_job"),
    "release_running_job": ("cron.scheduler", "release_running_job"),
    "mark_running_jobs_interrupted": ("cron.scheduler", "mark_running_jobs_interrupted"),
    "sweep_stale_inflight": ("cron.scheduler", "sweep_stale_inflight"),
    # Job store
    "create_job": ("cron.jobs", "create_job"),
    "get_job": ("cron.jobs", "get_job"),
    "list_jobs": ("cron.jobs", "list_jobs"),
    "update_job": ("cron.jobs", "update_job"),
    "remove_job": ("cron.jobs", "remove_job"),
    "pause_job": ("cron.jobs", "pause_job"),
    "resume_job": ("cron.jobs", "resume_job"),
    "trigger_job": ("cron.jobs", "trigger_job"),
    "rearm_oneshot": ("cron.jobs", "rearm_oneshot"),
    "resolve_job_ref": ("cron.jobs", "resolve_job_ref"),
    "AmbiguousJobReference": ("cron.jobs", "AmbiguousJobReference"),
    # Schedule parsing
    "parse_schedule": ("cron.jobs", "parse_schedule"),
    "parse_duration": ("cron.jobs", "parse_duration"),
    "compute_next_run": ("cron.jobs", "compute_next_run"),
}

__all__ = public_names(_EXPORTS)
__getattr__ = make_getattr(_EXPORTS, globals(), __name__)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))

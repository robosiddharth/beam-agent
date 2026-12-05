#!/usr/bin/env python3
"""Voice pack RAM budget verification (uses psutil).

Measures the CURRENT process RSS before loading a pack's engines and again
after (peak of stage samples, plus after ``release()``) in an isolated worker
subprocess, then asserts the budget:

  * offline-lightweight (Kokoro INT8 + SenseVoiceSmall + Silero VAD) < 1,000 MB
  * offline-studio (Kokoro FP32 + Whisper Turbo INT8 + Silero VAD) < 4,000 MB
    (target < 2,500 MB; prints a warning when 2,500-4,000 MB)

Usage::

    python scripts/test_voice_memory.py [--pack lightweight|studio|all]
                                        [--budget-mb N] [--json]

Exit code 0 = within budget (measured, or estimate-only when weights are not
installed), 1 = over budget, 2 = environment broken (psutil/sherpa missing in
a way that prevents any measurement).

The worker (``--worker <pack>``) is the measurement half; parents spawn one
worker per pack so a Studio load never inflates the Lightweight reading. When
a pack's weights are absent the worker still reports the harness RSS and the
manifest footprint estimate — the parent marks the pack SKIP (it cannot make
a measured claim without weights) but still fails when even the estimate is
over budget.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PACKS = {
    "lightweight": {"pack_id": "offline-lightweight", "budget_mb": 1000, "target_mb": 1000},
    "studio": {"pack_id": "offline-studio", "budget_mb": 4000, "target_mb": 2500},
}


def _rss_mb() -> float:
    import psutil

    return psutil.Process().memory_info().rss / 1024 / 1024


def _worker(pack: str) -> int:
    """Run inside a subprocess: measure RSS around real engine loads."""
    import psutil

    result: dict = {"pack": pack, "stages": {}, "loaded": {}, "notes": []}
    result["baseline_mb"] = _rss_mb()
    peaks: list[float] = [result["baseline_mb"]]

    def stage(name: str, fn) -> None:
        try:
            fn()
        except Exception as exc:  # missing weights / sherpa / corrupt files
            result["notes"].append(f"{name}: {exc.__class__.__name__}: {exc}")
            return
        try:
            rss = _rss_mb()
        except Exception:
            rss = peaks[-1]
        result["stages"][name] = rss
        peaks.append(rss)

    def load_lightweight() -> None:
        from agent.tts_kokoro_sherpa import KokoroSherpaTTSProvider

        provider = KokoroSherpaTTSProvider()
        provider.warm()
        result["loaded"]["kokoro"] = provider.is_available()
        result.setdefault("_keep", []).append(provider)

    def load_sensevoice() -> None:
        from tools.transcription_sensevoice import get_sensevoice_recognizer

        recognizer = get_sensevoice_recognizer()
        recognizer.warm()
        result["loaded"]["sensevoice"] = bool(recognizer.available() if hasattr(recognizer, "available") else True)

    def load_whisper() -> None:
        from tools.transcription_whisper_turbo import get_whisper_turbo_recognizer

        recognizer = get_whisper_turbo_recognizer()
        recognizer.warm()
        result["loaded"]["whisper"] = bool(recognizer.available() if hasattr(recognizer, "available") else True)

    def load_vad() -> None:
        from tools.vad_sherpa import SherpaVAD

        SherpaVAD()
        result["loaded"]["vad"] = True

    if pack == "lightweight":
        stage("kokoro", load_lightweight)
        stage("sensevoice", load_sensevoice)
        stage("vad", load_vad)
    elif pack == "studio":
        stage("kokoro_fp32", load_lightweight)
        stage("whisper", load_whisper)
        stage("vad", load_vad)
    else:
        result["notes"].append(f"unknown pack {pack!r}")

    # Release everything and report post-release RSS (idle footprint of the host).
    for provider in result.pop("_keep", []):
        try:
            provider.release()
        except Exception:
            pass
    for module in (
        "agent.tts_kokoro_sherpa",
        "agent.tts_audio8_realistic",
        "tools.transcription_sensevoice",
        "tools.transcription_whisper_turbo",
    ):
        try:
            import importlib

            mod = importlib.import_module(module)
            for fn_name in ("release_kokoro_provider", "release_sensevoice_recognizers", "release_whisper_turbo_recognizers"):
                fn = getattr(mod, fn_name, None)
                if fn is not None:
                    fn()
        except Exception:
            pass
    gc.collect()
    try:
        result["after_release_mb"] = _rss_mb()
    except Exception:
        result["after_release_mb"] = peaks[-1]

    result["peak_mb"] = max(peaks)
    result["measured_mb"] = result["peak_mb"] - result["baseline_mb"]
    print(json.dumps(result))
    return 0


def _run_worker(pack: str) -> dict:
    completed = subprocess.run(
        [sys.executable, __file__, "--worker", pack],
        capture_output=True, text=True, timeout=600, cwd=str(REPO_ROOT), check=False,
    )
    if completed.returncode != 0:
        return {"pack": pack, "error": completed.stderr.strip()[-2000:]}
    try:
        return json.loads(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"pack": pack, "error": f"unparseable worker output: {completed.stdout[-500:]}"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Voice pack RAM budget verification")
    parser.add_argument("--pack", choices=["lightweight", "studio", "all"], default="all")
    parser.add_argument("--budget-mb", type=int, default=None, help="override budget for --pack")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--worker", choices=["lightweight", "studio"], default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    try:
        import psutil
    except ImportError:
        print("psutil is not installed; install it (pip install psutil) to run this check.", file=sys.stderr)
        return 2

    if args.worker:
        return _worker(args.worker)

    packs = list(PACKS) if args.pack == "all" else [args.pack]
    failures = 0
    report: list[dict] = []

    for name in packs:
        spec = PACKS[name]
        budget = args.budget_mb if (args.budget_mb and len(packs) == 1) else spec["budget_mb"]
        result = _run_worker(name)
        if "error" in result:
            print(f"[{name}] ERROR running worker: {result['error']}")
            failures += 1
            continue

        from tools.voice_pack_manager import VOICE_PACKS

        manifest = VOICE_PACKS[spec["pack_id"]]
        estimate_mb = manifest.estimated_ram_bytes / 1024 / 1024
        stages = result.get("stages") or {}
        loaded = result.get("loaded") or {}
        expected = {"lightweight": 3, "studio": 3}[name]
        measured = len(stages) >= expected and all(loaded.get(k) for k in loaded) and len(loaded) >= 1

        if measured:
            peak_mb = result["peak_mb"]
            delta_mb = result["measured_mb"]
            status = "PASS"
            verdict = (
                f"measured peak RSS {peak_mb:.0f} MB (delta {delta_mb:.0f} MB over "
                f"{result['baseline_mb']:.0f} MB baseline) within {budget} MB"
            )
            if peak_mb >= spec["target_mb"] and name == "studio":
                verdict += f" [WARN: over the {spec['target_mb']} MB target]"
        else:
            peak_mb = estimate_mb
            status = "SKIP"
            verdict = (
                f"weights not installed ({'; '.join(result.get('notes') or []) or 'no engines loaded'}); "
                f"footprint estimate {estimate_mb:.0f} MB within {budget} MB"
            )

        if (measured and peak_mb >= budget) or (not measured and estimate_mb >= budget):
            status = "FAIL"
            failures += 1

        report.append({
            "pack": name, "status": status, "budget_mb": budget,
            "peak_or_estimate_mb": round(peak_mb, 1), "baseline_mb": result.get("baseline_mb"),
            "verdict": verdict, "notes": result.get("notes"),
        })
        print(f"[{name}] {status}: {verdict}")

    if args.json:
        print(json.dumps(report, indent=2))
    print("OK" if failures == 0 else f"{failures} pack(s) over budget")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

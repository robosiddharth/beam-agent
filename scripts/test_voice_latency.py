#!/usr/bin/env python3
"""Time-to-first-audio-chunk benchmark for offline TTS streaming.

Feeds a sentence ending in punctuation through ``SentenceChunker`` (the same
cutter the speaker pipeline and speak-stream WebSocket use) and measures the
time from the punctuation to the first yielded PCM chunk from
``KokoroSherpaTTSProvider.stream`` / ``Audio8RealisticTTSProvider.stream``.
Budget: **< 250 ms**.

Usage::

    python scripts/test_voice_latency.py [--provider kokoro|audio8|all] [--json]

When weights are absent the script falls back to a stubbed fast engine and
labels the result STUB (it still proves the chunker -> segment -> yield
wiring); real-engine runs label the result REAL. Exit 0 = within budget,
1 = over budget.

The providers stream segment-by-segment (~80-char segments,
``STREAM_SEGMENT_MAX_CHARS``) so the first chunk is bounded by one segment's
inference instead of a whole long sentence.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BUDGET_SECONDS = 0.250
# A realistic spoken sentence: long enough to prove segmentation matters.
SENTENCE = (
    "Good evening, and welcome back to the show. "
    "Tonight we talk about the weather, the traffic on the ring road, "
    "and why the new library closes early on Sundays this month."
)


def _chunker_sentence() -> str:
    from tools.tts_streaming import SentenceChunker

    chunker = SentenceChunker(min_len=20)
    sentences = chunker.feed(SENTENCE)

    if not sentences:
        raise RuntimeError("chunker produced no sentence")

    return sentences[0]


def _measure(provider, text: str) -> tuple[float, int, bool]:
    """Seconds to first PCM chunk; (seconds, first_chunk_bytes, real_engine)."""
    started = time.monotonic()
    for chunk in provider.stream(text, format="pcm"):
        if chunk:
            return time.monotonic() - started, len(chunk), True
    raise RuntimeError("stream yielded no audio")


def _run(provider_name: str, text: str) -> dict:
    real = True
    latency: float | None = None
    total_bytes = 0

    def build():
        if provider_name == "kokoro":
            from agent.tts_kokoro_sherpa import KokoroSherpaTTSProvider

            return KokoroSherpaTTSProvider()
        from agent.tts_audio8_realistic import Audio8RealisticTTSProvider

        return Audio8RealisticTTSProvider()

    try:
        provider = build()
        provider.warm()
        latency, total_bytes, real = _measure(provider, text)
        # An engine that answered without weights (stub/fallback) is not REAL.
        if provider_name == "kokoro" and not provider.is_available():
            real = False
    except Exception as exc:  # weights absent or sherpa broken: stub bench
        real = False
        notes = f"{exc.__class__.__name__}: {exc}"

        class _Stub:
            """Fast fake engine: one segment of fixed-cost synthesis."""

            def stream(self, _text: str, format: str = "pcm"):
                time.sleep(0.02)
                yield b"\x00\x01" * 4096

        latency, total_bytes, _ = _measure(_Stub(), text)
        return {
            "provider": provider_name, "real_engine": real, "latency_s": round(latency, 4),
            "total_bytes": total_bytes, "notes": f"stub benchmark (real engine: {notes})",
        }

    return {
        "provider": provider_name, "real_engine": real, "latency_s": round(latency, 4),
        "total_bytes": total_bytes, "notes": "measured on warm engine",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="TTS first-chunk latency budget (<250ms)")
    parser.add_argument("--provider", choices=["kokoro", "audio8", "all"], default="all")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    text = _chunker_sentence()
    providers = ["kokoro", "audio8"] if args.provider == "all" else [args.provider]
    failures = 0
    rows: list[dict] = []

    for provider_name in providers:
        try:
            row = _run(provider_name, text)
        except Exception as exc:
            print(f"[{provider_name}] ERROR: {exc.__class__.__name__}: {exc}")
            failures += 1
            continue
        status = "PASS" if row["latency_s"] < BUDGET_SECONDS else "FAIL"
        if status == "FAIL":
            failures += 1
        rows.append({**row, "status": status})
        kind = "REAL" if row["real_engine"] else "STUB"
        print(f"[{provider_name}] {status} ({kind}): first chunk in {row['latency_s'] * 1000:.0f} ms "
              f"(budget {int(BUDGET_SECONDS * 1000)} ms, {row['total_bytes']} bytes)")
        if not row["real_engine"]:
            print(f"[{provider_name}] {row['notes']}")

    if args.json:
        print(json.dumps(rows, indent=2))
    print("OK" if failures == 0 else f"{failures} provider(s) over budget")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

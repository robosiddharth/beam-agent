"""Streaming latency: first PCM chunk must land inside the 250 ms budget.

Covers the segment slicer both offline engines stream through, and that
``stream()`` yields incrementally (first segment's audio before later
segments are synthesized) with a stubbed fast engine.
"""

import time

from agent.tts_audio8_realistic import _stream_segments as _audio8_segments
from agent.tts_kokoro_sherpa import STREAM_SEGMENT_MAX_CHARS, _stream_segments
from tools.tts_streaming import SentenceChunker


def test_segments_respect_the_max_chars_bound():
    text = " ".join(f"word{i}" for i in range(200))
    segments = _stream_segments(text)
    assert len(segments) > 1
    assert all(len(s) <= STREAM_SEGMENT_MAX_CHARS for s in segments)
    assert " ".join(segments) == text


def test_short_sentence_stays_whole():
    assert _stream_segments("Hello world.") == ["Hello world."]
    assert _audio8_segments("Hello world.") == ["Hello world."]
    assert _stream_segments("") == []


def test_chunker_cuts_at_punctuation_before_streaming():
    chunker = SentenceChunker(min_len=20)
    sentences = chunker.feed("Good evening, welcome back. Tonight we talk. ")
    assert sentences and sentences[0].strip().endswith(".")


class _StubKokoro:
    def __init__(self):
        self.calls: list[str] = []

    def _kokoro_samples_or_piper(self, text, *, voice=None, speed=None):
        self.calls.append(text)
        time.sleep(0.001)
        return [0.5] * 480, 24000

    def _fallback_enabled(self):
        return False


def test_stream_yields_first_segment_before_synthesising_the_rest():
    from agent.tts_kokoro_sherpa import KokoroSherpaTTSProvider

    provider = KokoroSherpaTTSProvider.__new__(KokoroSherpaTTSProvider)
    stub = _StubKokoro()
    provider._kokoro_samples_or_piper = stub._kokoro_samples_or_piper

    text = " ".join(["word"] * 200)
    gen = provider.stream(text, format="pcm")
    started = time.monotonic()
    first = next(gen)
    first_elapsed = time.monotonic() - started

    # One segment synthesized, several to go: latency is a segment, not a sentence.
    assert len(first) > 0
    assert first_elapsed < 0.250
    assert len(stub.calls) < len(_stream_segments(text))
    for _ in gen:
        pass
    assert stub.calls == _stream_segments(text)

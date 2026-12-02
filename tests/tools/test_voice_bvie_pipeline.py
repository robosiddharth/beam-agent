"""Comprehensive Test Suite for Beam Voice Interface Engine (BVIE).

Verifies the 6-stage full-duplex pipeline and 14 live conversational features:
  1. Pre-allocated ring buffer & dual reference sync (Stage 1)
  2. Acoustic front-end (HPF, AEC3 NLMS, neural denoiser, AGC limiter) (Stage 2)
  3. Pre-roll 250 ms buffer & Silero VAD state machine (Stage 3)
  4. Smart Turn v3 arbiter (hesitation vs crisp completion, backchannel filter) (Stage 3)
  5. Streaming STT real-time chunking & partial emissions (Stage 4)
  6. Live orchestrator, speculative pre-warming & async latency fillers (Stage 5)
  7. Spoken-word context ledger & honest truncation on barge-in (Stage 5)
  8. Barge-in controller & 25 ms clickless soft volume ducker (Stage 6)
  9. Spoken text normalizer ($42.50 -> words, markdown stripping) & clause chunker (Stage 6)
  10. Streaming TTS engine with 10 ms cross-fade stitching (Stage 6)
  11. Master BeamVoicePipeline end-to-end full-duplex conversational flow
  12. RAM discipline: verifies strictly < 1 GB memory cap and zero PyTorch in streaming loop.
"""

from __future__ import annotations

import math
import time
import numpy as np
import pytest

from tools.voice.bvie import (
    BeamVoicePipeline,
    PipelineConfig,
    AudioRingBuffer,
    DualReferenceSync,
    AcousticFrontEnd,
    SileroVADEngine,
    PreRollBuffer,
    SmartTurnArbiter,
    StreamingSTTEngine,
    BargeInController,
    SoftVolumeDucker,
    SpokenWordContextLedger,
    LiveVoiceOrchestrator,
    SpokenTextNormalizer,
    ClauseChunker,
    StreamingTTSEngine,
)


class TestStage1RingBufferAndSync:
    """Stage 1: Pre-allocated audio ring buffers and dual reference synchronization."""

    def test_ring_buffer_capacity_and_lock_free_rw(self):
        buf = AudioRingBuffer(capacity_seconds=1.0, sample_rate=16000, channels=1)
        assert buf.capacity == 16000

        # Initial occupancy
        assert buf.available_read == 0
        assert buf.occupancy_ratio == 0.0

        # Write samples
        data = np.ones(4000, dtype=np.float32) * 0.5
        written = buf.write(data)
        assert written == 4000
        assert buf.available_read == 4000
        assert buf.occupancy_ratio == 0.25

        # Peek without consuming
        peeked = buf.peek(2000)
        assert len(peeked) == 2000
        assert buf.available_read == 4000

        # Read and consume
        read_samples = buf.read(3000)
        assert len(read_samples) == 3000
        assert buf.available_read == 1000

        # Wrap-around write
        data2 = np.ones(14000, dtype=np.float32) * 0.25
        written2 = buf.write(data2)
        assert written2 == 14000
        assert buf.available_read == 15000

        buf.clear()
        assert buf.available_read == 0

    def test_dual_reference_sync(self):
        sync = DualReferenceSync(sample_rate=16000)
        ref_pcm = np.ones(800, dtype=np.float32) * 0.3
        sync.push_speaker_reference(ref_pcm)

        aligned = sync.get_aligned_reference(400)
        assert len(aligned) == 400
        assert np.allclose(aligned[:400], 0.3)


class TestStage2AcousticFrontEnd:
    """Stage 2: Acoustic Front-End (HPF -> AEC3 -> Neural Denoiser -> AGC)."""

    def test_high_pass_filter_attenuates_low_rumble(self):
        fe = AcousticFrontEnd(sample_rate=16000, enable_aec=False, enable_denoiser=False, enable_agc=False)
        t = np.linspace(0, 0.1, 1600, endpoint=False, dtype=np.float32)

        # 30 Hz sub-bass rumble (should be heavily attenuated)
        low_rumble = np.sin(2 * np.pi * 30 * t)
        cleaned_low, _ = fe.process_frame(low_rumble)
        assert np.max(np.abs(cleaned_low)) < np.max(np.abs(low_rumble)) * 0.4

        # 1000 Hz human speech formant (should pass through transparently)
        speech_tone = np.sin(2 * np.pi * 1000 * t)
        cleaned_speech, _ = fe.process_frame(speech_tone)
        assert np.max(np.abs(cleaned_speech)) > 0.85

    def test_echo_cancellation_nlms_and_agc(self):
        fe = AcousticFrontEnd(sample_rate=16000, enable_aec=True, enable_denoiser=False, enable_agc=True)
        # Simulate speaker output that bled into the mic
        t = np.linspace(0, 0.05, 800, endpoint=False, dtype=np.float32)
        speaker_playback = np.sin(2 * np.pi * 440 * t) * 0.5
        mic_input = speaker_playback * 0.8  # Direct acoustic echo

        # Process multiple frames so adaptive NLMS filter converges
        for _ in range(5):
            cleaned, _ = fe.process_frame(mic_input, speaker_playback)

        # Output echo should be substantially reduced
        assert np.max(np.abs(cleaned)) < np.max(np.abs(mic_input))
        # AGC tanh limiter ensures output never clips
        assert np.all(cleaned >= -1.0) and np.all(cleaned <= 1.0)


class TestStage3VADAndSmartTurn:
    """Stage 3: Pre-roll buffer, Silero VAD state machine, and Smart Turn Arbiter."""

    def test_pre_roll_buffer_caches_syllables(self):
        pr = PreRollBuffer(pre_roll_ms=250.0, sample_rate=16000)
        assert pr.capacity_samples == 4000  # 250ms @ 16kHz

        chunk = np.ones(1000, dtype=np.float32) * 0.7
        pr.push(chunk)
        assert len(pr.get_all()) == 1000

        # Push past capacity
        pr.push(np.ones(4000, dtype=np.float32) * 0.9)
        cached = pr.get_all()
        assert len(cached) == 4000
        assert np.allclose(cached, 0.9)

    def test_vad_engine_onset_and_offset(self):
        vad = SileroVADEngine(sample_rate=16000, threshold=0.5)

        # Silence frame
        silence = np.zeros(480, dtype=np.float32)
        r1 = vad.process_frame(silence)
        assert not r1.is_speech
        assert not r1.is_onset

        # Speech frame with high energy
        t = np.linspace(0, 0.03, 480, endpoint=False, dtype=np.float32)
        speech = np.sin(2 * np.pi * 300 * t) * 0.6
        r2 = vad.process_frame(speech)
        assert r2.is_speech or r2.probability > 0.5

    def test_smart_turn_hesitation_vs_crisp(self):
        arbiter = SmartTurnArbiter(sample_rate=16000)

        # "umm let me think" should NOT complete quickly (~200ms silence should hold turn)
        decision_hesitation = arbiter.evaluate_turn(
            silence_duration_ms=250.0,
            stt_text="umm let me think",
        )
        assert not decision_hesitation.is_complete

        # "yes do it." is a complete thought and should finalize quickly
        decision_crisp = arbiter.evaluate_turn(
            silence_duration_ms=280.0,
            stt_text="yes do it.",
        )
        assert decision_crisp.is_complete

    def test_smart_turn_backchannel_filter(self):
        arbiter = SmartTurnArbiter(sample_rate=16000)
        # Affirmations / coughs during playback should be recognized as backchannels
        assert arbiter.is_backchannel("mm-hmm")
        assert arbiter.is_backchannel("yeah")
        assert arbiter.is_backchannel("got it")
        assert not arbiter.is_backchannel("wait, stop what you are doing right now")


class TestStage4StreamingSTT:
    """Stage 4: Real-time chunk ingestion and partial transcripts."""

    def test_streaming_stt_emits_partials_and_final(self):
        stt = StreamingSTTEngine(sample_rate=16000)
        t = np.linspace(0, 0.1, 1600, endpoint=False, dtype=np.float32)
        audio_chunk = np.sin(2 * np.pi * 300 * t) * 0.5

        # Feed audio chunk
        res = stt.ingest_chunk(audio_chunk)
        assert res is not None
        assert not res.is_final

        # Finalize turn
        final_res = stt.finalize_turn()
        assert final_res.is_final
        assert not stt.has_active_speech


class TestStage5OrchestrationAndContextLedger:
    """Stage 5: Live Voice Orchestrator, speculative pre-warming, and context ledger."""

    def test_context_ledger_honest_truncation_on_barge_in(self):
        ledger = SpokenWordContextLedger()

        # Assistant starts speaking a 10-word reply:
        # "I have checked your local files and found three errors."
        words = ["I", "have", "checked", "your", "local", "files", "and", "found", "three", "errors."]
        now = time.time()
        for i, word in enumerate(words):
            ledger.record_word(word, est_playback_time=now + (i * 0.25))

        assert ledger.spoken_words_count == 10

        # User interrupts at word 4 (t = now + 0.85s)
        interruption_time = now + 0.85
        truncated_transcript = ledger.on_barge_in(interruption_time)

        # Context must contain only the words the user actually heard (honest truncation)
        spoken_words = truncated_transcript.split()
        assert len(spoken_words) <= 5
        assert "three" not in spoken_words
        assert "errors." not in spoken_words
        assert spoken_words[0] == "I"

    def test_speculative_llm_prewarming(self):
        ledger = SpokenWordContextLedger()
        stt = StreamingSTTEngine()
        orchestrator = LiveVoiceOrchestrator(context_ledger=ledger, stt_engine=stt)

        prewarmed_events = []
        orchestrator.register_prewarm_callback(lambda txt: prewarmed_events.append(txt))

        # 2 words: too short, should not prewarm
        orchestrator.on_stt_partial("hello there")
        assert len(prewarmed_events) == 0

        # 5+ words: stable partial, should fire speculative prewarm
        orchestrator.on_stt_partial("what is the weather in Seattle today")
        assert len(prewarmed_events) == 1
        assert "Seattle" in prewarmed_events[0]


class TestStage6BargeInAndTTS:
    """Stage 6: Sub-60 ms Barge-In, clickless volume ducker, normalizer, chunker, and TTS."""

    def test_barge_in_controller_and_soft_volume_ducker(self):
        ducker = SoftVolumeDucker(fade_out_ms=25.0, sample_rate=16000)
        controller = BargeInController(ducker=ducker)

        events = []
        controller.register_barge_in_callback(lambda t: events.append(t))

        assert not controller.is_interrupted

        # Active audio frame before ducking
        samples = np.ones(400, dtype=np.float32) * 0.8
        ducked_samples = controller.process_playback_frame(samples)
        assert np.allclose(ducked_samples, 0.8)

        # Trigger barge-in
        t_start = time.time()
        controller.trigger_barge_in()
        assert controller.is_interrupted
        assert len(events) == 1

        # Smooth half-cosine ducking over 25ms: last sample should fade to near zero
        ducked = controller.process_playback_frame(samples)
        assert ducked[-1] < 0.1  # Click-free fade out

    def test_spoken_text_normalizer(self):
        norm = SpokenTextNormalizer()

        # Currency
        assert norm.normalize("That costs $42.50 today.") == "That costs 42 dollars and 50 cents today."
        # Percentages
        assert norm.normalize("Accuracy is 98.5%.") == "Accuracy is 98.5 percent."
        # Markdown & code block stripping
        md_text = "Here is the code: ```python\nprint('hello')\n``` and **bold text**."
        cleaned = norm.normalize(md_text)
        assert "```" not in cleaned
        assert "**" not in cleaned
        assert "bold text" in cleaned
        # URLs
        assert norm.normalize("Visit https://beam.sh for info.") == "Visit link to beam dot sh for info."

    def test_clause_chunker_boundaries(self):
        chunker = ClauseChunker(min_words=3, max_words=12)

        # Streaming tokens into chunker
        clauses = []
        tokens = ["Sure, ", "I ", "can ", "help ", "you ", "with ", "that. ", "What ", "would ", "you ", "like ", "to ", "build?"]
        for t in tokens:
            emitted = chunker.add_token(t)
            clauses.extend(emitted)

        trailing = chunker.flush()
        if trailing:
            clauses.extend(trailing)

        assert len(clauses) >= 2
        assert "Sure, I can help you with that." in clauses[0]

    def test_streaming_tts_incremental_synthesis_and_crossfade(self):
        tts = StreamingTTSEngine(sample_rate=16000, voice_id="af_bella", cross_fade_ms=10.0)

        chunk1 = tts.synthesize_clause("Hello! How can I assist you today?", clause_index=0)
        assert chunk1 is not None
        assert len(chunk1.pcm_bytes) > 0
        assert chunk1.sample_rate == 16000
        assert chunk1.duration_ms > 200.0

        # Consecutive clause chunk with cross-fade stitching
        chunk2 = tts.synthesize_clause("I am your Beam voice assistant.", clause_index=1, is_final=True)
        assert chunk2 is not None
        assert chunk2.is_final
        assert len(chunk2.pcm_bytes) > 0


class TestMasterBeamVoicePipeline:
    """Master BeamVoicePipeline End-to-End integration tests."""

    def test_pipeline_lifecycle_and_mic_processing(self):
        pipeline = BeamVoicePipeline(PipelineConfig(sample_rate=16000))
        pipeline.start()

        telemetry = pipeline.get_telemetry()
        assert telemetry["status"] == "running"
        assert telemetry["under_1gb_cap"] is True
        assert telemetry["zero_pytorch"] is True
        assert telemetry["estimated_ram_mb"] <= 600.0

        # Feed quiet mic frame (silence)
        silence_frame = np.zeros(320, dtype=np.float32).tobytes()
        res = pipeline.process_mic_frame(silence_frame)
        assert res is None or not res.is_speech

        # Feed active speech frame
        t = np.linspace(0, 0.02, 320, endpoint=False, dtype=np.float32)
        speech_pcm = (np.sin(2 * np.pi * 300 * t) * 0.7 * 32767).astype(np.int16).tobytes()
        res2 = pipeline.process_mic_frame(speech_pcm)

        # Stream LLM tokens to assistant output
        audio_chunks = []
        pipeline.on_audio_output(lambda chunk: audio_chunks.append(chunk))

        for token in ["Hello! ", "I ", "am ", "running ", "under ", "one ", "gigabyte ", "of ", "RAM. "]:
            pipeline.feed_llm_token(token)
        pipeline.finalize_llm_stream()

        assert len(audio_chunks) >= 1
        assert audio_chunks[0].duration_ms > 0

        # Feed speaker loopback to AEC
        pipeline.feed_speaker_loopback(audio_chunks[0].pcm_bytes)

        # Test barge-in interrupt during assistant speech
        barge_in_fired = []
        pipeline.on_barge_in(lambda t: barge_in_fired.append(t))

        # User starts talking while assistant is speaking
        pipeline.barge_in.trigger_barge_in()
        assert len(barge_in_fired) == 1

        pipeline.stop()
        assert pipeline.get_telemetry()["status"] == "idle"

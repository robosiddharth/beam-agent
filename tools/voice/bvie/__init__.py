"""Beam Voice Intelligence Engine (BVIE).

An industry-grade, low-RAM, frame-based full-duplex conversational voice system
operating under an 850 MB RAM budget with sub-400 ms turn-taking latency.
"""

from __future__ import annotations

from tools.voice.bvie.pipeline import BeamVoicePipeline, PipelineConfig
from tools.voice.bvie.frontend.ring_buffer import AudioRingBuffer, DualReferenceSync
from tools.voice.bvie.frontend.acoustic_filter import AcousticFrontEnd
from tools.voice.bvie.arbiter.vad_engine import SileroVADEngine, PreRollBuffer, VADFrameResult
from tools.voice.bvie.arbiter.smart_turn import SmartTurnArbiter, TurnDecision
from tools.voice.bvie.stt.streaming_stt import StreamingSTTEngine, STTResult
from tools.voice.bvie.orchestrator.barge_in_controller import BargeInController, SoftVolumeDucker
from tools.voice.bvie.orchestrator.context_ledger import SpokenWordContextLedger
from tools.voice.bvie.orchestrator.live_orchestrator import LiveVoiceOrchestrator
from tools.voice.bvie.tts.normalizer import SpokenTextNormalizer
from tools.voice.bvie.tts.clause_chunker import ClauseChunker
from tools.voice.bvie.tts.streaming_tts import StreamingTTSEngine, TTSAudioChunk

__version__ = "1.0.0"

__all__ = [
    "BeamVoicePipeline",
    "PipelineConfig",
    "AudioRingBuffer",
    "DualReferenceSync",
    "AcousticFrontEnd",
    "SileroVADEngine",
    "PreRollBuffer",
    "VADFrameResult",
    "SmartTurnArbiter",
    "TurnDecision",
    "StreamingSTTEngine",
    "STTResult",
    "BargeInController",
    "SoftVolumeDucker",
    "SpokenWordContextLedger",
    "LiveVoiceOrchestrator",
    "SpokenTextNormalizer",
    "ClauseChunker",
    "StreamingTTSEngine",
    "TTSAudioChunk",
]

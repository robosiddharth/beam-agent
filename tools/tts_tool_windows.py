"""Native Windows SAPI TTS — the zero-download, zero-network emergency engine.

``windows-sapi`` speaks through the SAPI COM object (``SAPI.SpVoice``) using whatever voices
the Windows install already carries (``Microsoft David Desktop``, ``Microsoft Zira Desktop``,
...). It needs no pip package, no model download and no API key, which makes it the last rung
of the free speech ladder: Edge (online, free) → NeuTTS (local weights) → Windows SAPI (built in).

PowerShell is the driver because it is present on every Windows install and adding a Python
COM dependency would defeat the "zero-dependency" point. The speech text travels in a UTF-8
sidecar file, never interpolated into the script, so arbitrary text cannot change the program.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Optional

from beam_cli._subprocess_compat import windows_hide_flags
from tools.tts_tool_delivery import _finalize_wav_output, _section, _wav_sidecar_path

logger = logging.getLogger("tools.tts_tool")

DEFAULT_SAPI_VOICE = ""  # "" = the system default voice
VOICE_PROBE_TIMEOUT_SECONDS = 15
SPEAK_TIMEOUT_SECONDS = 300
# SAPI's own rate scale is -10..10 (1.0x speech maps to 0).
SAPI_RATE_MIN, SAPI_RATE_MAX = -10, 10

_voice_cache: Optional[list[str]] = None
_voice_cache_lock = threading.Lock()

_VOICE_PROBE_SCRIPT = """\
$ErrorActionPreference = 'Stop'
$voice = New-Object -ComObject SAPI.SpVoice
foreach ($token in $voice.GetVoices()) { $token.GetDescription() }
"""

# SAFT22kHz16BitMono = 22: speech-grade PCM at half the bytes of 44.1 kHz.
_SYNTH_SCRIPT = """\
param(
  [Parameter(Mandatory=$true)][string]$TextPath,
  [Parameter(Mandatory=$true)][string]$OutPath,
  [string]$VoiceName = '',
  [int]$Rate = 0
)
$ErrorActionPreference = 'Stop'
$text = [System.IO.File]::ReadAllText($TextPath, [System.Text.Encoding]::UTF8)
$voice = New-Object -ComObject SAPI.SpVoice
if ($VoiceName) {
  foreach ($token in $voice.GetVoices()) {
    if ($token.GetDescription() -eq $VoiceName) { $voice.Voice = $token; break }
  }
}
$voice.Rate = [Math]::Max(-10, [Math]::Min(10, $Rate))
$stream = New-Object -ComObject SAPI.SpFileStream
$format = New-Object -ComObject SAPI.SpAudioFormat
$format.Type = 22
$stream.Format = $format
$stream.Open($OutPath, 3, $false)
try {
  $voice.AudioOutputStream = $stream
  [void]$voice.Speak($text, 0)
} finally {
  $stream.Close()
}
"""


def _powershell_command() -> tuple[str, ...]:
    """The host's PowerShell executable, through the platform resolver (with resilient fallback)."""
    try:
        from beam_platform.resolver.core import locate_command

        for name in ("powershell", "pwsh"):
            command = locate_command(name).command
            if command:
                return command
    except Exception:
        pass
    import shutil
    for name in ("powershell.exe", "powershell", "pwsh.exe", "pwsh"):
        p = shutil.which(name)
        if p:
            return (p,)
    import sys
    if sys.platform == "win32":
        default_ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
        if os.path.isfile(default_ps):
            return (default_ps,)
    return ()


def sapi_available() -> bool:
    """Windows host with a PowerShell we can drive; no model, package or network needed."""
    try:
        from beam_platform.host.facts import os_family
        is_win = os_family() == "win32"
    except Exception:
        import sys
        is_win = sys.platform == "win32"

    return is_win and bool(_powershell_command())


def _read_voice_output(completed: subprocess.CompletedProcess) -> list[str]:
    """Parse one voice description per line, tolerating a BOM and CRLF."""
    text = (completed.stdout or b"").decode("utf-8-sig", errors="replace")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _probe_voices() -> list[str]:
    command = _powershell_command()
    if not command:
        return []
    try:
        completed = subprocess.run(
            [*command, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", _VOICE_PROBE_SCRIPT],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=VOICE_PROBE_TIMEOUT_SECONDS, check=False,
            creationflags=windows_hide_flags())
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("SAPI voice probe failed: %s", exc)
        return []
    if completed.returncode != 0:
        logger.debug("SAPI voice probe exited %s", completed.returncode)
        return []
    return _read_voice_output(completed)


def list_sapi_voices(*, refresh: bool = False) -> list[str]:
    """Installed SAPI voice descriptions, cached for the process (``refresh`` re-probes)."""
    global _voice_cache

    with _voice_cache_lock:
        if _voice_cache is None or refresh:
            _voice_cache = _probe_voices() if sapi_available() else []
        return list(_voice_cache)


def sapi_voice_catalog(*, refresh: bool = False) -> list[str]:
    """Alias kept for callers that present SAPI voices next to the cloud voice catalogs."""
    return list_sapi_voices(refresh=refresh)


def _preferred_voice(voices: list[str]) -> str:
    """First installed voice that is a sensible default (Zira, then David, then whatever exists)."""
    for needle in ("zira", "david"):
        match = next((voice for voice in voices if needle in voice.lower()), None)
        if match:
            return match
    return voices[0] if voices else DEFAULT_SAPI_VOICE


def resolve_sapi_voice(name: Any) -> str:
    """Requested voice (exact or substring), else the system default; "" when none is installed."""
    voices = list_sapi_voices()
    if not voices:
        return ""
    raw = str(name or "").strip()
    if not raw:
        return _preferred_voice(voices)
    lowered = raw.lower()
    exact = next((voice for voice in voices if voice.lower() == lowered), None)
    if exact:
        return exact
    partial = next((voice for voice in voices if lowered in voice.lower()), None)
    return partial or _preferred_voice(voices)


def _sapi_rate(speed: Any) -> int:
    """Map a speech multiplier (1.0 = normal) onto SAPI's -10..10 rate scale."""
    try:
        multiplier = float(speed)
    except (TypeError, ValueError):
        multiplier = 1.0
    return max(SAPI_RATE_MIN, min(SAPI_RATE_MAX, round((multiplier - 1.0) * 10)))


def _write_script(workdir: Path) -> Path:
    script_path = workdir / "speak.ps1"
    script_path.write_text(_SYNTH_SCRIPT, encoding="utf-8")
    return script_path


def synthesize_sapi(text: str, output_path: str, tts_config: dict[str, Any]) -> str:
    """Speak *text* into *output_path* with SAPI (WAV-native; ffmpeg-encoded when needed)."""
    if not sapi_available():
        raise RuntimeError("Windows SAPI is unavailable (Windows + PowerShell are required)")
    command = _powershell_command()
    if not command:
        raise RuntimeError("PowerShell was not found; Windows SAPI cannot run")
    section = _section(tts_config, "windows-sapi")
    voice = resolve_sapi_voice(section.get("voice", DEFAULT_SAPI_VOICE))
    rate = _sapi_rate(section.get("speed", tts_config.get("speed", 1.0)))
    wav_path = _wav_sidecar_path(output_path)
    Path(wav_path).parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="beam-sapi-") as workdir_name:
        workdir = Path(workdir_name)
        text_path = workdir / "speech.txt"
        text_path.write_text(text, encoding="utf-8")
        script_path = _write_script(workdir)
        completed = subprocess.run(
            [*command, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script_path),
             "-TextPath", str(text_path), "-OutPath", wav_path,
             "-VoiceName", voice, "-Rate", str(rate)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=SPEAK_TIMEOUT_SECONDS, check=False,
            creationflags=windows_hide_flags())
        if completed.returncode != 0:
            detail = (completed.stderr or b"").decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Windows SAPI synthesis failed: {detail[:300] or completed.returncode}")

    if not os.path.isfile(wav_path) or os.path.getsize(wav_path) == 0:
        raise RuntimeError("Windows SAPI produced no audio")
    return _finalize_wav_output(wav_path, output_path)


# The built-in dispatch table resolves generator names as ``tools.tts_tool`` globals.
_generate_windows_sapi_tts = synthesize_sapi

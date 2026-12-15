"""Neural Character Voice TTS engine with local disk cache.

Voices:
  - "female": en-US-JennyNeural (natural bright female)
  - "male":   en-US-GuyNeural (warm classic male)
  - "rajesh": en-IN-PrabhatNeural (Rajesh — Indian-English male)
  - "wizard": en-GB-RyanNeural (deep fairy-tale wizard / storyteller)
  - "fairy":  en-GB-SoniaNeural (high sparkly fairy-tale pixie)
  - "bunny":  en-US-ChristopherNeural (fast cheeky cartoon bunny)
  - "duck":   en-US-AndrewNeural (hyper quacky cartoon duck)
  - "goblin": en-US-EricNeural (mischievous silly cartoon goblin)

Caches synthesized MP3 files under custom_ai/tts_cache/ so repeated rover phrases
play instantaneously and continue working offline.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Optional, Tuple

logger = logging.getLogger("rover.tts")

# voice_id -> (edge-tts neural voice, pitch shift, speaking rate)
VOICE_MAP: Dict[str, Tuple[str, str, str]] = {
    "default": ("en-US-AriaNeural", "+0Hz", "+4%"),
    "female": ("en-US-JennyNeural", "+0Hz", "+0%"),
    "male": ("en-US-GuyNeural", "+0Hz", "+0%"),
    "rajesh": ("en-IN-PrabhatNeural", "+0Hz", "+0%"),
    "wizard": ("en-GB-RyanNeural", "-22Hz", "-12%"),
    "fairy": ("en-GB-SoniaNeural", "+32Hz", "+10%"),
    "bunny": ("en-US-ChristopherNeural", "+38Hz", "+18%"),
    "duck": ("en-US-AndrewNeural", "+50Hz", "+28%"),
    "goblin": ("en-US-EricNeural", "+26Hz", "+22%"),
}

# Offline espeak-ng / espeak fallback parameters: (voice, pitch 0..99, speed wpm)
ESPEAK_MAP: Dict[str, Tuple[str, int, int]] = {
    "default": ("en-us", 50, 165),
    "female": ("en-us+f3", 68, 165),
    "male": ("en-us+m3", 38, 160),
    "rajesh": ("en-in", 48, 170),
    "wizard": ("en-gb+m2", 22, 135),
    "fairy": ("en-gb+f4", 88, 180),
    "bunny": ("en-us+m4", 82, 200),
    "duck": ("en-us+croak", 92, 215),
    "goblin": ("en-us+whisper", 76, 195),
}


class RoverTTSEngine:
    """Synthesizes and caches character speech clips for AI-Rover Studio."""

    def __init__(self, project_root: Path, data_root: Optional[Path] = None) -> None:
        base = Path(data_root) if data_root is not None else Path(project_root)
        self.cache_dir = base / "custom_ai" / "tts_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")

    def _synthesize_espeak_wav(self, text: str, voice_id: str) -> Optional[bytes]:
        """Offline Linux fallback via espeak-ng/espeak when internet is unavailable."""
        if not self._espeak_bin:
            return None
        v_name, pitch, speed = ESPEAK_MAP.get(voice_id, ESPEAK_MAP["default"])
        try:
            proc = subprocess.run(
                [self._espeak_bin, "-v", v_name, "-p", str(pitch), "-s", str(speed), "--stdout", text],
                capture_output=True,
                timeout=6.0,
                check=False,
            )
            if proc.returncode == 0 and len(proc.stdout) > 200:
                return proc.stdout
        except Exception as exc:
            logger.debug("Offline espeak fallback failed (%s): %s", voice_id, exc)
        return None

    def synthesize_audio(self, text: str, voice_id: str) -> Optional[Tuple[bytes, str]]:
        """Return (audio_bytes, mime_type) for (text, voice_id), with disk cache + offline fallback."""
        clean_text = (text or "").strip()[:240]
        v_key = (voice_id or "default").strip().lower()
        spec = VOICE_MAP.get(v_key) or VOICE_MAP["default"]
        if not clean_text:
            return None

        neural_voice, pitch, rate = spec
        digest = hashlib.sha1(f"{neural_voice}|{pitch}|{rate}|{clean_text}".encode("utf-8")).hexdigest()[:16]
        cache_file = self.cache_dir / f"{v_key}_{digest}.mp3"
        if cache_file.exists() and cache_file.stat().st_size > 200:
            return cache_file.read_bytes(), "audio/mpeg"

        try:
            import edge_tts  # type: ignore

            async def _generate() -> bytes:
                communicate = edge_tts.Communicate(clean_text, neural_voice, pitch=pitch, rate=rate)
                chunks = bytearray()
                async for chunk in communicate.stream():
                    if chunk.get("type") == "audio":
                        chunks.extend(chunk["data"])
                return bytes(chunks)

            mp3_bytes = asyncio.run(_generate())
            if len(mp3_bytes) > 200:
                cache_file.write_bytes(mp3_bytes)
                return mp3_bytes, "audio/mpeg"
        except Exception as exc:
            logger.warning("Neural TTS failed (%s), trying offline espeak fallback: %s", v_key, exc)

        wav_bytes = self._synthesize_espeak_wav(clean_text, v_key)
        if wav_bytes:
            return wav_bytes, "audio/wav"
        return None

    def synthesize_mp3(self, text: str, voice_id: str) -> Optional[bytes]:
        """Backwards-compatible wrapper returning audio bytes."""
        res = self.synthesize_audio(text, voice_id)
        return res[0] if res else None

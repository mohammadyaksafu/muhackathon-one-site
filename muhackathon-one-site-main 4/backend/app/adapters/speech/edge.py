"""Free hosted text-to-speech: Microsoft Edge's neural voices through the
`edge-tts` package. No API key, no account, no model to download.

It serves every language in app/speech.py LANGUAGES, Bangla included (the
bn-BD voices Nabanita and Pradeep). The service returns MP3; this adapter
decodes it to 16-bit mono WAV with PyAV so the rest of the speech pipeline
(clip joining, caching, the /chat/speak endpoint) is unchanged.

Needs outbound HTTPS to speech.platform.bing.com. It is an unofficial, free
endpoint: if it is unreachable or refuses a request, the engine raises and the
caller falls back to the next engine or to the browser's own voices.

CHA_EDGE_VOICES adds or overrides voices, e.g. `bn=bn-BD-PradeepNeural,en=en-GB-SoniaNeural`.
"""
from __future__ import annotations

import asyncio
import io
import os
import wave
from typing import Any

VOICES = {
    "en": "en-US-AriaNeural", "bn": "bn-BD-NabanitaNeural", "hi": "hi-IN-SwaraNeural",
    "zh": "zh-CN-XiaoxiaoNeural", "ja": "ja-JP-NanamiNeural", "ko": "ko-KR-SunHiNeural",
    "ar": "ar-SA-ZariyahNeural", "th": "th-TH-PremwadeeNeural", "ta": "ta-IN-PallaviNeural",
    "te": "te-IN-ShrutiNeural", "kn": "kn-IN-SapnaNeural", "ml": "ml-IN-SobhanaNeural",
    "mr": "mr-IN-AarohiNeural", "ne": "ne-NP-HemkalaNeural", "ur": "ur-PK-UzmaNeural",
    "ru": "ru-RU-SvetlanaNeural", "es": "es-ES-ElviraNeural", "fr": "fr-FR-DeniseNeural",
    "de": "de-DE-KatjaNeural", "pt": "pt-BR-FranciscaNeural",
}


class SpeechEngineError(RuntimeError):
    """The speech service refused or could not process a request."""


def available() -> bool:
    import importlib.util
    return all(importlib.util.find_spec(m) is not None for m in ("edge_tts", "av"))


def mp3_to_wav(data: bytes, rate: int = 24000) -> bytes:
    """Decode MP3 (or any audio PyAV reads) to mono 16-bit PCM WAV."""
    import av
    try:
        container = av.open(io.BytesIO(data))
    except Exception as e:
        raise SpeechEngineError(f"the speech service returned audio that cannot be decoded: {e}") from None
    pcm = bytearray()
    with container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                pcm += bytes(out.planes[0])[: out.samples * 2]
        for out in resampler.resample(None) or []:
            pcm += bytes(out.planes[0])[: out.samples * 2]
    if not pcm:
        raise SpeechEngineError("the speech service returned no audio")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(pcm))
    return buf.getvalue()


class EdgeSpeech:
    name = "edge"
    max_chars = 1500
    # The neural voices read one language each: the speech service spells out
    # numbers and routes Latin identifiers to the English voice (app/speech.py).
    monolingual = True
    stt_languages: frozenset[str] = frozenset()        # text-to-speech only

    def __init__(self, *, timeout: float = 30.0):
        self.timeout = timeout
        self.voices = dict(VOICES)
        for pair in (os.environ.get("CHA_EDGE_VOICES") or "").split(","):
            code, _, voice = pair.partition("=")
            if code.strip() and voice.strip():
                self.voices[code.strip()] = voice.strip()

    def languages(self) -> frozenset[str]:
        return frozenset(self.voices)

    def transcribe(self, audio: bytes, filename: str, language: str | None) -> dict[str, Any]:
        raise SpeechEngineError("the edge engine only speaks; it does not transcribe")

    def synthesize(self, text: str, language: str, voice: str | None = None,
                   speed: float = 1.0) -> dict[str, Any]:
        name = voice if voice and "Neural" in voice else self.voices.get(language)
        if not name:
            raise SpeechEngineError(f"no voice for '{language}'")
        rate = f"{round((speed - 1.0) * 100):+d}%"
        try:
            mp3 = asyncio.run(asyncio.wait_for(self._stream(text, name, rate), self.timeout))
        except SpeechEngineError:
            raise
        except Exception as e:   # network, refused, timeout
            raise SpeechEngineError(f"{type(e).__name__}: {e}") from None
        return {"audio": mp3_to_wav(mp3), "content_type": "audio/wav"}

    @staticmethod
    async def _stream(text: str, voice: str, rate: str) -> bytes:
        import edge_tts
        out = bytearray()
        async for chunk in edge_tts.Communicate(text, voice, rate=rate).stream():
            if chunk["type"] == "audio":
                out += chunk["data"]
        if not out:
            raise SpeechEngineError("the speech service returned no audio")
        return bytes(out)

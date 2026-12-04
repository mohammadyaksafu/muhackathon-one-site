"""z-ai speech adapter: GLM speech-to-text and text-to-speech through the
z-ai-web-dev-sdk wire protocol.

The SDK is a Node package. This adapter makes the same two HTTP calls, so the
Python API needs no Node runtime. It reads the SDK's own config file
(`.z-ai-config`: `baseUrl`, `apiKey`) from the places the SDK looks, and the
key is never logged or returned.

The models serve English and Chinese only. They were not trained on other
languages: Bangla speech comes back as invented Hindi or Chinese, and Bangla
text is read as noise, so the adapter declares only the languages it serves and
the caller routes the rest elsewhere (app/speech.py).
"""
from __future__ import annotations

import base64
import json
import os
import socket
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_LANGUAGES = frozenset({"en", "zh"})
_DEFAULT_VOICE = "tongtong"          # Chinese
_ENGLISH_VOICE = "jam"               # the SDK's British-English voice


class SpeechEngineError(RuntimeError):
    """The speech service refused or could not process a request."""


class ZAISpeech:
    name = "zai"
    max_chars = 1000                  # longer input is rejected by the API

    def __init__(self, base_url: str, api_key: str, *, timeout: float = 60.0, voice: str | None = None):
        self.base_url = base_url.rstrip("/")
        self._key = api_key
        self.timeout = timeout
        self.voice = voice

    @classmethod
    def from_env(cls) -> "ZAISpeech | None":
        """From `.z-ai-config` (project, home, /etc, as the SDK resolves it) or
        ZAI_BASE_URL + ZAI_API_KEY. Returns None when neither is configured."""
        try:
            path = next((p for p in (Path(os.environ.get("ZAI_CONFIG") or ".z-ai-config"),
                                     Path.home() / ".z-ai-config", Path("/etc/.z-ai-config")) if p.is_file()))
            cfg = json.loads(path.read_text(encoding="utf-8"))
            base, key = cfg.get("baseUrl"), cfg.get("apiKey")
        except (OSError, ValueError, AttributeError, StopIteration):
            base, key = os.environ.get("ZAI_BASE_URL"), os.environ.get("ZAI_API_KEY")
        if not base or not key:
            base, key = os.environ.get("ZAI_BASE_URL"), os.environ.get("ZAI_API_KEY")
        if not base or not key:
            return None
        return cls(base, key, timeout=float(os.environ.get("CHA_SPEECH_TIMEOUT", "60")),
                   voice=os.environ.get("CHA_ZAI_VOICE") or None)

    def languages(self) -> frozenset[str]:
        return _LANGUAGES

    def transcribe(self, audio: bytes, filename: str, language: str | None) -> dict[str, Any]:
        # WAV and WebM are the formats the service decodes (what browsers record).
        data = self._post("/audio/asr", {"file_base64": base64.b64encode(audio).decode("ascii")})
        return {"text": str(data.get("text") or ""), "language": language}

    def synthesize(self, text: str, language: str, voice: str | None = None,
                   speed: float = 1.0) -> dict[str, Any]:
        body = {"input": text, "voice": voice or self.voice or (_ENGLISH_VOICE if language == "en" else _DEFAULT_VOICE),
                "speed": speed, "response_format": "wav", "stream": False}
        audio = self._post("/audio/tts", body)
        if len(audio) < 44:
            raise SpeechEngineError("the speech service returned no audio")
        return {"audio": audio, "content_type": "audio/wav"}

    def _post(self, path: str, body: dict[str, Any]) -> Any:
        req = Request(f"{self.base_url}{path}", data=json.dumps(body).encode("utf-8"), method="POST",
                      headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}",
                               "X-Z-AI-From": "Z"})
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace").replace(self._key, "***")
            raise SpeechEngineError(f"HTTP {e.code}: {detail}") from None
        except (URLError, socket.timeout, OSError) as e:
            raise SpeechEngineError(f"{type(e).__name__}: {getattr(e, 'reason', e)}") from None
        if path.endswith("/asr"):
            return json.loads(raw.decode("utf-8"))
        return raw

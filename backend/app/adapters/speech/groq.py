"""Hosted speech-to-text: Whisper large-v3-turbo on Groq's free tier.

The model runs on Groq, so nothing is downloaded. It needs one free API key
(GROQ_API_KEY, from https://console.groq.com/keys). Without the key the engine
is simply not loaded and voice messages use the browser's own speech
recognition (Chrome, Edge, Safari), exactly as before.

Whisper detects the language itself, so a Bangla voice message works while the
language menu is on "auto". The key is never logged or returned.
"""
from __future__ import annotations

import json
import mimetypes
import os
import socket
import uuid
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

URL = "https://api.groq.com/openai/v1/audio/transcriptions"


class SpeechEngineError(RuntimeError):
    def __init__(self, message: str, bad_input: bool = False):
        super().__init__(message)
        self.bad_input = bad_input


class GroqSpeech:
    name = "groq"
    stt_languages = frozenset({"*"})          # detects the language itself

    def __init__(self, api_key: str, *, model: str | None = None, timeout: float = 30.0):
        self._key = api_key
        self.model = model or "whisper-large-v3-turbo"
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "GroqSpeech | None":
        key = (os.environ.get("GROQ_API_KEY") or "").strip()
        if not key or key.startswith("PASTE_"):
            return None
        return cls(key, model=os.environ.get("CHA_GROQ_MODEL") or None,
                   timeout=float(os.environ.get("CHA_SPEECH_TIMEOUT", "30")))

    def languages(self) -> frozenset[str]:
        return frozenset()                    # no text-to-speech

    def synthesize(self, text: str, language: str, voice: str | None = None, speed: float = 1.0) -> dict[str, Any]:
        raise SpeechEngineError("the groq engine only transcribes")

    def transcribe(self, audio: bytes, filename: str, language: str | None) -> dict[str, Any]:
        boundary = uuid.uuid4().hex
        fields = {"model": self.model, "response_format": "json", "temperature": "0"}
        if language:
            fields["language"] = language
        body = b"".join(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                        for k, v in fields.items())
        name = (filename or "voice.webm").replace('"', "")
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                 f"Content-Type: {ctype}\r\n\r\n").encode() + audio + f"\r\n--{boundary}--\r\n".encode()
        req = Request(URL, data=body, method="POST",
                      headers={"Authorization": f"Bearer {self._key}",
                               "Content-Type": f"multipart/form-data; boundary={boundary}",
                               "User-Agent": "cha-bagan-ops/1.0"})
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            detail = e.read()[:300].decode("utf-8", "replace").replace(self._key, "***")
            raise SpeechEngineError(f"HTTP {e.code}: {detail}", bad_input=e.code == 400) from None
        except (URLError, socket.timeout, OSError) as e:
            raise SpeechEngineError(f"{type(e).__name__}: {getattr(e, 'reason', e)}") from None
        return {"text": str(data.get("text") or ""), "language": language}

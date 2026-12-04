"""Speech adapters behind one port for the chatbot's voice mode.

Nothing here runs a model on the API's own machine. Selection comes from the
CHA_SPEECH_ENGINE environment variable, a comma-separated list of engines in
order of preference:

  auto          every engine that is configured: edge (free text-to-speech, no key),
                groq (speech-to-text, when GROQ_API_KEY is set), zai (when its
                config is present). This is the default.
  edge          free Microsoft Edge neural voices, 20 languages incl. Bangla; no key
  groq          Whisper large-v3 turbo on Groq's free tier; needs GROQ_API_KEY
  zai           z-ai speech (English and Chinese); needs its config
  none          no server engine: the console uses the browser's own speech

An engine that is listed but not installed or configured is skipped, so a
deployment keeps working with whatever it has; a voice message with no server
engine is transcribed by the browser. Engines only receive languages they
declare support for (app/speech.py).
"""
from __future__ import annotations

import os

from app.core.ports import SpeechPort

NAMES = ("edge", "groq", "zai")


def get_speech_engines() -> list[SpeechPort]:
    choice = (os.environ.get("CHA_SPEECH_ENGINE") or "auto").strip().lower().replace(" ", "")
    wanted = list(NAMES) if choice in ("auto", "") else [n for n in choice.split(",") if n]
    unknown = [n for n in wanted if n not in (*NAMES, "none", "browser", "off")]
    if unknown:
        raise ValueError(f"CHA_SPEECH_ENGINE '{choice}' has unknown engine(s) {unknown}; use {list(NAMES)} or none")
    engines: list[SpeechPort] = []
    for name in wanted:
        if name == "edge":
            from .edge import EdgeSpeech, available
            if available():
                engines.append(EdgeSpeech(timeout=float(os.environ.get("CHA_SPEECH_TIMEOUT", "30"))))
        elif name == "groq":
            from .groq import GroqSpeech
            engine = GroqSpeech.from_env()
            if engine is not None:
                engines.append(engine)
        elif name == "zai":
            from .zai import ZAISpeech
            engine = ZAISpeech.from_env()
            if engine is not None:
                engines.append(engine)
    return engines

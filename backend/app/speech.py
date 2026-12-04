"""Voice for "Ask CHA-BAGAN": voice messages in, spoken replies out.

The chat panel records a question and uploads it to POST /chat/transcribe; the
transcript is sent as an ordinary chat message. Every assistant reply has a play
button that fetches POST /chat/speak and plays the returned WAV.

Speech engines sit behind the Speech port (app/core/ports.py) and are chosen per
language, not once per deployment:

  * an engine only receives a language it declares support for. The z-ai engine
    (app/adapters/speech/zai.py) serves English and Chinese; the edge engine
    (edge.py: free Edge neural voices, no key) reads 20 languages incl. Bangla; groq.py
    (Whisper on Groq's free tier, needs GROQ_API_KEY) transcribes any language.
  * when no engine serves the language, or every engine fails, the API answers
    with a 409/503 and the console speaks the text with the browser's own voices.
  * a failing engine is skipped and the next one is tried.

A reply is also prepared for the voice that reads it (speech_plan). The neural
voices read one script: Latin letters and digits that are not part of it are
skipped, which would drop every identifier and number from an SRE answer. So
numbers are spelled out as words in the reply's language, identifiers in Latin
letters are read by an English voice, and comparison signs become words.

Speech is read-only like the chat itself: audio is transcribed and dropped, never
stored, and the transcript is untrusted operator text exactly like a typed
message (the chatbot wraps it as data).
"""
from __future__ import annotations

import array
import io
import re
import sys
import threading
import wave
from collections import OrderedDict
from typing import Any

from app.core.ports import SpeechPort

MAX_AUDIO_BYTES = 10 * 1024 * 1024   # a 30 s voice message from the browser is well under 1 MB
MAX_SECONDS = 30                     # voice-message limit shown in the console
MAX_TEXT = 4000                      # a chat answer is about 1,000 characters
_CACHE_ENTRIES = 64                  # synthesised replies kept in memory per API instance
_CLIP_ENTRIES = 512                  # ... and the short pieces (a number, an identifier) they are made of

# code -> label in its own script (the language menu), its English name (prompts)
# and the BCP-47 tag a browser voice needs
LANGUAGES: dict[str, dict[str, str]] = {
    "en": {"label": "English", "name": "English", "tag": "en-US"},
    "bn": {"label": "বাংলা", "name": "Bengali (Bangla)", "tag": "bn-BD"},
    "hi": {"label": "हिन्दी", "name": "Hindi", "tag": "hi-IN"},
    "zh": {"label": "中文", "name": "Chinese", "tag": "zh-CN"},
    "ja": {"label": "日本語", "name": "Japanese", "tag": "ja-JP"},
    "ko": {"label": "한국어", "name": "Korean", "tag": "ko-KR"},
    "ar": {"label": "العربية", "name": "Arabic", "tag": "ar-SA"},
    "th": {"label": "ไทย", "name": "Thai", "tag": "th-TH"},
    "ta": {"label": "தமிழ்", "name": "Tamil", "tag": "ta-IN"},
    "te": {"label": "తెలుగు", "name": "Telugu", "tag": "te-IN"},
    "kn": {"label": "ಕನ್ನಡ", "name": "Kannada", "tag": "kn-IN"},
    "ml": {"label": "മലയാളം", "name": "Malayalam", "tag": "ml-IN"},
    "mr": {"label": "मराठी", "name": "Marathi", "tag": "mr-IN"},
    "ne": {"label": "नेपाली", "name": "Nepali", "tag": "ne-NP"},
    "ur": {"label": "اردو", "name": "Urdu", "tag": "ur-PK"},
    "ru": {"label": "Русский", "name": "Russian", "tag": "ru-RU"},
    "es": {"label": "Español", "name": "Spanish", "tag": "es-ES"},
    "fr": {"label": "Français", "name": "French", "tag": "fr-FR"},
    "de": {"label": "Deutsch", "name": "German", "tag": "de-DE"},
    "pt": {"label": "Português", "name": "Portuguese", "tag": "pt-BR"},
}

# Script -> the language written with it when the operator left the menu on "auto".
# Scripts shared by several languages (Devanagari, Arabic, Latin) resolve to the
# most common one; the menu is the way to pick another.
# Japanese must be tested before Chinese because it also uses Han characters.
_SCRIPTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ja", re.compile(r"[\u3040-\u30FF]")),
    ("ko", re.compile(r"[\uAC00-\uD7AF\u1100-\u11FF]")),
    ("bn", re.compile(r"[\u0980-\u09FF]")),
    ("hi", re.compile(r"[\u0900-\u097F]")),
    ("kn", re.compile(r"[\u0C80-\u0CFF]")),
    ("te", re.compile(r"[\u0C00-\u0C7F]")),
    ("ta", re.compile(r"[\u0B80-\u0BFF]")),
    ("ml", re.compile(r"[\u0D00-\u0D7F]")),
    ("th", re.compile(r"[\u0E00-\u0E7F]")),
    ("zh", re.compile(r"[\u4E00-\u9FFF\u3400-\u4DBF]")),
    ("ar", re.compile(r"[\u0600-\u06FF]")),
    ("ru", re.compile(r"[\u0400-\u04FF]")),
    ("en", re.compile(r"[A-Za-z]")),
)
_SENTENCE_END = re.compile(r"(?<=[.!?。।؟])\s+")


class SpeechError(Exception):
    """Raised as the API's standard error shape (code, status, message, detail)."""

    def __init__(self, code: str, status: int, message: str, detail: str = ""):
        super().__init__(message)
        self.code, self.status, self.message, self.detail = code, status, message, detail


def detect_language(text: str) -> str:
    """The language of a reply, from the script most of its letters are written in.
    An English reply contains no other script, but a reply in Bangla or Hindi
    usually carries Latin identifiers (ledger-service, INC-A, a commit), so
    another script wins over English once it is a visible part of the text."""
    counts = {code: len(rx.findall(text)) for code, rx in _SCRIPTS}
    best = max(counts, key=counts.get)
    if best == "en":
        other = max((code for code in counts if code != "en"), key=counts.get)
        if counts[other] >= max(4, counts["en"] // 3):
            best = other
    return best if counts[best] else "en"


# Languages that share a script. The letters of a reply cannot tell Spanish from
# English, or Hindi from Marathi, so the language chosen in the console decides.
_SCRIPT_FAMILY: dict[str, str] = {code: family for family, codes in
                                 (("latin", ("en", "es", "fr", "de", "pt")), ("devanagari", ("hi", "mr", "ne")),
                                  ("arabic", ("ar", "ur"))) for code in codes}
_SCRIPT_FAMILY.update({code: code for code in LANGUAGES if code not in _SCRIPT_FAMILY})


def same_script(a: str, b: str) -> bool:
    """Whether two languages are written with the same letters."""
    return _SCRIPT_FAMILY.get(a, a) == _SCRIPT_FAMILY.get(b, b)


def speakable(text: str) -> str:
    """The chat's minimal markdown (headings, **bold**, `code`, bullets, links) as plain text."""
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"^(\s*)[-*•]\s+", r"\1", text, flags=re.M).strip()


def chunks(text: str, limit: int) -> list[str]:
    """Split on sentence ends and pack sentences up to `limit` characters; a
    sentence longer than the limit is cut at the nearest comma or space."""
    out: list[str] = []
    for para in text.splitlines():
        for sentence in _SENTENCE_END.split(para.strip()):
            sentence = sentence.strip()
            while len(sentence) > limit:
                cut = max(sentence.rfind(",", 0, limit), sentence.rfind(" ", 0, limit))
                cut = cut if cut > limit // 2 else limit
                out.append(sentence[:cut].rstrip(" ,"))
                sentence = sentence[cut:].lstrip(" ,")
            if sentence:
                if out and len(out[-1]) + 1 + len(sentence) <= limit:
                    out[-1] = f"{out[-1]} {sentence}"
                else:
                    out.append(sentence)
    return out


# ---- what a voice can read ----
# Languages written in Latin letters: for them the Latin words are not a second language.
LATIN_LANGUAGES = frozenset({"en", "es", "fr", "de", "pt"})

_FOREIGN = re.compile(
    # 142, 2.50, 1,000 (in any script's digits), with the signs that attach to a number: 142x, 2.50%
    r"(?<![\dA-Za-z])(?P<number>[+\-\u2212]?\d+(?:[.,]\d+)*(?:[xX\u00d7%]|\s%)?)"
    r"|(?P<symbol>->|\u2192|>=|\u2265|<=|\u2264)"                           # comparisons between numbers
    r"|(?P<latin>[A-Za-z\u00C0-\u024F][A-Za-z0-9\u00C0-\u024F_./:@+#'\u2019\-]*)"  # an identifier
    # everything else, spaces included; it stops before a sign so that is read as a word
    r"|(?P<native>(?:(?![A-Za-z\d\u00C0-\u024F])(?!->|\u2192|>=|\u2265|<=|\u2264).)+)"
)
_SYMBOLS = {"->": "to", "\u2192": "to", ">=": "at_least", "\u2265": "at_least", "<=": "at_most", "\u2264": "at_most"}
_LETTERS = re.compile(r"[^\W_]")            # a letter or digit, in any script
_TRAILING = ".,:;!?"                        # sentence punctuation that an identifier must not end with

# Words a voice needs around a number. A language that is not listed, or that has
# no number speller, gets the English words (read by the English voice).
_NUMBER_WORDS: dict[str, dict[str, str]] = {
    "en": {"point": "point", "minus": "minus", "percent": "percent", "times": "times",
           "to": "to", "at_least": "at least", "at_most": "at most"},
    "bn": {"point": "দশমিক", "minus": "মাইনাস", "percent": "শতাংশ", "times": "গুণ",
           "to": "থেকে", "at_least": "অন্তত", "at_most": "সর্বোচ্চ"},
    "ja": {"point": "点", "minus": "マイナス", "percent": "パーセント", "times": "倍"},
    "ko": {"point": "점", "minus": "마이너스", "percent": "퍼센트", "times": "배"},
    "ar": {"point": "فاصلة", "minus": "سالب", "percent": "في المئة", "times": "أضعاف"},
    "th": {"point": "จุด", "minus": "ติดลบ", "percent": "เปอร์เซ็นต์", "times": "เท่า"},
    "te": {"point": "బిందువు", "minus": "మైనస్", "percent": "శాతం", "times": "రెట్లు"},
    "kn": {"point": "ಬಿಂದು", "minus": "ಮೈನಸ್", "percent": "ಶೇಕಡಾ", "times": "ಪಟ್ಟು"},
    "ru": {"point": "целых", "minus": "минус", "percent": "процентов", "times": "раз"},
    "es": {"point": "punto", "minus": "menos", "percent": "por ciento", "times": "veces"},
    "fr": {"point": "virgule", "minus": "moins", "percent": "pour cent", "times": "fois"},
    "de": {"point": "Komma", "minus": "Minus", "percent": "Prozent", "times": "mal"},
    "pt": {"point": "vírgula", "minus": "menos", "percent": "por cento", "times": "vezes"},
}
# languages num2words spells numbers in (the rest of LANGUAGES is not covered by it)
_NUM2WORDS = frozenset({"bn", "ja", "ko", "ar", "th", "te", "kn", "ru", "es", "fr", "de", "pt"})
_UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
          "fifteen sixteen seventeen eighteen nineteen").split()
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_SCALES = ((10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"))


def _cardinal_en(n: int) -> str:
    if n < 20:
        return _UNITS[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_UNITS[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{_UNITS[n // 100]} hundred" + (f" {_cardinal_en(n % 100)}" if n % 100 else "")
    for scale, word in _SCALES:
        if n >= scale:
            return f"{_cardinal_en(n // scale)} {word}" + (f" {_cardinal_en(n % scale)}" if n % scale else "")
    return " ".join(_UNITS[int(d)] for d in str(n))    # beyond trillions: one digit at a time


def _cardinal(n: int, language: str) -> str:
    if language == "en":
        return _cardinal_en(n)
    from num2words import num2words
    return num2words(n, lang=language)


def number_words(token: str, language: str) -> list[tuple[str, str]]:
    """A number as words a voice can read. `token` is digits with an optional sign,
    thousands separators, decimal part and a trailing x or % (e.g. "-1,425.50x").
    Returns [(language code, words)]; a language without number words gets English."""
    negative = token[0] in "+-\u2212"
    digits = token[1:] if negative else token
    suffix = {"x": "times", "\u00d7": "times", "%": "percent"}.get(digits.rstrip()[-1], "")
    # thousands groups go ("1,000,000" -> 1000000); a comma between other digits is a decimal mark
    digits = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", digits.rstrip("x\u00d7% "))
    groups = re.split(r"[.,]", digits)
    code = language if language == "en" or language in _NUM2WORDS else "en"
    try:
        words = _cardinal(int(groups[0] or "0"), code)
        if len(groups) > 1:
            point = _NUMBER_WORDS[code]["point"]
            words += f" {point} " + " ".join(_cardinal(int(d), code) for d in "".join(groups[1:]))
    except Exception:   # the speller is missing or cannot read this number: English words
        code = "en"
        words = _cardinal_en(int(groups[0] or "0"))
        if len(groups) > 1:
            words += f" {_NUMBER_WORDS['en']['point']} " + " ".join(_UNITS[int(d)] for d in "".join(groups[1:]))
    if negative:
        words = f"{_NUMBER_WORDS[code]['minus']} {words}"
    if suffix:
        words += f" {_NUMBER_WORDS[code][suffix]}"
    return [(code, words)]


def speech_plan(text: str, language: str) -> list[tuple[str, str]]:
    """[(language code, text)] for a voice that reads one script: numbers are
    spelled out, Latin identifiers go to English unless the language itself is
    written in Latin letters, and comparison signs become words."""
    latin = language if language in LATIN_LANGUAGES else "en"
    runs: list[list[Any]] = []

    def add(code: str, piece: str):
        if runs and runs[-1][0] == code:
            runs[-1][1] += piece
        else:
            runs.append([code, piece])

    for m in _FOREIGN.finditer(text):
        token, kind = m.group(), m.lastgroup
        if kind == "number":
            for code, words in number_words(token, language):
                add(code, words)
        elif kind == "symbol":
            key = _SYMBOLS[token]
            code = language if key in _NUMBER_WORDS.get(language, {}) else "en"
            add(code, _NUMBER_WORDS[code][key])
        elif kind == "latin":
            body = token.rstrip(_TRAILING)
            add(latin, readable(body))
            add(language, token[len(body):])
        else:
            add(language, token)
    # punctuation or a space between two English words is read by the English voice, not skipped by the other
    for i in range(1, len(runs) - 1):
        if runs[i][0] == language and not _LETTERS.search(runs[i][1]) \
                and runs[i - 1][0] == runs[i + 1][0] != language:
            runs[i][0] = runs[i - 1][0]
    merged: list[list[Any]] = []
    for code, piece in runs:
        if merged and merged[-1][0] == code:
            merged[-1][1] += piece
        elif _LETTERS.search(piece):   # a lone "।" or "," has nothing to read
            merged.append([code, piece.strip()])
    return [(code, piece) for code, piece in merged]


def _spell_digits(text: str) -> str:
    """Digits left inside an identifier, one at a time: c4f1e2a -> "c 4 f 1 e 2 a" as words."""
    return re.sub(r"\d", lambda m: f" {_UNITS[int(m.group())]} ", text)


_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_DOT_BETWEEN_WORDS = re.compile(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z0-9])")
_ABBREVIATION = re.compile(r"^(?:[A-Za-z]\.)+[A-Za-z]$")     # e.g, i.e: read as they are written


def readable(identifier: str) -> str:
    """An identifier as it is said aloud, for a voice that reads what is written
    too literally: trafficPolicy.connectionPool becomes "traffic Policy dot
    connection Pool", istio_requests_total "istio requests total" and an @ is
    read "at". Ordinary words are left alone."""
    if _ABBREVIATION.match(identifier):
        return identifier
    text = _CAMEL.sub(" ", identifier).replace("_", " ")
    if re.search(r"[A-Za-z]{2}", text):   # "e.g" has no word of two letters; "nginx.conf" has
        text = _DOT_BETWEEN_WORDS.sub(" dot ", text)
    return re.sub(r"\s+", " ", text).replace("@", " at ").strip()


# ---- audio ----
def _decode(wav: bytes) -> tuple[array.array, int]:
    with wave.open(io.BytesIO(wav)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("engine returned audio that is not 16-bit PCM")
        channels, rate, frames = w.getnchannels(), w.getframerate(), w.getnframes()
        samples = array.array("h")
        samples.frombytes(w.readframes(frames))
    if sys.byteorder == "big":
        samples.byteswap()
    if channels > 1:   # average to mono
        samples = array.array("h", (sum(samples[i:i + channels]) // channels
                                   for i in range(0, len(samples) - channels + 1, channels)))
    return samples, rate


def _trim(samples: array.array, rate: int, keep: float = 0.06) -> array.array:
    """Cut the silence before and after a clip back to `keep` seconds."""
    first = next((i for i, v in enumerate(samples) if abs(v) > 100), len(samples))   # louder than about -50 dBFS
    last = len(samples) - next((i for i, v in enumerate(reversed(samples)) if abs(v) > 100), 0)
    margin = int(rate * keep)
    return samples[max(0, first - margin):min(len(samples), last + margin)]


def _resample(samples: array.array, source: int, target: int) -> array.array:
    if source == target:
        return samples
    import numpy as np
    values = np.frombuffer(samples, dtype="<i2").astype(np.float64)
    positions = np.arange(0, len(values), source / target)
    resampled = np.interp(positions, np.arange(len(values)), values)
    out = array.array("h")
    out.frombytes(np.round(resampled).astype("<i2").tobytes())
    if sys.byteorder == "big":
        out.byteswap()
    return out


def join_wav(parts: list[bytes], gaps: list[float] | None = None, trim: bool = True) -> bytes:
    """Concatenate WAV clips into one mono 16-bit WAV, with gaps[i] seconds of
    silence after clip i (0.3 s by default). Clips are resampled to the highest
    rate among them. With `trim` on, the silence a synthesizer pads its output
    with is cut back to 60 ms, so a change of voice does not add a long pause."""
    gaps = [0.3] * (len(parts) - 1) if gaps is None else gaps
    if len(gaps) != len(parts) - 1:
        raise ValueError("one gap per clip boundary is needed")
    clips = [(_trim(s, r) if trim else s, r) for s, r in (_decode(p) for p in parts)]
    rate = max(r for _, r in clips)
    out = array.array("h")
    for i, (samples, source) in enumerate(clips):
        if i:
            out.frombytes(bytes(2 * int(rate * gaps[i - 1])))
        out.frombytes(_resample(samples, source, rate).tobytes())
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(out.tobytes())
    return buf.getvalue()


def _serves(engine: SpeechPort, language: str | None) -> bool:
    codes: frozenset[str] = getattr(engine, "stt_languages", engine.languages())
    if not codes:   # a voice-only engine (edge) has no speech recognition
        return False
    return language is None or language in codes or "*" in codes


class SpeechService:
    def __init__(self, engines: list[SpeechPort]):
        self.engines = engines
        self._cache: OrderedDict[tuple, bytes] = OrderedDict()
        self._clips: OrderedDict[tuple, bytes] = OrderedDict()
        self._lock = threading.Lock()

    def status(self) -> dict[str, Any]:
        """What the console needs to decide between the API and the browser's own speech."""
        languages = {}
        for code, info in LANGUAGES.items():
            languages[code] = {
                "label": info["label"], "tag": info["tag"],
                "tts": next((e.name for e in self.engines if code in e.languages()), None),
                "stt": next((e.name for e in self.engines if _serves(e, code)), None),
            }
        return {"engines": [{"name": e.name, "languages": sorted(e.languages())} for e in self.engines],
                "languages": languages, "max_seconds": MAX_SECONDS,
                "formats": ["audio/webm", "audio/mp4", "audio/ogg", "audio/wav"]}

    def transcribe(self, audio: bytes, filename: str, language: str | None) -> dict[str, Any]:
        if not audio:
            raise SpeechError("INVALID", 422, "audio is required")
        if len(audio) > MAX_AUDIO_BYTES:
            raise SpeechError("TOO_LARGE", 413, f"voice message is {len(audio) // (1024 * 1024)} MB",
                              f"limit is {MAX_AUDIO_BYTES // (1024 * 1024)} MB; keep voice messages under {MAX_SECONDS} s")
        hint = None if language in (None, "", "auto") else language
        if hint and hint not in LANGUAGES:
            raise SpeechError("INVALID", 422, f"unknown language '{language}'", "use a code from GET /chat/voice or auto")
        # an engine that detects the language itself goes first: a hint never reaches the others
        engines = sorted((e for e in self.engines if _serves(e, hint)),
                         key=lambda e: 0 if "*" in getattr(e, "stt_languages", e.languages()) else 1)
        errors = []
        undecodable: list[str] = []   # engines that could not make audio of the upload at all
        for engine in engines:
            try:
                out = engine.transcribe(audio, filename, hint)
            except Exception as e:  # the next engine, or the browser
                errors.append(f"{engine.name}: {e}")
                if getattr(e, "bad_input", False):
                    undecodable.append(engine.name)
                continue
            text = str(out.get("text") or "").strip()
            if text:
                return {"text": text[:1000], "language": out.get("language") or hint or detect_language(text),
                        "engine": engine.name}
            errors.append(f"{engine.name}: no speech recognised")
        if not engines:
            raise SpeechError("SPEECH_UNSUPPORTED", 409, f"no speech engine is configured for '{hint}'",
                              "speak with the browser's own speech recognition")
        if len(undecodable) == len(errors):   # every engine found no audio in the upload
            raise SpeechError("INVALID_AUDIO", 422, "the upload is not an audio recording", "; ".join(errors))
        raise SpeechError("SPEECH_UNAVAILABLE", 503, "speech recognition failed", "; ".join(errors))

    def synthesize(self, text: str, language: str | None = None, voice: str | None = None,
                   speed: float = 1.0) -> dict[str, Any]:
        text = speakable(text or "")[:MAX_TEXT]
        if not text:
            raise SpeechError("INVALID", 422, "text is required")
        language = language if language in LANGUAGES else detect_language(text)
        try:
            speed = min(2.0, max(0.5, float(speed or 1.0)))
        except (TypeError, ValueError):
            speed = 1.0
        key = (text, language, voice, speed)
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None:
            return {"audio": cached[1], "language": language, "engine": cached[0], "content_type": "audio/wav"}
        errors, engines = [], [e for e in self.engines if language in e.languages()]
        english = next((e for e in self.engines if "en" in e.languages()), None)
        for engine in engines:
            try:
                audio = self._read_aloud(engine, language, text, english, voice, speed)
            except Exception as e:  # the next engine, or the browser
                errors.append(f"{engine.name}: {e}")
                continue
            with self._lock:
                self._cache[key] = (engine.name, audio)
                while len(self._cache) > _CACHE_ENTRIES:
                    self._cache.popitem(last=False)
            return {"audio": audio, "language": language, "engine": engine.name, "content_type": "audio/wav"}
        if not engines:
            raise SpeechError("SPEECH_UNSUPPORTED", 409, f"no speech engine is configured for {language}",
                              "read the reply with the browser's own voice")
        raise SpeechError("SPEECH_UNAVAILABLE", 503, "text-to-speech failed", "; ".join(errors))

    def _read_aloud(self, engine: SpeechPort, language: str, text: str, english: SpeechPort | None,
                    voice: str | None, speed: float) -> bytes:
        """One engine reading `text`: as it is, or piece by piece when the engine
        reads a single script and the reply mixes scripts (speech_plan)."""
        runs = speech_plan(text, language) if getattr(engine, "monolingual", False) else [(language, text)]
        clips: list[tuple[bytes, float]] = []
        for code, piece in runs:
            # a language the reply switches to (English identifiers) is read by the same
            # engine when it has a voice for it, so the reply needs one engine only
            speaker = engine if code in engine.languages() else english
            if speaker is None:
                continue
            for piece_of_run in chunks(piece, getattr(speaker, "max_chars", MAX_TEXT)):
                clips.append((self._clip(speaker, code, piece_of_run, voice, speed), 0.3))
            if clips:   # a change of voice needs less of a pause than the end of a sentence
                clips[-1] = (clips[-1][0], 0.08)
        return join_wav([c for c, _ in clips], [g for _, g in clips[1:]])

    def _clip(self, engine: SpeechPort, language: str, text: str, voice: str | None, speed: float) -> bytes:
        if not getattr(engine, "digits", True):
            text = _spell_digits(text)
        key = (engine.name, language, text, voice, speed)
        with self._lock:
            clip = self._clips.get(key)
        if clip is None:
            clip = engine.synthesize(text, language, voice, speed)["audio"]
            with self._lock:
                self._clips[key] = clip
                while len(self._clips) > _CLIP_ENTRIES:
                    self._clips.popitem(last=False)
        return clip


_service: SpeechService | None = None
_build = threading.Lock()


def get_speech() -> SpeechService:
    """The process-wide speech service; engines are built once, from CHA_SPEECH_ENGINE."""
    global _service
    with _build:
        if _service is None:
            from app.adapters.speech import get_speech_engines
            _service = SpeechService(get_speech_engines())
        return _service

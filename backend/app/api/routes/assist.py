"""Log Analyzer, Ask CHA-BAGAN chat (with voice) and the scores / decision trace."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from app.adapters.fixtures import FIXTURES_DIR, load_scenario
from app.config import page_threshold, service_objective
from app.service import NotFound
from app import telemetry
from app.api import openapi_docs as D
from app.api.openapi_docs import AdvScenario, IncidentId, SampleName
from app.api.deps import ADVANCED, _adv, _error, require, svc

router = APIRouter()


# ---- Log Analyzer: upload real logs, find the problem, check the SLO goal ----
from app import logs as _logs

SAMPLES_DIR = FIXTURES_DIR / "samples"


@router.get("/logs/samples")
def log_samples(user: dict = Depends(require("read"))):
    out = []
    for p in sorted(SAMPLES_DIR.glob("*")):
        if p.suffix in (".log", ".jsonl", ".json", ".txt"):
            out.append({"name": p.name, "bytes": p.stat().st_size})
    return out


@router.get("/logs/samples/{name}")
def log_sample(name: SampleName, user: dict = Depends(require("read"))):
    p = (SAMPLES_DIR / name).resolve()
    if p.parent != SAMPLES_DIR.resolve() or not p.is_file():
        raise NotFound("sample", name)
    return {"name": p.name, "content": p.read_text(encoding="utf-8")}


@router.post("/logs/analyze")
def logs_analyze(body: dict[str, Any] = Body(default={}, openapi_examples=D.LOGS), user: dict = Depends(require("read"))):
    content = body.get("content")
    if not isinstance(content, str) or not content.strip():
        return _error("INVALID", 422, "content is required", "send {filename, content} with the log text")
    if len(content.encode("utf-8", "ignore")) > _logs.MAX_BYTES:
        return _error("TOO_LARGE", 413, "log too large", f"limit is {_logs.MAX_BYTES // (1024 * 1024)} MB; upload a time window around the incident")
    slo = svc.slo
    rep = _logs.analyze(content, filename=str(body.get("filename") or "upload.log")[:120],
                        objective=float(body.get("objective") or service_objective(slo)),
                        page_threshold=page_threshold(slo))
    rep["interpretation"] = (_logs.llm_interpretation(rep, svc.reasoner) if body.get("use_llm", True)
                             else rep["rules_interpretation"])
    return rep


# ---- "Ask CHA-BAGAN" incident explainer (read-only chatbot) ----
from app import chat as _chat


# ---- scores + decision trace (explainability) ----
from app import scores as _scores


def _incident_scores(iid: IncidentId) -> dict[str, Any]:
    inc = svc.get(iid)
    if inc is None:
        raise NotFound("incident", iid)
    return _scores.incident_scores(inc, load_scenario(inc["scenario"]), svc.list())


@router.get("/ml/status")
def ml_status(user: dict = Depends(require("read"))):
    from app.ml import classifier, embed
    return {"m1": embed.status(), "m2": classifier.status(),
            "m3": {"model": "change-intent judge: LLM when configured, keyword rules otherwise",
                   "adapter": getattr(svc.reasoner, "name", "rules")},
            "policy": "ML proposes, rules verify, humans decide"}


@router.get("/incidents/{iid}/scores")
def incident_scores(iid: IncidentId, user: dict = Depends(require("read"))):
    return _incident_scores(iid)


@router.get("/analysis/scores/{scenario}")
def analysis_scores(scenario: AdvScenario, user: dict = Depends(require("read"))):
    return _adv(lambda s: _scores.advanced_scores(s, bias=svc.learner.attribution_bias), scenario)


@router.post("/chat")
def chat(body: dict[str, Any] = Body(default={}, openapi_examples=D.CHAT), user: dict = Depends(require("read"))):
    question = str(body.get("message", "")).strip()
    if not question:
        return _error("INVALID", 422, "message is required", "send {message, incident_id?, history?}")
    iid = body.get("incident_id")
    adv = body.get("analysis_scenario")
    if not iid and adv:
        if adv not in ADVANCED:
            raise NotFound("advanced-scenario", str(adv))
        record = _scores.advanced_scores(adv, bias=svc.learner.attribution_bias)
        record["context"] = f"advanced analysis of scenario {adv} (R8-R14)"
        out = _chat.answer(question, record, body.get("history") or [], svc.reasoner, body.get("language"))
        out["incident_id"] = None
        return out
    if not iid and isinstance(body.get("log_report"), dict):
        record = _logs.chat_record(body["log_report"])
        out = _chat.answer(question, record, body.get("history") or [], svc.reasoner, body.get("language"))
        out["incident_id"] = None
        return out
    if iid:
        inc = svc.get(iid)
        if inc is None:
            raise NotFound("incident", iid)
        inc = dict(inc)
        inc["history"] = svc.history(iid)
        record = _chat.incident_record(inc)
        try:
            sc = _incident_scores(iid)
            record["scores"] = {"budget": {k: v for k, v in sc["budget"].items() if k != "formulas"},
                                "formulas": sc["budget"]["formulas"],
                                "correlation": {"top_factors": sc["correlation"]["factors"][:4],
                                                "evidence_join_rate": sc["correlation"]["evidence_join_rate"],
                                                "method": sc["correlation"]["method"]},
                                "cosine": {"candidates": sc["cosine"]["candidates"][:4],
                                           "similar_incidents": sc["cosine"]["similar_incidents"][:3],
                                           "method": sc["cosine"]["method"]},
                                "learning": inc.get("learning")}
            record["decision_trace"] = sc["decision_trace"]
            ai = inc.get("ai_at_work") or {}
            record["ai_at_work"] = {"m3_change_intent": ai.get("m3"),
                                    "m2_log_reading": {k: (ai.get("m2") or {}).get(k) for k in ("rule_mechanism", "agreement", "verdict")},
                                    "policy": ai.get("policy")}
        except Exception:
            pass
    else:
        record = _chat.fleet_record(svc.list())
    out = _chat.answer(question, record, body.get("history") or [], svc.reasoner, body.get("language"))
    out["incident_id"] = iid
    return out


# ---- voice for the chat: a voice message in, the reply read aloud ----
from app import speech as _speech


# registered on the app by main.py: app.add_exception_handler(SpeechError, speech_error)
async def _speech_error(_req: Request, exc: _speech.SpeechError):
    return _error(exc.code, exc.status, exc.message, exc.detail)


@router.get("/chat/voice")
def chat_voice(user: dict = Depends(require("read"))):
    """Languages the chat can hear and read aloud, engine by engine.

    `stt` and `tts` name the engine that serves a language; `null` means the
    console falls back to the browser's own speech recognition or voices."""
    return _speech.get_speech().status()


@router.post("/chat/transcribe")
def chat_transcribe(file: UploadFile = File(...), language: str = Form("auto"),
                    user: dict = Depends(require("read"))):
    """Turn a voice message into text for the chat box (webm, mp4, ogg or wav;
    the audio is transcribed and dropped, never stored). `language` is a code
    from GET /chat/voice or `auto`, when the engine detects it."""
    audio = file.file.read(_speech.MAX_AUDIO_BYTES + 1)
    out = _speech.get_speech().transcribe(audio, Path(file.filename or "").name[:120], language)
    telemetry.inc("cha_speech_requests_total", kind="stt", engine=out["engine"])
    return out


@router.post("/chat/speak")
def chat_speak(body: dict[str, Any] = Body(..., openapi_examples=D.SPEAK), user: dict = Depends(require("read"))):
    """Read a reply aloud. Send `{text, language?, voice?, speed?}`; the answer is
    WAV audio (`audio/wav`) with the language and engine in `X-Speech-*` headers."""
    out = _speech.get_speech().synthesize(str(body.get("text", "")), body.get("language"),
                                          body.get("voice"), body.get("speed", 1.0))
    telemetry.inc("cha_speech_requests_total", kind="tts", engine=out["engine"])
    return Response(content=out["audio"], media_type=out["content_type"],
                    headers={"X-Speech-Language": out["language"], "X-Speech-Engine": out["engine"],
                             "Cache-Control": "private, max-age=86400"})



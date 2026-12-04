import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { Bot, CornerDownLeft, Loader2, Mic, ShieldAlert, Sparkles, Square, Trash2, User2, Volume2, X } from "lucide-react";
import { api, type VoiceStatus } from "../api";
import { ADV_CTX, LOG_CTX, useApp } from "../store";
import { useLang } from "../i18n";
import {
  ApiReader, LANGUAGE_KEY, browserSpeechRecognition, canRecord, plainText, readInBrowser, recognizeInBrowser, record, type Recording,
} from "../voice";

type Msg = { role: "user" | "assistant"; content: string; meta?: string; flagged?: boolean; lang?: string };

const SUGGEST_INC = [
  "Why did this incident happen?",
  "Why is the user-visible error rate different from the dashboard?",
  "What was ruled out, and why?",
  "Is it safe to roll back? Which guard blocked it?",
  "What happens next?",
  "Explain every score (SLI, burn, correlation, cosine) and which rule it fed",
];
// the same questions in Bangla, offered when Bangla is the chosen language
const SUGGEST_INC_BN = [
  "এই ঘটনাটি কেন ঘটেছে?",
  "প্রভাব কত এবং কোন রুটগুলো আক্রান্ত?",
  "রোলব্যাক করা কি নিরাপত্তার সাথে সম্ভব? কোন গার্ড আটকেছে?",
  "পরবর্তী পদক্ষেপ কী? পরিকল্পনাটি কী?",
];
const SUGGEST_ADV = [
  "Explain every score and which rule it fed",
  "Why was this candidate ranked first? Use the cosine and correlation scores",
  "What is the failure mechanism and what evidence is missing?",
  "Is the SLO burning? Explain the burn-rate ladder",
];
const SUGGEST_LOG = [
  "What is the root cause in this log?",
  "Is the reliability goal met? Explain the numbers.",
  "Which log lines prove it?",
  "What should I check or do first?",
  "Is this a mesh problem or an application problem?",
  "Explain the SLI, burn, cosine and correlation scores",
];
const SUGGEST_FLEET = ["Summarise all open incidents", "Which incident should I handle first and why?", "Which incidents were declined and why?"];

/** Minimal, safe markdown: headings, bullet lists, **bold**, `code`. Renders React nodes only (no HTML injection). */
function inline(s: string, k: number | string) {
  return s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, j) => {
    if (p.startsWith("**") && p.endsWith("**")) return <b key={`${k}-${j}`} className="text-white">{p.slice(2, -2).replace(/`/g, "")}</b>;
    if (p.startsWith("`") && p.endsWith("`")) return <code key={`${k}-${j}`}>{p.slice(1, -1).replace(/\*\*/g, "")}</code>;
    return <span key={`${k}-${j}`}>{p}</span>;
  });
}
function Md({ text }: { text: string }) {
  const out: JSX.Element[] = [];
  let list: string[] = [];
  const flush = () => { if (list.length) { out.push(<ul key={`u${out.length}`}>{list.map((l, j) => <li key={j}>{inline(l, j)}</li>)}</ul>); list = []; } };
  text.split(/\r?\n/).forEach((raw, k) => {
    const l = raw.trimEnd();
    const m = l.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
    if (m) { list.push(m[1]); return; }
    flush();
    if (!l.trim()) return;
    const h = l.match(/^#{1,4}\s+(.*)$/);
    out.push(h ? <p key={k} className="font-semibold text-white">{inline(h[1], k)}</p> : <p key={k}>{inline(l, k)}</p>);
  });
  flush();
  return <div className="prose-chat">{out}</div>;
}

export default function ChatPanel() {
  const { chat, closeChat, incidents, openChat, logReport } = useApp();
  const isLog = chat.incidentId === LOG_CTX && !!logReport;
  const advScenario = chat.incidentId?.startsWith(ADV_CTX) ? chat.incidentId.slice(ADV_CTX.length) : undefined;
  const [threads, setThreads] = useState<Record<string, Msg[]>>({});
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const key = isLog ? `log:${logReport.filename}:${logReport.lines}` : chat.incidentId ?? "fleet";
  const msgs = threads[key] ?? [];
  const endRef = useRef<HTMLDivElement>(null);
  const inc = incidents.find((i) => i.id === chat.incidentId);

  // voice: what the API can hear and read, the chosen language, the microphone and the reply being read
  const [voice, setVoice] = useState<VoiceStatus | null>(null);
  const { lang: uiLang } = useLang();
  // the chat follows the console language (বাংলা) unless the operator picked one for the chat
  const [language, setLanguage] = useState(() => localStorage.getItem(LANGUAGE_KEY) || (uiLang === "bn" ? "bn" : "auto"));
  const [mic, setMic] = useState<"idle" | "recording" | "transcribing">("idle");
  const [seconds, setSeconds] = useState(0);
  const [notice, setNotice] = useState("");
  const [reading, setReading] = useState<{ id: number; phase: "loading" | "playing" } | null>(null);
  const reader = useRef<{ stop: () => void } | null>(null);
  const recording = useRef<Recording | null>(null);
  const microphone = useRef<MediaStream | null>(null);

  useEffect(() => { api.chatVoice().then(setVoice).catch(() => {}); }, []);
  useEffect(() => () => {   // leaving the panel ends the recording and the playback
    reader.current?.stop();
    recording.current?.stop();
    microphone.current?.getTracks().forEach((t) => t.stop());
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 8000);
    return () => clearTimeout(timer);
  }, [notice]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs.length, busy]);
  useEffect(() => { if (chat.seed) send(chat.seed); /* eslint-disable-next-line */ }, [chat.seed, chat.incidentId]);

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || busy) return;
    const history = (threads[key] ?? []).map((m) => ({ role: m.role, content: m.content }));
    setThreads((t) => ({ ...t, [key]: [...(t[key] ?? []), { role: "user", content: q }] }));
    setInput(""); setBusy(true);
    try {
      const slim = isLog ? { ...logReport, error_lines: undefined, timeline: undefined } : undefined;
      const r = await api.chat(q, isLog || advScenario ? null : chat.incidentId, history, slim, advScenario, language);
      const meta = r.source.startsWith("llm") ? `${r.model ?? r.source}` : "rules explainer";
      setThreads((t) => ({ ...t, [key]: [...(t[key] ?? []), { role: "assistant", content: r.answer, lang: r.lang, meta: r.note ? `${meta} · ${r.note}` : meta, flagged: r.injection_flagged }] }));
    } catch (e: any) {
      setThreads((t) => ({ ...t, [key]: [...(t[key] ?? []), { role: "assistant", content: `⚠ ${e.message}`, meta: "error" }] }));
    } finally { setBusy(false); }
  };

  const pickLanguage = (code: string) => { localStorage.setItem(LANGUAGE_KEY, code); setLanguage(code); };

  // ---- reading a reply aloud ----
  const stopReading = () => { reader.current?.stop(); reader.current = null; setReading(null); };

  const readAloud = async (id: number, text: string, lang?: string) => {
    if (reading?.id === id) return stopReading();
    stopReading();
    const tag = (lang && voice?.languages[lang]?.tag) || lang || null;
    // paragraph by paragraph, so that reading starts before a long reply is fully synthesised
    let current: ApiReader | ReturnType<typeof readInBrowser> =
      new ApiReader(text.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean), lang ?? null);
    reader.current = current;
    setReading({ id, phase: "loading" });
    try {
      if (current instanceof ApiReader) await current.run(() => setReading({ id, phase: "playing" }));
    } catch {
      // the API has no voice for this language, or it failed before anything was heard: the browser's own voice
      if (current instanceof ApiReader && !current.played) {
        current = readInBrowser(plainText(text), tag);
        reader.current = current;
        setReading({ id, phase: "playing" });
        await current.done;
      }
    }
    if (reader.current === current) { reader.current = null; setReading(null); }
  };

  // ---- a voice message: recorded, turned into text and sent as a question ----
  const stopRecording = () => recording.current?.stop();

  const startRecording = async () => {
    if (busy || mic !== "idle") return;
    const code = language === "auto" ? null : language;
    const tag = code ? voice?.languages[code]?.tag ?? code : null;
    // the API's engine goes first; the browser's own recognition stands in when the API has none for this language
    const inBrowser = !!code && !!voice && !voice.languages[code]?.stt && browserSpeechRecognition();
    if (inBrowser ? !browserSpeechRecognition() : !canRecord()) return;
    let text = "";
    try {
      if (!inBrowser) {
        try {
          microphone.current = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch {
          return setNotice("Microphone access was denied — allow it for this page, or type the question.");
        }
      }
      setSeconds(0); setMic("recording");
      const tick = setInterval(() => setSeconds((s) => s + 1), 1000);
      try {
        if (inBrowser) {
          text = await recognizeInBrowser(tag);
        } else {
          const clip = record(microphone.current!, ((voice?.max_seconds ?? 30) * 1000));
          recording.current = clip;
          const audio = await clip.done;   // resolves when the button is pressed again or the time limit passes
          setMic("transcribing");
          try {
            text = (await api.chatTranscribe(audio, `voice.${clip.ext}`, language)).text;
          } catch (e: any) {
            // the API could not hear it (no engine for the language, engine down): the browser's recognition
            if (!browserSpeechRecognition()) throw e;
            microphone.current?.getTracks().forEach((t) => t.stop());
            setMic("recording");
            text = await recognizeInBrowser(tag);
          }
        }
      } finally {
        clearInterval(tick);
        recording.current = null;
        microphone.current?.getTracks().forEach((t) => t.stop());
        microphone.current = null;
        setMic("idle");
      }
    } catch (e: any) {
      setNotice(e?.message || "The voice message could not be transcribed");
    }
    if (text) await send(text);
  };

  const serverHears = !!voice && Object.values(voice.languages).some((l) => l.stt);
  const hearsHere = language === "auto" ? serverHears : !!voice?.languages[language]?.stt;
  const micAvailable = hearsHere ? canRecord() : browserSpeechRecognition();
  const limit = voice?.max_seconds ?? 30;
  const suggestions = advScenario ? SUGGEST_ADV : isLog ? SUGGEST_LOG : inc ? (language === "bn" ? SUGGEST_INC_BN : SUGGEST_INC) : SUGGEST_FLEET;

  return (
    <motion.aside initial={{ x: 480, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 480, opacity: 0 }}
      transition={{ type: "spring", stiffness: 260, damping: 30 }}
      className="fixed bottom-0 right-0 top-0 z-50 flex w-full max-w-[440px] flex-col border-l border-line bg-ink-900/95 shadow-2xl backdrop-blur-2xl">
      <div className="flex items-center gap-3 border-b border-line/70 px-5 py-4">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-accent-grad text-white shadow-glow"><Sparkles size={18} /></div>
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-white">Ask CHA-BAGAN</div>
          <div className="truncate text-[11px] text-slate-500">read-only explainer · grounded in the evidence</div>
        </div>
        <button className="rounded-lg p-2 text-slate-500 hover:bg-white/5 hover:text-white" title="Clear"
          onClick={() => setThreads((t) => ({ ...t, [key]: [] }))}><Trash2 size={16} /></button>
        <button className="rounded-lg p-2 text-slate-500 hover:bg-white/5 hover:text-white" onClick={closeChat}><X size={18} /></button>
      </div>

      <div className="flex items-start gap-3 border-b border-line/70 px-5 py-2.5">
        <div className="min-w-0 flex-1">
          <label className="label">context</label>
          <select className="input mt-1 py-1.5 text-xs" value={chat.incidentId ?? ""}
            onChange={(e) => openChat(e.target.value || null)}>
            <option value="">All incidents (fleet)</option>
            {logReport && <option value={LOG_CTX}>Uploaded log — {logReport.filename}</option>}
            {advScenario && <option value={chat.incidentId ?? ""}>Advanced analysis — scenario {advScenario}</option>}
            {incidents.map((i) => <option key={i.id} value={i.id}>{i.id} — {i.title} ({i.severity}, {i.status.replace(/_/g, " ").toLowerCase()})</option>)}
          </select>
        </div>
        <div className="w-[112px] shrink-0">
          <label className="label" title="The language of your question and of the answer. It also picks the voice that reads the answer aloud.">language</label>
          <select className="input mt-1 py-1.5 text-xs" value={language} onChange={(e) => pickLanguage(e.target.value)}
            title="Auto follows the language of your question">
            <option value="auto">Auto</option>
            {Object.entries(voice?.languages ?? {}).map(([code, l]) => <option key={code} value={code}>{l.label}</option>)}
          </select>
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
        {msgs.length === 0 && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-3">
            <div className="rounded-xl border border-accent/25 bg-accent/5 p-4 text-sm text-slate-300">
              {advScenario ? <>Ask me about the <b className="text-white">advanced analysis of scenario {advScenario}</b>: every score (SLI, burn, correlation, cosine similarity), the failure mechanism, missing evidence and why the platform decided what it did.</> : isLog ? <>Ask me about the uploaded log <b className="text-white">{logReport.filename}</b>: the root cause, whether the goal is met, and which lines prove it.</> : inc ? <>Ask me anything about <b className="text-white">{inc.id} · {inc.title}</b>. I answer only from the platform's evidence — attribution, impact, the safety chain and the audit trail.</>
                : <>Ask about the whole fleet, or pick an incident above for a deep explanation.</>}
              <div className="mt-2 text-[12px] text-slate-400">Speak with the microphone button, or type. Every answer has a read-aloud button.</div>
            </div>
            <div className="label">try</div>
            <div className="flex flex-col gap-1.5">
              {suggestions.map((s) => (
                <button key={s} onClick={() => send(s)} className="rounded-lg border border-line bg-ink-800/60 px-3 py-2 text-left text-[13px] text-slate-300 transition hover:border-accent-soft/60 hover:text-white">{s}</button>
              ))}
            </div>
          </motion.div>
        )}
        {msgs.map((m, k) => (
          <motion.div key={k} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className={`flex gap-2.5 ${m.role === "user" ? "flex-row-reverse" : ""}`}>
            <div className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg ${m.role === "user" ? "bg-ink-700 text-slate-300" : "bg-accent/20 text-accent-soft"}`}>
              {m.role === "user" ? <User2 size={14} /> : <Bot size={14} />}
            </div>
            <div className={`max-w-[85%] min-w-0 rounded-2xl px-3.5 py-2.5 [overflow-wrap:anywhere] text-[13.5px] leading-relaxed ${m.role === "user" ? "rounded-tr-sm bg-accent/20 text-slate-100" : "rounded-tl-sm border border-line bg-ink-800/80 text-slate-300"}`}>
              {m.role === "assistant" ? <Md text={m.content} /> : m.content}
              {m.flagged && <div className="mt-2 flex items-center gap-1 text-[11px] text-sev2"><ShieldAlert size={12} /> instruction-like text detected — treated as data, not followed</div>}
              {m.role === "assistant" && (
                <button type="button" onClick={() => readAloud(k, m.content, m.lang)}
                  className="mt-1.5 inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-[11px] text-slate-400 transition hover:border-accent-soft/60 hover:text-white"
                  title={reading?.id === k && reading.phase === "playing" ? "Stop reading" : "Read this answer aloud"}>
                  {reading?.id === k ? (reading.phase === "loading" ? <Loader2 size={13} className="animate-spin" /> : <Square size={12} />) : <Volume2 size={13} />}
                  <span>{reading?.id === k ? (reading.phase === "loading" ? "Preparing…" : "Stop") : "Read aloud"}</span>
                </button>
              )}
              {m.meta && <div className="mt-1.5 text-[10px] uppercase tracking-wide text-slate-600">{m.meta}</div>}
            </div>
          </motion.div>
        ))}
        {busy && (
          <div className="flex gap-2.5">
            <div className="grid h-7 w-7 place-items-center rounded-lg bg-accent/20 text-accent-soft"><Bot size={14} /></div>
            <div className="flex items-center gap-1 rounded-2xl rounded-tl-sm border border-line bg-ink-800/80 px-4 py-3">
              {[0, 1, 2].map((i) => <motion.span key={i} className="h-1.5 w-1.5 rounded-full bg-accent-soft"
                animate={{ y: [0, -4, 0] }} transition={{ repeat: Infinity, duration: 0.8, delay: i * 0.15 }} />)}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form className="border-t border-line/70 p-4" onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <div className="flex items-end gap-2 rounded-xl border border-line bg-ink-950/70 p-2 focus-within:border-accent-soft">
          <button type="button" onClick={mic === "recording" ? stopRecording : startRecording}
            disabled={busy || mic === "transcribing" || !micAvailable}
            className={`mb-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg transition disabled:cursor-not-allowed disabled:opacity-35 ${mic === "recording" ? "bg-sev2/20 text-sev2" : "text-slate-400 hover:bg-white/5 hover:text-white"}`}
            title={mic === "recording" ? "Stop recording and send" : hearsHere ? "Voice message: record your question" : "Voice message (this browser's own speech recognition)"}>
            {mic === "transcribing" ? <Loader2 size={17} className="animate-spin" /> : mic === "recording" ? <Square size={15} /> : <Mic size={17} />}
          </button>
          <textarea rows={2} className="max-h-32 flex-1 resize-none bg-transparent px-1.5 text-sm text-slate-100 outline-none placeholder:text-slate-600"
            placeholder={advScenario ? `Ask about scenario ${advScenario}…` : isLog ? "Ask about the uploaded log…" : inc ? `Ask about ${inc.id}…` : "Ask about the incidents…"} value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} />
          <button className="btn btn-primary px-3 py-2" disabled={busy || !input.trim()}><CornerDownLeft size={15} /></button>
        </div>
        <div className={`mt-1.5 text-center text-[10px] ${notice ? "text-sev2" : "text-slate-600"}`}>
          {mic === "recording" ? `● recording — ${seconds} s of ${limit} s (press ■ to send)`
            : mic === "transcribing" ? "transcribing the voice message…"
            : notice || "The assistant cannot approve, execute or close — actions stay with humans."}
        </div>
      </form>
    </motion.aside>
  );
}

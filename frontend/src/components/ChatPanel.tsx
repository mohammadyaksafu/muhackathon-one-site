import { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { Bot, CornerDownLeft, ShieldAlert, Sparkles, Trash2, User2, X } from "lucide-react";
import { api } from "../api";
import { ADV_CTX, LOG_CTX, useApp } from "../store";

type Msg = { role: "user" | "assistant"; content: string; meta?: string; flagged?: boolean };

const SUGGEST_INC = [
  "Why did this incident happen?",
  "Why is the user-visible error rate different from the dashboard?",
  "What was ruled out, and why?",
  "Is it safe to roll back? Which guard blocked it?",
  "What happens next?",
  "Explain every score (SLI, burn, correlation, cosine) and which rule it fed",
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
      const r = await api.chat(q, isLog || advScenario ? null : chat.incidentId, history, slim, advScenario);
      const meta = r.source.startsWith("llm") ? `${r.model ?? r.source}` : "rules explainer";
      setThreads((t) => ({ ...t, [key]: [...(t[key] ?? []), { role: "assistant", content: r.answer, meta: r.note ? `${meta} · ${r.note}` : meta, flagged: r.injection_flagged }] }));
    } catch (e: any) {
      setThreads((t) => ({ ...t, [key]: [...(t[key] ?? []), { role: "assistant", content: `⚠ ${e.message}`, meta: "error" }] }));
    } finally { setBusy(false); }
  };

  return (
    <motion.aside initial={{ x: 480, opacity: 0 }} animate={{ x: 0, opacity: 1 }} exit={{ x: 480, opacity: 0 }}
      transition={{ type: "spring", stiffness: 260, damping: 30 }}
      className="fixed bottom-0 right-0 top-0 z-50 flex w-[440px] flex-col border-l border-line bg-ink-900/95 shadow-2xl backdrop-blur-2xl">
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

      <div className="border-b border-line/70 px-5 py-2.5">
        <label className="label">context</label>
        <select className="input mt-1 py-1.5 text-xs" value={chat.incidentId ?? ""}
          onChange={(e) => openChat(e.target.value || null)}>
          <option value="">All incidents (fleet)</option>
          {logReport && <option value={LOG_CTX}>Uploaded log — {logReport.filename}</option>}
          {advScenario && <option value={chat.incidentId ?? ""}>Advanced analysis — scenario {advScenario}</option>}
          {incidents.map((i) => <option key={i.id} value={i.id}>{i.id} — {i.title} ({i.severity}, {i.status.replace(/_/g, " ").toLowerCase()})</option>)}
        </select>
      </div>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
        {msgs.length === 0 && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-3">
            <div className="rounded-xl border border-accent/25 bg-accent/5 p-4 text-sm text-slate-300">
              {advScenario ? <>Ask me about the <b className="text-white">advanced analysis of scenario {advScenario}</b>: every score (SLI, burn, correlation, cosine similarity), the failure mechanism, missing evidence and why the platform decided what it did.</> : isLog ? <>Ask me about the uploaded log <b className="text-white">{logReport.filename}</b>: the root cause, whether the goal is met, and which lines prove it.</> : inc ? <>Ask me anything about <b className="text-white">{inc.id} · {inc.title}</b>. I answer only from the platform's evidence — attribution, impact, the safety chain and the audit trail.</>
                : <>Ask about the whole fleet, or pick an incident above for a deep explanation.</>}
            </div>
            <div className="label">try</div>
            <div className="flex flex-col gap-1.5">
              {(advScenario ? SUGGEST_ADV : isLog ? SUGGEST_LOG : inc ? SUGGEST_INC : SUGGEST_FLEET).map((s) => (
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
          <textarea rows={2} className="max-h-32 flex-1 resize-none bg-transparent px-1.5 text-sm text-slate-100 outline-none placeholder:text-slate-600"
            placeholder={advScenario ? `Ask about scenario ${advScenario}…` : isLog ? "Ask about the uploaded log…" : inc ? `Ask about ${inc.id}…` : "Ask about the incidents…"} value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }} />
          <button className="btn btn-primary px-3 py-2" disabled={busy || !input.trim()}><CornerDownLeft size={15} /></button>
        </div>
        <div className="mt-1.5 text-center text-[10px] text-slate-600">The assistant cannot approve, execute or close — actions stay with humans.</div>
      </form>
    </motion.aside>
  );
}

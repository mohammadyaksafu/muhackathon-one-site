import { Binary, Bot, Brain, CheckCircle2, CircleDashed, XCircle } from "lucide-react";
import { Card } from "../ui";

/* "AI at work": what each model proposed for this incident and what the rules did with it. */
export function AiAtWork({ ai, semantic }: { ai: any; semantic?: number | null }) {
  const m2 = ai.m2 ?? {}, m3 = ai.m3;
  return (
    <Card title="AI at work — models propose, rules verify, humans decide" icon={<Brain size={16} />}
      subtitle="M1 MiniLM semantic similarity · M2 local log classifier · M3 change-intent judge">
      <div className="grid gap-3 lg:grid-cols-3">
        <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
          <div className="flex items-center gap-1.5 font-semibold text-slate-200"><Bot size={14} className="text-accent-soft" />M3 · change intent</div>
          {m3 ? <>
            <div className="mt-2 text-sm"><b className={m3.intent === "routine" ? "text-good" : m3.intent === "unclear" ? "text-slate-300" : "text-sev2"}>{m3.intent.replace(/_/g, " ")}</b>
              <span className="text-slate-500"> · by {m3.source}</span></div>
            <div className="mt-1 text-slate-400">{m3.rationale}</div>
            <div className="mt-1 text-slate-500">commit <code className="mono-code">{m3.commit}</code> “{m3.message}”</div>
            {m3.keyword_reading && m3.source !== "rules" && <div className="mt-1 text-slate-500">keyword reading: {m3.keyword_reading}</div>}
            <div className="mt-2 rounded-lg bg-ink-800/80 px-2 py-1 text-slate-300">rule verdict: {m3.verdict}</div>
            {m3.note && <div className="mt-1 text-sev2">{m3.note}</div>}
          </> : <div className="mt-2 text-slate-500">no attributed change to read</div>}
        </div>

        <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
          <div className="flex items-center gap-1.5 font-semibold text-slate-200"><Binary size={14} className="text-accent-soft" />M2 · log lines → failure mechanism</div>
          {m2.lines?.length ? <>
            <div className="mt-1 text-slate-500">rule mechanism: <b className="text-slate-300">{m2.rule_mechanism ?? "none"}</b>
              {m2.agreement != null && <> · agreement <b className={m2.agreement === 1 ? "text-good" : "text-sev2"}>{Math.round(m2.agreement * 100)}%</b></>}</div>
            {m2.lines.slice(0, 4).map((l: any, k: number) => (
              <div key={k} className="mt-1.5 border-t border-line/50 pt-1.5">
                <div className="flex items-center gap-1.5">
                  {l.agrees_with_rules === true ? <CheckCircle2 size={13} className="text-good" /> : l.agrees_with_rules === false ? <XCircle size={13} className="text-sev2" /> : <CircleDashed size={13} className="text-slate-500" />}
                  <b className="text-slate-200">{l.label}</b><span className="text-slate-500" title="softmax output, not a probability">score {l.model_score}</span></div>
                <div className="truncate text-slate-500" title={l.text}>{l.ref}: {l.text}</div>
              </div>))}
            <div className="mt-2 rounded-lg bg-ink-800/80 px-2 py-1 text-slate-300">{m2.verdict}</div>
          </> : <div className="mt-2 text-slate-500">{m2.available === false ? "local model not loaded — rules only" : "no warn/error log lines in this incident"}</div>}
        </div>

        <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
          <div className="flex items-center gap-1.5 font-semibold text-slate-200"><Brain size={14} className="text-accent-soft" />M1 · semantic similarity</div>
          <div className="mt-2 text-2xl font-bold text-white">{semantic == null ? "—" : semantic.toFixed(3)}</div>
          <div className="text-slate-400">meaning-level cosine between what broke (logs, counters, spans) and the change the rules chose</div>
          <div className="mt-2 rounded-lg bg-ink-800/80 px-2 py-1 text-slate-300">supporting signal only — topology and mechanism rules choose the cause (fx-rates trap)</div>
        </div>
      </div>
      <div className="mt-3 text-[11px] text-slate-500">{ai.policy}. Models can only propose or add caution: they never approve, execute, raise autonomy or remove a guard.</div>
    </Card>
  );
}

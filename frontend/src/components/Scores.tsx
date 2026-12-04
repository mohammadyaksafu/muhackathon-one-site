import { BrainCircuit, Gauge, GitCompareArrows, ListChecks, Sigma, Sparkles } from "lucide-react";
import { Card } from "../ui";

/* Scores & decision trace: every number the platform used, the threshold and the rule it fed.
   Shared by the incident page, the Analysis page and the Log Analyzer. */

const pctf = (v: number | null | undefined, d = 2) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const num = (v: number | null | undefined, d = 3) => (v == null ? "n/a" : (v >= 0 ? "" : "") + v.toFixed(d));

function Tile({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "bad" | "good" }) {
  return (
    <div className={`rounded-xl border p-3 ${tone === "bad" ? "border-sev1/40 bg-sev1/[.07]" : tone === "good" ? "border-good/35 bg-good/[.06]" : "border-line bg-ink-900/50"}`}>
      <div className="label">{label}</div>
      <div className={`mt-1 text-xl font-extrabold tracking-tight ${tone === "bad" ? "text-sev1" : tone === "good" ? "text-good" : "text-white"}`}>{value}</div>
      {hint && <div className="mt-0.5 text-[11px] leading-tight text-slate-500">{hint}</div>}
    </div>
  );
}

/** Horizontal bar for a score in [-1, 1] (correlation) or [0, 1] (cosine). */
export function ScoreBar({ label, value, signed, sub, highlight }: { label: string; value: number | null | undefined; signed?: boolean; sub?: string; highlight?: boolean }) {
  const v = value ?? 0;
  const w = Math.min(100, Math.abs(v) * 100);
  return (
    <div className={`mb-1.5 rounded-lg px-2 py-1 text-xs ${highlight ? "bg-good/10 ring-1 ring-good/30" : ""}`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-slate-300" title={label}>{label}</span>
        <span className="shrink-0 font-mono text-slate-400">{value == null ? "n/a" : num(value)}</span>
      </div>
      <div className="relative mt-0.5 h-1.5 rounded bg-ink-900">
        {signed ? <>
          <div className="absolute left-1/2 top-0 h-full w-px bg-line" />
          {value != null && <div className={`absolute top-0 h-full rounded ${v >= 0 ? "left-1/2 bg-accent" : "right-1/2 bg-sev2"}`} style={{ width: `${w / 2}%` }} />}
        </> : value != null && <div className="h-full rounded bg-accent-soft" style={{ width: `${w}%` }} />}
      </div>
      {sub && <div className="mt-0.5 text-[10.5px] text-slate-500">{sub}</div>}
    </div>
  );
}

export function BudgetTiles({ b }: { b: any }) {
  if (!b) return null;
  const below = b.sli != null && b.sli < b.slo;
  return (
    <div className="grid grid-cols-2 gap-2.5 md:grid-cols-3 xl:grid-cols-6">
      <Tile label="SLI (user-visible)" value={pctf(b.sli, 3)} hint={b.formulas?.sli} tone={below ? "bad" : "good"} />
      <Tile label="SLO target" value={pctf(b.slo, 2)} hint="objective from config" />
      <Tile label="Error budget" value={pctf(b.error_budget_rate, 2)} hint={b.error_budget_30d_requests ? `${b.error_budget_30d_requests.toLocaleString()} failures / 30 days` : "allowed failure rate"} />
      <Tile label="Burn rate" value={b.burn_rate == null ? "—" : `${b.burn_rate}×`} hint={`pages at ≥ ${b.page_threshold}×`} tone={b.pages ? "bad" : "good"} />
      <Tile label="Budget consumed" value={pctf(b.budget_consumed_in_window, 2)} hint={b.budget_remaining != null ? `${pctf(b.budget_remaining, 2)} of 30-day budget left` : undefined} tone={(b.budget_consumed_in_window ?? 0) > 0.01 ? "bad" : undefined} />
      <Tile label="Budget lasts" value={b.days_to_exhaust == null ? "—" : `${b.days_to_exhaust} d`} hint="30 days ÷ burn" tone={b.days_to_exhaust != null && b.days_to_exhaust < 2 ? "bad" : undefined} />
    </div>
  );
}

export function DecisionTrace({ rows }: { rows: any[] }) {
  if (!rows?.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead><tr className="text-left text-slate-500">
          <th className="pb-1 pr-2 font-normal">stage</th><th className="pb-1 pr-2 font-normal">decision</th><th className="pb-1 pr-2 font-normal">score</th>
          <th className="pb-1 pr-2 font-normal">threshold / rule</th><th className="pb-1 font-normal">result & why</th></tr></thead>
        <tbody>
          {rows.map((r, k) => (
            <tr key={k} className="border-t border-line/50 align-top">
              <td className="py-1.5 pr-2 text-accent-soft">{r.stage ?? "—"}</td>
              <td className="py-1.5 pr-2 font-semibold text-slate-200">{r.decision}</td>
              <td className="py-1.5 pr-2 font-mono text-white">{r.score == null ? "—" : String(r.score)}</td>
              <td className="py-1.5 pr-2 text-slate-400"><div>{r.threshold}</div><div className="text-[10.5px] text-slate-500">{r.rule}</div></td>
              <td className="py-1.5"><div className={`font-semibold ${/PAGE|below|NOT|declined|escalate|await|insufficient|demoted/i.test(String(r.result)) ? "text-sev2" : "text-good"}`}>{String(r.result ?? "")}</div>
                {r.why && <div className="text-[10.5px] text-slate-500">{r.why}</div>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Full panel for an incident (A-H) or an advanced scenario (I-Q). */
export function ScoresPanel({ s, kind, onAsk, i = 0 }: { s: any; kind: "incident" | "advanced"; onAsk?: (q: string) => void; i?: number }) {
  if (!s) return null;
  const corr = kind === "incident" ? s.correlation.factors : s.correlation.signals;
  const ASK = ["Explain every score and which rule it fed", "Why did the platform decide this? Walk through the decision trace",
               "What do the cosine similarity and correlation scores mean here?"];
  return (
    <Card title="Scores & decision trace" subtitle="SLI · SLO · error budget · burn · correlation · cosine similarity · mechanism · missing evidence — rules decide, scores explain"
      icon={<Sigma size={16} />} i={i}>
      <BudgetTiles b={s.budget} />

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-line bg-ink-900/40 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200"><GitCompareArrows size={14} className="text-accent-soft" />
            Correlation {kind === "incident" ? "(phi: factor ↔ request failure)" : "(Pearson r vs incident 5xx, per minute, 72 h)"}</div>
          {corr?.length ? corr.slice(0, 6).map((c: any, k: number) => (
            <ScoreBar key={k} signed label={c.factor ?? c.signal} value={c.phi ?? c.pearson_r}
              sub={`${c.strength}${c.n_with_factor != null ? ` · ${c.failures_with_factor}/${c.n_with_factor} failed` : c.total != null ? ` · ${c.total.toLocaleString()} events` : ""}`} />
          )) : <div className="text-xs text-slate-500">no error series to correlate</div>}
          {kind === "incident" && <div className="mt-2 text-[11px] text-slate-500">evidence join rate (error logs ↔ error spans by trace_id): <b className="text-slate-300">{s.correlation.evidence_join_rate ?? "n/a"}</b> · evidence coverage <b className="text-slate-300">{pctf(s.correlation.evidence_coverage, 0)}</b></div>}
          {kind === "advanced" && <div className="mt-2 text-[11px] text-slate-500">trace/log join: {s.correlation.joined_trace_ids} joined · {s.correlation.join_gaps} gaps reported</div>}
        </div>

        <div className="rounded-xl border border-line bg-ink-900/40 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200"><Sparkles size={14} className="text-accent-soft" />
            Cosine similarity (failure signature ↔ candidate change)</div>
          {s.cosine.candidates.length ? s.cosine.candidates.slice(0, 5).map((c: any, k: number) => (
            <ScoreBar key={k} label={`${c.ref} · ${c.object ?? c.source} ${c.field ?? c.change ?? ""}`} value={c.cosine}
              highlight={kind === "incident" ? c.chosen_by_rules : k === 0 && (c.relevance ?? 0) >= 3}
              sub={[kind === "incident" ? (c.chosen_by_rules ? "chosen by rules" : "") : `mechanism relevance ${c.relevance}`,
                    c.semantic_cosine != null ? `semantic (MiniLM) ${c.semantic_cosine}` : "",
                    c.change_onset_r != null ? `change-onset r ${c.change_onset_r}` : "",
                    c.shared_terms?.length ? `shared: ${c.shared_terms.join(", ")}` : "no shared terms"].filter(Boolean).join(" · ")} />
          )) : <div className="text-xs text-slate-500">no candidate changes</div>}
          {kind === "incident" && s.cosine.similar_incidents?.length > 0 && <>
            <div className="label mt-3 mb-1">similar incidents (cosine of signatures)</div>
            {s.cosine.similar_incidents.slice(0, 3).map((x: any) => <ScoreBar key={x.id} label={`${x.id} · ${x.title}`} value={x.semantic_cosine ?? x.cosine}
              sub={x.semantic_cosine != null ? `semantic ${x.semantic_cosine} · words ${x.cosine}` : `words ${x.cosine}`} />)}
          </>}
          <div className="mt-2 text-[11px] text-slate-500">{s.cosine.method}</div>
        </div>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-3">
        <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
          <div className="label">failure mechanism</div>
          <div className="mt-1 font-mono text-sm text-white">{s.mechanism ?? "none"}</div>
          {s.mechanism_text && <div className="mt-1 text-slate-400">{s.mechanism_text}</div>}
          {s.confidence && <div className="mt-1 text-slate-400">confidence <b className="text-slate-200">{s.confidence}</b></div>}
          {s.verdict && <div className="mt-1 text-slate-400">verdict <b className="text-slate-200">{s.verdict}</b></div>}
        </div>
        <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
          <div className="label">missing evidence</div>
          {s.missing_evidence?.length ? s.missing_evidence.map((m: string, k: number) => <div key={k} className="mt-1 text-sev2">• {m}</div>)
            : <div className="mt-1 text-good">nothing missing</div>}
        </div>
        <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
          <div className="label">{s.safety ? "safety chain" : "ruled out"}</div>
          {s.safety ? <><div className="mt-1 text-sm font-bold text-white">{s.safety.passed}/{s.safety.total} guards passed</div>
            <div className="text-slate-400">{s.safety.first_failed ? <>first refusal <b className="text-sev2">{s.safety.first_failed}</b> → {s.safety.disposition}</> : s.safety.disposition}</div></>
            : (s.ruled_out?.length ? s.ruled_out.slice(0, 3).map((r: string, k: number) => <div key={k} className="mt-1 text-slate-400">✗ {r}</div>) : <div className="mt-1 text-slate-500">nothing ruled out</div>)}
        </div>
      </div>

      <div className="mt-4 rounded-xl border border-line bg-ink-900/40 p-3">
        <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200"><ListChecks size={14} className="text-accent-soft" />Decision trace — which score, which threshold, which rule</div>
        <DecisionTrace rows={s.decision_trace} />
      </div>

      {onAsk && <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1 text-[11px] text-slate-500"><BrainCircuit size={13} /> Ask the AI to explain:</span>
        {ASK.map((q) => <button key={q} className="btn py-1.5 text-xs" onClick={() => onAsk(q)}><Gauge size={12} />{q}</button>)}
      </div>}
    </Card>
  );
}

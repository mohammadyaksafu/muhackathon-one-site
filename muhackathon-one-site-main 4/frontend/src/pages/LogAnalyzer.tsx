import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle, BadgeCheck, Binary, CheckCircle2, ClipboardPaste, FileSearch, FileText, Gauge, Layers,
  ListChecks, Microscope, Sparkles, Target, UploadCloud, Wand2, XCircle,
} from "lucide-react";
import { api } from "../api";
import { BudgetTiles, ScoreBar } from "../components/Scores";
import { LOG_CTX, useApp } from "../store";
import { Card, PageHeader, Spinner, pct, useToast } from "../ui";

const STAGES = [
  { k: "Parse", d: "Envoy · nginx · JSON · OTLP · k8s · text", icon: <Binary size={16} /> },
  { k: "Measure", d: "honest error rate vs. objective", icon: <Gauge size={16} /> },
  { k: "Detect", d: "failure mechanisms + causal chain", icon: <Microscope size={16} /> },
  { k: "Explain", d: "AI interpretation, cited lines", icon: <Sparkles size={16} /> },
];
const LAYER: Record<string, string> = {
  mesh: "text-accent-soft border-accent/40 bg-accent/10", workload: "text-sev2 border-sev2/40 bg-sev2/10",
  dependency: "text-sev3 border-sev3/40 bg-sev3/10", platform: "text-slate-300 border-line bg-ink-700/60",
  security: "text-sev1 border-sev1/40 bg-sev1/10", unknown: "text-slate-400 border-line bg-ink-700/60",
};
const CONF: Record<string, string> = { high: "text-good", medium: "text-sev2", low: "text-slate-400" };
const kb = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const rate = (x: number | null | undefined) => (x == null ? "n/a" : pct(x));
const SAMPLE_LABEL: Record<string, string> = {
  "istio-envoy-pool-overflow.log": "Istio mesh · pool overflow",
  "k8s-oomkilled-crashloop.jsonl": "Kubernetes · OOM crash loop",
  "ledger-db-pool-exhausted.log": "App log · DB pool exhausted",
  "healthy-baseline.log": "Healthy baseline",
};

export default function LogAnalyzer() {
  const toast = useToast();
  const { logReport: rep, setLogReport, openChat } = useApp();
  const [samples, setSamples] = useState<{ name: string; bytes: number }[]>([]);
  const [file, setFile] = useState<{ name: string; content: string } | null>(null);
  const [paste, setPaste] = useState(false);
  const [drag, setDrag] = useState(false);
  const [useLlm, setUseLlm] = useState(true);
  const [stage, setStage] = useState(-1);
  const [focus, setFocus] = useState<number | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => { api.logSamples().then(setSamples).catch(() => {}); }, []);

  const readFile = (f: File) => {
    if (f.size > 5 * 1024 * 1024) { toast("err", "File is over 5 MB — upload the time window around the incident"); return; }
    const r = new FileReader();
    r.onload = () => { setFile({ name: f.name, content: String(r.result) }); setPaste(false); };
    r.readAsText(f);
  };

  const run = async (f = file) => {
    if (!f || !f.content.trim()) return;
    setLogReport(null); setFocus(null); setStage(0);
    const t = [setTimeout(() => setStage(1), 450), setTimeout(() => setStage(2), 900), setTimeout(() => setStage(3), 1400)];
    try {
      const r = await api.analyzeLog(f.name, f.content, useLlm);
      t.forEach(clearTimeout); setStage(4); setLogReport(r);
    } catch (e: any) { t.forEach(clearTimeout); setStage(-1); toast("err", e.message); }
  };

  const loadSample = async (name: string) => {
    try { const s = await api.logSample(name); setFile(s); setPaste(false); run(s); } catch (e: any) { toast("err", e.message); }
  };

  const busy = stage >= 0 && stage < 4;

  return (
    <div className="mx-auto max-w-[1400px] p-6">
      <PageHeader icon={<FileSearch size={22} />} title="Log Analyzer"
        subtitle="Upload real logs — CHA-BAGAN finds the problem, checks the reliability goal and explains it"
        right={rep && <button className="btn btn-primary" onClick={() => openChat(LOG_CTX)}><Sparkles size={15} /> Ask AI about this log</button>} />

      {/* ---------------- upload ---------------- */}
      <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
        <Card hover={false} className="!p-0 overflow-hidden">
          {!paste ? (
            <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files?.[0]; if (f) readFile(f); }}
              onClick={() => inputRef.current?.click()}
              className={`group relative m-4 flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl2 border-2 border-dashed px-6 py-10 text-center transition
                ${drag ? "border-accent-soft bg-accent/10" : "border-line hover:border-accent/60 hover:bg-accent/[.04]"}`}>
              <div className="pointer-events-none absolute inset-0 grid-bg opacity-60 [mask-image:radial-gradient(closest-side,black,transparent)]" />
              <motion.div animate={{ y: drag ? -6 : [0, -5, 0] }} transition={{ repeat: drag ? 0 : Infinity, duration: 2.6 }}
                className="relative grid h-16 w-16 place-items-center rounded-2xl bg-accent-grad text-white shadow-glow">
                <UploadCloud size={30} />
              </motion.div>
              <div className="relative">
                <div className="text-lg font-semibold text-white">{file ? file.name : "Drop a log file here, or click to browse"}</div>
                <div className="mt-1 text-sm text-slate-500">
                  {file ? `${kb(file.content.length)} · ${file.content.split(/\r?\n/).length.toLocaleString()} lines ready`
                    : "Envoy / Istio access logs · nginx · JSON lines · OTLP JSON · Kubernetes events · plain text — up to 5 MB"}
                </div>
              </div>
              <input ref={inputRef} type="file" className="hidden" accept=".log,.txt,.json,.jsonl,.ndjson,.out,text/*"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) readFile(f); e.target.value = ""; }} />
            </div>
          ) : (
            <div className="p-4">
              <textarea className="input h-52 font-mono text-[12px]" placeholder="Paste log lines here…" autoFocus
                value={file?.content ?? ""} onChange={(e) => setFile({ name: "pasted.log", content: e.target.value })} />
            </div>
          )}
          <div className="flex flex-wrap items-center gap-3 border-t border-line/70 bg-ink-900/40 px-4 py-3">
            <button className="btn" onClick={() => setPaste((p) => !p)}>
              {paste ? <><UploadCloud size={15} /> Upload a file</> : <><ClipboardPaste size={15} /> Paste text</>}
            </button>
            <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300">
              <input type="checkbox" className="accent-emerald-500" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />
              AI interpretation
            </label>
            <div className="flex-1" />
            <button className="btn btn-primary px-5" disabled={!file?.content.trim() || busy} onClick={() => run()}>
              {busy ? <Spinner /> : <Wand2 size={15} />} Analyze log
            </button>
          </div>
        </Card>

        <Card title="Try a real-world sample" subtitle="generated with tools/make_sample_logs.py" icon={<FileText size={16} />} hover={false}>
          <div className="grid gap-2">
            {samples.map((s, k) => (
              <motion.button key={s.name} disabled={busy} onClick={() => loadSample(s.name)}
                initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: k * 0.06 }}
                className="group flex items-center gap-3 rounded-xl border border-line bg-ink-900/50 px-3.5 py-2.5 text-left transition hover:border-accent/60 hover:bg-accent/[.06] disabled:opacity-40">
                <span className={`grid h-8 w-8 place-items-center rounded-lg ring-1 ${s.name.startsWith("healthy") ? "bg-good/10 text-good ring-good/25" : "bg-sev1/10 text-sev1 ring-sev1/25"}`}>
                  {s.name.startsWith("healthy") ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium text-slate-100">{SAMPLE_LABEL[s.name] ?? s.name}</span>
                  <span className="block truncate font-mono text-[11px] text-slate-500">{s.name} · {kb(s.bytes)}</span>
                </span>
                <FileSearch size={15} className="text-slate-600 transition group-hover:text-accent-soft" />
              </motion.button>
            ))}
          </div>
        </Card>
      </div>

      {/* ---------------- pipeline ---------------- */}
      <AnimatePresence>
        {stage >= 0 && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0 }}
            className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
            {STAGES.map((s, k) => {
              const done = stage > k, now = stage === k;
              return (
                <div key={s.k} className={`card relative overflow-hidden !p-4 transition ${now ? "border-accent-soft/60" : done ? "border-accent/30" : ""}`}>
                  {now && <div className="absolute inset-x-0 top-0 h-0.5 overflow-hidden"><div className="h-full w-1/3 bg-accent-soft animate-beam" /></div>}
                  <div className="flex items-center gap-2.5">
                    <span className={`grid h-8 w-8 place-items-center rounded-lg ${done ? "bg-accent text-white" : now ? "bg-accent/20 text-accent-soft" : "bg-ink-700 text-slate-500"}`}>
                      {done ? <CheckCircle2 size={16} /> : now ? <Spinner /> : s.icon}
                    </span>
                    <div><div className="text-sm font-semibold text-slate-100">{String(k + 1).padStart(2, "0")} · {s.k}</div>
                      <div className="text-[11px] text-slate-500">{s.d}</div></div>
                  </div>
                </div>
              );
            })}
          </motion.div>
        )}
      </AnimatePresence>

      {rep && <Report rep={rep} focus={focus} setFocus={setFocus} onAsk={(q) => openChat(LOG_CTX, q)} />}
    </div>
  );
}

/* =================================================================== report */
function Report({ rep, focus, setFocus, onAsk }: { rep: any; focus: number | null; setFocus: (n: number | null) => void; onAsk: (q: string) => void }) {
  const it = rep.interpretation ?? rep.rules_interpretation;
  const slo = rep.slo;
  const met: boolean | null = slo.goal_met;
  const verdictTone = met == null ? "border-line" : met ? "border-good/40" : "border-sev1/40";
  const scrollTo = (n: number) => { setFocus(n); document.getElementById(`L${n}`)?.scrollIntoView({ behavior: "smooth", block: "center" }); };

  return (
    <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="mt-6 space-y-5">
      {/* verdict */}
      <div className={`card relative overflow-hidden ${verdictTone}`}>
        <div className={`pointer-events-none absolute -left-20 -top-24 h-64 w-64 rounded-full blur-3xl ${met === false ? "bg-sev1/15" : "bg-good/15"}`} />
        <div className="relative flex flex-wrap items-start gap-5">
          <div className={`grid h-14 w-14 shrink-0 place-items-center rounded-2xl ring-1 ${met === false ? "bg-sev1/15 text-sev1 ring-sev1/30" : met ? "bg-good/15 text-good ring-good/30" : "bg-ink-700 text-slate-400 ring-line"}`}>
            {met === false ? <XCircle size={28} /> : met ? <BadgeCheck size={28} /> : <Target size={28} />}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`chip ${met === false ? "border-sev1/50 bg-sev1/10 text-sev1" : met ? "border-good/50 bg-good/10 text-good" : "border-line text-slate-400"}`}>
                {met === false ? "GOAL NOT MET" : met ? "GOAL MET" : "GOAL NOT MEASURABLE"}
              </span>
              {slo.pages && <span className="chip border-sev1/50 bg-sev1/10 text-sev1">PAGES · burn ≥ {slo.page_threshold}×</span>}
              <span className="chip border-line text-slate-400">{rep.filename}</span>
            </div>
            <h2 className="mt-2 text-xl font-bold tracking-tight text-white">{it.headline}</h2>
            <p className="mt-1 text-sm text-slate-400">{it.goal}</p>
          </div>
        </div>
        <div className="relative mt-5 grid grid-cols-2 gap-3 md:grid-cols-5">
          <Tile label="lines parsed" value={rep.lines.toLocaleString()} hint={Object.entries(rep.formats).map(([k, v]) => `${k} ${v}`).join(" · ")} />
          <Tile label="requests" value={slo.requests.toLocaleString()} hint={`${slo.user_requests.toLocaleString()} user-visible`} />
          <Tile label="dashboard error rate" value={rate(slo.raw_error_rate)} hint="all requests" />
          <Tile label="user-visible error rate" value={rate(slo.user_error_rate)} hint={`budget ${pct(1 - slo.objective)}`} bad={met === false} good={met === true} />
          <Tile label="burn rate" value={slo.burn_rate == null ? "n/a" : `${slo.burn_rate}×`} hint={`page at ${slo.page_threshold}×`} bad={slo.pages} />
        </div>
      </div>

      {rep.injection_lines?.length > 0 && (
        <div className="flex items-start gap-3 rounded-xl2 border border-sev2/40 bg-sev2/10 px-4 py-3 text-sm text-sev2">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" />
          <div>Instruction-like text found in the log at {rep.injection_lines.map((n: number) => (
            <button key={n} className="mx-0.5 font-mono underline" onClick={() => scrollTo(n)}>L{n}</button>))}.
            It was treated as data and passed to the model inside an untrusted block — never followed.</div>
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.35fr_1fr]">
        {/* AI interpretation */}
        <Card title="AI interpretation" icon={<Sparkles size={16} />}
          subtitle={it.source === "rules" ? "rules interpretation (deterministic)" : `${it.model ?? it.source} · grounded in the computed summary`}
          right={<span className={`text-xs font-semibold uppercase ${CONF[it.confidence] ?? ""}`}>{it.confidence} confidence</span>}>
          <p className="text-[15px] leading-relaxed text-slate-200">{it.interpretation}</p>
          {it.root_cause && (
            <div className="mt-4 rounded-xl border border-accent/25 bg-accent/[.06] p-3.5">
              <div className="flex items-center gap-2"><span className="label">root cause</span>
                {it.layer && <span className={`chip ${LAYER[it.layer] ?? LAYER.unknown}`}><Layers size={11} />{it.layer}</span>}</div>
              <p className="mt-1.5 text-sm text-slate-200">{it.root_cause}</p>
            </div>
          )}
          {it.evidence_lines?.length > 0 && (
            <div className="mt-4"><div className="label mb-1.5">evidence — click to jump</div>
              <div className="flex flex-wrap gap-1.5">{it.evidence_lines.map((n: number) => (
                <button key={n} onClick={() => scrollTo(n)} className={`mono-code transition hover:ring-accent-soft ${focus === n ? "!ring-accent-soft" : ""}`}>L{n}</button>))}</div>
            </div>
          )}
          {it.note && <div className="mt-3 text-xs text-sev2">{it.note}</div>}
          {it.dropped_citations?.length > 0 && <div className="mt-2 text-[11px] text-slate-500">guardrail: dropped citations not in the evidence sample ({it.dropped_citations.join(", ")})</div>}
          <div className="mt-4 flex flex-wrap gap-2">
            {["Why is this the root cause and not a symptom?", "Which lines prove it?", "What should I do first?"].map((q) => (
              <button key={q} className="btn py-1.5 text-xs" onClick={() => onAsk(q)}><Sparkles size={12} />{q}</button>))}
          </div>
        </Card>

        {/* next steps */}
        <Card title="Recommended next steps" icon={<ListChecks size={16} />} subtitle="read-only first · any change reversible and human-approved">
          <ol className="space-y-2.5">
            {(it.next_steps ?? []).map((s: string, k: number) => (
              <motion.li key={k} initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.1 + k * 0.07 }}
                className="flex gap-3 text-sm text-slate-300">
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-accent/15 text-[11px] font-bold text-accent-soft">{k + 1}</span>
                <span className="pt-0.5">{s}</span>
              </motion.li>))}
          </ol>
          <div className="mt-5 rounded-xl border border-line bg-ink-900/50 p-3 text-xs text-slate-500">
            {slo.note}. Excluded: {slo.exclusions.map((e: any) => `${e.id} ${e.removed}`).join(" · ")}.
          </div>
        </Card>
      </div>

      {rep.scores && <Card title="Scores — SLI · SLO · error budget · burn · cosine · correlation" icon={<Gauge size={16} />}
        subtitle="the numbers behind the verdict; mechanism detection uses the rule score, cosine and correlation are supporting signals">
        <BudgetTiles b={rep.scores.budget} />
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <div className="rounded-xl border border-line bg-ink-900/40 p-3">
            <div className="mb-2 text-xs font-semibold text-slate-200">Cosine similarity (mechanism fingerprint ↔ matched lines)</div>
            {rep.scores.mechanisms.map((m: any) => <ScoreBar key={m.mechanism} label={m.title} value={m.cosine}
              highlight={rep.primary?.mechanism === m.mechanism}
              sub={`rule score ${m.rule_score} · ${m.confidence} · ${m.lines_matched} lines${m.shared_terms?.length ? ` · shared: ${m.shared_terms.join(", ")}` : ""}`} />)}
          </div>
          <div className="rounded-xl border border-line bg-ink-900/40 p-3">
            <div className="mb-2 text-xs font-semibold text-slate-200">Correlation (Pearson r: mechanism hits ↔ error timeline)</div>
            {rep.scores.mechanisms.map((m: any) => <ScoreBar key={m.mechanism} signed label={m.title} value={m.pearson_r_with_errors}
              highlight={rep.primary?.mechanism === m.mechanism} sub={m.strength} />)}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {["Explain the SLI, burn, cosine and correlation scores", "Which score made this the root cause?"].map((q) => (
            <button key={q} className="btn py-1.5 text-xs" onClick={() => onAsk(q)}><Sparkles size={12} />{q}</button>))}
        </div>
      </Card>}

      {rep.ml && <Card title="Local ML reading (M2) — ML proposes, rules verify" icon={<Binary size={16} />}
        subtitle={rep.ml.available ? `${rep.ml.model} · reads only lines no rule matched` : rep.ml.note}>
        {rep.ml.available && <div className="grid gap-3 md:grid-cols-3">
          <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
            <div className="label">lines read by ML</div>
            <div className="mt-1 text-xl font-bold text-white">{rep.ml.classified.toLocaleString()}</div>
            <div className="text-slate-500">{rep.ml.unmatched_lines} error/warn lines had no rule match · {rep.ml.distinct_signatures} distinct messages</div>
            <div className="label mt-3">agreement with rules</div>
            <div className="mt-1 text-sm text-slate-200">{rep.ml.agreement_with_rules.rate == null ? "n/a" : `${(rep.ml.agreement_with_rules.rate * 100).toFixed(0)}%`}
              <span className="text-slate-500"> on {rep.ml.agreement_with_rules.checked} rule-matched lines</span></div>
          </div>
          <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
            <div className="label">accepted by the verifier</div>
            {rep.ml.accepted.length ? rep.ml.accepted.map((a: any) => (
              <div key={a.mechanism} className="mt-1.5">
                <div className="font-semibold text-good">✓ {a.mechanism} <span className="font-normal text-slate-400">· {a.count} lines · model score {a.mean_model_score} · {a.confidence}</span></div>
                <div className="flex flex-wrap gap-1 pt-1">{a.lines.slice(0, 8).map((n: number) => <button key={n} className="mono-code" onClick={() => scrollTo(n)}>L{n}</button>)}</div>
              </div>)) : <div className="mt-1 text-slate-500">no ML proposal passed the checks</div>}
          </div>
          <div className="rounded-xl border border-line bg-ink-900/40 p-3 text-xs">
            <div className="label">rejected ({rep.ml.rejected_total})</div>
            {rep.ml.rejected.length ? rep.ml.rejected.slice(0, 6).map((r: any, k: number) => (
              <div key={k} className="mt-1 text-slate-400"><span className="text-sev2">✗ {r.label}</span> L{r.line} — <b className="text-slate-300">{r.guard}</b>: {r.reason}</div>))
              : <div className="mt-1 text-slate-500">nothing rejected</div>}
            <div className="mt-3 text-[11px] text-slate-500">checks: known mechanism · model score ≥ {rep.ml.verifier_rules.min_model_score} · Envoy flag wins · ≥ {rep.ml.verifier_rules.min_agreeing_lines} agreeing lines · ML alone ≤ {rep.ml.verifier_rules.max_confidence}</div>
          </div>
        </div>}
      </Card>}

      {/* timeline */}
      {rep.timeline?.length > 1 && <Timeline data={rep.timeline} onset={rep.onset} />}

      <div className="grid gap-5 xl:grid-cols-[1.35fr_1fr]">
        {/* findings with causal chain */}
        <Card title="Detected failure mechanisms" icon={<Microscope size={16} />} subtitle="ranked; a deeper cause explains the symptoms it produces">
          {rep.findings.length === 0 ? <div className="text-sm text-slate-500">No failure mechanism detected.</div> : (
            <div className="space-y-2.5">
              {rep.findings.map((f: any, k: number) => {
                const root = rep.primary?.mechanism === f.mechanism;
                return (
                  <motion.div key={f.mechanism} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: k * 0.05 }}
                    className={`rounded-xl border p-3.5 ${root ? "border-accent/50 bg-accent/[.07]" : "border-line bg-ink-900/40"} ${f.explained_by ? "ml-6" : ""}`}>
                    <div className="flex flex-wrap items-center gap-2">
                      {root && <span className="chip border-accent/50 bg-accent/15 text-accent-soft">ROOT CAUSE</span>}
                      {f.source === "ml" && <span className="chip border-accent-cyan/50 bg-accent-cyan/10 text-accent-cyan" title="read by the local ML model and accepted by the rule verifier">ML · verified</span>}
                      {f.explained_by && <span className="text-[11px] text-slate-500">↳ symptom of {f.explained_by.replace(/_/g, " ")}</span>}
                      <span className="font-medium text-slate-100">{f.title}</span>
                      <span className={`chip ${LAYER[f.layer] ?? LAYER.unknown}`}>{f.layer}</span>
                      <span className={`ml-auto text-[11px] font-semibold uppercase ${CONF[f.confidence]}`}>{f.confidence}</span>
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-slate-400">
                      {Object.entries(f.signals).map(([s, c]) => <span key={s}>{s} <b className="text-slate-200">×{String(c)}</b></span>)}
                      <span>{Math.round(f.share_of_errors * 100)}% of error lines</span>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1">{f.lines.slice(0, 10).map((n: number) => (
                      <button key={n} onClick={() => scrollTo(n)} className="rounded bg-ink-950/70 px-1.5 py-0.5 font-mono text-[11px] text-slate-400 hover:text-accent-soft">L{n}</button>))}</div>
                  </motion.div>);
              })}
            </div>
          )}
        </Card>

        <Card title="Where the errors are" icon={<Target size={16} />} subtitle="status codes · upstreams · services · routes">
          <Bars title="status codes" data={rep.breakdown.status} tone={(k) => (+k >= 500 ? "bg-sev1" : +k >= 400 ? "bg-sev2" : "bg-accent")} />
          {Object.keys(rep.breakdown.flags).length > 0 && <Bars title="envoy response flags" data={rep.breakdown.flags} />}
          {Object.keys(rep.breakdown.upstreams).length > 0 && <Bars title="errors by upstream" data={rep.breakdown.upstreams} tone={() => "bg-sev1/80"} />}
          {Object.keys(rep.breakdown.services).length > 0 && <Bars title="errors by service" data={rep.breakdown.services} tone={() => "bg-sev2/80"} />}
          {Object.keys(rep.breakdown.paths).length > 0 && <Bars title="errors by route" data={rep.breakdown.paths} tone={() => "bg-sev3/80"} />}
        </Card>
      </div>

      {/* signatures */}
      {rep.signatures.length > 0 && (
        <Card title="Top error signatures" icon={<Binary size={16} />} subtitle="similar lines grouped (ids, numbers and timestamps normalised)">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left"><th className="label pb-2">count</th><th className="label pb-2">level</th><th className="label pb-2">signature</th><th className="label pb-2">first</th></tr></thead>
              <tbody>{rep.signatures.map((e: any) => (
                <tr key={e.signature} className="border-t border-line/50">
                  <td className="py-2 pr-3 font-mono text-slate-200">{e.count}</td>
                  <td className={`pr-3 text-xs font-semibold ${e.level === "WARN" ? "text-sev2" : "text-sev1"}`}>{e.level}</td>
                  <td className="max-w-[720px] truncate pr-3 font-mono text-[12px] text-slate-400" title={e.example}>{e.signature}</td>
                  <td><button className="font-mono text-[11px] text-slate-500 hover:text-accent-soft" onClick={() => scrollTo(e.first_line)}>L{e.first_line}</button></td>
                </tr>))}</tbody>
            </table>
          </div>
        </Card>
      )}

      <LogViewer rep={rep} focus={focus} />
    </motion.div>
  );
}

function Tile({ label, value, hint, bad, good }: { label: string; value: string; hint?: string; bad?: boolean; good?: boolean }) {
  return (
    <div className={`rounded-xl border p-3.5 ${bad ? "border-sev1/40 bg-sev1/[.07]" : good ? "border-good/35 bg-good/[.06]" : "border-line bg-ink-900/50"}`}>
      <div className="label">{label}</div>
      <div className={`mt-1 text-2xl font-extrabold tracking-tight ${bad ? "text-sev1" : good ? "text-good" : "text-white"}`}>{value}</div>
      {hint && <div className="mt-0.5 truncate text-[11px] text-slate-500" title={hint}>{hint}</div>}
    </div>
  );
}

function Bars({ title, data, tone = () => "bg-accent" }: { title: string; data: Record<string, number>; tone?: (k: string) => string }) {
  const max = Math.max(1, ...Object.values(data));
  return (
    <div className="mb-4 last:mb-0">
      <div className="label mb-1.5">{title}</div>
      <div className="space-y-1.5">
        {Object.entries(data).map(([k, v]) => (
          <div key={k} className="flex items-center gap-2 text-[12px]">
            <span className="w-36 truncate font-mono text-slate-300" title={k}>{k}</span>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-ink-950/70">
              <motion.div className={`h-full rounded-full ${tone(k)}`} initial={{ width: 0 }} animate={{ width: `${(v / max) * 100}%` }} transition={{ duration: 0.7 }} />
            </div>
            <span className="w-12 text-right font-mono text-slate-400">{v.toLocaleString()}</span>
          </div>))}
      </div>
    </div>
  );
}

function Timeline({ data, onset }: { data: { t: string; total: number; errors: number; step_min: number }[]; onset: string | null }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 1000, H = 150, P = 4;
  const max = Math.max(1, ...data.map((d) => d.total));
  const bw = (W - P * 2) / data.length;
  const fmt = (t: string) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const onsetIdx = onset ? data.findIndex((d) => d.t === onset) : -1;
  const h = hover != null ? data[hover] : null;
  return (
    <Card title="Error timeline" icon={<Gauge size={16} />} subtitle={`${data[0].step_min}-minute buckets · ${fmt(data[0].t)} → ${fmt(data[data.length - 1].t)}`}
      right={<div className="flex items-center gap-3 text-[11px] text-slate-400">
        <span className="flex items-center gap-1.5"><span className="h-2 w-3 rounded-sm bg-accent/45" />all lines</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-3 rounded-sm bg-sev1" />errors</span>
        {onsetIdx >= 0 && <span className="flex items-center gap-1.5"><span className="h-3 w-px bg-sev2" />onset</span>}</div>}>
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H + 18}`} className="w-full" onMouseLeave={() => setHover(null)}>
          {[0.25, 0.5, 0.75].map((g) => <line key={g} x1={0} x2={W} y1={H * g} y2={H * g} stroke="rgba(255,255,255,.05)" />)}
          {data.map((d, k) => {
            const x = P + k * bw, th = (d.total / max) * (H - 6), eh = (d.errors / max) * (H - 6);
            return (
              <g key={k} onMouseEnter={() => setHover(k)}>
                <rect x={x} y={0} width={bw} height={H} fill="transparent" />
                <rect x={x + 1} y={H - th} width={Math.max(1, bw - 2)} height={th} rx={2} className={hover === k ? "fill-accent/70" : "fill-accent/40"} />
                {d.errors > 0 && <rect x={x + 1} y={H - eh} width={Math.max(1, bw - 2)} height={eh} rx={2} className="fill-sev1" />}
              </g>);
          })}
          {onsetIdx >= 0 && <g><line x1={P + onsetIdx * bw} x2={P + onsetIdx * bw} y1={0} y2={H} stroke="#f0b429" strokeDasharray="4 3" strokeWidth={1.5} />
            <text x={P + onsetIdx * bw + 6} y={12} fill="#f0b429" fontSize={12} fontWeight={600}>onset {fmt(onset!)}</text></g>}
          <line x1={0} x2={W} y1={H} y2={H} stroke="rgba(255,255,255,.12)" />
          <text x={P} y={H + 14} fill="#64748b" fontSize={11}>{fmt(data[0].t)}</text>
          <text x={W - P} y={H + 14} fill="#64748b" fontSize={11} textAnchor="end">{fmt(data[data.length - 1].t)}</text>
        </svg>
        {h && hover != null && (
          <div className="pointer-events-none absolute top-0 rounded-lg border border-line bg-ink-900/95 px-3 py-2 text-xs shadow-card"
            style={{ left: `min(calc(${((hover + 0.5) / data.length) * 100}% + 8px), calc(100% - 170px))` }}>
            <div className="font-semibold text-white">{fmt(h.t)}</div>
            <div className="text-slate-400">{h.total.toLocaleString()} lines · <span className="text-sev1">{h.errors.toLocaleString()} errors</span></div>
            <div className="text-slate-500">{h.total ? ((h.errors / h.total) * 100).toFixed(1) : 0}% error lines</div>
          </div>)}
      </div>
    </Card>
  );
}

function LogViewer({ rep, focus }: { rep: any; focus: number | null }) {
  const [q, setQ] = useState("");
  const [mode, setMode] = useState<"evidence" | "errors">("evidence");
  const rows = useMemo(() => {
    const base: { n: number; level: string; raw: string }[] = mode === "evidence" ? rep.sample : rep.error_lines;
    const extra = focus != null && !base.some((r) => r.n === focus) ? rep.error_lines.filter((r: any) => r.n === focus) : [];
    const all = [...base, ...extra].sort((a, b) => a.n - b.n);
    return q ? all.filter((r) => r.raw.toLowerCase().includes(q.toLowerCase())) : all;
  }, [rep, mode, q, focus]);
  useEffect(() => { if (focus != null) setTimeout(() => document.getElementById(`L${focus}`)?.scrollIntoView({ behavior: "smooth", block: "center" }), 50); }, [focus]);
  const lv = (l: string) => (l === "ERROR" || l === "FATAL" ? "text-sev1" : l === "WARN" ? "text-sev2" : "text-slate-500");
  return (
    <Card title="Log lines" icon={<FileText size={16} />} subtitle="the exact lines behind every finding — numbers match the uploaded file" hover={false}
      right={<div className="flex items-center gap-2">
        <div className="seg"><button data-on={mode === "evidence"} onClick={() => setMode("evidence")}>evidence ({rep.sample.length})</button>
          <button data-on={mode === "errors"} onClick={() => setMode("errors")}>all errors ({rep.error_lines.length})</button></div>
        <input className="input w-48 py-1.5 text-xs" placeholder="filter…" value={q} onChange={(e) => setQ(e.target.value)} /></div>}>
      <div className="max-h-[420px] overflow-auto rounded-xl border border-line bg-ink-950/80 py-2 font-mono text-[12px] leading-6">
        {rows.length === 0 && <div className="px-4 text-slate-600">no lines</div>}
        {rows.map((r) => (
          <div key={r.n} id={`L${r.n}`} className={`flex gap-3 px-3 transition-colors ${focus === r.n ? "bg-accent/20" : "hover:bg-white/[.03]"}`}>
            <span className="w-14 shrink-0 select-none text-right text-slate-600">{r.n}</span>
            <span className={`w-11 shrink-0 font-semibold ${lv(r.level)}`}>{r.level}</span>
            <span className="whitespace-pre text-slate-300">{r.raw}</span>
          </div>))}
      </div>
    </Card>
  );
}

import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  BrainCircuit, CheckCircle2, ChevronRight, Database, ExternalLink, Gauge, GitCommitHorizontal, Link2, Pause,
  Play, PlayCircle, RotateCcw, ShieldCheck, SkipForward, Sparkles, Target, Terminal, Wrench, XCircle,
} from "lucide-react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { useApp } from "../store";
import type { Incident } from "../types";
import { CountUp, PageHeader, SevChip, StatusTag, WORKFLOW, WorkflowRail, pct, useToast } from "../ui";

type Tone = "info" | "ok" | "warn" | "bad";
type LogLine = { t: string; stage: string; text: string; tone: Tone };
const ICONS = [Database, Gauge, Link2, Target, ShieldCheck, Wrench, CheckCircle2, BrainCircuit];
const DESCR = [
  "Proxy metrics, traces and logs arrive through the OpenTelemetry Collector.",
  "Compute the honest user-visible error rate: exclude canary, mesh-rejected and retried traffic.",
  "Join traces, logs and metrics so every claim points at a real record.",
  "Find the change that explains the failure mechanism — or decline with what is missing.",
  "Score severity and run the safety chain: recency hold, self-heal ownership, reversibility, autonomy.",
  "Execute the smallest safe action with an idempotency key — only after the chain allows it.",
  "Confirm recovery: the cause is gone AND the user-visible symptom is gone.",
  "Close only after a human confirms; the full trajectory stays in the audit trail.",
];

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const stamp = () => new Date().toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" });

export default function Simulator() {
  const { user } = useAuth();
  const toast = useToast();
  const { catalog, refresh, openIncident, openChat } = useApp();
  const [sel, setSel] = useState("A");
  const [stage, setStage] = useState(-1);          // current stage being shown
  const [done, setDone] = useState(0);              // stages completed
  const [failedAt, setFailedAt] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [finished, setFinished] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [autoAct, setAutoAct] = useState(true);
  const [inc, setInc] = useState<Incident | null>(null);
  const [log, setLog] = useState<LogLine[]>([]);
  const [tick, setTick] = useState(0);
  const incRef = useRef<Incident | null>(null);
  const busy = useRef(false);
  const logEnd = useRef<HTMLDivElement>(null);

  useEffect(() => { logEnd.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [log.length]);
  const say = (s: number, text: string, tone: Tone = "info") =>
    setLog((l) => [...l, { t: stamp(), stage: WORKFLOW[s], text, tone }]);
  const set = (i: Incident) => { incRef.current = i; setInc(i); };
  const canAct = can(user?.role, "approve");

  const reset = () => {
    setStage(-1); setDone(0); setFailedAt(null); setPlaying(false); setFinished(false);
    setInc(null); incRef.current = null; setLog([]);
  };

  /** Run one stage; returns false if the run must stop here. */
  const runStage = async (k: number): Promise<boolean> => {
    setStage(k);
    const pace = (ms: number) => sleep(ms / speed);
    await pace(500);
    let i = incRef.current;
    try {
      switch (k) {
        case 0: {
          say(0, `Replaying scenario ${sel} — "${catalog.find((c) => c.id === sel)?.title}" through the Collector…`);
          i = await api.ingest(sel); set(await api.getIncident(i.id)); i = incRef.current!;
          say(0, `${i.indicator.raw_total.toLocaleString()} requests ingested for ${i.service}; incident ${i.id} opened`, "ok");
          break;
        }
        case 1: {
          say(1, `Dashboard error rate ${pct(i!.indicator.raw_error_rate)} → user-visible ${pct(i!.indicator.user_error_rate)}`);
          i!.indicator.exclusions.filter((e) => e.removed).forEach((e) => say(1, `excluded ${e.id}: ${e.removed.toLocaleString()} requests (${e.removed_errors.toLocaleString()} errors)`));
          say(1, `burn rate ${i!.indicator.burn_rate}× vs page threshold ${i!.indicator.page_threshold}× → ${i!.indicator.pages ? "PAGES" : "does not page"}`, i!.indicator.pages ? "bad" : "ok");
          break;
        }
        case 2: {
          const kinds = i!.attribution.evidence.reduce<Record<string, number>>((m, e) => ({ ...m, [e.kind]: (m[e.kind] ?? 0) + 1 }), {});
          say(2, Object.keys(kinds).length ? `linked evidence: ${Object.entries(kinds).map(([k, n]) => `${n} ${k}`).join(", ")}` : "no change event lines up with the observed mechanism", Object.keys(kinds).length ? "ok" : "warn");
          break;
        }
        case 3: {
          const a = i!.attribution;
          if (a.attributed) {
            say(3, `cause: ${a.object_kind}/${a.object_name} ${a.field} ${a.previous_value} → ${a.current_value}`, "ok");
            say(3, `commit ${a.change_event} by ${a.author} · confidence ${a.confidence}`);
            a.ruled_out.slice(0, 2).forEach((r) => say(3, `ruled out: ${r}`));
          } else {
            say(3, `declined: ${a.decline_reason}`, "warn");
            a.missing_evidence.forEach((m) => say(3, `missing: ${m}`, "warn"));
          }
          say(3, `AI (${i!.reasoning?.adapter}): ${i!.narrative.slice(0, 180)}${i!.narrative.length > 180 ? "…" : ""}`);
          break;
        }
        case 4: {
          say(4, `severity ${i!.severity}: ${i!.severity_reason}`, i!.severity === "SEV-1" ? "bad" : "warn");
          for (const g of i!.plan.guard_trail) { await pace(260); say(4, `${g.passed ? "✓" : "✗"} ${g.guard} — ${g.reason}`, g.passed ? "ok" : "bad"); }
          say(4, `decision: ${i!.plan.disposition.replace(/_/g, " ")} — ${i!.plan.disposition_reason}`);
          break;
        }
        case 5: {
          if (i!.status === "ESCALATED") {
            say(5, "no safe automatic action — escalated to a human with the full evidence", "bad");
            setFailedAt(5); return false;
          }
          if (i!.status === "AWAITING_APPROVAL") {
            if (!autoAct || !canAct) {
              say(5, canAct ? "paused: waiting for operator approval (auto-approve is off)" : "paused: your role cannot approve — an SRE must approve", "warn");
              setFailedAt(5); return false;
            }
            say(5, `operator ${user?.username} approves ${i!.plan.actions[0].action}`);
            set(await api.approve(i!.id)); i = incRef.current;
          }
          if (incRef.current!.status === "EXECUTING") {
            if (!can(user?.role, "execute")) { say(5, "paused: your role cannot execute", "warn"); setFailedAt(5); return false; }
            await pace(400);
            set(await api.execute(i!.id)); i = incRef.current;
            say(5, `executed ${i!.plan.actions[0].action} (${i!.plan.actions[0].ladder_level}, idempotency key exec-${i!.id})`, "ok");
          }
          break;
        }
        case 6: {
          set(await api.verify(i!.id)); i = incRef.current;
          const ok = !!i!.recovery?.verified;
          say(6, ok ? `recovery verified (${i!.recovery?.method}) — cause removed and symptom cleared` : "recovery NOT verified — keeping the incident open", ok ? "ok" : "bad");
          if (!ok) { setFailedAt(6); return false; }
          break;
        }
        case 7: {
          if (!can(user?.role, "close")) { say(7, "verified — waiting for a human with close permission", "warn"); return false; }
          await api.close(i!.id); set(await api.getIncident(i!.id)); i = incRef.current;
          say(7, `${i!.id} RESOLVED · ${i!.history?.length ?? 0} audit events recorded`, "ok");
          break;
        }
      }
    } catch (e: any) {
      say(k, `error: ${e.message}`, "bad"); setFailedAt(k); return false;
    }
    setDone(k + 1);
    await pace(700);
    return true;
  };

  // drive the stages while playing
  useEffect(() => {
    if (!playing || busy.current || finished) return;
    busy.current = true;
    (async () => {
      const next = done;
      const ok = next < WORKFLOW.length ? await runStage(next) : false;
      busy.current = false;
      setTick((t) => t + 1);  // re-arm the driver once the stage has fully finished
      if (!ok || next + 1 >= WORKFLOW.length) {
        setPlaying(false); setFinished(true); refresh();
        if (ok) toast("ok", "Simulation complete — incident resolved");
      }
    })();
  }, [playing, done, finished, tick]);

  const start = () => { if (finished || stage === -1) { reset(); setTimeout(() => setPlaying(true), 50); } else setPlaying(true); };
  const step = async () => {
    if (busy.current || finished) return;
    busy.current = true;
    const ok = await runStage(done);
    busy.current = false;
    if (!ok || done + 1 >= WORKFLOW.length) { setFinished(true); refresh(); }
  };

  const partI = catalog.filter((c) => c.part === "I");
  const Icon = ICONS[Math.max(0, stage)];

  return (
    <div className="mx-auto max-w-[1400px] p-6">
      <PageHeader icon={<PlayCircle size={20} />} title="Demo simulator"
        subtitle="Pick a scenario and watch the platform run the full Collect → Learn workflow against the live backend" />

      {/* scenario picker */}
      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        {partI.map((c, k) => (
          <motion.button key={c.id} onClick={() => { if (!playing) { setSel(c.id); reset(); } }} disabled={playing}
            initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: k * 0.04 }} whileHover={{ y: -2 }}
            className={`card card-hover flex items-center gap-3 p-3.5 text-left disabled:opacity-60 ${sel === c.id ? "border-accent/70 bg-accent/10 shadow-glow" : ""}`}>
            <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl text-base font-extrabold ${sel === c.id ? "bg-accent-grad text-white" : "bg-ink-700 text-slate-300"}`}>{c.id}</span>
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-slate-100">{c.title}</div>
              <div className="text-[11px] text-slate-500">Scenario {c.id}</div>
            </div>
            {sel === c.id && <ChevronRight size={16} className="ml-auto text-accent-soft" />}
          </motion.button>
        ))}
      </div>

      {/* controls */}
      <div className="card mt-5 flex flex-wrap items-center gap-3 py-3.5">
        {!playing ? (
          <button className="btn btn-primary sheen-hover px-5" onClick={start}><Play size={15} /> {finished || stage === -1 ? `Run scenario ${sel}` : "Resume"}</button>
        ) : (
          <button className="btn px-5" onClick={() => setPlaying(false)}><Pause size={15} /> Pause</button>
        )}
        <button className="btn" onClick={step} disabled={playing || finished}><SkipForward size={15} /> Step</button>
        <button className="btn" onClick={reset} disabled={playing}><RotateCcw size={15} /> Reset</button>
        <div className="mx-2 h-6 w-px bg-line" />
        <span className="label">speed</span>
        <div className="seg">{[0.5, 1, 2, 4].map((v) => <button key={v} data-on={speed === v} onClick={() => setSpeed(v)}>{v}×</button>)}</div>
        <label className="ml-2 flex cursor-pointer items-center gap-2 text-sm text-slate-300">
          <input type="checkbox" className="accent-emerald-500" checked={autoAct} onChange={(e) => setAutoAct(e.target.checked)} />
          act as operator (approve / execute / verify / close)
        </label>
        {!canAct && <span className="text-xs text-sev2">viewer role: the run will stop at approval</span>}
        <div className="ml-auto flex items-center gap-2 text-xs text-slate-500">
          {playing && <span className="flex items-center gap-1.5 text-accent-soft"><span className="h-1.5 w-1.5 rounded-full bg-accent-soft animate-pulse2" /> running</span>}
          {finished && <span className={failedAt != null ? "text-sev2" : "text-good"}>{failedAt != null ? `stopped at ${WORKFLOW[failedAt]}` : "completed"}</span>}
        </div>
      </div>

      {/* workflow rail */}
      <div className="card mt-5 overflow-hidden px-8 py-6">
        <div className="pointer-events-none absolute inset-0 grid-bg opacity-40" />
        <div className="relative"><WorkflowRail active={stage} done={done} failedAt={failedAt} /></div>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.25fr_1fr]">
        {/* stage spotlight */}
        <div className="card min-h-[380px] overflow-hidden">
          <AnimatePresence mode="wait">
            {stage === -1 ? (
              <motion.div key="idle" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex h-full min-h-[340px] flex-col items-center justify-center gap-4 text-center">
                <motion.div className="grid h-20 w-20 place-items-center rounded-3xl bg-accent-grad text-white shadow-glow" animate={{ y: [0, -8, 0] }} transition={{ repeat: Infinity, duration: 3 }}>
                  <PlayCircle size={36} />
                </motion.div>
                <div>
                  <div className="text-lg font-bold text-white">Scenario {sel} · {catalog.find((c) => c.id === sel)?.title}</div>
                  <div className="mt-1 max-w-md text-sm text-slate-500">Press <b className="text-slate-300">Run</b> to stream it through all eight stages. Every number on screen comes from the real backend.</div>
                </div>
              </motion.div>
            ) : (
              <motion.div key={stage} initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -20 }} transition={{ duration: 0.35 }}>
                <div className="flex items-center gap-3">
                  <div className={`grid h-12 w-12 place-items-center rounded-2xl ${failedAt === stage ? "bg-sev1/15 text-sev1" : "bg-accent/15 text-accent-soft"}`}><Icon size={22} /></div>
                  <div>
                    <div className="label">stage {stage + 1} of 8</div>
                    <div className="text-xl font-bold text-white">{WORKFLOW[stage]}</div>
                  </div>
                  {inc && <div className="ml-auto flex items-center gap-2"><SevChip s={inc.severity} /><StatusTag s={inc.status} /></div>}
                </div>
                <p className="mt-2 text-sm text-slate-400">{DESCR[stage]}</p>
                <div className="mt-5"><Spotlight stage={stage} inc={inc} /></div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* event stream */}
        <div className="card flex min-h-[380px] flex-col p-0">
          <div className="flex items-center gap-2 border-b border-line/70 px-4 py-3 text-sm font-semibold text-slate-200">
            <Terminal size={15} className="text-accent-soft" /> Live event stream
            <span className="ml-auto text-[11px] font-normal text-slate-500">{log.length} events</span>
          </div>
          <div className="max-h-[420px] min-h-0 flex-1 space-y-1 overflow-y-auto bg-ink-950/60 p-3 font-mono text-[11.5px]">
            {log.length === 0 && <div className="p-4 text-center text-slate-600">waiting for the run…</div>}
            {log.map((l, k) => (
              <motion.div key={k} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} className="flex gap-2 leading-relaxed">
                <span className="shrink-0 text-slate-600">{l.t}</span>
                <span className="w-20 shrink-0 text-accent-soft">[{l.stage}]</span>
                <span className={l.tone === "ok" ? "text-good" : l.tone === "bad" ? "text-sev1" : l.tone === "warn" ? "text-sev2" : "text-slate-300"}>{l.text}</span>
              </motion.div>
            ))}
            <div ref={logEnd} />
          </div>
        </div>
      </div>

      <AnimatePresence>
        {finished && inc && (
          <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className={`mt-5 flex flex-wrap items-center gap-4 rounded-2xl border p-5 ${failedAt == null ? "border-good/30 bg-good/5" : "border-sev2/30 bg-sev2/5"}`}>
            {failedAt == null ? <CheckCircle2 className="text-good" size={28} /> : <XCircle className="text-sev2" size={28} />}
            <div className="flex-1">
              <div className="font-bold text-white">{failedAt == null ? `${inc.id} resolved end-to-end` : `${inc.id} stopped safely at ${WORKFLOW[failedAt]}`}</div>
              <div className="text-sm text-slate-400">{failedAt == null ? "Detected, attributed, approved, remediated, verified and closed — with every step in the audit trail."
                : "The platform refused to act on its own — exactly what the safety chain is for. Ask the AI why."}</div>
            </div>
            <button className="btn" onClick={() => openIncident(inc.id)}><ExternalLink size={15} /> Open incident</button>
            <button className="btn btn-primary sheen-hover" onClick={() => openChat(inc.id, failedAt == null ? "Walk me through how this incident was resolved, step by step." : "Why did the platform stop here instead of fixing it automatically?")}>
              <Sparkles size={15} /> Ask AI why
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function Spotlight({ stage, inc }: { stage: number; inc: Incident | null }) {
  if (!inc) return <div className="flex items-center gap-2 text-sm text-slate-500"><span className="h-2 w-2 rounded-full bg-accent-soft animate-pulse2" /> collecting signals…</div>;
  const ind = inc.indicator, a = inc.attribution, pl = inc.plan;
  const box = "rounded-xl border border-line bg-ink-900/60 p-4";
  switch (stage) {
    case 0: return (
      <div className="grid grid-cols-3 gap-3">
        {[["requests", ind.raw_total], ["errors (raw)", ind.raw_errors], ["evidence records", a.evidence.length]].map(([l, v], k) => (
          <motion.div key={l as string} className={box} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: k * 0.1 }}>
            <div className="label">{l}</div><div className="mt-1 text-2xl font-extrabold text-white"><CountUp value={v as number} /></div>
          </motion.div>
        ))}
      </div>
    );
    case 1: return (
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div className={box}><div className="label">dashboard says</div><div className="mt-1 text-3xl font-extrabold text-slate-400"><CountUp value={ind.raw_error_rate * 100} decimals={2} suffix="%" /></div></div>
          <div className={`${box} ${ind.pages ? "border-sev1/40" : "border-good/40"}`}><div className="label">users actually see</div>
            <div className={`mt-1 text-3xl font-extrabold ${ind.pages ? "text-sev1" : "text-good"}`}><CountUp value={ind.user_error_rate * 100} decimals={ind.user_error_rate < 0.01 ? 3 : 2} suffix="%" /></div></div>
        </div>
        <div className={box}>
          <div className="flex justify-between text-xs"><span className="label">burn rate</span><span className="font-mono text-slate-200">{ind.burn_rate}× · page at {ind.page_threshold}×</span></div>
          <div className="relative mt-2 h-3 rounded-full bg-ink-950">
            <motion.div className={`h-full rounded-full ${ind.pages ? "bg-sev1" : "bg-good"}`} initial={{ width: 0 }} animate={{ width: `${Math.min(100, (ind.burn_rate / (ind.page_threshold * 1.2)) * 100)}%` }} transition={{ duration: 1.1 }} />
            <div className="absolute -top-1 bottom-[-4px] w-0.5 bg-slate-300" style={{ left: `${100 / 1.2}%` }} />
          </div>
        </div>
      </div>
    );
    case 2: return (
      <div className="space-y-2">
        {a.evidence.length === 0 && <div className="text-sm text-sev2">No record links a change to this failure mechanism.</div>}
        {a.evidence.map((e, k) => (
          <motion.div key={k} className="flex items-start gap-3 rounded-lg border border-line bg-ink-900/60 px-3 py-2" initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: k * 0.12 }}>
            <span className="chip border-accent/30 bg-accent/10 uppercase text-accent-soft">{e.kind}</span>
            <div className="min-w-0 text-xs"><code className="mono-code">{e.ref}</code><div className="mt-0.5 truncate text-slate-400">{e.detail}</div></div>
          </motion.div>
        ))}
      </div>
    );
    case 3: return a.attributed ? (
      <div className="space-y-3">
        <div className={box}>
          <div className="flex items-center gap-2 text-sm"><GitCommitHorizontal size={16} className="text-accent-soft" /><code className="mono-code">{a.object_kind}/{a.object_name}</code></div>
          <div className="mt-2 break-all font-mono text-xs text-slate-500">{a.field}</div>
          <div className="mt-2 flex items-center gap-3 text-2xl font-extrabold">
            <span className="text-slate-500 line-through">{a.previous_value}</span><span className="text-slate-600">→</span>
            <motion.span className="text-sev1" initial={{ scale: 1.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", delay: 0.2 }}>{a.current_value}</motion.span>
          </div>
          <div className="mt-2 text-xs text-slate-500">{a.change_event} · {a.author}</div>
        </div>
        <div className="rounded-xl border border-accent/25 bg-accent/5 p-3 text-sm leading-relaxed text-slate-300"><BrainCircuit size={14} className="mr-1 inline text-accent-soft" />{inc.narrative}</div>
      </div>
    ) : (
      <div className="space-y-3">
        <div className="rounded-xl border border-sev2/30 bg-sev2/5 p-4 text-sm text-sev2">Declined: {a.decline_reason}</div>
        {a.missing_evidence.map((m, k) => <div key={k} className="text-xs text-slate-400">• missing: {m}</div>)}
        <div className="rounded-xl border border-accent/25 bg-accent/5 p-3 text-sm text-slate-300">{inc.narrative}</div>
      </div>
    );
    case 4: return (
      <div className="space-y-1.5">
        {pl.guard_trail.map((g, k) => (
          <motion.div key={k} className={`flex items-center gap-2 rounded-lg px-3 py-2 text-xs ${g.passed ? "bg-good/5" : "bg-sev1/10"}`}
            initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: k * 0.18 }}>
            {g.passed ? <CheckCircle2 size={15} className="text-good" /> : <XCircle size={15} className="text-sev1" />}
            <b className="text-slate-200">{g.guard}</b><span className="truncate text-slate-500">{g.reason}</span>
          </motion.div>
        ))}
        <motion.div className="mt-2 rounded-lg border border-line bg-ink-900/60 px-3 py-2 text-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: pl.guard_trail.length * 0.18 }}>
          decision: <b className="text-white">{pl.disposition.replace(/_/g, " ")}</b> <span className="text-slate-500">— {pl.disposition_reason}</span>
        </motion.div>
      </div>
    );
    case 5: return (
      <div className={box}>
        <div className="label">action</div>
        <div className="mt-1 flex items-center gap-2"><code className="mono-code text-base">{pl.actions[0].action}</code><span className="chip border-line text-slate-400">{pl.actions[0].ladder_level}</span></div>
        <p className="mt-2 text-sm text-slate-400">{pl.actions[0].rationale}</p>
        <div className="mt-3"><StatusTag s={inc.status} /></div>
      </div>
    );
    case 6: return (
      <div className={`${box} flex items-center gap-4`}>
        {inc.recovery?.verified ? <CheckCircle2 size={40} className="text-good" /> : <motion.div className="h-10 w-10 rounded-full border-4 border-accent/30 border-t-accent" animate={{ rotate: 360 }} transition={{ repeat: Infinity, duration: 0.9, ease: "linear" }} />}
        <div><div className="font-bold text-white">{inc.recovery?.verified ? "Recovery verified" : "Verifying…"}</div><div className="text-sm text-slate-500">{inc.recovery?.method ?? "cause + symptom check"}</div></div>
      </div>
    );
    default: return (
      <div className="space-y-1.5">
        {(inc.history ?? []).slice(-8).map((h, k) => (
          <motion.div key={k} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: k * 0.06 }} className="flex gap-2 text-xs">
            <span className="w-40 shrink-0 font-semibold text-accent-soft">{h.event_type.replace(/_/g, " ")}</span>
            <span className="text-slate-500">{h.note}</span>
          </motion.div>
        ))}
      </div>
    );
  }
}

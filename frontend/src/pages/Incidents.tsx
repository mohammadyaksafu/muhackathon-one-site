import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  BrainCircuit, CheckCircle2, CircleSlash, Crosshair, Gauge, GitMerge, History, Inbox, MessageSquareText, Pencil, RotateCcw,
  Hand, Play, Search, ShieldCheck, Siren, Target, ThumbsDown, ThumbsUp, Timer, Undo2, XCircle, Zap,
} from "lucide-react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { useApp } from "../store";
import type { Incident } from "../types";
import { ScoresPanel } from "../components/Scores";
import { AiAtWork } from "../components/AiAtWork";
import { BurnMeter, Card, CountUp, SevChip, Spinner, StatusTag, WorkflowRail, pct, useToast } from "../ui";
import { useT } from "../i18n";
import { Bot } from "lucide-react";

export function stageOf(status: string): { active: number; done: number; failedAt: number | null } {
  switch (status) {
    case "RESOLVED": return { active: 8, done: 8, failedAt: null };
    case "VERIFYING": return { active: 6, done: 6, failedAt: null };
    case "EXECUTING": return { active: 5, done: 5, failedAt: null };
    case "AWAITING_APPROVAL": return { active: 5, done: 5, failedAt: null };
    case "ESCALATED": return { active: 5, done: 5, failedAt: 5 };
    default: return { active: 4, done: 4, failedAt: null };
  }
}

const FILTERS = ["all", "open", "SEV-1", "awaiting", "escalated", "resolved"] as const;

export default function Incidents() {
  const { user } = useAuth();
  const toast = useToast();
  const { incidents, refresh, selected, openIncident, catalog, openChat } = useApp();
  const [inc, setInc] = useState<Incident | null>(null);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState<string>("");
  const [newRun, setNewRun] = useState(false);
  const t = useT();

  useEffect(() => {
    if (selected) api.getIncident(selected).then(setInc).catch((e) => toast("err", e.message));
    else setInc(null);
  }, [selected]);

  // R17: while the action waits in the outbox, follow it until the worker applies it
  const queued = ["pending", "running"].includes(inc?.outbox?.status ?? "");
  useEffect(() => {
    if (!queued || !inc) return;
    const t = setInterval(() => api.getIncident(inc.id).then((u) => { setInc(u); if (!["pending", "running"].includes(u.outbox?.status ?? "")) refresh(); }).catch(() => {}), 2000);
    return () => clearInterval(t);
  }, [queued, inc?.id]);

  const act = async (fn: () => Promise<Incident>, ok?: string) => {
    try { const u = await fn(); if (u?.id) { setInc(await api.getIncident(u.id)); openIncident(u.id); } await refresh(); if (ok) toast("ok", ok); }
    catch (e: any) { toast("err", `${e.status || ""} ${e.message}`); }
  };
  const seed = async (s: string) => {
    setBusy(s);
    await act(() => api.ingest(s, newRun), newRun ? `Scenario ${s} replayed as a new incident` : `Seeded scenario ${s}`);
    setBusy("");
  };

  const list = useMemo(() => incidents.filter((i) => {
    if (filter === "open" && i.status === "RESOLVED") return false;
    if (filter === "SEV-1" && i.severity !== "SEV-1") return false;
    if (filter === "awaiting" && i.status !== "AWAITING_APPROVAL") return false;
    if (filter === "escalated" && i.status !== "ESCALATED") return false;
    if (filter === "resolved" && i.status !== "RESOLVED") return false;
    const t = `${i.id} ${i.title} ${i.service}`.toLowerCase();
    return !q || t.includes(q.toLowerCase());
  }), [incidents, filter, q]);

  const partI = catalog.filter((c) => c.part === "I");

  return (
    <div className="grid h-full min-h-0 grid-cols-[360px_1fr]">
      <aside className="flex min-h-0 flex-col border-r border-line/70 bg-ink-900/40">
        <div className="space-y-3 border-b border-line/70 p-4">
          <div className="flex items-center justify-between">
            <div className="label">{t("Seed a scenario")}</div>
            {can(user?.role, "reset") && (
              <div className="flex items-center gap-3">
                <button className="flex items-center gap-1 text-[11px] text-slate-500 hover:text-accent-soft"
                  title={t("Wipe and re-seed the demo board (INC-A closed, INC-B auto-fixed, the rest open)")}
                  onClick={() => act(async () => { await api.resetDemo(); openIncident(null); return undefined as any; }, t("Demo board re-seeded"))}>
                  <RotateCcw size={12} /> {t("reset demo")}
                </button>
                <button className="flex items-center gap-1 text-[11px] text-slate-500 hover:text-sev1"
                  onClick={() => act(async () => { await api.reset(); openIncident(null); return undefined as any; }, "All data reset")}>
                  <RotateCcw size={12} /> {t("reset all")}
                </button>
              </div>
            )}
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            {partI.map((s, k) => (
              <motion.button key={s.id} whileTap={{ scale: 0.96 }} whileHover={{ y: -1 }}
                initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: k * 0.03 }}
                disabled={!can(user?.role, "seed") || !!busy} onClick={() => seed(s.id)} title={`Seed scenario ${s.id}: ${s.title}`}
                className="group flex items-center gap-2 rounded-lg border border-line bg-ink-800/70 px-2 py-1.5 text-left transition hover:border-accent-soft/60 disabled:opacity-40">
                <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-md text-xs font-bold ${busy === s.id ? "bg-accent text-white animate-pulse2" : "bg-accent/15 text-accent-soft"}`}>{s.id}</span>
                <span className="truncate text-[11.5px] leading-tight text-slate-300 group-hover:text-white">{s.title}</span>
              </motion.button>
            ))}
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-[11px] text-slate-400"
            title={t("Off: re-seeding replaces INC-A. On: every replay is recorded as its own incident (INC-A-…)")}>
            <input type="checkbox" className="h-3.5 w-3.5 accent-emerald-600" checked={newRun} onChange={(e) => setNewRun(e.target.checked)} />
            {t("New incident per replay")}
          </label>
          <div className="relative">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
            <input className="input py-2 pl-9" placeholder={t("Search incidents…")} value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <div className="flex flex-wrap gap-1">
            {FILTERS.map((f) => (
              <button key={f} onClick={() => setFilter(f)}
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium capitalize transition ${filter === f ? "bg-accent/20 text-accent-soft ring-1 ring-accent/30" : "text-slate-500 hover:text-slate-200"}`}>{t(f)}</button>
            ))}
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-auto p-3">
          <AnimatePresence>
            {list.map((i, k) => (
              <motion.button key={i.id} onClick={() => openIncident(i.id)} layout
                initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -12 }}
                transition={{ delay: k * 0.025 }} whileHover={{ x: 3 }}
                className={`relative mb-2 block w-full overflow-hidden rounded-xl border p-3.5 text-left transition
                  ${i.id === selected ? "border-accent/60 bg-accent/[.07] shadow-glow" : "border-line bg-ink-800/50 hover:border-accent-soft/50"}`}>
                <span className={`absolute left-0 top-0 h-full w-1 ${i.severity === "SEV-1" ? "bg-sev1" : i.severity === "SEV-2" ? "bg-sev2" : "bg-sev3"}`} />
                <div className="flex items-center justify-between pl-1.5">
                  <b className="text-sm text-slate-100">{i.id}</b><SevChip s={i.severity} />
                </div>
                <div className="truncate pl-1.5 text-[13px] text-slate-300">{i.title}</div>
                <div className="mt-1.5 flex items-center justify-between pl-1.5">
                  <StatusTag s={i.status} />
                  <span className="font-mono text-[11px] text-slate-500">{pct(i.indicator.user_error_rate)} · {i.indicator.burn_rate}×</span>
                </div>
              </motion.button>
            ))}
          </AnimatePresence>
          {list.length === 0 && (
            <div className="flex flex-col items-center gap-2 p-8 text-center text-sm text-slate-600">
              <Inbox size={28} /> {incidents.length ? "No incidents match this filter." : "No incidents yet. Seed a scenario above."}
            </div>
          )}
        </div>
      </aside>

      <section className="min-h-0 overflow-auto p-6">
        <AnimatePresence mode="wait">
          {!inc ? (
            <motion.div key="empty" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              className="flex h-full flex-col items-center justify-center gap-3 text-slate-500">
              <div className="grid h-16 w-16 place-items-center rounded-2xl bg-ink-800 ring-1 ring-line"><Crosshair size={28} /></div>
              <div className="text-sm">Select an incident to inspect the full evidence chain</div>
            </motion.div>
          ) : (
            <motion.div key={inc.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <Detail inc={inc} role={user?.role} act={act} onAsk={(seed) => openChat(inc.id, seed)} />
            </motion.div>
          )}
        </AnimatePresence>
      </section>
    </div>
  );
}

export function Detail({ inc, role, act, onAsk }: {
  inc: Incident; role?: string; act: (fn: () => Promise<Incident>, ok?: string) => void; onAsk: (seed?: string) => void;
}) {
  const ind = inc.indicator, at = inc.attribution, bl = inc.blast, pl = inc.plan;
  const verified = !!inc.recovery?.verified;
  const [editing, setEditing] = useState(false);
  const [editAction, setEditAction] = useState("fall_back");
  const [editNote, setEditNote] = useState("");
  const ob = inc.outbox;
  const rem = inc.remediation;
  const st = stageOf(inc.status);
  const [scores, setScores] = useState<any>(null);
  const t = useT();
  useEffect(() => { api.incidentScores(inc.id).then(setScores).catch(() => setScores(null)); }, [inc.id, inc.status, inc.learning?.samples]);
  return (
    <div className="mx-auto max-w-5xl space-y-4">
      {/* hero */}
      <motion.div className="card overflow-hidden" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
        <div className={`pointer-events-none absolute inset-x-0 top-0 h-1 ${inc.severity === "SEV-1" ? "bg-sev1" : inc.severity === "SEV-2" ? "bg-sev2" : "bg-sev3"}`} />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold tracking-tight text-white">{inc.id}</h1>
              <SevChip s={inc.severity} /><StatusTag s={inc.status} />
            </div>
            <div className="mt-1 text-lg text-slate-300">{inc.title}</div>
            <div className="mt-0.5 text-xs text-slate-500">service <b className="text-slate-300">{inc.service}</b> · scenario {inc.scenario}</div>
          </div>
          <div className="flex gap-2">
            <button className="btn" onClick={() => onAsk("Explain this incident: what broke, why, and what happens next?")}><MessageSquareText size={15} /> {t("Explain")}</button>
            <button className="btn btn-primary sheen-hover" onClick={() => onAsk()}><BrainCircuit size={15} /> {t("Ask AI")}</button>
          </div>
        </div>
        <div className="mt-6"><WorkflowRail {...st} /></div>
      </motion.div>

      {/* AI reasoning */}
      <Card title="AI Reasoning" subtitle="LLM narrative over the computed evidence — guardrails enforced in code" icon={<BrainCircuit size={16} />} i={1}
        right={<span className="chip border-accent/30 bg-accent/10 text-accent-soft">{inc.reasoning?.adapter}{inc.reasoning?.injection_flagged ? " · ⚠ injection flagged" : ""}</span>}>
        <p className="text-[15px] leading-relaxed text-slate-200">{inc.narrative}</p>
        {inc.reasoning?.abstain && <p className="mt-3 rounded-lg border border-sev2/30 bg-sev2/10 px-3 py-2 text-xs text-sev2">⚠ Low confidence — routed to manual review (input preserved)</p>}
      </Card>

      <AgentPanel inc={inc} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="R1 · Honest indicator" subtitle="edge SLI after exclusions" icon={<Gauge size={16} />} i={2}>
          <div className="grid grid-cols-2 gap-4">
            <div className="rounded-xl border border-line bg-ink-900/60 p-3">
              <div className="label">dashboard (raw)</div>
              <div className="mt-1 text-2xl font-bold text-slate-300"><CountUp value={ind.raw_error_rate * 100} decimals={2} suffix="%" /></div>
            </div>
            <div className={`rounded-xl border p-3 ${ind.pages ? "border-sev1/40 bg-sev1/10" : "border-good/40 bg-good/10"}`}>
              <div className="label">user-visible</div>
              <div className={`mt-1 text-2xl font-bold ${ind.pages ? "text-sev1" : "text-good"}`}><CountUp value={ind.user_error_rate * 100} decimals={ind.user_error_rate < 0.01 ? 3 : 2} suffix="%" /></div>
            </div>
          </div>
          <div className="mt-4"><BurnMeter burn={ind.burn_rate} threshold={ind.page_threshold} /></div>
          {ind.exclusions.some((e) => e.removed > 0) && (
            <div className="mt-4 space-y-1.5">
              <div className="label">excluded from the user-visible rate</div>
              {ind.exclusions.filter((e) => e.removed > 0).map((e) => (
                <div key={e.id} className="flex items-center justify-between rounded-lg bg-ink-900/60 px-3 py-1.5 text-xs">
                  <span className="text-slate-300">{e.id}</span>
                  <span className="text-slate-500">{e.removed.toLocaleString()} req · {e.removed_errors.toLocaleString()} errors</span>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card title="R3 · Blast radius & severity" subtitle={bl.severity_reason} icon={<Zap size={16} />} i={3}>
          <div className="space-y-3 text-sm">
            <div><div className="label mb-1">affected services</div>
              <div className="flex flex-wrap gap-1.5">{bl.affected_services.length ? bl.affected_services.map((s) => <span key={s} className="chip border-line bg-ink-900 text-slate-300">{s}</span>) : <span className="text-slate-500">—</span>}</div></div>
            <div><div className="label mb-1">affected routes</div>
              <div className="flex flex-wrap gap-1.5">{bl.affected_routes.length ? bl.affected_routes.map((s) => <code key={s} className="mono-code">{s}</code>) : <span className="text-slate-500">—</span>}</div></div>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg bg-ink-900/60 p-2.5"><div className="label">user / internal</div><div className="mt-0.5 text-slate-200">{pct(bl.user_visible_error_rate)} / {bl.internal_error_rate != null ? pct(bl.internal_error_rate) : "—"}</div></div>
              <div className="rounded-lg bg-ink-900/60 p-2.5"><div className="label">retry amplification</div><div className="mt-0.5 text-slate-200">{bl.amplification_factor ? `×${bl.amplification_factor}` : "—"}</div></div>
            </div>
          </div>
        </Card>
      </div>

      <Card title={`R2 · Attribution${at.attributed ? ` · ${at.confidence} confidence` : " · declined"}`} subtitle="cause found by mechanism, never by recency" icon={<Target size={16} />} i={4}
        right={at.attributed ? <span className="chip border-good/40 bg-good/10 text-good">attributed</span> : <span className="chip border-sev2/40 bg-sev2/10 text-sev2">declined</span>}>
        {at.attributed ? (
          <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
            <div className="rounded-xl border border-line bg-ink-900/60 p-4">
              <code className="mono-code">{at.object_kind}/{at.object_name}</code>
              <div className="mt-2 break-all font-mono text-xs text-slate-400">{at.field}</div>
              <div className="mt-3 flex items-center gap-3 text-lg font-bold">
                <span className="text-slate-400 line-through decoration-sev1/70">{at.previous_value}</span>
                <span className="text-slate-600">→</span>
                <span className="text-sev1">{at.current_value}</span>
              </div>
              <div className="mt-3 text-xs text-slate-500">commit <code className="mono-code">{at.change_event}</code> · {at.author}</div>
              {at.mechanism && <div className="mt-1 text-xs text-slate-400">mechanism: <span className="text-slate-200">{at.mechanism}</span></div>}
            </div>
            <div className="space-y-3">
              <div>
                <div className="label mb-1.5">evidence chain</div>
                <ol className="relative space-y-2 border-l border-accent/30 pl-4">
                  {at.evidence.map((e, k) => (
                    <motion.li key={k} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2 + k * 0.06 }} className="relative text-xs">
                      <span className="absolute -left-[21px] top-1 h-2.5 w-2.5 rounded-full border-2 border-ink-800 bg-accent-soft" />
                      <span className="font-semibold uppercase text-accent-soft">{e.kind}</span> <code className="mono-code">{e.ref}</code>
                      <div className="mt-0.5 text-slate-400">{e.detail}</div>
                    </motion.li>
                  ))}
                </ol>
              </div>
              {at.ruled_out.length > 0 && <div><div className="label mb-1">ruled out</div>{at.ruled_out.map((r, k) => <div key={k} className="flex gap-1.5 text-xs text-slate-500"><XCircle size={13} className="mt-0.5 shrink-0 text-slate-600" />{r}</div>)}</div>}
            </div>
          </div>
        ) : (
          <div className="rounded-xl border border-sev2/30 bg-sev2/5 p-4">
            <p className="text-sm text-sev2">{at.decline_reason}</p>
            <div className="label mb-1 mt-3">missing evidence</div>
            {at.missing_evidence.map((m, k) => <div key={k} className="flex gap-1.5 text-xs text-slate-400"><CircleSlash size={13} className="mt-0.5 shrink-0" />{m}</div>)}
          </div>
        )}
      </Card>

      {inc.ai_at_work && <AiAtWork ai={inc.ai_at_work} semantic={scores?.cosine?.chosen_cause_semantic} />}

      <ScoresPanel s={scores} kind="incident" onAsk={onAsk} i={5} />

      <Card title="R4 · Plan & safety chain" subtitle={pl.disposition_reason} icon={<ShieldCheck size={16} />} i={5}
        right={<StatusTag s={pl.disposition.toUpperCase()} />}>
        <div className="grid gap-4 lg:grid-cols-[1fr_1.1fr]">
          <div className="rounded-xl border border-line bg-ink-900/60 p-4 text-sm">
            <div className="label">proposed action</div>
            <div className="mt-1 flex flex-wrap items-center gap-2"><code className="mono-code text-sm">{pl.actions[0].action}</code>
              <span className="chip border-line text-slate-400">{pl.actions[0].ladder_level}</span>
              <span className="chip border-line text-slate-400">{pl.actions[0].idempotency_class}</span>
              <span className={`chip ${pl.actions[0].reversible ? "border-good/40 text-good" : "border-sev1/40 text-sev1"}`}>{pl.actions[0].reversible ? "reversible" : "irreversible"}</span></div>
            <p className="mt-2 text-slate-400">{pl.actions[0].rationale}</p>
            {pl.edited && <div className="mt-2 rounded-lg border border-accent/30 bg-accent/5 px-2.5 py-1.5 text-xs text-accent-soft">
              <Pencil size={12} className="mr-1 inline" />edited by {pl.edited.by}: <code>{pl.edited.from}</code> → <code>{pl.edited.to}</code>{pl.edited.note ? ` — ${pl.edited.note}` : ""}</div>}
            {inc.status === "AWAITING_APPROVAL" && can(role, "approve") && (
              editing ? (
                <div className="mt-3 space-y-2 rounded-lg border border-line bg-ink-950/60 p-2.5">
                  <div className="label">edit the plan (R15) — the edit is recorded and still needs approval</div>
                  <select className="input w-full py-1.5 text-xs" value={editAction} onChange={(e) => setEditAction(e.target.value)}>
                    {["retry_with_backoff", "refresh", "circuit_break_single_route", "fall_back", "roll_back", "quarantine", "escalate"]
                      .filter((a) => a !== pl.actions[0].action).map((a) => <option key={a} value={a}>{a}</option>)}
                  </select>
                  <input className="input w-full py-1.5 text-xs" placeholder="why (recorded in the audit trail)" value={editNote} onChange={(e) => setEditNote(e.target.value)} />
                  <div className="flex gap-2">
                    <button className="btn btn-primary py-1 text-xs" onClick={() => { act(() => api.editPlan(inc.id, editAction, editNote), `Plan edited → ${editAction}`); setEditing(false); }}>Save edit</button>
                    <button className="btn py-1 text-xs" onClick={() => setEditing(false)}>Cancel</button>
                  </div>
                </div>
              ) : <button className="btn mt-3 py-1 text-xs" onClick={() => setEditing(true)}><Pencil size={12} /> {t("Edit plan")}</button>
            )}
          </div>
          <div className="space-y-1">
            <div className="label mb-1">safety chain</div>
            {pl.guard_trail.map((g, k) => (
              <motion.div key={k} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.25 + k * 0.05 }}
                className={`flex items-start gap-2 rounded-lg px-2.5 py-1.5 text-xs ${g.passed ? "bg-good/5" : "bg-sev1/10"}`}>
                {g.passed ? <CheckCircle2 size={14} className="mt-px shrink-0 text-good" /> : <XCircle size={14} className="mt-px shrink-0 text-sev1" />}
                <span className="font-semibold text-slate-200">{g.guard}</span>
                <span className="text-slate-500">— {g.reason}</span>
              </motion.div>
            ))}
          </div>
        </div>
        <div className="mt-5 flex flex-wrap gap-2 border-t border-line/60 pt-4">
          <ActBtn primary show={inc.status === "AWAITING_APPROVAL"} ok={can(role, "approve")} onClick={() => act(() => api.approve(inc.id), "Approved")}>{t("Approve")}</ActBtn>
          <ActBtn show={inc.status === "AWAITING_APPROVAL"} ok={can(role, "reject")} onClick={() => act(() => api.reject(inc.id, "operator rejected"), "Rejected")}>{t("Reject")}</ActBtn>
          <ActBtn show={inc.status === "EXECUTING"} ok={can(role, "execute")} onClick={() => act(() => api.execute(inc.id, 20000, `${inc.failed_recoveries ?? 0}.${inc.reopens?.length ?? 0}`), "Executed (idempotent)")}>{t("Execute")}</ActBtn>
          <ActBtn show={inc.status === "VERIFYING"} ok={can(role, "verify")} onClick={() => act(() => api.verify(inc.id), "Verified recovery")}>{t("Verify recovery")}</ActBtn>
          <ActBtn show={inc.status === "VERIFYING" && verified} ok={can(role, "close")} onClick={() => act(() => api.close(inc.id), "Incident resolved")}>{t("Close")}</ActBtn>
          {inc.status !== "RESOLVED" && !inc.owner && <ActBtn show ok={can(role, "approve")} onClick={() => act(() => api.takeOver(inc.id, "operator took over from the console"), "You own this incident · agent at L0")}><Hand size={14} className="mr-1 inline" />{t("Take over")}</ActBtn>}
          {["ESCALATED", "ATTRIBUTING"].includes(inc.status) && <ActBtn show ok={can(role, "approve")} onClick={() => act(() => api.resume(inc.id, "resumed from the console"), "Resumed · waiting for approval")}><Play size={14} className="mr-1 inline" />{t("Resume")}</ActBtn>}
          {inc.status === "RESOLVED" && <ActBtn show ok={can(role, "approve")} onClick={() => { const r = window.prompt("Why reopen this incident?", "the errors came back after closure"); if (r) act(() => api.reopen(inc.id, r), "Reopened · back to attribution"); }}><RotateCcw size={14} className="mr-1 inline" />{t("Reopen")}</ActBtn>}
          {!can(role, "approve") && <span className="self-center text-xs text-slate-500">{t("read-only role: actions disabled")}</span>}
          {ob && <span className={`chip ml-auto self-center ${["pending", "running"].includes(ob.status) ? "border-sev2/50 text-sev2" : ob.status === "failed" ? "border-sev1/50 text-sev1" : "border-good/40 text-good"}`}>
            outbox · {ob.action} · {ob.status}{["pending", "running"].includes(ob.status) ? " — waiting for the worker" : ob.worker ? ` by ${ob.worker}` : ""}</span>}
        </div>
      </Card>

      <HumanControls inc={inc} role={role} act={act} />

      {rem && <Card title="R5 / R11 · Remediation applied" subtitle={rem.detail} icon={<GitMerge size={16} />} i={6}
        right={<span className={`chip ${rem.adapter === "git_pr" ? "border-accent/50 text-accent-soft" : "border-line text-slate-400"}`}>{rem.adapter}{rem.simulated ? " · simulated" : ""}</span>}>
        <div className="grid gap-4 lg:grid-cols-[1fr_1.1fr]">
          <div className="space-y-1 text-xs">
            {rem.merge_sha && <div><span className="label">merge commit</span> <code className="mono-code">{rem.merge_sha.slice(0, 12)}</code> on <code className="mono-code">main</code></div>}
            {rem.branch && <div><span className="label">branch</span> <code className="mono-code">{rem.branch}</code></div>}
            {rem.file && <div><span className="label">file</span> <code className="mono-code">{rem.file}</code></div>}
            {(rem.steps ?? []).map((st: any, k: number) => (
              <div key={k} className={`flex gap-2 rounded px-2 py-1 ${st.ok ? "bg-good/5" : "bg-sev1/10"}`}>
                {st.ok ? <CheckCircle2 size={13} className="mt-px shrink-0 text-good" /> : <XCircle size={13} className="mt-px shrink-0 text-sev1" />}
                <span className="font-semibold text-slate-200">{st.step}</span><span className="text-slate-500">{st.detail ?? ""} {st.sha ? `(${st.sha})` : ""}</span>
                <span className="ml-auto shrink-0 text-slate-600">↩ {st.compensation}</span>
              </div>))}
            {rem.compensation && <div className="mt-2 rounded-lg border border-sev2/40 bg-sev2/10 px-2.5 py-1.5 text-sev2">↩ {rem.compensation.detail}</div>}
          </div>
          <div>
            {rem.diff ? <pre className="max-h-56 overflow-auto rounded-lg border border-line bg-ink-950 p-2.5 text-[11px] leading-snug">{rem.diff.split("\n").map((l: string, k: number) =>
              <div key={k} className={l.startsWith("+") && !l.startsWith("+++") ? "text-good" : l.startsWith("-") && !l.startsWith("---") ? "text-sev1" : "text-slate-500"}>{l}</div>)}</pre>
              : <p className="text-xs text-slate-500">No Git diff: this action was applied by the <b>{rem.adapter}</b> adapter. Switch the remediation port to <code>git_pr</code> on the Platform page to apply it as a real field-level revert commit.</p>}
            <div className="mt-3">
              <ActBtn show={!!rem.applied && !rem.compensation && ["VERIFYING", "PLANNING", "ESCALATED"].includes(inc.status)} ok={can(role, "execute")}
                onClick={() => act(() => api.compensate(inc.id), "Saga compensated")}><Undo2 size={14} className="mr-1 inline" />Compensate (undo the fix)</ActBtn>
            </div>
          </div>
        </div>
      </Card>}

      {inc.learning && <Card title="Learning from humans (reinforcement learning)" subtitle="every human decision is a reward · Q ← Q + α(r − Q) · advisory, can only make a decision more conservative"
        icon={<BrainCircuit size={16} />} i={6}
        right={<span className={`chip ${inc.learning.demote_to_approval ? "border-sev2/50 text-sev2" : "border-line text-slate-400"}`}>{inc.learning.demote_to_approval ? "demoted to approval" : "advisory"}</span>}>
        <div className="grid gap-4 lg:grid-cols-[1fr_1.1fr]">
          <div className="text-sm">
            <div className="label">context</div>
            <code className="mono-code">{inc.learning.context}</code>
            <div className="label mt-3">learned value of <b className="text-slate-200">{inc.learning.proposed}</b></div>
            <div className="flex items-baseline gap-2">
              <span className={`text-2xl font-bold ${inc.learning.q > 0 ? "text-good" : inc.learning.q < 0 ? "text-sev1" : "text-slate-300"}`}>{inc.learning.q >= 0 ? "+" : ""}{inc.learning.q.toFixed(2)}</span>
              <span className="text-xs text-slate-500">Q over {inc.learning.samples} human decision(s) · not a probability</span>
            </div>
            <p className="mt-2 text-xs text-slate-400">{inc.learning.note}</p>
            {inc.learning.last_update && <p className="mt-1 text-xs text-accent-soft">last update: {inc.learning.last_update.trigger} reward {inc.learning.last_update.reward > 0 ? "+" : ""}{inc.learning.last_update.reward} → Q {inc.learning.last_update.q_before.toFixed(2)} → {inc.learning.last_update.q_after.toFixed(2)}</p>}
            <div className="mt-3 flex gap-2">
              <ActBtn show ok={can(role, "approve")} onClick={() => act(() => api.feedback(inc.id, true), "Thanks — reward +1 recorded")}><ThumbsUp size={14} className="mr-1 inline" />Good call</ActBtn>
              <ActBtn show ok={can(role, "approve")} onClick={() => act(() => api.feedback(inc.id, false), "Recorded — reward −1")}><ThumbsDown size={14} className="mr-1 inline" />Bad call</ActBtn>
            </div>
          </div>
          <div>
            <div className="label mb-1">learned ranking of alternatives (rules still pick the action)</div>
            {inc.learning.ranking.map((r) => {
              const w = Math.min(100, Math.abs(r.q) * 100);
              return (
                <div key={r.action} className="mb-1.5 text-xs">
                  <div className="flex justify-between"><code className="text-slate-300">{r.action}</code><span className="font-mono text-slate-500">{r.samples ? `${r.q >= 0 ? "+" : ""}${r.q.toFixed(2)} · n=${r.samples}` : "no data"}</span></div>
                  <div className="relative mt-0.5 h-1.5 rounded bg-ink-900">
                    <div className="absolute left-1/2 top-0 h-full w-px bg-line" />
                    {r.samples > 0 && <div className={`absolute top-0 h-full rounded ${r.q >= 0 ? "left-1/2 bg-good" : "right-1/2 bg-sev1"}`} style={{ width: `${w / 2}%` }} />}
                  </div>
                </div>
              );
            })}
            <p className="mt-2 text-[11px] text-slate-500">Rewards: approve +0.5 · reject −1 · verified recovery +1 · failed recovery −1 · close +0.3 · 👍 +1 · 👎 −1</p>
          </div>
        </div>
      </Card>}

      <Card title="Audit trail" subtitle="every transition, actor and reason — append-only" icon={<History size={16} />} i={7}>
        <ol className="relative space-y-2.5 border-l border-line pl-5">
          {(inc.history ?? []).map((h, k) => (
            <motion.li key={k} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: k * 0.02 }} className="relative text-xs">
              <span className={`absolute -left-[25px] top-0.5 grid h-3 w-3 place-items-center rounded-full border-2 border-ink-800 ${/refused|declined|escalat/.test(h.event_type) ? "bg-sev2" : /resolved|verified|closed/.test(h.event_type) ? "bg-good" : "bg-accent-soft"}`} />
              <div className="flex flex-wrap items-baseline gap-2">
                <span className="font-semibold text-slate-200">{h.event_type.replace(/_/g, " ")}</span>
                <span className="text-slate-600">{h.actor ?? "system"}</span>
                <span className="font-mono text-[10px] text-slate-600">{new Date(h.timestamp).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })}</span>
              </div>
              {h.note && <div className="text-slate-500">{h.note}</div>}
            </motion.li>
          ))}
        </ol>
      </Card>
      <div className="flex items-center justify-center gap-2 pb-4 text-[11px] text-slate-600"><Siren size={12} /> incidents close only after a human confirms a verified recovery</div>
    </div>
  );
}

// R15 approval deadline, take-over, escalations (with R6 evidence bundle), reopen history, R6 failure drill
function HumanControls({ inc, role, act }: { inc: Incident; role?: string; act: (fn: () => Promise<Incident>, msg: string) => void }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const ap = inc.approval;
  const left = ap && inc.status === "AWAITING_APPROVAL" ? Math.max(0, new Date(ap.deadline).getTime() - now) : null;
  const esc = inc.escalations ?? [];
  const mmss = (ms: number) => `${Math.floor(ms / 60000)}:${String(Math.floor((ms % 60000) / 1000)).padStart(2, "0")}`;
  return (
    <Card title="Human control (R15) · failure drill (R6)" icon={<Hand size={16} />}
      subtitle="approvals time out to a human, never to auto-approve · take over at any step · reopen keeps the original closure">
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2 text-xs">
          {left !== null && <div className={`rounded-lg border px-3 py-2 ${left < 60000 ? "border-sev1/50 bg-sev1/10 text-sev1" : "border-sev2/40 bg-sev2/10 text-sev2"}`}>
            <Timer size={13} className="mr-1 inline" />approval deadline in <b>{mmss(left)}</b> ({ap!.timeout_minutes} min) — on timeout: <b>escalate</b>, never auto-approve</div>}
          {ap?.timed_out_at && <div className="text-sev1">approval timed out at {new Date(ap.timed_out_at).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })} → escalated</div>}
          {inc.owner && <div className="rounded-lg border border-accent/40 bg-accent/10 px-3 py-2 text-accent-soft">owned by <b>{inc.owner.by}</b> since {new Date(inc.owner.at).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })} (took over at {inc.owner.from_status}) · agent at <b>L0</b> for this incident{inc.owner.reason ? ` · ${inc.owner.reason}` : ""}</div>}
          {(inc.failed_recoveries ?? 0) > 0 && <div className="text-sev2">failed recoveries: {inc.failed_recoveries} (the 2nd one escalates; no loop)</div>}
          {esc.length > 0 && <div><div className="label mb-1">escalations</div>{esc.slice(-4).map((e, k) => (
            <div key={k} className="mb-1 rounded-lg bg-ink-900/60 px-2.5 py-1.5"><span className="text-slate-300">{e.reason}</span>
              {e.evidence_bundle && <div className="mt-0.5 text-slate-500">evidence bundle: {e.evidence_bundle.evidence?.length ?? 0} evidence refs · {e.evidence_bundle.attempts?.length ?? 0} attempts · cause {e.evidence_bundle.cause?.object_kind}/{e.evidence_bundle.cause?.object_name}</div>}</div>))}</div>}
          {(inc.reopens ?? []).length > 0 && <div><div className="label mb-1">reopened</div>{inc.reopens!.map((r, k) => <div key={k} className="text-slate-400">{r.by}: {r.reason} · original closure by {r.original_closure?.by ?? "?"} kept</div>)}</div>}
          {left === null && !inc.owner && !esc.length && !(inc.reopens ?? []).length && <div className="text-slate-500">no human checkpoint pending</div>}
        </div>
        <div className="text-xs">
          <div className="label mb-1">R6 failure drill — make this incident's next remediation fail</div>
          <div className="flex flex-wrap gap-1.5">
            {[["no_recovery", "fix applies, indicator does not recover"], ["remediation_error", "remediation call errors"]].map(([f, d]) => (
              <button key={f} title={d} disabled={!can(role, "seed")} onClick={() => act(() => api.injectFault(inc.id, f), `Injected: ${f}`)}
                className={`btn py-1 text-xs ${inc.injected_fault === f ? "border-sev1/60 bg-sev1/15 text-white" : ""}`}>{f}</button>))}
            {inc.injected_fault && <button className="btn py-1 text-xs" disabled={!can(role, "seed")} onClick={() => act(() => api.injectFault(inc.id, null), "Fault cleared")}>clear</button>}
          </div>
          <div className="mt-2 text-slate-500">{inc.injected_fault ? <span className="text-sev1">armed: {inc.injected_fault}. </span> : null}Then approve → execute → verify. The 1st failure re-plans; the 2nd escalates with the evidence bundle.</div>
        </div>
      </div>
    </Card>
  );
}

function ActBtn({ show, ok, primary, onClick, children }:
  { show: boolean; ok: boolean; primary?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <motion.button whileTap={{ scale: 0.96 }} className={`btn ${primary ? "btn-primary sheen-hover" : ""}`}
      disabled={!(show && ok)} onClick={onClick}>{children}</motion.button>
  );
}

/* R15: the agent's latest proposal for this incident, and a button to run it live */
function AgentPanel({ inc }: { inc: Incident }) {
  const t = useT();
  const { setView } = useApp();
  const [p, setP] = useState<any>(null);
  useEffect(() => { api.incidentAgent(inc.id).then(setP).catch(() => setP(null)); }, [inc.id, inc.status]);
  const run = () => { sessionStorage.setItem("cha_agent_autostart", inc.scenario); setView("agent"); };
  const tone = p?.disposition === "escalated" ? "text-sev1" : p?.disposition === "executed_L3" ? "text-good" : "text-sev2";
  return (
    <Card title="Agent recommendation" subtitle="R15 · the agent proposes; a human approves through the normal path" icon={<Bot size={16} />} i={1}
      right={<button className="btn btn-primary py-1 text-xs" onClick={run}><Play size={13} /> {t("Run agent on this incident")}</button>}>
      {p?.trajectory ? (
        <div className="space-y-1.5 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`font-bold ${tone}`}>{t(p.disposition)}</span>
            {p.action && <code className="mono-code">{p.action}</code>}
            <span className="chip border-accent/30 text-accent-soft">{p.planner}{p.model ? ` · ${p.model}` : ""}</span>
            <span className="text-xs text-slate-500">{p.steps} {t("steps")}{p.refused ? ` · ${p.refused} ${t("refused")}` : ""} · <code className="mono-code">{p.trajectory}</code></span>
          </div>
          {p.reason && <div className="text-slate-300">{p.reason}</div>}
          {inc.status === "AWAITING_APPROVAL" && <div className="text-xs text-sev2">→ {t("Approve the agent's proposal")}: {t("R4 · Plan & safety chain")} ↓</div>}
        </div>
      ) : <div className="text-sm text-slate-500">{t("The agent has not run on this incident yet.")}</div>}
    </Card>
  );
}

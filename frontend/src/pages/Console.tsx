import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { api } from "../api";
import { can, useAuth } from "../auth";
import type { Incident } from "../types";
import { BurnMeter, Card, CountUp, Pipeline, SevChip, StatusTag, pct, useToast } from "../ui";
import Agent from "./Agent";
import Collect from "./Collect";
import Analysis from "./Analysis";

type View = "incidents" | "agent" | "collect" | "analysis";
const NAV: { id: View; label: string }[] = [
  { id: "incidents", label: "📋 Incidents" }, { id: "agent", label: "🤖 Agent" },
  { id: "collect", label: "🛰 Collect" }, { id: "analysis", label: "🔬 Analysis" },
];

export default function Console() {
  const { user, logout } = useAuth();
  const toast = useToast();
  const [view, setView] = useState<View>("incidents");
  const [scenarios, setScenarios] = useState<string[]>([]);
  const [list, setList] = useState<Incident[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [inc, setInc] = useState<Incident | null>(null);

  const refresh = useCallback(async () => {
    try { setList(await api.listIncidents()); } catch (e: any) { toast("err", e.message); }
  }, []);
  useEffect(() => { api.scenarios().then(setScenarios).catch(() => {}); refresh(); }, [refresh]);
  useEffect(() => { if (sel) api.getIncident(sel).then(setInc).catch((e) => toast("err", e.message)); }, [sel]);

  const act = async (fn: () => Promise<Incident>, ok?: string) => {
    try { const u = await fn(); setInc(u); await refresh(); if (u?.id) setSel(u.id); if (ok) toast("ok", ok); }
    catch (e: any) { toast("err", `${e.status || ""} ${e.message}`); }
  };
  const seed = (s: string) => act(() => api.ingest(s), `Seeded scenario ${s}`);

  const stats = {
    sev1: list.filter((i) => i.severity === "SEV-1").length,
    open: list.filter((i) => i.status !== "RESOLVED").length,
    escalated: list.filter((i) => i.status === "ESCALATED").length,
  };

  return (
    <div className="flex h-screen flex-col">
      <header className="z-20 flex items-center gap-4 border-b border-line/70 bg-ink-900/70 px-5 py-2.5 backdrop-blur-xl">
        <div className="flex items-center gap-2.5">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-accent-grad text-lg shadow-glow">🫖</div>
          <div className="leading-tight">
            <div className="text-sm font-bold text-slate-100">CHA-BAGAN OPS AI</div>
            <div className="text-[10px] text-slate-500">Observe → Attribute → Decide → Remediate → Verify</div>
          </div>
        </div>

        <nav className="ml-3 flex gap-1">
          {NAV.map((n) => (
            <button key={n.id} onClick={() => setView(n.id)} className="nav-item">
              {view === n.id && (
                <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-lg bg-accent/15 ring-1 ring-accent/30"
                  transition={{ type: "spring", stiffness: 400, damping: 32 }} />
              )}
              <span className={`relative ${view === n.id ? "text-accent-soft" : ""}`}>{n.label}</span>
            </button>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-4 text-sm">
          <div className="hidden items-center gap-3 md:flex">
            <Pill label="SEV-1" value={stats.sev1} tone="sev1" />
            <Pill label="open" value={stats.open} />
            <Pill label="escalated" value={stats.escalated} tone="sev1" />
          </div>
          <span className="chip border-accent/40 bg-accent/10 text-accent-soft">{user?.name} · {user?.role}</span>
          <button className="btn py-1.5" onClick={() => { logout(); toast("info", "Signed out"); }}>Sign out</button>
        </div>
      </header>

      <AnimatePresence mode="wait">
        <motion.div key={view} className="flex min-h-0 flex-1 flex-col"
          initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}>
          {view === "agent" && <div className="min-h-0 flex-1 overflow-auto"><Agent /></div>}
          {view === "collect" && <div className="min-h-0 flex-1 overflow-auto"><Collect /></div>}
          {view === "analysis" && <div className="min-h-0 flex-1 overflow-auto"><Analysis /></div>}
          {view === "incidents" && (
            <div className="grid min-h-0 flex-1 grid-cols-[320px_1fr]">
              <aside className="flex min-h-0 flex-col border-r border-line/70 bg-ink-900/30">
                <div className="border-b border-line/70 p-4">
                  <div className="label mb-2">Seed a scenario</div>
                  <div className="flex flex-wrap gap-1.5">
                    {scenarios.map((s) => (
                      <motion.button key={s} whileTap={{ scale: 0.9 }} className="btn px-2.5 py-1"
                        disabled={!can(user?.role, "seed")} onClick={() => seed(s)}>{s}</motion.button>
                    ))}
                  </div>
                  {can(user?.role, "reset") && (
                    <button className="btn mt-2 w-full" onClick={() => act(async () => { await api.reset(); setInc(null); setSel(null); return undefined as any; }, "Reset")}>Reset all</button>
                  )}
                </div>
                <div className="min-h-0 flex-1 overflow-auto p-3">
                  <AnimatePresence>
                    {list.map((i, k) => (
                      <motion.button key={i.id} onClick={() => setSel(i.id)} layout
                        initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }}
                        transition={{ delay: k * 0.03 }} whileHover={{ x: 3 }}
                        className={`relative mb-2 block w-full overflow-hidden rounded-xl border p-3 text-left transition
                          ${i.id === sel ? "border-accent/60 bg-accent/5 shadow-glow" : "border-line bg-ink-800/50 hover:border-accent-soft/50"}`}>
                        <span className={`absolute left-0 top-0 h-full w-1 ${i.severity === "SEV-1" ? "bg-sev1" : i.severity === "SEV-2" ? "bg-sev2" : "bg-sev3"}`} />
                        <div className="flex items-center justify-between pl-1">
                          <b className="text-sm text-slate-100">{i.id}</b><SevChip s={i.severity} />
                        </div>
                        <div className="truncate pl-1 text-xs text-slate-500">{i.title}</div>
                        <div className="pl-1 pt-1"><StatusTag s={i.status} /></div>
                      </motion.button>
                    ))}
                  </AnimatePresence>
                  {list.length === 0 && <div className="p-6 text-center text-sm text-slate-600">No incidents yet.<br />Seed A–H above.</div>}
                </div>
              </aside>

              <main className="min-h-0 overflow-auto p-6">
                <AnimatePresence mode="wait">
                  {!inc ? (
                    <motion.div key="empty" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                      className="flex h-full items-center justify-center text-slate-600">Select an incident to inspect the chain</motion.div>
                  ) : (
                    <motion.div key={inc.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
                      <Detail inc={inc} role={user?.role} act={act} />
                    </motion.div>
                  )}
                </AnimatePresence>
              </main>
            </div>
          )}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

function Pill({ label, value, tone }: { label: string; value: number; tone?: "sev1" }) {
  return (
    <span className="text-slate-500">{label} <b className={tone === "sev1" ? "text-sev1" : "text-slate-200"}>{value}</b></span>
  );
}

function Detail({ inc, role, act }: { inc: Incident; role?: string; act: (fn: () => Promise<Incident>, ok?: string) => void }) {
  const ind = inc.indicator, at = inc.attribution, bl = inc.blast, pl = inc.plan;
  const verified = !!inc.recovery?.verified;
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-slate-100">{inc.id}</h1>
        <SevChip s={inc.severity} /><StatusTag s={inc.status} />
        <span className="text-sm text-slate-500">{inc.title}</span>
      </div>
      <Card i={0}><Pipeline status={inc.status} /></Card>

      <Card title="AI Reasoning" icon="🧠" i={1}
        right={<span className="chip border-line text-slate-400">{inc.reasoning?.adapter}{inc.reasoning?.injection_flagged ? " · ⚠ injection flagged" : ""}</span>}>
        <p className="text-[15px] leading-relaxed text-slate-200">{inc.narrative}</p>
        {inc.reasoning?.abstain && <p className="mt-2 text-xs text-sev2">⚠ low confidence — routed to manual review (input preserved)</p>}
      </Card>

      <Card title="R1 · Indicator (honest edge SLI)" icon="📈" i={2}>
        <div className="grid grid-cols-2 items-end gap-5 md:grid-cols-4">
          <div><div className="label">raw (dashboard)</div><div className="mt-0.5 text-2xl font-bold text-sev1"><CountUp value={ind.raw_error_rate * 100} decimals={2} suffix="%" /></div></div>
          <div><div className="label">user-visible (edge)</div><div className={`mt-0.5 text-2xl font-bold ${ind.pages ? "text-sev1" : "text-good"}`}><CountUp value={ind.user_error_rate * 100} decimals={ind.user_error_rate < 0.01 ? 3 : 2} suffix="%" /></div></div>
          <div className="col-span-2"><BurnMeter burn={ind.burn_rate} threshold={ind.page_threshold} /></div>
        </div>
        {ind.exclusions.length > 0 && (
          <table className="mt-4 w-full text-sm">
            <thead><tr className="text-slate-500">{["exclusion", "removed", "errors", "indicator without it"].map((h) => <th key={h} className="pb-1 text-left font-normal">{h}</th>)}</tr></thead>
            <tbody>{ind.exclusions.map((e) => (
              <tr key={e.id} className="border-t border-line/50"><td className="py-1">{e.id}</td><td>{e.removed}</td><td>{e.removed_errors}</td><td className="text-slate-500">{pct(ind.without_exclusion[e.id] ?? 0)}</td></tr>
            ))}</tbody>
          </table>
        )}
      </Card>

      <Card title={`R2 · Attribution ${at.attributed ? `· ${at.confidence}` : "· declined"}`} icon="🔎" i={3}>
        {at.attributed ? (
          <>
            <dl className="kv">
              <dt>object</dt><dd><code className="mono-code">{at.object_kind}/{at.object_name}</code></dd>
              <dt>field</dt><dd><code className="mono-code">{at.field}</code></dd>
              <dt>change</dt><dd>{at.previous_value} → <b className="text-slate-100">{at.current_value}</b></dd>
              <dt>commit</dt><dd><code className="mono-code">{at.change_event}</code> · {at.author} · {at.committed_at}</dd>
              <dt>mechanism</dt><dd>{at.mechanism ?? "—"}</dd>
            </dl>
            <div className="label mt-3">evidence</div>
            {at.evidence.map((e, k) => <div key={k} className="text-xs text-slate-400">• [{e.kind}] <code className="mono-code">{e.ref}</code> — {e.detail}</div>)}
            {at.ruled_out.length > 0 && <><div className="label mt-3">ruled out</div>{at.ruled_out.map((r, k) => <div key={k} className="text-xs text-slate-500">✗ {r}</div>)}</>}
          </>
        ) : (
          <>
            <p className="text-sm text-sev2">{at.decline_reason}</p>
            <div className="label mt-2">missing evidence</div>
            {at.missing_evidence.map((m, k) => <div key={k} className="text-xs text-slate-400">• {m}</div>)}
          </>
        )}
      </Card>

      <Card title="R3 · Blast radius & severity" icon="💥" i={4}>
        <dl className="kv">
          <dt>severity</dt><dd><SevChip s={bl.severity} /> <span className="text-slate-400">{bl.severity_reason}</span></dd>
          <dt>affected services</dt><dd>{bl.affected_services.join(", ") || "—"}</dd>
          <dt>affected routes</dt><dd>{bl.affected_routes.join(", ") || "—"}</dd>
          <dt>user / internal</dt><dd>{pct(bl.user_visible_error_rate)} / {bl.internal_error_rate != null ? pct(bl.internal_error_rate) : "—"}</dd>
          <dt>amplification</dt><dd>{bl.amplification_factor ? `×${bl.amplification_factor}` : "—"}</dd>
        </dl>
      </Card>

      <Card title="R4 · Plan & safety chain" icon="🛡" i={5} right={<StatusTag s={pl.disposition.toUpperCase()} />}>
        <div className="text-sm text-slate-400">{pl.disposition_reason}</div>
        <dl className="kv mt-2">
          <dt>action</dt><dd><code className="mono-code">{pl.actions[0].action}</code> · {pl.actions[0].ladder_level} · {pl.actions[0].idempotency_class} · {pl.actions[0].reversible ? "reversible" : "irreversible"}</dd>
          <dt>rationale</dt><dd>{pl.actions[0].rationale}</dd>
        </dl>
        <div className="label mt-3">safety chain</div>
        <div className="mt-1.5 space-y-1">
          {pl.guard_trail.map((g, k) => (
            <motion.div key={k} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.3 + k * 0.04 }}
              className="flex items-start gap-2 text-xs">
              <span className={`mt-px ${g.passed ? "text-good" : "text-sev1"}`}>{g.passed ? "✓" : "✗"}</span>
              <span className="font-medium text-slate-300">{g.guard}</span>
              <span className="text-slate-500">— {g.reason}</span>
            </motion.div>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <ActBtn primary show={inc.status === "AWAITING_APPROVAL"} ok={can(role, "approve")} onClick={() => act(() => api.approve(inc.id), "Approved")}>Approve</ActBtn>
          <ActBtn show={inc.status === "AWAITING_APPROVAL"} ok={can(role, "reject")} onClick={() => act(() => api.reject(inc.id, "operator rejected"), "Rejected")}>Reject</ActBtn>
          <ActBtn show={inc.status === "EXECUTING"} ok={can(role, "execute")} onClick={() => act(() => api.execute(inc.id), "Executed (idempotent)")}>Execute</ActBtn>
          <ActBtn show={inc.status === "VERIFYING"} ok={can(role, "verify")} onClick={() => act(() => api.verify(inc.id), "Verified recovery")}>Verify recovery</ActBtn>
          <ActBtn show={inc.status === "VERIFYING" && verified} ok={can(role, "close")} onClick={() => act(() => api.close(inc.id), "Incident resolved")}>Close</ActBtn>
        </div>
      </Card>

      <Card title="History (audit trail)" icon="📜" i={6}>
        <div className="space-y-1">
          {(inc.history ?? []).map((h, k) => (
            <motion.div key={k} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: k * 0.02 }}
              className="grid grid-cols-[180px_90px_1fr] gap-2 text-xs">
              <span className="font-medium text-accent-soft">{h.event_type}</span>
              <span className="text-slate-500">{h.actor ?? ""}</span>
              <span className="text-slate-400">{h.note}</span>
            </motion.div>
          ))}
        </div>
      </Card>
    </div>
  );
}

function ActBtn({ show, ok, primary, onClick, children }:
  { show: boolean; ok: boolean; primary?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <motion.button whileTap={{ scale: 0.96 }} className={`btn ${primary ? "btn-primary sheen-hover" : ""}`}
      disabled={!(show && ok)} onClick={onClick}>{children}</motion.button>
  );
}

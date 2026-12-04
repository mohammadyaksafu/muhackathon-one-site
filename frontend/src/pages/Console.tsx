import { useCallback, useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { api, type ScenarioMeta } from "../api";
import { can, useAuth } from "../auth";
import type { Incident } from "../types";
import { BurnMeter, Card, CountUp, Pipeline, SevChip, StatusTag, pct, useToast } from "../ui";
import Agent from "./Agent";
import Collect from "./Collect";
import Analysis from "./Analysis";
import ReplayDialog from "./ReplayDialog";

type View = "incidents" | "agent" | "collect" | "analysis";
const NAV: { id: View; label: string }[] = [
  { id: "incidents", label: "Incidents" }, { id: "agent", label: "Agent" },
  { id: "collect", label: "Collect" }, { id: "analysis", label: "Analysis" },
];

const OPEN_ORDER: Record<string, number> = {
  AWAITING_APPROVAL: 0, EXECUTING: 1, VERIFYING: 2, PLANNING: 3,
  DETECTED: 3, NEEDS_REVIEW: 4, ESCALATED: 4, RESOLVED: 9,
};

export default function Console() {
  const { user, logout } = useAuth();
  const toast = useToast();
  const [view, setView] = useState<View>("incidents");
  const [list, setList] = useState<Incident[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [inc, setInc] = useState<Incident | null>(null);
  const [catalog, setCatalog] = useState<ScenarioMeta[]>([]);
  const [replayOpen, setReplayOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [sevFilter, setSevFilter] = useState<string>("all");
  const [autoRefresh, setAutoRefresh] = useState(true);

  const refresh = useCallback(async () => {
    try { setList(await api.listIncidents()); } catch (e: any) { toast("err", e.message); }
  }, []);
  useEffect(() => {
    api.scenarioCatalog().then(setCatalog).catch(() => {});
    refresh();
  }, [refresh]);
  useEffect(() => { if (sel) api.getIncident(sel).then(setInc).catch((e) => toast("err", e.message)); }, [sel]);

  // a real on-call board polls; polling also makes the R17 failover demo visible
  useEffect(() => {
    if (!autoRefresh) return;
    const t = setInterval(refresh, 10_000);
    return () => clearInterval(t);
  }, [autoRefresh, refresh]);

  const act = async (fn: () => Promise<Incident | undefined>, ok?: string) => {
    try {
      const u = await fn();
      if (u?.id) { setInc(u); setSel(u.id); }
      await refresh();
      if (ok) toast("ok", ok);
    } catch (e: any) {
      toast("err", `${e.status || ""} ${e.message}`);
      if (sel) api.getIncident(sel).then(setInc).catch(() => {}); // re-sync on failure
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return list
      .filter((i) => sevFilter === "all" || i.severity === sevFilter)
      .filter((i) => !q || `${i.id} ${i.title} ${i.service}`.toLowerCase().includes(q))
      .sort((a, b) => (OPEN_ORDER[a.status] ?? 5) - (OPEN_ORDER[b.status] ?? 5)
        || a.severity.localeCompare(b.severity));
  }, [list, query, sevFilter]);

  const stats = {
    sev1: list.filter((i) => i.severity === "SEV-1" && i.status !== "RESOLVED").length,
    open: list.filter((i) => i.status !== "RESOLVED").length,
    escalated: list.filter((i) => i.status === "ESCALATED").length,
    resolved: list.filter((i) => i.status === "RESOLVED").length,
  };

  return (
    <div className="flex h-screen flex-col">
      <header className="z-20 flex items-center gap-4 border-b border-line/70 bg-ink-900/70 px-5 py-2.5 backdrop-blur-xl">
        <div className="flex items-center gap-2.5">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-accent-grad text-lg shadow-glow">🫖</div>
          <div className="leading-tight">
            <div className="text-sm font-bold text-slate-100">CHA-BAGAN OPS AI</div>
            <div className="text-[10px] text-slate-500">Kolapata Pay · incident command</div>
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
            <Pill label="SEV-1 open" value={stats.sev1} tone="sev1" />
            <Pill label="open" value={stats.open} />
            <Pill label="escalated" value={stats.escalated} tone="sev1" />
            <Pill label="resolved" value={stats.resolved} tone="good" />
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
            <div className="grid min-h-0 flex-1 grid-cols-[340px_1fr]">
              <aside className="flex min-h-0 flex-col border-r border-line/70 bg-ink-900/30">
                <div className="space-y-2.5 border-b border-line/70 p-3.5">
                  <div className="flex gap-2">
                    <button className="btn btn-primary sheen-hover flex-1"
                      disabled={!can(user?.role, "seed")}
                      onClick={() => setReplayOpen(true)}>
                      ▶ Replay a scenario
                    </button>
                    {can(user?.role, "reset") && (
                      <button className="btn" title="wipe the store and re-seed the demo board"
                        onClick={() => act(async () => { await api.resetDemo(); setInc(null); setSel(null); await refresh(); return undefined; }, "Demo board re-seeded")}>
                        ↺ Reset demo
                      </button>
                    )}
                  </div>
                  <input className="input py-1.5 text-xs" placeholder="Filter incidents…"
                    value={query} onChange={(e) => setQuery(e.target.value)} />
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex gap-1">
                      {["all", "SEV-1", "SEV-2", "SEV-3"].map((s) => (
                        <button key={s} onClick={() => setSevFilter(s)}
                          className={`chip ${sevFilter === s ? "border-accent/50 bg-accent/10 text-accent-soft" : "border-line text-slate-500"}`}>
                          {s}
                        </button>
                      ))}
                    </div>
                    <label className="flex cursor-pointer items-center gap-1.5 text-slate-500">
                      <input type="checkbox" checked={autoRefresh} className="accent-[#8b5cf6]"
                        onChange={(e) => setAutoRefresh(e.target.checked)} />
                      auto
                    </label>
                  </div>
                </div>
                <div className="min-h-0 flex-1 overflow-auto p-3">
                  <AnimatePresence>
                    {filtered.map((i, k) => (
                      <motion.button key={i.id} onClick={() => setSel(i.id)} layout
                        initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }}
                        transition={{ delay: Math.min(k, 8) * 0.03 }} whileHover={{ x: 3 }}
                        className={`relative mb-2 block w-full overflow-hidden rounded-xl border p-3 text-left transition
                          ${i.id === sel ? "border-accent/60 bg-accent/5 shadow-glow" : "border-line bg-ink-800/50 hover:border-accent-soft/50"}`}>
                        <span className={`absolute left-0 top-0 h-full w-1 ${i.severity === "SEV-1" ? "bg-sev1" : i.severity === "SEV-2" ? "bg-sev2" : "bg-sev3"}`} />
                        <div className="flex items-center justify-between pl-1">
                          <b className="text-sm text-slate-100">{i.id}</b><SevChip s={i.severity} />
                        </div>
                        <div className="truncate pl-1 text-xs text-slate-400">{i.title}</div>
                        <div className="flex items-center justify-between pl-1 pt-1.5">
                          <StatusTag s={i.status} />
                          <span className="text-[10px] text-slate-600">{relTime(i.window.end)}</span>
                        </div>
                      </motion.button>
                    ))}
                  </AnimatePresence>
                  {list.length === 0 && (
                    <div className="p-6 text-center text-sm text-slate-600">
                      No incidents on the board.<br />
                      {can(user?.role, "seed") ? "Replay a scenario to generate live telemetry." : "Waiting for detection…"}
                    </div>
                  )}
                  {list.length > 0 && filtered.length === 0 && (
                    <div className="p-6 text-center text-sm text-slate-600">No incidents match this filter.</div>
                  )}
                </div>
              </aside>

              <main className="min-h-0 overflow-auto p-6">
                <AnimatePresence mode="wait">
                  {!inc ? (
                    <motion.div key="empty" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                      className="flex h-full items-center justify-center text-slate-600">
                      Select an incident to inspect the evidence chain
                    </motion.div>
                  ) : (
                    <motion.div key={inc.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
                      <Detail inc={inc} role={user?.role} act={act} catalog={catalog} />
                    </motion.div>
                  )}
                </AnimatePresence>
              </main>
            </div>
          )}
        </motion.div>
      </AnimatePresence>

      {replayOpen && (
        <ReplayDialog catalog={catalog} onClose={() => setReplayOpen(false)}
          onRun={async (s) => { setReplayOpen(false); await act(() => api.ingest(s.id), `Detected ${s.id} — ${s.title}`); }} />
      )}
    </div>
  );
}

export function relTime(iso: string): string {
  const d = new Date(iso);
  const diffMin = Math.round((Date.now() - d.getTime()) / 60000);
  if (diffMin < 60) return `${diffMin} min ago`;
  if (diffMin < 1440) return `${Math.round(diffMin / 60)} h ago`;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export function bst(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { timeZone: "Asia/Dhaka", hour12: false });
}

function Pill({ label, value, tone }: { label: string; value: number; tone?: "sev1" | "good" }) {
  return (
    <span className="text-slate-500">{label} <b className={tone === "sev1" ? "text-sev1" : tone === "good" ? "text-good" : "text-slate-200"}>{value}</b></span>
  );
}

function Detail({ inc, role, act, catalog }:
  { inc: Incident; role?: string; act: (fn: () => Promise<Incident | undefined>, ok?: string) => void; catalog: ScenarioMeta[] }) {
  const ind = inc.indicator, at = inc.attribution, bl = inc.blast, pl = inc.plan;
  const verified = !!inc.recovery?.verified;
  const meta = catalog.find((c) => c.id === inc.scenario);
  const guidance = nextStep(inc);
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-slate-100">{inc.id}</h1>
        <SevChip s={inc.severity} /><StatusTag s={inc.status} />
        <span className="text-sm text-slate-400">{inc.title}</span>
        <span className="ml-auto text-xs text-slate-500">window {bst(inc.window.start)} → {bst(inc.window.end)} BST</span>
      </div>

      {guidance && (
        <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}
          className={`rounded-xl2 border p-3.5 text-sm ${guidance.tone}`}>
          <div className="flex items-start gap-2.5">
            <span className="mt-0.5 text-base">{guidance.icon}</span>
            <div>
              <div className="font-semibold">{guidance.title}</div>
              <div className="mt-0.5 text-[13px] opacity-90">{guidance.body}</div>
            </div>
          </div>
        </motion.div>
      )}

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
              <dt>commit</dt><dd><code className="mono-code">{at.change_event}</code> · {at.author} · {bst(at.committed_at ?? "")} BST</dd>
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
        {pl.actions.length > 0 && (
          <dl className="kv mt-2">
            <dt>action</dt><dd><code className="mono-code">{pl.actions[0].action}</code> · {pl.actions[0].ladder_level} · {pl.actions[0].idempotency_class} · {pl.actions[0].reversible ? "reversible" : "irreversible"}</dd>
            <dt>rationale</dt><dd>{pl.actions[0].rationale}</dd>
          </dl>
        )}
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
          <ActBtn primary show={inc.status === "AWAITING_APPROVAL"} ok={can(role, "approve")} onClick={() => act(() => api.approve(inc.id), "Approved — execute next")}>Approve</ActBtn>
          <ActBtn show={inc.status === "AWAITING_APPROVAL"} ok={can(role, "reject")} onClick={() => act(() => api.reject(inc.id, "operator rejected after review"), "Rejected — back to manual review")}>Reject</ActBtn>
          <ActBtn show={inc.status === "EXECUTING"} ok={can(role, "execute")} onClick={() => act(() => api.execute(inc.id), "Executed — idempotent; replay shows no re-apply")}>Execute</ActBtn>
          <ActBtn show={inc.status === "VERIFYING"} ok={can(role, "verify")} onClick={() => act(() => api.verify(inc.id), "Verified recovery")}>Verify recovery</ActBtn>
          <ActBtn show={inc.status === "VERIFYING" && verified} ok={can(role, "close")} onClick={() => act(() => api.close(inc.id), "Incident resolved")}>Close</ActBtn>
        </div>
      </Card>

      {meta && (
        <Card title="Scenario context" icon="🎬" i={6}>
          <div className="text-sm text-slate-300">{meta.blurb}</div>
          <div className="mt-1.5 text-xs text-slate-500">watch for: {meta.watch} · demonstrates {meta.requirements.join(", ")}</div>
        </Card>
      )}

      <Card title="History (audit trail)" icon="📜" i={7}>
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

function nextStep(inc: Incident): { icon: string; title: string; body: string; tone: string } | null {
  switch (inc.status) {
    case "AWAITING_APPROVAL":
      return {
        icon: "🖐", title: "Your call — the platform is holding",
        tone: "border-sev2/40 bg-sev2/10 text-sev2",
        body: `A guardrail stopped this from executing on its own: ${inc.plan.disposition_reason}. Review the evidence, then Approve to let the rollback run, or Reject to send it back to manual review.`,
      };
    case "EXECUTING":
      return {
        icon: "⚡", title: "Ready to execute",
        tone: "border-accent/40 bg-accent/10 text-accent-soft",
        body: "The rollback is approved and idempotent — press Execute. Press it twice to see the idempotency key return the original outcome without re-applying (R5).",
      };
    case "VERIFYING":
      return {
        icon: "👀", title: "Watch the indicator recover",
        tone: "border-sev3/40 bg-sev3/10 text-sev3",
        body: "Remediation ran. Verify re-observes the indicator before anything may be called closed — a successful action is not a recovery.",
      };
    case "ESCALATED":
      return {
        icon: "🚨", title: "Escalated to a human",
        tone: "border-sev1/40 bg-sev1/10 text-sev1",
        body: inc.attribution.attributed
          ? "The platform refused to act on its own — a human or another controller owns this outcome. Inspect the failed guards below before deciding."
          : `Attribution declined: ${inc.attribution.decline_reason ?? "insufficient evidence"}. The missing evidence is named below — this is the designed path, not a failure.`,
      };
    case "NEEDS_REVIEW":
      return {
        icon: "✍️", title: "In manual review",
        tone: "border-line text-slate-300",
        body: "An operator rejected the automated plan. The incident stays open with all evidence preserved until a human resolves it.",
      };
    case "RESOLVED":
      return {
        icon: "✅", title: "Closed after verified recovery",
        tone: "border-good/40 bg-good/10 text-good",
        body: `Verified by re-observing the indicator${inc.closure ? ` — closed by ${inc.closure.by}` : ""}. Budget consumed: ${(inc.indicator.budget_consumed_fraction * 100).toFixed(2)}%.`,
      };
    default:
      return null;
  }
}

function ActBtn({ show, ok, primary, onClick, children }:
  { show: boolean; ok: boolean; primary?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <motion.button whileTap={{ scale: 0.96 }} className={`btn ${primary ? "btn-primary sheen-hover" : ""}`}
      disabled={!(show && ok)} onClick={onClick}>{children}</motion.button>
  );
}

import { useEffect, useState, useCallback } from "react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import type { Incident } from "../types";
import { Card, SevChip, Stat, StatusTag, pct } from "../ui";
import Agent from "./Agent";
import Collect from "./Collect";
import Analysis from "./Analysis";

type View = "incidents" | "agent" | "collect" | "analysis";

export default function Console() {
  const { user, logout } = useAuth();
  const [view, setView] = useState<View>("incidents");
  const [scenarios, setScenarios] = useState<string[]>([]);
  const [list, setList] = useState<Incident[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [inc, setInc] = useState<Incident | null>(null);
  const [err, setErr] = useState("");

  const refresh = useCallback(async () => {
    try { setList(await api.listIncidents()); } catch (e: any) { setErr(e.message); }
  }, []);

  useEffect(() => { api.scenarios().then(setScenarios).catch(() => {}); refresh(); }, [refresh]);
  useEffect(() => { if (sel) api.getIncident(sel).then(setInc).catch((e) => setErr(e.message)); }, [sel]);

  const act = async (fn: () => Promise<Incident>) => {
    setErr("");
    try { const u = await fn(); setInc(u); await refresh(); if (u?.id) setSel(u.id); }
    catch (e: any) { setErr(`${e.status || ""} ${e.message}`); }
  };

  const seed = (s: string) => act(() => api.ingest(s));

  const stats = {
    sev1: list.filter((i) => i.severity === "SEV-1").length,
    open: list.filter((i) => !["RESOLVED"].includes(i.status)).length,
    escalated: list.filter((i) => i.status === "ESCALATED").length,
  };

  return (
    <div className="flex h-screen flex-col">
      {/* top bar */}
      <header className="flex items-center gap-3 border-b border-line bg-ink-900/80 px-5 py-3 backdrop-blur">
        <span className="text-xl">🫖</span>
        <div>
          <div className="text-sm font-bold leading-none text-slate-100">CHA-BAGAN OPS AI</div>
          <div className="text-[11px] text-slate-500">Observe → Attribute → Decide → Remediate → Verify</div>
        </div>
        <nav className="ml-4 flex gap-1">
          {(["incidents", "agent", "collect", "analysis"] as View[]).map((v) => (
            <button key={v} onClick={() => setView(v)}
              className={`rounded-lg px-3 py-1 text-sm capitalize transition ${view === v ? "bg-accent/15 text-accent-soft" : "text-slate-400 hover:text-slate-200"}`}>
              {v === "agent" ? "🤖 Agent" : v === "collect" ? "🛰 Collect" : v === "analysis" ? "🔬 Analysis" : "📋 Incidents"}
            </button>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-4 text-sm">
          <span className="hidden gap-3 sm:flex">
            <span className="text-slate-500">SEV-1 <b className="text-sev1">{stats.sev1}</b></span>
            <span className="text-slate-500">open <b className="text-slate-200">{stats.open}</b></span>
            <span className="text-slate-500">escalated <b className="text-sev1">{stats.escalated}</b></span>
          </span>
          <span className="chip border-accent/40 bg-accent/10 text-accent-soft">{user?.name} · {user?.role}</span>
          <button className="btn" onClick={logout}>Sign out</button>
        </div>
      </header>

      {err && <div className="bg-sev1/10 px-5 py-1.5 text-xs text-sev1">{err}</div>}

      {view === "agent" && <div className="min-h-0 flex-1 overflow-auto"><Agent /></div>}
      {view === "collect" && <div className="min-h-0 flex-1 overflow-auto"><Collect /></div>}
      {view === "analysis" && <div className="min-h-0 flex-1 overflow-auto"><Analysis /></div>}

      <div className={`${view === "incidents" ? "grid" : "hidden"} min-h-0 flex-1 grid-cols-[300px_1fr]`}>
        {/* sidebar */}
        <aside className="flex min-h-0 flex-col border-r border-line bg-ink-900/40">
          <div className="border-b border-line p-4">
            <div className="label mb-2">Seed a scenario</div>
            <div className="flex flex-wrap gap-1.5">
              {scenarios.map((s) => (
                <button key={s} className="btn px-2.5 py-1" disabled={!can(user?.role, "seed")} onClick={() => seed(s)}>{s}</button>
              ))}
            </div>
            {can(user?.role, "reset") && (
              <button className="btn mt-2 w-full justify-center" onClick={() => act(async () => { await api.reset(); setInc(null); setSel(null); return undefined as any; })}>Reset all</button>
            )}
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-3">
            {list.length === 0 && <div className="p-4 text-sm text-slate-500">No incidents. Seed A–H above.</div>}
            {list.map((i) => (
              <button key={i.id} onClick={() => setSel(i.id)}
                className={`mb-2 block w-full rounded-lg border p-3 text-left transition animate-slide-in ${i.id === sel ? "border-accent bg-accent/5" : "border-line bg-ink-800/60 hover:border-accent-soft"}`}>
                <div className="flex items-center justify-between">
                  <b className="text-sm text-slate-100">{i.id}</b><SevChip s={i.severity} />
                </div>
                <div className="mt-0.5 truncate text-xs text-slate-500">{i.title}</div>
                <div className="mt-1"><StatusTag s={i.status} /></div>
              </button>
            ))}
          </div>
        </aside>

        {/* detail */}
        <main className="min-h-0 overflow-auto p-5">
          {!inc ? (
            <div className="flex h-full items-center justify-center text-slate-600">Select an incident</div>
          ) : (
            <Detail inc={inc} role={user?.role} act={act} />
          )}
        </main>
      </div>
    </div>
  );
}

function Detail({ inc, role, act }: { inc: Incident; role?: string; act: (fn: () => Promise<Incident>) => void }) {
  const ind = inc.indicator, at = inc.attribution, bl = inc.blast, pl = inc.plan;
  const verified = !!inc.recovery?.verified;
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-bold text-slate-100">{inc.id}</h1>
        <SevChip s={inc.severity} /><StatusTag s={inc.status} />
        <span className="text-sm text-slate-500">{inc.title}</span>
      </div>
      <p className="text-sm text-slate-400">{inc.severity_reason}</p>

      {/* AI narrative */}
      <Card title="AI Reasoning" icon="🧠" right={<span className="chip border-line text-slate-400">{inc.reasoning?.adapter}{inc.reasoning?.injection_flagged ? " · injection flagged" : ""}</span>}>
        <p className="text-sm leading-relaxed text-slate-200">{inc.narrative}</p>
        {inc.reasoning?.abstain && <p className="mt-2 text-xs text-sev2">⚠ low confidence — routed to manual review (input preserved)</p>}
      </Card>

      {/* R1 indicator */}
      <Card title="R1 · Indicator (honest edge SLI)" icon="📈">
        <div className="flex flex-wrap items-end gap-6">
          <Stat label="raw (dashboard)" value={pct(ind.raw_error_rate)} tone="bad" />
          <div className="pb-1 text-xl text-slate-600">→</div>
          <Stat label="user-visible (edge)" value={pct(ind.user_error_rate)} tone={ind.pages ? "bad" : "good"} />
          <Stat label="burn rate" value={`${ind.burn_rate}×`} />
          <Stat label="pages?" value={ind.pages ? "YES" : "no"} tone={ind.pages ? "bad" : "good"} />
        </div>
        <div className="mt-1 text-[11px] text-slate-500">{ind.window_note} · threshold {ind.page_threshold}×</div>
        {ind.exclusions.length > 0 && (
          <table className="mt-3 w-full text-sm">
            <thead><tr className="text-slate-500"><th className="text-left font-normal">exclusion</th><th className="text-left font-normal">removed</th><th className="text-left font-normal">errors</th><th className="text-left font-normal">indicator without it</th></tr></thead>
            <tbody>{ind.exclusions.map((e) => (
              <tr key={e.id} className="border-t border-line/60"><td>{e.id}</td><td>{e.removed}</td><td>{e.removed_errors}</td><td className="text-slate-500">{pct(ind.without_exclusion[e.id] ?? 0)}</td></tr>
            ))}</tbody>
          </table>
        )}
      </Card>

      {/* R2 attribution */}
      <Card title={`R2 · Attribution ${at.attributed ? `[${at.confidence}]` : "[declined]"}`} icon="🔎">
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

      {/* R3 severity */}
      <Card title="R3 · Blast radius & severity" icon="💥">
        <dl className="kv">
          <dt>severity</dt><dd><SevChip s={bl.severity} /> <span className="text-slate-400">{bl.severity_reason}</span></dd>
          <dt>affected services</dt><dd>{bl.affected_services.join(", ") || "—"}</dd>
          <dt>affected routes</dt><dd>{bl.affected_routes.join(", ") || "—"}</dd>
          <dt>user / internal rate</dt><dd>{pct(bl.user_visible_error_rate)} / {bl.internal_error_rate != null ? pct(bl.internal_error_rate) : "—"}</dd>
          <dt>amplification</dt><dd>{bl.amplification_factor ? `×${bl.amplification_factor} ${JSON.stringify(bl.amplification_counters)}` : "—"}</dd>
        </dl>
      </Card>

      {/* R4 plan + safety chain */}
      <Card title="R4 · Plan & safety chain" icon="🛡" right={<StatusTag s={pl.disposition.toUpperCase()} />}>
        <div className="text-sm text-slate-400">{pl.disposition_reason}</div>
        <dl className="kv mt-2">
          <dt>action</dt><dd><code className="mono-code">{pl.actions[0].action}</code> ({pl.actions[0].ladder_level}, {pl.actions[0].idempotency_class}, {pl.actions[0].reversible ? "reversible" : "irreversible"})</dd>
          <dt>rationale</dt><dd>{pl.actions[0].rationale}</dd>
        </dl>
        <div className="label mt-3">safety chain</div>
        <div className="mt-1 space-y-0.5">
          {pl.guard_trail.map((g, k) => (
            <div key={k} className="text-xs"><span className={g.passed ? "text-good" : "text-sev1"}>{g.passed ? "✓" : "✗"}</span> {g.guard} <span className="text-slate-500">— {g.reason}</span></div>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <button className="btn btn-primary" disabled={!(inc.status === "AWAITING_APPROVAL" && can(role, "approve"))} onClick={() => act(() => api.approve(inc.id))}>Approve</button>
          <button className="btn" disabled={!(inc.status === "AWAITING_APPROVAL" && can(role, "reject"))} onClick={() => act(() => api.reject(inc.id, "operator rejected"))}>Reject</button>
          <button className="btn" disabled={!(inc.status === "EXECUTING" && can(role, "execute"))} onClick={() => act(() => api.execute(inc.id))}>Execute</button>
          <button className="btn" disabled={!(inc.status === "VERIFYING" && can(role, "verify"))} onClick={() => act(() => api.verify(inc.id))}>Verify recovery</button>
          <button className="btn" disabled={!(inc.status === "VERIFYING" && verified && can(role, "close"))} onClick={() => act(() => api.close(inc.id))}>Close</button>
        </div>
      </Card>

      {/* history */}
      <Card title="History (audit trail)" icon="📜">
        <div className="space-y-1">
          {(inc.history ?? []).map((h, k) => (
            <div key={k} className="grid grid-cols-[180px_90px_1fr] gap-2 text-xs">
              <span className="text-accent-soft">{h.event_type}</span>
              <span className="text-slate-500">{h.actor ?? ""}</span>
              <span className="text-slate-400">{h.note}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

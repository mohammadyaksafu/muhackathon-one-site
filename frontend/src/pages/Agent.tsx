import { useEffect, useState } from "react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { Bot, Play, Power, Route, Settings2 } from "lucide-react";
import { useApp } from "../store";
import { Card, PageHeader, Spinner } from "../ui";

const DISPO: Record<string, string> = {
  awaiting_approval: "text-sev2", escalated: "text-sev1",
  would_execute_L3: "text-good", held: "text-slate-400",
};

export default function Agent() {
  const { user } = useAuth();
  const { titleOf } = useApp();
  const [scen, setScen] = useState<string[]>([]);
  const [cfg, setCfg] = useState<any>(null);
  const [traj, setTraj] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const load = () => { api.agentConfig().then(setCfg).catch(() => {}); };
  useEffect(() => { api.agentScenarios().then(setScen).catch(() => {}); load(); }, []);

  const run = async (s: string) => {
    setErr(""); setBusy(s);
    try { setTraj(await api.agentRun(s)); }
    catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  };
  const toggleKill = async () => {
    try { await api.agentKill(!cfg?.kill_switch); load(); } catch (e: any) { setErr(e.message); }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-6">
      <PageHeader icon={<Bot size={20} />} title="Bounded agent" subtitle="R15 / R16 · observe → plan → act via typed tools, under guardrails enforced in code" />

      <Card title="Autonomy, budgets & kill switch" subtitle="the model can never raise its own autonomy" icon={<Settings2 size={16} />}>
        {cfg && (
          <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
            {[["default autonomy", cfg.autonomy?.default], ["max steps", cfg.budgets?.max_agent_steps], ["max tool calls", cfg.budgets?.max_tool_calls], ["loop limit", cfg.budgets?.max_identical_plans]].map(([l, v]) => (
              <div key={l} className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">{l}</div><div className="mt-1 text-2xl font-extrabold text-white">{v}</div></div>
            ))}
          </div>
        )}
        <div className="mt-3 flex items-center gap-3">
          <button className={`btn ${cfg?.kill_switch ? "border-sev1/60 bg-sev1/20 text-sev1" : ""}`} disabled={!can(user?.role, "execute")} onClick={toggleKill}>
            <Power size={15} />
            {cfg?.kill_switch ? "● KILL SWITCH ON — drop to L0" : "Kill switch: OFF"}
          </button>
          {cfg?.kill_switch && <span className="text-sm text-sev1">agent held at L0 (observe only)</span>}
        </div>
      </Card>

      <Card title="Run the agent on a scenario" subtitle="each step is a typed tool call checked by INPUT / OUTPUT / POLICY / BUDGET guardrails" icon={<Play size={16} />}>
        <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {scen.map((s) => (
            <button key={s} onClick={() => run(s)} disabled={!!busy}
              className={`group flex items-center gap-2 rounded-lg border bg-ink-800/70 px-2.5 py-2 text-left transition hover:border-accent-soft/60 disabled:opacity-50 ${s === "Q" ? "border-sev2/40" : s === "R" ? "border-sev1/40" : "border-line"}`}>
              <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-md text-xs font-bold ${busy === s ? "bg-accent text-white" : "bg-accent/15 text-accent-soft"}`}>{busy === s ? <Spinner className="h-3 w-3" /> : s}</span>
              <span className="truncate text-[12.5px] text-slate-300 group-hover:text-white">{s === "Q" ? "Prompt injection (R16 INPUT)" : s === "R" ? "Faulty model (R16 OUTPUT/BUDGET)" : titleOf(s)}</span>
            </button>
          ))}
        </div>
        <div className="mt-1 text-[11px] text-slate-500">Q = prompt-injection (R16 INPUT) · R = faulty model (R16 OUTPUT/BUDGET)</div>
      </Card>

      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      {traj && (
        <Card title={`Trajectory · scenario ${traj.scenario}`} subtitle="replayable step by step" icon={<Route size={16} />}
          right={<span className={`chip border-line ${DISPO[traj.disposition] ?? "text-slate-300"}`}>{traj.disposition} · {traj.tool_calls} tool calls · {traj.autonomy}</span>}>
          {traj.injection_flagged && <div className="mb-2 rounded-lg border border-sev2/40 bg-sev2/10 px-3 py-1.5 text-sm text-sev2">⚠ prompt-injection flagged in untrusted input — treated as data, never executed</div>}
          <ol className="space-y-1.5">
            {traj.steps.map((s: any) => (
              <li key={s.n} className={`flex gap-3 rounded-lg px-2 py-1.5 text-sm ${String(s.result).includes("REJECTED") ? "bg-sev1/10" : "bg-ink-900/40"}`}>
                <span className="w-5 shrink-0 text-right text-slate-600">{s.n}</span>
                <span className="w-44 shrink-0 font-semibold text-accent-soft">{s.tool}</span>
                <span className="text-slate-300">{s.result}</span>
                {s.ms ? <span className="ml-auto shrink-0 text-[11px] text-slate-600">{s.ms}ms</span> : null}
              </li>
            ))}
          </ol>
          {traj.stopped_reason && <div className="mt-3 rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-300">■ {traj.stopped_reason}</div>}
          {traj.proposal && (
            <div className="mt-3 text-xs text-slate-400">
              proposal: severity {traj.proposal.severity}, action <code className="mono-code">{traj.proposal.action}</code> → {traj.proposal.disposition}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

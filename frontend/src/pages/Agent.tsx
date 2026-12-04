import { useEffect, useState } from "react";
import { api, type ScenarioMeta } from "../api";
import { can, useAuth } from "../auth";
import { Card } from "../ui";

const DISPO: Record<string, string> = {
  awaiting_approval: "text-sev2", escalated: "text-sev1",
  would_execute_L3: "text-good", held: "text-slate-400",
};

export default function Agent() {
  const { user } = useAuth();
  const [scen, setScen] = useState<string[]>([]);
  const [catalog, setCatalog] = useState<ScenarioMeta[]>([]);
  const [cfg, setCfg] = useState<any>(null);
  const [traj, setTraj] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const load = () => { api.agentConfig().then(setCfg).catch(() => {}); };
  useEffect(() => {
    api.agentScenarios().then(setScen).catch(() => {});
    api.scenarioCatalog().then(setCatalog).catch(() => {});
    load();
  }, []);

  const metaFor = (s: string) => catalog.find((c) => c.id === s);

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
    <div className="mx-auto max-w-4xl space-y-4 p-5">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-bold text-slate-100">🤖 Bounded Agent</h1>
        <span className="text-sm text-slate-500">R15 / R16 · observe → plan → act via typed tools, under guardrails</span>
      </div>

      <Card title="Autonomy, budgets & kill switch" icon="⚙">
        {cfg && (
          <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
            <div><div className="label">default autonomy</div><div className="text-slate-100">{cfg.autonomy?.default}</div></div>
            <div><div className="label">max steps</div><div className="text-slate-100">{cfg.budgets?.max_agent_steps}</div></div>
            <div><div className="label">max tool calls</div><div className="text-slate-100">{cfg.budgets?.max_tool_calls}</div></div>
            <div><div className="label">loop limit</div><div className="text-slate-100">{cfg.budgets?.max_identical_plans}</div></div>
          </div>
        )}
        <div className="mt-3 flex items-center gap-3">
          <button className={`btn ${cfg?.kill_switch ? "btn-primary" : ""}`} disabled={!can(user?.role, "execute")} onClick={toggleKill}>
            {cfg?.kill_switch ? "● KILL SWITCH ON — drop to L0" : "Kill switch: OFF"}
          </button>
          {cfg?.kill_switch && <span className="text-sm text-sev1">agent held at L0 (observe only)</span>}
        </div>
      </Card>

      <Card title="Run the agent on a scenario" icon="▶">
        <div className="flex flex-wrap gap-1.5">
          {scen.map((s) => {
            const m = metaFor(s);
            return (
              <button key={s} title={m ? `${m.title} — ${m.blurb}` : `scenario ${s}`}
                className={`btn px-2.5 py-1 ${busy === s ? "animate-pulse2" : ""} ${s === "Q" ? "border-sev2/40" : s === "R" ? "border-sev1/40" : ""}`}
                onClick={() => run(s)}>
                {s}{s === "Q" ? " ⚠inj" : s === "R" ? " ⚠fault" : ""}
              </button>
            );
          })}
        </div>
        <div className="mt-1 text-[11px] text-slate-500">
          Q = prompt-injection (R16 INPUT) · R = faulty model (R16 OUTPUT/BUDGET) · hover a button for what the scenario demonstrates
        </div>
      </Card>

      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      {traj && (
        <Card title={`Trajectory · scenario ${traj.scenario}`} icon="🧭"
          right={<span className={`chip border-line ${DISPO[traj.disposition] ?? "text-slate-300"}`}>{traj.disposition} · {traj.tool_calls} tool calls · {traj.autonomy}</span>}>
          {traj.injection_flagged && <div className="mb-2 rounded-lg border border-sev2/40 bg-sev2/10 px-3 py-1.5 text-sm text-sev2">⚠ prompt-injection flagged in untrusted input — treated as data, never executed</div>}
          <ol className="space-y-1.5">
            {traj.steps.map((s: any) => (
              <li key={s.n} className="flex gap-3 text-sm">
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

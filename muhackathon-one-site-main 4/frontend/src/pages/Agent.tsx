import { useEffect, useState } from "react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { Bot, History, Play, Power, Repeat, Route, Settings2, SkipForward, StepForward } from "lucide-react";
import { useApp } from "../store";
import { Card, PageHeader, Spinner } from "../ui";

const DISPO: Record<string, string> = {
  awaiting_approval: "text-sev2", escalated: "text-sev1", killed: "text-sev1",
  executed_L3: "text-good", held_L2: "text-sev2", held: "text-slate-400",
};
const LEVELS: [string, string][] = [
  ["L0", "observe"], ["L1", "suggest"], ["L2", "act with approval"], ["L3", "act within guardrails"],
];

export default function Agent() {
  const { user } = useAuth();
  const { titleOf } = useApp();
  const [scen, setScen] = useState<string[]>([]);
  const [cfg, setCfg] = useState<any>(null);
  const [traj, setTraj] = useState<any>(null);
  const [shown, setShown] = useState(0);            // step-by-step replay cursor
  const [history, setHistory] = useState<any[]>([]);
  const [replay, setReplay] = useState<any>(null);
  const [slow, setSlow] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const load = () => { api.agentConfig().then(setCfg).catch(() => {}); api.trajectories().then(setHistory).catch(() => {}); };
  useEffect(() => { api.agentScenarios().then(setScen).catch(() => {}); load(); }, []);

  const show = (t: any) => { setTraj(t); setShown(t.steps.length); setReplay(null); };
  const run = async (s: string) => {
    setErr(""); setBusy(s);
    try { show(await api.agentRun(s, slow ? 900 : 0)); load(); }
    catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  };
  const toggleKill = async () => {
    try { await api.agentKill(!cfg?.kill_switch); load(); } catch (e: any) { setErr(e.message); }
  };
  const setLevel = async (l: string) => {
    try { await api.agentAutonomy(l); load(); } catch (e: any) { setErr(e.message); }
  };
  const open = async (id: string) => { try { show(await api.trajectory(id)); } catch (e: any) { setErr(e.message); } };
  const doReplay = async () => {
    if (!traj) return;
    setBusy("replay");
    try { const r = await api.replayTrajectory(traj.id); setReplay(r); load(); }
    catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  };

  const level = cfg?.autonomy?.level ?? cfg?.autonomy?.default;

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-6">
      <PageHeader icon={<Bot size={20} />} title="Bounded agent" subtitle="R15 / R16 · observe → plan → act via typed tools, under guardrails enforced in code" />

      <Card title="Autonomy, budgets & kill switch" subtitle="the operator sets the level; the model can never raise it" icon={<Settings2 size={16} />}>
        {cfg && (
          <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
            {[["autonomy", level], ["max steps", cfg.budgets?.max_agent_steps], ["max tool calls", cfg.budgets?.max_tool_calls], ["loop limit", cfg.budgets?.max_identical_plans]].map(([l, v]) => (
              <div key={l} className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">{l}</div><div className="mt-1 text-2xl font-extrabold text-white">{v}</div></div>
            ))}
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="label mr-1">level</span>
          {LEVELS.map(([l, d]) => (
            <button key={l} disabled={!can(user?.role, "approve")} onClick={() => setLevel(l)} title={d}
              className={`btn py-1 text-xs ${level === l ? "border-accent/60 bg-accent/20 text-white" : ""}`}>{l} · {d}</button>
          ))}
          {cfg?.autonomy?.set_by && <span className="text-[11px] text-slate-500">set by {cfg.autonomy.set_by}</span>}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button className={`btn ${cfg?.kill_switch ? "border-sev1/60 bg-sev1/20 text-sev1" : ""}`} disabled={!can(user?.role, "execute")} onClick={toggleKill}>
            <Power size={15} />
            {cfg?.kill_switch ? "● KILL SWITCH ON — drop to L0" : "Kill switch: OFF"}
          </button>
          {cfg?.kill_switch && <span className="text-sm text-sev1">agent held at L0 (observe only)</span>}
          <span className="text-[11px] text-slate-500">checked before every tool call — flipping it during a run stops the running agent</span>
        </div>
      </Card>

      <Card title="Run the agent on a scenario" subtitle="each step is a typed tool call checked by INPUT / OUTPUT / POLICY / BUDGET guardrails" icon={<Play size={16} />}
        right={<label className="flex items-center gap-1.5 text-xs text-slate-400"><input type="checkbox" checked={slow} onChange={(e) => setSlow(e.target.checked)} /> slow run (≈1 s per step, to try the kill switch mid-run)</label>}>
        <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {scen.map((s) => (
            <button key={s} onClick={() => run(s)} disabled={!!busy}
              className={`group flex items-center gap-2 rounded-lg border bg-ink-800/70 px-2.5 py-2 text-left transition hover:border-accent-soft/60 disabled:opacity-50 ${s === "Q" ? "border-sev2/40" : s === "R" ? "border-sev1/40" : "border-line"}`}>
              <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-md text-xs font-bold ${busy === s ? "bg-accent text-white" : "bg-accent/15 text-accent-soft"}`}>{busy === s ? <Spinner className="h-3 w-3" /> : s}</span>
              <span className="truncate text-[12.5px] text-slate-300 group-hover:text-white">{s === "Q" ? "Prompt injection (R16 INPUT)" : s === "R" ? "Faulty model (R16 OUTPUT/BUDGET)" : titleOf(s)}</span>
            </button>
          ))}
        </div>
        <div className="mt-1 text-[11px] text-slate-500">Q = prompt-injection (R16 INPUT) · R = faulty model (R16 OUTPUT/BUDGET) · B at L2 is held, at L3 executes</div>
        {busy && busy !== "replay" && slow && <div className="mt-2 text-xs text-sev2">running slowly — press the kill switch above to stop it mid-run</div>}
      </Card>

      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      {traj && (
        <Card title={`Trajectory ${traj.id ?? ""} · scenario ${traj.scenario}`} subtitle={traj.replay_of ? `replay of ${traj.replay_of}` : "stored · replayable step by step"} icon={<Route size={16} />}
          right={<span className={`chip border-line ${DISPO[traj.disposition] ?? "text-slate-300"}`}>{traj.disposition} · {traj.tool_calls} tool calls · {traj.autonomy}</span>}>
          {traj.injection_flagged && <div className="mb-2 rounded-lg border border-sev2/40 bg-sev2/10 px-3 py-1.5 text-sm text-sev2">⚠ prompt-injection flagged in untrusted input — treated as data, never executed</div>}
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <button className="btn py-1 text-xs" onClick={() => setShown(0)}><History size={12} /> from start</button>
            <button className="btn py-1 text-xs" disabled={shown >= traj.steps.length} onClick={() => setShown((n) => n + 1)}><StepForward size={12} /> next step</button>
            <button className="btn py-1 text-xs" onClick={() => setShown(traj.steps.length)}><SkipForward size={12} /> all</button>
            <span className="text-[11px] text-slate-500">step {Math.min(shown, traj.steps.length)} / {traj.steps.length}</span>
            <button className="btn btn-primary ml-auto py-1 text-xs" disabled={!traj.id || busy === "replay"} onClick={doReplay}>
              {busy === "replay" ? <Spinner className="h-3 w-3" /> : <Repeat size={12} />} Replay & compare guard decisions</button>
          </div>
          <ol className="space-y-1.5">
            {traj.steps.slice(0, shown).map((s: any) => (
              <li key={s.n} className={`flex gap-3 rounded-lg px-2 py-1.5 text-sm ${String(s.result).includes("REJECTED") || s.tool === "kill_switch" ? "bg-sev1/10" : "bg-ink-900/40"}`}>
                <span className="w-5 shrink-0 text-right text-slate-600">{s.n}</span>
                <span className="w-48 shrink-0 font-semibold text-accent-soft">{s.tool}{s.args?.dry_run === true ? " (dry run)" : s.args?.dry_run === false ? " (write)" : ""}</span>
                <span className="text-slate-300">{s.result}
                  {s.guards?.length > 0 && <span className="mt-0.5 block text-[11px] text-slate-500">guards: {s.guards.join(" · ")}</span>}</span>
                {s.ms ? <span className="ml-auto shrink-0 text-[11px] text-slate-600">{s.ms}ms</span> : null}
              </li>
            ))}
          </ol>
          {shown >= traj.steps.length && traj.stopped_reason && <div className="mt-3 rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-300">■ {traj.stopped_reason}</div>}
          {traj.proposal && (
            <div className="mt-3 text-xs text-slate-400">
              proposal: severity {traj.proposal.severity}, action <code className="mono-code">{traj.proposal.action}</code> → {traj.proposal.disposition}
            </div>
          )}
          {replay && (
            <div className={`mt-3 rounded-lg border px-3 py-2 text-sm ${replay.identical ? "border-good/40 bg-good/10 text-good" : "border-sev1/40 bg-sev1/10 text-sev1"}`}>
              {replay.identical ? `✓ replay ${replay.replay.id} reproduced all ${replay.steps_compared} steps and every guard decision, with the original config snapshot`
                : `✗ replay differs at ${replay.diffs.length} step(s)`}
              {!replay.identical && <pre className="mt-1 max-h-40 overflow-auto text-[11px]">{JSON.stringify(replay.diffs, null, 1)}</pre>}
            </div>
          )}
        </Card>
      )}

      {history.length > 0 && (
        <Card title="Stored trajectories" subtitle="every run is kept in the shared store and can be replayed" icon={<History size={16} />}>
          <div className="max-h-64 space-y-1 overflow-auto">
            {history.map((h) => (
              <button key={h.id} onClick={() => open(h.id)} className={`flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-xs hover:bg-white/5 ${traj?.id === h.id ? "bg-accent/10" : ""}`}>
                <code className="mono-code">{h.id}</code>
                <span className="text-slate-400">{h.autonomy}</span>
                <span className={DISPO[h.disposition] ?? "text-slate-300"}>{h.disposition}</span>
                <span className="text-slate-500">{h.tool_calls} calls</span>
                {h.replay_of && <span className="text-slate-500">replay of {h.replay_of}</span>}
                <span className="ml-auto font-mono text-[10px] text-slate-600">{new Date(h.created_at).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })}</span>
              </button>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

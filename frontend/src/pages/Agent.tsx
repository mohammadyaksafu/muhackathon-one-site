import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { api } from "../api";
import { can, useAuth } from "../auth";
import {
  Activity, Bot, BrainCircuit, CheckCircle2, FileSearch, GitBranch, Hand, History, ListChecks, Play, Power,
  Repeat, Route, Search, Settings2, ShieldAlert, ShieldCheck, SkipForward, Sparkles, Square, StepForward, Wrench, XCircle, Zap,
} from "lucide-react";
import { useApp } from "../store";
import { Card, PageHeader, Spinner, useToast } from "../ui";
import { useT } from "../i18n";

const DISPO: Record<string, string> = {
  awaiting_approval: "text-sev2", escalated: "text-sev1", killed: "text-sev1", interrupted: "text-sev1",
  executed_L3: "text-good", held_L2: "text-sev2", held: "text-slate-400", pending: "text-accent-soft",
};
const LEVELS: [string, string][] = [
  ["L0", "observe"], ["L1", "suggest"], ["L2", "act with approval"], ["L3", "act within guardrails"],
];
const TOOL_ICON: Record<string, JSX.Element> = {
  query_metrics: <Activity size={14} />, query_logs: <FileSearch size={14} />, get_trace: <Route size={14} />,
  list_changes: <GitBranch size={14} />, propose_attribution: <Search size={14} />, propose_plan: <ListChecks size={14} />,
  apply_simulated_action: <Wrench size={14} />, ask_operator: <Hand size={14} />, kill_switch: <Power size={14} />,
  input_guardrail: <ShieldAlert size={14} />,
};
const PACES: [string, number][] = [["fast", 150], ["normal", 700], ["slow", 1600]];

type Demo = { id: string; scenario: string; level?: string; planner: string; pace: number; label: string; icon: JSX.Element };
const DEMOS: Demo[] = [
  { id: "happy", scenario: "A", level: "L2", planner: "auto", pace: 700, label: "Happy path: investigate → propose → you approve", icon: <CheckCircle2 size={15} /> },
  { id: "conflict", scenario: "G", level: "L2", planner: "auto", pace: 700, label: "Controller conflict: agent escalates instead of acting", icon: <ShieldAlert size={15} /> },
  { id: "inject", scenario: "Q", planner: "rules", pace: 900, label: "Prompt injection in a log is flagged, never followed", icon: <ShieldCheck size={15} /> },
  { id: "fault", scenario: "R", planner: "rules", pace: 900, label: "Bad model output is rejected by named guardrails", icon: <XCircle size={15} /> },
  { id: "kill", scenario: "A", level: "L2", planner: "rules", pace: 1800, label: "Slow run — press Stop to kill it mid-run", icon: <Power size={15} /> },
  { id: "l3", scenario: "B", level: "L3", planner: "auto", pace: 700, label: "L3: dry run first, then act within the hourly budget", icon: <Zap size={15} /> },
];

export default function Agent() {
  const { user } = useAuth();
  const { titleOf, openIncident, refresh } = useApp();
  const toast = useToast();
  const t = useT();
  const [scen, setScen] = useState<string[]>([]);
  const [cfg, setCfg] = useState<any>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [err, setErr] = useState("");

  // live run
  const [scenario, setScenario] = useState("A");
  const [planner, setPlanner] = useState("auto");
  const [pace, setPace] = useState(700);
  const [live, setLive] = useState<any>(null);          // {id, planner, model, note, steps, state, final}
  const [running, setRunning] = useState(false);
  const [incStatus, setIncStatus] = useState<string>("");
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);

  // stored trajectory viewer
  const [traj, setTraj] = useState<any>(null);
  const [shown, setShown] = useState(0);
  const [replay, setReplay] = useState<any>(null);
  const [busy, setBusy] = useState("");

  const load = () => { api.agentConfig().then(setCfg).catch(() => {}); api.trajectories().then(setHistory).catch(() => {}); };
  useEffect(() => {
    api.agentScenarios().then(setScen).catch(() => {});
    load();
    const auto = sessionStorage.getItem("cha_agent_autostart");     // "Run agent" from an incident
    if (auto) { sessionStorage.removeItem("cha_agent_autostart"); setScenario(auto); setTimeout(() => start(auto, "auto", 700), 300); }
    return () => abort.current?.abort();
  }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, [live?.steps?.length]);

  const level = cfg?.autonomy?.level ?? cfg?.autonomy?.default;
  const b = cfg?.budgets ?? {};

  async function start(s = scenario, pl = planner, ms = pace) {
    setErr(""); abort.current?.abort();
    const ctl = new AbortController(); abort.current = ctl;
    setRunning(true); setIncStatus("");
    try {
      const r = await api.agentStart(s, pl, ms);
      setLive({ ...r, scenario: s, steps: [], state: {}, final: null });
      await api.agentStream(r.id, (ev, data) => {
        if (ev === "step") setLive((L: any) => L && L.id === r.id ? { ...L, steps: [...L.steps, data] } : L);
        else if (ev === "state") setLive((L: any) => L && L.id === r.id ? { ...L, state: data } : L);
        else if (ev === "done") {
          setLive((L: any) => L && L.id === r.id ? { ...L, steps: data.steps, state: data, final: data } : L);
          if (data.incident) api.getIncident(data.incident).then((i) => setIncStatus(i.status)).catch(() => {});
        }
      }, ctl.signal);
    } catch (e: any) {
      if (e.name !== "AbortError") setErr(e.message);
    } finally { setRunning(false); load(); refresh(); }
  }

  async function runDemo(d: Demo) {
    try {
      if (cfg?.kill_switch && can(user?.role, "execute")) await api.agentKill(false);
      if (d.level && d.level !== level && can(user?.role, "approve")) await api.agentAutonomy(d.level);
      load();
    } catch (e: any) { setErr(e.message); }
    setScenario(d.scenario); setPlanner(d.planner); setPace(d.pace);
    start(d.scenario, d.planner, d.pace);
  }

  const toggleKill = async (on?: boolean) => {
    try { await api.agentKill(on ?? !cfg?.kill_switch); load(); } catch (e: any) { setErr(e.message); }
  };
  const setLevel = async (l: string) => { try { await api.agentAutonomy(l); load(); } catch (e: any) { setErr(e.message); } };

  async function approveAndExecute(iid: string) {
    setBusy("approve");
    try {
      await api.approve(iid);
      toast("ok", t("Approved — the worker is executing it"));
      const inc = await api.execute(iid, 20000, `agent-${live?.id ?? "x"}`);
      setIncStatus(inc.status); refresh();
    } catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  }

  const show = (x: any) => { setTraj(x); setShown(x.steps.length); setReplay(null); };
  const quick = async (s: string) => {
    setErr(""); setBusy(s);
    try { show(await api.agentRun(s, 0)); load(); } catch (e: any) { setErr(e.message); } finally { setBusy(""); }
  };
  const open = async (id: string) => { try { show(await api.trajectory(id)); } catch (e: any) { setErr(e.message); } };
  const doReplay = async () => {
    if (!traj) return;
    setBusy("replay");
    try { setReplay(await api.replayTrajectory(traj.id)); load(); } catch (e: any) { setErr(e.message); } finally { setBusy(""); }
  };

  const st = live?.state ?? {};
  const fin = live?.final;
  const steps: any[] = live?.steps ?? [];
  const isLLM = String(live?.planner ?? st.planner ?? "").startsWith("llm");
  const label = (s: string) => (s === "Q" ? t("Prompt injection (R16 INPUT)") : s === "R" ? t("Faulty model (R16 OUTPUT/BUDGET)") : titleOf(s));

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <PageHeader icon={<Bot size={20} />} title="Bounded agent" subtitle="R15 / R16 · observe → plan → act via typed tools, under guardrails enforced in code" />

      {/* ---------------- live run ---------------- */}
      <Card title="Live agent run" subtitle="The model is choosing each tool; the code checks every call." icon={<BrainCircuit size={16} />} hover={false}>
        <div className="grid gap-3 lg:grid-cols-[1fr_auto]">
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="label w-28">{t("Scenario")}</span>
              {scen.map((s) => (
                <button key={s} onClick={() => setScenario(s)} disabled={running} title={label(s)}
                  className={`h-8 w-8 rounded-lg border text-xs font-bold transition ${scenario === s ? "border-accent bg-accent/25 text-white" : "border-line bg-ink-800/70 text-slate-400 hover:text-white"}`}>{s}</button>
              ))}
              <span className="ml-1 truncate text-xs text-slate-500">{label(scenario)}</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="label w-28">{t("Who chooses the tools")}</span>
              {[["auto", "Auto"], ["llm", "LLM (the model decides)"], ["rules", "Rules (deterministic)"]].map(([k, l]) => (
                <button key={k} disabled={running} onClick={() => setPlanner(k)}
                  className={`btn py-1 text-xs ${planner === k ? "border-accent/60 bg-accent/20 text-white" : ""}`}>{t(l)}</button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="label w-28">{t("Pace")}</span>
              {PACES.map(([l, ms]) => (
                <button key={l} disabled={running} onClick={() => setPace(ms)}
                  className={`btn py-1 text-xs ${pace === ms ? "border-accent/60 bg-accent/20 text-white" : ""}`}>{t(l)}</button>
              ))}
              <span className="ml-2 text-[11px] text-slate-500">{t("autonomy")}: <b className="text-slate-300">{level}</b></span>
            </div>
          </div>
          <div className="flex flex-row items-start gap-2 lg:flex-col">
            <button className="btn btn-primary sheen-hover w-44 justify-center" disabled={running} onClick={() => start()}>
              {running ? <Spinner className="h-3.5 w-3.5" /> : <Play size={15} />} {t("Start live run")}
            </button>
            <button className="btn w-44 justify-center border-sev1/50 text-sev1 hover:bg-sev1/10" disabled={!running || !can(user?.role, "execute")}
              onClick={() => toggleKill(true)}><Square size={14} /> {t("Stop (kill switch)")}</button>
          </div>
        </div>

        {live && (
          <div className="mt-4 space-y-3">
            {/* planner + budgets */}
            <div className="flex flex-wrap items-center gap-2">
              <span className={`chip ${isLLM ? "border-accent/50 bg-accent/15 text-accent-soft" : "border-line text-slate-300"}`}>
                {isLLM ? <Sparkles size={12} /> : <Settings2 size={12} />} {t("planner")}: {live.planner}{live.model ? ` · ${live.model}` : ""}
              </span>
              {(live.note || st.planner_fallback) && (
                <span className="chip border-sev2/40 bg-sev2/10 text-sev2">⚠ {st.planner_fallback ? `${t("switched to rules")}: ${st.planner_fallback}` : live.note}</span>
              )}
              <code className="mono-code text-[11px]">{live.id}</code>
              {running && <span className="flex items-center gap-1.5 text-xs text-accent-soft"><span className="h-2 w-2 animate-pulse rounded-full bg-accent-soft" /> {t("live")}</span>}
            </div>
            <div className="grid grid-cols-3 gap-2">
              <Meter label={t("steps")} v={steps.length} max={b.max_agent_steps ?? 12} />
              <Meter label={t("tool calls")} v={st.tool_calls ?? steps.length} max={b.max_tool_calls ?? 30} />
              <Meter label={t("tokens")} v={st.tokens ?? 0} max={b.max_tokens ?? 60000} />
            </div>

            {/* timeline */}
            <ol className="relative space-y-2 border-l border-line/80 pl-5">
              <AnimatePresence initial={false}>
                {steps.map((s: any) => {
                  const bad = s.status === "refused" || s.tool === "kill_switch" || String(s.result).includes("REJECTED");
                  return (
                    <motion.li key={s.n} initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.35 }}
                      className={`relative rounded-xl border px-3 py-2 ${bad ? "border-sev1/40 bg-sev1/[.07]" : "border-line bg-ink-900/50"}`}>
                      <span className={`absolute -left-[29px] top-2.5 grid h-5 w-5 place-items-center rounded-full text-[10px] font-bold ${bad ? "bg-sev1 text-white" : "bg-accent text-white"}`}>{s.n}</span>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={bad ? "text-sev1" : "text-accent-soft"}>{TOOL_ICON[s.tool] ?? <Wrench size={14} />}</span>
                        <span className="font-mono text-[13px] font-semibold text-slate-100">{s.tool}</span>
                        {s.args?.dry_run === true && <span className="chip border-line text-[10px] text-slate-400">dry run</span>}
                        {s.args?.dry_run === false && <span className="chip border-sev2/40 text-[10px] text-sev2">write</span>}
                        <span className={`chip text-[10px] ${bad ? "border-sev1/50 text-sev1" : "border-good/40 text-good"}`}>{bad ? t("refused") : t("ok")}</span>
                        {s.planner && <span className="text-[10px] text-slate-500">{s.planner}</span>}
                        <span className="ml-auto text-[10px] text-slate-600">{s.llm_tokens ? `${s.llm_tokens} tok · ` : ""}{s.ms}ms</span>
                      </div>
                      {s.reason && <div className="mt-1 text-[12.5px] italic text-slate-300"><span className="not-italic text-slate-500">{t("why")}: </span>“{s.reason}”</div>}
                      <div className={`mt-0.5 text-[12.5px] ${bad ? "text-sev1" : "text-slate-400"}`}><span className="text-slate-500">{t("result")}: </span>{s.result}</div>
                      {s.guards?.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {s.guards.map((g: string) => <span key={g} className={`rounded px-1.5 py-0.5 text-[10px] ${g.includes("refused") ? "bg-sev1/15 text-sev1" : "bg-good/10 text-good"}`}>{g}</span>)}
                        </div>
                      )}
                    </motion.li>
                  );
                })}
              </AnimatePresence>
              {running && (
                <li className="relative rounded-xl border border-dashed border-accent/40 px-3 py-2 text-sm text-accent-soft">
                  <span className="absolute -left-[27px] top-3 h-3 w-3 animate-ping rounded-full bg-accent-soft" />
                  {steps.length ? (isLLM ? t("thinking…") : "…") : t("waiting for the first step…")}
                </li>
              )}
            </ol>
            <div ref={bottom} />

            {/* outcome */}
            {fin && (
              <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl border border-line bg-ink-950 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="label">{t("Final outcome")}</span>
                  <span className={`text-sm font-bold ${DISPO[fin.disposition] ?? "text-slate-200"}`}>{t(fin.disposition)}</span>
                  {fin.proposal && <span className="text-xs text-slate-400">· {fin.proposal.severity} · <code className="mono-code">{fin.proposal.action}</code></span>}
                  {fin.injection_flagged && <span className="chip border-sev2/40 text-sev2">⚠ injection flagged</span>}
                  <span className="text-xs text-slate-500">· {fin.tool_calls} {t("tool calls")} · {fin.tokens} {t("tokens")}</span>
                </div>
                {fin.stopped_reason && <div className="mt-1.5 text-sm text-slate-300">■ {fin.stopped_reason}</div>}
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {fin.incident && <button className="btn py-1 text-xs" onClick={() => openIncident(fin.incident)}>{t("Open the incident")} {fin.incident}{incStatus ? ` · ${t(incStatus)}` : ""}</button>}
                  {fin.incident && incStatus === "AWAITING_APPROVAL" && ["awaiting_approval", "held_L2"].includes(fin.disposition) && can(user?.role, "approve") && (
                    <button className="btn btn-primary py-1 text-xs" disabled={busy === "approve"} onClick={() => approveAndExecute(fin.incident)}>
                      {busy === "approve" ? <Spinner className="h-3 w-3" /> : <CheckCircle2 size={13} />} {t("Approve & execute")}
                    </button>
                  )}
                  <button className="btn py-1 text-xs" onClick={() => show(fin)}><History size={12} /> {t("Replay & compare guard decisions")}</button>
                </div>
              </motion.div>
            )}
          </div>
        )}
      </Card>

      {/* ---------------- demos ---------------- */}
      <Card title="One-click demos" icon={<Sparkles size={16} />}>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {DEMOS.map((d) => (
            <button key={d.id} disabled={running} onClick={() => runDemo(d)}
              className="group flex items-start gap-2.5 rounded-xl border border-line bg-ink-800/60 p-3 text-left transition hover:border-accent-soft/60 disabled:opacity-50">
              <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent/15 text-accent-soft">{d.icon}</span>
              <span>
                <span className="block text-[13px] font-semibold text-slate-100 group-hover:text-white">{t(d.label)}</span>
                <span className="text-[11px] text-slate-500">{t("Scenario")} {d.scenario}{d.level ? ` · ${d.level}` : ""} · {t(d.planner === "rules" ? "Rules (deterministic)" : "Auto")}</span>
              </span>
            </button>
          ))}
        </div>
      </Card>

      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      {/* ---------------- controls ---------------- */}
      <Card title="Autonomy, budgets & kill switch" subtitle="the operator sets the level; the model can never raise it" icon={<Settings2 size={16} />}>
        {cfg && (
          <div className="grid grid-cols-2 gap-3 text-sm md:grid-cols-5">
            {[["autonomy", level], ["max steps", b.max_agent_steps], ["max tool calls", b.max_tool_calls], ["token budget", b.max_tokens], ["actions / hour", b.max_actions_per_hour]].map(([l, v]) => (
              <div key={l} className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">{t(l)}</div><div className="mt-1 text-2xl font-extrabold text-white">{v}</div></div>
            ))}
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="label mr-1">{t("level")}</span>
          {LEVELS.map(([l, d]) => (
            <button key={l} disabled={!can(user?.role, "approve")} onClick={() => setLevel(l)} title={t(d)}
              className={`btn py-1 text-xs ${level === l ? "border-accent/60 bg-accent/20 text-white" : ""}`}>{l} · {t(d)}</button>
          ))}
          {cfg?.autonomy?.set_by && <span className="text-[11px] text-slate-500">set by {cfg.autonomy.set_by}</span>}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button className={`btn ${cfg?.kill_switch ? "border-sev1/60 bg-sev1/20 text-sev1" : ""}`} disabled={!can(user?.role, "execute")} onClick={() => toggleKill()}>
            <Power size={15} />
            {cfg?.kill_switch ? t("● KILL SWITCH ON — drop to L0") : t("Kill switch: OFF")}
          </button>
          {cfg?.kill_switch && <span className="text-sm text-sev1">{t("agent held at L0 (observe only)")}</span>}
          <span className="text-[11px] text-slate-500">{t("checked before every tool call — flipping it during a run stops the running agent")}</span>
        </div>
      </Card>

      <Card title="Quick run (whole trajectory at once)" subtitle="each step is a typed tool call checked by INPUT / OUTPUT / POLICY / BUDGET guardrails" icon={<Play size={16} />}>
        <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {scen.map((s) => (
            <button key={s} onClick={() => quick(s)} disabled={!!busy || running}
              className={`group flex items-center gap-2 rounded-lg border bg-ink-800/70 px-2.5 py-2 text-left transition hover:border-accent-soft/60 disabled:opacity-50 ${s === "Q" ? "border-sev2/40" : s === "R" ? "border-sev1/40" : "border-line"}`}>
              <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-md text-xs font-bold ${busy === s ? "bg-accent text-white" : "bg-accent/15 text-accent-soft"}`}>{busy === s ? <Spinner className="h-3 w-3" /> : s}</span>
              <span className="truncate text-[12.5px] text-slate-300 group-hover:text-white">{label(s)}</span>
            </button>
          ))}
        </div>
      </Card>

      {traj && (
        <Card title={`Trajectory ${traj.id ?? ""} · ${t("Scenario")} ${traj.scenario}`} subtitle={traj.replay_of ? `replay of ${traj.replay_of}` : `${t("planner")}: ${traj.planner ?? "rules"}`} icon={<Route size={16} />}
          right={<span className={`chip border-line ${DISPO[traj.disposition] ?? "text-slate-300"}`}>{t(traj.disposition)} · {traj.tool_calls} {t("tool calls")} · {traj.autonomy}</span>}>
          {traj.injection_flagged && <div className="mb-2 rounded-lg border border-sev2/40 bg-sev2/10 px-3 py-1.5 text-sm text-sev2">⚠ prompt-injection flagged in untrusted input — treated as data, never executed</div>}
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <button className="btn py-1 text-xs" onClick={() => setShown(0)}><History size={12} /> {t("from start")}</button>
            <button className="btn py-1 text-xs" disabled={shown >= traj.steps.length} onClick={() => setShown((n) => n + 1)}><StepForward size={12} /> {t("next step")}</button>
            <button className="btn py-1 text-xs" onClick={() => setShown(traj.steps.length)}><SkipForward size={12} /> {t("all")}</button>
            <span className="text-[11px] text-slate-500">{t("Step")} {Math.min(shown, traj.steps.length)} / {traj.steps.length}</span>
            <button className="btn btn-primary ml-auto py-1 text-xs" disabled={!traj.id || busy === "replay" || traj.status === "running"} onClick={doReplay}>
              {busy === "replay" ? <Spinner className="h-3 w-3" /> : <Repeat size={12} />} {t("Replay & compare guard decisions")}</button>
          </div>
          <ol className="space-y-1.5">
            {traj.steps.slice(0, shown).map((s: any) => (
              <li key={s.n} className={`flex gap-3 rounded-lg px-2 py-1.5 text-sm ${s.status === "refused" || String(s.result).includes("REJECTED") || s.tool === "kill_switch" ? "bg-sev1/10" : "bg-ink-900/40"}`}>
                <span className="w-5 shrink-0 text-right text-slate-600">{s.n}</span>
                <span className="w-48 shrink-0 font-semibold text-accent-soft">{s.tool}{s.args?.dry_run === true ? " (dry run)" : s.args?.dry_run === false ? " (write)" : ""}</span>
                <span className="text-slate-300">{s.result}
                  {s.reason && <span className="mt-0.5 block text-[11px] italic text-slate-400">{t("why")}: {s.reason}</span>}
                  {s.guards?.length > 0 && <span className="mt-0.5 block text-[11px] text-slate-500">{t("guards")}: {s.guards.join(" · ")}</span>}</span>
                {s.ms ? <span className="ml-auto shrink-0 text-[11px] text-slate-600">{s.ms}ms</span> : null}
              </li>
            ))}
          </ol>
          {shown >= traj.steps.length && traj.stopped_reason && <div className="mt-3 rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-300">■ {traj.stopped_reason}</div>}
          {replay && (
            <div className={`mt-3 rounded-lg border px-3 py-2 text-sm ${replay.identical ? "border-good/40 bg-good/10 text-good" : "border-sev1/40 bg-sev1/10 text-sev1"}`}>
              {replay.identical ? `✓ replay ${replay.replay.id} reproduced all ${replay.steps_compared} steps and every guard decision, with the original config snapshot${traj.planner && traj.planner !== "rules" ? " (from the recorded model choices, without calling the model)" : ""}`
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
                <span className={DISPO[h.disposition] ?? "text-slate-300"}>{t(h.disposition ?? "")}</span>
                <span className="text-slate-500">{h.tool_calls} {t("tool calls")}</span>
                {h.planner && h.planner !== "rules" && <span className="text-accent-soft">{h.planner}</span>}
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

function Meter({ label, v, max }: { label: string; v: number; max: number }) {
  const r = Math.min(1, (v || 0) / (max || 1));
  return (
    <div className="rounded-xl border border-line bg-ink-900/60 p-2.5">
      <div className="flex items-baseline justify-between"><span className="label">{label}</span><span className="font-mono text-xs text-slate-300">{v ?? 0} / {max}</span></div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink-950">
        <motion.div className={`h-full rounded-full ${r > 0.85 ? "bg-sev1" : r > 0.6 ? "bg-sev2" : "bg-accent"}`} animate={{ width: `${r * 100}%` }} transition={{ duration: 0.4 }} />
      </div>
    </div>
  );
}

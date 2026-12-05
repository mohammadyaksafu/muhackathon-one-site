import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Activity, Bot, CheckCircle2, Copy, ExternalLink, FlaskRound, GitBranch, GitPullRequest, Hand, ListChecks,
  Route, Search, ShieldCheck, Terminal, Wrench, FileSearch, XCircle,
} from "lucide-react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { useApp } from "../store";
import { Card, PageHeader, Spinner, StatusTag, useToast } from "../ui";
import { useT } from "../i18n";
import { Detail } from "./Incidents";
import type { Incident } from "../types";

const TOOL_ICON: Record<string, JSX.Element> = {
  query_metrics: <Activity size={13} />, query_logs: <FileSearch size={13} />, get_trace: <Route size={13} />,
  list_changes: <GitBranch size={13} />, propose_attribution: <Search size={13} />, propose_plan: <ListChecks size={13} />,
  apply_simulated_action: <Wrench size={13} />, ask_operator: <Hand size={13} />,
};
const ago = (t?: number) => (t ? `${Math.max(0, Math.round(Date.now() / 1000 - t))}s` : "—");

function Chart({ series, threshold }: { series: any[]; threshold: number }) {
  const W = 640, H = 150, P = 6;
  if (!series.length) return <div className="grid h-[150px] place-items-center text-xs text-slate-500">no samples yet</div>;
  const t0 = series[0].t, t1 = series[series.length - 1].t || t0 + 1;
  const max = Math.max(0.05, threshold * 2, ...series.map((s) => s.rate));
  const x = (t: number) => P + ((t - t0) / Math.max(1, t1 - t0)) * (W - 2 * P);
  const y = (v: number) => H - P - (v / max) * (H - 2 * P);
  const line = series.map((s, i) => `${i ? "L" : "M"}${x(s.t).toFixed(1)},${y(s.rate).toFixed(1)}`).join(" ");
  const area = `${line} L${x(t1)},${H - P} L${x(t0)},${H - P} Z`;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-[150px] w-full">
      <defs>
        <linearGradient id="labfill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor="#f43f5e" stopOpacity="0.45" />
          <stop offset="100%" stopColor="#f43f5e" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill="url(#labfill)" />
      <path d={line} fill="none" stroke="#fb7185" strokeWidth={2} />
      <line x1={P} x2={W - P} y1={y(threshold)} y2={y(threshold)} stroke="#fbbf24" strokeDasharray="5 4" strokeWidth={1.2} />
      <text x={W - P} y={y(threshold) - 4} textAnchor="end" fontSize="10" fill="#fbbf24">page threshold {(threshold * 100).toFixed(2)}%</text>
    </svg>
  );
}

export default function Lab() {
  const { user } = useAuth();
  const { incidents, refresh, openIncident, openChat } = useApp();
  const toast = useToast();
  const t = useT();
  const [st, setSt] = useState<any>(null);
  const [err, setErr] = useState("");
  const [inc, setInc] = useState<any>(null);
  const [traj, setTraj] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [bot, setBot] = useState(false);
  const [pushing, setPushing] = useState<number | null>(null);
  const [level, setLevel] = useState<string>("");
  const [lastPush, setLastPush] = useState<any>(null);
  useEffect(() => { api.agentConfig().then((c: any) => setLevel(c?.autonomy?.level || "")).catch(() => {}); }, []);

  const push = async (value: number, asBot = bot) => {
    setPushing(value);
    try {
      const r = await api.labPool(value, asBot);
      setLastPush(r);
      toast("ok", r.changed ? `${t("Pushed")} ${String(r.sha || "").slice(0, 7)}: maxConnections ${r.before} → ${r.value} (${r.author})` : r.detail);
    } catch (e: any) { toast("err", `${e.status || ""} ${e.message}`); }
    setPushing(null);
  };
  const setL3 = async (lv: string) => {
    try { await api.agentAutonomy(lv); setLevel(lv); toast("ok", `${t("Autonomy")} ${lv}`); }
    catch (e: any) { toast("err", e.message); }
  };

  const labIncidents = incidents.filter((i) => i.id.startsWith("INC-LAB-"))
    .sort((a, b) => Number(b.id.split("-").pop()) - Number(a.id.split("-").pop()));
  const focusId = st?.open || labIncidents[0]?.id;

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const s = await api.labStatus();
        if (!alive) return;
        setSt(s); setErr("");
        refresh();
      } catch (e: any) { if (alive) setErr(e.message); }
    };
    tick();
    const h = setInterval(tick, 3000);
    return () => { alive = false; clearInterval(h); };
  }, []);

  useEffect(() => {
    if (!focusId) { setInc(null); setTraj(null); return; }
    let alive = true;
    (async () => {
      try {
        const i = await api.getIncident(focusId);
        if (!alive) return;
        setInc(i);
        const tid = (i as any).lab?.trajectory;
        if (tid) setTraj(await api.trajectory(tid).catch(() => null));
      } catch { /* ignore */ }
    })();
    return () => { alive = false; };
  }, [focusId, st]);

  const approve = async () => {
    if (!inc) return;
    setBusy(true);
    try {
      await api.approve(inc.id);
      const r = await api.execute(inc.id, 30000, "lab");
      const rm: any = (r as any).remediation;
      toast("ok", rm?.pr_url ? `PR #${rm.pr_number} merged` : rm?.detail || r.status);
      refresh();
    } catch (e: any) { toast("err", e.message); }
    setBusy(false);
  };

  // the same actions as the Incidents page, so the full incident below is live here too
  const act = async (fn: () => Promise<Incident>, ok?: string) => {
    try { const u = await fn(); if (u?.id) setInc(await api.getIncident(u.id)); await refresh(); if (ok) toast("ok", ok); }
    catch (e: any) { toast("err", `${e.status || ""} ${e.message}`); }
  };

  const copy = (s: string) => { navigator.clipboard?.writeText(s); toast("ok", t("Copied")); };
  const last = st?.series?.[st.series.length - 1];
  const hot = last && st && last.rate >= st.threshold;
  const lab = inc?.lab || {};
  const rem = inc?.remediation || {};
  const att = inc?.attribution || {};
  const repoDir = st?.repo ? st.repo.split("/")[1] : "cha-bagan-mesh-lab";
  const cmds = [
    st?.repo ? `git clone https://github.com/${st.repo}.git` : "git clone https://github.com/<you>/cha-bagan-mesh-lab.git",
    `cd ${repoDir}`,
    "./scripts/break.sh            # you: the agent asks you to approve",
    "powershell -ExecutionPolicy Bypass -File scripts\break.ps1   # Windows",
    "./scripts/break.sh 20 --bot   # a bot: at L3 the agent fixes it alone",
  ];

  return (
    <div className="space-y-5 p-6">
      <PageHeader icon={<FlaskRound size={20} />} title="Live Lab"
        subtitle="A real Envoy sidecar, real traffic and a real GitHub repo: break it from your terminal, watch the agent fix it" />
      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 p-3 text-xs text-sev1">{err}</div>}

      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Live traffic: payments-api → ledger-service" icon={<Activity size={16} />} className="lg:col-span-2"
          right={<span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ${!st?.running ? "bg-slate-700/40 text-slate-400 ring-slate-600"
            : hot ? "animate-pulse bg-sev1/15 text-sev1 ring-sev1/40" : "bg-good/10 text-good ring-good/30"}`}>
            {!st?.running ? t("lab off") : hot ? t("FAILING") : t("healthy")}</span>}>
          <Chart series={st?.series || []} threshold={st?.threshold || 0.0144} />
          <div className="mt-3 grid grid-cols-3 gap-3 text-xs">
            <div className="rounded-lg bg-white/[0.03] p-2.5"><div className="text-slate-500">{t("5xx rate (15 s)")}</div>
              <div className={`text-lg font-semibold ${hot ? "text-sev1" : "text-good"}`}>{last ? `${(last.rate * 100).toFixed(1)}%` : "—"}</div></div>
            <div className="rounded-lg bg-white/[0.03] p-2.5"><div className="text-slate-500">{t("requests / s")}</div>
              <div className="text-lg font-semibold text-slate-100">{last?.rps ?? "—"}</div></div>
            <div className="rounded-lg bg-white/[0.03] p-2.5"><div className="text-slate-500">maxConnections</div>
              <div className={`text-lg font-semibold ${(st?.sync?.limits?.maxConnections ?? 200) < 100 ? "text-sev1" : "text-slate-100"}`}>
                {st?.sync?.limits?.maxConnections ?? "—"}</div></div>
          </div>
        </Card>

        <Card title="GitOps: Git is the source of truth" icon={<GitBranch size={16} />}>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between"><span className="text-slate-500">{t("repo")}</span>
              {st?.repo_url ? <a className="text-accent-soft hover:underline" href={st.repo_url} target="_blank" rel="noreferrer">{st.repo} <ExternalLink size={11} className="inline" /></a>
                : <span className="text-sev2">{t("not configured")}</span>}</div>
            <div className="flex justify-between"><span className="text-slate-500">{t("token")}</span>
              <span className={st?.github ? "text-good" : "text-sev2"}>{st?.github ? t("set") : t("missing")}</span></div>
            <div className="flex justify-between"><span className="text-slate-500">{t("synced commit")}</span>
              <span className="font-mono text-slate-300">{st?.sync?.synced_sha?.slice(0, 7) || "—"}</span></div>
            <div className="flex justify-between"><span className="text-slate-500">{t("last check")}</span>
              <span className="text-slate-300">{ago(st?.sync?.checked_at)} {t("ago")}</span></div>
            {st?.sync?.error && <div className="rounded bg-sev2/10 p-2 text-[11px] text-sev2">{st.sync.error}</div>}
            <div className="mt-2 border-t border-white/5 pt-2">
              {(st?.sync?.history || []).map((h: any) => (
                <div key={h.sha} className="flex items-center justify-between gap-2 py-0.5">
                  <a className="font-mono text-accent-soft hover:underline" target="_blank" rel="noreferrer"
                    href={st?.repo_url ? `${st.repo_url}/commit/${h.sha}` : undefined}>{h.sha.slice(0, 7)}</a>
                  <span className="truncate text-slate-400">{h.message}</span>
                  <span className="shrink-0 text-slate-300">{h.limits?.maxConnections}</span>
                </div>
              ))}
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Break it: from here or your terminal" icon={<Terminal size={16} />}>
          {(() => {
            const cur = st?.sync?.limits?.maxConnections;
            const allowed = can(user?.role, "execute") && st?.github;
            return (
              <div className="mb-3 space-y-2.5 rounded-lg border border-line bg-ink-800/50 p-3">
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>{t("Set maxConnections in the repo")}</span>
                  <span>{t("now")}: <b className={`font-mono ${cur && cur < 200 ? "text-sev1" : "text-accent-soft"}`}>{cur ?? "—"}</b></span>
                </div>
                <div className="grid grid-cols-4 gap-1.5">
                  {[10, 20, 30, 50].map((v) => (
                    <button key={v} disabled={!allowed || pushing !== null || cur === v} onClick={() => push(v)}
                      className={`rounded-md border px-2 py-1.5 font-mono text-sm transition disabled:opacity-40
                        ${bot ? "border-amber-500/40 text-amber-300 hover:bg-amber-500/10" : "border-sev1/40 text-red-300 hover:bg-sev1/10"}`}>
                      {pushing === v ? <Spinner /> : v}
                    </button>
                  ))}
                </div>
                <label className="flex cursor-pointer items-center gap-2 text-[11px] text-slate-300">
                  <input type="checkbox" className="h-3.5 w-3.5 accent-amber-500" checked={bot} onChange={(e) => setBot(e.target.checked)} />
                  <Bot size={12} /> {t("commit as a bot (ci-bot-chaos)")}
                </label>
                <div className="text-[10.5px] leading-snug text-slate-500">
                  {bot
                    ? <>{t("A bot change: at autonomy L3 the agent reverts it alone.")} {t("Autonomy")}: <b className="text-slate-300">{level || "—"}</b>
                        {level !== "L3" && allowed && <button className="ml-1 text-amber-300 underline" onClick={() => setL3("L3")}>{t("set L3")}</button>}
                        {level === "L3" && allowed && <button className="ml-1 text-slate-400 underline" onClick={() => setL3("L1")}>{t("back to L1")}</button>}</>
                    : <>{t("Committed as you: the agent finds it and asks you to approve the revert.")}</>}
                </div>
                <button disabled={!allowed || pushing !== null || cur === 200} onClick={() => push(200, false)}
                  className="w-full rounded-md border border-accent/40 py-1.5 text-[11px] text-accent-soft transition hover:bg-accent/10 disabled:opacity-40">
                  {pushing === 200 ? <Spinner /> : t("Restore 200 (manual fix)")}
                </button>
                {lastPush?.url && (
                  <a href={lastPush.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-[10.5px] text-accent-soft hover:underline">
                    <ExternalLink size={11} /> {String(lastPush.sha).slice(0, 7)} · {lastPush.message} · {lastPush.author}
                  </a>
                )}
                {!st?.github && <div className="text-[10.5px] text-amber-300">{t("Set MESH_LAB_REPO and MESH_LAB_TOKEN in mesh-lab/.env to enable.")}</div>}
              </div>
            );
          })()}
          <div className="space-y-1.5">
            {cmds.map((c) => (
              <button key={c} onClick={() => copy(c.split("  #")[0].trim())}
                className="group flex w-full items-center justify-between gap-2 rounded-md bg-black/40 px-2.5 py-1.5 text-left font-mono text-[11px] text-emerald-300 ring-1 ring-white/5 hover:ring-accent/40">
                <span className="truncate">$ {c}</span><Copy size={11} className="shrink-0 text-slate-500 group-hover:text-accent-soft" />
              </button>
            ))}
          </div>
          <ol className="mt-3 list-decimal space-y-1 pl-4 text-[11px] text-slate-400">
            <li>{t("the sync applies your commit to Envoy in ~10 s → 503 UO (pool overflow)")}</li>
            <li>{t("the detector sees the error budget burn and opens INC-LAB-n")}</li>
            <li>{t("the agent investigates the live data and finds your commit")}</li>
            <li>{t("a revert PR is opened and merged (after your approval, or alone at L3 for a bot)")}</li>
            <li>{t("the error rate is measured again: verified and closed")}</li>
          </ol>
        </Card>

        <Card title={inc ? `${inc.id}` : "Lab incident"} icon={<ShieldCheck size={16} />} className="lg:col-span-2"
          right={inc && <StatusTag s={inc.status} />}>
          {!inc ? <p className="text-xs text-slate-500">{t("No lab incident yet. Run the break command and watch this card.")}</p> : (
            <div className="space-y-3 text-xs">
              {att.attributed ? (
                <div className="rounded-lg bg-white/[0.03] p-3">
                  <div className="text-slate-500">{t("Cause found on live data")}</div>
                  <div className="mt-1 text-sm text-slate-100">
                    {att.object_kind}/{att.object_name} <span className="font-mono">{att.field?.split(".").pop()}</span>{" "}
                    <span className="text-good">{att.previous_value}</span> → <span className="text-sev1">{att.current_value}</span>
                  </div>
                  <div className="mt-1 text-slate-400">
                    {t("commit")} {lab.cause_url ? <a className="font-mono text-accent-soft hover:underline" href={lab.cause_url} target="_blank" rel="noreferrer">{att.change_event?.slice(0, 7)}</a>
                      : <span className="font-mono">{att.change_event?.slice(0, 7)}</span>} {t("by")} {att.author} · {att.mechanism}
                  </div>
                </div>
              ) : <div className="rounded-lg bg-sev2/10 p-3 text-sev2">{att.decline_reason || lab.history_note || t("not attributed")}</div>}
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-slate-500">{t("Plan")}:</span>
                <span className="text-slate-200">{inc.plan?.actions?.[0]?.action}</span>
                <span className="text-slate-500">— {inc.plan?.disposition_reason}</span>
              </div>
              {rem.pr_url && (
                <a href={rem.pr_url} target="_blank" rel="noreferrer"
                  className="flex items-center gap-2 rounded-lg bg-good/10 p-2.5 text-good ring-1 ring-good/30 hover:bg-good/15">
                  <GitPullRequest size={14} /> PR #{rem.pr_number} {t("merged")}: {rem.field?.split(".").pop()} {rem.from} → {rem.to} <ExternalLink size={11} />
                </a>
              )}
              {rem.detail && !rem.pr_url && <div className="rounded-lg bg-white/[0.03] p-2.5 text-slate-300">{rem.detail}</div>}
              {lab.verification && (
                <div className={`flex items-center gap-2 rounded-lg p-2.5 ring-1 ${lab.verification.recovered ? "bg-good/10 text-good ring-good/30" : "bg-sev1/10 text-sev1 ring-sev1/30"}`}>
                  {lab.verification.recovered ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                  {t("Verified on live traffic")}: {(lab.verification.rate * 100).toFixed(2)}% 5xx {t("on")} {lab.verification.requests} {t("requests")} ({lab.verification.seconds}s)
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <button className="btn py-1 text-xs" onClick={() => openIncident(inc.id)}>{t("Open the incident")}</button>
                {inc.status === "AWAITING_APPROVAL" && can(user?.role, "approve") && (
                  <button className="btn btn-primary py-1 text-xs" disabled={busy} onClick={approve}>
                    {busy ? <Spinner className="h-3 w-3" /> : <GitPullRequest size={13} />} {t("Approve: open & merge the revert PR")}
                  </button>
                )}
              </div>
            </div>
          )}
        </Card>
      </div>

      {traj && (
        <Card title="What the agent did (live data)" icon={<Bot size={16} />}
          right={<span className="text-[11px] text-slate-400">{traj.planner}{traj.model ? ` · ${traj.model}` : ""} · {traj.autonomy} · {t(traj.disposition || traj.status)}</span>}>
          <div className="space-y-1.5">
            {(traj.steps || []).map((s: any) => (
              <motion.div key={s.n} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}
                className={`flex items-start gap-2.5 rounded-lg px-2.5 py-1.5 text-xs ${s.status === "refused" ? "bg-sev1/10" : "bg-white/[0.03]"}`}>
                <span className="mt-0.5 text-accent-soft">{TOOL_ICON[s.tool] || <Wrench size={13} />}</span>
                <span className="w-40 shrink-0 font-mono text-slate-200">{s.tool}</span>
                <span className="min-w-0 flex-1">
                  {s.reason && <span className="block text-slate-200">{s.reason}</span>}
                  <span className="block text-slate-400">{s.result}</span>
                  {(s.guards || []).length > 0 && (
                    <span className="mt-1 flex flex-wrap gap-1">
                      {(s.guards || []).map((g: any, k: number) => (
                        <span key={k} className={`rounded px-1.5 py-px text-[10px] ring-1 ${s.status === "refused" ? "bg-sev1/10 text-sev1 ring-sev1/30" : "bg-good/5 text-good/80 ring-good/20"}`}>
                          {s.status === "refused" ? "✕" : "✓"} {typeof g === "string" ? g : g.guard || g.name}
                        </span>
                      ))}
                    </span>
                  )}
                </span>
              </motion.div>
            ))}
            {traj.stopped_reason && <div className="pt-1 text-[11px] text-slate-500">{traj.stopped_reason}</div>}
          </div>
        </Card>
      )}

      {inc && (
        <div className="space-y-2">
          <div className="flex items-center gap-2 px-1">
            <ShieldCheck size={16} className="text-accent-soft" />
            <h2 className="text-sm font-semibold text-slate-100">{inc.id}: {t("the full incident")}</h2>
            <span className="text-[11px] text-slate-500">{t("AI reasoning, honest indicator, evidence chain, safety chain, actions and audit trail, computed from the live data")}</span>
          </div>
          <div className="overflow-hidden rounded-2xl border border-line/70 bg-ink-900/40">
            <Detail inc={inc as Incident} role={user?.role} act={act} onAsk={(seed) => openChat(inc.id, seed)} />
          </div>
        </div>
      )}

      {labIncidents.length > 1 && (
        <Card title="Earlier lab incidents" icon={<ListChecks size={16} />}>
          <div className="space-y-1 text-xs">
            {labIncidents.map((i) => (
              <button key={i.id} onClick={() => openIncident(i.id)} className="flex w-full items-center justify-between rounded px-2 py-1 hover:bg-white/5">
                <span className="font-mono text-slate-200">{i.id}</span><StatusTag s={i.status} />
              </button>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

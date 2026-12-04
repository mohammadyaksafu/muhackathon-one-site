import { useEffect, useState } from "react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { Activity, Cable, GitBranch, Inbox, Route, ScrollText, ServerCog, SlidersHorizontal, Workflow } from "lucide-react";
import { Card, PageHeader, useToast } from "../ui";

const ADAPTER_HELP: Record<string, Record<string, string>> = {
  reasoning: {
    llm: "LLM narrative + chatbot (falls back to rules on any error)",
    rules: "deterministic rules explainer, no model",
    fault: "Scenario R faulty model — every output must be rejected by a guardrail",
  },
  remediation: {
    simulated: "records the action; nothing leaves the process",
    git_pr: "real Git: branch → field-level revert commit → merge on the local mesh-config mirror",
  },
};

const ms = (v: number) => (v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${v.toFixed(1)} ms`);

export default function Platform() {
  const { user } = useAuth();
  const toast = useToast();
  const [ad, setAd] = useState<any>(null);
  const [wk, setWk] = useState<any>(null);
  const [tr, setTr] = useState<any>(null);
  const [mx, setMx] = useState<any>(null);
  const [git, setGit] = useState<any>(null);
  const [audit, setAudit] = useState<any[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [slo, setSlo] = useState<any>(null);
  const [paths, setPaths] = useState<any>(null);
  const [meta, setMeta] = useState<any>(null);
  const [agentCfg, setAgentCfg] = useState<any>(null);
  const [objIn, setObjIn] = useState("0.99");
  const [recalc, setRecalc] = useState<any[] | null>(null);

  const load = () => {
    api.adapters().then(setAd).catch(() => {});
    api.workerStatus().then(setWk).catch(() => {});
    api.traces(25).then(setTr).catch(() => {});
    api.selfMetrics().then(setMx).catch(() => {});
    api.gitLog().then(setGit).catch(() => {});
    api.platformAudit().then((a) => setAudit(a.slice(-12).reverse())).catch(() => {});
    api.slo().then(setSlo).catch(() => {});
    api.queryPaths().then(setPaths).catch(() => {});
    api.metaHealth().then(setMeta).catch(() => {});
    api.agentConfig().then(setAgentCfg).catch(() => {});
  };
  const run = async (fn: () => Promise<any>, ok: string, after?: (r: any) => void) => {
    try { const r = await fn(); after?.(r); toast("ok", ok); load(); } catch (e: any) { toast("err", e.message); }
  };
  const objective = slo?.services?.["payments-api"]?.objective;
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, []);

  const swap = async (port: string, adapter: string) => {
    try { setAd(await api.setAdapter(port, adapter)); toast("ok", `${port} → ${adapter} (live, no restart)`); load(); }
    catch (e: any) { toast("err", e.message); }
  };

  const q = wk?.queue;
  const stalled = wk?.stalled;

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <PageHeader icon={<ServerCog size={20} />} title="Platform" subtitle="R17 worker & outbox · swap-live adapters · R13 the platform's own traces and metrics · R11 Git mirror" />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Worker & transactional outbox (R17)" subtitle="the API records the intent; a separate worker applies it" icon={<Inbox size={16} />}
          right={<span className={`chip ${stalled ? "border-sev1/50 bg-sev1/10 text-sev1" : "border-good/50 bg-good/10 text-good"}`}>{stalled ? "● STALLED" : "● HEALTHY"}</span>}>
          <div className="grid grid-cols-3 gap-3 text-sm">
            <div className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">mode</div><div className="mt-1 font-bold text-white">{wk?.mode}</div></div>
            <div className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">queued</div><div className="mt-1 text-2xl font-extrabold text-white">{q?.pending ?? 0}</div></div>
            <div className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">oldest pending</div><div className={`mt-1 text-2xl font-extrabold ${wk?.queue_ok ? "text-white" : "text-sev1"}`}>{q?.oldest_pending_age_seconds ?? 0}s</div></div>
          </div>
          <div className="mt-2 text-xs text-slate-400">
            heartbeat: {wk?.mode === "inline" ? "inline mode — the API applies each row in the request" :
              wk?.heartbeat ? <>{wk.heartbeat.worker} · <b className={wk.heartbeat_ok ? "text-good" : "text-sev1"}>{wk.heartbeat_age_seconds}s ago</b> · {wk.heartbeat.processed} processed</> : <span className="text-sev1">no worker has ever reported</span>}
            {" "}· alert thresholds: heartbeat &gt; {wk?.thresholds?.stall_seconds}s or queue age &gt; {wk?.thresholds?.queue_age_alert_seconds}s
          </div>
          <div className="mt-3 max-h-48 space-y-1 overflow-auto">
            {(wk?.outbox ?? []).map((r: any) => (
              <div key={r.id} className="flex items-center gap-2 rounded-lg bg-ink-900/40 px-2 py-1 text-xs">
                <span className="w-8 text-slate-600">#{r.id}</span>
                <code className="mono-code">{r.incident_id}</code>
                <span className="text-slate-300">{r.action}</span>
                <span className={r.status === "done" ? "text-good" : r.status === "failed" ? "text-sev1" : "text-sev2"}>{r.status}</span>
                <span className="text-slate-600">try {r.attempts}</span>
                <span className="ml-auto truncate text-slate-500">{r.claimed_by ?? ""}</span>
              </div>
            ))}
            {!wk?.outbox?.length && <div className="text-xs text-slate-500">no actions yet — approve and execute an incident</div>}
          </div>
          <div className="mt-2 text-[11px] text-slate-500">Demo: <code className="mono-code">docker compose stop worker</code> → Execute answers 202 and waits here; the alert fires. <code className="mono-code">docker compose start worker</code> → the queue drains, the alert clears.</div>
        </Card>

        <Card title="Swap adapters live" subtitle="stored in the shared store: both API instances and the worker switch on their next request" icon={<Cable size={16} />}>
          {ad && Object.entries(ad.ports).map(([port, p]: [string, any]) => (
            <div key={port} className="mb-4">
              <div className="label mb-1">{port} port</div>
              <div className="flex flex-wrap gap-1.5">
                {p.options.map((o: string) => (
                  <button key={o} disabled={!can(user?.role, "configure") || p.selected === o} onClick={() => swap(port, o)}
                    className={`btn py-1 text-xs ${p.selected === o ? "border-accent/60 bg-accent/20 text-white" : ""}`}>{o}</button>
                ))}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">{ADAPTER_HELP[port]?.[p.selected]}{port === "reasoning" && !String(p.active_name).startsWith(p.selected) ? ` · active: ${p.active_name} (fell back)` : ""}</div>
            </div>
          ))}
          {!can(user?.role, "configure") && <div className="text-xs text-slate-500">only the Platform Engineer (admin) can switch adapters</div>}
          <div className="label mb-1 mt-2">platform audit</div>
          <div className="max-h-28 space-y-0.5 overflow-auto">
            {audit.map((h, k) => <div key={k} className="text-[11px] text-slate-400"><span className="text-slate-200">{h.event_type.replace(/_/g, " ")}</span> · {h.actor} · {h.note}</div>)}
            {!audit.length && <div className="text-[11px] text-slate-500">no platform changes yet</div>}
          </div>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Configuration, live (R1 · R15)" subtitle="config, not constants: change it here and every API instance recomputes from the same stored data — no restart, no re-ingest"
          icon={<SlidersHorizontal size={16} />}>
          <div className="label mb-1">SLO objective · payments-api</div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-2xl font-extrabold text-white">{objective != null ? `${(objective * 100).toFixed(3).replace(/0+$/, "").replace(/\.$/, "")}%` : "…"}</span>
            {slo?.override && <span className="chip border-sev2/50 text-sev2">override by {slo.override.by}</span>}
            <input className="input w-24 py-1 text-xs" value={objIn} onChange={(e) => setObjIn(e.target.value)} />
            <button className="btn btn-primary py-1 text-xs" disabled={!can(user?.role, "configure")}
              onClick={() => run(() => api.setObjective(parseFloat(objIn)), `objective → ${objIn}; incidents recomputed`, (r) => setRecalc(r.recomputed))}>Apply</button>
            {slo?.override && <button className="btn py-1 text-xs" disabled={!can(user?.role, "configure")} onClick={() => run(() => api.clearObjective(), "back to config/slo.yaml", (r) => setRecalc(r.recomputed))}>Reset to config</button>}
          </div>
          {recalc && <div className="mt-2 max-h-32 space-y-0.5 overflow-auto text-xs">{recalc.map((r) => (
            <div key={r.id} className="flex gap-2"><code className="mono-code">{r.id}</code><span className="text-slate-400">burn {r.burn_before}× → <b className="text-white">{r.burn_after}×</b> · pages {String(r.pages_before)} → <b className={r.pages_after ? "text-sev1" : "text-good"}>{String(r.pages_after)}</b> · tiers firing [{r.tiers_firing.join(", ")}]</span></div>))}</div>}
          <div className="label mb-1 mt-4">approval timeout (R15)</div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {[1, 5, 10].map((m) => <button key={m} className="btn py-1 text-xs" disabled={!can(user?.role, "configure")} onClick={() => run(() => api.setApprovalTimeout(m), `approval timeout → ${m} min`)}>{m} min</button>)}
            <span className="text-slate-500">an unanswered approval escalates to a human; it never auto-approves (applies to new approval requests)</span>
          </div>
          <div className="mt-3 text-[11px] text-slate-500">agent budgets (R16): {agentCfg ? Object.entries(agentCfg.budgets).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ") : "…"}</div>
          {!can(user?.role, "configure") && <div className="mt-2 text-xs text-slate-500">only the Platform Engineer (admin) can change configuration</div>}
        </Card>

        <Card title="Resilience (14C · R13)" subtitle="two independent query paths with automatic failover · fail closed on actions · labelled degraded modes"
          icon={<Route size={16} />}
          right={paths && <span className={`chip ${paths.paths.some((p: any) => p.failover) ? "border-sev2/50 text-sev2" : "border-good/50 text-good"}`}>{paths.paths.some((p: any) => p.failover) ? "failover active" : "primary paths"}</span>}>
          <div className="space-y-1">
            {(paths?.paths ?? []).map((p: any) => (
              <div key={p.signal} className="flex items-center gap-2 rounded-lg bg-ink-900/50 px-2.5 py-1.5 text-xs">
                <span className="w-14 font-semibold text-slate-200">{p.signal}</span>
                <span className={p.used === "primary" ? "text-good" : "text-sev2"}>{p.used === "primary" ? "● primary" : "● backup"}</span>
                <span className="truncate text-slate-500">{p.used === "primary" ? `${p.primary.url.split("/").slice(0, 3).join("/")} · ${p.primary.sample ?? ""} · ${p.primary.ms} ms` : `${p.primary.error} → ${p.backup.source}`}</span>
              </div>))}
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            <button className="btn py-1 text-xs" disabled={!can(user?.role, "configure")} onClick={() => run(() => api.pathDrill(!paths?.primary_down_drill), paths?.primary_down_drill ? "primary path restored" : "primary path OFF: failover")}>
              {paths?.primary_down_drill ? "Restore primary path" : "Drill: switch primary path off"}</button>
            <button className="btn py-1 text-xs" disabled={!can(user?.role, "configure")}
              onClick={() => { const down = !(meta?.degraded_modes ?? []).find((d: any) => d.dependency.startsWith("state store"))?.degraded; run(() => api.auditDrill(down), down ? "audit trail DOWN: actions refused (fail closed)" : "audit trail restored"); }}>
              {(meta?.degraded_modes ?? []).find((d: any) => d.dependency.startsWith("state store"))?.degraded ? "Restore audit trail" : "Drill: audit trail unreachable"}</button>
            <span className="self-center text-[11px] text-slate-500">failovers so far: {paths?.failovers_total ?? 0}</span>
          </div>
          <div className="label mb-1 mt-3">dependencies and degraded modes</div>
          <div className="space-y-0.5">
            {(meta?.degraded_modes ?? []).map((d: any) => (
              <div key={d.dependency} className="text-xs"><span className={d.degraded ? "text-sev2" : "text-good"}>{d.degraded ? "◐ degraded" : "● ok"}</span> <span className="text-slate-200">{d.dependency}</span> <span className="text-slate-500">— {d.mode}</span></div>))}
          </div>
        </Card>
      </div>

      <Card title="The platform's own traces (R13)" subtitle="every pipeline stage, worker job, agent tool call and LLM call is a span — stored for the console and exported as OTLP to the Collector"
        icon={<Workflow size={16} />}
        right={tr && <span className={`chip ${tr.export?.collector_reachable === false ? "border-sev2/50 text-sev2" : "border-line text-slate-400"}`}>
          OTLP {tr.export?.enabled ? (tr.export.collector_reachable === false ? "Collector unreachable" : tr.export.collector_reachable ? `exported ${tr.export.exported}` : "pending") : "off"}</span>}>
        <div className="max-h-[420px] space-y-1 overflow-auto">
          {(tr?.traces ?? []).map((t: any) => (
            <div key={t.trace_id}>
              <button onClick={() => setOpen(open === t.trace_id ? null : t.trace_id)} className="flex w-full items-center gap-3 rounded-lg bg-ink-900/40 px-2 py-1.5 text-left text-xs hover:bg-white/5">
                <span className={t.status === "error" ? "text-sev1" : "text-good"}>●</span>
                <span className="font-semibold text-slate-200">{t.root}</span>
                <span className="text-slate-500">{t.spans.length} span(s) · {t.service}</span>
                <span className="ml-auto font-mono text-slate-400">{ms(t.duration_ms)}</span>
                <span className="font-mono text-[10px] text-slate-600">{new Date(t.start).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })}</span>
              </button>
              {open === t.trace_id && (
                <div className="ml-4 mt-1 space-y-0.5 border-l border-line pl-3">
                  {t.spans.map((s: any) => {
                    const t0 = new Date(t.start).getTime();
                    const off = Math.max(0, new Date(s.start).getTime() - t0);
                    const total = Math.max(1, t.duration_ms);
                    return (
                      <div key={s.span_id} className="grid grid-cols-[220px_1fr_70px] items-center gap-2 text-[11px]">
                        <span className={`truncate ${s.parent_id ? "pl-3 text-slate-300" : "font-semibold text-slate-100"}`} title={JSON.stringify(s.attrs)}>{s.name}</span>
                        <div className="relative h-2 rounded bg-ink-950">
                          <div className={`absolute top-0 h-2 rounded ${s.status === "error" ? "bg-sev1" : "bg-accent-soft/70"}`}
                            style={{ left: `${Math.min(99, (off / total) * 100)}%`, width: `${Math.max(1, (s.duration_ms / total) * 100)}%` }} />
                        </div>
                        <span className="text-right font-mono text-slate-500">{ms(s.duration_ms)}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          ))}
          {!tr?.traces?.length && <div className="text-xs text-slate-500">no traces yet — seed an incident, run the agent or analyse a log</div>}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Own metrics (this instance)" subtitle={`Prometheus: GET /metrics · instance ${mx?.instance ?? ""}`} icon={<Activity size={16} />}>
          <div className="label mb-1">slowest stages (p95)</div>
          <div className="max-h-56 space-y-0.5 overflow-auto">
            {(mx?.histograms ?? []).filter((h: any) => h.name === "cha_stage_duration_seconds").sort((a: any, b: any) => b.p95_ms - a.p95_ms).slice(0, 12).map((h: any, k: number) => (
              <div key={k} className="flex justify-between text-xs"><span className="text-slate-300">{h.labels.stage}</span><span className="font-mono text-slate-400">n={h.count} · p50 {h.p50_ms} ms · p95 {h.p95_ms} ms</span></div>))}
          </div>
          <div className="label mb-1 mt-3">counters</div>
          <div className="max-h-40 space-y-0.5 overflow-auto">
            {(mx?.counters ?? []).filter((c: any) => !c.name.startsWith("cha_http")).map((c: any, k: number) => (
              <div key={k} className="flex justify-between text-xs"><span className="text-slate-300">{c.name} <span className="text-slate-500">{Object.entries(c.labels).map(([a, b]) => `${a}=${b}`).join(" ")}</span></span><span className="font-mono text-slate-100">{c.value}</span></div>))}
            {!(mx?.counters ?? []).some((c: any) => !c.name.startsWith("cha_http")) && <div className="text-xs text-slate-500">LLM calls, applied actions and adapter switches are counted here</div>}
          </div>
        </Card>

        <Card title="Git mirror of infra/mesh (R11)" subtitle={git?.note} icon={<GitBranch size={16} />}>
          <div className="mb-2 truncate text-[11px] text-slate-500"><ScrollText size={11} className="mr-1 inline" />{git?.repo}</div>
          <div className="max-h-64 space-y-0.5 overflow-auto">
            {(git?.commits ?? []).map((c: any) => (
              <div key={c.sha} className="flex gap-2 text-xs"><code className="mono-code shrink-0">{c.sha.slice(0, 10)}</code><span className={c.subject.startsWith("Merge") ? "text-good" : c.subject.startsWith("Revert") ? "text-sev2" : "text-slate-300"}>{c.subject}</span></div>))}
            {!git?.commits?.length && <div className="text-xs text-slate-500">empty — switch remediation to <code>git_pr</code>, then approve and execute an incident (e.g. A)</div>}
          </div>
        </Card>
      </div>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  Activity, ArrowRight, BrainCircuit, CheckCircle2, Clock4, Gauge, HeartPulse, Layers, LayoutDashboard,
  PlayCircle, Power, Radio, ShieldAlert, Siren, Sparkles, Target,
} from "lucide-react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { useApp } from "../store";
import { Card, Kpi, PageHeader, SevChip, Spinner, StatusTag, WORKFLOW, pct, useToast } from "../ui";

export default function Dashboard() {
  const { user } = useAuth();
  const toast = useToast();
  const { incidents, refresh, openIncident, setView, catalog, openChat } = useApp();
  const [collect, setCollect] = useState<any>(null);
  const [agent, setAgent] = useState<any>(null);
  const [meta, setMeta] = useState<any>(null);
  const [cal, setCal] = useState<any>(null);
  const [seeding, setSeeding] = useState(false);

  useEffect(() => {
    api.collectStatus().then(setCollect).catch(() => {});
    api.agentConfig().then(setAgent).catch(() => {});
    api.metaHealth().then(setMeta).catch(() => {});
    api.calibration().then(setCal).catch(() => {});
  }, [incidents.length]);

  const s = useMemo(() => {
    const open = incidents.filter((i) => i.status !== "RESOLVED");
    return {
      open: open.length,
      sev1: open.filter((i) => i.severity === "SEV-1").length,
      awaiting: incidents.filter((i) => i.status === "AWAITING_APPROVAL").length,
      escalated: incidents.filter((i) => i.status === "ESCALATED").length,
      resolved: incidents.filter((i) => i.status === "RESOLVED").length,
      attributed: incidents.filter((i) => i.attribution?.attributed).length,
      bySev: ["SEV-1", "SEV-2", "SEV-3"].map((k) => ({ k, n: incidents.filter((i) => i.severity === k).length })),
    };
  }, [incidents]);

  // how many incidents have reached each workflow stage
  const reached = useMemo(() => WORKFLOW.map((_, k) => incidents.filter((i) => {
    const done = i.status === "RESOLVED" ? 8 : i.status === "VERIFYING" ? 7 : ["EXECUTING", "AWAITING_APPROVAL", "ESCALATED"].includes(i.status) ? 5 : 4;
    return done > k;
  }).length), [incidents]);

  const seedAll = async () => {
    setSeeding(true);
    try {
      for (const c of catalog.filter((c) => c.part === "I")) {
        if (!incidents.some((i) => i.scenario === c.id)) await api.ingest(c.id);
      }
      await refresh(); toast("ok", "Seeded scenarios A–H");
    } catch (e: any) { toast("err", e.message); } finally { setSeeding(false); }
  };

  const worst = [...incidents].filter((i) => i.status !== "RESOLVED").sort((a, b) => b.indicator.burn_rate - a.indicator.burn_rate);
  const maxBurn = Math.max(14.4 * 1.2, ...incidents.map((i) => i.indicator.burn_rate));
  const healthy = s.sev1 === 0;

  return (
    <div className="mx-auto max-w-[1400px] p-6">
      <PageHeader icon={<LayoutDashboard size={20} />} title="Operations dashboard"
        subtitle="Kolapata Pay · payments mesh — honest SLIs, evidence-backed attribution, guarded remediation"
        right={<div className="flex gap-2">
          {can(user?.role, "seed") && <button className="btn" disabled={seeding} onClick={seedAll}>{seeding ? <Spinner /> : <Layers size={15} />} Seed A–H</button>}
          <button className="btn btn-primary sheen-hover" onClick={() => setView("simulator")}><PlayCircle size={15} /> Run demo simulator</button>
        </div>} />

      {/* status banner */}
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
        className={`relative mb-5 overflow-hidden rounded-2xl border p-5 ${healthy ? "border-good/30 bg-gradient-to-r from-good/10 via-ink-850 to-ink-850" : "border-sev1/30 bg-gradient-to-r from-sev1/15 via-ink-850 to-ink-850"}`}>
        <div className="flex flex-wrap items-center gap-4">
          <div className={`grid h-12 w-12 place-items-center rounded-2xl ${healthy ? "bg-good/15 text-good" : "bg-sev1/15 text-sev1"}`}>
            {healthy ? <CheckCircle2 size={24} /> : <ShieldAlert size={24} />}
          </div>
          <div className="flex-1">
            <div className="text-lg font-bold text-white">{healthy ? "No user-visible SEV-1 in progress" : `${s.sev1} SEV-1 incident${s.sev1 > 1 ? "s" : ""} burning error budget`}</div>
            <div className="text-sm text-slate-400">
              {incidents.length === 0 ? "No incidents yet — seed scenarios A–H or run the simulator to see the platform work."
                : `${s.open} open · ${s.awaiting} awaiting approval · ${s.escalated} escalated to a human · ${s.resolved} resolved after verified recovery`}
            </div>
          </div>
          {worst[0] && <button className="btn" onClick={() => openChat(worst[0].id, "Explain this incident: what broke, why, and what happens next?")}>
            <Sparkles size={15} /> Explain {worst[0].id}</button>}
        </div>
      </motion.div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi i={0} label="open incidents" value={s.open} icon={<Siren size={18} />} tone="violet" hint={`${incidents.length} total`} onClick={() => setView("incidents")} />
        <Kpi i={1} label="SEV-1 active" value={s.sev1} icon={<ShieldAlert size={18} />} tone="red" hint="burn ≥ 14.4× page threshold" onClick={() => setView("incidents")} />
        <Kpi i={2} label="awaiting human approval" value={s.awaiting} icon={<Clock4 size={18} />} tone="amber" hint="safety chain held the action" onClick={() => setView("incidents")} />
        <Kpi i={3} label="resolved & verified" value={s.resolved} icon={<CheckCircle2 size={18} />} tone="green" hint={`${s.attributed} attributed with evidence`} onClick={() => setView("incidents")} />
      </div>

      {/* workflow funnel */}
      <Card className="mt-5" title="Incident workflow" subtitle="how far each incident has progressed through the eight-stage pipeline" icon={<Activity size={16} />} i={2}>
        <div className="grid grid-cols-4 gap-2 lg:grid-cols-8">
          {WORKFLOW.map((w, k) => {
            const n = reached[k], frac = incidents.length ? n / incidents.length : 0;
            return (
              <motion.div key={w} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 + k * 0.05 }}
                className="relative overflow-hidden rounded-xl border border-line bg-ink-900/60 p-3" title={`${n} of ${incidents.length} incidents reached ${w}`}>
                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-bold text-slate-600">0{k + 1}</span>
                  {k < WORKFLOW.length - 1 && <ArrowRight size={12} className="text-slate-700" />}
                </div>
                <div className="mt-1 text-sm font-semibold text-slate-200">{w}</div>
                <div className="mt-1 text-2xl font-extrabold text-white">{n}</div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-ink-950">
                  <motion.div className="h-full rounded-full bg-gradient-to-r from-accent to-accent-cyan" initial={{ width: 0 }} animate={{ width: `${frac * 100}%` }} transition={{ duration: 0.9, delay: 0.2 + k * 0.05 }} />
                </div>
              </motion.div>
            );
          })}
        </div>
      </Card>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        {/* burn-rate chart */}
        <Card title="Error-budget burn by open incident" subtitle="user-visible burn rate · line = 14.4× page threshold" icon={<Gauge size={16} />} i={3}>
          {worst.length === 0 ? <Empty text="No open incidents" /> : (
            <div className="space-y-2.5">
              {worst.map((i, k) => {
                const w = Math.min(1, i.indicator.burn_rate / maxBurn), th = 14.4 / maxBurn, over = i.indicator.burn_rate >= 14.4;
                return (
                  <button key={i.id} className="group grid w-full grid-cols-[170px_1fr_64px] items-center gap-3 text-left" onClick={() => openIncident(i.id)}
                    title={`${i.id} ${i.title}: burn ${i.indicator.burn_rate}× · user-visible ${pct(i.indicator.user_error_rate)}`}>
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-slate-200 group-hover:text-white">{i.id} · {i.title}</div>
                      <div className="text-[10.5px] text-slate-500">{i.severity}</div>
                    </div>
                    <div className="relative h-5 rounded-md bg-ink-950/80">
                      <motion.div className={`h-full rounded-md ${over ? "bg-sev1/80" : "bg-accent/70"} group-hover:brightness-125`}
                        initial={{ width: 0 }} animate={{ width: `${Math.max(w * 100, 1)}%` }} transition={{ duration: 0.9, delay: k * 0.05, ease: [0.22, 1, 0.36, 1] }} />
                      <div className="absolute -top-1 bottom-[-4px] w-0.5 rounded bg-slate-400/70" style={{ left: `${th * 100}%` }} />
                    </div>
                    <div className="text-right font-mono text-xs text-slate-300">{i.indicator.burn_rate}×</div>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {/* severity mix */}
        <Card title="Severity mix" subtitle="all incidents" icon={<Target size={16} />} i={4}>
          {incidents.length === 0 ? <Empty text="No incidents yet" /> : (
            <>
              <div className="flex h-4 w-full gap-0.5 overflow-hidden rounded-full">
                {s.bySev.filter((x) => x.n).map((x) => (
                  <motion.div key={x.k} title={`${x.k}: ${x.n}`} className={x.k === "SEV-1" ? "bg-sev1" : x.k === "SEV-2" ? "bg-sev2" : "bg-sev3"}
                    initial={{ width: 0 }} animate={{ width: `${(x.n / incidents.length) * 100}%` }} transition={{ duration: 0.9 }} />
                ))}
              </div>
              <div className="mt-4 space-y-2">
                {s.bySev.map((x) => (
                  <div key={x.k} className="flex items-center justify-between text-sm">
                    <SevChip s={x.k} /><span className="font-semibold text-slate-200">{x.n} <span className="font-normal text-slate-500">· {incidents.length ? Math.round((x.n / incidents.length) * 100) : 0}%</span></span>
                  </div>
                ))}
              </div>
              <div className="mt-4 rounded-xl border border-line bg-ink-900/60 p-3 text-xs text-slate-400">
                <b className="text-slate-200">{s.attributed}</b> of {incidents.length} attributed to a specific change with evidence; the rest were <b className="text-sev2">honestly declined</b> rather than guessed.
              </div>
            </>
          )}
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        {/* incident table */}
        <Card title="Recent incidents" subtitle="click a row to open the evidence chain" icon={<Siren size={16} />} i={5}
          right={<button className="text-xs text-accent-soft hover:underline" onClick={() => setView("incidents")}>view all →</button>}>
          {incidents.length === 0 ? <Empty text="Nothing here yet" /> : (
            <div className="-mx-2 overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-500">
                  <th className="px-2 pb-2 font-medium">incident</th><th className="px-2 pb-2 font-medium">severity</th>
                  <th className="px-2 pb-2 font-medium">status</th><th className="px-2 pb-2 font-medium">cause</th><th className="px-2 pb-2 text-right font-medium">user-visible</th>
                </tr></thead>
                <tbody>
                  {incidents.slice(0, 10).map((i, k) => (
                    <motion.tr key={i.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: k * 0.03 }}
                      onClick={() => openIncident(i.id)} className="cursor-pointer border-t border-line/50 transition hover:bg-white/[.03]">
                      <td className="px-2 py-2.5"><div className="font-semibold text-slate-100">{i.id}</div><div className="text-xs text-slate-500">{i.title}</div></td>
                      <td className="px-2"><SevChip s={i.severity} /></td>
                      <td className="px-2"><StatusTag s={i.status} /></td>
                      <td className="max-w-[260px] truncate px-2 text-xs text-slate-400">
                        {i.attribution.attributed ? <><code className="mono-code">{i.attribution.object_name}</code> {i.attribution.previous_value}→{i.attribution.current_value}</> : <span className="text-sev2">declined · insufficient evidence</span>}
                      </td>
                      <td className="px-2 text-right font-mono text-xs text-slate-300">{pct(i.indicator.user_error_rate)}</td>
                    </motion.tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {/* platform health */}
        <div className="space-y-5">
          <Card title="Platform health" subtitle="R7 · R13 · R15 · R14" icon={<HeartPulse size={16} />} i={6}>
            <div className="space-y-2.5">
              <HealthRow icon={<Radio size={15} />} label="OTel Collector" ok={!!collect?.collector_reachable}
                detail={collect ? `${collect.counts?.traces ?? 0} traces · ${collect.counts?.logs ?? 0} logs · ${collect.counts?.metrics ?? 0} metrics` : "…"} />
              <HealthRow icon={<HeartPulse size={15} />} label="Dead-man's switch" ok={!!meta?.dead_mans_switch?.heartbeat_ok}
                detail={meta ? `${meta.alerts?.filter((a: any) => a.firing).length ?? 0} self-alerts firing` : "…"} />
              <HealthRow icon={<Power size={15} />} label="Agent kill switch" ok={!agent?.kill_switch}
                detail={agent ? (agent.kill_switch ? "ENGAGED — agent held at L0" : `off · autonomy ${agent.autonomy?.default}`) : "…"} />
              <HealthRow icon={<BrainCircuit size={15} />} label="AI reasoning" ok
                detail={incidents[0]?.reasoning?.adapter ? `adapter ${incidents[0].reasoning.adapter}` : "LLM with rules fallback"} />
            </div>
          </Card>
          <Card title="Calibration (R14)" subtitle="how trustworthy the attributions are" icon={<Target size={16} />} i={7}>
            <div className="grid grid-cols-3 gap-2 text-center">
              {[["precision", cal?.attribution_precision], ["correct abstain", cal?.correct_abstention_rate], ["evidence valid", cal?.evidence_path_validity]].map(([l, v]) => (
                <div key={l as string} className="rounded-xl border border-line bg-ink-900/60 p-2.5">
                  <div className="text-xl font-extrabold text-good">{v ?? "—"}</div>
                  <div className="text-[10px] uppercase tracking-wide text-slate-500">{l}</div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function HealthRow({ icon, label, ok, detail }: { icon: JSX.Element; label: string; ok: boolean; detail: string }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-ink-900/60 px-3 py-2.5">
      <span className={`grid h-8 w-8 place-items-center rounded-lg ${ok ? "bg-good/10 text-good" : "bg-sev1/10 text-sev1"}`}>{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium text-slate-200">{label}</div>
        <div className="truncate text-[11px] text-slate-500">{detail}</div>
      </div>
      <span className={`flex items-center gap-1.5 text-[11px] font-semibold ${ok ? "text-good" : "text-sev1"}`}>
        <span className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-good" : "bg-sev1 animate-pulse2"}`} />{ok ? "OK" : "ATTN"}
      </span>
    </div>
  );
}

const Empty = ({ text }: { text: string }) => <div className="py-8 text-center text-sm text-slate-600">{text}</div>;

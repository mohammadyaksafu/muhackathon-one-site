import { useEffect, useState } from "react";
import { api } from "../api";
import { Activity, Compass, FlaskConical, GitPullRequestArrow, HeartPulse, Link2, ShieldCheck, Target } from "lucide-react";
import { useApp } from "../store";
import { Card, PageHeader } from "../ui";

export default function Analysis() {
  const { titleOf } = useApp();
  const [scen, setScen] = useState<string[]>([]);
  const [sel, setSel] = useState("I");
  const [obs, setObs] = useState<any>(null);
  const [cor, setCor] = useState<any>(null);
  const [att, setAtt] = useState<any>(null);
  const [saga, setSaga] = useState<any>(null);
  const [ver, setVer] = useState<any>(null);
  const [meta, setMeta] = useState<any>(null);
  const [cal, setCal] = useState<any>(null);
  const [err, setErr] = useState("");

  useEffect(() => { api.analysisScenarios().then(setScen).catch(() => {}); api.metaHealth().then(setMeta).catch(()=>{}); api.calibration().then(setCal).catch(()=>{}); }, []);
  useEffect(() => { loadScenario(sel); }, [sel]);

  const loadScenario = async (s: string) => {
    setErr("");
    try {
      const [o, c, a, sg, v] = await Promise.all([
        api.observe(s), api.correlate(s), api.attributeAdvanced(s), api.remediateSaga(s), api.verifyCauseSymptom(s),
      ]);
      setObs(o); setCor(c); setAtt(a); setSaga(sg); setVer(v);
    } catch (e: any) { setErr(e.message); }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-6">
      <PageHeader icon={<FlaskConical size={20} />} title="Advanced analysis" subtitle="R8 Observe · R9 Correlate · R10 Attribute · R11 Remediate · R12 Verify · R13 Meta · R14 Learn" />

      <div className="grid gap-1.5 sm:grid-cols-3 lg:grid-cols-5">
        {scen.map((s) => (
          <button key={s} onClick={() => setSel(s)}
            className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-left transition ${s === sel ? "border-accent/60 bg-accent/15 shadow-glow" : "border-line bg-ink-800/70 hover:border-accent-soft/60"}`}>
            <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-md text-xs font-bold ${s === sel ? "bg-accent-grad text-white" : "bg-accent/15 text-accent-soft"}`}>{s}</span>
            <span className={`truncate text-[12.5px] ${s === sel ? "text-white" : "text-slate-300"}`}>{titleOf(s)}</span>
          </button>
        ))}
      </div>
      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      <div className="grid gap-4 md:grid-cols-2">
        {/* R8 */}
        {obs && <Card title={`R8 · Observe — ${obs.title}`} icon={<Activity size={16} />}>
          <div className="text-sm">
            <div className="label mb-1">burn-rate ladder (72h, 1-min counters)</div>
            <table className="w-full"><tbody>
              {obs.tiers.map((t: any) => (
                <tr key={t.tier} className="border-t border-line/60"><td>tier {t.tier} · {t.window_hours}h</td><td>{t.burn}×</td><td className={t.fires ? "text-sev1" : "text-slate-500"}>{t.fires ? "FIRES" : "ok"}</td></tr>
              ))}
            </tbody></table>
            <div className="mt-2 flex flex-wrap gap-2 text-xs">
              <Flag on={obs.counter_reset_detected} label="counter reset" />
              <Flag on={obs.scrape_gap_detected} label="scrape gap" />
              <Flag on={obs.no_data_alert} label="no-data alert" />
              <Flag on={obs.low_traffic_guard} label="low-traffic guard" />
              {obs.latency_sli && <Flag on={obs.latency_sli.fires} label={`latency SLI ${(obs.latency_sli.p_under_300ms*100).toFixed(1)}%`} />}
            </div>
            {Object.entries(obs.merchants || {}).map(([m, v]: any) => (
              <div key={m} className="mt-1 text-xs text-slate-400">merchant {m}: error {(v.error_rate*100).toFixed(1)}% ({v.requests_1h} req/1h){v.error_rate >= 0.99 ? " — 100% failure inside a healthy aggregate" : ""}</div>
            ))}
          </div>
        </Card>}

        {/* R9 */}
        {cor && <Card title="R9 · Correlate" icon={<Link2 size={16} />}>
          <div className="text-sm text-slate-300">spans {cor.spans} · joined traces {cor.joined_trace_ids} · <span className="text-sev2">join gaps {cor.join_gap_count}</span> · orphan CLIENT spans {cor.orphan_client_spans.length}</div>
          <div className="label mt-2">bounded queries ({cor.queries.length}/{cor.query_budget})</div>
          {cor.queries.map((q: any, i: number) => <div key={i} className="text-xs text-slate-500"><span className="text-accent-soft">{q.lang}</span> <code className="mono-code">{q.query.slice(0,70)}</code></div>)}
        </Card>}

        {/* R10 */}
        {att && <Card title="R10 · Attribute (mechanism, not recency)" icon={<Compass size={16} />}
          right={<span className={`chip ${att.verdict === "attributed" ? "border-good/40 bg-good/10 text-good" : att.verdict === "upstream_dependency" ? "border-sev3/40 bg-sev3/10 text-sev3" : "border-sev2/40 bg-sev2/10 text-sev2"}`}>{String(att.verdict).replace(/_/g, " ")}</span>}>
          <div className="text-sm text-slate-300">{att.mechanism_text}</div>
          {att.discriminator && <div className="mt-2 rounded-lg bg-ink-900/60 px-3 py-2 text-xs text-slate-400"><span className="label mr-1">discriminator</span>{att.discriminator}</div>}
          {att.dependency && <div className="mt-2 rounded-lg border border-sev3/30 bg-sev3/5 px-3 py-2 text-xs text-sev3">upstream dependency: <b>{att.dependency.service} → {att.dependency.system}</b> — {att.dependency.evidence}</div>}
          <div className="label mt-3 mb-1">candidates ranked by mechanism (searched: {att.sources_seen.join(", ")})</div>
          <div className="space-y-1">
            {att.candidates_ranked_by_mechanism.slice(0, 4).map((c: any, i: number) => (
              <div key={i} className={`rounded-lg px-2.5 py-1.5 text-xs ${c.relevance >= 3 ? "bg-good/10" : c.relevance < 0 ? "bg-ink-900/40 opacity-70" : "bg-ink-900/60"}`}>
                <div className="flex items-center gap-2"><span className="text-accent-soft">{c.source}</span><code className="mono-code">{c.ref}</code>
                  <span className="ml-auto font-mono text-slate-500">rel {c.relevance}{c.minutes_before != null ? ` · ${c.minutes_before} min before` : ""}</span></div>
                {c.why.length > 0 && <div className="mt-0.5 text-slate-500">{c.why.join("; ")}</div>}
              </div>
            ))}
          </div>
          {att.ruled_out?.length > 0 && <><div className="label mt-2">ruled out</div>{att.ruled_out.map((r: string, i: number) => <div key={i} className="text-xs text-slate-500">✗ {r}</div>)}</>}
          {att.missing_evidence?.length > 0 && <><div className="label mt-2">missing evidence</div>{att.missing_evidence.map((r: string, i: number) => <div key={i} className="text-xs text-sev2">• {r}</div>)}</>}
        </Card>}

        {/* R11 */}
        {saga && <Card title="R11 · Remediate (Git Saga)" icon={<GitPullRequestArrow size={16} />}>
          <ol className="space-y-0.5 text-xs">
            {saga.saga_steps.map((s: any, i: number) => <li key={i}><span className="text-accent-soft">{i+1}. {s.step}</span> <span className="text-slate-500">↩ {s.compensation}</span></li>)}
          </ol>
          <div className="label mt-2">hazards</div>
          {saga.hazards.map((h: string, i: number) => <div key={i} className="text-xs text-sev2">⚠ {h}</div>)}
        </Card>}

        {/* R12 */}
        {ver && <Card title="R12 · Verify (cause + symptom)" icon={<ShieldCheck size={16} />}>
          <div className="text-sm">cause removed: <b className={ver.cause_removed?"text-good":"text-sev1"}>{String(ver.cause_removed)}</b> · symptom resolved: <b className={ver.symptom_resolved?"text-good":"text-sev1"}>{String(ver.symptom_resolved)}</b></div>
          <div className="text-sm">verified: <b className={ver.verified?"text-good":"text-sev1"}>{String(ver.verified)}</b> {ver.metastable && <span className="text-sev2">· metastable</span>}</div>
          <div className="mt-1 text-xs text-slate-400">{ver.recommendation}</div>
        </Card>}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {/* R13 */}
        {meta && <Card title="R13 · Meta / self-observability" icon={<HeartPulse size={16} />}>
          <div className="text-sm">platform SLO {(meta.platform_slo.objective*100).toFixed(1)}% · dead-man's switch: <b className={meta.dead_mans_switch.heartbeat_ok?"text-good":"text-sev1"}>{meta.dead_mans_switch.heartbeat_ok?"beating":"TRIGGERED"}</b></div>
          <div className="label mt-2">the three 14B alerts</div>
          {meta.alerts.map((a: any) => <div key={a.id} className="text-xs"><span className={a.firing?"text-sev1":"text-good"}>{a.firing?"● FIRING":"○ clear"}</span> {a.id} <span className="text-slate-500">— {a.detail}</span></div>)}
        </Card>}

        {/* R14 */}
        {cal && <Card title="R14 · Learn / calibration" icon={<Target size={16} />}>
          <div className="flex flex-wrap gap-5 text-sm">
            <div><div className="label">precision</div><div className="text-xl font-bold text-good">{cal.attribution_precision ?? "—"}</div></div>
            <div><div className="label">correct abstention</div><div className="text-xl font-bold text-good">{cal.correct_abstention_rate ?? "—"}</div></div>
            <div><div className="label">evidence validity</div><div className="text-xl font-bold text-good">{cal.evidence_path_validity ?? "—"}</div></div>
          </div>
          <div className="mt-2 text-xs text-slate-400">{cal.post_incident_review}</div>
        </Card>}
      </div>
    </div>
  );
}

function Flag({ on, label }: { on: boolean; label: string }) {
  return <span className={`chip ${on ? "border-sev2/50 text-sev2 bg-sev2/10" : "border-line text-slate-500"}`}>{on ? "● " : "○ "}{label}</span>;
}

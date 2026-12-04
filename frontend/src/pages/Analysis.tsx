import { useEffect, useState } from "react";
import { api, type ScenarioMeta } from "../api";
import { Card } from "../ui";

export default function Analysis() {
  const [scen, setScen] = useState<string[]>([]);
  const [catalog, setCatalog] = useState<ScenarioMeta[]>([]);
  const [sel, setSel] = useState("I");
  const [obs, setObs] = useState<any>(null);
  const [cor, setCor] = useState<any>(null);
  const [att, setAtt] = useState<any>(null);
  const [saga, setSaga] = useState<any>(null);
  const [ver, setVer] = useState<any>(null);
  const [meta, setMeta] = useState<any>(null);
  const [cal, setCal] = useState<any>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.analysisScenarios().then(setScen).catch(() => {});
    api.scenarioCatalog().then(setCatalog).catch(() => {});
    api.metaHealth().then(setMeta).catch(()=>{}); api.calibration().then(setCal).catch(()=>{});
  }, []);
  useEffect(() => { loadScenario(sel); }, [sel]);

  const metaFor = (s: string) => catalog.find((c) => c.id === s);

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
    <div className="mx-auto max-w-5xl space-y-4 p-5">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-bold text-slate-100">🔬 Analysis</h1>
        <span className="text-sm text-slate-500">R8 Observe · R9 Correlate · R10 Attribute · R11 Remediate · R12 Verify · R13 Meta · R14 Learn</span>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {scen.map((s) => {
          const m = metaFor(s);
          return (
            <button key={s} title={m ? `${m.title} — ${m.blurb}` : `scenario ${s}`}
              className={`btn px-3 py-1 ${s === sel ? "btn-primary" : ""}`} onClick={() => setSel(s)}>{s}</button>
          );
        })}
      </div>
      {metaFor(sel) && (
        <div className="rounded-lg border border-line bg-ink-800/50 px-3.5 py-2 text-xs text-slate-400">
          <b className="text-slate-200">{metaFor(sel)!.title}</b> — {metaFor(sel)!.blurb}
          <span className="text-slate-500"> · watch for: {metaFor(sel)!.watch}</span>
        </div>
      )}
      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      <div className="grid gap-4 md:grid-cols-2">
        {/* R8 */}
        {obs && <Card title={`R8 · Observe — ${obs.title}`} icon="📈">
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
        {cor && <Card title="R9 · Correlate" icon="🔗">
          <div className="text-sm text-slate-300">spans {cor.spans} · joined traces {cor.joined_trace_ids} · <span className="text-sev2">join gaps {cor.join_gap_count}</span> · orphan CLIENT spans {cor.orphan_client_spans.length}</div>
          <div className="label mt-2">bounded queries ({cor.queries.length}/{cor.query_budget})</div>
          {cor.queries.map((q: any, i: number) => <div key={i} className="text-xs text-slate-500"><span className="text-accent-soft">{q.lang}</span> <code className="mono-code">{q.query.slice(0,70)}</code></div>)}
        </Card>}

        {/* R10 */}
        {att && <Card title="R10 · Attribute (mechanism, not recency)" icon="🧭">
          <div className="text-sm">dominant flag <b className="text-slate-100">{att.dominant_flag}</b> → field <code className="mono-code">{att.mechanism_field}</code></div>
          <div className="label mt-1">response_flags × reporter</div>
          <div className="text-xs text-slate-400">{Object.entries(att.flag_reporter_matrix).map(([k,v]:any)=>`${k}=${v}`).join("  ")}</div>
          <div className="label mt-2">top candidate (from {att.sources_seen.join(", ")})</div>
          {att.candidates_ranked_by_mechanism[0] && (
            <div className="text-xs text-slate-300">
              <span className="text-accent-soft">{att.candidates_ranked_by_mechanism[0].source}</span> {att.candidates_ranked_by_mechanism[0].ref} · rel {att.candidates_ranked_by_mechanism[0].relevance}
              <div className="text-slate-500">{(att.candidates_ranked_by_mechanism[0].why||[]).join("; ")}</div>
              <div className="text-slate-500">identity: author={String(att.candidates_ranked_by_mechanism[0].identity.author)} bot={String(att.candidates_ranked_by_mechanism[0].identity.bot)} svc-acct={String(att.candidates_ranked_by_mechanism[0].identity.service_account)}</div>
            </div>
          )}
        </Card>}

        {/* R11 */}
        {saga && <Card title="R11 · Remediate (Git Saga)" icon="🪢">
          <ol className="space-y-0.5 text-xs">
            {saga.saga_steps.map((s: any, i: number) => <li key={i}><span className="text-accent-soft">{i+1}. {s.step}</span> <span className="text-slate-500">↩ {s.compensation}</span></li>)}
          </ol>
          <div className="label mt-2">hazards</div>
          {saga.hazards.map((h: string, i: number) => <div key={i} className="text-xs text-sev2">⚠ {h}</div>)}
        </Card>}

        {/* R12 */}
        {ver && <Card title="R12 · Verify (cause + symptom)" icon="✅">
          <div className="text-sm">cause removed: <b className={ver.cause_removed?"text-good":"text-sev1"}>{String(ver.cause_removed)}</b> · symptom resolved: <b className={ver.symptom_resolved?"text-good":"text-sev1"}>{String(ver.symptom_resolved)}</b></div>
          <div className="text-sm">verified: <b className={ver.verified?"text-good":"text-sev1"}>{String(ver.verified)}</b> {ver.metastable && <span className="text-sev2">· metastable</span>}</div>
          <div className="mt-1 text-xs text-slate-400">{ver.recommendation}</div>
        </Card>}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {/* R13 */}
        {meta && <Card title="R13 · Meta / self-observability" icon="🫀">
          <div className="text-sm">platform SLO {(meta.platform_slo.objective*100).toFixed(1)}% · dead-man's switch: <b className={meta.dead_mans_switch.heartbeat_ok?"text-good":"text-sev1"}>{meta.dead_mans_switch.heartbeat_ok?"beating":"TRIGGERED"}</b></div>
          <div className="label mt-2">the three 14B alerts</div>
          {meta.alerts.map((a: any) => <div key={a.id} className="text-xs"><span className={a.firing?"text-sev1":"text-good"}>{a.firing?"● FIRING":"○ clear"}</span> {a.id} <span className="text-slate-500">— {a.detail}</span></div>)}
        </Card>}

        {/* R14 */}
        {cal && <Card title="R14 · Learn / calibration" icon="🎯">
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

import { useEffect, useState } from "react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { Bug, Inbox, Play, Radio, Satellite } from "lucide-react";
import { useApp } from "../store";
import { Card, PageHeader, Spinner } from "../ui";

const ADV = ["I", "J", "K", "L", "M", "N", "O", "P", "Q"];
const FAULT_LABEL: Record<string, string> = {
  broken_traceparent: "Broken traceparent",
  split_tail_sampler: "Split tail sampler",
  dropped_exemplars: "Dropped exemplars",
  collector_outage_90s: "90-second Collector outage",
};

export default function Collect() {
  const { user } = useAuth();
  const { titleOf } = useApp();
  const [status, setStatus] = useState<any>(null);
  const [last, setLast] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [faultScen, setFaultScen] = useState("I");
  const [fault, setFault] = useState("broken_traceparent");
  const [faultRes, setFaultRes] = useState<any>(null);
  const injectFault = async () => {
    setErr(""); setBusy("fault");
    try { setFaultRes(await api.collectFault(faultScen, fault)); }
    catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  };

  const refresh = () => api.collectStatus().then(setStatus).catch((e) => setErr(e.message));
  useEffect(() => { refresh(); const t = setInterval(refresh, 5000); return () => clearInterval(t); }, []);

  const replay = async (s: string) => {
    setErr(""); setBusy(s);
    try { setLast(await api.collectReplay(s)); refresh(); }
    catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  };

  const healthy = status?.collector_reachable;

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-6">
      <PageHeader icon={<Radio size={20} />} title="Collect" subtitle="R7 · ingest metrics, traces and logs through a real OpenTelemetry Collector" />

      <Card title="Collector pipeline" subtitle="OTLP → tail-sampling → dedupe → store" icon={<Satellite size={16} />}
        right={<span className={`chip ${healthy ? "border-good/50 text-good bg-good/10" : "border-sev1/50 text-sev1 bg-sev1/10"}`}>{healthy ? "● HEALTHY" : "● DEGRADED"}</span>}>
        <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
          <div className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">collector</div><div className="mt-1 truncate text-xs text-slate-300">{status?.collector_url}</div></div>
          {[["traces", status?.counts?.traces], ["logs", status?.counts?.logs], ["metrics", status?.counts?.metrics]].map(([l, v]) => (
            <div key={l} className="rounded-xl border border-line bg-ink-900/60 p-3"><div className="label">{l}</div><div className="mt-1 text-2xl font-extrabold text-white">{v ?? 0}</div></div>
          ))}
        </div>
        {!healthy && <div className="mt-3 rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">
          Collector unreachable — degraded mode (analysis continues; dedupe prevents double-counting on recovery). Demo the 90s outage: <code className="mono-code">docker compose -f stack/docker-compose.yml stop otel-collector</code></div>}
      </Card>

      <Card title="Replay an advanced scenario through the Collector" icon={<Play size={16} />}>
        <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {ADV.map((s) => (
            <button key={s} disabled={!can(user?.role, "seed") || !!busy} onClick={() => replay(s)}
              className="group flex items-center gap-2 rounded-lg border border-line bg-ink-800/70 px-2.5 py-2 text-left transition hover:border-accent-soft/60 disabled:opacity-50">
              <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-md text-xs font-bold ${busy === s ? "bg-accent text-white" : "bg-accent/15 text-accent-soft"}`}>{busy === s ? <Spinner className="h-3 w-3" /> : s}</span>
              <span className="truncate text-[12.5px] text-slate-300 group-hover:text-white">{titleOf(s)}</span>
            </button>
          ))}
        </div>
        <div className="mt-1 text-[11px] text-slate-500">72h counters + OTLP traces/logs → forwarded to the real Collector, then ingested with tail-sampling + dedupe.</div>
      </Card>

      <Card title="Inject a Collector fault" subtitle="R7 · each fault is injected, detected and handled — the platform labels degraded data instead of pretending it is complete" icon={<Bug size={16} />}>
        <div className="flex flex-wrap items-center gap-2">
          <select className="input py-1.5 text-sm" value={fault} onChange={(e) => setFault(e.target.value)}>
            {Object.entries(FAULT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <span className="text-xs text-slate-500">on scenario</span>
          <select className="input py-1.5 text-sm" value={faultScen} onChange={(e) => setFaultScen(e.target.value)}>
            {ADV.map((s) => <option key={s} value={s}>{s} — {titleOf(s)}</option>)}
          </select>
          <button className="btn btn-primary" disabled={!can(user?.role, "seed") || !!busy} onClick={injectFault}>
            {busy === "fault" ? <Spinner className="h-3 w-3" /> : <Bug size={14} />} Inject
          </button>
        </div>
        {faultRes && (
          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <div><div className="label mb-1">injected</div><p className="text-sm text-sev2">{faultRes.injected}</p>
              <div className="label mb-1 mt-3">numbers</div>
              <div className="space-y-0.5">{Object.entries(faultRes.numbers ?? {}).map(([k, v]) => (
                <div key={k} className="flex justify-between text-xs"><span className="text-slate-400">{k.replace(/_/g, " ")}</span><span className="font-mono text-slate-100">{String(v)}</span></div>))}</div>
            </div>
            <div><div className="label mb-1">detected</div>{(faultRes.detected ?? []).map((d: string, i: number) => <div key={i} className="mb-1 text-xs text-slate-300">● {d}</div>)}</div>
            <div><div className="label mb-1">handled</div>{(faultRes.handled ?? []).map((d: string, i: number) => <div key={i} className="mb-1 text-xs text-good">✓ {d}</div>)}
              {faultRes.labelled_degraded && <div className="mt-2 chip border-sev2/50 text-sev2">labelled DEGRADED</div>}
              {faultRes.real_drill && <div className="mt-2 text-[11px] text-slate-500">real drill: <code className="mono-code">{faultRes.real_drill}</code></div>}</div>
          </div>
        )}
      </Card>

      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      {last && (
        <Card title={`Last replay · scenario ${last.scenario} — ${last.title ?? ""}`} icon={<Inbox size={16} />}>
          <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-3">
            <div><div className="label">forwarded to collector</div><div className="text-slate-100">{JSON.stringify(last.forwarded_to_collector)}</div></div>
            <div><div className="label">signals (t/l/m)</div><div className="text-slate-100">{last.signals?.traces} / {last.signals?.logs} / {last.signals?.metrics}</div></div>
            <div><div className="label">error traces kept (tail-sampling)</div><div className="text-slate-100">{last.error_traces_kept_by_tail_sampling}</div></div>
            <div><div className="label">ingested new</div><div className="text-good">{last.ingested_new}</div></div>
            <div><div className="label">duplicates skipped</div><div className="text-sev2">{last.duplicates_skipped}</div></div>
            <div><div className="label">degraded</div><div className={last.degraded ? "text-sev1" : "text-good"}>{String(last.degraded)}</div></div>
          </div>
          <div className="mt-2 text-[11px] text-slate-500">Replay the same scenario again → ingested new = 0, duplicates skipped &gt; 0 (no double-count, R7).</div>
        </Card>
      )}
    </div>
  );
}

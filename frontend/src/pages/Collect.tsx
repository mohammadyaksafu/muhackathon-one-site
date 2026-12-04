import { useEffect, useState } from "react";
import { api, type ScenarioMeta } from "../api";
import { can, useAuth } from "../auth";
import { Card } from "../ui";

export default function Collect() {
  const { user } = useAuth();
  const [status, setStatus] = useState<any>(null);
  const [catalog, setCatalog] = useState<ScenarioMeta[]>([]);
  const [last, setLast] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const adv = catalog.filter((c) => c.band === "advanced").map((c) => c.id).filter((s) => s !== "R");

  const refresh = () => api.collectStatus().then(setStatus).catch((e) => setErr(e.message));
  useEffect(() => {
    api.scenarioCatalog().then(setCatalog).catch(() => {});
    refresh();
    const t = setInterval(refresh, 5000);
    return () => clearInterval(t);
  }, []);

  const replay = async (s: string) => {
    setErr(""); setBusy(s);
    try { setLast(await api.collectReplay(s)); refresh(); }
    catch (e: any) { setErr(e.message); }
    finally { setBusy(""); }
  };

  const healthy = status?.collector_reachable;

  return (
    <div className="mx-auto max-w-4xl space-y-4 p-5">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-bold text-slate-100">🛰 Collect</h1>
        <span className="text-sm text-slate-500">R7 · ingest three signals through a real OpenTelemetry Collector</span>
      </div>

      <Card title="Collector pipeline" icon="📡"
        right={<span className={`chip ${healthy ? "border-good/50 text-good bg-good/10" : "border-sev1/50 text-sev1 bg-sev1/10"}`}>{healthy ? "● HEALTHY" : "● DEGRADED"}</span>}>
        <div className="grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
          <div><div className="label">collector</div><div className="truncate text-slate-300">{status?.collector_url}</div></div>
          <div><div className="label">traces</div><div className="text-slate-100">{status?.counts?.traces ?? 0}</div></div>
          <div><div className="label">logs</div><div className="text-slate-100">{status?.counts?.logs ?? 0}</div></div>
          <div><div className="label">metrics</div><div className="text-slate-100">{status?.counts?.metrics ?? 0}</div></div>
        </div>
        {!healthy && <div className="mt-3 rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">
          Collector unreachable — degraded mode (analysis continues; dedupe prevents double-counting on recovery). Demo the 90s outage: <code className="mono-code">docker compose -f stack/docker-compose.yml stop otel-collector</code></div>}
      </Card>

      <Card title="Replay an advanced scenario through the Collector" icon="▶">
        <div className="flex flex-wrap gap-1.5">
          {adv.map((s) => {
            const m = catalog.find((c) => c.id === s);
            return (
              <button key={s} title={m ? `${m.title} — ${m.blurb}` : `scenario ${s}`}
                className={`btn px-2.5 py-1 ${busy === s ? "animate-pulse2" : ""}`} disabled={!can(user?.role, "seed")} onClick={() => replay(s)}>{s}</button>
            );
          })}
        </div>
        <div className="mt-1 text-[11px] text-slate-500">72h counters + OTLP traces/logs → forwarded to the real Collector, then ingested with tail-sampling + dedupe. Hover a button to see what the scenario demonstrates.</div>
      </Card>

      {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}

      {last && (
        <Card title={`Last replay · scenario ${last.scenario} — ${last.title ?? ""}`} icon="📥">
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

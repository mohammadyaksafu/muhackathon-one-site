import { useEffect, useState } from "react";
import { api } from "../api";
import { can, useAuth } from "../auth";
import { Inbox, Play, Radio, Satellite } from "lucide-react";
import { useApp } from "../store";
import { Card, PageHeader, Spinner } from "../ui";

const ADV = ["I", "J", "K", "L", "M", "N", "O", "P", "Q"];

export default function Collect() {
  const { user } = useAuth();
  const { titleOf } = useApp();
  const [status, setStatus] = useState<any>(null);
  const [last, setLast] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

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

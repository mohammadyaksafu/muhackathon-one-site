import { useState } from "react";
import { useAuth } from "../auth";

const DEMO = [
  { u: "admin", p: "admin123", role: "Platform Engineer — full control" },
  { u: "sre", p: "sre123", role: "SRE On-Call — approve / execute / close" },
  { u: "viewer", p: "viewer123", role: "Service Owner / Manager — read only" },
];

export default function Login() {
  const { login } = useAuth();
  const [u, setU] = useState("sre");
  const [p, setP] = useState("sre123");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(""); setBusy(true);
    try { await login(u, p); }
    catch (ex: any) { setErr(ex.message || "login failed"); }
    finally { setBusy(false); }
  };

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-md animate-fade-in">
        <div className="mb-8 text-center">
          <div className="text-4xl">🫖</div>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-100">CHA-BAGAN OPS AI</h1>
          <p className="text-sm text-slate-500">Agentic AI Incident Commander · Service Mesh</p>
        </div>
        <form onSubmit={submit} className="card shadow-glow space-y-4">
          <div>
            <label className="label">Username</label>
            <input className="mt-1 w-full rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm outline-none focus:border-accent-soft"
              value={u} onChange={(e) => setU(e.target.value)} autoFocus />
          </div>
          <div>
            <label className="label">Password</label>
            <input type="password" className="mt-1 w-full rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm outline-none focus:border-accent-soft"
              value={p} onChange={(e) => setP(e.target.value)} />
          </div>
          {err && <div className="rounded-lg border border-sev1/40 bg-sev1/10 px-3 py-2 text-sm text-sev1">{err}</div>}
          <button className="btn btn-primary w-full justify-center" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <div className="mt-5 card">
          <div className="label mb-2">Demo accounts (click to fill)</div>
          <div className="space-y-1.5">
            {DEMO.map((d) => (
              <button key={d.u} onClick={() => { setU(d.u); setP(d.p); }}
                className="flex w-full items-center justify-between rounded-lg border border-line bg-ink-700/50 px-3 py-2 text-left text-sm transition hover:border-accent-soft">
                <span><span className="font-semibold text-slate-200">{d.u}</span> <span className="text-slate-500">/ {d.p}</span></span>
                <span className="text-[11px] text-slate-500">{d.role}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

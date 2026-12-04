import { useState } from "react";
import { motion } from "framer-motion";
import { useAuth } from "../auth";
import { useToast } from "../ui";
import { LogoMark } from "../components/Logo";
import { BrainCircuit, ShieldCheck, Workflow } from "lucide-react";

const DEMO = [
  { u: "admin", p: "admin123", role: "Platform Engineer", perm: "full control", c: "text-accent-soft" },
  { u: "sre", p: "sre123", role: "SRE On-Call", perm: "approve · execute · close", c: "text-good" },
  { u: "viewer", p: "viewer123", role: "Service Owner / Manager", perm: "read only", c: "text-sev3" },
];

export default function Login() {
  const { login } = useAuth();
  const toast = useToast();
  const [u, setU] = useState("sre");
  const [p, setP] = useState("sre123");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true);
    try { await login(u, p); toast("ok", `Signed in as ${u}`); }
    catch (ex: any) { toast("err", ex.message || "login failed"); }
    finally { setBusy(false); }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden p-6">
      {/* animated background orbs */}
      <motion.div className="pointer-events-none absolute -left-40 top-1/4 h-96 w-96 rounded-full bg-accent/20 blur-3xl animate-float" />
      <motion.div className="pointer-events-none absolute -right-32 bottom-10 h-80 w-80 rounded-full bg-accent-cyan/10 blur-3xl animate-float" style={{ animationDelay: "-3s" }} />

      <motion.div className="relative w-full max-w-md"
        initial={{ opacity: 0, y: 24, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}>
        <div className="mb-8 text-center">
          <motion.div className="mx-auto mb-4 w-fit rounded-[20px] shadow-glow"
            initial={{ rotate: -8, scale: 0.8 }} animate={{ rotate: 0, scale: 1 }} transition={{ type: "spring", stiffness: 200 }}>
            <LogoMark size={68} />
          </motion.div>
          <h1 className="bg-gradient-to-r from-white to-slate-400 bg-clip-text text-2xl font-bold tracking-tight text-transparent">
            CHA-BAGAN OPS AI
          </h1>
          <p className="mt-1 text-sm text-slate-500">Agentic AI Incident Commander · Service Mesh</p>
          <div className="mt-4 flex justify-center gap-2 text-[11px] text-slate-400">
            {[[<Workflow size={12} />, "8-stage workflow"], [<BrainCircuit size={12} />, "LLM reasoning"], [<ShieldCheck size={12} />, "guardrails in code"]].map(([i, t], k) => (
              <span key={k} className="flex items-center gap-1 rounded-full border border-line bg-ink-800/60 px-2.5 py-1">{i}{t}</span>
            ))}
          </div>
        </div>

        <form onSubmit={submit} className="card space-y-4">
          <div>
            <label className="label">Username</label>
            <input className="input mt-1.5" value={u} onChange={(e) => setU(e.target.value)} autoFocus />
          </div>
          <div>
            <label className="label">Password</label>
            <input type="password" className="input mt-1.5" value={p} onChange={(e) => setP(e.target.value)} />
          </div>
          <motion.button whileTap={{ scale: 0.98 }} className="btn btn-primary sheen-hover w-full" disabled={busy}>
            {busy ? "Signing in…" : "Sign in →"}
          </motion.button>
        </form>

        <div className="mt-5 card">
          <div className="label mb-2.5">Demo accounts · click to fill</div>
          <div className="space-y-2">
            {DEMO.map((d, i) => (
              <motion.button key={d.u} onClick={() => { setU(d.u); setP(d.p); }}
                initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.3 + i * 0.08 }}
                whileHover={{ x: 3 }}
                className="flex w-full items-center justify-between rounded-lg border border-line bg-ink-750/50 px-3.5 py-2.5 text-left transition hover:border-accent-soft/60">
                <span className="text-sm"><b className={d.c}>{d.u}</b> <span className="text-slate-600">/ {d.p}</span></span>
                <span className="text-right text-[11px] leading-tight text-slate-500">{d.role}<br /><span className="text-slate-600">{d.perm}</span></span>
              </motion.button>
            ))}
          </div>
        </div>
      </motion.div>
    </div>
  );
}

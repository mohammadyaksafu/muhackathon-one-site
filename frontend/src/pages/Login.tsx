import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { useAuth } from "../auth";
import { useToast } from "../ui";
import { LangToggle, useT } from "../i18n";
import { LogoMark } from "../components/Logo";
import { BrainCircuit, Eye, EyeOff, Lock, ShieldCheck, Workflow } from "lucide-react";

const DEMO = [
  { u: "admin", p: "admin123", role: "Platform Engineer", perm: "full control", c: "text-accent-soft" },
  { u: "sre", p: "sre123", role: "SRE On-Call", perm: "approve · execute · close", c: "text-good" },
  { u: "viewer", p: "viewer123", role: "Service Owner / Manager", perm: "read only", c: "text-sev3" },
];

const REMEMBER_KEY = "cb-login-last-user";

export default function Login() {
  const tr = useT();
  const { login } = useAuth();
  const toast = useToast();
  const [u, setU] = useState(() => {
    try { return localStorage.getItem(REMEMBER_KEY) ?? "sre"; }
    catch { return "sre"; }
  });
  const [p, setP] = useState("sre123");
  const [show, setShow] = useState(false);
  const [remember, setRemember] = useState(true);
  const [caps, setCaps] = useState(false);
  const [busy, setBusy] = useState(false);

  const canSubmit = u.trim().length > 0 && p.length > 0 && !busy;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    const username = u.trim();
    try {
      await login(username, p);
      try {
        if (remember) localStorage.setItem(REMEMBER_KEY, username);
        else localStorage.removeItem(REMEMBER_KEY);
      } catch { /* storage may be unavailable in private mode */ }
      toast("ok", `Signed in as ${username}`);
    } catch (ex: any) {
      toast("err", ex.message || "login failed");
    } finally {
      setBusy(false);
    }
  };

  // Caps Lock detection on keyup/keydown — getModifierState is widely supported.
  const onPassKey = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (typeof e.getModifierState === "function") {
      setCaps(e.getModifierState("CapsLock"));
    }
  };

  // Reset caps indicator if the window loses focus (e.g. user tabs to another app).
  useEffect(() => {
    const onBlur = () => setCaps(false);
    window.addEventListener("blur", onBlur);
    return () => window.removeEventListener("blur", onBlur);
  }, []);

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden p-6">
      {/* animated background orbs */}
      <motion.div className="pointer-events-none absolute -left-40 top-1/4 h-96 w-96 rounded-full bg-accent/20 blur-3xl animate-float" />
      <motion.div className="pointer-events-none absolute -right-32 bottom-10 h-80 w-80 rounded-full bg-accent-cyan/10 blur-3xl animate-float" style={{ animationDelay: "-3s" }} />

      <motion.div className="relative w-full max-w-md"
        initial={{ opacity: 0, y: 24, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}>
        <div className="mb-3 flex justify-end"><LangToggle /></div>
        <div className="mb-8 text-center">
          <motion.div className="mx-auto mb-4 w-fit rounded-[20px] shadow-glow"
            initial={{ rotate: -8, scale: 0.8 }} animate={{ rotate: 0, scale: 1 }} transition={{ type: "spring", stiffness: 200 }}>
            <LogoMark size={68} />
          </motion.div>
          <h1 className="bg-gradient-to-r from-white to-slate-400 bg-clip-text text-2xl font-bold tracking-tight text-transparent">
            CHA-BAGAN OPS AI
          </h1>
          <p className="mt-1 text-sm text-slate-500">{tr("Agentic AI Incident Commander · Service Mesh")}</p>
          <div className="mt-4 flex justify-center gap-2 text-[11px] text-slate-400">
            {[[<Workflow size={12} />, tr("8-stage workflow")], [<BrainCircuit size={12} />, tr("LLM reasoning")], [<ShieldCheck size={12} />, tr("guardrails in code")]].map(([i, t], k) => (
              <span key={k} className="flex items-center gap-1 rounded-full border border-line bg-ink-800/60 px-2.5 py-1">{i}{t}</span>
            ))}
          </div>
        </div>

        <form onSubmit={submit} className="card space-y-4">
          <div>
            <label htmlFor="cb-login-user" className="label">{tr("Username")}</label>
            <input
              id="cb-login-user"
              name="username"
              className="input mt-1.5"
              value={u}
              onChange={(e) => setU(e.target.value)}
              autoComplete="username"
              placeholder="e.g. sre"
              autoFocus
            />
          </div>
          <div>
            <label htmlFor="cb-login-pass" className="label">{tr("Password")}</label>
            <div className="relative mt-1.5">
              <input
                id="cb-login-pass"
                name="password"
                type={show ? "text" : "password"}
                className="input pr-11"
                value={p}
                onChange={(e) => setP(e.target.value)}
                onKeyUp={onPassKey}
                onKeyDown={onPassKey}
                autoComplete="current-password"
                placeholder="••••••••"
              />
              <motion.button
                type="button"
                whileTap={{ scale: 0.9 }}
                onClick={() => setShow((v) => !v)}
                aria-label={show ? "Hide password" : "Show password"}
                tabIndex={-1}
                className="absolute inset-y-0 right-0 mr-2.5 my-auto grid h-8 w-8 place-items-center rounded-md text-slate-500 transition hover:text-slate-200"
              >
                {show ? <EyeOff size={16} /> : <Eye size={16} />}
              </motion.button>
            </div>
            {caps && (
              <motion.div
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                className="mt-1.5 flex items-center gap-1 text-[11px] text-sev2"
              >
                <Lock size={11} /> Caps Lock is on
              </motion.div>
            )}
          </div>

          <label className="flex cursor-pointer select-none items-center gap-2 text-xs text-slate-400">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              className="h-3.5 w-3.5 accent-accent"
            />
            Remember username on this device
          </label>

          <motion.button
            whileTap={{ scale: 0.98 }}
            className="btn btn-primary sheen-hover w-full"
            disabled={!canSubmit}
          >
            {busy ? tr("Signing in…") : tr("Sign in") + " →"}
          </motion.button>
        </form>

        <div className="mt-5 card">
          <div className="label mb-2.5">{tr("Demo accounts · click to fill")}</div>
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

        <p className="mt-5 text-center text-[11px] text-slate-600">
          By signing in you agree to the platform <span className="text-slate-500">acceptable-use policy</span>. Demo environment only.
        </p>
      </motion.div>
    </div>
  );
}

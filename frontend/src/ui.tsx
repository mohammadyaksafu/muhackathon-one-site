import { animate, motion, useMotionValue, useTransform } from "framer-motion";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export const pct = (x: number) => `${(x * 100).toFixed(x < 0.01 && x > 0 ? 3 : 2)}%`;

/* ---------- badges ---------- */
const SEV: Record<string, string> = {
  "SEV-1": "border-sev1/50 text-sev1 bg-sev1/10",
  "SEV-2": "border-sev2/50 text-sev2 bg-sev2/10",
  "SEV-3": "border-sev3/50 text-sev3 bg-sev3/10",
  UNATTRIBUTED: "border-line text-slate-400 bg-ink-700/60",
};
export const SevChip = ({ s }: { s: string }) => (
  <span className={`chip ${SEV[s] ?? SEV.UNATTRIBUTED}`}>
    <span className="inline-block h-1.5 w-1.5 rounded-full bg-current" />{s}
  </span>
);

const STATUS: Record<string, string> = {
  RESOLVED: "text-good", ESCALATED: "text-sev1", AWAITING_APPROVAL: "text-sev2",
  EXECUTING: "text-accent-soft", VERIFYING: "text-sev3", DETECTED: "text-slate-300",
};
export const StatusTag = ({ s }: { s: string }) => (
  <span className={`text-[11px] font-semibold tracking-wide ${STATUS[s] ?? "text-slate-400"}`}>{s.replace(/_/g, " ")}</span>
);

/* ---------- card with entrance ---------- */
export function Card({ title, icon, children, right, i = 0 }:
  { title?: string; icon?: string; children: ReactNode; right?: ReactNode; i?: number }) {
  return (
    <motion.div className="card" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay: i * 0.05, ease: [0.22, 1, 0.36, 1] }}>
      {title && (
        <div className="mb-3 flex items-center justify-between">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            {icon && <span className="text-base">{icon}</span>}{title}
          </h3>
          {right}
        </div>
      )}
      {children}
    </motion.div>
  );
}

/* ---------- animated number ---------- */
export function CountUp({ value, decimals = 0, suffix = "", className = "" }:
  { value: number; decimals?: number; suffix?: string; className?: string }) {
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => v.toFixed(decimals) + suffix);
  useEffect(() => {
    const c = animate(mv, value, { duration: 0.9, ease: [0.22, 1, 0.36, 1] });
    return c.stop;
  }, [value]);
  return <motion.span className={className}>{text}</motion.span>;
}

export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: "bad" | "good" | "neutral" }) {
  const c = tone === "bad" ? "text-sev1" : tone === "good" ? "text-good" : "text-slate-100";
  return (
    <div>
      <div className="label">{label}</div>
      <div className={`mt-0.5 text-2xl font-bold tracking-tight ${c}`}>{value}</div>
    </div>
  );
}

/* ---------- burn-rate meter ---------- */
export function BurnMeter({ burn, threshold }: { burn: number; threshold: number }) {
  const ratio = Math.min(burn / (threshold * 1.2), 1);
  const over = burn >= threshold;
  return (
    <div className="w-full">
      <div className="mb-1 flex items-baseline justify-between">
        <span className="label">burn rate</span>
        <span className={`font-mono text-sm font-bold ${over ? "text-sev1" : "text-good"}`}>
          <CountUp value={burn} decimals={burn < 10 ? 1 : 0} suffix="×" />
        </span>
      </div>
      <div className="relative h-2 overflow-hidden rounded-full bg-ink-950">
        <motion.div className={`h-full rounded-full ${over ? "bg-sev1" : "bg-good"}`}
          initial={{ width: 0 }} animate={{ width: `${ratio * 100}%` }}
          transition={{ duration: 1, ease: [0.22, 1, 0.36, 1] }} />
        <div className="absolute top-0 h-full w-px bg-slate-500" style={{ left: `${(1 / 1.2) * 100}%` }} title={`page @ ${threshold}×`} />
      </div>
    </div>
  );
}

/* ---------- lifecycle pipeline ---------- */
const STAGES = ["DETECTED", "ATTRIBUTING", "PLANNING", "AWAITING_APPROVAL", "EXECUTING", "VERIFYING", "RESOLVED"];
const SHORT: Record<string, string> = {
  DETECTED: "Observe", ATTRIBUTING: "Attribute", ATTRIBUTED: "Attribute", NEEDS_REVIEW: "Review",
  PLANNING: "Decide", AWAITING_APPROVAL: "Approve", EXECUTING: "Remediate", VERIFYING: "Verify",
  RESOLVED: "Resolved", ESCALATED: "Escalated",
};
export function Pipeline({ status }: { status: string }) {
  const idx = Math.max(0, STAGES.indexOf(status === "ATTRIBUTED" ? "ATTRIBUTING" :
    status === "NEEDS_REVIEW" ? "ATTRIBUTING" : status === "ESCALATED" ? "PLANNING" : status));
  const stages = ["Observe", "Attribute", "Decide", "Remediate", "Verify"];
  const active = status === "RESOLVED" ? 5 : status === "ESCALATED" ? 2
    : Math.min(4, Math.round((idx / (STAGES.length - 1)) * 4));
  return (
    <div className="flex items-center gap-1">
      {stages.map((s, k) => {
        const done = k < active, now = k === active;
        return (
          <div key={s} className="flex flex-1 items-center gap-1">
            <div className="flex flex-col items-center gap-1">
              <motion.div
                className={`h-2.5 w-2.5 rounded-full ${done ? "bg-accent" : now ? "bg-accent-soft" : "bg-ink-600"}`}
                animate={now ? { scale: [1, 1.35, 1] } : {}} transition={{ repeat: Infinity, duration: 1.8 }} />
              <span className={`text-[9px] ${done || now ? "text-slate-300" : "text-slate-600"}`}>{s}</span>
            </div>
            {k < stages.length - 1 && <div className={`h-px flex-1 ${k < active ? "bg-accent/60" : "bg-ink-600"}`} />}
          </div>
        );
      })}
    </div>
  );
}

/* ---------- toasts ---------- */
type Toast = { id: number; kind: "ok" | "err" | "info"; msg: string };
const ToastCtx = createContext<(kind: Toast["kind"], msg: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastHost({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = (kind: Toast["kind"], msg: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, kind, msg }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200);
  };
  const color = { ok: "border-good/50 text-good", err: "border-sev1/50 text-sev1", info: "border-accent-soft/50 text-accent-soft" };
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-80 flex-col gap-2">
        {toasts.map((t) => (
          <motion.div key={t.id} initial={{ opacity: 0, x: 40, scale: 0.95 }} animate={{ opacity: 1, x: 0, scale: 1 }}
            exit={{ opacity: 0, x: 40 }}
            className={`pointer-events-auto rounded-xl border bg-ink-800/95 px-4 py-3 text-sm shadow-card backdrop-blur ${color[t.kind]}`}>
            {t.msg}
          </motion.div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

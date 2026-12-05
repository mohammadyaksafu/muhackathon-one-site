import { animate, motion, useMotionValue, useTransform } from "framer-motion";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useT } from "./i18n";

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
export const StatusTag = ({ s }: { s: string }) => {
  const t = useT();
  const tr = t(s);
  return <span className={`text-[11px] font-semibold tracking-wide ${STATUS[s] ?? "text-slate-400"}`}>{tr === s ? s.replace(/_/g, " ") : tr}</span>;
};

/* ---------- card with entrance ---------- */
export function Card({ title, icon, children, right, i = 0, className = "", hover = true, subtitle }:
  { title?: string; icon?: ReactNode; children: ReactNode; right?: ReactNode; i?: number;
    className?: string; hover?: boolean; subtitle?: string }) {
  const t = useT();
  return (
    <motion.div className={`card ${hover ? "card-hover" : ""} ${className}`} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, delay: i * 0.05, ease: [0.22, 1, 0.36, 1] }}>
      {title && (
        <div className="mb-4 flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            {icon && <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent/10 text-accent-soft ring-1 ring-accent/20">{icon}</span>}
            <div>
              <h3 className="text-sm font-semibold text-slate-100">{t(title)}</h3>
              {subtitle && <p className="text-[11px] text-slate-500">{t(subtitle)}</p>}
            </div>
          </div>
          {right}
        </div>
      )}
      {children}
    </motion.div>
  );
}

/* ---------- page header ---------- */
export function PageHeader({ icon, title, subtitle, right }: { icon: ReactNode; title: string; subtitle?: string; right?: ReactNode }) {
  const t = useT();
  return (
    <motion.div className="mb-6 flex flex-wrap items-end justify-between gap-4" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}>
      <div className="flex items-center gap-3.5">
        <div className="grid h-11 w-11 place-items-center rounded-2xl bg-accent-grad text-white shadow-glow">{icon}</div>
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">{t(title)}</h1>
          {subtitle && <p className="text-sm text-slate-500">{t(subtitle)}</p>}
        </div>
      </div>
      {right}
    </motion.div>
  );
}

/* ---------- KPI tile ---------- */
const TONE: Record<string, string> = {
  violet: "bg-accent/10 text-accent-soft ring-accent/25", red: "bg-sev1/10 text-sev1 ring-sev1/25",
  amber: "bg-sev2/10 text-sev2 ring-sev2/25", green: "bg-good/10 text-good ring-good/25", blue: "bg-sev3/10 text-sev3 ring-sev3/25",
};
export function Kpi({ label, value, icon, tone = "violet", hint, i = 0, onClick }:
  { label: string; value: number; icon: ReactNode; tone?: keyof typeof TONE | string; hint?: string; i?: number; onClick?: () => void }) {
  const t = useT();
  return (
    <motion.button type="button" onClick={onClick} disabled={!onClick}
      className="card card-hover group overflow-hidden text-left disabled:cursor-default"
      initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} whileHover={onClick ? { y: -3 } : {}}
      transition={{ duration: 0.45, delay: i * 0.06, ease: [0.22, 1, 0.36, 1] }}>
      <div className="flex items-start justify-between">
        <div>
          <div className="label">{t(label)}</div>
          <div className="mt-2 text-3xl font-extrabold tracking-tight text-white"><CountUp value={value} /></div>
          {hint && <div className="mt-1 text-xs text-slate-500">{t(hint)}</div>}
        </div>
        <div className={`kpi-icon ${TONE[tone] ?? TONE.violet}`}>{icon}</div>
      </div>
      <div className="pointer-events-none absolute -bottom-10 -right-10 h-28 w-28 rounded-full bg-accent/10 blur-2xl transition-opacity group-hover:opacity-100 opacity-40" />
    </motion.button>
  );
}

/* ---------- 8-stage workflow rail (Part II) ---------- */
export const WORKFLOW = ["Collect", "Observe", "Correlate", "Attribute", "Decide", "Remediate", "Verify", "Learn"] as const;
export function WorkflowRail({ active, done, failedAt, compact = false }:
  { active: number; done: number; failedAt?: number | null; compact?: boolean }) {
  const t = useT();
  return (
    <div className="relative">
      <div className="absolute left-0 right-0 top-[18px] h-[3px] rounded-full bg-ink-700" />
      <motion.div className="absolute left-0 top-[18px] h-[3px] rounded-full bg-gradient-to-r from-accent via-accent-soft to-accent-cyan"
        initial={{ width: 0 }} animate={{ width: `${(Math.min(done, WORKFLOW.length - 1) / (WORKFLOW.length - 1)) * 100}%` }}
        transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }} />
      <div className="relative flex justify-between">
        {WORKFLOW.map((s, k) => {
          const isDone = k < done, isNow = k === active, failed = failedAt === k;
          return (
            <div key={s} className="flex w-16 flex-col items-center gap-1.5">
              <motion.div
                className={`grid h-9 w-9 place-items-center rounded-full border-2 text-[11px] font-bold transition-colors
                  ${failed ? "border-sev1 bg-sev1/20 text-sev1" : isDone ? "border-accent bg-accent text-white" : isNow ? "border-accent-soft bg-ink-800 text-accent-soft" : "border-ink-600 bg-ink-850 text-slate-600"}`}
                animate={isNow && !failed ? { scale: [1, 1.12, 1], boxShadow: ["0 0 0 0 rgba(34,165,101,.6)", "0 0 0 10px rgba(34,166,101,0)", "0 0 0 0 rgba(34,166,101,0)"] } : { scale: 1 }}
                transition={{ repeat: isNow ? Infinity : 0, duration: 1.6 }}>
                {failed ? "!" : isDone ? "✓" : k + 1}
              </motion.div>
              {!compact && <span className={`text-[10.5px] font-medium ${isDone || isNow ? "text-slate-200" : "text-slate-600"}`}>{t(s)}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export const Spinner = ({ className = "h-4 w-4" }: { className?: string }) => (
  <span className={`inline-block animate-spin rounded-full border-2 border-current border-t-transparent ${className}`} />
);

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
  const t = useT();
  const c = tone === "bad" ? "text-sev1" : tone === "good" ? "text-good" : "text-slate-100";
  return (
    <div>
      <div className="label">{t(label)}</div>
      <div className={`mt-0.5 text-2xl font-bold tracking-tight ${c}`}>{value}</div>
    </div>
  );
}

/* ---------- burn-rate meter ---------- */
export function BurnMeter({ burn, threshold }: { burn: number; threshold: number }) {
  const t = useT();
  const ratio = Math.min(burn / (threshold * 1.2), 1);
  const over = burn >= threshold;
  return (
    <div className="w-full">
      <div className="mb-1 flex items-baseline justify-between">
        <span className="label">{t("burn rate")}</span>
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
  const t = useT();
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
              <span className={`text-[9px] ${done || now ? "text-slate-300" : "text-slate-600"}`}>{t(s)}</span>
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

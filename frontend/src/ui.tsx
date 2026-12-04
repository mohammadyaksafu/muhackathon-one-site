import type { ReactNode } from "react";

export const pct = (x: number) => `${(x * 100).toFixed(x < 0.01 ? 3 : 2)}%`;

const SEV: Record<string, string> = {
  "SEV-1": "border-sev1/50 text-sev1 bg-sev1/10",
  "SEV-2": "border-sev2/50 text-sev2 bg-sev2/10",
  "SEV-3": "border-sev3/50 text-sev3 bg-sev3/10",
  UNATTRIBUTED: "border-line text-slate-400 bg-ink-700",
};
export function SevChip({ s }: { s: string }) {
  return <span className={`chip ${SEV[s] ?? SEV.UNATTRIBUTED}`}>{s}</span>;
}

const STATUS_COLOR: Record<string, string> = {
  RESOLVED: "text-good", ESCALATED: "text-sev1", AWAITING_APPROVAL: "text-sev2",
  EXECUTING: "text-accent-soft", VERIFYING: "text-sev3",
};
export function StatusTag({ s }: { s: string }) {
  return <span className={`text-[11px] font-semibold ${STATUS_COLOR[s] ?? "text-slate-400"}`}>{s.replace(/_/g, " ")}</span>;
}

export function Card({ title, icon, children, right }: { title?: string; icon?: string; children: ReactNode; right?: ReactNode }) {
  return (
    <div className="card">
      {title && (
        <div className="mb-3 flex items-center justify-between">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            {icon && <span>{icon}</span>}{title}
          </h3>
          {right}
        </div>
      )}
      {children}
    </div>
  );
}

export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: "bad" | "good" | "neutral" }) {
  const c = tone === "bad" ? "text-sev1" : tone === "good" ? "text-good" : "text-slate-100";
  return (
    <div>
      <div className="label">{label}</div>
      <div className={`text-2xl font-bold ${c}`}>{value}</div>
    </div>
  );
}

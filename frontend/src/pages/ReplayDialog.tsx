import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import type { ScenarioMeta } from "../api";

export default function ReplayDialog({ catalog, onClose, onRun }:
  { catalog: ScenarioMeta[]; onClose: () => void; onRun: (s: ScenarioMeta) => void }) {
  const [band, setBand] = useState<"baseline" | "advanced">("baseline");
  const [q, setQ] = useState("");
  const items = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return catalog
      .filter((c) => c.band === band)
      .filter((c) => !needle || `${c.id} ${c.title} ${c.blurb}`.toLowerCase().includes(needle));
  }, [catalog, band, q]);

  return (
    <motion.div className="fixed inset-0 z-40 flex items-center justify-center bg-ink-950/70 p-6 backdrop-blur-sm"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
      <motion.div className="card max-h-[80vh] w-full max-w-2xl overflow-hidden !p-0"
        initial={{ opacity: 0, y: 24, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 12, scale: 0.97 }} transition={{ type: "spring", stiffness: 320, damping: 30 }}
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-line/70 p-4">
          <h3 className="text-sm font-semibold text-slate-100">Replay a scenario</h3>
          <span className="text-xs text-slate-500">real telemetry fixtures — the full chain runs live</span>
          <button className="btn ml-auto px-2.5 py-1" onClick={onClose}>✕</button>
        </div>

        <div className="flex items-center gap-3 border-b border-line/70 px-4 py-2.5">
          {(["baseline", "advanced"] as const).map((b) => (
            <button key={b} onClick={() => setBand(b)}
              className={`chip ${band === b ? "border-accent/50 bg-accent/10 text-accent-soft" : "border-line text-slate-500"}`}>
              {b === "baseline" ? "A–H · core (R1–R6)" : "I–Q · advanced (R8–R14)"}
            </button>
          ))}
          <input className="input ml-auto w-44 py-1.5 text-xs" placeholder="search…"
            value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
        </div>

        <div className="max-h-[55vh] overflow-auto p-3">
          <AnimatePresence initial={false}>
            {items.map((s) => (
              <motion.button key={s.id} layout
                initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                onClick={() => onRun(s)}
                className="mb-2 block w-full rounded-xl border border-line bg-ink-800/50 p-3.5 text-left transition hover:border-accent-soft/60 hover:bg-accent/5">
                <div className="flex items-baseline gap-2.5">
                  <b className="font-mono text-accent-soft">{s.id}</b>
                  <span className="text-sm font-medium text-slate-100">{s.title}</span>
                  <span className="ml-auto text-[10px] text-slate-600">{s.requirements.join(" · ")}</span>
                </div>
                <div className="mt-1 text-xs leading-relaxed text-slate-400">{s.blurb}</div>
                <div className="mt-1.5 text-[11px] text-slate-500">▸ watch for: {s.watch}</div>
              </motion.button>
            ))}
          </AnimatePresence>
          {items.length === 0 && <div className="p-6 text-center text-sm text-slate-600">Nothing matches that search.</div>}
        </div>

        <div className="border-t border-line/70 px-4 py-2.5 text-[11px] text-slate-500">
          Replaying ingests the fixture telemetry and runs Observe → Attribute → Decide live; the incident lands on the board.
        </div>
      </motion.div>
    </motion.div>
  );
}

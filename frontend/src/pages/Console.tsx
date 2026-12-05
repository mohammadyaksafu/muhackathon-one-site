import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity, Bot, ChevronsLeft, ChevronsRight, FlaskConical, LayoutDashboard, LogOut, MessageSquareText,
  BookOpen, FileSearch, FlaskRound, PlayCircle, Radio, ServerCog, ShieldAlert, Siren, Sparkles,
} from "lucide-react";
import { useAuth } from "../auth";
import { AppProvider, useApp, type View } from "../store";
import { LogoFull, LogoMark } from "../components/Logo";
import ChatPanel from "../components/ChatPanel";
import { useToast } from "../ui";
import { LangToggle, useT } from "../i18n";
import Dashboard from "./Dashboard";
import Incidents from "./Incidents";
import Simulator from "./Simulator";
import Agent from "./Agent";
import Lab from "./Lab";
import Collect from "./Collect";
import Analysis from "./Analysis";
import LogAnalyzer from "./LogAnalyzer";
import Platform from "./Platform";

const NAV: { id: View; label: string; icon: JSX.Element; group: string; desc: string }[] = [
  { id: "dashboard", label: "Dashboard", icon: <LayoutDashboard size={18} />, group: "Operate", desc: "Fleet health at a glance" },
  { id: "incidents", label: "Incidents", icon: <Siren size={18} />, group: "Operate", desc: "Observe → Attribute → Decide → Remediate → Verify" },
  { id: "simulator", label: "Demo Simulator", icon: <PlayCircle size={18} />, group: "Operate", desc: "Watch the whole workflow play out" },
  { id: "logs", label: "Log Analyzer", icon: <FileSearch size={18} />, group: "Operate", desc: "Upload real logs · find the problem · check the goal" },
  { id: "agent", label: "Bounded Agent", icon: <Bot size={18} />, group: "AI", desc: "R15/R16 · tools under guardrails" },
  { id: "lab", label: "Live Lab", icon: <FlaskRound size={18} />, group: "AI", desc: "Break a real mesh from Git · the agent fixes it" },
  { id: "analysis", label: "Analysis", icon: <FlaskConical size={18} />, group: "AI", desc: "R8–R14 · advanced scenarios I–Q" },
  { id: "collect", label: "Collect", icon: <Radio size={18} />, group: "Platform", desc: "R7 · OpenTelemetry Collector" },
  { id: "platform", label: "Platform", icon: <ServerCog size={18} />, group: "Platform", desc: "R17 worker & outbox · live adapters · R13 own traces · Git mirror" },
];

export default function Console() {
  return <AppProvider><ShellInner /></AppProvider>;
}

function ShellInner() {
  const { user, logout } = useAuth();
  const toast = useToast();
  const t = useT();
  const { view, setView, incidents, openChat, chat } = useApp();
  const [collapsed, setCollapsed] = useState(false);
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(t); }, []);

  const sev1 = incidents.filter((i) => i.severity === "SEV-1" && i.status !== "RESOLVED").length;
  const open = incidents.filter((i) => i.status !== "RESOLVED").length;
  const awaiting = incidents.filter((i) => i.status === "AWAITING_APPROVAL").length;
  const cur = NAV.find((n) => n.id === view)!;
  const groups = Array.from(new Set(NAV.map((n) => n.group)));

  return (
    <div className="flex h-screen overflow-hidden">
      {/* ---------- sidebar ---------- */}
      <motion.aside animate={{ width: collapsed ? 76 : 252 }} transition={{ type: "spring", stiffness: 260, damping: 30 }}
        className="relative z-30 flex shrink-0 flex-col border-r border-line/70 bg-ink-900/80 backdrop-blur-xl">
        <div className="flex h-16 items-center px-4">{collapsed ? <LogoMark size={36} /> : <LogoFull />}</div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-3">
          {groups.map((g) => (
            <div key={g}>
              {!collapsed && <div className="label mb-1.5 px-3">{t(g)}</div>}
              <div className="space-y-0.5">
                {NAV.filter((n) => n.group === g).map((n) => {
                  const on = view === n.id;
                  const badge = n.id === "incidents" ? open : 0;
                  return (
                    <button key={n.id} onClick={() => setView(n.id)} className={`side-item ${collapsed ? "justify-center px-0" : ""}`} title={t(n.label)}>
                      {on && <motion.span layoutId="side-pill" className="absolute inset-0 rounded-xl bg-gradient-to-r from-accent/20 to-accent/5 ring-1 ring-accent/30"
                        transition={{ type: "spring", stiffness: 420, damping: 34 }} />}
                      {on && <motion.span layoutId="side-bar" className="absolute -left-3 top-2 bottom-2 w-1 rounded-r-full bg-accent-soft" />}
                      <span className={`relative ${on ? "text-accent-soft" : ""}`}>{n.icon}</span>
                      {!collapsed && <span className={`relative flex-1 text-left ${on ? "text-white" : ""}`}>{t(n.label)}</span>}
                      {!collapsed && badge > 0 && <span className="relative rounded-full bg-sev1/15 px-2 py-0.5 text-[10px] font-bold text-sev1">{badge}</span>}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {!collapsed && (
          <div className="mx-3 mb-3 overflow-hidden rounded-2xl border border-accent/25 bg-gradient-to-br from-accent/15 via-ink-850 to-ink-850 p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-white"><Sparkles size={15} className="text-accent-soft" /> {t("Ask CHA-BAGAN")}</div>
            <p className="mt-1 text-[11.5px] leading-snug text-slate-400">{t("Ask the AI why an incident happened, what was ruled out, and what's safe to do.")}</p>
            <button className="btn btn-primary sheen-hover mt-3 w-full py-1.5 text-xs" onClick={() => openChat(null)}>
              <MessageSquareText size={14} /> {t("Open assistant")}
            </button>
          </div>
        )}

        <div className="border-t border-line/70 p-3">
          <div className={`flex items-center gap-2.5 ${collapsed ? "justify-center" : ""}`}>
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-accent to-accent-cyan text-sm font-bold uppercase text-white">
              {user?.username?.[0]}
            </div>
            {!collapsed && (
              <div className="min-w-0 flex-1 leading-tight">
                <div className="truncate text-sm font-semibold text-slate-100">{user?.name}</div>
                <div className="text-[11px] capitalize text-slate-500">{user?.role}</div>
              </div>
            )}
            {!collapsed && (
              <a className="rounded-lg p-2 text-slate-500 hover:bg-white/5 hover:text-white" title={t("API docs (Swagger): try every endpoint")}
                href="/api/docs" target="_blank" rel="noreferrer"><BookOpen size={16} /></a>
            )}
            {!collapsed && (
              <button className="rounded-lg p-2 text-slate-500 hover:bg-white/5 hover:text-sev1" title={t("Sign out")}
                onClick={() => { logout(); toast("info", t("Signed out")); }}><LogOut size={16} /></button>
            )}
          </div>
        </div>

        <button onClick={() => setCollapsed((c) => !c)}
          className="absolute -right-3 top-20 grid h-6 w-6 place-items-center rounded-full border border-line bg-ink-800 text-slate-400 hover:text-white">
          {collapsed ? <ChevronsRight size={13} /> : <ChevronsLeft size={13} />}
        </button>
      </motion.aside>

      {/* ---------- main ---------- */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="z-20 flex h-16 shrink-0 items-center gap-4 border-b border-line/70 bg-ink-900/60 px-6 backdrop-blur-xl">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[11px] text-slate-500"><span>{t("Console")}</span><span>/</span><span className="text-slate-300">{t(cur.label)}</span></div>
            <div className="truncate text-xs text-slate-500">{t(cur.desc)}</div>
          </div>
          <div className="ml-auto flex items-center gap-2.5">
            <StatusPill icon={<ShieldAlert size={13} />} label="SEV-1" value={sev1} tone={sev1 ? "bad" : "ok"} />
            <StatusPill icon={<Activity size={13} />} label={t("open")} value={open} tone={open ? "warn" : "ok"} />
            <StatusPill icon={<Siren size={13} />} label={t("awaiting approval")} value={awaiting} tone={awaiting ? "warn" : "ok"} />
            <div className="hidden items-center gap-2 rounded-lg border border-line bg-ink-850/70 px-3 py-1.5 text-xs text-slate-400 lg:flex">
              <span className="h-1.5 w-1.5 rounded-full bg-good animate-pulse2" /> {t("live")} ·
              <span className="font-mono text-slate-300">{now.toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka" })} BST</span>
            </div>
            <LangToggle />
            <button className="btn btn-primary sheen-hover py-1.5" onClick={() => openChat(null)}><Sparkles size={14} /> {t("Ask AI")}</button>
          </div>
        </header>

        <main className="relative min-h-0 flex-1 overflow-auto">
          <div className="pointer-events-none absolute inset-0 grid-bg opacity-60 [mask-image:linear-gradient(to_bottom,black,transparent_60%)]" />
          <AnimatePresence mode="wait">
            <motion.div key={view} className="relative h-full"
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}>
              {view === "dashboard" && <Dashboard />}
              {view === "incidents" && <Incidents />}
              {view === "simulator" && <Simulator />}
              {view === "platform" && <Platform />}
              {view === "agent" && <Agent />}
              {view === "lab" && <Lab />}
              {view === "collect" && <Collect />}
              {view === "analysis" && <Analysis />}
              {view === "logs" && <LogAnalyzer />}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>

      <AnimatePresence>{chat.open && <ChatPanel key="chat" />}</AnimatePresence>
      {!chat.open && (
        <motion.button initial={{ scale: 0 }} animate={{ scale: 1 }} whileHover={{ scale: 1.06 }} whileTap={{ scale: 0.95 }}
          onClick={() => openChat(null)} title={t("Ask CHA-BAGAN")}
          className="fixed bottom-6 right-6 z-40 grid h-14 w-14 place-items-center rounded-2xl bg-accent-grad text-white shadow-glow">
          <MessageSquareText size={22} />
          <span className="absolute -right-1 -top-1 h-3.5 w-3.5 rounded-full border-2 border-ink-950 bg-good animate-ring" />
        </motion.button>
      )}
    </div>
  );
}

function StatusPill({ icon, label, value, tone }: { icon: JSX.Element; label: string; value: number; tone: "bad" | "warn" | "ok" }) {
  const c = tone === "bad" ? "border-sev1/40 bg-sev1/10 text-sev1" : tone === "warn" ? "border-sev2/40 bg-sev2/10 text-sev2" : "border-line bg-ink-850/70 text-slate-400";
  return (
    <div className={`hidden items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs md:flex ${c}`}>
      {icon}<b className="font-bold">{value}</b><span className="opacity-80">{label}</span>
    </div>
  );
}

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import type { Incident } from "./types";

export type View = "dashboard" | "incidents" | "simulator" | "logs" | "agent" | "lab" | "collect" | "analysis" | "platform";
export const LOG_CTX = "__log__";
export const ADV_CTX = "__adv__:"; // + scenario id, e.g. "__adv__:I"
export interface ScenarioInfo { id: string; title: string; part: "I" | "II" }

interface AppCtx {
  view: View; setView: (v: View) => void;
  selected: string | null; openIncident: (id: string | null) => void;
  incidents: Incident[]; refresh: () => Promise<void>;
  catalog: ScenarioInfo[]; titleOf: (id: string) => string;
  chat: { open: boolean; incidentId: string | null; seed?: string };
  openChat: (incidentId?: string | null, seed?: string) => void; closeChat: () => void;
  logReport: any | null; setLogReport: (r: any | null) => void;
}

const Ctx = createContext<AppCtx>(null as unknown as AppCtx);
export const useApp = () => useContext(Ctx);

const VIEWS: View[] = ["dashboard", "incidents", "simulator", "logs", "agent", "collect", "analysis", "platform"];

// Deep links for reviewers: #analysis, #platform, #incidents/INC-A ... (used by /mywork/).
function readHash(): { view: View; id: string | null } {
  const [v, id] = window.location.hash.replace(/^#\/?/, "").split("/");
  return (VIEWS as string[]).includes(v) ? { view: v as View, id: id ? decodeURIComponent(id) : null } : { view: "dashboard", id: null };
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [view, setViewState] = useState<View>(() => readHash().view);
  const [selected, setSelected] = useState<string | null>(() => readHash().id);
  const setView = useCallback((v: View) => {
    setViewState(v);
    if (window.location.hash !== `#${v}`) window.history.replaceState(null, "", `#${v}`);
  }, []);
  useEffect(() => {
    const onHash = () => { const h = readHash(); setViewState(h.view); if (h.id) setSelected(h.id); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [catalog, setCatalog] = useState<ScenarioInfo[]>([]);
  const [chat, setChat] = useState<AppCtx["chat"]>({ open: false, incidentId: null });
  const [logReport, setLogReport] = useState<any | null>(null);

  const refresh = useCallback(async () => {
    try { setIncidents(await api.listIncidents()); } catch { /* surfaced by pages */ }
  }, []);
  useEffect(() => {
    refresh();
    api.catalog().then(setCatalog).catch(() => {});
    const t = setInterval(refresh, 8000);
    return () => clearInterval(t);
  }, [refresh]);

  const titleOf = (id: string) => catalog.find((c) => c.id === id)?.title ?? "";
  const openIncident = (id: string | null) => { setSelected(id); if (id) setView("incidents"); };
  const openChat = (incidentId: string | null = null, seed?: string) => setChat({ open: true, incidentId, seed });
  const closeChat = () => setChat((c) => ({ ...c, open: false }));

  return (
    <Ctx.Provider value={{ view, setView, selected, openIncident, incidents, refresh, catalog, titleOf, chat, openChat, closeChat, logReport, setLogReport }}>
      {children}
    </Ctx.Provider>
  );
}

import type { Incident, User } from "./types";

// In dev we go through Vite's /api proxy; override with VITE_API_BASE if needed.
const BASE = (import.meta as any).env?.VITE_API_BASE ?? "/api";
const TOKEN_KEY = "cha_token";

export function getToken(): string | null { return localStorage.getItem(TOKEN_KEY); }
export function setToken(t: string | null) {
  if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY);
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const tok = getToken();
  if (tok) headers["Authorization"] = `Bearer ${tok}`;
  const res = await fetch(`${BASE}${path}`, {
    method, headers, body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    const msg = data?.detail || data?.message || res.statusText;
    throw Object.assign(new Error(typeof msg === "string" ? msg : JSON.stringify(msg)),
      { status: res.status, body: data });
  }
  return data as T;
}

export interface ScenarioMeta {
  id: string; band: "baseline" | "advanced";
  title: string; blurb: string; watch: string; requirements: string[];
}

export const api = {
  login: (username: string, password: string) =>
    req<{ token: string; user: User }>("POST", "/auth/login", { username, password }),
  me: () => req<User>("GET", "/auth/me"),
  scenarios: () => req<string[]>("GET", "/scenarios"),
  scenarioCatalog: () => req<ScenarioMeta[]>("GET", "/scenario-catalog"),
  listIncidents: () => req<Incident[]>("GET", "/incidents"),
  getIncident: (id: string) => req<Incident>("GET", `/incidents/${id}`),
  ingest: (s: string) => req<Incident>("POST", `/ingest/${s}`),
  approve: (id: string) => req<Incident>("POST", `/incidents/${id}/approvals`, { decision: "approve" }),
  reject: (id: string, reason: string) =>
    req<Incident>("POST", `/incidents/${id}/approvals`, { decision: "reject", reason }),
  execute: (id: string) =>
    // deterministic key: a repeated Execute click is an idempotent REPLAY (R5)
    req<Incident>("POST", `/incidents/${id}/actions`, { idempotency_key: `exec-${id}` }),
  verify: (id: string) => req<Incident>("POST", `/incidents/${id}/verification`),
  close: (id: string) => req<Incident>("POST", `/incidents/${id}/closure`, {}),
  reset: () => req<{ status: string }>("POST", "/reset"),
  resetDemo: () => req<{ status: string; seeded: boolean; incidents: string[] }>("POST", "/reset-demo"),
  // R15/R16 agent
  agentScenarios: () => req<string[]>("GET", "/agent/scenarios"),
  agentConfig: () => req<any>("GET", "/agent/config"),
  agentRun: (s: string) => req<any>("POST", `/agent/run/${s}`),
  agentKill: (on: boolean) => req<{ kill_switch: boolean }>("POST", "/agent/kill", { on }),
  // R7 collect
  collectStatus: () => req<any>("GET", "/collect/status"),
  collectReplay: (s: string) => req<any>("POST", `/collect/replay/${s}`),
  // R8-R14 analysis
  analysisScenarios: () => req<string[]>("GET", "/analysis/scenarios"),
  observe: (s: string) => req<any>("GET", `/observe/${s}`),
  correlate: (s: string) => req<any>("GET", `/correlate/${s}`),
  attributeAdvanced: (s: string) => req<any>("GET", `/attribute-advanced/${s}`),
  remediateSaga: (s: string) => req<any>("GET", `/remediate-saga/${s}`),
  verifyCauseSymptom: (s: string) => req<any>("GET", `/verify-cause-symptom/${s}`),
  metaHealth: () => req<any>("GET", "/meta/health"),
  calibration: () => req<any>("GET", "/learn/calibration"),
};

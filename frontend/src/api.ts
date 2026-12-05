import type { Incident, User } from "./types";

// In dev we go through Vite's /api proxy; override with VITE_API_BASE if needed.
const BASE = (import.meta as any).env?.VITE_API_BASE ?? "/api";
const TOKEN_KEY = "cha_token";

export function getToken(): string | null { return localStorage.getItem(TOKEN_KEY); }
export function setToken(t: string | null) {
  if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY);
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  // a recording goes up as form data; the browser sets its content type (with the boundary) itself
  const form = typeof FormData !== "undefined" && body instanceof FormData;
  const headers: Record<string, string> = form ? {} : { "Content-Type": "application/json" };
  const tok = getToken();
  if (tok) headers["Authorization"] = `Bearer ${tok}`;
  const res = await fetch(`${BASE}${path}`, {
    method, headers, body: body ? (form ? body : JSON.stringify(body)) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) throw httpError(res, data);
  return data as T;
}

function httpError(res: Response, data: any): Error {
  const msg = data?.detail || data?.message || res.statusText;
  return Object.assign(new Error(typeof msg === "string" ? msg : JSON.stringify(msg)),
    { status: res.status, body: data });
}

// A spoken reply comes back as bytes (WAV), so it cannot go through the JSON helper.
async function reqBytes(method: string, path: string, body: unknown): Promise<Blob> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const tok = getToken();
  if (tok) headers["Authorization"] = `Bearer ${tok}`;
  const res = await fetch(`${BASE}${path}`, { method, headers, body: JSON.stringify(body) });
  if (!res.ok) throw httpError(res, await res.json().catch(() => ({})));
  return res.blob();
}

/** What the chat can hear and read aloud: GET /chat/voice. `stt` / `tts` name the engine for a language, null when the browser's own speech should be used. */
export type VoiceStatus = {
  engines: { name: string; languages: string[] }[];
  languages: Record<string, { label: string; tag: string; tts: string | null; stt: string | null }>;
  max_seconds: number;
  formats: string[];
};

export const api = {
  login: (username: string, password: string) =>
    req<{ token: string; user: User }>("POST", "/auth/login", { username, password }),
  me: () => req<User>("GET", "/auth/me"),
  scenarios: () => req<string[]>("GET", "/scenarios"),
  listIncidents: () => req<Incident[]>("GET", "/incidents"),
  getIncident: (id: string) => req<Incident>("GET", `/incidents/${id}`),
  ingest: (s: string, newRun = false) => req<Incident>("POST", `/ingest/${s}${newRun ? "?new_run=true" : ""}`),
  approve: (id: string) => req<Incident>("POST", `/incidents/${id}/approvals`, { decision: "approve" }),
  reject: (id: string, reason: string) =>
    req<Incident>("POST", `/incidents/${id}/approvals`, { decision: "reject", reason }),
  // R17: the API writes an outbox row; the worker applies it. Wait for the worker
  // (up to waitMs) so callers usually get the applied incident; else the queued one.
  // the key is stable per attempt (a double click is applied once) and new after a re-plan or reopen
  execute: async (id: string, waitMs = 20000, attempt = "0") => {
    let inc = await req<Incident>("POST", `/incidents/${id}/actions`, { idempotency_key: `exec-${id}-${attempt}` });
    const end = Date.now() + waitMs;
    while (["pending", "running"].includes(inc.outbox?.status ?? "") && Date.now() < end) {
      await new Promise((r) => setTimeout(r, 700));
      inc = await req<Incident>("GET", `/incidents/${id}`);
    }
    return inc;
  },
  editPlan: (id: string, action: string, note: string) =>
    req<Incident>("POST", `/incidents/${id}/plan`, { action, note }),
  compensate: (id: string) => req<Incident>("POST", `/incidents/${id}/compensation`),
  // R15 human checkpoints + R6 failure drill
  takeOver: (id: string, reason: string) => req<Incident>("POST", `/incidents/${id}/takeover`, { reason }),
  resume: (id: string, note = "") => req<Incident>("POST", `/incidents/${id}/resume`, { note }),
  reopen: (id: string, reason: string) => req<Incident>("POST", `/incidents/${id}/reopen`, { reason }),
  injectFault: (id: string, fault: string | null) => req<Incident>("POST", `/incidents/${id}/fault`, { fault }),
  // R1 live objective, R15 approval timeout, 14C query paths + fail-closed drill
  slo: () => req<any>("GET", "/slo"),
  setObjective: (objective: number) => req<any>("PUT", "/slo/objective", { objective }),
  clearObjective: () => req<any>("DELETE", "/slo/objective"),
  setApprovalTimeout: (minutes: number) => req<any>("PUT", "/agent/approval-timeout", { minutes }),
  queryPaths: () => req<any>("GET", "/telemetry/paths"),
  pathDrill: (down: boolean) => req<any>("PUT", "/telemetry/paths/primary", { down }),
  auditDrill: (down: boolean) => req<any>("PUT", "/admin/audit-drill", { down }),
  verify: (id: string) => req<Incident>("POST", `/incidents/${id}/verification`),
  close: (id: string) => req<Incident>("POST", `/incidents/${id}/closure`, {}),
  reset: () => req<{ status: string }>("POST", "/reset"),
  resetDemo: () => req<{ status: string; seeded: boolean; incidents: string[] }>("POST", "/reset-demo"),
  catalog: () => req<{ id: string; title: string; part: "I" | "II" }[]>("GET", "/scenarios/catalog"),
  // `language` is a code from chatVoice() or "auto" (follow the question); `lang` is the language of the answer, for its voice
  chat: (message: string, incident_id: string | null, history: { role: string; content: string }[], log_report?: unknown, analysis_scenario?: string, language = "auto") =>
    req<{ answer: string; lang?: string; source: string; model?: string; note?: string; injection_flagged?: boolean }>(
      "POST", "/chat", { message, incident_id, history, log_report, analysis_scenario, language }),
  // Voice: a recording as text for the chat box, and a reply as WAV audio
  chatVoice: () => req<VoiceStatus>("GET", "/chat/voice"),
  chatTranscribe: (audio: Blob, filename: string, language: string) => {
    const form = new FormData();
    form.append("file", audio, filename);
    form.append("language", language);
    return req<{ text: string; language: string | null; engine: string }>("POST", "/chat/transcribe", form);
  },
  chatSpeak: (text: string, language: string | null) => reqBytes("POST", "/chat/speak", { text, language }),
  incidentScores: (id: string) => req<any>("GET", `/incidents/${id}/scores`),
  analysisScores: (s: string) => req<any>("GET", `/analysis/scores/${s}`),
  // Log Analyzer
  logSamples: () => req<{ name: string; bytes: number }[]>("GET", "/logs/samples"),
  logSample: (name: string) => req<{ name: string; content: string }>("GET", `/logs/samples/${encodeURIComponent(name)}`),
  analyzeLog: (filename: string, content: string, use_llm = true) =>
    req<any>("POST", "/logs/analyze", { filename, content, use_llm }),
  // R15/R16 agent
  agentScenarios: () => req<string[]>("GET", "/agent/scenarios"),
  agentConfig: () => req<any>("GET", "/agent/config"),
  agentRun: (s: string, paceMs = 0) => req<any>("POST", `/agent/run/${s}${paceMs ? `?pace_ms=${paceMs}` : ""}`),
  // live run: start in the background, then follow it with Server-Sent Events
  agentStart: (scenario: string, planner: string, paceMs: number) =>
    req<any>("POST", "/agent/runs", { scenario, planner, pace_ms: paceMs }),
  incidentAgent: (id: string) => req<any>("GET", `/incidents/${id}/agent`),
  labStatus: () => req<any>("GET", "/lab/status"),
  labPool: (value: number, bot: boolean) => req<any>("POST", "/lab/pool", { value, bot }),
  agentStream: async (id: string, on: (event: string, data: any) => void, signal?: AbortSignal) => {
    const headers: Record<string, string> = {};
    const tok = getToken();
    if (tok) headers["Authorization"] = `Bearer ${tok}`;
    const res = await fetch(`${BASE}/agent/runs/${id}/stream`, { headers, signal });
    if (!res.ok || !res.body) throw new Error(`stream failed: ${res.status}`);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let k: number;
      while ((k = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, k); buf = buf.slice(k + 2);
        let ev = "message", data = "";
        for (const line of chunk.split("\n")) {
          if (line.startsWith("event:")) ev = line.slice(6).trim();
          else if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        if (data) { try { on(ev, JSON.parse(data)); } catch { /* ignore a partial frame */ } }
      }
    }
  },
  agentAutonomy: (level: string) => req<any>("PUT", "/agent/autonomy", { level }),
  trajectories: () => req<any[]>("GET", "/agent/trajectories"),
  trajectory: (id: string) => req<any>("GET", `/agent/trajectories/${id}`),
  replayTrajectory: (id: string) => req<any>("POST", `/agent/trajectories/${id}/replay`),
  agentKill: (on: boolean) => req<{ kill_switch: boolean }>("POST", "/agent/kill", { on }),
  // R7 collect
  collectStatus: () => req<any>("GET", "/collect/status"),
  collectReplay: (s: string) => req<any>("POST", `/collect/replay/${s}`),
  collectFaults: () => req<string[]>("GET", "/collect/faults"),
  collectFault: (s: string, f: string) => req<any>("POST", `/collect/fault/${s}/${f}`),
  // platform: R17 worker, swap-live adapters, R13 own telemetry, R11 git
  workerStatus: () => req<any>("GET", "/worker/status"),
  adapters: () => req<any>("GET", "/admin/adapters"),
  setAdapter: (port: string, adapter: string) => req<any>("PUT", `/admin/adapters/${port}`, { adapter }),
  platformAudit: () => req<any[]>("GET", "/admin/audit"),
  traces: (limit = 25) => req<any>("GET", `/telemetry/traces?limit=${limit}`),
  selfMetrics: () => req<any>("GET", "/telemetry/metrics"),
  gitLog: () => req<any>("GET", "/git/log"),
  analysisVariants: () => req<string[]>("GET", "/analysis/variants"),
  runGitSaga: (s: string) => req<any>("POST", `/remediate-saga/${encodeURIComponent(s)}/run`),
  // R8-R14 analysis
  analysisScenarios: () => req<string[]>("GET", "/analysis/scenarios"),
  observe: (s: string) => req<any>("GET", `/observe/${s}`),
  correlate: (s: string) => req<any>("GET", `/correlate/${s}`),
  attributeAdvanced: (s: string) => req<any>("GET", `/attribute-advanced/${s}`),
  remediateSaga: (s: string) => req<any>("GET", `/remediate-saga/${s}`),
  verifyCauseSymptom: (s: string) => req<any>("GET", `/verify-cause-symptom/${s}`),
  metaHealth: () => req<any>("GET", "/meta/health"),
  calibration: () => req<any>("GET", "/learn/calibration"),
  learnPolicy: () => req<any>("GET", "/learn/policy"),
  learnReset: () => req<any>("POST", "/learn/reset"),
  feedback: (id: string, good: boolean) => req<Incident>("POST", `/incidents/${id}/feedback`, { good }),
  correct: (scenario: string, ref: string) => req<any>("POST", "/learn/correction", { scenario, ref }),
};

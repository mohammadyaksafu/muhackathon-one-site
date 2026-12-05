export interface User { username: string; role: string; name: string; }

export interface Exclusion { id: string; removed: number; removed_errors: number; }
export interface Indicator {
  service: string; objective: number;
  raw_total: number; raw_errors: number; raw_error_rate: number;
  user_total: number; user_errors: number; user_error_rate: number;
  burn_rate: number; budget_consumed_fraction: number;
  exclusions: Exclusion[]; without_exclusion: Record<string, number>;
  page_threshold: number; pages: boolean; window_note: string;
}
export interface Evidence { kind: string; ref: string; detail: string; }
export interface Attribution {
  attributed: boolean; object_kind?: string; object_name?: string; field?: string;
  previous_value?: string; current_value?: string; change_event?: string;
  author?: string; committed_at?: string; mechanism?: string; confidence: string;
  evidence: Evidence[]; ruled_out: string[]; decline_reason?: string; missing_evidence: string[];
}
export interface Blast {
  affected_services: string[]; affected_routes: string[];
  user_visible_count: number; user_visible_error_rate: number;
  internal_error_rate?: number; amplification_factor?: number;
  amplification_counters: Record<string, number>;
  severity: string; severity_reason: string;
}
export interface Guard { guard: string; passed: boolean; reason: string; }
export interface Action {
  action: string; ladder_level: string; idempotency_class: string;
  reversible: boolean; target?: string; rationale: string;
}
export interface Plan {
  actions: Action[]; requires_approval: boolean; auto_executable: boolean;
  guard_trail: Guard[]; disposition: string; disposition_reason: string;
  edited?: { by: string; from: string; to: string; note: string; at: string };
}
export interface Reasoning {
  narrative: string; confidence: string; abstain: boolean;
  injection_flagged: boolean; adapter: string; notes: string[];
}
export interface HistoryEvent { event_type: string; actor?: string; timestamp: string; note?: string; }
export interface Incident {
  id: string; scenario: string; service: string; title: string;
  status: string; severity: string; severity_reason: string; summary: string;
  window: { start: string; end: string; requests_per_second: number };
  indicator: Indicator; attribution: Attribution; blast: Blast; plan: Plan;
  narrative: string; reasoning: Reasoning;
  recovery?: { verified: boolean; method: string } | null;
  closure?: { by: string; budget_consumed_fraction: number } | null;
  history?: HistoryEvent[];
  learning?: Learning;
  ai_at_work?: any;
  outbox?: { key: string; kind: string; status: string; action: string; queued_at?: string; done_at?: string; worker?: string; queued_by?: string } | null;
  remediation?: any;
  approval?: { requested_at: string; timeout_minutes: number; deadline: string; on_timeout: string; timed_out_at?: string } | null;
  escalations?: { at: string; reason: string; evidence_bundle?: any }[];
  owner?: { by: string; at: string; reason: string; from_status: string } | null;
  reopens?: { by: string; at: string; reason: string; original_closure: any }[];
  resumed?: { by: string; at: string; escalation_reason: string; note: string }[];
  failed_recoveries?: number;
  injected_fault?: string | null;
  autonomy_override?: string;
}

export interface Learning {
  context: string; proposed: string; q: number; samples: number;
  demote_to_approval: boolean; note: string; policy: string;
  ranking: { action: string; q: number; samples: number }[];
  last_update?: { trigger: string; reward: number; q_before: number; q_after: number; samples: number };
}

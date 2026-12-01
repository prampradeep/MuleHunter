export type RiskBand = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";

export interface Meta {
  mode: "local" | "trino";
  source: string;
  score_date: string | null;
  llm: boolean;
  endpoint: boolean;
  analyst: string;
  typologies: Record<string, string>;
  banks: Record<string, string>;
  risk_bands: Record<string, number>;
  alert_capacity: number;
}

export interface Overview {
  kpis: {
    accounts: number;
    transactions: number;
    complaints: number;
    reported_loss: number;
    confirmed: number;
    open_alerts: number;
    closed_mule: number;
    closed_fp: number;
  };
  score_date: string | null;
  bands_by_bank?: Array<{ bank_code: string; bank_name: string } & Record<RiskBand, number>>;
  pattern_mix?: Array<{ code: string; label: string; share: number }>;
  discovery?: {
    high_risk: number;
    not_yet_confirmed: number;
    already_confirmed: number;
    scored: number;
    true_mules_in_new?: number;
    hidden_total?: number;
  };
  complaints_daily?: Array<{ day: string; fraud_category: string; complaints: number; lost: number }>;
  cash_out_cities?: Array<{ city: string; withdrawals: number; cash: number }>;
  top_alerts?: Array<{
    alert_id: string;
    account_id: string;
    bank_code: string;
    mule_probability: number;
    risk_band: RiskBand;
    primary_typology: string;
  }>;
}

export interface Alert {
  alert_id: string;
  account_id: string;
  bank_code: string;
  bank_name: string;
  created_ts: string;
  mule_probability: number;
  risk_band: RiskBand;
  primary_typology: string;
  status: string;
  assigned_to: string | null;
  model_version: string;
  full_name: string;
  occupation: string;
  kyc_type: string;
  account_status: string;
  open_date: string;
  reasons: string[];
  ground_truth?: string;
}

export interface Reason {
  feature: string;
  value: number | null;
  shap: number;
  typology: string;
  typology_label: string;
  reason: string;
  group?: string;
  description?: string;
}

export interface Account {
  profile: Record<string, any>;
  score: null | {
    mule_probability: number;
    risk_band: RiskBand;
    rank: number;
    primary_typology: string;
    model_version: string;
    features_as_of: string;
    is_known_mule: boolean;
    scored_at: string;
    reasons: Reason[];
    typology_mix: Array<{ code: string; label: string; share: number }>;
  };
  alert: null | { alert_id: string; status: string; assigned_to: string | null; created_ts: string };
  total_scored: number;
  ground_truth?: null | { ring_id: string; layer: number; gt_typology: string; fraud_category: string };
  ground_truth_checked?: boolean;
}

export interface Txns {
  daily: Array<{ day: string; cr: number; dr: number; balance: number | null }>;
  recent: Array<{
    txn_ts: string;
    direction: "CR" | "DR";
    amount: number;
    channel: string;
    txn_type: string;
    counterparty_account_id: string | null;
    counterparty_bank_code: string | null;
    location_city: string | null;
    balance_after: number;
    status: string;
  }>;
  totals: {
    credits: number;
    debits: number;
    credit_amount: number;
    debit_amount: number;
    atm_amount: number;
    distinct_senders: number;
    failed: number;
  };
}

export interface History {
  dates: string[];
  features: Array<{ feature: string; description: string; typology: string; group: string; values: (number | null)[] }>;
}

export interface Devices {
  devices: Array<{
    device_id: string;
    sessions: number;
    first_seen: string;
    last_seen: string;
    ips: number;
    vpn_sessions: number;
    other_accounts: number;
    banks: number;
    device_model: string | null;
    os: string | null;
    is_rooted: boolean | null;
    is_emulator: boolean | null;
    app_tamper_flag: boolean | null;
  }>;
  events: Array<{ event_type: string; n: number }>;
  ip_types: Array<{ ip_type: string; n: number }>;
}

export interface CaseAction {
  action_id: string;
  action_ts: string;
  action_type: string;
  action_by: string;
  notes: string;
  has_str: boolean;
}

export interface NetNode {
  account_id: string;
  bank_code: string;
  bank_name: string;
  account_status: string;
  full_name: string;
  occupation: string;
  mule_probability: number | null;
  risk_band: RiskBand | null;
  primary_typology: string | null;
  known_mule: boolean;
  seed: boolean;
  community: number;
  ground_truth?: string | null;
}

export interface Network {
  nodes: NetNode[];
  money_edges: Array<{ src: string; dst: string; n: number; amount: number }>;
  device_edges: Array<{ src: string; dst: string; device_id: string }>;
  window: { start: string; end: string };
}

export interface Complaint {
  complaint_id: string;
  fraud_category: string;
  amount_lost: number;
  reported_ts: string;
  victim_state: string;
  reporting_channel: string;
  complaint_status: string;
  txn_count: number;
}

export interface TrailAccount {
  id: string;
  layer: number;
  bank_code: string;
  bank_name: string;
  holder: string | null;
  occupation: string | null;
  status: string | null;
  risk_band: RiskBand | null;
  mule_probability: number | null;
  known_mule: boolean;
  received: number;
  forwarded: number;
  exited: number;
  held: number;
  first_seen: string;
  minutes_after_fraud: number;
}

export interface Trail {
  complaint: {
    id: string;
    category: string;
    reported_at: string;
    victim_state: string;
    victim_bank: string;
    channel: string;
    status: string;
    amount_lost: number;
    first_fraud_payment: string;
    minutes_to_report: number;
  };
  summary: {
    reported: number;
    accounts: number;
    banks: number;
    layers: number;
    exited: number;
    held: number;
    minutes_to_first_exit: number | null;
    exited_share: number;
    held_share: number;
  };
  victim: { id: string; bank_code: string; bank_name: string };
  accounts: TrailAccount[];
  exits: Array<{ id: string; kind: string; label: string; amount: number; count: number; first_minutes: number; cities: string[] }>;
  flows: Array<{ src: string; dst: string; kind: string; amount: number; count: number; first_minutes: number; channel: string }>;
  events: Array<{ src: string; dst: string; amount: number; ts: string; channel: string; kind: string; minutes: number }>;
}

export interface RegistryFeature {
  feature_group: string;
  feature_name: string;
  dtype: string;
  typology: string;
  typology_label: string;
  description: string;
  reason_template: string;
  definition_hash: string;
  computed_locally?: boolean;
}

export interface Lineage {
  feature_group: string;
  as_of_date: string;
  snapshot_id: number;
  row_count: number;
  dq_status: string;
  definition_hash: string;
  duration_sec: number;
  materialized_at: string;
  materialized_by: string;
}

export interface Drift {
  dates: string[];
  a?: string;
  b?: string;
  rows: Array<{ feature: string; description: string; psi: number; mean_a: number; mean_b: number; status: "OK" | "WARN" | "ALERT" }>;
  thresholds?: { warn: number; alert: number };
}

export interface AuditRow {
  model_name: string;
  model_version: string;
  mlflow_run_id: string;
  training_set_id: string;
  feature_snapshots: Record<string, number>;
  iceberg_tag: string;
  metrics: Record<string, number>;
  feature_list: string[];
  registered_at: string;
  registered_by: string;
}

export interface AskResult {
  ok: boolean;
  sql?: string;
  source?: "curated" | "llm";
  question?: string;
  why?: string | null;
  columns?: string[];
  rows?: Record<string, any>[];
  total?: number;
  message?: string;
  blocked?: boolean;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = body.detail ?? msg;
    } catch {
      /* not json */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T,>(path: string) => request<T>(path),
  post: <T,>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
};

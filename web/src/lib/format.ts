import type { RiskBand } from "./api";

export function inr(x: number | null | undefined, opts: { compact?: boolean } = {}): string {
  const v = Number(x ?? 0);
  const compact = opts.compact ?? true;
  if (compact && Math.abs(v) >= 1e7) return `₹${(v / 1e7).toFixed(2)} Cr`;
  if (compact && Math.abs(v) >= 1e5) return `₹${(v / 1e5).toFixed(2)} L`;
  return `₹${v.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export const num = (x: number | null | undefined) => Number(x ?? 0).toLocaleString("en-IN");
export const pct = (x: number | null | undefined, digits = 0) => `${(Number(x ?? 0) * 100).toFixed(digits)}%`;

export function maskAcc(acc: string): string {
  return acc.startsWith("EXIT:") ? acc : `••${acc.slice(-4)}`;
}

export function dateTime(s: string | null | undefined): string {
  if (!s) return "—";
  const d = new Date(s);
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });
}

export function date(s: string | null | undefined): string {
  if (!s) return "—";
  return new Date(s).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export function duration(minutes: number | null | undefined): string {
  if (minutes == null) return "—";
  const m = Math.max(0, minutes);
  if (m < 1) return "under a minute";
  if (m < 60) return `${Math.round(m)} min`;
  const h = Math.floor(m / 60);
  const r = Math.round(m % 60);
  if (h < 24) return r ? `${h} h ${r} min` : `${h} h`;
  const d = Math.floor(h / 24);
  return `${d} d ${h % 24} h`;
}

export const BAND_LABEL: Record<RiskBand, string> = {
  CRITICAL: "Critical",
  HIGH: "High",
  MEDIUM: "Medium",
  LOW: "Low",
};

export const BAND_COLOR: Record<RiskBand, string> = {
  CRITICAL: "var(--color-risk-critical)",
  HIGH: "var(--color-risk-high)",
  MEDIUM: "var(--color-risk-medium)",
  LOW: "var(--color-risk-low)",
};

export const BAND_HEX: Record<RiskBand, string> = {
  CRITICAL: "#be123c",
  HIGH: "#e11d48",
  MEDIUM: "#d97706",
  LOW: "#059669",
};

/** categorical palette for banks / communities (brand-led, colour-blind friendly order) */
export const PALETTE = ["#0a8bd6", "#f96702", "#7c3aed", "#0d9488", "#db2777", "#65a30d", "#ca8a04", "#475569"];

export const BANK_COLOR: Record<string, string> = {
  BSB: "#0a8bd6",
  GNB: "#7c3aed",
  NVP: "#0d9488",
  DKB: "#ca8a04",
  SAM: "#db2777",
};

export const STATUS_LABEL: Record<string, string> = {
  OPEN: "New",
  IN_REVIEW: "In review",
  CLOSED_MULE: "Confirmed mule",
  CLOSED_FALSE_POSITIVE: "Cleared",
};

export const ACTION_LABEL: Record<string, string> = {
  CONFIRM_MULE: "Confirmed as mule",
  FALSE_POSITIVE: "Cleared (false positive)",
  LIEN_MARKED: "Lien marked",
  DEBIT_FREEZE: "Debits frozen",
  STR_FILED: "STR draft saved",
  NOTE: "Note added",
  START_REVIEW: "Review started",
};

export const CATEGORY_LABEL: Record<string, string> = {
  INVESTMENT_SCAM: "Investment scam",
  DIGITAL_ARREST: "'Digital arrest' scam",
  JOB_TASK_SCAM: "Job / task scam",
  UPI_FRAUD: "UPI fraud",
  LOAN_APP_EXTORTION: "Loan-app extortion",
  SEXTORTION: "Sextortion",
};

export function titleCase(s: string | null | undefined): string {
  if (!s) return "—";
  return s
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export const category = (c: string) => CATEGORY_LABEL[c] ?? titleCase(c);

export const CHANNEL_LABEL: Record<string, string> = {
  VICTIM_PAYMENT: "Victim's payment",
  UPI: "UPI",
  IMPS: "IMPS",
  NEFT: "NEFT",
  RTGS: "RTGS",
  ATM: "ATM cash",
};

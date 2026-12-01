import clsx from "clsx";
import { AlertTriangle, ChevronDown, Info, Lightbulb, Loader2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { RiskBand } from "../lib/api";
import { BAND_COLOR, BAND_LABEL, BANK_COLOR, STATUS_LABEL } from "../lib/format";

export function PageHeader({
  title,
  question,
  help,
  actions,
}: {
  title: string;
  question: string;
  help?: ReactNode[];
  actions?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mb-5 sm:mb-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">{title}</h1>
          <p className="mt-1 max-w-3xl text-sm text-ink-2 sm:text-[15px]">{question}</p>
        </div>
        {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {help && help.length > 0 && (
        <div className="mt-3">
          <button
            onClick={() => setOpen(!open)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-sky-brand hover:underline"
            aria-expanded={open}
          >
            <Lightbulb className="size-3.5" />
            How to read this page
            <ChevronDown className={clsx("size-3.5 transition", open && "rotate-180")} />
          </button>
          {open && (
            <ul className="mt-2 grid gap-2 rounded-xl border border-sky-brand/20 bg-sky-brand/5 p-3 text-sm text-ink-2 sm:grid-cols-2 lg:grid-cols-3">
              {help.map((h, i) => (
                <li key={i} className="flex gap-2">
                  <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-sky-brand/15 text-[11px] font-semibold text-sky-brand">
                    {i + 1}
                  </span>
                  <span>{h}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function Card({
  title,
  subtitle,
  action,
  children,
  className,
  bodyClass,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClass?: string;
}) {
  return (
    <section className={clsx("card flex min-w-0 flex-col", className)}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 px-4 pt-4 sm:px-5">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-ink-3 sm:text-[13px]">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={clsx("min-w-0 flex-1 p-4 sm:p-5", (title || action) && "pt-3 sm:pt-3", bodyClass)}>{children}</div>
    </section>
  );
}

export function Kpi({
  label,
  value,
  hint,
  icon,
  tone = "default",
  sub,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: ReactNode;
  tone?: "default" | "brand" | "risk" | "good";
  sub?: ReactNode;
}) {
  const toneCls = {
    default: "bg-navy-50 text-navy-600 dark:bg-navy-800 dark:text-navy-200",
    brand: "bg-brand-50 text-brand-600 dark:bg-brand-900/40 dark:text-brand-300",
    risk: "bg-rose-50 text-risk-critical dark:bg-rose-950/50 dark:text-rose-300",
    good: "bg-emerald-50 text-risk-low dark:bg-emerald-950/40 dark:text-emerald-300",
  }[tone];
  return (
    <div className="card card-pad flex min-w-0 items-start gap-3">
      {icon && <div className={clsx("flex size-10 shrink-0 items-center justify-center rounded-lg", toneCls)}>{icon}</div>}
      <div className="min-w-0">
        <div className="flex items-center gap-1 text-[13px] text-ink-2">
          <span className="truncate">{label}</span>
          {hint && <InfoTip text={hint} />}
        </div>
        <div className="num mt-0.5 text-xl font-semibold tracking-tight text-ink sm:text-2xl">{value}</div>
        {sub && <div className="mt-0.5 text-xs text-ink-3">{sub}</div>}
      </div>
    </div>
  );
}

export function InfoTip({ text, className }: { text: string; className?: string }) {
  return (
    <span className={clsx("group relative inline-flex", className)} tabIndex={0}>
      <Info className="size-3.5 text-ink-3 group-hover:text-ink-2" aria-label={text} />
      <span
        role="tooltip"
        className="pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 w-64 -translate-x-1/2 rounded-lg bg-navy-900 px-3 py-2 text-xs font-normal normal-case leading-snug tracking-normal text-white opacity-0 shadow-pop transition group-hover:opacity-100 group-focus:opacity-100 dark:bg-navy-700"
      >
        {text}
      </span>
    </span>
  );
}

export function RiskPill({ band, size = "sm" }: { band: RiskBand | null | undefined; size?: "sm" | "md" }) {
  if (!band) return <span className="text-xs text-ink-3">Not scored</span>;
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-full font-semibold",
        size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs",
      )}
      style={{ color: BAND_COLOR[band], background: `color-mix(in srgb, ${BAND_COLOR[band]} 12%, transparent)` }}
    >
      <span className="size-1.5 rounded-full" style={{ background: BAND_COLOR[band] }} />
      {BAND_LABEL[band]}
    </span>
  );
}

export function ProbBar({ p, band }: { p: number; band: RiskBand }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full" style={{ width: `${Math.round(p * 100)}%`, background: BAND_COLOR[band] }} />
      </div>
      <span className="num text-xs font-medium text-ink">{Math.round(p * 100)}%</span>
    </div>
  );
}

export function BankBadge({ code, name, compact }: { code: string; name?: string; compact?: boolean }) {
  const c = BANK_COLOR[code] ?? "#64748b";
  return (
    <span className="inline-flex max-w-full items-center gap-1.5" title={name ?? code}>
      <span
        className="inline-flex h-5 min-w-8 items-center justify-center rounded px-1 text-[10px] font-bold tracking-wide text-white"
        style={{ background: c }}
      >
        {code}
      </span>
      {!compact && name && <span className="truncate text-xs text-ink-2">{name}</span>}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const cls: Record<string, string> = {
    OPEN: "bg-brand-50 text-brand-700 ring-brand-200 dark:bg-brand-900/30 dark:text-brand-300 dark:ring-brand-800",
    IN_REVIEW: "bg-sky-50 text-sky-700 ring-sky-200 dark:bg-sky-950/40 dark:text-sky-300 dark:ring-sky-900",
    CLOSED_MULE: "bg-rose-50 text-rose-700 ring-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:ring-rose-900",
    CLOSED_FALSE_POSITIVE:
      "bg-emerald-50 text-emerald-700 ring-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:ring-emerald-900",
  };
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset",
        cls[status] ?? "bg-surface-2 text-ink-2 ring-line",
      )}
    >
      {STATUS_LABEL[status] ?? status}
    </span>
  );
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: { id: T; label: string; icon?: ReactNode; badge?: ReactNode }[];
  value: T;
  onChange: (t: T) => void;
}) {
  return (
    <div className="-mx-1 overflow-x-auto px-1">
      <div className="flex min-w-max gap-1 border-b border-line" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={value === t.id}
            onClick={() => onChange(t.id)}
            className={clsx(
              "-mb-px inline-flex items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-medium transition",
              value === t.id ? "border-brand-500 text-ink" : "border-transparent text-ink-3 hover:text-ink-2",
            )}
          >
            {t.icon}
            {t.label}
            {t.badge}
          </button>
        ))}
      </div>
    </div>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { id: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5">
      {options.map((o) => (
        <button
          key={o.id}
          onClick={() => onChange(o.id)}
          className={clsx(
            "rounded-md px-2.5 py-1 text-xs font-medium transition",
            value === o.id ? "bg-surface text-ink shadow-card" : "text-ink-3 hover:text-ink-2",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 text-sm text-ink-2"
    >
      <span
        className={clsx(
          "relative inline-flex h-5 w-9 shrink-0 rounded-full transition",
          checked ? "bg-brand-500" : "bg-navy-200 dark:bg-navy-600",
        )}
      >
        <span
          className={clsx(
            "absolute top-0.5 size-4 rounded-full bg-white shadow transition",
            checked ? "left-[18px]" : "left-0.5",
          )}
        />
      </span>
      {label}
    </button>
  );
}

export function Loading({ label = "Loading…", className }: { label?: string; className?: string }) {
  return (
    <div className={clsx("flex items-center justify-center gap-2 py-12 text-sm text-ink-3", className)}>
      <Loader2 className="size-4 animate-spin" />
      {label}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("animate-pulse rounded-lg bg-line/70", className)} />;
}

export function ErrorState({ error }: { error: unknown }) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <div>
        <div className="font-medium">Something went wrong</div>
        <div className="mt-0.5 opacity-80">{error instanceof Error ? error.message : String(error)}</div>
      </div>
    </div>
  );
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-12 text-center">
      {icon && <div className="text-ink-3">{icon}</div>}
      <div className="text-sm font-medium text-ink">{title}</div>
      {children && <div className="max-w-md text-sm text-ink-3">{children}</div>}
    </div>
  );
}

export function Callout({
  tone = "info",
  icon,
  children,
}: {
  tone?: "info" | "warn" | "good" | "brand";
  icon?: ReactNode;
  children: ReactNode;
}) {
  const cls = {
    info: "border-sky-brand/25 bg-sky-brand/5 text-ink-2",
    warn: "border-amber-300/60 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200",
    good: "border-emerald-300/60 bg-emerald-50 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200",
    brand: "border-brand-300/60 bg-brand-50 text-brand-900 dark:border-brand-800 dark:bg-brand-900/20 dark:text-brand-200",
  }[tone];
  return <div className={clsx("flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm", cls)}>{icon}<div className="min-w-0">{children}</div></div>;
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="label">{label}</div>
      <div className="num mt-1 text-lg font-semibold text-ink">{value}</div>
      {sub && <div className="text-xs text-ink-3">{sub}</div>}
    </div>
  );
}

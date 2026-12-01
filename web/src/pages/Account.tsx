import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  AlertOctagon,
  ArrowDownLeft,
  ArrowUpRight,
  Ban,
  Brain,
  CheckCircle2,
  ClipboardCopy,
  Eye,
  FileText,
  FolderOpen,
  History as HistoryIcon,
  Lock,
  Network as NetworkIcon,
  Pencil,
  PlayCircle,
  ShieldX,
  Smartphone,
  Sparkles,
  UserRoundSearch,
  Wallet,
  Zap,
} from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Markdown } from "../components/Markdown";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Bar, CartesianGrid, Cell, ComposedChart, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  BankBadge,
  Callout,
  Card,
  Empty,
  ErrorState,
  InfoTip,
  Loading,
  PageHeader,
  ProbBar,
  RiskPill,
  Stat,
  StatusBadge,
  Tabs,
} from "../components/ui";
import {
  api,
  type Account,
  type Alert,
  type CaseAction,
  type Devices,
  type History,
  type Txns,
} from "../lib/api";
import { ACTION_LABEL, BAND_HEX, date, dateTime, inr, num, PALETTE, pct, titleCase } from "../lib/format";
import { useSettings } from "../lib/settings";
import { GROUP_LABEL, TYPOLOGY_EXPLAIN } from "../lib/typologies";

type Tab = "why" | "money" | "time" | "devices" | "case";

export default function AccountPage() {
  const { id } = useParams();
  if (!id) return <AccountPicker />;
  return <AccountView id={id} key={id} />;
}

function AccountPicker() {
  const nav = useNavigate();
  const [v, setV] = useState("");
  const { data } = useQuery({ queryKey: ["alerts", false], queryFn: () => api.get<Alert[]>("/alerts?reveal=false") });
  return (
    <>
      <PageHeader
        title="Investigate an account"
        question="Why was an account flagged, what does its activity look like, and what should we do about it?"
      />
      <Card>
        <form
          className="flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (v.trim()) nav(`/account/${v.trim()}`);
          }}
        >
          <input className="input" placeholder="Enter an account number" value={v} onChange={(e) => setV(e.target.value)} />
          <button className="btn-primary">Open account</button>
        </form>
        <div className="mt-5">
          <div className="label mb-2">Or start with today's top alerts</div>
          <ul className="divide-y divide-line rounded-xl border border-line">
            {(data ?? []).slice(0, 6).map((a) => (
              <li key={a.alert_id}>
                <Link to={`/account/${a.account_id}`} className="flex flex-wrap items-center gap-3 px-4 py-3 hover:bg-surface-2">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-ink">{a.full_name}</span>
                    <span className="font-mono text-xs text-ink-3">{a.account_id}</span>
                  </span>
                  <BankBadge code={a.bank_code} compact />
                  <ProbBar p={a.mule_probability} band={a.risk_band} />
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </Card>
    </>
  );
}

function AccountView({ id }: { id: string }) {
  const { reveal, analyst } = useSettings();
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("why");
  const [confirm, setConfirm] = useState<null | { action: string; title: string; text: string; tone: "danger" | "primary" }>(null);
  const [toast, setToast] = useState<string | null>(null);
  const { data, error, isLoading } = useQuery({
    queryKey: ["account", id, reveal],
    queryFn: () => api.get<Account>(`/accounts/${id}?reveal=${reveal}`),
  });
  const live = useMutation({
    mutationFn: () =>
      api.post<{ mule_probability: number; risk_band: string; primary_typology: string; latency_ms: number; served_by: string }>(
        `/accounts/${id}/rescore`,
      ),
  });
  const act = useMutation({
    mutationFn: (v: { action: string; notes?: string; str_narrative?: string }) =>
      api.post(`/accounts/${id}/actions`, { ...v, analyst, alert_id: data?.alert?.alert_id }),
    onSuccess: (_d, v) => {
      qc.invalidateQueries();
      setToast(`${ACTION_LABEL[v.action] ?? v.action} · recorded in the case file`);
      setTimeout(() => setToast(null), 3500);
    },
  });

  if (error) return <ErrorState error={error} />;
  if (isLoading || !data) return <Loading label="Loading account…" />;
  const p = data.profile;
  const s = data.score;
  const pctile = s ? 1 - s.rank / Math.max(data.total_scored, 1) : 0;
  const closed = data.alert && ["CLOSED_MULE", "CLOSED_FALSE_POSITIVE"].includes(data.alert.status);

  const ask = (action: string) => {
    const m: Record<string, { title: string; text: string; tone: "danger" | "primary" }> = {
      CONFIRM_MULE: { title: "Confirm as mule account?", text: "Closes the alert as a confirmed mule and adds a training label for the next model.", tone: "danger" },
      FALSE_POSITIVE: { title: "Clear this account?", text: "Closes the alert as a false positive. The model learns from this too.", tone: "primary" },
      LIEN_MARKED: { title: "Mark a lien on this account?", text: "Blocks the available balance so it can be returned to victims (CFCFRMS process).", tone: "danger" },
      DEBIT_FREEZE: { title: "Freeze all debits?", text: "Stops any money leaving the account until the freeze is lifted.", tone: "danger" },
    };
    setConfirm({ action, ...m[action] });
  };

  return (
    <>
      <PageHeader
        title="Investigate account"
        question="Why was this account flagged, what does its activity look like, and what should we do about it?"
        help={[
          "The score shows how likely this account is a mule, and how it ranks against every other account.",
          "'Why flagged' lists the evidence in plain language, strongest first. Each item comes from a governed, documented signal.",
          "'Money in & out' and 'Devices' let you check the evidence yourself before deciding.",
          "Use the action buttons to clear, confirm, freeze or lien. Every action is logged with your name.",
        ]}
        actions={
          <>
            <Link to={`/network/${id}`} className="btn-secondary">
              <NetworkIcon className="size-4" /> See connections
            </Link>
          </>
        }
      />

      {/* identity + score */}
      <div className="grid gap-4 xl:grid-cols-[1.6fr_1fr]">
        <div className="card card-pad">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold text-ink sm:text-xl">{p.full_name}</h2>
                <AccountStatus status={p.account_status} />
                {s?.is_known_mule && (
                  <span className="rounded-md bg-rose-600 px-2 py-0.5 text-[11px] font-semibold text-white">Confirmed mule</span>
                )}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-2">
                <span className="font-mono">{p.account_id}</span>
                <BankBadge code={p.bank_code} name={p.bank_name} />
                <span>
                  {titleCase(p.account_type)} · {p.branch_city}
                </span>
              </div>
            </div>
            {data.alert && (
              <div className="text-right">
                <StatusBadge status={data.alert.status} />
                <div className="mt-1 text-xs text-ink-3">{data.alert.assigned_to ?? "Unassigned"}</div>
              </div>
            )}
          </div>
          <div className="mt-4 grid grid-cols-2 gap-4 border-t border-line pt-4 sm:grid-cols-4">
            <Stat label="Customer" value={`${p.age} yrs`} sub={p.occupation} />
            <Stat label="Declared income" value={inr(p.annual_income)} sub="per year" />
            <Stat label="Account opened" value={date(p.open_date)} sub={`via ${titleCase(p.onboarding_channel)}`} />
            <Stat label="KYC" value={titleCase(p.kyc_type)} sub={`${titleCase(p.kyc_risk_category)} risk category`} />
          </div>
          <div className="mt-3 text-xs text-ink-3">
            PAN {p.pan_number} · Mobile {p.mobile_number} · {p.city}, {p.state} · personal identifiers are masked
          </div>
        </div>

        <div className="card card-pad flex flex-col">
          {s ? (
            <>
              <div className="flex items-start gap-4">
                <Gauge p={s.mule_probability} band={s.risk_band} />
                <div className="min-w-0 pt-1">
                  <div className="text-sm text-ink-2">Likelihood this is a mule account</div>
                  <div className="mt-1">
                    <RiskPill band={s.risk_band} size="md" />
                  </div>
                  <div className="mt-2 text-sm text-ink">
                    Riskier than <b>{pct(pctile, pctile > 0.99 ? 1 : 0)}</b> of {num(data.total_scored)} accounts
                  </div>
                  <div className="mt-1 text-xs text-ink-3">
                    Main pattern: <span className="text-ink-2">{s.primary_typology}</span>
                  </div>
                </div>
              </div>
              <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-ink-3">
                <span>
                  Model {s.model_version} · data as of {date(s.features_as_of)}
                </span>
                <button className="btn-secondary h-8 px-2.5 text-xs" onClick={() => live.mutate()} disabled={live.isPending}>
                  <Zap className="size-3.5 text-brand-500" />
                  {live.isPending ? "Scoring…" : "Re-score now"}
                </button>
              </div>
              {live.data && (
                <div className="mt-2 rounded-lg bg-surface-2 px-3 py-2 text-xs text-ink-2">
                  Live score <b className="text-ink">{pct(live.data.mule_probability, 1)}</b> ({titleCase(live.data.risk_band)}) in{" "}
                  <b className="text-ink">{live.data.latency_ms} ms</b> · {live.data.served_by}
                </div>
              )}
              {live.error && <div className="mt-2 text-xs text-risk-critical">{(live.error as Error).message}</div>}
            </>
          ) : (
            <Empty title="Not scored yet">This account has no model score for the latest run.</Empty>
          )}
          {reveal && data.ground_truth_checked && (
            <div
              className={clsx(
                "mt-3 rounded-lg px-3 py-2 text-xs",
                data.ground_truth ? "bg-rose-50 text-rose-800 dark:bg-rose-950/40 dark:text-rose-200" : "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200",
              )}
            >
              <b>Answer key:</b>{" "}
              {data.ground_truth
                ? `real mule · ${data.ground_truth.ring_id} · layer ${data.ground_truth.layer} · ${data.ground_truth.gt_typology}`
                : "genuine customer"}
            </div>
          )}
        </div>
      </div>

      {/* decision bar */}
      <div className="card mt-4 flex flex-col gap-3 p-3 sm:p-4 xl:flex-row xl:items-center xl:justify-between">
        <div className="text-sm text-ink-2 xl:max-w-sm">
          <span className="font-medium text-ink">Decision</span>{" "}
          {closed ? "This alert is closed. You can still freeze or lien the account." : "Review the evidence below, then record what you decide."}
        </div>
        <div className="flex flex-wrap gap-2">
          {data.alert?.status === "OPEN" && (
            <button className="btn-secondary" onClick={() => act.mutate({ action: "START_REVIEW" })}>
              <PlayCircle className="size-4" /> Start review
            </button>
          )}
          <button className="btn-secondary" onClick={() => ask("FALSE_POSITIVE")} disabled={!!closed}>
            <CheckCircle2 className="size-4 text-risk-low" /> Clear
          </button>
          <button className="btn-secondary" onClick={() => ask("CONFIRM_MULE")} disabled={!!closed}>
            <AlertOctagon className="size-4 text-risk-critical" /> Confirm mule
          </button>
          <button className="btn-secondary" onClick={() => ask("DEBIT_FREEZE")}>
            <Ban className="size-4" /> Freeze debits
          </button>
          <button className="btn-primary" onClick={() => ask("LIEN_MARKED")}>
            <Lock className="size-4" /> Mark lien
          </button>
        </div>
      </div>

      <div className="mt-5">
        <Tabs<Tab>
          value={tab}
          onChange={setTab}
          tabs={[
            { id: "why", label: "Why flagged", icon: <Brain className="size-4" /> },
            { id: "money", label: "Money in & out", icon: <Wallet className="size-4" /> },
            { id: "time", label: "Risk over time", icon: <HistoryIcon className="size-4" /> },
            { id: "devices", label: "Devices & logins", icon: <Smartphone className="size-4" /> },
            { id: "case", label: "Case file", icon: <FolderOpen className="size-4" /> },
          ]}
        />
        <div className="mt-4">
          {tab === "why" && <WhyTab data={data} />}
          {tab === "money" && <MoneyTab id={id} />}
          {tab === "time" && <TimeTab id={id} reasons={data.score?.reasons.map((r) => r.feature) ?? []} />}
          {tab === "devices" && <DevicesTab id={id} />}
          {tab === "case" && <CaseTab id={id} onAction={(a, notes, str) => act.mutate({ action: a, notes, str_narrative: str })} />}
        </div>
      </div>

      {confirm && (
        <Modal onClose={() => setConfirm(null)}>
          <ConfirmBody
            {...confirm}
            onCancel={() => setConfirm(null)}
            onConfirm={(notes) => {
              act.mutate({ action: confirm.action, notes });
              setConfirm(null);
            }}
          />
        </Modal>
      )}
      {toast && (
        <div className="fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm text-white shadow-pop">
          <CheckCircle2 className="mr-2 inline size-4 text-emerald-400" />
          {toast}
        </div>
      )}
    </>
  );
}

function AccountStatus({ status }: { status: string }) {
  if (status === "ACTIVE") return <span className="rounded-md bg-surface-2 px-2 py-0.5 text-[11px] font-medium text-ink-2 ring-1 ring-line">Active</span>;
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-navy-900 px-2 py-0.5 text-[11px] font-semibold text-white">
      <Lock className="size-3" /> {status === "LIEN_MARKED" ? "Lien marked" : titleCase(status)}
    </span>
  );
}

function Gauge({ p, band }: { p: number; band: keyof typeof BAND_HEX }) {
  const r = 42;
  const c = Math.PI * r;
  return (
    <div className="relative h-[72px] w-[108px] shrink-0">
      <svg viewBox="0 0 108 64" className="h-full w-full">
        <path d="M 12 56 A 42 42 0 0 1 96 56" fill="none" stroke="var(--line)" strokeWidth="10" strokeLinecap="round" />
        <path
          d="M 12 56 A 42 42 0 0 1 96 56"
          fill="none"
          stroke={BAND_HEX[band]}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={`${c * p} ${c}`}
        />
      </svg>
      <div className="num absolute inset-x-0 bottom-0 text-center text-2xl font-bold" style={{ color: BAND_HEX[band] }}>
        {Math.round(p * 100)}%
      </div>
    </div>
  );
}

function WhyTab({ data }: { data: Account }) {
  const s = data.score;
  if (!s) return <Empty title="No score available" />;
  const max = Math.max(...s.reasons.map((r) => r.shap), 0.01);
  const primary = s.typology_mix[0];
  return (
    <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
      <Card title="Evidence behind the score" subtitle="Strongest first. Bar length shows how much each item pushed the score up.">
        <ul className="space-y-3">
          {s.reasons.map((r) => {
            const strength = r.shap / max;
            return (
              <li key={r.feature} className="rounded-xl border border-line p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-medium text-ink">{r.reason}</div>
                    <div className="mt-0.5 text-xs text-ink-3">
                      {GROUP_LABEL[r.group ?? ""] ?? r.group} · {TYPOLOGY_EXPLAIN[r.typology]?.label ?? r.typology_label}
                    </div>
                  </div>
                  <span
                    className={clsx(
                      "shrink-0 rounded-md px-2 py-0.5 text-[11px] font-medium",
                      strength > 0.66 ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300" : strength > 0.33 ? "bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300" : "bg-surface-2 text-ink-2",
                    )}
                  >
                    {strength > 0.66 ? "Strong" : strength > 0.33 ? "Moderate" : "Supporting"} evidence
                  </span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-2">
                  <div className="h-full rounded-full bg-gradient-to-r from-brand-400 to-risk-high" style={{ width: `${strength * 100}%` }} />
                </div>
                {r.description && <div className="mt-1.5 text-[11px] text-ink-3">Signal: {r.description}</div>}
              </li>
            );
          })}
        </ul>
      </Card>
      <div className="flex flex-col gap-4">
        <Card title="Type of mule behaviour" subtitle="How the evidence splits across known mule patterns">
          <div className="h-48">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={s.typology_mix} dataKey="share" nameKey="label" innerRadius={48} outerRadius={78} paddingAngle={2} stroke="none">
                  {s.typology_mix.map((_, i) => (
                    <Cell key={i} fill={i === 0 ? "#f96702" : PALETTE[(i + 1) % PALETTE.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(v) => pct(Number(v))} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="space-y-1.5 text-sm">
            {s.typology_mix.slice(0, 5).map((t, i) => (
              <li key={t.code} className="flex items-center justify-between gap-2">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="size-2.5 shrink-0 rounded-sm" style={{ background: i === 0 ? "#f96702" : PALETTE[(i + 1) % PALETTE.length] }} />
                  <span className="truncate text-ink-2">{TYPOLOGY_EXPLAIN[t.code]?.label ?? t.label}</span>
                </span>
                <span className="num text-xs text-ink-3">{pct(t.share)}</span>
              </li>
            ))}
          </ul>
        </Card>
        {primary && TYPOLOGY_EXPLAIN[primary.code] && (
          <Callout tone="brand" icon={<Sparkles className="mt-0.5 size-4 shrink-0" />}>
            <div className="font-medium">What "{TYPOLOGY_EXPLAIN[primary.code].label}" means</div>
            <div className="mt-0.5">{TYPOLOGY_EXPLAIN[primary.code].plain}</div>
          </Callout>
        )}
      </div>
    </div>
  );
}

function MoneyTab({ id }: { id: string }) {
  const { data, isLoading } = useQuery({ queryKey: ["txns", id], queryFn: () => api.get<Txns>(`/accounts/${id}/transactions`) });
  if (isLoading || !data) return <Loading />;
  const t = data.totals;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <MiniStat icon={<ArrowDownLeft className="size-4 text-risk-low" />} label="Money in" value={inr(t.credit_amount)} sub={`${t.credits} credits`} />
        <MiniStat icon={<ArrowUpRight className="size-4 text-risk-high" />} label="Money out" value={inr(t.debit_amount)} sub={`${t.debits} debits`} />
        <MiniStat icon={<Wallet className="size-4 text-ink-3" />} label="Kept in account" value={pct(t.credit_amount ? Math.max(0, 1 - t.debit_amount / t.credit_amount) : 0)} sub="of money received" />
        <MiniStat icon={<UserRoundSearch className="size-4 text-ink-3" />} label="Different senders" value={num(t.distinct_senders)} sub="last 30 days" />
        <MiniStat icon={<Ban className="size-4 text-ink-3" />} label="ATM cash" value={inr(t.atm_amount)} sub={`${t.failed} failed txns`} />
      </div>
      <Card title="Daily money in vs money out" subtitle="Last 30 days of activity. In a mule account the two bars track each other and the balance stays low.">
        <div className="h-72">
          <ResponsiveContainer>
            <ComposedChart data={data.daily} margin={{ left: 4, right: 8, top: 8 }}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="day" tickLine={false} axisLine={false} tickFormatter={(v: string) => date(v).slice(0, 6)} />
              <YAxis tickLine={false} axisLine={false} tickFormatter={(v: number) => inr(v)} width={70} />
              <Tooltip formatter={(v) => inr(Number(v), { compact: false })} labelFormatter={(v) => date(String(v))} />
              <Legend iconType="circle" iconSize={8} />
              <Bar dataKey="cr" name="Money in" fill="#059669" radius={[3, 3, 0, 0]} />
              <Bar dataKey="dr" name="Money out" fill="#e11d48" radius={[3, 3, 0, 0]} />
              <Line dataKey="balance" name="End-of-day balance" stroke="#0a8bd6" strokeWidth={2} dot={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <Card title="Recent transactions" bodyClass="p-0 sm:p-0">
        <div className="max-h-[480px] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-b border-line text-left text-xs text-ink-3">
                <th className="px-4 py-2 font-medium">When</th>
                <th className="px-3 py-2 font-medium">Direction</th>
                <th className="px-3 py-2 text-right font-medium">Amount</th>
                <th className="px-3 py-2 font-medium">How</th>
                <th className="px-3 py-2 font-medium">Counterparty</th>
                <th className="px-3 py-2 text-right font-medium">Balance after</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.recent.map((r, i) => (
                <tr key={i} className={clsx(r.status !== "SUCCESS" && "opacity-50")}>
                  <td className="whitespace-nowrap px-4 py-2 text-ink-2">{dateTime(r.txn_ts)}</td>
                  <td className="px-3 py-2">
                    {r.direction === "CR" ? (
                      <span className="inline-flex items-center gap-1 text-risk-low"><ArrowDownLeft className="size-3.5" />In</span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-risk-high"><ArrowUpRight className="size-3.5" />Out</span>
                    )}
                  </td>
                  <td className="num px-3 py-2 text-right font-medium text-ink">{inr(r.amount, { compact: false })}</td>
                  <td className="px-3 py-2 text-ink-2">
                    {r.channel}
                    <span className="text-ink-3"> · {titleCase(r.txn_type)}</span>
                  </td>
                  <td className="px-3 py-2 text-xs text-ink-2">
                    {r.channel === "ATM" ? `ATM · ${r.location_city ?? ""}` : (
                      <>
                        <span className="font-mono">{r.counterparty_account_id ? `••${r.counterparty_account_id.slice(-4)}` : "—"}</span>{" "}
                        <span className="text-ink-3">{r.counterparty_bank_code}</span>
                      </>
                    )}
                  </td>
                  <td className="num px-3 py-2 text-right text-ink-2">{inr(r.balance_after, { compact: false })}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function MiniStat({ icon, label, value, sub }: { icon: ReactNode; label: string; value: string; sub: string }) {
  return (
    <div className="card p-3">
      <div className="flex items-center gap-1.5 text-xs text-ink-2">
        {icon}
        {label}
      </div>
      <div className="num mt-1 text-lg font-semibold text-ink">{value}</div>
      <div className="text-xs text-ink-3">{sub}</div>
    </div>
  );
}

function TimeTab({ id, reasons }: { id: string; reasons: string[] }) {
  const { data, isLoading } = useQuery({ queryKey: ["history", id], queryFn: () => api.get<History>(`/accounts/${id}/history`) });
  const [showAll, setShowAll] = useState(false);
  const feats = useMemo(() => {
    if (!data) return [];
    const top = reasons.map((r) => data.features.find((f) => f.feature === r)).filter(Boolean) as History["features"];
    const rest = data.features.filter((f) => !reasons.includes(f.feature) && f.values.some((v) => v));
    return showAll ? [...top, ...rest] : top;
  }, [data, reasons, showAll]);
  if (isLoading || !data) return <Loading />;
  if (!data.dates.length) return <Empty title="No history available" />;
  return (
    <div className="space-y-4">
      <Callout icon={<HistoryIcon className="mt-0.5 size-4 shrink-0" />}>
        Each point is a weekly snapshot of the feature store, exactly what the model would have seen on that date. The
        signals that explain today's score are shown first, so you can see <b>when</b> the behaviour started.
      </Callout>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {feats.map((f) => {
          const rows = data.dates.map((d, i) => ({ d, v: f.values[i] }));
          return (
            <div key={f.feature} className="card p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-ink" title={f.description}>{f.description}</div>
                  <div className="text-[11px] text-ink-3">{f.typology}</div>
                </div>
                <div className="num shrink-0 text-sm font-semibold text-ink">{fmtVal(f.values[f.values.length - 1])}</div>
              </div>
              <div className="mt-2 h-20">
                <ResponsiveContainer>
                  <LineChart data={rows} margin={{ top: 4, bottom: 0, left: 0, right: 0 }}>
                    <XAxis dataKey="d" hide />
                    <YAxis hide domain={["auto", "auto"]} />
                    <Tooltip formatter={(v) => fmtVal(Number(v))} labelFormatter={(v) => `As of ${date(String(v))}`} />
                    <Line type="monotone" dataKey="v" stroke="#f96702" strokeWidth={2} dot={{ r: 2 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="flex justify-between text-[10px] text-ink-3">
                <span>{date(data.dates[0]).slice(0, 6)}</span>
                <span>{date(data.dates[data.dates.length - 1]).slice(0, 6)}</span>
              </div>
            </div>
          );
        })}
      </div>
      <button className="btn-ghost" onClick={() => setShowAll(!showAll)}>
        {showAll ? "Show only the signals behind today's score" : "Show all signals"}
      </button>
    </div>
  );
}

function fmtVal(v: number | null | undefined) {
  if (v == null) return "—";
  if (Math.abs(v) >= 1000) return inr(v);
  if (Math.abs(v) < 1 && v !== 0) return v.toFixed(2);
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
}

function DevicesTab({ id }: { id: string }) {
  const { data, isLoading } = useQuery({ queryKey: ["devices", id], queryFn: () => api.get<Devices>(`/accounts/${id}/devices`) });
  if (isLoading || !data) return <Loading />;
  const shared = data.devices.filter((d) => d.other_accounts > 0);
  const totalSessions = data.ip_types.reduce((a, b) => a + b.n, 0) || 1;
  return (
    <div className="space-y-4">
      {shared.length > 0 ? (
        <Callout tone="warn" icon={<Smartphone className="mt-0.5 size-4 shrink-0" />}>
          <b>
            {shared.length} of {data.devices.length} device{data.devices.length > 1 ? "s" : ""}
          </b>{" "}
          used on this account {shared.length > 1 ? "are" : "is"} also used to log in to{" "}
          <b>{Math.max(...shared.map((d) => d.other_accounts))} other accounts</b> across up to{" "}
          <b>{Math.max(...shared.map((d) => d.banks))} banks</b>. Genuine customers rarely share a phone this widely; mule
          handlers often operate many accounts from one device.
        </Callout>
      ) : (
        <Callout tone="good">No device used on this account is shared with other accounts.</Callout>
      )}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data.devices.map((d) => {
          const risky = d.is_rooted || d.is_emulator || d.app_tamper_flag;
          return (
            <div key={d.device_id} className={clsx("card p-4", d.other_accounts > 0 && "ring-1 ring-risk-high/40")}>
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-medium text-ink">{d.device_model ?? "Unknown device"}</div>
                  <div className="font-mono text-[11px] text-ink-3">{d.device_id}</div>
                </div>
                <Smartphone className="size-5 text-ink-3" />
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-lg bg-surface-2 p-2">
                  <div className={clsx("num text-lg font-semibold", d.other_accounts > 0 ? "text-risk-high" : "text-ink")}>{d.other_accounts}</div>
                  <div className="text-[10px] text-ink-3">other accounts</div>
                </div>
                <div className="rounded-lg bg-surface-2 p-2">
                  <div className="num text-lg font-semibold text-ink">{d.banks}</div>
                  <div className="text-[10px] text-ink-3">banks</div>
                </div>
                <div className="rounded-lg bg-surface-2 p-2">
                  <div className="num text-lg font-semibold text-ink">{d.sessions}</div>
                  <div className="text-[10px] text-ink-3">logins</div>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5 text-[11px]">
                {d.vpn_sessions > 0 && <Tag tone="warn">{d.vpn_sessions} logins via VPN / data centre</Tag>}
                {d.is_rooted && <Tag tone="risk">Rooted</Tag>}
                {d.is_emulator && <Tag tone="risk">Emulator</Tag>}
                {d.app_tamper_flag && <Tag tone="risk">Tampered app</Tag>}
                {!risky && !d.vpn_sessions && <Tag>No device risk flags</Tag>}
              </div>
              <div className="mt-2 text-[11px] text-ink-3">
                {d.os} · first seen {date(d.first_seen)} · last seen {date(d.last_seen)}
              </div>
            </div>
          );
        })}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Where logins come from" subtitle="Network type of each login session">
          <ul className="space-y-2">
            {data.ip_types.map((r) => (
              <li key={r.ip_type} className="text-sm">
                <div className="flex justify-between">
                  <span className="text-ink-2">{titleCase(r.ip_type)}</span>
                  <span className="num text-xs text-ink-3">{pct(r.n / totalSessions)}</span>
                </div>
                <div className="mt-1 h-1.5 rounded-full bg-surface-2">
                  <div className={clsx("h-full rounded-full", ["VPN", "HOSTING"].includes(r.ip_type) ? "bg-risk-high" : "bg-sky-brand")} style={{ width: `${(r.n / totalSessions) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Security events" subtitle="Logins and credential changes (SIM change, device re-binding, PIN reset)">
          <ul className="divide-y divide-line text-sm">
            {data.events.map((e) => (
              <li key={e.event_type} className="flex justify-between py-1.5">
                <span className="text-ink-2">{titleCase(e.event_type)}</span>
                <span className={clsx("num font-medium", e.event_type !== "LOGIN" && e.n > 0 ? "text-risk-high" : "text-ink")}>{e.n}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

function Tag({ children, tone }: { children: ReactNode; tone?: "warn" | "risk" }) {
  return (
    <span
      className={clsx(
        "rounded-md px-1.5 py-0.5",
        tone === "risk" ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300" : tone === "warn" ? "bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300" : "bg-surface-2 text-ink-2",
      )}
    >
      {children}
    </span>
  );
}

function CaseTab({ id, onAction }: { id: string; onAction: (a: string, notes?: string, str?: string) => void }) {
  const { data: actions } = useQuery({ queryKey: ["actions", id], queryFn: () => api.get<CaseAction[]>(`/accounts/${id}/actions`) });
  const [notes, setNotes] = useState("");
  const [draft, setDraft] = useState<{ kind: string; text: string; source: string; note?: string; at: Date } | null>(null);
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  const gen = useMutation({
    mutationFn: (kind: "summary" | "str") =>
      api.post<{ text: string; source: string; note?: string }>(`/accounts/${id}/narrative`, { kind }),
    onSuccess: (d, kind) => {
      setDraft({ kind, ...d, at: new Date() });
      setEditing(false);
      setSaved(false);
    },
  });
  const copy = (text: string) => {
    navigator.clipboard?.writeText(toPlainText(text));
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_1.3fr]">
      <div className="space-y-4">
        <Card title="Add a note">
          <textarea className="input min-h-24" placeholder="What did you check? What did the customer say?" value={notes} onChange={(e) => setNotes(e.target.value)} />
          <div className="mt-2 flex justify-end">
            <button
              className="btn-primary"
              disabled={!notes.trim()}
              onClick={() => {
                onAction("NOTE", notes);
                setNotes("");
              }}
            >
              Save note
            </button>
          </div>
        </Card>
        <Card title="Case history" subtitle="Every decision on this account, newest first">
          {!actions?.length ? (
            <div className="text-sm text-ink-3">No actions recorded yet.</div>
          ) : (
            <ol className="relative space-y-4 border-l border-line pl-4">
              {actions.map((a) => (
                <li key={a.action_id}>
                  <span className="absolute -left-1.5 mt-1.5 size-3 rounded-full border-2 border-surface bg-brand-500" />
                  <div className="text-sm font-medium text-ink">{ACTION_LABEL[a.action_type] ?? a.action_type}</div>
                  <div className="text-xs text-ink-3">
                    {dateTime(a.action_ts)} · {a.action_by}
                  </div>
                  {a.notes && <div className="mt-1 max-h-40 overflow-y-auto whitespace-pre-line text-sm text-ink-2">{a.notes}</div>}
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>
      <Card
        title="Draft paperwork"
        subtitle="Generated from the evidence on this page. Always review before using."
        action={<InfoTip text="Uses the configured LLM (e.g. Cloudera AI Inference). Without one, a structured template is filled from the same evidence." />}
      >
        <div className="flex flex-wrap gap-2">
          <button className="btn-secondary" onClick={() => gen.mutate("summary")} disabled={gen.isPending}>
            <FileText className="size-4" /> Case summary
          </button>
          <button className="btn-secondary" onClick={() => gen.mutate("str")} disabled={gen.isPending}>
            <ShieldX className="size-4" /> Suspicious Transaction Report (STR) draft
          </button>
        </div>
        {gen.isPending && <Loading label="Drafting…" />}
        {gen.error && <div className="mt-3"><ErrorState error={gen.error} /></div>}
        {draft && !gen.isPending && (
          <div className="mt-4 overflow-hidden rounded-xl border border-line">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line bg-surface-2 px-4 py-3">
              <div className="min-w-0">
                <div className="text-sm font-semibold text-ink">
                  {draft.kind === "str" ? "Suspicious Transaction Report · Grounds of suspicion" : "Case summary"}
                </div>
                <div className="mt-0.5 text-xs text-ink-3">
                  Account ••{id.slice(-4)} · {draft.source === "llm" ? "written by the LLM" : "structured template"} ·{" "}
                  {dateTime(draft.at.toISOString())}
                </div>
              </div>
              <span className="rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:ring-amber-900">
                Draft · review before use
              </span>
            </div>
            {draft.note && <div className="border-b border-line px-4 py-2 text-xs text-ink-3">{draft.note}</div>}
            <div className="max-h-[560px] overflow-y-auto bg-surface px-5 py-4">
              {editing ? (
                <textarea
                  className="input min-h-[420px] font-mono text-xs leading-relaxed"
                  value={draft.text}
                  onChange={(e) => setDraft({ ...draft, text: e.target.value })}
                />
              ) : (
                <Markdown text={draft.text} />
              )}
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-surface-2 px-4 py-2.5">
              <button className="btn-ghost h-8 px-2.5 text-xs" onClick={() => setEditing(!editing)}>
                {editing ? <Eye className="size-3.5" /> : <Pencil className="size-3.5" />}
                {editing ? "Preview" : "Edit"}
              </button>
              <button className="btn-ghost h-8 px-2.5 text-xs" onClick={() => copy(draft.text)}>
                <ClipboardCopy className="size-3.5" /> {copied ? "Copied" : "Copy"}
              </button>
              <button
                className="btn-primary h-8 px-3 text-xs"
                disabled={saved}
                onClick={() => {
                  if (draft.kind === "str") onAction("STR_FILED", "STR draft saved to case file", draft.text);
                  else onAction("NOTE", toPlainText(draft.text));
                  setSaved(true);
                }}
              >
                {saved ? "Saved to case file" : "Save to case file"}
              </button>
            </div>
          </div>
        )}
        {!draft && !gen.isPending && (
          <div className="mt-4 rounded-xl border border-dashed border-line p-6 text-center text-sm text-ink-3">
            Pick a document above to draft it from this account's evidence.
          </div>
        )}
      </Card>
    </div>
  );
}

function Modal({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center p-4 sm:items-center" role="dialog" aria-modal>
      <div className="absolute inset-0 bg-navy-950/50" onClick={onClose} />
      <div className="relative w-full max-w-md rounded-2xl border border-line bg-surface p-5 shadow-pop">{children}</div>
    </div>
  );
}

function ConfirmBody({
  title,
  text,
  tone,
  onCancel,
  onConfirm,
}: {
  title: string;
  text: string;
  tone: "danger" | "primary";
  onCancel: () => void;
  onConfirm: (notes: string) => void;
}) {
  const [notes, setNotes] = useState("");
  return (
    <>
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      <p className="mt-1 text-sm text-ink-2">{text}</p>
      <textarea className="input mt-3 min-h-20" placeholder="Reason / notes (recommended)" value={notes} onChange={(e) => setNotes(e.target.value)} />
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button className={tone === "danger" ? "btn-danger" : "btn-primary"} onClick={() => onConfirm(notes)}>
          Confirm
        </button>
      </div>
    </>
  );
}

/** Markdown -> readable plain text for clipboard and case notes. */
function toPlainText(md: string) {
  return md
    .replace(/^#{1,6}\s+(.*)$/gm, (_m, h: string) => h.toUpperCase())
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/(^|\s)[*_]([^*_]+)[*_]/g, "$1$2")
    .replace(/^\s*[-*]\s+/gm, "• ")
    .trim();
}

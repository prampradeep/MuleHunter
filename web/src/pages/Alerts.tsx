import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronRight, Filter, Inbox, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BankBadge, Card, Empty, ErrorState, InfoTip, Loading, PageHeader, ProbBar, RiskPill, StatusBadge } from "../components/ui";
import { api, type Alert, type Meta, type RiskBand } from "../lib/api";
import { dateTime, STATUS_LABEL } from "../lib/format";
import { useSettings } from "../lib/settings";

const STATUS_GROUPS = [
  { id: "active", label: "Needs a decision", match: ["OPEN", "IN_REVIEW"] },
  { id: "OPEN", label: "New", match: ["OPEN"] },
  { id: "IN_REVIEW", label: "In review", match: ["IN_REVIEW"] },
  { id: "closed", label: "Closed", match: ["CLOSED_MULE", "CLOSED_FALSE_POSITIVE"] },
  { id: "all", label: "All", match: [] as string[] },
];

export default function AlertsPage() {
  const { reveal } = useSettings();
  const nav = useNavigate();
  const { data: meta } = useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/meta") });
  const { data, error, isLoading } = useQuery({
    queryKey: ["alerts", reveal],
    queryFn: () => api.get<Alert[]>(`/alerts?reveal=${reveal}`),
  });
  const [status, setStatus] = useState("active");
  const [bank, setBank] = useState("");
  const [band, setBand] = useState<RiskBand | "">("");
  const [pattern, setPattern] = useState("");
  const [q, setQ] = useState("");

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const g of STATUS_GROUPS) c[g.id] = (data ?? []).filter((a) => !g.match.length || g.match.includes(a.status)).length;
    return c;
  }, [data]);

  const rows = useMemo(() => {
    const g = STATUS_GROUPS.find((s) => s.id === status)!;
    const ql = q.trim().toLowerCase();
    return (data ?? []).filter(
      (a) =>
        (!g.match.length || g.match.includes(a.status)) &&
        (!bank || a.bank_code === bank) &&
        (!band || a.risk_band === band) &&
        (!pattern || a.primary_typology === pattern) &&
        (!ql || a.account_id.includes(ql) || a.full_name.toLowerCase().includes(ql)),
    );
  }, [data, status, bank, band, pattern, q]);

  const patterns = useMemo(() => Array.from(new Set((data ?? []).map((a) => a.primary_typology))).sort(), [data]);
  const open = (a: Alert) => nav(`/account/${a.account_id}`);

  return (
    <>
      <PageHeader
        title="Alerts to review"
        question="Which accounts should the fraud team look at today, and why did the model raise each one?"
        help={[
          `The model scores every account; only the top ${meta?.alert_capacity ?? 40} new suspects become alerts each day, matching what the team can review.`,
          "'Likelihood' is the model's estimated chance the account is a mule. Critical means 85% or more.",
          "'Main reasons' are the strongest pieces of evidence, written in plain language.",
          "Click a row to open the account, see the full evidence and record a decision.",
        ]}
      />

      <div className="mb-3 flex flex-wrap gap-1.5">
        {STATUS_GROUPS.map((g) => (
          <button
            key={g.id}
            onClick={() => setStatus(g.id)}
            className={clsx(
              "inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm transition",
              status === g.id
                ? "border-navy-900 bg-navy-900 text-white dark:border-brand-500 dark:bg-brand-500"
                : "border-line bg-surface text-ink-2 hover:border-navy-300",
            )}
          >
            {g.label}
            <span className={clsx("num rounded-full px-1.5 text-[11px]", status === g.id ? "bg-white/20" : "bg-surface-2")}>
              {counts[g.id] ?? 0}
            </span>
          </button>
        ))}
      </div>

      <Card bodyClass="p-0 sm:p-0">
        <div className="flex flex-col gap-2 border-b border-line p-3 sm:flex-row sm:flex-wrap sm:items-center sm:p-4">
          <div className="relative sm:w-64">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
            <input className="input pl-9" placeholder="Filter by account or name" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <div className="flex items-center gap-2 text-ink-3">
            <Filter className="hidden size-4 sm:block" />
          </div>
          <div className="grid grid-cols-1 gap-2 sm:flex sm:flex-wrap">
            <select className="input sm:w-auto" value={bank} onChange={(e) => setBank(e.target.value)} aria-label="Bank">
              <option value="">All banks</option>
              {Object.entries(meta?.banks ?? {}).map(([c, n]) => (
                <option key={c} value={c}>
                  {n}
                </option>
              ))}
            </select>
            <select className="input sm:w-auto" value={band} onChange={(e) => setBand(e.target.value as RiskBand | "")} aria-label="Risk level">
              <option value="">All risk levels</option>
              <option value="CRITICAL">Critical</option>
              <option value="HIGH">High</option>
              <option value="MEDIUM">Medium</option>
            </select>
            <select className="input sm:w-auto sm:max-w-72" value={pattern} onChange={(e) => setPattern(e.target.value)} aria-label="Pattern">
              <option value="">All mule patterns</option>
              {patterns.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </div>
          <div className="text-xs text-ink-3 sm:ml-auto">
            {rows.length} of {data?.length ?? 0} alerts · highest likelihood first
          </div>
        </div>

        {error && (
          <div className="p-4">
            <ErrorState error={error} />
          </div>
        )}
        {isLoading && <Loading />}
        {!isLoading && rows.length === 0 && (
          <Empty icon={<Inbox className="size-8" />} title="No alerts match these filters">
            Try a different status or clear the filters.
          </Empty>
        )}

        {rows.length > 0 && (
          <>
            {/* desktop table */}
            <div className="hidden overflow-x-auto lg:block">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-ink-3">
                    <th className="px-4 py-2.5 font-medium">Account</th>
                    <th className="px-3 py-2.5 font-medium">Bank</th>
                    <th className="px-3 py-2.5 font-medium">
                      <span className="inline-flex items-center gap-1">
                        Likelihood <InfoTip text="The model's estimated probability that this account is being used as a money mule." />
                      </span>
                    </th>
                    <th className="px-3 py-2.5 font-medium">Main reasons</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    {reveal && <th className="px-3 py-2.5 font-medium">Answer key</th>}
                    <th className="w-8" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((a) => (
                    <tr key={a.alert_id} onClick={() => open(a)} className="cursor-pointer align-top hover:bg-surface-2">
                      <td className="px-4 py-3">
                        <div className="font-medium text-ink">{a.full_name}</div>
                        <div className="font-mono text-xs text-ink-3">{a.account_id}</div>
                        <div className="mt-0.5 text-xs text-ink-3">
                          {a.occupation} · {a.kyc_type.replace(/_/g, " ")}
                        </div>
                      </td>
                      <td className="px-3 py-3">
                        <BankBadge code={a.bank_code} name={a.bank_name} />
                      </td>
                      <td className="px-3 py-3">
                        <div className="flex flex-col gap-1.5">
                          <RiskPill band={a.risk_band} />
                          <ProbBar p={a.mule_probability} band={a.risk_band} />
                        </div>
                      </td>
                      <td className="max-w-md px-3 py-3">
                        <div className="mb-1 text-xs font-medium text-ink">{a.primary_typology}</div>
                        <ul className="space-y-0.5 text-xs text-ink-2">
                          {a.reasons.slice(0, 2).map((r) => (
                            <li key={r} className="flex gap-1.5">
                              <span className="mt-1.5 size-1 shrink-0 rounded-full bg-ink-3" />
                              {r}
                            </li>
                          ))}
                        </ul>
                      </td>
                      <td className="px-3 py-3">
                        <StatusBadge status={a.status} />
                        <div className="mt-1 text-xs text-ink-3">{a.assigned_to ?? "Unassigned"}</div>
                        <div className="text-xs text-ink-3">{dateTime(a.created_ts)}</div>
                      </td>
                      {reveal && (
                        <td className="px-3 py-3 text-xs">
                          <span className={a.ground_truth === "Genuine customer" ? "text-risk-low" : "font-medium text-risk-critical"}>
                            {a.ground_truth === "Genuine customer" ? "Genuine" : `Mule · ${a.ground_truth}`}
                          </span>
                        </td>
                      )}
                      <td className="py-3 pr-3 text-ink-3">
                        <ChevronRight className="size-4" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* mobile / tablet cards */}
            <ul className="divide-y divide-line lg:hidden">
              {rows.map((a) => (
                <li key={a.alert_id}>
                  <button onClick={() => open(a)} className="w-full px-4 py-3 text-left hover:bg-surface-2">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="truncate font-medium text-ink">{a.full_name}</div>
                        <div className="font-mono text-xs text-ink-3">{a.account_id}</div>
                      </div>
                      <RiskPill band={a.risk_band} />
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-3">
                      <BankBadge code={a.bank_code} compact />
                      <ProbBar p={a.mule_probability} band={a.risk_band} />
                      <StatusBadge status={a.status} />
                    </div>
                    <div className="mt-2 text-xs text-ink-2">{a.reasons[0]}</div>
                    {reveal && a.ground_truth && (
                      <div className="mt-1 text-xs text-ink-3">Answer key: {a.ground_truth}</div>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </Card>
      <p className="mt-3 text-xs text-ink-3">
        Statuses: {Object.values(STATUS_LABEL).join(" → ")}. Decisions are written back to the lakehouse and become
        training labels.
      </p>
    </>
  );
}

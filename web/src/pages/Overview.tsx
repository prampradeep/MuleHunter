import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BellRing,
  Brain,
  Building2,
  Eye,
  FileWarning,
  MessageCircleQuestion,
  Route as RouteIcon,
  ShieldAlert,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BankBadge, Callout, Card, ErrorState, Kpi, PageHeader, ProbBar, RiskPill, Skeleton } from "../components/ui";
import { api, type Overview } from "../lib/api";
import { BAND_HEX, category, date, inr, num, PALETTE, pct } from "../lib/format";
import { useSettings } from "../lib/settings";

const STEPS = [
  { icon: Brain, title: "Detect", text: "Every account in all five banks is scored nightly for mule behaviour." },
  { icon: MessageCircleQuestion, title: "Explain", text: "Each score comes with plain-language reasons an investigator can verify." },
  { icon: RouteIcon, title: "Trace", text: "From a victim's complaint, follow the money across banks in minutes." },
  { icon: ShieldAlert, title: "Act", text: "Lien, freeze or clear accounts; every decision teaches the next model." },
];

export default function OverviewPage() {
  const { reveal } = useSettings();
  const { data, error, isLoading } = useQuery({
    queryKey: ["overview", reveal],
    queryFn: () => api.get<Overview>(`/overview?reveal=${reveal}`),
  });

  const trend = useMemo(() => {
    if (!data?.complaints_daily) return { rows: [], cats: [] as string[] };
    const cats = Array.from(new Set(data.complaints_daily.map((r) => r.fraud_category)));
    const byDay = new Map<string, Record<string, number | string>>();
    for (const r of data.complaints_daily) {
      const d = r.day.slice(0, 10);
      const row = byDay.get(d) ?? { day: d };
      row[r.fraud_category] = ((row[r.fraud_category] as number) ?? 0) + r.complaints;
      byDay.set(d, row);
    }
    // weekly buckets read better than noisy daily counts
    const weekly = new Map<string, Record<string, number | string>>();
    for (const [d, row] of [...byDay.entries()].sort()) {
      const dt = new Date(d);
      dt.setDate(dt.getDate() - dt.getDay());
      const w = dt.toISOString().slice(0, 10);
      const acc = weekly.get(w) ?? { day: w };
      for (const c of cats) acc[c] = ((acc[c] as number) ?? 0) + ((row[c] as number) ?? 0);
      weekly.set(w, acc);
    }
    return { rows: [...weekly.values()], cats };
  }, [data]);

  if (error) return <ErrorState error={error} />;
  const k = data?.kpis;
  const d = data?.discovery;

  return (
    <>
      <PageHeader
        title="Overview"
        question="Where does the five-bank consortium stand today: how much fraud is being reported, how many mule accounts are suspected, and where is the money going?"
        help={[
          "The four tiles at the top are today's headline numbers across all member banks.",
          "'Not yet reported' counts accounts the model rates high-risk that no victim or bank has flagged so far. These are the early catches.",
          "Use the risk-by-bank chart to see where the investigation workload sits.",
          "'Why accounts are risky' shows which behaviours drive the risk, e.g. shared phones or money moving straight out.",
          "Cash-out cities show where suspected mules withdraw victims' money as cash.",
          "Click any alert to open the full investigation view.",
        ]}
        actions={
          <Link to="/alerts" className="btn-primary">
            Review alerts <ArrowRight className="size-4" />
          </Link>
        }
      />

      <div className="mb-5 grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-4">
        {STEPS.map((s, i) => (
          <div key={s.title} className="flex items-start gap-3 rounded-xl border border-line bg-surface-2 p-3">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-brand-400 dark:bg-navy-800">
              <s.icon className="size-4" />
            </div>
            <div className="min-w-0">
              <div className="text-sm font-semibold text-ink">
                <span className="mr-1 text-ink-3">{i + 1}.</span>
                {s.title}
              </div>
              <div className="hidden text-xs text-ink-2 sm:block">{s.text}</div>
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {isLoading || !k ? (
          [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[92px]" />)
        ) : (
          <>
            <Kpi
              icon={<Building2 className="size-5" />}
              label="Accounts monitored"
              value={num(k.accounts)}
              sub={`${num(k.transactions)} transactions across 5 banks`}
              hint="Every account at every member bank is scored, not just ones a customer complained about."
            />
            <Kpi
              icon={<FileWarning className="size-5" />}
              tone="risk"
              label="Victim complaints"
              value={num(k.complaints)}
              sub={`${inr(k.reported_loss)} reported lost · 1930 / NCRP`}
              hint="Cyber-fraud complaints from the national 1930 helpline and the NCRP portal, matched to consortium accounts."
            />
            <Kpi
              icon={<BellRing className="size-5" />}
              tone="brand"
              label="Alerts awaiting a decision"
              value={num(k.open_alerts)}
              sub="Sized to the team's daily review capacity"
              hint="The model ranks every account; only as many alerts are raised as investigators can review in a day."
            />
            <Kpi
              icon={<UserCheck className="size-5" />}
              tone="good"
              label="Confirmed mule accounts"
              value={num(k.confirmed)}
              sub={`${num(k.closed_mule)} confirmed · ${num(k.closed_fp)} cleared by investigators`}
              hint="Accounts confirmed as mules by investigation, police request or investigator decision. They train the next model."
            />
          </>
        )}
      </div>

      {data?.score_date == null && !isLoading && (
        <div className="mt-4">
          <Callout tone="warn">No model scores yet. Run the scoring job (notebook 08) to populate alerts.</Callout>
        </div>
      )}

      {d && (
        <div className="mt-4 overflow-hidden rounded-xl border border-navy-800 bg-navy-900 text-white shadow-card dark:bg-navy-950">
          <div className="grid gap-4 p-5 md:grid-cols-[1.4fr_1fr] md:items-center">
            <div>
              <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-brand-400">
                <Sparkles className="size-4" /> Early detection
              </div>
              <div className="mt-2 text-lg font-semibold leading-snug sm:text-xl">
                The model rates <span className="text-brand-400">{num(d.high_risk)} accounts</span> as high-risk.{" "}
                <span className="text-brand-400">{num(d.not_yet_confirmed)}</span> of them have not been reported by any
                victim or bank yet.
              </div>
              <p className="mt-2 text-sm text-navy-200">
                Finding these before the next victim's money lands is the point of the consortium. No single bank can see
                the cross-bank patterns that give them away.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="rounded-lg bg-white/5 p-3">
                <div className="text-xs text-navy-300">Already known mules scored high</div>
                <div className="num mt-1 text-2xl font-semibold">{num(d.already_confirmed)}</div>
                <div className="text-xs text-navy-300">the model agrees with past findings</div>
              </div>
              <div className="rounded-lg bg-white/5 p-3">
                {reveal && d.true_mules_in_new != null ? (
                  <>
                    <div className="text-xs text-navy-300">Unreported suspects that really are mules</div>
                    <div className="num mt-1 text-2xl font-semibold text-brand-400">
                      {pct(d.not_yet_confirmed ? d.true_mules_in_new / d.not_yet_confirmed : 0)}
                    </div>
                    <div className="text-xs text-navy-300">
                      {d.true_mules_in_new} of {d.hidden_total} hidden mules found
                    </div>
                  </>
                ) : (
                  <>
                    <div className="flex items-center gap-1 text-xs text-navy-300">
                      <Eye className="size-3.5" /> Answer key
                    </div>
                    <div className="mt-1 text-sm text-navy-200">
                      Turn on <b>Demo → answer key</b> to see how many unreported suspects are real mules.
                    </div>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="mt-4 grid gap-4 xl:grid-cols-[1.25fr_1fr]">
        <Card
          title="Suspected mule accounts by bank"
          subtitle="High-risk accounts per member bank, split by severity. Low-risk accounts are not shown."
        >
          {data?.bands_by_bank ? (
            <div className="h-72">
              <ResponsiveContainer>
                <BarChart data={data.bands_by_bank} margin={{ left: -16, right: 8, top: 8 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="bank_name" tickLine={false} axisLine={false} interval={0} tick={{ fontSize: 11 }}
                    tickFormatter={(v: string) => v.split(" ")[0]} />
                  <YAxis tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip cursor={{ fill: "var(--surface-2)" }} />
                  <Legend iconType="circle" iconSize={8} />
                  <Bar dataKey="CRITICAL" name="Critical" stackId="a" fill={BAND_HEX.CRITICAL} />
                  <Bar dataKey="HIGH" name="High" stackId="a" fill={BAND_HEX.HIGH} />
                  <Bar dataKey="MEDIUM" name="Medium" stackId="a" fill={BAND_HEX.MEDIUM} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <Skeleton className="h-72" />
          )}
        </Card>

        <Card title="Why accounts are risky" subtitle="Share of the model's evidence, across all high-risk accounts, by type of mule behaviour.">
          {data?.pattern_mix ? (
            <ul className="space-y-3">
              {data.pattern_mix.slice(0, 7).map((p, i) => (
                <li key={p.code}>
                  <div className="flex items-baseline justify-between gap-3 text-sm">
                    <span className="truncate text-ink">{p.label}</span>
                    <span className="num shrink-0 text-xs font-medium text-ink-2">{pct(p.share)}</span>
                  </div>
                  <div className="mt-1 h-2 overflow-hidden rounded-full bg-surface-2">
                    <div
                      className="h-full rounded-full"
                      style={{ width: `${Math.max(p.share * 100, 1.5)}%`, background: i === 0 ? "#f96702" : "#365b80" }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Skeleton className="h-64" />
          )}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card title="Victim complaints per week" subtitle="1930 / NCRP complaints by type of scam" className="xl:col-span-2">
          {trend.rows.length ? (
            <div className="h-64">
              <ResponsiveContainer>
                <AreaChart data={trend.rows} margin={{ left: -16, right: 8, top: 8 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="day" tickLine={false} axisLine={false} tickFormatter={(v: string) => date(v).slice(0, 6)} />
                  <YAxis tickLine={false} axisLine={false} allowDecimals={false} />
                  <Tooltip labelFormatter={(v) => `Week of ${date(String(v))}`} />
                  <Legend iconType="circle" iconSize={8} formatter={(v: string) => category(v)} />
                  {trend.cats.map((c, i) => (
                    <Area key={c} type="monotone" dataKey={c} name={c} stackId="1" stroke={PALETTE[i % PALETTE.length]}
                      fill={PALETTE[i % PALETTE.length]} fillOpacity={0.75} />
                  ))}
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <Skeleton className="h-64" />
          )}
        </Card>
        <Card title="Where victims' money is withdrawn" subtitle="ATM cash withdrawals by high-risk accounts">
          {data?.cash_out_cities ? (
            <ul className="space-y-2.5">
              {data.cash_out_cities.slice(0, 7).map((c) => {
                const max = data.cash_out_cities![0].cash || 1;
                return (
                  <li key={c.city} className="text-sm">
                    <div className="flex justify-between gap-2">
                      <span className="text-ink">{c.city}</span>
                      <span className="num text-xs text-ink-2">
                        {inr(c.cash)} · {c.withdrawals}×
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 rounded-full bg-surface-2">
                      <div className="h-full rounded-full bg-risk-high" style={{ width: `${(c.cash / max) * 100}%` }} />
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <Skeleton className="h-64" />
          )}
        </Card>
      </div>

      {data?.top_alerts && data.top_alerts.length > 0 && (
        <Card
          className="mt-4"
          title="Highest-priority alerts"
          subtitle="Start here: the accounts the model is most confident about"
          action={
            <Link to="/alerts" className="btn-ghost text-sm">
              All alerts <ArrowRight className="size-4" />
            </Link>
          }
          bodyClass="p-0 sm:p-0"
        >
          <ul className="divide-y divide-line">
            {data.top_alerts.map((a) => (
              <li key={a.alert_id}>
                <Link to={`/account/${a.account_id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 hover:bg-surface-2 sm:px-5">
                  <span className="font-mono text-sm text-ink">{a.account_id}</span>
                  <BankBadge code={a.bank_code} compact />
                  <span className="min-w-0 flex-1 truncate text-sm text-ink-2">{a.primary_typology}</span>
                  <ProbBar p={a.mule_probability} band={a.risk_band} />
                  <RiskPill band={a.risk_band} />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Activity, BadgeCheck, CheckCircle2, Database, FileClock, Layers, ListChecks, Search, ShieldCheck, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Callout, Card, ErrorState, Kpi, Loading, PageHeader, Segmented, Tabs } from "../components/ui";
import { api, type AuditRow, type Drift, type Lineage, type Meta, type RegistryFeature } from "../lib/api";
import { date, dateTime, num, pct } from "../lib/format";
import { GROUP_LABEL, TYPOLOGY_EXPLAIN } from "../lib/typologies";

type Tab = "signals" | "quality" | "drift" | "model";

export default function TrustPage() {
  const [tab, setTab] = useState<Tab>("signals");
  const { data: meta } = useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/meta") });
  const reg = useQuery({ queryKey: ["registry"], queryFn: () => api.get<{ features: RegistryFeature[]; groups: Record<string, string> }>("/trust/registry") });
  const lin = useQuery({ queryKey: ["lineage"], queryFn: () => api.get<Lineage[]>("/trust/lineage") });
  const audit = useQuery({ queryKey: ["audit"], queryFn: () => api.get<AuditRow[]>("/trust/audit") });
  const m = audit.data?.[0];
  const snapshots = new Set(lin.data?.map((l) => l.as_of_date)).size;
  const failed = lin.data?.filter((l) => l.dq_status !== "PASSED").length ?? 0;

  return (
    <>
      <PageHeader
        title="Data & model trust"
        question="Can we rely on what the model tells us? Which signals does it use, is the data fresh and clean, and can we prove what any past decision was based on?"
        help={[
          "Signals: every piece of evidence the model may use, defined once and documented. The same text appears in the reasons on each alert.",
          "Data quality: each weekly refresh is a versioned snapshot that must pass quality checks before the model can use it.",
          "Drift: tells you when customer behaviour has changed enough that the model may need retraining.",
          "Model record: which model version is live, how well it performed, and exactly which data snapshots it was trained on. This is what auditors and model-risk teams ask for.",
        ]}
      />
      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi icon={<ListChecks className="size-5" />} label="Documented risk signals" value={reg.data ? num(reg.data.features.length) : "…"}
          sub={reg.data ? `${Object.keys(reg.data.groups).length} data domains · ${new Set(reg.data.features.map((f) => f.typology)).size} mule patterns` : undefined}
          hint="Each signal has a definition, owner, data type and the plain-language sentence used in alerts." />
        <Kpi icon={<Layers className="size-5" />} tone="brand" label="Weekly data snapshots" value={snapshots || "…"}
          sub="versioned on Apache Iceberg, rebuildable any time" hint="Every refresh of the signals is kept as a snapshot, so past model decisions can be reproduced exactly." />
        <Kpi icon={failed ? <XCircle className="size-5" /> : <BadgeCheck className="size-5" />} tone={failed ? "risk" : "good"} label="Quality checks"
          value={lin.data ? (failed ? `${failed} failed` : "All passed") : "…"} sub={lin.data ? `${lin.data.length} refreshes checked` : undefined}
          hint="Checks for missing values and row-count drops. A failed refresh is never published to the model." />
        <Kpi icon={<ShieldCheck className="size-5" />} label="Live model" value={m ? m.model_version : "…"}
          sub={m ? `${pct(m.metrics.precision_at_k)} of top-${m.metrics.alert_k} test alerts were mules` : undefined}
          hint="Precision at capacity: of the alerts the team would review each day, how many were real mules in testing." />
      </div>

      <Tabs<Tab>
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "signals", label: "Signals", icon: <ListChecks className="size-4" /> },
          { id: "quality", label: "Data quality", icon: <Database className="size-4" /> },
          { id: "drift", label: "Drift", icon: <Activity className="size-4" /> },
          { id: "model", label: "Model record", icon: <FileClock className="size-4" /> },
        ]}
      />
      <div className="mt-4">
        {tab === "signals" && (reg.data ? <Signals features={reg.data.features} groups={reg.data.groups} local={meta?.mode === "local"} /> : reg.error ? <ErrorState error={reg.error} /> : <Loading />)}
        {tab === "quality" && (lin.data ? <Quality rows={lin.data} /> : <Loading />)}
        {tab === "drift" && <DriftView />}
        {tab === "model" && (audit.data ? <ModelRecord rows={audit.data} /> : <Loading />)}
      </div>
    </>
  );
}

function example(tpl: string) {
  return tpl
    .replace(/\{v:,\.0f\}/g, "45,000")
    .replace(/\{v:\.0%\}/g, "92%")
    .replace(/\{v:\.0f\}/g, "9")
    .replace(/\{v:\.1f\}/g, "3.4")
    .replace(/\{v:\.2f\}/g, "0.41")
    .replace(/Rs /g, "₹");
}

function Signals({ features, groups, local }: { features: RegistryFeature[]; groups: Record<string, string>; local: boolean }) {
  const [q, setQ] = useState("");
  const [g, setG] = useState("all");
  const list = features.filter(
    (f) =>
      (g === "all" || f.feature_group === g) &&
      (!q || `${f.description} ${f.reason_template} ${f.typology_label} ${f.feature_name}`.toLowerCase().includes(q.toLowerCase())),
  );
  const byGroup = Object.keys(groups).filter((k) => g === "all" || k === g);
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
          <input className="input pl-9" placeholder="Search signals" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="overflow-x-auto">
          <Segmented options={[{ id: "all", label: "All" }, ...Object.keys(groups).map((k) => ({ id: k, label: GROUP_LABEL[k] ?? k }))]} value={g} onChange={setG} />
        </div>
      </div>
      {local && (
        <Callout>Local demo mode computes the signals marked <b>live</b> on your laptop. On Cloudera all {features.length} are materialised by Trino into Iceberg.</Callout>
      )}
      {byGroup.map((grp) => {
        const items = list.filter((f) => f.feature_group === grp);
        if (!items.length) return null;
        return (
          <Card key={grp} title={GROUP_LABEL[grp] ?? grp} subtitle={groups[grp]} bodyClass="p-0 sm:p-0">
            <ul className="divide-y divide-line">
              {items.map((f) => (
                <li key={f.feature_name} className="grid gap-1 px-4 py-3 sm:grid-cols-[1.2fr_1.3fr_auto] sm:items-center sm:gap-4 sm:px-5">
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-ink">{f.description}</div>
                    <div className="font-mono text-[11px] text-ink-3">{f.feature_name}</div>
                  </div>
                  <div className="text-sm text-ink-2">
                    <span className="text-xs text-ink-3">Shown to investigators as: </span>"{example(f.reason_template)}"
                  </div>
                  <div className="flex items-center gap-2 sm:justify-end">
                    <span className="rounded-md bg-surface-2 px-2 py-0.5 text-[11px] text-ink-2">{TYPOLOGY_EXPLAIN[f.typology]?.label ?? f.typology_label}</span>
                    {local && f.computed_locally && <span className="rounded-md bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">live</span>}
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        );
      })}
    </div>
  );
}

function Quality({ rows }: { rows: Lineage[] }) {
  const groups = Array.from(new Set(rows.map((r) => r.feature_group)));
  const dates = Array.from(new Set(rows.map((r) => r.as_of_date))).sort();
  const cell = new Map(rows.map((r) => [`${r.feature_group}|${r.as_of_date}`, r]));
  const latest = rows.reduce((a, b) => (a.materialized_at > b.materialized_at ? a : b), rows[0]);
  return (
    <div className="space-y-4">
      <Callout icon={<Layers className="mt-0.5 size-4 shrink-0" />}>
        Each square is one weekly refresh of a signal group. It is written as a new <b>Apache Iceberg snapshot</b> using
        write-audit-publish: the data is checked first and only published if it passes. Last refresh: {dateTime(latest?.materialized_at)}.
      </Callout>
      <Card title="Refresh calendar" subtitle="Green = published after passing checks · red = blocked by a quality check" bodyClass="overflow-x-auto">
        <table className="text-sm">
          <thead>
            <tr>
              <th className="pr-4 text-left text-xs font-medium text-ink-3" />
              {dates.map((d) => (
                <th key={d} className="px-1 pb-2 text-center text-[11px] font-medium text-ink-3">{date(d).slice(0, 6)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g}>
                <td className="whitespace-nowrap py-1 pr-4 text-ink-2">{GROUP_LABEL[g] ?? g}</td>
                {dates.map((d) => {
                  const r = cell.get(`${g}|${d}`);
                  return (
                    <td key={d} className="px-1 py-1 text-center">
                      {r ? (
                        <span title={`${num(r.row_count)} accounts · snapshot ${r.snapshot_id} · ${r.dq_status}`}
                          className={clsx("inline-flex size-8 items-center justify-center rounded-md", r.dq_status === "PASSED" ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300" : "bg-rose-100 text-rose-700")}>
                          {r.dq_status === "PASSED" ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />}
                        </span>
                      ) : (
                        <span className="inline-block size-8 rounded-md bg-surface-2" />
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function DriftView() {
  const [group, setGroup] = useState("txn_behaviour");
  const [a, setA] = useState<string>();
  const [b, setB] = useState<string>();
  const { data, isLoading } = useQuery({
    queryKey: ["drift", group, a, b],
    queryFn: () => api.get<Drift>(`/trust/drift?group=${group}${a ? `&a=${a}` : ""}${b ? `&b_=${b}` : ""}`),
  });
  const rows = useMemo(() => (data?.rows ?? []).slice(0, 15), [data]);
  const counts = { ALERT: 0, WARN: 0, OK: 0 } as Record<string, number>;
  data?.rows.forEach((r) => (counts[r.status] += 1));
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <label className="flex items-center gap-2 text-sm text-ink-2">
            Signal group
            <select className="input h-9 w-auto" value={group} onChange={(e) => { setGroup(e.target.value); setA(undefined); setB(undefined); }}>
              {Object.entries(GROUP_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm text-ink-2">
            Compare
            <select className="input h-9 w-auto" value={data?.a ?? ""} onChange={(e) => setA(e.target.value)}>
              {data?.dates.map((d) => <option key={d} value={d}>{date(d)}</option>)}
            </select>
            with
            <select className="input h-9 w-auto" value={data?.b ?? ""} onChange={(e) => setB(e.target.value)}>
              {data?.dates.map((d) => <option key={d} value={d}>{date(d)}</option>)}
            </select>
          </label>
          <div className="flex gap-2 text-xs lg:ml-auto">
            <span className="rounded-md bg-rose-50 px-2 py-1 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300">{counts.ALERT} shifted a lot</span>
            <span className="rounded-md bg-amber-50 px-2 py-1 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">{counts.WARN} shifted a little</span>
            <span className="rounded-md bg-emerald-50 px-2 py-1 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">{counts.OK} stable</span>
          </div>
        </div>
      </Card>
      <Callout>
        Drift compares how a signal was distributed across all accounts on two dates (Population Stability Index). Below{" "}
        {data?.thresholds?.warn ?? 0.1} is stable; above {data?.thresholds?.alert ?? 0.25} means behaviour changed enough to
        consider retraining the model.
      </Callout>
      <Card title="Most-changed signals">
        {isLoading ? (
          <Loading />
        ) : (
          <div style={{ height: Math.max(rows.length * 30 + 40, 200) }}>
            <ResponsiveContainer>
              <BarChart data={rows} layout="vertical" margin={{ left: 8, right: 24 }}>
                <CartesianGrid horizontal={false} />
                <XAxis type="number" tickLine={false} axisLine={false} />
                <YAxis type="category" dataKey="description" width={260} tickLine={false} axisLine={false} tick={{ fontSize: 12 }} />
                <Tooltip formatter={(v) => Number(v).toFixed(3)} />
                <ReferenceLine x={data?.thresholds?.warn ?? 0.1} stroke="#d97706" strokeDasharray="4 4" />
                <ReferenceLine x={data?.thresholds?.alert ?? 0.25} stroke="#be123c" strokeDasharray="4 4" />
                <Bar dataKey="psi" name="Drift (PSI)" radius={[0, 4, 4, 0]}>
                  {rows.map((r) => <Cell key={r.feature} fill={r.status === "ALERT" ? "#be123c" : r.status === "WARN" ? "#d97706" : "#059669"} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
    </div>
  );
}

const METRIC_TEXT: Record<string, { label: string; text: (v: number, k?: number) => string }> = {
  precision_at_k: { label: "Hit rate of daily alerts", text: (v, k) => `${pct(v)} of the top ${k} alerts were real mules` },
  recall_at_k: { label: "Mules caught within capacity", text: (v, k) => `${pct(v)} of all mules were in the top ${k}` },
  recall_at_1pct_fpr: { label: "Mules caught at 1% false alarms", text: (v) => `${pct(v)} caught while flagging only 1% of genuine customers` },
  pr_auc: { label: "Precision-recall score (PR-AUC)", text: (v) => `${v.toFixed(3)} (1.0 is perfect; best for rare events like fraud)` },
  roc_auc: { label: "Ranking quality (ROC-AUC)", text: (v) => `${v.toFixed(3)}: how well mules are ranked above genuine accounts` },
};

function ModelRecord({ rows }: { rows: AuditRow[] }) {
  const m = rows[0];
  if (!m) return <Callout tone="warn">No model registered yet.</Callout>;
  return (
    <div className="grid gap-4 xl:grid-cols-[1.2fr_1fr]">
      <Card title={`Model ${m.model_name} · version ${m.model_version}`} subtitle={`Registered ${dateTime(m.registered_at)} by ${m.registered_by}`}>
        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(METRIC_TEXT).filter(([k]) => m.metrics?.[k] != null).map(([k, d]) => (
            <div key={k} className="rounded-xl border border-line p-3">
              <div className="text-xs text-ink-3">{d.label}</div>
              <div className="num mt-1 text-xl font-semibold text-ink">{k.endsWith("auc") ? m.metrics[k].toFixed(3) : pct(m.metrics[k])}</div>
              <div className="mt-0.5 text-xs text-ink-2">{d.text(m.metrics[k], m.metrics.alert_k)}</div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs text-ink-3">Measured on held-out data the model did not see during training (5-fold cross-validation).</p>
      </Card>
      <Card title="Exactly what it was trained on" subtitle="The proof an auditor or model-risk reviewer needs">
        <dl className="space-y-3 text-sm">
          <div>
            <dt className="label">Training set</dt>
            <dd className="font-mono text-ink">{m.training_set_id}</dd>
          </div>
          <div>
            <dt className="label">Pinned data snapshots</dt>
            <dd className="mt-1 space-y-1">
              {Object.entries(m.feature_snapshots ?? {}).map(([t, s]) => (
                <div key={t} className="flex justify-between gap-2 rounded-md bg-surface-2 px-2 py-1 font-mono text-xs">
                  <span className="truncate text-ink-2">{t}</span>
                  <span className="text-ink">{s}</span>
                </div>
              ))}
            </dd>
          </div>
          <div>
            <dt className="label">Protected by Iceberg tag</dt>
            <dd className="font-mono text-ink">{m.iceberg_tag}</dd>
            <dd className="text-xs text-ink-3">Tagged snapshots survive clean-up, so the training data can be rebuilt years later.</dd>
          </div>
          <div>
            <dt className="label">Signals used</dt>
            <dd className="text-ink">{m.feature_list?.length ?? 0} signals</dd>
          </div>
          <div>
            <dt className="label">Experiment run</dt>
            <dd className="font-mono text-ink">{m.mlflow_run_id}</dd>
          </div>
        </dl>
      </Card>
    </div>
  );
}

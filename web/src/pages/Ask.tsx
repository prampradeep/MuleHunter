import { useMutation, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronDown, Code2, MessageSquareText, Send, ShieldCheck, Sparkles } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Callout, Card, ErrorState, Loading, PageHeader } from "../components/ui";
import { api, type AskResult } from "../lib/api";
import { inr, titleCase } from "../lib/format";

interface CatalogItem {
  id: string;
  question: string;
  why: string;
}

export default function AskPage() {
  const { data: cat } = useQuery({ queryKey: ["ask-catalog"], queryFn: () => api.get<{ llm: boolean; questions: CatalogItem[] }>("/ask/catalog") });
  const [text, setText] = useState("");
  const [showSql, setShowSql] = useState(false);
  const ask = useMutation({ mutationFn: (body: { question?: string; catalog_id?: string }) => api.post<AskResult>("/ask", body) });
  const r = ask.data;

  return (
    <>
      <PageHeader
        title="Ask the data"
        question="Answer questions about accounts, alerts and complaints across the consortium without writing SQL."
        help={[
          "Pick a prepared question, or type your own if an LLM is connected.",
          "The generated query is always shown so analysts can check it. Only read-only queries are allowed to run.",
          "Queries run with your own data permissions, so masking and bank-level access rules still apply.",
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Card title="Prepared business questions" subtitle="Reviewed queries that work without an LLM" bodyClass="p-0 sm:p-0">
            <ul className="divide-y divide-line">
              {(cat?.questions ?? []).map((q) => (
                <li key={q.id}>
                  <button
                    onClick={() => { setText(q.question); ask.mutate({ catalog_id: q.id }); }}
                    className={clsx("w-full px-4 py-3 text-left hover:bg-surface-2", r?.question === q.question && "bg-brand-50/60 dark:bg-brand-900/20")}
                  >
                    <div className="text-sm font-medium text-ink">{q.question}</div>
                    <div className="mt-0.5 text-xs text-ink-3">{q.why}</div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>

        <div className="min-w-0 space-y-4">
          <Card>
            <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) ask.mutate({ question: text }); }}>
              <div className="relative flex-1">
                <MessageSquareText className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
                <input className="input h-11 pl-9" placeholder="e.g. Which phones are used by accounts at more than one bank?" value={text} onChange={(e) => setText(e.target.value)} />
              </div>
              <button className="btn-primary h-11" disabled={ask.isPending || !text.trim()}>
                <Send className="size-4" /> Ask
              </button>
            </form>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-3">
              {cat?.llm ? (
                <span className="inline-flex items-center gap-1 text-risk-low"><Sparkles className="size-3.5" />LLM connected: free-form questions enabled</span>
              ) : (
                <span>No LLM connected: typed questions are matched to the prepared list. Set LLM_BASE_URL and LLM_MODEL to enable free-form questions.</span>
              )}
              <span className="inline-flex items-center gap-1"><ShieldCheck className="size-3.5" />read-only</span>
            </div>
          </Card>

          {ask.isPending && <Loading label="Running query…" />}
          {ask.error && <ErrorState error={ask.error} />}
          {r && !ask.isPending && (
            <>
              {!r.ok && <Callout tone="warn">{r.message}</Callout>}
              {r.sql && (
                <Card bodyClass="p-0 sm:p-0">
                  <button className="flex w-full items-center justify-between px-4 py-3 text-sm text-ink-2 sm:px-5" onClick={() => setShowSql(!showSql)}>
                    <span className="inline-flex items-center gap-2"><Code2 className="size-4" />
                      {r.source === "llm" ? "SQL written by the LLM" : "Reviewed SQL"} {r.blocked && "· blocked"}</span>
                    <ChevronDown className={clsx("size-4 transition", showSql && "rotate-180")} />
                  </button>
                  {showSql && <pre className="overflow-x-auto border-t border-line bg-surface-2 px-4 py-3 font-mono text-xs text-ink sm:px-5">{r.sql}</pre>}
                </Card>
              )}
              {r.ok && r.rows && <Result r={r} />}
            </>
          )}
          {!r && !ask.isPending && (
            <div className="card flex flex-col items-center gap-2 px-6 py-14 text-center text-sm text-ink-3">
              <MessageSquareText className="size-8" />
              Choose a question on the left or type your own.
            </div>
          )}
        </div>
      </div>
    </>
  );
}

function Result({ r }: { r: AskResult }) {
  const cols = r.columns ?? [];
  const rows = r.rows ?? [];
  const numeric = cols.filter((c) => rows.length && rows.every((x) => typeof x[c] === "number" || x[c] == null));
  const label = cols.find((c) => !numeric.includes(c));
  const metric = numeric.find((c) => !/id$/.test(c));
  const money = (c: string) => /amount|loss|cash|lost|received/.test(c);
  const fmt = (c: string, v: unknown) =>
    v == null ? "—" : typeof v === "number" ? (money(c) ? inr(v) : Number.isInteger(v) ? v.toLocaleString("en-IN") : v.toFixed(3)) : String(v).slice(0, 19).replace("T", " ");
  return (
    <>
      {label && metric && rows.length > 1 && (
        <Card title={r.question} subtitle={r.why ?? undefined}>
          <div style={{ height: Math.min(rows.length, 12) * 28 + 40 }}>
            <ResponsiveContainer>
              <BarChart data={rows.slice(0, 12)} layout="vertical" margin={{ left: 8, right: 24 }}>
                <CartesianGrid horizontal={false} />
                <XAxis type="number" tickLine={false} axisLine={false} tickFormatter={(v: number) => (money(metric) ? inr(v) : String(v))} />
                <YAxis type="category" dataKey={label} width={150} tickLine={false} axisLine={false} tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v) => fmt(metric, Number(v))} />
                <Bar dataKey={metric} name={titleCase(metric)} fill="#f96702" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}
      <Card title={`${r.total} row${r.total === 1 ? "" : "s"}`} bodyClass="p-0 sm:p-0">
        <div className="max-h-[480px] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-b border-line">
                {cols.map((c) => (
                  <th key={c} className={clsx("whitespace-nowrap px-4 py-2 text-xs font-medium text-ink-3", numeric.includes(c) ? "text-right" : "text-left")}>{titleCase(c)}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.map((row, i) => (
                <tr key={i}>
                  {cols.map((c) => (
                    <td key={c} className={clsx("whitespace-nowrap px-4 py-2", numeric.includes(c) ? "num text-right text-ink" : "text-ink-2", /account_id|device_id/.test(c) && "font-mono text-xs")}>
                      {fmt(c, row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

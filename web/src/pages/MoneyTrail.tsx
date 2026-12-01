import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  ArrowRight,
  Banknote,
  Bitcoin,
  CheckCircle2,
  ChevronDown,
  Clock,
  FileSearch,
  Globe2,
  ListOrdered,
  Lock,
  Pause,
  Play,
  Search,
  ShieldCheck,
  UserRound,
  Waypoints,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BankBadge, Callout, Card, ErrorState, InfoTip, Loading, PageHeader, RiskPill, Tabs } from "../components/ui";
import { api, type Complaint, type Trail, type TrailAccount } from "../lib/api";
import { BAND_HEX, category, dateTime, duration, inr, maskAcc, pct } from "../lib/format";
import { useSettings } from "../lib/settings";

const EXIT_STYLE: Record<string, { color: string; icon: ReactNode; short: string }> = {
  ATM_CASH_OUT: { color: "#be123c", icon: <Banknote className="size-4" />, short: "ATM cash" },
  CRYPTO_WALLET: { color: "#7c3aed", icon: <Bitcoin className="size-4" />, short: "Crypto / wallets" },
  EXTERNAL: { color: "#64748b", icon: <Globe2 className="size-4" />, short: "Outside consortium" },
};
const HELD_COLOR = "#059669";

export default function MoneyTrailPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: complaints, error } = useQuery({ queryKey: ["complaints"], queryFn: () => api.get<Complaint[]>("/complaints") });
  const selected = id ?? complaints?.[0]?.complaint_id;

  return (
    <>
      <PageHeader
        title="Follow the money"
        question="A victim reports a fraud on 1930. Where did their money go, how fast did it move, and how much can we still freeze?"
        help={[
          "Pick a victim complaint at the top. The largest losses are listed first.",
          "'Where the money is now' splits the stolen amount into money already gone and money still sitting in consortium accounts.",
          "The journey reads left to right: victim → accounts that received it → accounts it was passed on to → where it left the banking system. Thicker lines mean more money.",
          "Press play to replay the first hours after the fraud and see how quickly money spreads.",
          "Green amounts are still in the account and can be frozen. Use 'Freeze what's left' to place liens in one step.",
        ]}
      />
      {error && <ErrorState error={error} />}
      <ComplaintPicker complaints={complaints} selected={selected} onSelect={(c) => nav(`/money-trail/${c}`)} />
      {selected ? <TrailView id={selected} key={selected} /> : <Loading />}
    </>
  );
}

function ComplaintPicker({
  complaints,
  selected,
  onSelect,
}: {
  complaints?: Complaint[];
  selected?: string;
  onSelect: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const list = useMemo(() => {
    const s = q.toLowerCase();
    return (complaints ?? []).filter(
      (c) => !s || c.complaint_id.includes(s) || category(c.fraud_category).toLowerCase().includes(s) || c.victim_state.toLowerCase().includes(s),
    );
  }, [complaints, q]);
  const cur = complaints?.find((c) => c.complaint_id === selected);
  return (
    <div ref={ref} className="relative mb-4">
      <button
        onClick={() => setOpen(!open)}
        className="card flex w-full items-center gap-3 px-4 py-3 text-left transition hover:border-navy-300"
        aria-expanded={open}
      >
        <FileSearch className="size-5 shrink-0 text-brand-500" />
        <div className="min-w-0 flex-1">
          <div className="label">Victim complaint · {complaints?.length ?? 0} on file, largest losses first</div>
          {cur ? (
            <div className="mt-0.5 flex flex-wrap items-baseline gap-x-3 text-sm">
              <span className="font-semibold text-ink">{category(cur.fraud_category)}</span>
              <span className="num font-semibold text-ink">{inr(cur.amount_lost)}</span>
              <span className="text-ink-2">
                {cur.victim_state} · {cur.reporting_channel === "HELPLINE_1930" ? "1930 call" : "NCRP portal"} · reported {dateTime(cur.reported_ts)}
              </span>
            </div>
          ) : (
            <div className="text-sm text-ink-3">Loading complaints…</div>
          )}
        </div>
        <span className="hidden text-sm font-medium text-sky-brand sm:inline">Change</span>
        <ChevronDown className={clsx("size-4 shrink-0 text-ink-3 transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="absolute inset-x-0 top-full z-30 mt-1 overflow-hidden rounded-xl border border-line bg-surface shadow-pop">
          <div className="border-b border-line p-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
              <input autoFocus className="input h-9 pl-8" placeholder="Filter by scam type, state or complaint ID" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          </div>
          <ul className="grid max-h-[420px] overflow-y-auto sm:grid-cols-2 xl:grid-cols-3">
            {list.map((c) => (
              <li key={c.complaint_id}>
                <button
                  onClick={() => {
                    onSelect(c.complaint_id);
                    setOpen(false);
                  }}
                  className={clsx(
                    "w-full border-l-2 px-3 py-2.5 text-left transition",
                    c.complaint_id === selected ? "border-brand-500 bg-brand-50/60 dark:bg-brand-900/20" : "border-transparent hover:bg-surface-2",
                  )}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="truncate text-sm font-medium text-ink">{category(c.fraud_category)}</span>
                    <span className="num shrink-0 text-sm font-semibold text-ink">{inr(c.amount_lost)}</span>
                  </div>
                  <div className="mt-0.5 flex justify-between gap-2 text-xs text-ink-3">
                    <span className="truncate">
                      {c.victim_state} · {c.reporting_channel === "HELPLINE_1930" ? "1930 call" : "NCRP portal"}
                    </span>
                    <span className="shrink-0">{dateTime(c.reported_ts).slice(0, 6)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function TrailView({ id }: { id: string }) {
  const { data, error, isLoading } = useQuery({ queryKey: ["trail", id], queryFn: () => api.get<Trail>(`/trail/${id}`) });
  const [tab, setTab] = useState<"journey" | "steps">("journey");
  if (error) return <ErrorState error={error} />;
  if (isLoading || !data) return <Loading label="Tracing the money across five banks…" />;
  const c = data.complaint;
  const s = data.summary;
  const untraced = Math.max(s.reported - s.exited - s.held, 0);

  return (
    <div className="space-y-4">
      {/* 1. the story */}
      <div className="card overflow-hidden">
        <div className="bg-navy-900 p-5 text-white dark:bg-navy-950">
          <div className="text-xs font-medium uppercase tracking-wide text-brand-400">
            Complaint {c.id} · {c.channel === "HELPLINE_1930" ? "1930 helpline" : "NCRP portal"}
          </div>
          <div className="mt-2 text-lg font-semibold leading-snug sm:text-xl">
            A victim in {c.victim_state} lost <span className="text-brand-400">{inr(s.reported)}</span> to {category(c.category).toLowerCase()}.
            The money passed through <span className="text-brand-400">{s.accounts} accounts</span> at{" "}
            <span className="text-brand-400">{s.banks} banks</span>
            {s.minutes_to_first_exit != null && (
              <>
                , and the first rupees left the banking system after just{" "}
                <span className="text-brand-400">{duration(s.minutes_to_first_exit)}</span>
              </>
            )}
            .
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <Milestone icon={<UserRound className="size-4" />} label="Victim pays the fraudster" value={dateTime(c.first_fraud_payment)} sub={`from ${data.victim.bank_name}`} />
            <Milestone
              icon={<Waypoints className="size-4" />}
              label="Money starts leaving"
              value={s.minutes_to_first_exit != null ? `+${duration(s.minutes_to_first_exit)}` : "Not yet"}
              sub="cash, crypto or outside banks"
              hot
            />
            <Milestone icon={<Clock className="size-4" />} label="Victim reports it" value={`+${duration(c.minutes_to_report)}`} sub={dateTime(c.reported_at)} />
          </div>
        </div>

        {/* 2. where the money is now */}
        <div className="p-4 sm:p-5">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <div className="text-[15px] font-semibold text-ink">Where the {inr(s.reported)} is now</div>
              <div className="text-xs text-ink-3">Traced through up to 5 steps, following only money that arrived from this victim</div>
            </div>
            {s.held > 0 && (
              <a href="#freeze" className="btn-primary">
                <Lock className="size-4" /> Freeze {inr(s.held)} still in accounts
              </a>
            )}
          </div>
          <div className="mt-3 flex h-9 w-full overflow-hidden rounded-lg">
            <Seg value={s.held} total={s.reported} color={HELD_COLOR} label="Still in accounts" />
            {data.exits.map((e) => (
              <Seg key={e.kind} value={e.amount} total={s.reported} color={EXIT_STYLE[e.kind].color} label={EXIT_STYLE[e.kind].short} />
            ))}
            <Seg value={untraced} total={s.reported} color="var(--line)" label="Not traced" dark />
          </div>
          <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Legend color={HELD_COLOR} label="Still in consortium accounts" value={s.held} total={s.reported} hint="Can be frozen with a lien and returned to the victim." strong />
            {data.exits.map((e) => (
              <Legend key={e.kind} color={EXIT_STYLE[e.kind].color} label={e.label} value={e.amount} total={s.reported}
                hint={e.kind === "ATM_CASH_OUT" ? `Withdrawn in ${e.cities.join(", ") || "various cities"}` : undefined} />
            ))}
          </div>
        </div>
      </div>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "journey", label: "Money journey", icon: <Waypoints className="size-4" /> },
          { id: "steps", label: "Step-by-step", icon: <ListOrdered className="size-4" /> },
        ]}
      />
      {tab === "journey" ? <Journey data={data} /> : <Steps data={data} />}

      <FreezePanel data={data} />
    </div>
  );
}

function Milestone({ icon, label, value, sub, hot }: { icon: ReactNode; label: string; value: string; sub: string; hot?: boolean }) {
  return (
    <div className={clsx("rounded-lg p-3", hot ? "bg-brand-500/15 ring-1 ring-brand-500/40" : "bg-white/5")}>
      <div className="flex items-center gap-1.5 text-xs text-navy-200">
        {icon}
        {label}
      </div>
      <div className={clsx("num mt-1 text-base font-semibold", hot && "text-brand-400")}>{value}</div>
      <div className="text-[11px] text-navy-300">{sub}</div>
    </div>
  );
}

function Seg({ value, total, color, label, dark }: { value: number; total: number; color: string; label: string; dark?: boolean }) {
  const w = total ? (value / total) * 100 : 0;
  if (w < 0.5) return null;
  return (
    <div
      className={clsx("flex items-center justify-center overflow-hidden text-[11px] font-medium", dark ? "text-ink-3" : "text-white")}
      style={{ width: `${w}%`, background: color }}
      title={`${label}: ${inr(value)} (${pct(value / total)})`}
    >
      {w > 9 && <span className="truncate px-1">{pct(value / total)}</span>}
    </div>
  );
}

function Legend({ color, label, value, total, hint, strong }: { color: string; label: string; value: number; total: number; hint?: string; strong?: boolean }) {
  return (
    <div className={clsx("rounded-lg p-2.5", strong ? "bg-emerald-50 ring-1 ring-emerald-200 dark:bg-emerald-950/30 dark:ring-emerald-900" : "bg-surface-2")}>
      <div className="flex items-center gap-1.5 text-xs text-ink-2">
        <span className="size-2.5 shrink-0 rounded-sm" style={{ background: color }} />
        <span className="leading-tight">{label}</span>
        {hint && <InfoTip text={hint} />}
      </div>
      <div className="num mt-1 font-semibold text-ink">
        {inr(value)} <span className="text-xs font-normal text-ink-3">{pct(total ? value / total : 0)}</span>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ journey (layered flow) */
const CARD_H = 92;
const GAP_Y = 14;
const MAX_PER_COL = 6;

interface JNode {
  id: string;
  col: number;
  kind: "victim" | "account" | "more" | "exit";
  acc?: TrailAccount;
  label?: string;
  amount: number;
  minutes: number;
  count?: number;
  exitKind?: string;
  x: number;
  y: number;
}

function Journey({ data }: { data: Trail }) {
  const nav = useNavigate();
  const [focus, setFocus] = useState<string | null>(null);
  const maxMin = useMemo(() => Math.max(...data.events.map((e) => e.minutes), 1), [data]);
  const [t, setT] = useState(maxMin);
  const [playing, setPlaying] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const [avail, setAvail] = useState(1100);
  useEffect(() => {
    if (!box.current) return;
    const ro = new ResizeObserver(([e]) => setAvail(Math.floor(e.contentRect.width) - 40));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!playing) return;
    const step = maxMin / 120;
    const h = setInterval(() => {
      setT((v) => {
        if (v + step >= maxMin) {
          setPlaying(false);
          return maxMin;
        }
        return v + step;
      });
    }, 60);
    return () => clearInterval(h);
  }, [playing, maxMin]);

  const layout = useMemo(() => {
    const layers = Math.max(...data.accounts.map((a) => a.layer), 1);
    // fit all columns to the available width; below the minimum card width the diagram scrolls sideways
    const n = layers + 2;
    const GAP_X = n > 5 ? 30 : n > 4 ? 48 : 72;
    const COL_W = Math.round(Math.min(240, Math.max(150, (avail - (n - 1) * GAP_X) / n)));
    const cols: JNode[][] = [];
    cols[0] = [{ id: data.victim.id, col: 0, kind: "victim", amount: data.summary.reported, minutes: 0, x: 0, y: 0 }];
    const alias = new Map<string, string>();
    for (let l = 1; l <= layers; l++) {
      const accs = data.accounts.filter((a) => a.layer === l).sort((a, b) => b.received - a.received);
      // keep the picture readable: small amounts (< 1% of the loss) are grouped into one card per step
      const big = accs.filter((a) => a.received >= data.summary.reported * 0.01 || a.held >= data.summary.reported * 0.01);
      const shown = big.slice(0, MAX_PER_COL - (accs.length > big.length || big.length > MAX_PER_COL ? 1 : 0));
      const rest = accs.filter((a) => !shown.includes(a));
      cols[l] = shown.map((a) => ({ id: a.id, col: l, kind: "account" as const, acc: a, amount: a.received, minutes: a.minutes_after_fraud, x: 0, y: 0 }));
      if (rest.length) {
        const mid = `MORE:${l}`;
        rest.forEach((a) => alias.set(a.id, mid));
        cols[l].push({
          id: mid, col: l, kind: "more", label: `${rest.length} smaller account${rest.length > 1 ? "s" : ""}`, count: rest.length,
          amount: rest.reduce((s, a) => s + a.received, 0), minutes: Math.min(...rest.map((a) => a.minutes_after_fraud)), x: 0, y: 0,
        });
      }
    }
    const exitCol = layers + 1;
    cols[exitCol] = data.exits.map((e) => ({
      id: e.id, col: exitCol, kind: "exit" as const, label: e.label, exitKind: e.kind, amount: e.amount, minutes: e.first_minutes, count: e.count, x: 0, y: 0,
    }));
    const maxRows = Math.max(...cols.map((c) => c.length), 1);
    const height = maxRows * (CARD_H + GAP_Y) - GAP_Y;
    const nodes = new Map<string, JNode>();
    cols.forEach((col, ci) => {
      const h = col.length * (CARD_H + GAP_Y) - GAP_Y;
      col.forEach((n, i) => {
        n.x = ci * (COL_W + GAP_X);
        n.y = (height - h) / 2 + i * (CARD_H + GAP_Y);
        nodes.set(n.id, n);
      });
    });
    // aggregate flows onto displayed nodes, forward only
    const agg = new Map<string, { src: string; dst: string; amount: number; minutes: number; kind: string }>();
    for (const f of data.flows) {
      const s = alias.get(f.src) ?? f.src;
      const d = alias.get(f.dst) ?? f.dst;
      const sn = nodes.get(s);
      const dn = nodes.get(d);
      if (!sn || !dn || dn.col <= sn.col) continue;
      const k = `${s}>${d}`;
      const cur = agg.get(k) ?? { src: s, dst: d, amount: 0, minutes: f.first_minutes, kind: f.kind };
      cur.amount += f.amount;
      cur.minutes = Math.min(cur.minutes, f.first_minutes);
      agg.set(k, cur);
    }
    const flows = [...agg.values()];
    // sankey-style stacking of ribbon ends on each card
    const through = new Map<string, number>();
    for (const f of flows) {
      through.set(f.src, (through.get(f.src) ?? 0) + f.amount);
    }
    const maxThrough = Math.max(...through.values(), 1);
    const k = (CARD_H - 28) / maxThrough;
    const outOff = new Map<string, number>();
    const inOff = new Map<string, number>();
    const inTotal = new Map<string, number>();
    flows.forEach((f) => inTotal.set(f.dst, (inTotal.get(f.dst) ?? 0) + Math.max(f.amount * k, 1.5)));
    const ribbons = flows
      .sort((a, b) => nodes.get(a.dst)!.y - nodes.get(b.dst)!.y)
      .map((f) => {
        const sn = nodes.get(f.src)!;
        const dn = nodes.get(f.dst)!;
        const w = Math.max(f.amount * k, 1.5);
        const sTot = (through.get(f.src) ?? 0) * k;
        const so = outOff.get(f.src) ?? 0;
        outOff.set(f.src, so + w);
        const dTot = inTotal.get(f.dst) ?? w;
        const dOff = inOff.get(f.dst) ?? 0;
        inOff.set(f.dst, dOff + w);
        const y1 = sn.y + CARD_H / 2 - sTot / 2 + so + w / 2;
        const y2 = dn.y + CARD_H / 2 - Math.min(dTot, CARD_H - 12) / 2 + Math.min(dOff, CARD_H - 12) + w / 2;
        const x1 = sn.x + COL_W;
        const x2 = dn.x;
        const mx = (x1 + x2) / 2;
        return { ...f, w, d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}` };
      });
    return { cols, nodes, ribbons, width: (cols.length - 1) * (COL_W + GAP_X) + COL_W, height, exitCol, COL_W, GAP_X };
  }, [data, avail]);

  const related = useMemo(() => {
    if (!focus) return null;
    const set = new Set([focus]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const r of layout.ribbons) {
        const nodeDownstream = set.has(r.src) && layout.nodes.get(r.src)!.col >= (layout.nodes.get(focus)?.col ?? 0);
        const nodeUpstream = set.has(r.dst) && layout.nodes.get(r.dst)!.col <= (layout.nodes.get(focus)?.col ?? 0);
        if (nodeDownstream && !set.has(r.dst)) { set.add(r.dst); grew = true; }
        if (nodeUpstream && !set.has(r.src)) { set.add(r.src); grew = true; }
      }
    }
    return set;
  }, [focus, layout]);

  const reachedExited = data.events.filter((e) => e.minutes <= t && e.kind !== "ACCOUNT").reduce((s, e) => s + e.amount, 0);
  const reachedAccounts = data.accounts.filter((a) => a.minutes_after_fraud <= t).length;
  const headers = layout.cols.map((_, i) =>
    i === 0 ? "Victim" : i === layout.exitCol ? "Left the banking system" : i === 1 ? "Step 1 · from victim" : `Step ${i} · passed on`,
  );

  return (
    <Card bodyClass="p-0 sm:p-0">
      <div className="flex flex-col gap-3 border-b border-line p-4 lg:flex-row lg:items-center">
        <button className="btn-primary h-9 shrink-0" onClick={() => { if (t >= maxMin) setT(0); setPlaying(!playing); }}>
          {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
          {playing ? "Pause" : t >= maxMin ? "Replay" : "Play"}
        </button>
        <div className="min-w-0 flex-1">
          <input type="range" min={0} max={maxMin} step={maxMin / 400} value={t} onChange={(e) => { setPlaying(false); setT(Number(e.target.value)); }}
            className="w-full accent-[#f96702]" aria-label="Time after fraud" />
          <div className="flex justify-between text-[11px] text-ink-3">
            <span>Fraud payment</span>
            <span>+{duration(maxMin)}</span>
          </div>
        </div>
        <div className="shrink-0 rounded-lg bg-surface-2 px-3 py-2 text-sm lg:w-72">
          <div className="font-semibold text-ink">+{duration(t)} after the fraud</div>
          <div className="text-xs text-ink-2">
            Reached {reachedAccounts} accounts · <span className="text-risk-critical">{inr(reachedExited)} already gone</span>
          </div>
        </div>
      </div>

      <div ref={box} className="overflow-x-auto">
        <div className="relative p-5" style={{ width: layout.width + 40, minWidth: "100%" }}>
          <div className="relative mb-3 h-5" style={{ width: layout.width }}>
            {headers.map((h, i) => (
              <div key={i} className="label absolute truncate" style={{ left: i * (layout.COL_W + layout.GAP_X), width: layout.COL_W }} title={h}>
                {h}
              </div>
            ))}
          </div>
          <div className="relative" style={{ width: layout.width, height: layout.height }}>
            <svg className="absolute inset-0 overflow-visible" width={layout.width} height={layout.height} aria-hidden>
              {layout.ribbons.map((r) => {
                const visible = r.minutes <= t;
                const dim = related && !(related.has(r.src) && related.has(r.dst));
                const color = r.kind === "ACCOUNT" || r.kind === "VICTIM_PAYMENT" ? "#f96702" : EXIT_STYLE[r.kind]?.color ?? "#64748b";
                return (
                  <path key={`${r.src}>${r.dst}`} d={r.d} fill="none" stroke={color} strokeWidth={r.w}
                    strokeOpacity={!visible ? 0.06 : dim ? 0.08 : 0.38} className={clsx(visible && playing && "flow-animated")} >
                    <title>{`${inr(r.amount)} · first moved +${duration(r.minutes)}`}</title>
                  </path>
                );
              })}
            </svg>
            {[...layout.nodes.values()].map((n) => (
              <JourneyCard key={n.id} n={n} w={layout.COL_W} t={t} dim={!!related && !related.has(n.id)} focused={focus === n.id}
                onClick={() => setFocus(focus === n.id ? null : n.id)}
                onOpen={n.acc ? () => nav(`/account/${n.acc!.id}`) : undefined} victimBank={data.victim.bank_name} />
            ))}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-4 py-2.5 text-xs text-ink-3">
        <span className="sm:hidden">Swipe sideways to follow the full journey.</span>
        <span>Click a card to highlight its path; click again to clear.</span>
        <span className="flex items-center gap-1"><span className="h-1 w-5 rounded bg-brand-500/60" /> money moving between accounts</span>
        <span className="flex items-center gap-1"><span className="size-2.5 rounded-sm" style={{ background: HELD_COLOR }} /> still in the account</span>
      </div>
    </Card>
  );
}

function JourneyCard({ n, w, t, dim, focused, onClick, onOpen, victimBank }: {
  n: JNode; w: number; t: number; dim: boolean; focused: boolean; onClick: () => void; onOpen?: () => void; victimBank: string;
}) {
  const reached = n.minutes <= t;
  const base = "absolute rounded-xl border bg-surface p-2.5 text-left shadow-card transition";
  const style = { left: n.x, top: n.y, width: w, height: CARD_H };
  const fade = clsx(!reached && "opacity-25 grayscale", dim && "opacity-30");

  if (n.kind === "victim")
    return (
      <button onClick={onClick} style={style} className={clsx(base, "border-sky-brand/40", fade, focused && "ring-2 ring-sky-brand")}>
        <div className="flex items-center gap-1.5 text-xs font-medium text-sky-brand"><UserRound className="size-3.5" /> Victim</div>
        <div className="num mt-1 text-lg font-semibold text-ink">{inr(n.amount)}</div>
        <div className="truncate text-[11px] text-ink-3">paid from {victimBank}</div>
      </button>
    );
  if (n.kind === "exit") {
    const st = EXIT_STYLE[n.exitKind!];
    return (
      <button onClick={onClick} style={{ ...style, borderColor: st.color }} className={clsx(base, fade, focused && "ring-2")}>
        <div className="flex items-center gap-1.5 truncate text-xs font-medium" style={{ color: st.color }} title={n.label}>{st.icon}{st.short}</div>
        <div className="num mt-1 text-lg font-semibold text-ink">{inr(n.amount)}</div>
        <div className="truncate text-[11px] text-ink-3">{n.count}× · from +{duration(n.minutes)}</div>
      </button>
    );
  }
  if (n.kind === "more")
    return (
      <button onClick={onClick} style={style} className={clsx(base, "border-dashed", fade, focused && "ring-2 ring-brand-500")}>
        <div className="text-xs font-medium text-ink-2">+ {n.label}</div>
        <div className="num mt-1 text-base font-semibold text-ink">{inr(n.amount)}</div>
        <div className="text-[11px] text-ink-3">details in Step-by-step</div>
      </button>
    );
  const a = n.acc!;
  const held = a.held;
  const heldShare = a.received ? held / a.received : 0;
  const locked = a.status === "LIEN_MARKED" || a.status === "FROZEN";
  return (
    <div style={style} className={clsx(base, "group cursor-pointer hover:border-brand-400", fade, focused && "ring-2 ring-brand-500")} onClick={onClick}>
      <div className="flex items-center justify-between gap-1">
        <BankBadge code={a.bank_code} compact />
        <span className="font-mono text-[11px] text-ink-3">{maskAcc(a.id)}</span>
        {a.risk_band && a.risk_band !== "LOW" ? (
          w >= 190 ? <RiskPill band={a.risk_band} /> : <span className="size-2 rounded-full" style={{ background: BAND_HEX[a.risk_band] }} title={`${a.risk_band} risk`} />
        ) : (
          <span className="text-[10px] text-ink-3">+{duration(a.minutes_after_fraud)}</span>
        )}
      </div>
      <div className="mt-1 flex items-baseline justify-between gap-1">
        <span className="num text-base font-semibold text-ink">{inr(a.received)}</span>
        <span className="text-[10px] text-ink-3">received</span>
      </div>
      <div className="mt-1 flex h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div style={{ width: `${(a.forwarded / (a.received || 1)) * 100}%`, background: "#f96702" }} />
        <div style={{ width: `${(a.exited / (a.received || 1)) * 100}%`, background: "#be123c" }} />
        <div style={{ width: `${heldShare * 100}%`, background: HELD_COLOR }} />
      </div>
      <div className="mt-1 flex items-center justify-between text-[11px]">
        {locked ? (
          <span className="inline-flex items-center gap-1 font-medium text-navy-500 dark:text-navy-200"><Lock className="size-3" />Frozen</span>
        ) : held > 1 ? (
          <span className="font-medium text-risk-low">{inr(held)} still here</span>
        ) : (
          <span className="text-ink-3">all moved on</span>
        )}
        {onOpen && (
          <button onClick={(e) => { e.stopPropagation(); onOpen(); }} className="text-sky-brand opacity-0 transition group-hover:opacity-100" title="Investigate">
            <ArrowRight className="size-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ step-by-step */
function Steps({ data }: { data: Trail }) {
  const acc = new Map(data.accounts.map((a) => [a.id, a]));
  const name = (id: string) => {
    if (id === data.victim.id) return <span className="font-medium text-sky-brand">the victim</span>;
    const a = acc.get(id);
    return a ? (
      <Link to={`/account/${id}`} className="font-mono text-ink hover:text-sky-brand hover:underline">{maskAcc(id)} <span className="text-ink-3">({a.bank_code})</span></Link>
    ) : (
      <span className="font-mono">{maskAcc(id)}</span>
    );
  };
  return (
    <Card bodyClass="p-0 sm:p-0" title="Every movement, in order" subtitle="Times are counted from the victim's first payment">
      <ol className="max-h-[560px] divide-y divide-line overflow-y-auto">
        {data.events.map((e, i) => {
          const st = EXIT_STYLE[e.kind];
          return (
            <li key={i} className="flex gap-3 px-4 py-2.5 text-sm sm:px-5">
              <span className="num w-20 shrink-0 pt-0.5 text-xs text-ink-3">+{duration(e.minutes)}</span>
              <span className="min-w-0 text-ink-2">
                <b className="num text-ink">{inr(e.amount, { compact: false })}</b>{" "}
                {e.kind === "ACCOUNT" || e.channel === "VICTIM_PAYMENT" ? (
                  <>moved from {name(e.src)} to {name(e.dst)} by {e.channel === "VICTIM_PAYMENT" ? "the victim's payment" : e.channel}</>
                ) : (
                  <>
                    left the system from {name(e.src)}:{" "}
                    <span className="font-medium" style={{ color: st?.color }}>{st?.short.toLowerCase()}</span>
                  </>
                )}
              </span>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}

/* ------------------------------------------------------------------ freeze */
function FreezePanel({ data }: { data: Trail }) {
  const { analyst } = useSettings();
  const qc = useQueryClient();
  const candidates = useMemo(
    () => data.accounts.filter((a) => a.held > 1).sort((a, b) => b.held - a.held),
    [data],
  );
  const [sel, setSel] = useState<Set<string>>(() => new Set(candidates.filter((a) => a.status !== "LIEN_MARKED").map((a) => a.id)));
  const lien = useMutation({
    mutationFn: () => api.post<{ count: number }>("/trail/lien", { accounts: [...sel], complaint_id: data.complaint.id, analyst }),
    onSuccess: () => qc.invalidateQueries(),
  });
  const total = candidates.filter((a) => sel.has(a.id)).reduce((s, a) => s + a.held, 0);
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  return (
    <div id="freeze" className="scroll-mt-20">
      <Card
        title={<span className="flex items-center gap-2"><ShieldCheck className="size-4 text-risk-low" /> Freeze what's left</span>}
        subtitle="Under the I4C / CFCFRMS process, each bank marks a lien on the traced amount so it can be returned to the victim."
      >
        {candidates.length === 0 ? (
          <Callout tone="warn">No traced money is left in consortium accounts. It has all been withdrawn or sent outside.</Callout>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-ink-3">
                    <th className="w-8 py-2" />
                    <th className="py-2 font-medium">Account</th>
                    <th className="hidden py-2 font-medium sm:table-cell">Bank</th>
                    <th className="hidden py-2 font-medium md:table-cell">Step</th>
                    <th className="hidden py-2 text-right font-medium md:table-cell">Received</th>
                    <th className="py-2 text-right font-medium">Still in account</th>
                    <th className="hidden py-2 pl-3 font-medium sm:table-cell">Risk</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {candidates.map((a) => {
                    const done = a.status === "LIEN_MARKED";
                    return (
                      <tr key={a.id} className={clsx(done && "opacity-60")}>
                        <td className="py-2">
                          <input type="checkbox" className="mr-2 size-4 accent-[#f96702]" checked={sel.has(a.id)} disabled={done || lien.isSuccess} onChange={() => toggle(a.id)} aria-label={`Select ${a.id}`} />
                        </td>
                        <td className="py-2">
                          <Link to={`/account/${a.id}`} className="font-mono text-xs text-ink hover:text-sky-brand sm:text-sm">{a.id}</Link>
                          <div className="text-xs text-ink-3">{a.holder} <span className="sm:hidden">· {a.bank_code}</span></div>
                        </td>
                        <td className="hidden py-2 sm:table-cell"><BankBadge code={a.bank_code} name={a.bank_name} /></td>
                        <td className="hidden py-2 text-ink-2 md:table-cell">{a.layer}</td>
                        <td className="num hidden py-2 text-right text-ink-2 md:table-cell">{inr(a.received)}</td>
                        <td className="num py-2 text-right font-semibold text-risk-low">{inr(a.held)}</td>
                        <td className="hidden py-2 pl-3 sm:table-cell">{done ? <span className="inline-flex items-center gap-1 text-xs"><Lock className="size-3" />Lien marked</span> : <RiskPill band={a.risk_band} />}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex flex-col gap-3 rounded-xl bg-surface-2 p-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="text-sm text-ink-2">
                Selected <b className="text-ink">{sel.size}</b> accounts holding <b className="text-risk-low">{inr(total)}</b>
                {" "}({pct(data.summary.reported ? total / data.summary.reported : 0)} of the victim's loss)
              </div>
              {lien.isSuccess ? (
                <span className="inline-flex items-center gap-2 text-sm font-medium text-risk-low">
                  <CheckCircle2 className="size-4" /> Liens recorded on {lien.data?.count} accounts and logged in each case file
                </span>
              ) : (
                <button className="btn-primary" disabled={!sel.size || lien.isPending} onClick={() => lien.mutate()}>
                  <Lock className="size-4" /> {lien.isPending ? "Recording…" : `Mark lien on ${sel.size} accounts`}
                </button>
              )}
            </div>
            {lien.error && <div className="mt-2"><ErrorState error={lien.error} /></div>}
          </>
        )}
      </Card>
    </div>
  );
}

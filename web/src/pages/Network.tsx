import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, type SimulationLinkDatum, type SimulationNodeDatum } from "d3-force";
import { ArrowRight, Crosshair, Maximize2, Minus, Plus, Smartphone, Users } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BankBadge, Callout, Card, Empty, ErrorState, Loading, PageHeader, RiskPill, Segmented } from "../components/ui";
import { api, type Alert, type NetNode, type Network } from "../lib/api";
import { BAND_HEX, BANK_COLOR, inr, PALETTE, pct } from "../lib/format";
import { useSettings } from "../lib/settings";

type ColorBy = "risk" | "ring" | "bank";
type SimNode = NetNode & SimulationNodeDatum;
type SimLink = SimulationLinkDatum<SimNode> & { kind: "money" | "device"; amount?: number };

export default function NetworkPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { data: alerts } = useQuery({ queryKey: ["alerts", false], queryFn: () => api.get<Alert[]>("/alerts?reveal=false"), enabled: !id });
  useEffect(() => {
    if (!id && alerts?.[0]) nav(`/network/${alerts[0].account_id}`, { replace: true });
  }, [id, alerts, nav]);
  return (
    <>
      <PageHeader
        title="Mule network"
        question="Who else is connected to this account by money or by a shared phone, and does it look like an organised ring?"
        help={[
          "The centre account is outlined. Lines are money transfers; dashed lines mean two accounts were used from the same phone.",
          "Bigger, redder circles are accounts the model rates as riskier. A dark outer ring marks an already-confirmed mule.",
          "Switch 'Colour by' to Ring to see clusters the algorithm groups together, or Bank to see the ring spans several banks.",
          "Click any account for details, then investigate it or make it the new centre.",
        ]}
      />
      {id ? <NetworkView id={id} key={id} /> : <Loading />}
    </>
  );
}

function NetworkView({ id }: { id: string }) {
  const { reveal } = useSettings();
  const nav = useNavigate();
  const [hops, setHops] = useState(2);
  const [maxNodes, setMaxNodes] = useState(80);
  const [days, setDays] = useState(30);
  const [colorBy, setColorBy] = useState<ColorBy>("risk");
  const [sel, setSel] = useState<string | null>(id);
  const { data, error, isLoading, isFetching } = useQuery({
    queryKey: ["network", id, hops, maxNodes, days, reveal],
    queryFn: () => api.get<Network>(`/network?seed=${id}&hops=${hops}&max_nodes=${maxNodes}&days=${days}&reveal=${reveal}`),
  });

  const stats = useMemo(() => {
    if (!data) return null;
    const n = data.nodes;
    const hr = n.filter((x) => x.risk_band === "CRITICAL" || x.risk_band === "HIGH");
    return {
      accounts: n.length,
      banks: new Set(n.map((x) => x.bank_code)).size,
      highRisk: hr.length,
      highRiskBanks: new Set(hr.map((x) => x.bank_code)).size,
      known: n.filter((x) => x.known_mule).length,
      devices: new Set(data.device_edges.map((e) => e.device_id)).size,
      money: data.money_edges.reduce((s, e) => s + e.amount, 0),
    };
  }, [data]);
  const selected = data?.nodes.find((x) => x.account_id === sel);

  return (
    <div className="space-y-4">
      <div className="card flex flex-col gap-3 p-3 sm:p-4 lg:flex-row lg:flex-wrap lg:items-center">
        <div className="flex items-center gap-2 text-sm">
          <Crosshair className="size-4 text-brand-500" />
          <span className="text-ink-2">Centre</span>
          <Link to={`/account/${id}`} className="font-mono font-medium text-ink hover:text-sky-brand">{id}</Link>
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 lg:ml-auto">
          <label className="flex items-center gap-2 text-sm text-ink-2">
            Steps away
            <Segmented options={[{ id: "1", label: "1" }, { id: "2", label: "2" }, { id: "3", label: "3" }]} value={String(hops)} onChange={(v) => setHops(Number(v))} />
          </label>
          <label className="flex items-center gap-2 text-sm text-ink-2">
            Up to
            <select className="input h-8 w-auto py-0" value={maxNodes} onChange={(e) => setMaxNodes(Number(e.target.value))}>
              {[40, 80, 120, 200].map((v) => <option key={v} value={v}>{v} accounts</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm text-ink-2">
            Period
            <select className="input h-8 w-auto py-0" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[7, 14, 30, 60].map((v) => <option key={v} value={v}>last {v} days</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm text-ink-2">
            Colour by
            <Segmented<ColorBy> options={[{ id: "risk", label: "Risk" }, { id: "ring", label: "Ring" }, { id: "bank", label: "Bank" }]} value={colorBy} onChange={setColorBy} />
          </label>
        </div>
      </div>

      {error && <ErrorState error={error} />}
      {stats && (
        <Callout tone={stats.highRisk > 1 ? "warn" : "info"} icon={<Users className="mt-0.5 size-4 shrink-0" />}>
          Within {hops} step{hops > 1 ? "s" : ""} of this account there are <b>{stats.accounts} accounts at {stats.banks} banks</b>.{" "}
          <b>{stats.highRisk}</b> of them are rated high-risk{stats.highRiskBanks > 1 ? `, spread across ${stats.highRiskBanks} banks` : ""}
          {stats.known ? <>, and <b>{stats.known}</b> are already confirmed mules</> : null}.{" "}
          {stats.devices > 0 && <>They share <b>{stats.devices} phones</b> between them. </>}
          {inr(stats.money)} moved between them in the last {days} days.
        </Callout>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card bodyClass="p-0 sm:p-0" className="overflow-hidden">
          {isLoading || !data ? (
            <Loading label="Expanding the network…" className="h-[560px]" />
          ) : data.nodes.length <= 1 ? (
            <Empty title="No connections found">Try more steps or a longer period.</Empty>
          ) : (
            <Graph data={data} colorBy={colorBy} selected={sel} onSelect={setSel} centre={id} busy={isFetching} />
          )}
          <GraphLegend colorBy={colorBy} data={data} />
        </Card>

        <div className="space-y-4">
          <Card title="Selected account">
            {selected ? (
              <div className="space-y-3">
                <div>
                  <div className="font-medium text-ink">{selected.full_name}</div>
                  <div className="font-mono text-xs text-ink-3">{selected.account_id}</div>
                  <div className="mt-1 text-xs text-ink-2">{selected.occupation}</div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <BankBadge code={selected.bank_code} name={selected.bank_name} />
                  <RiskPill band={selected.risk_band} />
                  {selected.known_mule && <span className="rounded-md bg-rose-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">Confirmed mule</span>}
                </div>
                {selected.mule_probability != null && (
                  <div className="text-sm text-ink-2">Likelihood of being a mule: <b className="text-ink">{pct(selected.mule_probability)}</b></div>
                )}
                {selected.primary_typology && selected.risk_band !== "LOW" && <div className="text-xs text-ink-3">{selected.primary_typology}</div>}
                {reveal && <div className="text-xs text-ink-3">Answer key: {selected.ground_truth ? `mule · ${selected.ground_truth}` : "genuine"}</div>}
                <div className="flex flex-wrap gap-2 pt-1">
                  <Link to={`/account/${selected.account_id}`} className="btn-primary h-8 px-3 text-xs">Investigate <ArrowRight className="size-3.5" /></Link>
                  {selected.account_id !== id && (
                    <button className="btn-secondary h-8 px-3 text-xs" onClick={() => nav(`/network/${selected.account_id}`)}>
                      <Crosshair className="size-3.5" /> Make centre
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="text-sm text-ink-3">Click an account in the graph.</div>
            )}
          </Card>
          <Card title="Riskiest accounts here" bodyClass="p-0 sm:p-0">
            <ul className="max-h-80 divide-y divide-line overflow-y-auto">
              {(data?.nodes ?? [])
                .filter((n) => n.mule_probability != null)
                .sort((a, b) => (b.mule_probability ?? 0) - (a.mule_probability ?? 0))
                .slice(0, 12)
                .map((n) => (
                  <li key={n.account_id}>
                    <button onClick={() => setSel(n.account_id)} className={clsx("flex w-full items-center justify-between gap-2 px-4 py-2 text-left hover:bg-surface-2", sel === n.account_id && "bg-surface-2")}>
                      <span className="min-w-0">
                        <span className="block truncate text-sm text-ink">{n.full_name}</span>
                        <span className="font-mono text-[11px] text-ink-3">{n.account_id} · {n.bank_code}</span>
                      </span>
                      <RiskPill band={n.risk_band} />
                    </button>
                  </li>
                ))}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function nodeColor(n: NetNode, by: ColorBy) {
  if (by === "bank") return BANK_COLOR[n.bank_code] ?? "#64748b";
  if (by === "ring") return n.community < 0 ? "#94a3b8" : PALETTE[n.community % PALETTE.length];
  return n.risk_band ? BAND_HEX[n.risk_band] : "#94a3b8";
}

function Graph({ data, colorBy, selected, onSelect, centre, busy }: {
  data: Network; colorBy: ColorBy; selected: string | null; onSelect: (id: string) => void; centre: string; busy: boolean;
}) {
  const W = 900;
  const H = 580;
  const [tick, setTick] = useState(0);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const sim = useMemo(() => {
    const nodes: SimNode[] = data.nodes.map((n) => ({ ...n }));
    const ids = new Set(nodes.map((n) => n.account_id));
    const links: SimLink[] = [
      ...data.money_edges.filter((e) => ids.has(e.src) && ids.has(e.dst) && e.src !== e.dst)
        .map((e) => ({ source: e.src, target: e.dst, kind: "money" as const, amount: e.amount })),
      ...data.device_edges.filter((e) => ids.has(e.src) && ids.has(e.dst))
        .map((e) => ({ source: e.src, target: e.dst, kind: "device" as const })),
    ];
    const s = forceSimulation<SimNode>(nodes)
      .force("link", forceLink<SimNode, SimLink>(links).id((d) => d.account_id).distance((l) => (l.kind === "device" ? 40 : 70)).strength(0.6))
      .force("charge", forceManyBody().strength(-160))
      .force("center", forceCenter(W / 2, H / 2))
      .force("collide", forceCollide<SimNode>().radius((d) => radius(d) + 3))
      .stop();
    for (let i = 0; i < 260; i++) s.tick();
    return { nodes, links, s };
  }, [data]);

  useEffect(() => {
    setView({ x: 0, y: 0, k: 1 });
  }, [data]);

  const maxAmt = Math.max(...sim.links.map((l) => l.amount ?? 0), 1);
  const onWheel = (e: React.WheelEvent) => {
    const k = Math.min(4, Math.max(0.4, view.k * (e.deltaY < 0 ? 1.12 : 0.89)));
    setView({ ...view, k });
  };
  void tick;

  return (
    <div className="relative">
      <div className="absolute right-3 top-3 z-10 flex flex-col gap-1">
        <button className="btn-secondary size-8 p-0" onClick={() => setView({ ...view, k: Math.min(4, view.k * 1.25) })} aria-label="Zoom in"><Plus className="size-4" /></button>
        <button className="btn-secondary size-8 p-0" onClick={() => setView({ ...view, k: Math.max(0.4, view.k / 1.25) })} aria-label="Zoom out"><Minus className="size-4" /></button>
        <button className="btn-secondary size-8 p-0" onClick={() => setView({ x: 0, y: 0, k: 1 })} aria-label="Reset view"><Maximize2 className="size-4" /></button>
      </div>
      {busy && <div className="absolute left-3 top-3 z-10 rounded-md bg-surface px-2 py-1 text-xs text-ink-3 shadow-card">Updating…</div>}
      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        className="h-[460px] w-full cursor-grab touch-none select-none bg-surface-2/40 active:cursor-grabbing sm:h-[580px]"
        onWheel={onWheel}
        onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; }}
        onPointerMove={(e) => {
          if (!drag.current || !svgRef.current) return;
          const scale = W / svgRef.current.clientWidth;
          setView({ ...view, x: drag.current.vx + (e.clientX - drag.current.x) * scale, y: drag.current.vy + (e.clientY - drag.current.y) * scale });
        }}
        onPointerUp={() => { drag.current = null; setTick((t) => t + 1); }}
        onPointerLeave={() => { drag.current = null; }}
      >
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#f96702" fillOpacity="0.6" />
          </marker>
        </defs>
        <g transform={`translate(${view.x + (W / 2) * (1 - view.k)},${view.y + (H / 2) * (1 - view.k)}) scale(${view.k})`}>
          {sim.links.map((l, i) => {
            const s = l.source as SimNode;
            const t = l.target as SimNode;
            const hot = selected && (s.account_id === selected || t.account_id === selected);
            if (l.kind === "device")
              return <line key={i} x1={s.x} y1={s.y} x2={t.x} y2={t.y} stroke="#7c3aed" strokeOpacity={hot ? 0.9 : 0.45} strokeWidth={1.2} strokeDasharray="3 3" />;
            const dx = (t.x ?? 0) - (s.x ?? 0);
            const dy = (t.y ?? 0) - (s.y ?? 0);
            const len = Math.hypot(dx, dy) || 1;
            const r = radius(t) + 2;
            return (
              <line key={i} x1={s.x} y1={s.y} x2={(t.x ?? 0) - (dx / len) * r} y2={(t.y ?? 0) - (dy / len) * r}
                stroke="#f96702" strokeOpacity={hot ? 0.85 : 0.3} strokeWidth={0.8 + 3.5 * Math.sqrt((l.amount ?? 0) / maxAmt)} markerEnd="url(#arrow)">
                <title>{`${inr(l.amount)} transferred`}</title>
              </line>
            );
          })}
          {sim.nodes.map((n) => {
            const r = radius(n);
            const isSel = n.account_id === selected;
            return (
              <g key={n.account_id} transform={`translate(${n.x},${n.y})`} className="cursor-pointer"
                onPointerDown={(e) => e.stopPropagation()} onClick={() => onSelect(n.account_id)}>
                {n.account_id === centre && <circle r={r + 7} fill="none" stroke="#f96702" strokeWidth={2.5} />}
                {isSel && <circle r={r + 4} fill="none" stroke="var(--ink)" strokeWidth={1.5} strokeDasharray="2 2" />}
                <circle r={r} fill={nodeColor(n, colorBy)} stroke={n.known_mule ? "#0b1d30" : "var(--surface)"} strokeWidth={n.known_mule ? 3 : 1.5} />
                <title>{`${n.full_name} · ${n.bank_code} · ${n.risk_band ?? "not scored"}`}</title>
                {(r >= 10 || isSel || n.account_id === centre) && (
                  <text y={r + 12} textAnchor="middle" fontSize={10} fill="var(--ink-2)" className="pointer-events-none">
                    ••{n.account_id.slice(-4)}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}

function radius(n: NetNode) {
  return 5 + 11 * (n.mule_probability ?? 0);
}

function GraphLegend({ colorBy, data }: { colorBy: ColorBy; data?: Network }) {
  let items: { color: string; label: string }[] = [];
  if (colorBy === "risk") items = (["CRITICAL", "HIGH", "MEDIUM", "LOW"] as const).map((b) => ({ color: BAND_HEX[b], label: b[0] + b.slice(1).toLowerCase() }));
  if (colorBy === "bank") items = Array.from(new Set(data?.nodes.map((n) => n.bank_code) ?? [])).map((b) => ({ color: BANK_COLOR[b] ?? "#64748b", label: b }));
  if (colorBy === "ring") {
    const sizes = new Map<number, number>();
    data?.nodes.forEach((n) => sizes.set(n.community, (sizes.get(n.community) ?? 0) + 1));
    items = [...sizes.entries()].filter(([c]) => c >= 0).sort((a, b) => b[1] - a[1]).slice(0, 6)
      .map(([c, n]) => ({ color: PALETTE[c % PALETTE.length], label: `Group ${c + 1} (${n})` }));
  }
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-line px-4 py-2.5 text-xs text-ink-2">
      {items.map((i) => (
        <span key={i.label} className="flex items-center gap-1.5"><span className="size-2.5 rounded-full" style={{ background: i.color }} />{i.label}</span>
      ))}
      <span className="flex items-center gap-1.5"><span className="h-0.5 w-5 bg-brand-500/60" />money</span>
      <span className="flex items-center gap-1.5"><Smartphone className="size-3.5 text-violet-600" /><span className="w-5 border-t border-dashed border-violet-600" />same phone</span>
      <span className="flex items-center gap-1.5"><span className="size-3 rounded-full border-[3px] border-navy-900 dark:border-navy-200" />confirmed mule</span>
    </div>
  );
}

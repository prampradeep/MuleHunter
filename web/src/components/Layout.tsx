import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import {
  BellRing,
  Database,
  Eye,
  LayoutDashboard,
  Menu,
  MessagesSquare,
  Moon,
  Network,
  Route as RouteIcon,
  Search,
  ShieldCheck,
  Sun,
  UserRoundSearch,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, type Meta, type RiskBand } from "../lib/api";
import { date } from "../lib/format";
import { useSettings } from "../lib/settings";
import { RiskPill, Toggle } from "./ui";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, hint: "Where do we stand today?" },
  { to: "/alerts", label: "Alerts to review", icon: BellRing, hint: "Which accounts need a decision?" },
  { to: "/account", label: "Investigate account", icon: UserRoundSearch, hint: "Why was it flagged, and what do we do?" },
  { to: "/network", label: "Mule network", icon: Network, hint: "Who else is connected?" },
  { to: "/money-trail", label: "Follow the money", icon: RouteIcon, hint: "Where did a victim's money go?" },
  { to: "/trust", label: "Data & model trust", icon: ShieldCheck, hint: "Can we rely on the signals?" },
  { to: "/ask", label: "Ask the data", icon: MessagesSquare, hint: "Plain-English questions" },
];

export function Logo({ className }: { className?: string }) {
  return (
    <div className={clsx("flex items-center gap-2.5", className)}>
      <svg viewBox="0 0 32 32" className="size-8 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#12263a" />
        <path d="M16 5l9 3.5v6.8c0 5.6-3.8 10-9 11.7-5.2-1.7-9-6.1-9-11.7V8.5L16 5z" fill="#F96702" />
        <circle cx="16" cy="15" r="3.2" fill="#fff" />
      </svg>
      <div className="leading-tight">
        <div className="text-[15px] font-semibold tracking-tight text-white">MuleHunter</div>
        <div className="text-[11px] text-navy-300">Consortium mule intelligence</div>
      </div>
    </div>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { data: meta } = useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/meta") });
  return (
    <div className="flex h-full flex-col bg-navy-900 text-navy-100 dark:bg-navy-950">
      <div className="px-5 pb-4 pt-5">
        <Logo />
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-2">
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.to === "/"}
            onClick={onNavigate}
            className={({ isActive }) =>
              clsx(
                "group flex items-start gap-3 rounded-lg px-3 py-2.5 transition",
                isActive ? "bg-white/10 text-white" : "text-navy-200 hover:bg-white/5 hover:text-white",
              )
            }
          >
            {({ isActive }) => (
              <>
                <n.icon className={clsx("mt-0.5 size-[18px] shrink-0", isActive ? "text-brand-400" : "text-navy-300")} />
                <div className="min-w-0">
                  <div className="text-sm font-medium">{n.label}</div>
                  <div className="truncate text-[11px] text-navy-300/80">{n.hint}</div>
                </div>
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="m-3 rounded-lg border border-white/10 bg-white/5 p-3 text-[11px] text-navy-200">
        <div className="flex items-center gap-1.5 font-medium text-white">
          <Database className="size-3.5 text-brand-400" />
          {meta?.mode === "trino" ? "Cloudera lakehouse" : "Local demo data"}
        </div>
        <div className="mt-1 truncate text-navy-300" title={meta?.source}>
          {meta?.source ?? "connecting…"}
        </div>
        {meta?.score_date && <div className="mt-1 text-navy-300">Model run: {date(meta.score_date)}</div>}
        <div className="mt-2 border-t border-white/10 pt-2 text-navy-300">
          Built on <span className="font-semibold text-white">Cloudera</span> · Iceberg · Trino · Cloudera AI
        </div>
      </div>
    </div>
  );
}

function AccountSearch() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  const { data } = useQuery({
    queryKey: ["search", q],
    queryFn: () => api.get<Array<{ account_id: string; bank_code: string; full_name: string; risk_band: RiskBand | null }>>(
      `/search?q=${encodeURIComponent(q)}`,
    ),
    enabled: q.trim().length >= 3,
  });
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const go = (id: string) => {
    nav(`/account/${id}`);
    setQ("");
    setOpen(false);
  };
  return (
    <div ref={ref} className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-3" />
      <input
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && data?.[0]) go(data[0].account_id);
        }}
        placeholder="Search account number or customer name…"
        className="input h-9 pl-9"
        aria-label="Search accounts"
      />
      {open && q.trim().length >= 3 && data && (
        <div className="absolute left-0 right-0 top-full z-40 mt-1 overflow-hidden rounded-xl border border-line bg-surface shadow-pop">
          {data.length === 0 && <div className="px-3 py-3 text-sm text-ink-3">No matching accounts</div>}
          {data.map((r) => (
            <button
              key={r.account_id}
              onClick={() => go(r.account_id)}
              className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left hover:bg-surface-2"
            >
              <div className="min-w-0">
                <div className="truncate text-sm font-medium text-ink">{r.full_name}</div>
                <div className="font-mono text-xs text-ink-3">
                  {r.account_id} · {r.bank_code}
                </div>
              </div>
              <RiskPill band={r.risk_band} />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function DemoMenu() {
  const { reveal, setReveal, analyst, setAnalyst } = useSettings();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen(!open)}
        className={clsx("btn-ghost h-9 px-2.5", reveal && "text-brand-600 dark:text-brand-400")}
        title="Demo settings"
      >
        <Eye className="size-4" />
        <span className="hidden lg:inline">{reveal ? "Answer key on" : "Demo"}</span>
      </button>
      {open && (
        <div className="absolute right-0 top-full z-40 mt-1 w-80 rounded-xl border border-line bg-surface p-4 shadow-pop">
          <div className="label mb-2">Demo settings</div>
          <Toggle checked={reveal} onChange={setReveal} label="Show the simulation's answer key" />
          <p className="mt-1.5 text-xs text-ink-3">
            The data is synthetic, so we know which accounts really are mules. Turn this on to show how many of the
            model's unreported suspects were real. Not available with production data.
          </p>
          <label className="mt-4 block">
            <span className="label">Investigator name</span>
            <input className="input mt-1" value={analyst} onChange={(e) => setAnalyst(e.target.value)} />
          </label>
          <p className="mt-1.5 text-xs text-ink-3">Recorded against every case action you take.</p>
        </div>
      )}
    </div>
  );
}

export function Layout() {
  const [drawer, setDrawer] = useState(false);
  const { dark, setDark, analyst } = useSettings();
  const loc = useLocation();
  useEffect(() => {
    setDrawer(false);
    window.scrollTo(0, 0);
  }, [loc.pathname]);

  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 lg:block">
        <Sidebar />
      </aside>
      {drawer && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-navy-950/60" onClick={() => setDrawer(false)} />
          <div className="absolute inset-y-0 left-0 w-72 max-w-[85vw] shadow-pop">
            <button
              onClick={() => setDrawer(false)}
              className="absolute right-3 top-5 z-10 rounded-md p-1 text-navy-200 hover:bg-white/10"
              aria-label="Close menu"
            >
              <X className="size-5" />
            </button>
            <Sidebar onNavigate={() => setDrawer(false)} />
          </div>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col overflow-x-clip">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-line bg-surface/85 px-3 backdrop-blur sm:gap-3 sm:px-6">
          <button className="btn-ghost h-9 px-2 lg:hidden" onClick={() => setDrawer(true)} aria-label="Open menu">
            <Menu className="size-5" />
          </button>
          <AccountSearch />
          <div className="ml-auto flex items-center gap-1">
            <DemoMenu />
            <button className="btn-ghost h-9 px-2.5" onClick={() => setDark(!dark)} aria-label="Toggle theme">
              {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </button>
            <div
              className="ml-1 hidden size-8 items-center justify-center rounded-full bg-navy-800 text-xs font-semibold uppercase text-white sm:flex"
              title={analyst}
            >
              {analyst.slice(0, 2)}
            </div>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-5 sm:px-6 sm:py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

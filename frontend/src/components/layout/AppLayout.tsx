import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  Activity,
  ArrowUpRight,
  Boxes,
  CircleDot,
  Gauge,
  History,
  Menu,
  Settings2,
  Sparkles,
  Workflow,
  X,
  Zap,
} from "lucide-react";
import { api } from "@/lib/api";
import type { HealthResponse } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

const navigation = [
  {
    label: "Workspace",
    items: [
      { to: "/", label: "Overview", icon: Gauge, end: true },
      { to: "/skills", label: "Skills", icon: Sparkles },
      { to: "/tools", label: "Tools", icon: Boxes },
    ],
  },
  {
    label: "Operations",
    items: [
      { to: "/conversions", label: "Conversions", icon: Workflow },
      { to: "/invocations", label: "Invocations", icon: History },
      { to: "/monitoring", label: "Monitoring", icon: Activity },
    ],
  },
  {
    label: "System",
    items: [{ to: "/settings", label: "Settings", icon: Settings2 }],
  },
];

const pageNames: Record<string, string> = {
  "/": "Overview",
  "/skills": "Skills",
  "/tools": "Tools",
  "/conversions": "Conversions",
  "/invocations": "Invocations",
  "/monitoring": "Monitoring",
  "/settings": "Settings",
};

function Brand() {
  return (
    <NavLink to="/" className="flex items-center gap-3">
      <span className="relative flex h-9 w-9 items-center justify-center overflow-hidden rounded-xl border border-white/10 bg-white/[0.06]">
        <svg viewBox="0 0 32 32" className="h-5 w-5" aria-hidden="true">
          <defs>
            <linearGradient id="logo-grad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#a78bfa" />
              <stop offset="1" stopColor="#22d3ee" />
            </linearGradient>
          </defs>
          <path
            d="M8 9h16L10 23h14"
            fill="none"
            stroke="url(#logo-grad)"
            strokeWidth="3.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      <span>
        <span className="block text-[15px] font-semibold tracking-tight text-white">ZeroMCP</span>
        <span className="block text-[10px] font-medium uppercase tracking-[0.18em] text-zinc-500">
          Skills to tools
        </span>
      </span>
    </NavLink>
  );
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  useEffect(() => {
    let active = true;
    const load = () =>
      api
        .health()
        .then((data) => active && setHealth(data))
        .catch(() => undefined);
    load();
    const timer = setInterval(load, 60000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const online = health?.status === "ok";
  const llmReady = health?.llm.configured;

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-[72px] items-center justify-between border-b border-white/[0.06] px-5">
        <Brand />
      </div>
      <nav className="scrollbar-none flex-1 overflow-y-auto px-3 py-5">
        {navigation.map((section) => (
          <div key={section.label} className="mb-6 last:mb-0">
            <p className="mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-zinc-600">
              {section.label}
            </p>
            <div className="space-y-0.5">
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    cn(
                      "group flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium transition-colors",
                      isActive
                        ? "bg-white/[0.09] text-white"
                        : "text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-100",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <item.icon
                        className={cn(
                          "h-4 w-4 transition-colors",
                          isActive ? "text-violet-300" : "text-zinc-500 group-hover:text-zinc-300",
                        )}
                      />
                      <span className="flex-1">{item.label}</span>
                      {isActive ? <span className="h-1 w-1 rounded-full bg-violet-300" /> : null}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="border-t border-white/[0.06] p-3">
        <div className="rounded-xl border border-white/[0.07] bg-white/[0.035] p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-zinc-500">
              Runtime
            </span>
            <span
              className={cn(
                "inline-flex items-center gap-1.5 text-[10px] font-medium",
                online ? "text-emerald-400" : "text-amber-400",
              )}
            >
              <span className={cn("h-1.5 w-1.5 rounded-full", online ? "bg-emerald-400" : "bg-amber-400")} />
              {online ? "Online" : "Degraded"}
            </span>
          </div>
          <div className="mt-3 space-y-2 text-[11px]">
            <div className="flex items-center justify-between gap-2">
              <span className="text-zinc-500">LLM</span>
              <span className={llmReady ? "text-zinc-200" : "text-amber-300"}>
                {llmReady ? health?.llm.model : "Not configured"}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-zinc-500">Embeddings</span>
              <span className="text-zinc-300">{health?.embeddings.provider ?? "hash"}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-zinc-500">Storage</span>
              <span className="text-zinc-300">{health?.storage.backend ?? "postgres"}</span>
            </div>
          </div>
          <a
            href="/api/docs"
            target="_blank"
            rel="noreferrer"
            className="mt-3 flex items-center gap-1.5 border-t border-white/[0.06] pt-3 text-[11px] font-medium text-zinc-400 transition-colors hover:text-white"
          >
            Open API reference <ArrowUpRight className="h-3 w-3" />
          </a>
        </div>
        <p className="mt-3 px-1 text-[10px] text-zinc-600">
          v{health?.version ?? "0.1.0"} · pgvector + pg_search
        </p>
      </div>
    </div>
  );
}

export function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const pageName =
    Object.entries(pageNames).find(([path]) =>
      path === "/" ? location.pathname === "/" : location.pathname.startsWith(path),
    )?.[1] ?? "Dashboard";

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  return (
    <div className="min-h-full bg-background">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[248px] bg-[#09090b] lg:block">
        <SidebarContent />
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            aria-label="Close navigation"
            className="absolute inset-0 bg-zinc-950/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-[280px] bg-[#09090b] shadow-2xl">
            <button
              aria-label="Close menu"
              className="absolute right-3 top-4 z-10 rounded-md p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
              onClick={() => setMobileOpen(false)}
            >
              <X className="h-4 w-4" />
            </button>
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      ) : null}

      <div className="lg:pl-[248px]">
        <header className="sticky top-0 z-30 border-b border-border/70 bg-background/85 backdrop-blur-xl">
          <div className="flex h-[64px] items-center gap-3 px-4 sm:px-6 lg:px-8">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </Button>
            <div className="flex min-w-0 items-center gap-2 text-sm">
              <CircleDot className="hidden h-3 w-3 text-emerald-500 sm:block" />
              <span className="hidden text-muted-foreground sm:block">ZeroMCP</span>
              <span className="hidden text-border sm:block">/</span>
              <span className="truncate font-medium text-foreground">{pageName}</span>
            </div>
            <div className="ml-auto flex items-center gap-2">
              <a
                href="/api/docs"
                target="_blank"
                rel="noreferrer"
                className="hidden items-center gap-1 rounded-lg border border-border bg-card px-2.5 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:text-foreground sm:inline-flex"
              >
                <Zap className="h-3 w-3 text-violet-500" />
                API
              </a>
              <div className="hidden items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[10px] font-medium text-emerald-700 sm:flex">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                Hybrid search
              </div>
            </div>
          </div>
        </header>
        <main className="relative min-h-[calc(100vh-64px)] overflow-hidden">
          <div className="pointer-events-none absolute inset-x-0 top-0 h-72 bg-gradient-to-b from-violet-50/70 via-transparent to-transparent" />
          <div className="relative mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  Boxes,
  Clock3,
  Coins,
  Cpu,
  Database,
  GitBranch,
  RefreshCw,
  Sparkles,
  Timer,
  TriangleAlert,
  Workflow,
  Zap,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/lib/api";
import type { ConversionStatus, Overview } from "@/lib/types";
import {
  cn,
  formatDateTime,
  formatNumber,
  formatPercent,
  formatDateShort,
  relativeTime,
} from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { StatCard } from "@/components/StatCard";
import { StateBadge } from "@/components/StateBadge";
import { ErrorState, LoadingState } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";

const stateOrder = [
  { key: "published", label: "Published", color: "#10b981" },
  { key: "shadow", label: "Shadow", color: "#8b5cf6" },
  { key: "idle", label: "Idle", color: "#94a3b8" },
  { key: "analyzing", label: "Analyzing", color: "#0ea5e9" },
  { key: "generating", label: "Generating", color: "#f59e0b" },
  { key: "not_scriptable", label: "Not scriptable", color: "#a1a1aa" },
  { key: "failed", label: "Failed", color: "#f43f5e" },
];

function ChartTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs text-white shadow-xl">
      <p className="mb-1.5 font-medium text-zinc-300">{label}</p>
      {payload.map((item: any) => (
        <div key={item.dataKey} className="flex items-center gap-2 py-0.5">
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: item.color || item.fill }} />
          <span className="text-zinc-400">{item.name}</span>
          <span className="ml-auto font-medium">{formatNumber(item.value)}</span>
        </div>
      ))}
    </div>
  );
}

function ActivityIcon({ type }: { type: string }) {
  const Icon =
    type === "tool_call"
      ? Boxes
      : type === "conversion"
        ? Workflow
        : type === "audit"
          ? GitBranch
          : Sparkles;
  return (
    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border bg-muted/50">
      <Icon className="h-3.5 w-3.5 text-muted-foreground" />
    </div>
  );
}

export function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [status, setStatus] = useState<ConversionStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [chartMode, setChartMode] = useState<"volume" | "tokens">("volume");

  const load = useCallback(async () => {
    setError(null);
    try {
      const [overview, conversionStatus] = await Promise.all([api.overview(), api.conversions()]);
      setData(overview);
      setStatus(conversionStatus);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const chartData = useMemo(
    () =>
      (data?.series ?? []).map((point) => ({
        ...point,
        label: formatDateShort(point.date),
      })),
    [data],
  );

  const states = useMemo(() => {
    const counts = data?.conversion_states ?? {};
    return stateOrder
      .map((state) => ({ ...state, count: counts[state.key] ?? 0 }))
      .filter((state) => state.count > 0);
  }, [data]);

  const stateTotal = states.reduce((sum, state) => sum + state.count, 0);
  const maxSkillUse = Math.max(...(data?.top_skills.map((skill) => skill.use_count) ?? [1]), 1);
  const published = data?.conversion_states.published ?? 0;
  const shadow = data?.conversion_states.shadow ?? 0;

  if (loading) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Control tower" title="Overview" description="Loading workspace." />
        <LoadingState label="Reading registry and metrics" />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Control tower" title="Overview" />
        <ErrorState message={error ?? "No data returned"} onRetry={load} />
      </div>
    );
  }

  return (
    <div className="page-enter space-y-6">
      <PageHeader
        eyebrow="Control tower"
        title="Overview"
        description="Skills, compiled tools and agent activity in one place. Every call and token is measured."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <Button size="sm" asChild>
              <Link to="/skills">
                <Sparkles className="h-3.5 w-3.5" />
                Register skill
              </Link>
            </Button>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Registered skills"
          value={formatNumber(data.kpis.skills)}
          hint={`${published} published · ${shadow} in shadow`}
          icon={Sparkles}
          accent="violet"
        />
        <StatCard
          label="Active tools"
          value={formatNumber(data.kpis.active_tools)}
          hint={`${formatNumber(data.kpis.tool_calls_24h)} calls in the last 24h`}
          icon={Boxes}
          accent="cyan"
        />
        <StatCard
          label="Skill invocations · 24h"
          value={formatNumber(data.kpis.skill_invocations_24h)}
          hint={`${formatPercent(data.kpis.error_rate_24h)} error rate`}
          icon={Activity}
          accent="emerald"
        />
        <StatCard
          label="LLM tokens · 24h"
          value={formatNumber(data.kpis.tokens_24h, true)}
          hint={`${formatNumber(data.kpis.llm_calls_24h)} calls · ${formatNumber(data.kpis.tokens_in_24h, true)} in / ${formatNumber(data.kpis.tokens_out_24h, true)} out`}
          icon={Coins}
          accent="amber"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-start justify-between space-y-0 pb-2">
            <div>
              <CardTitle>Execution volume</CardTitle>
              <CardDescription>Skill use and compiled tool calls over 14 days.</CardDescription>
            </div>
            <Tabs value={chartMode} onValueChange={(value) => setChartMode(value as "volume" | "tokens")}>
              <TabsList className="h-8">
                <TabsTrigger value="volume">Volume</TabsTrigger>
                <TabsTrigger value="tokens">Tokens</TabsTrigger>
              </TabsList>
            </Tabs>
          </CardHeader>
          <CardContent className="pt-2">
            <div className="mb-3 flex flex-wrap items-center gap-4 text-[11px] text-muted-foreground">
              {chartMode === "volume" ? (
                <>
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-violet-500" /> Skill invocations
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-cyan-400" /> Tool calls
                  </span>
                </>
              ) : (
                <>
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-violet-500" /> Input tokens
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-amber-400" /> Output tokens
                  </span>
                </>
              )}
            </div>
            <div className="h-[270px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                {chartMode === "volume" ? (
                  <AreaChart data={chartData} margin={{ top: 10, right: 8, left: -22, bottom: 0 }}>
                    <defs>
                      <linearGradient id="fillSkills" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#8b5cf6" stopOpacity={0.24} />
                        <stop offset="100%" stopColor="#8b5cf6" stopOpacity={0.01} />
                      </linearGradient>
                      <linearGradient id="fillTools" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.18} />
                        <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.01} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke="#eef0f4" />
                    <XAxis
                      dataKey="label"
                      tickLine={false}
                      axisLine={false}
                      tick={{ fontSize: 10, fill: "#94a3b8" }}
                      dy={8}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      tick={{ fontSize: 10, fill: "#94a3b8" }}
                      width={50}
                    />
                    <Tooltip content={<ChartTooltip />} cursor={{ stroke: "#c4b5fd", strokeDasharray: "4 4" }} />
                    <Area
                      type="monotone"
                      dataKey="skill_invocations"
                      name="Skill invocations"
                      stroke="#8b5cf6"
                      strokeWidth={2}
                      fill="url(#fillSkills)"
                    />
                    <Area
                      type="monotone"
                      dataKey="tool_calls"
                      name="Tool calls"
                      stroke="#22d3ee"
                      strokeWidth={2}
                      fill="url(#fillTools)"
                    />
                  </AreaChart>
                ) : (
                  <BarChart data={chartData} margin={{ top: 10, right: 8, left: -22, bottom: 0 }} barGap={2}>
                    <CartesianGrid vertical={false} stroke="#eef0f4" />
                    <XAxis
                      dataKey="label"
                      tickLine={false}
                      axisLine={false}
                      tick={{ fontSize: 10, fill: "#94a3b8" }}
                      dy={8}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      tick={{ fontSize: 10, fill: "#94a3b8" }}
                      width={50}
                      tickFormatter={(value) => formatNumber(value, true)}
                    />
                    <Tooltip content={<ChartTooltip />} cursor={{ fill: "rgba(139,92,246,0.05)" }} />
                    <Bar dataKey="tokens_in" name="Input tokens" stackId="tokens" fill="#8b5cf6" radius={[0, 0, 0, 0]} />
                    <Bar dataKey="tokens_out" name="Output tokens" stackId="tokens" fill="#fbbf24" radius={[3, 3, 0, 0]} />
                  </BarChart>
                )}
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle>Conversion pipeline</CardTitle>
                <CardDescription>Skills by lifecycle state.</CardDescription>
              </div>
              <Badge variant="outline" className="font-mono text-[10px]">
                {stateTotal} total
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            <div className="relative mx-auto h-[150px] w-[150px]">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={states}
                    dataKey="count"
                    nameKey="label"
                    innerRadius={52}
                    outerRadius={70}
                    paddingAngle={3}
                    strokeWidth={0}
                  >
                    {states.map((state) => (
                      <Cell key={state.key} fill={state.color} />
                    ))}
                  </Pie>
                  <Tooltip content={<ChartTooltip />} />
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-xl font-semibold">{stateTotal}</span>
                <span className="text-[10px] uppercase tracking-wide text-muted-foreground">skills</span>
              </div>
            </div>
            <div className="mt-3 space-y-2.5">
              {states.map((state) => (
                <div key={state.key} className="flex items-center gap-2 text-xs">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: state.color }} />
                  <span className="flex-1 text-muted-foreground">{state.label}</span>
                  <span className="font-medium">{state.count}</span>
                </div>
              ))}
              {states.length === 0 ? <p className="text-xs text-muted-foreground">No skills yet.</p> : null}
            </div>
            <div className="mt-5 rounded-lg border border-border bg-muted/30 p-3">
              <div className="flex items-center gap-2">
                <div className={cn("h-1.5 w-1.5 rounded-full", status?.llm_configured ? "bg-emerald-500" : "bg-amber-500")} />
                <p className="text-[11px] font-medium">
                  {status?.llm_configured ? "Autopilot active" : "Autopilot needs an LLM key"}
                </p>
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                {status?.llm_configured
                  ? `Converts skills after ${status.min_uses_per_hour} uses/hour. Next run ${relativeTime(status.scheduler.next_run_at ?? status.next_cron_run_at)}.`
                  : "Add LLM_API_KEY to enable hourly analysis and script generation."}
              </p>
              <Link
                to="/conversions"
                className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-primary hover:underline"
              >
                Open pipeline <ArrowRight className="h-3 w-3" />
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Most used skills</CardTitle>
              <CardDescription>Usage over the last 14 days.</CardDescription>
            </div>
            <Button variant="ghost" size="sm" asChild>
              <Link to="/skills">
                View all <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="divide-y divide-border/70">
              {data.top_skills.map((skill, index) => (
                <Link
                  key={skill.id}
                  to={`/skills/${skill.id}`}
                  className="group flex items-center gap-3 py-3 first:pt-1 last:pb-0"
                >
                  <span className="w-4 text-center font-mono text-[10px] text-muted-foreground/60">{index + 1}</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <p className="truncate text-xs font-medium group-hover:text-primary">{skill.name}</p>
                      <StateBadge state={skill.conversion_state} />
                    </div>
                    <div className="mt-1.5 flex items-center gap-2">
                      <Progress
                        value={(skill.use_count / maxSkillUse) * 100}
                        className="h-1 max-w-[220px]"
                        indicatorClassName="bg-violet-500"
                      />
                      <span className="text-[10px] text-muted-foreground">{skill.use_count} uses</span>
                    </div>
                  </div>
                  <div className="hidden text-right sm:block">
                    <p className="text-xs font-medium">{formatNumber(skill.tokens_in + skill.tokens_out, true)}</p>
                    <p className="text-[10px] text-muted-foreground">tokens</p>
                  </div>
                  <ArrowRight className="h-3.5 w-3.5 text-transparent transition-colors group-hover:text-muted-foreground" />
                </Link>
              ))}
              {data.top_skills.length === 0 ? (
                <p className="py-8 text-center text-xs text-muted-foreground">No usage yet.</p>
              ) : null}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Top tools</CardTitle>
              <CardDescription>Compiled scripts by call volume.</CardDescription>
            </div>
            <Button variant="ghost" size="icon-sm" asChild>
              <Link to="/tools" aria-label="View tools">
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-3 pt-0">
            {data.top_tools.map((tool) => (
              <Link
                key={tool.id}
                to={`/tools/${tool.id}`}
                className="group block rounded-lg border border-border/80 bg-muted/20 p-3 transition-colors hover:border-violet-200 hover:bg-violet-50/40"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono text-[11px] font-medium text-foreground group-hover:text-primary">
                    {tool.name}
                  </span>
                  <Badge variant={tool.status === "active" ? "success" : "warning"}>{tool.status}</Badge>
                </div>
                <div className="mt-2 flex items-center gap-3 text-[10px] text-muted-foreground">
                  <span>{formatNumber(tool.use_count)} calls</span>
                  <span>{formatPercent(tool.success_rate)} success</span>
                  <span className="ml-auto">{relativeTime(tool.last_used_at)}</span>
                </div>
              </Link>
            ))}
            {data.top_tools.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">No compiled tools yet.</p>
            ) : null}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Recent activity</CardTitle>
            <CardDescription>Latest skill runs, tool calls and pipeline events.</CardDescription>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="divide-y divide-border/60">
              {data.activity.slice(0, 8).map((item, index) => (
                <div key={`${item.created_at}-${index}`} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
                  <ActivityIcon type={item.type} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium">{item.title}</p>
                    <p className="mt-0.5 truncate text-[11px] text-muted-foreground">{item.subtitle}</p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <span className="text-[10px] text-muted-foreground">{relativeTime(item.created_at)}</span>
                    <span
                      className={cn(
                        "h-1.5 w-1.5 rounded-full",
                        item.status === "success"
                          ? "bg-emerald-500"
                          : item.status === "error"
                            ? "bg-rose-500"
                            : "bg-sky-500",
                      )}
                    />
                  </div>
                </div>
              ))}
              {data.activity.length === 0 ? (
                <p className="py-8 text-center text-xs text-muted-foreground">No activity yet.</p>
              ) : null}
            </div>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Queue health</CardTitle>
              <CardDescription>In-memory metrics waiting for flush.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 pt-0">
              <div className="flex items-center gap-3">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-muted/40">
                  <Timer className="h-4 w-4 text-muted-foreground" />
                </div>
                <div className="flex-1">
                  <p className="text-xs font-medium">Skill invocations</p>
                  <p className="text-[10px] text-muted-foreground">Flush every few seconds</p>
                </div>
                <span className="font-mono text-sm font-semibold">{data.queues.pending_skill_invocations}</span>
              </div>
              <div className="flex items-center gap-3">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-muted/40">
                  <Cpu className="h-4 w-4 text-muted-foreground" />
                </div>
                <div className="flex-1">
                  <p className="text-xs font-medium">Tool call counters</p>
                  <p className="text-[10px] text-muted-foreground">Flush every 5 min</p>
                </div>
                <span className="font-mono text-sm font-semibold">{data.queues.pending_tool_calls}</span>
              </div>
              <div className="flex items-center gap-3 border-t border-border/60 pt-3">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-muted/40">
                  <Clock3 className="h-4 w-4 text-muted-foreground" />
                </div>
                <div className="flex-1">
                  <p className="text-xs font-medium">Next conversion check</p>
                  <p className="text-[10px] text-muted-foreground">
                    {formatDateTime(data.queues.scheduler.next_run_at)}
                  </p>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card className="overflow-hidden border-zinc-900 bg-zinc-950 text-white">
            <CardContent className="relative p-5">
              <div className="pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-violet-500/20 blur-2xl" />
              <div className="pointer-events-none absolute -bottom-10 left-4 h-24 w-24 rounded-full bg-cyan-500/10 blur-2xl" />
              <div className="relative">
                <div className="flex items-center gap-2">
                  <Database className="h-4 w-4 text-violet-300" />
                  <p className="text-xs font-semibold">Hybrid retrieval</p>
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-zinc-400">
                  BM25 from pg_search and cosine vectors from pgvector, fused with reciprocal rank fusion.
                </p>
                <div className="mt-4 grid grid-cols-2 gap-2">
                  <div className="rounded-lg border border-white/10 bg-white/[0.04] p-2.5">
                    <p className="text-[10px] text-zinc-500">Skill engine</p>
                    <p className="mt-1 font-mono text-[11px] text-zinc-200">RRF · k=60</p>
                  </div>
                  <div className="rounded-lg border border-white/10 bg-white/[0.04] p-2.5">
                    <p className="text-[10px] text-zinc-500">Tool routing</p>
                    <p className="mt-1 font-mono text-[11px] text-zinc-200">recent first</p>
                  </div>
                </div>
                <Link
                  to="/tools"
                  className="mt-4 inline-flex items-center gap-1 text-[11px] font-medium text-violet-300 hover:text-violet-200"
                >
                  Try tool search <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-4 text-[10px] text-muted-foreground">
        <span>Updated {formatDateTime(data.generated_at)}</span>
        <span className="flex items-center gap-1.5">
          <Zap className="h-3 w-3" />
          Hybrid retrieval live · {formatNumber(data.kpis.llm_calls_24h)} LLM calls today
        </span>
      </div>
    </div>
  );
}

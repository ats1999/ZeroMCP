import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock3,
  Coins,
  Database,
  GitBranch,
  HardDrive,
  RefreshCw,
  Server,
  Timer,
  XCircle,
} from "lucide-react";
import { api } from "@/lib/api";
import type { HealthResponse, LlmCall, MonitoringSummary, ToolAudit, SkillEvent } from "@/lib/types";
import {
  cn,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
  relativeTime,
} from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

function SystemTile({
  icon: Icon,
  label,
  value,
  detail,
  ok,
}: {
  icon: typeof Server;
  label: string;
  value: string;
  detail: string;
  ok: boolean;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-muted/40">
          <Icon className="h-3.5 w-3.5 text-muted-foreground" />
        </div>
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[9px] font-medium",
            ok ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-amber-200 bg-amber-50 text-amber-700",
          )}
        >
          <span className={cn("h-1 w-1 rounded-full", ok ? "bg-emerald-500" : "bg-amber-500")} />
          {ok ? "ready" : "attention"}
        </span>
      </div>
      <p className="mt-3 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">{label}</p>
      <p className="mt-0.5 text-sm font-semibold">{value}</p>
      <p className="mt-1 text-[10px] leading-relaxed text-muted-foreground">{detail}</p>
    </Card>
  );
}

export function MonitoringPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [summary, setSummary] = useState<MonitoringSummary | null>(null);
  const [queues, setQueues] = useState<Record<string, any> | null>(null);
  const [calls, setCalls] = useState<LlmCall[]>([]);
  const [audits, setAudits] = useState<ToolAudit[]>([]);
  const [events, setEvents] = useState<SkillEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [healthResult, summaryResult, queueResult, callResult, auditResult, eventResult] =
        await Promise.all([
          api.health(),
          api.monitoringSummary(),
          api.queues(),
          api.llmCalls({ limit: 30 }),
          api.toolAudits({ limit: 20 }),
          api.events({ limit: 30 }),
        ]);
      setHealth(healthResult);
      setSummary(summaryResult);
      setQueues(queueResult);
      setCalls(callResult.items);
      setAudits(auditResult.items);
      setEvents(eventResult.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  if (loading) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Observability" title="Monitoring" description="Loading system state." />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-32 w-full" />
          ))}
        </div>
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (error || !health || !summary || !queues) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Observability" title="Monitoring" />
        <ErrorState message={error ?? "No monitoring data"} onRetry={load} />
      </div>
    );
  }

  const dbReady = health.database.ok && !!health.database.extensions.vector && !!health.database.extensions.pg_search;
  const llmReady = health.llm.configured;
  const pendingTotal = health.buffers.pending_skill_invocations + health.buffers.pending_tool_calls;

  return (
    <div className="page-enter space-y-5">
      <PageHeader
        eyebrow="Observability"
        title="Monitoring"
        description="Runtime health, buffered metrics, LLM accounting, audits and the hourly worker. This view refreshes every 30 seconds."
        actions={
          <Button variant="outline" size="sm" onClick={load}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </Button>
        }
      />

      {!llmReady ? (
        <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50/70 p-3 text-[11px] text-amber-800">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
          LLM calls are paused because no API key is configured. Search, registration, scripts and metrics continue
          to work.
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <SystemTile
          icon={Server}
          label="API + database"
          value={health.status === "ok" ? "Healthy" : "Degraded"}
          detail={`${health.app} v${health.version} · ${health.database.ok ? "PostgreSQL reachable" : "database error"}`}
          ok={dbReady}
        />
        <SystemTile
          icon={Bot}
          label="LLM"
          value={llmReady ? health.llm.model : "Not configured"}
          detail={llmReady ? "OpenAI-compatible chat and JSON mode" : "Set LLM_API_KEY to enable autopilot"}
          ok={llmReady}
        />
        <SystemTile
          icon={Coins}
          label="Embeddings"
          value={`${health.embeddings.provider} · ${health.embeddings.dimension}d`}
          detail={health.embeddings.provider === "hash" ? "Local deterministic vectors" : health.embeddings.model}
          ok
        />
        <SystemTile
          icon={HardDrive}
          label="Object storage"
          value={health.storage.backend}
          detail={health.storage.backend === "s3" ? "S3-compatible bucket configured" : "PostgreSQL BYTEA fallback"}
          ok
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle>Skill invocation buffer</CardTitle>
                <CardDescription>Flushes to PostgreSQL on a short interval.</CardDescription>
              </div>
              <Activity className="h-4 w-4 text-violet-500" />
            </div>
          </CardHeader>
          <CardContent>
            <div className="flex items-end gap-2">
              <span className="text-3xl font-semibold tracking-tight">
                {formatNumber(queues.skill_invocations.pending)}
              </span>
              <span className="mb-1 text-[11px] text-muted-foreground">pending</span>
            </div>
            <div className="mt-4 space-y-2 text-[10px]">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Flush interval</span>
                <span className="font-mono">{queues.skill_invocations.flush_interval_seconds}s</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Last flush</span>
                <span>{relativeTime(queues.skill_invocations.last_flush_at)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Flushed this process</span>
                <span className="font-mono">{formatNumber(queues.skill_invocations.flushed_total)}</span>
              </div>
            </div>
            <div className="mt-3 rounded-lg border border-violet-100 bg-violet-50/50 p-2.5 text-[10px] leading-relaxed text-violet-900/70">
              Each record is kept in memory until the next flush. Failed flushes are retried with records restored.
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle>Tool counters</CardTitle>
                <CardDescription>Cached with and without the agent id.</CardDescription>
              </div>
              <Timer className="h-4 w-4 text-cyan-500" />
            </div>
          </CardHeader>
          <CardContent>
            <div className="flex items-end gap-2">
              <span className="text-3xl font-semibold tracking-tight">
                {formatNumber(queues.tool_calls.pending)}
              </span>
              <span className="mb-1 text-[11px] text-muted-foreground">pending calls</span>
            </div>
            <div className="mt-4 space-y-2 text-[10px]">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Flush interval</span>
                <span className="font-mono">{queues.tool_calls.flush_interval_seconds}s</span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Pending errors</span>
                <span className={queues.tool_calls.pending_errors ? "text-rose-600" : ""}>
                  {formatNumber(queues.tool_calls.pending_errors)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted-foreground">Last flush</span>
                <span>{relativeTime(queues.tool_calls.last_flush_at)}</span>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap gap-1">
              {Object.entries(queues.tool_calls.by_tool ?? {})
                .slice(0, 6)
                .map(([toolId, entry]: [string, any]) => (
                  <span
                    key={toolId}
                    className="rounded-full border border-border bg-card px-2 py-0.5 font-mono text-[9px] text-muted-foreground"
                  >
                    tool {toolId}: {entry.count}
                  </span>
                ))}
              {Object.keys(queues.tool_calls.by_tool ?? {}).length === 0 ? (
                <span className="text-[10px] text-muted-foreground">No buffered tool calls.</span>
              ) : null}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <div>
                <CardTitle>Conversion worker</CardTitle>
                <CardDescription>Fixed hourly schedule.</CardDescription>
              </div>
              <Clock3 className="h-4 w-4 text-amber-500" />
            </div>
          </CardHeader>
          <CardContent className="space-y-2 text-[10px]">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Next run</span>
              <span>{formatDateTime(queues.scheduler.next_run_at)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Last attempt</span>
              <span>{formatDateTime(queues.scheduler.last_attempt_at)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Scheduled runs</span>
              <span className="font-mono">{queues.scheduler.scheduled_runs}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Workers enabled</span>
              <span>{health.workers_enabled ? "yes" : "no"}</span>
            </div>
            {queues.scheduler.last_error ? (
              <div className="mt-2 rounded-lg border border-rose-100 bg-rose-50 p-2 text-[10px] leading-relaxed text-rose-700">
                {queues.scheduler.last_error}
              </div>
            ) : (
              <div className="mt-2 rounded-lg border border-emerald-100 bg-emerald-50 p-2 text-[10px] text-emerald-700">
                Scheduler idle. No recent errors.
              </div>
            )}
            <div className="mt-2 border-t border-border/60 pt-2">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Total buffered</span>
                <span className="font-mono">{formatNumber(pendingTotal)}</span>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="overflow-hidden">
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>LLM accounting</CardTitle>
              <CardDescription>Every call with tokens, duration and success.</CardDescription>
            </div>
            <Badge variant="outline" className="font-mono text-[10px]">
              {formatNumber(summary.tool_calls.flushed)} tool calls
            </Badge>
          </CardHeader>
          <CardContent className="px-0 pb-0">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/30 hover:bg-muted/30">
                  <TableHead className="pl-5">Purpose</TableHead>
                  <TableHead>Tokens</TableHead>
                  <TableHead>Latency</TableHead>
                  <TableHead className="pr-5 text-right">Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {calls.slice(0, 8).map((call) => (
                  <TableRow key={call.id}>
                    <TableCell className="pl-5">
                      <p className="font-mono text-[10px]">{call.purpose}</p>
                      <p className="text-[9px] text-muted-foreground">{relativeTime(call.created_at)}</p>
                    </TableCell>
                    <TableCell className="font-mono text-[10px] text-muted-foreground">
                      {formatNumber(call.tokens_in)} / {formatNumber(call.tokens_out)}
                    </TableCell>
                    <TableCell className="text-[10px]">{formatDuration(call.duration_ms)}</TableCell>
                    <TableCell className="pr-5">
                      <div className="flex justify-end">
                        {call.success ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                        ) : (
                          <XCircle className="h-3.5 w-3.5 text-rose-500" />
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
                {calls.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={4} className="py-8 text-center text-xs text-muted-foreground">
                      No LLM calls recorded.
                    </TableCell>
                  </TableRow>
                ) : null}
              </TableBody>
            </Table>
          </CardContent>
        </Card>

        <Card className="overflow-hidden">
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Audit health</CardTitle>
              <CardDescription>Script vs direct-skill comparisons.</CardDescription>
            </div>
            <Badge variant={summary.audits.pass_rate !== null && summary.audits.pass_rate >= 0.9 ? "success" : "warning"}>
              {formatPercent(summary.audits.pass_rate)} pass
            </Badge>
          </CardHeader>
          <CardContent className="px-0 pb-0">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/30 hover:bg-muted/30">
                  <TableHead className="pl-5">Tool</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead>When</TableHead>
                  <TableHead className="pr-5 text-right">Result</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {audits.slice(0, 8).map((audit) => (
                  <TableRow key={audit.id}>
                    <TableCell className="pl-5 font-mono text-[10px]">{audit.tool_name}</TableCell>
                    <TableCell className="max-w-[220px] truncate text-[10px] text-muted-foreground" title={audit.reason}>
                      {audit.reason}
                    </TableCell>
                    <TableCell className="text-[10px] text-muted-foreground">{relativeTime(audit.created_at)}</TableCell>
                    <TableCell className="pr-5">
                      <div className="flex justify-end">
                        <Badge variant={audit.success ? "success" : "danger"}>
                          {audit.success ? "pass" : "fail"}
                        </Badge>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
                {audits.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={4} className="py-8 text-center text-xs text-muted-foreground">
                      No audits recorded.
                    </TableCell>
                  </TableRow>
                ) : null}
              </TableBody>
            </Table>
            <div className="border-t border-border/70 p-4">
              <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                <span>Audit pass rate</span>
                <span>
                  {formatNumber(summary.audits.passed)} / {formatNumber(summary.audits.total)}
                </span>
              </div>
              <Progress
                value={(summary.audits.pass_rate ?? 0) * 100}
                className="mt-1.5"
                indicatorClassName={summary.audits.pass_rate !== null && summary.audits.pass_rate >= 0.9 ? "bg-emerald-500" : "bg-amber-500"}
              />
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Conversion event log</CardTitle>
            <CardDescription>Recent worker decisions across all skills.</CardDescription>
          </div>
          <GitBranch className="h-4 w-4 text-muted-foreground" />
        </CardHeader>
        <CardContent>
          <div className="grid gap-x-8 gap-y-3 md:grid-cols-2">
            {events.slice(0, 12).map((event) => {
              const failed = event.event.includes("failed") || event.event.includes("error");
              return (
                <div key={event.id} className="flex items-start gap-2.5">
                  <span
                    className={cn(
                      "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full",
                      failed ? "bg-rose-500" : event.event === "published" ? "bg-emerald-500" : "bg-sky-500",
                    )}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px]">
                      <span className="font-mono font-medium">{event.skill_name}</span>
                      <span className="text-muted-foreground"> · {event.event.replace(/_/g, " ")}</span>
                    </p>
                    <p className="mt-0.5 text-[10px] text-muted-foreground">
                      {formatDateTime(event.created_at)}
                      {event.detail?.reason ? ` · ${String(event.detail.reason).slice(0, 100)}` : ""}
                    </p>
                  </div>
                </div>
              );
            })}
            {events.length === 0 ? (
              <p className="col-span-full py-6 text-center text-xs text-muted-foreground">No conversion events yet.</p>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-3 text-[10px] text-muted-foreground sm:grid-cols-3">
        <div className="flex items-center gap-2">
          <Database className="h-3 w-3" />
          pgvector {health.database.extensions.vector ?? "missing"} · pg_search{" "}
          {health.database.extensions.pg_search ?? "missing"}
        </div>
        <div className="flex items-center gap-2">
          <Timer className="h-3 w-3" />
          Metrics flush intervals are configured in PostgreSQL, not environment variables.
        </div>
        <div className="flex items-center gap-2">
          <Server className="h-3 w-3" />
          Last health check {relativeTime(health.time)}
        </div>
      </div>
    </div>
  );
}

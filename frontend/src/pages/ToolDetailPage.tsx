import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowUpRight,
  Boxes,
  Braces,
  CheckCircle2,
  Code2,
  GitBranch,
  History,
  Loader2,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Terminal,
  Timer,
  XCircle,
} from "lucide-react";
import { api } from "@/lib/api";
import type { ToolDetail } from "@/lib/types";
import {
  cn,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
  relativeTime,
  schemaExample,
} from "@/lib/utils";
import { ErrorState, LoadingState } from "@/components/States";
import { CodeBlock } from "@/components/CodeBlock";
import { InvokeDialog } from "@/components/InvokeDialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function ToolDetailPage() {
  const { toolId } = useParams();
  const id = Number(toolId);
  const [tool, setTool] = useState<ToolDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("overview");

  const load = useCallback(async () => {
    setError(null);
    try {
      setTool(await api.tool(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return (
      <div className="space-y-6">
        <Link to="/tools" className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Tools
        </Link>
        <LoadingState label="Loading tool" />
      </div>
    );
  }
  if (error || !tool) {
    return (
      <div className="space-y-6">
        <Link to="/tools" className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Tools
        </Link>
        <ErrorState message={error ?? "Tool not found"} onRetry={load} />
      </div>
    );
  }

  const metrics = tool.metrics;
  const auditProgress = tool.audit_interval
    ? Math.min(100, (tool.runs_since_audit / tool.audit_interval) * 100)
    : 0;
  const invokeTrigger = (
    <Button size="sm">
      <Play className="h-3.5 w-3.5" /> Invoke tool
    </Button>
  );

  return (
    <div className="page-enter space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
        <Link to="/tools" className="inline-flex items-center gap-1 hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Tools
        </Link>
        <span>/</span>
        <span className="font-mono text-foreground">{tool.name}</span>
      </div>

      <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-mono text-2xl font-semibold tracking-tight">{tool.name}</h1>
            <Badge variant={tool.status === "active" ? "success" : tool.status === "degraded" ? "warning" : "muted"}>
              {tool.status}
            </Badge>
            <Badge variant="outline" className="font-mono text-[10px]">
              v{tool.version}
            </Badge>
          </div>
          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-muted-foreground">{tool.description}</p>
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            {tool.tags.map((tag) => (
              <Badge key={tag} variant="secondary" className="font-normal">
                {tag}
              </Badge>
            ))}
            <span className="ml-1 text-[10px] text-muted-foreground">
              {formatNumber(tool.use_count)} total calls · last {relativeTime(tool.last_used_at)}
            </span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {tool.llm_audits_enabled ? (
            <InvokeDialog
              title={`Audit ${tool.name}`}
              description="Runs the tool script, then executes the source skill directly with the LLM and compares both outputs. An audit row is stored."
              inputSchema={tool.input_schema}
              run={(input) =>
                api.auditTool(tool.id, input).then((result) => {
                  window.setTimeout(load, 1200);
                  return result;
                })
              }
              trigger={
                <Button variant="outline" size="sm">
                  <ShieldCheck className="h-3.5 w-3.5" /> Audit
                </Button>
              }
            />
          ) : (
            <Button variant="outline" size="sm" disabled title="Set LLM_API_KEY to enable audits">
              <ShieldCheck className="h-3.5 w-3.5" /> Audit
            </Button>
          )}
          <InvokeDialog
            title={`Invoke ${tool.name}`}
            description="Runs the stored Python script in an isolated process. The call is counted per agent and flushed to PostgreSQL."
            inputSchema={tool.input_schema}
            run={(input, agentId) =>
              api.invokeTool(tool.id, input, agentId).then((result) => {
                window.setTimeout(load, 1200);
                return result;
              })
            }
            trigger={invokeTrigger}
          />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            <Boxes className="h-3 w-3" /> Calls
          </div>
          <p className="mt-1 text-xl font-semibold">{formatNumber(metrics.total_calls)}</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">{formatNumber(tool.pending_count)} buffered</p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            <CheckCircle2 className="h-3 w-3" /> Success
          </div>
          <p className="mt-1 text-xl font-semibold">{formatPercent(metrics.success_rate)}</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">{formatNumber(metrics.errors)} errors</p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            <Timer className="h-3 w-3" /> Avg runtime
          </div>
          <p className="mt-1 text-xl font-semibold">{formatDuration(metrics.avg_duration_ms)}</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">script execution only</p>
        </Card>
        <Card className="p-4">
          <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            <ShieldCheck className="h-3 w-3" /> Audit pass
          </div>
          <p className="mt-1 text-xl font-semibold">{formatPercent(tool.audit_summary.pass_rate)}</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">{tool.audit_summary.total} audits recorded</p>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="min-w-0 xl:col-span-2">
          <Tabs value={tab} onValueChange={setTab}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <TabsList>
                <TabsTrigger value="overview" className="gap-1.5">
                  <Sparkles className="h-3 w-3" /> Overview
                </TabsTrigger>
                <TabsTrigger value="schema" className="gap-1.5">
                  <Braces className="h-3 w-3" /> Schema
                </TabsTrigger>
                <TabsTrigger value="audits" className="gap-1.5">
                  <GitBranch className="h-3 w-3" /> Audits
                </TabsTrigger>
                <TabsTrigger value="calls" className="gap-1.5">
                  <History className="h-3 w-3" /> Calls
                </TabsTrigger>
              </TabsList>
              <Button variant="ghost" size="sm" onClick={load}>
                <RefreshCw className="h-3 w-3" /> Refresh
              </Button>
            </div>

            <TabsContent value="overview" className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle>What this tool does</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm leading-relaxed text-muted-foreground">{tool.description}</p>
                  {tool.skill_id ? (
                    <Link
                      to={`/skills/${tool.skill_id}`}
                      className="mt-4 inline-flex items-center gap-1.5 rounded-lg border border-border bg-muted/30 px-3 py-2 text-[11px] font-medium hover:border-violet-200 hover:text-primary"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-violet-500" />
                      Source skill: {tool.source_skill_name}
                      <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  ) : null}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Direct execution economics</CardTitle>
                  <CardDescription>
                    Captured from the last {tool.direct_stats?.sample_size ?? 0} direct runs before compilation.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {tool.direct_stats ? (
                    <div className="grid gap-3 sm:grid-cols-2">
                      {[
                        ["Average tokens in", formatNumber(tool.direct_stats.tokens_in.avg)],
                        ["Average tokens out", formatNumber(tool.direct_stats.tokens_out.avg)],
                        ["P90 tokens in", formatNumber(tool.direct_stats.tokens_in.p90)],
                        ["P90 tokens out", formatNumber(tool.direct_stats.tokens_out.p90)],
                        ["Average latency", formatDuration(tool.direct_stats.latency_ms.avg)],
                        ["Max latency", formatDuration(tool.direct_stats.latency_ms.max)],
                      ].map(([label, value]) => (
                        <div
                          key={label}
                          className="flex items-center justify-between rounded-lg border border-border/70 bg-muted/20 px-3 py-2"
                        >
                          <span className="text-[11px] text-muted-foreground">{label}</span>
                          <span className="font-mono text-[11px] font-medium">{value}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-muted-foreground">No direct stats recorded.</p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardTitle>Invocation contract</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="rounded-lg border border-border/70 bg-muted/20 p-3">
                    <p className="text-[11px] font-medium">POST /api/v1/tools/{tool.id}/invoke</p>
                    <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                      Send <span className="font-mono">{"{ input, agent_id }"}</span>. The script receives the
                      input JSON on stdin and returns JSON on stdout. Every call is buffered in memory with and
                      without the agent id.
                    </p>
                  </div>
                  <CodeBlock
                    className="mt-3"
                    code={JSON.stringify(
                      { input: schemaExample(tool.input_schema), agent_id: "my-agent" },
                      null,
                      2,
                    )}
                    language="request"
                    maxHeight="14rem"
                  />
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="schema" className="space-y-4">
              <div className="grid gap-4 md:grid-cols-2">
                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2">
                      <Code2 className="h-3.5 w-3.5 text-violet-500" /> Input
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <CodeBlock code={JSON.stringify(tool.input_schema, null, 2)} language="JSON Schema" maxHeight="22rem" />
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2">
                      <Code2 className="h-3.5 w-3.5 text-cyan-500" /> Output
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <CodeBlock code={JSON.stringify(tool.output_schema, null, 2)} language="JSON Schema" maxHeight="22rem" />
                  </CardContent>
                </Card>
              </div>
            </TabsContent>

            <TabsContent value="audits">
              <Card className="overflow-hidden">
                <CardHeader className="flex-row items-center justify-between space-y-0">
                  <div>
                    <CardTitle>Direct-skill audits</CardTitle>
                    <CardDescription>
                      Every {tool.audit_interval} calls, the worker compares the script to a direct skill run.
                    </CardDescription>
                  </div>
                  <Badge variant={tool.status === "active" ? "success" : "warning"}>{tool.status}</Badge>
                </CardHeader>
                <CardContent className="px-0 pb-0">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-muted/30 hover:bg-muted/30">
                        <TableHead className="pl-5">Time</TableHead>
                        <TableHead>Result</TableHead>
                        <TableHead>Reason</TableHead>
                        <TableHead className="pr-5 text-right">Tokens</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {tool.audits.map((audit) => (
                        <TableRow key={audit.id}>
                          <TableCell className="pl-5 text-[11px] text-muted-foreground">
                            {formatDateTime(audit.created_at)}
                          </TableCell>
                          <TableCell>
                            <span
                              className={cn(
                                "inline-flex items-center gap-1.5 text-[11px] font-medium",
                                audit.success ? "text-emerald-700" : "text-rose-700",
                              )}
                            >
                              {audit.success ? <CheckCircle2 className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}
                              {audit.success ? "Match" : "Mismatch"}
                            </span>
                          </TableCell>
                          <TableCell className="max-w-[360px] truncate text-[11px] text-muted-foreground">
                            {audit.reason}
                          </TableCell>
                          <TableCell className="pr-5 text-right text-[11px]">
                            {formatNumber(audit.tokens_in + audit.tokens_out)}
                          </TableCell>
                        </TableRow>
                      ))}
                      {tool.audits.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={4} className="py-10 text-center text-xs text-muted-foreground">
                            No audits have run yet. They require LLM_API_KEY.
                          </TableCell>
                        </TableRow>
                      ) : null}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="calls">
              <Card className="overflow-hidden">
                <CardHeader>
                  <CardTitle>Recent call aggregates</CardTitle>
                  <CardDescription>Rows are flushed from the in-memory counters every 5 minutes.</CardDescription>
                </CardHeader>
                <CardContent className="px-0 pb-0">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-muted/30 hover:bg-muted/30">
                        <TableHead className="pl-5">Time</TableHead>
                        <TableHead>Agent</TableHead>
                        <TableHead>Calls</TableHead>
                        <TableHead>Success</TableHead>
                        <TableHead className="pr-5 text-right">Avg runtime</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {tool.recent_invocations.map((invocation) => (
                        <TableRow key={invocation.id}>
                          <TableCell className="pl-5 text-[11px] text-muted-foreground">
                            {formatDateTime(invocation.created_at)}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            {invocation.agent_id ?? "unattributed"}
                          </TableCell>
                          <TableCell className="text-[11px]">{formatNumber(invocation.count)}</TableCell>
                          <TableCell className="text-[11px]">
                            {formatPercent(invocation.success_count / Math.max(invocation.count, 1))}
                          </TableCell>
                          <TableCell className="pr-5 text-right text-[11px]">
                            {formatDuration(invocation.total_duration_ms / Math.max(invocation.count, 1))}
                          </TableCell>
                        </TableRow>
                      ))}
                      {tool.recent_invocations.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={5} className="py-10 text-center text-xs text-muted-foreground">
                            No calls flushed yet.
                          </TableCell>
                        </TableRow>
                      ) : null}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Health</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-muted-foreground">Status</span>
                <Badge variant={tool.status === "active" ? "success" : tool.status === "degraded" ? "warning" : "muted"}>
                  {tool.status}
                </Badge>
              </div>
              <div>
                <div className="mb-1 flex justify-between text-[10px] text-muted-foreground">
                  <span>Next audit</span>
                  <span>
                    {tool.runs_since_audit}/{tool.audit_interval}
                  </span>
                </div>
                <Progress value={auditProgress} indicatorClassName="bg-cyan-500" />
              </div>
              <div className="rounded-lg border border-border bg-muted/25 p-3 text-[10px] leading-relaxed text-muted-foreground">
                <p className="font-medium text-foreground">How audit works</p>
                <p className="mt-1">
                  The script runs first. Then the source skill runs directly with the same input. A judge compares
                  both outputs. A mismatch marks the tool degraded.
                </p>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Definition</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 text-[11px]">
              {[
                ["Version", `v${tool.version}`],
                ["Tool ID", String(tool.id)],
                ["Skill ID", tool.skill_id ? String(tool.skill_id) : "detached"],
                ["Audit interval", `${tool.audit_interval} calls`],
                ["Created", formatDateTime(tool.created_at)],
                ["Updated", formatDateTime(tool.updated_at)],
              ].map(([label, value]) => (
                <div key={label} className="flex items-center justify-between gap-3">
                  <span className="text-muted-foreground">{label}</span>
                  <span className="font-mono text-[10px]">{value}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          <div className="rounded-xl border border-border bg-muted/25 p-3 text-[10px] leading-relaxed text-muted-foreground">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-foreground">
              <Terminal className="h-3 w-3 text-violet-500" /> Deterministic path
            </div>
            Tool calls do not use LLM tokens. Only audits and conversions create LLM usage.
          </div>
        </div>
      </div>
    </div>
  );
}

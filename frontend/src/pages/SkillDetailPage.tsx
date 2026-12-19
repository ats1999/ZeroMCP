import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  Clock3,
  Code2,
  Download,
  FileCode2,
  FileText,
  GitBranch,
  History,
  Loader2,
  Play,
  RefreshCw,
  Sparkles,
  Terminal,
  Workflow,
  XCircle,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { ConversionStatus, SkillDetail } from "@/lib/types";
import {
  cn,
  formatDateTime,
  formatDuration,
  formatNumber,
  relativeTime,
  stateMeta,
} from "@/lib/utils";
import { StateBadge } from "@/components/StateBadge";
import { ErrorState, LoadingState } from "@/components/States";
import { CodeBlock } from "@/components/CodeBlock";
import { InvokeDialog } from "@/components/InvokeDialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

function StatTile({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div className="rounded-lg border border-border/80 bg-muted/20 p-3">
      <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold tracking-tight">{value}</p>
      {hint ? <p className="mt-0.5 text-[10px] text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

export function SkillDetailPage() {
  const { skillId } = useParams();
  const id = Number(skillId);
  const [skill, setSkill] = useState<SkillDetail | null>(null);
  const [status, setStatus] = useState<ConversionStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("overview");
  const [converting, setConverting] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [detail, conversionStatus] = await Promise.all([
        api.skill(id),
        api.conversions().catch(() => null),
      ]);
      setSkill(detail);
      setStatus(conversionStatus);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const convert = async () => {
    setConverting(true);
    try {
      await api.convertSkill(id, true);
      toast.info("Conversion queued", {
        description: "The worker is analyzing this skill. This page refreshes in a few seconds.",
      });
      window.setTimeout(load, 3500);
      window.setTimeout(load, 9000);
    } catch (err) {
      toast.error("Could not start conversion", {
        description: err instanceof Error ? err.message : "Unknown error",
      });
    } finally {
      setConverting(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <Link to="/skills" className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Skills
        </Link>
        <LoadingState label="Loading skill" />
      </div>
    );
  }
  if (error || !skill) {
    return (
      <div className="space-y-6">
        <Link to="/skills" className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Skills
        </Link>
        <ErrorState message={error ?? "Skill not found"} onRetry={load} />
      </div>
    );
  }

  const stats = skill.direct_stats;
  const canConvert = ["idle", "failed"].includes(skill.conversion_state) && status?.llm_configured;
  const canRun = skill.conversion_state !== "not_scriptable";
  const lifecycleCopy: Record<string, string> = {
    idle: "Waiting for enough hourly use or a manual analysis.",
    analyzing: "An agent is deciding whether this skill is deterministic.",
    generating: "A Python script is being written and verified.",
    shadow: `The script is being checked in shadow mode. ${skill.shadow_successes}/${skill.shadow_target} verified runs.`,
    published: "This skill is a stable, published tool.",
    not_scriptable: "This skill needs live external context or human judgement. It stays a skill.",
    failed: "The last conversion attempt failed. You can retry it.",
  };

  return (
    <div className="page-enter space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
        <Link to="/skills" className="inline-flex items-center gap-1 hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Skills
        </Link>
        <span>/</span>
        <span className="font-mono text-foreground">{skill.name}</span>
      </div>

      <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-mono text-2xl font-semibold tracking-tight">{skill.name}</h1>
            <StateBadge state={skill.conversion_state} />
            <Badge variant="outline" className="font-mono text-[10px]">
              v{skill.version}
            </Badge>
          </div>
          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-muted-foreground">{skill.description}</p>
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            {skill.tags.map((tag) => (
              <Badge key={tag} variant="secondary" className="font-normal">
                {tag}
              </Badge>
            ))}
            <span className="ml-1 text-[10px] text-muted-foreground">by {skill.author ?? "unknown"}</span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canRun ? (
            <InvokeDialog
              title={`Run ${skill.name}`}
              description={
                skill.conversion_state === "published"
                  ? "This skill is compiled. The published tool runs and the call is recorded per agent."
                  : "This runs the skill directly with the configured LLM. Token usage is recorded in the skill invocation table."
              }
              inputSchema={skill.input_schema}
              run={(input, agentId) =>
                api.runSkill(skill.id, input, agentId).then((result) => {
                  window.setTimeout(load, 1500);
                  return result;
                })
              }
              trigger={
                <Button size="sm" variant="outline">
                  <Play className="h-3.5 w-3.5" /> Test run
                </Button>
              }
            />
          ) : null}
          <Button variant="outline" size="sm" asChild>
            <a href={skill.bundle_url} download>
              <Download className="h-3.5 w-3.5" /> Bundle
            </a>
          </Button>
          {skill.script_url ? (
            <Button variant="outline" size="sm" asChild>
              <a href={skill.script_url} download>
                <Terminal className="h-3.5 w-3.5" /> Script
              </a>
            </Button>
          ) : null}
          <Button
            size="sm"
            onClick={convert}
            disabled={!canConvert || converting || status?.running}
            title={
              !status?.llm_configured
                ? "Set LLM_API_KEY in the environment to enable conversion"
                : "Run analysis now"
            }
          >
            {converting || status?.running ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Zap className="h-3.5 w-3.5" />
            )}
            {converting ? "Queuing" : "Analyze now"}
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className="p-4">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Total uses</p>
          <p className="mt-1 text-xl font-semibold">{formatNumber(skill.use_count ?? 0)}</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">{relativeTime(skill.last_used_at)}</p>
        </Card>
        <Card className="p-4">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
            {skill.conversion_state === "shadow" ? "Shadow progress" : "Direct sample"}
          </p>
          <p className="mt-1 text-xl font-semibold">
            {skill.conversion_state === "shadow"
              ? `${skill.shadow_successes}/${skill.shadow_target}`
              : formatNumber(stats.sample_size)}
          </p>
          {skill.conversion_state === "shadow" ? (
            <Progress
              value={(skill.shadow_successes / Math.max(skill.shadow_target, 1)) * 100}
              className="mt-2 h-1"
              indicatorClassName="bg-violet-500"
            />
          ) : (
            <p className="mt-0.5 text-[10px] text-muted-foreground">successful direct calls</p>
          )}
        </Card>
        <Card className="p-4">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Token average</p>
          <p className="mt-1 text-xl font-semibold">{formatNumber(stats.total_tokens.avg, true)}</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">
            p90 {formatNumber(stats.total_tokens.p90, true)} · last {stats.window}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Compiled script</p>
          <p className="mt-1 text-xl font-semibold">
            {skill.has_script ? `v${skill.script_version}` : "—"}
          </p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">
            {skill.has_script ? "stored and executable" : "not generated yet"}
          </p>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="min-w-0 xl:col-span-2">
          <Tabs value={tab} onValueChange={setTab}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <TabsList>
                <TabsTrigger value="overview" className="gap-1.5">
                  <BookOpen className="h-3 w-3" /> Overview
                </TabsTrigger>
                <TabsTrigger value="instructions" className="gap-1.5">
                  <FileText className="h-3 w-3" /> Instructions
                </TabsTrigger>
                <TabsTrigger value="runs" className="gap-1.5">
                  <History className="h-3 w-3" /> Runs
                </TabsTrigger>
                <TabsTrigger value="pipeline" className="gap-1.5">
                  <Workflow className="h-3 w-3" /> Pipeline
                </TabsTrigger>
              </TabsList>
              <Button variant="ghost" size="sm" onClick={load}>
                <RefreshCw className="h-3 w-3" /> Refresh
              </Button>
            </div>

            <TabsContent value="overview" className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle>What this skill does</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm leading-relaxed text-muted-foreground">{skill.description}</p>
                  {skill.conversion_reason ? (
                    <div className="mt-4 rounded-lg border border-violet-100 bg-violet-50/50 p-3">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-violet-700">
                        Conversion assessment
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-violet-900/80">{skill.conversion_reason}</p>
                    </div>
                  ) : null}
                  {skill.conversion_error ? (
                    <div className="mt-4 rounded-lg border border-rose-100 bg-rose-50 p-3">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-rose-700">
                        Last error
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-rose-900/80">{skill.conversion_error}</p>
                    </div>
                  ) : null}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Direct execution economics</CardTitle>
                  <CardDescription>
                    Last {stats.sample_size} successful direct runs. Stored when this skill was compiled.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-4 gap-2 border-b border-border pb-2 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                    <span>Metric</span>
                    <span className="text-right">Avg</span>
                    <span className="text-right">Min</span>
                    <span className="text-right">Max</span>
                  </div>
                  <div className="grid grid-cols-4 gap-2 border-b border-border/60 py-2 text-xs">
                    <span className="text-muted-foreground">Tokens in</span>
                    <span className="text-right font-medium">{formatNumber(stats.tokens_in.avg)}</span>
                    <span className="text-right text-muted-foreground">{formatNumber(stats.tokens_in.min)}</span>
                    <span className="text-right text-muted-foreground">{formatNumber(stats.tokens_in.max)}</span>
                  </div>
                  <div className="grid grid-cols-4 gap-2 border-b border-border/60 py-2 text-xs">
                    <span className="text-muted-foreground">Tokens out</span>
                    <span className="text-right font-medium">{formatNumber(stats.tokens_out.avg)}</span>
                    <span className="text-right text-muted-foreground">{formatNumber(stats.tokens_out.min)}</span>
                    <span className="text-right text-muted-foreground">{formatNumber(stats.tokens_out.max)}</span>
                  </div>
                  <div className="grid grid-cols-4 gap-2 py-2 text-xs">
                    <span className="text-muted-foreground">Latency</span>
                    <span className="text-right font-medium">{formatDuration(stats.latency_ms.avg)}</span>
                    <span className="text-right text-muted-foreground">{formatDuration(stats.latency_ms.min)}</span>
                    <span className="text-right text-muted-foreground">{formatDuration(stats.latency_ms.max)}</span>
                  </div>
                  <div className="mt-3 flex items-center justify-between rounded-lg bg-muted/30 px-3 py-2 text-[10px] text-muted-foreground">
                    <span>90th percentile tokens in / out</span>
                    <span className="font-mono">
                      {formatNumber(stats.tokens_in.p90)} / {formatNumber(stats.tokens_out.p90)}
                    </span>
                  </div>
                </CardContent>
              </Card>

              <div className="grid gap-4 md:grid-cols-2">
                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2">
                      <Code2 className="h-3.5 w-3.5 text-violet-500" /> Input schema
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <CodeBlock
                      code={skill.input_schema ? JSON.stringify(skill.input_schema, null, 2) : "Not generated yet."}
                      language="JSON Schema"
                      maxHeight="16rem"
                    />
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2">
                      <Code2 className="h-3.5 w-3.5 text-cyan-500" /> Output schema
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <CodeBlock
                      code={skill.output_schema ? JSON.stringify(skill.output_schema, null, 2) : "Not generated yet."}
                      language="JSON Schema"
                      maxHeight="16rem"
                    />
                  </CardContent>
                </Card>
              </div>

              {skill.tool ? (
                <Card className="border-emerald-200/70 bg-emerald-50/30">
                  <CardContent className="flex flex-wrap items-center gap-3 p-4">
                    <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-emerald-200 bg-emerald-50">
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-medium">Compiled tool is live</p>
                      <p className="text-[11px] text-muted-foreground">
                        {formatNumber(skill.tool.use_count)} calls · {skill.tool.status} · audit interval{" "}
                        {skill.tool.audit_interval}
                      </p>
                    </div>
                    <Button variant="outline" size="sm" asChild>
                      <Link to={`/tools/${skill.tool.id}`}>
                        Open tool <ArrowUpRight className="h-3 w-3" />
                      </Link>
                    </Button>
                  </CardContent>
                </Card>
              ) : null}
            </TabsContent>

            <TabsContent value="instructions">
              <Card>
                <CardHeader className="flex-row items-center justify-between space-y-0">
                  <div>
                    <CardTitle>SKILL.md instructions</CardTitle>
                    <CardDescription>The natural-language contract used by agents and the compiler.</CardDescription>
                  </div>
                  <Badge variant="outline" className="font-mono text-[10px]">
                    {skill.file_manifest.length + 1} files
                  </Badge>
                </CardHeader>
                <CardContent>
                  <div className="markdown-body max-w-none">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{skill.content}</ReactMarkdown>
                  </div>
                  {skill.file_manifest.length > 0 ? (
                    <div className="mt-6 border-t border-border pt-4">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                        Supporting files
                      </p>
                      <div className="mt-2 space-y-1.5">
                        {skill.file_manifest.map((file) => (
                          <div
                            key={file.path}
                            className="flex items-center gap-2 rounded-md border border-border/70 px-2.5 py-1.5 text-[11px]"
                          >
                            <FileCode2 className="h-3.5 w-3.5 text-muted-foreground" />
                            <span className="font-mono">{file.path}</span>
                            <span className="ml-auto text-[10px] text-muted-foreground">{formatNumber(file.size)} B</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="runs">
              <Card className="overflow-hidden">
                <CardHeader className="flex-row items-center justify-between space-y-0">
                  <div>
                    <CardTitle>Recent invocations</CardTitle>
                    <CardDescription>Latest 20 runs reported for this skill.</CardDescription>
                  </div>
                  <Button variant="ghost" size="sm" asChild>
                    <Link to="/invocations">
                      All invocations <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  </Button>
                </CardHeader>
                <CardContent className="px-0 pb-0">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-muted/30 hover:bg-muted/30">
                        <TableHead className="pl-5">Time</TableHead>
                        <TableHead>Agent</TableHead>
                        <TableHead>Mode</TableHead>
                        <TableHead>Tokens</TableHead>
                        <TableHead>Latency</TableHead>
                        <TableHead className="pr-5 text-right">Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {skill.recent_invocations.map((invocation) => (
                        <TableRow key={invocation.id}>
                          <TableCell className="pl-5 text-[11px] text-muted-foreground">
                            {formatDateTime(invocation.created_at)}
                          </TableCell>
                          <TableCell className="font-mono text-[11px]">
                            {invocation.agent_id ?? "unattributed"}
                          </TableCell>
                          <TableCell>
                            <Badge variant="outline" className="font-mono text-[10px]">
                              {invocation.execution_mode}
                            </Badge>
                          </TableCell>
                          <TableCell className="text-[11px]">
                            {formatNumber(invocation.tokens_in + invocation.tokens_out)}
                          </TableCell>
                          <TableCell className="text-[11px]">{formatDuration(invocation.latency_ms)}</TableCell>
                          <TableCell className="pr-5 text-right">
                            {invocation.success ? (
                              <CheckCircle2 className="ml-auto h-3.5 w-3.5 text-emerald-500" />
                            ) : (
                              <XCircle className="ml-auto h-3.5 w-3.5 text-rose-500" />
                            )}
                          </TableCell>
                        </TableRow>
                      ))}
                      {skill.recent_invocations.length === 0 ? (
                        <TableRow>
                          <TableCell colSpan={6} className="py-10 text-center text-xs text-muted-foreground">
                            No invocations recorded yet.
                          </TableCell>
                        </TableRow>
                      ) : null}
                    </TableBody>
                  </Table>
                </CardContent>
              </Card>
            </TabsContent>

            <TabsContent value="pipeline">
              <Card>
                <CardHeader>
                  <CardTitle>Lifecycle events</CardTitle>
                  <CardDescription>Every analysis, generation, shadow check and publish decision.</CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="relative space-y-4 before:absolute before:bottom-2 before:left-[11px] before:top-2 before:w-px before:bg-border">
                    {skill.events.map((event) => {
                      const failed = event.event.includes("failed") || event.event.includes("error");
                      const done = [
                        "published",
                        "generation_verified",
                        "shadow_completed",
                        "analysis_completed",
                        "registered",
                      ].includes(event.event);
                      return (
                        <div key={event.id} className="relative flex gap-3">
                          <div
                            className={cn(
                              "relative z-10 mt-0.5 flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-full border bg-card",
                              failed
                                ? "border-rose-200 text-rose-500"
                                : done
                                  ? "border-emerald-200 text-emerald-500"
                                  : "border-border text-muted-foreground",
                            )}
                          >
                            {failed ? (
                              <XCircle className="h-3 w-3" />
                            ) : done ? (
                              <CheckCircle2 className="h-3 w-3" />
                            ) : (
                              <GitBranch className="h-3 w-3" />
                            )}
                          </div>
                          <div className="min-w-0 flex-1 pb-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <p className="text-xs font-medium capitalize">{event.event.replace(/_/g, " ")}</p>
                              <span className="text-[10px] text-muted-foreground">
                                {formatDateTime(event.created_at)}
                              </span>
                            </div>
                            {event.detail?.reason ? (
                              <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                                {String(event.detail.reason)}
                              </p>
                            ) : Object.keys(event.detail ?? {}).length ? (
                              <p className="mt-1 truncate font-mono text-[10px] text-muted-foreground">
                                {JSON.stringify(event.detail)}
                              </p>
                            ) : null}
                          </div>
                        </div>
                      );
                    })}
                    {skill.events.length === 0 ? (
                      <p className="py-6 text-center text-xs text-muted-foreground">No pipeline events yet.</p>
                    ) : null}
                  </div>
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Lifecycle</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center justify-between">
                <StateBadge state={skill.conversion_state} />
                {skill.is_scriptable !== null ? (
                  <Badge variant={skill.is_scriptable ? "success" : "muted"}>
                    {skill.is_scriptable ? "Scriptable" : "Not scriptable"}
                  </Badge>
                ) : (
                  <Badge variant="warning">Unclassified</Badge>
                )}
              </div>
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                {lifecycleCopy[skill.conversion_state] ?? "Lifecycle state updated by the worker."}
              </p>
              {skill.conversion_state === "shadow" ? (
                <div>
                  <div className="mb-1 flex justify-between text-[10px] text-muted-foreground">
                    <span>Verified shadow runs</span>
                    <span>
                      {skill.shadow_successes}/{skill.shadow_target}
                    </span>
                  </div>
                  <Progress
                    value={(skill.shadow_successes / Math.max(skill.shadow_target, 1)) * 100}
                    indicatorClassName="bg-violet-500"
                  />
                </div>
              ) : null}
              {status ? (
                <div
                  className={cn(
                    "flex items-start gap-2 rounded-lg border p-2.5",
                    status.llm_configured
                      ? "border-emerald-100 bg-emerald-50/50"
                      : "border-amber-100 bg-amber-50/50",
                  )}
                >
                  {status.llm_configured ? (
                    <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" />
                  ) : (
                    <Clock3 className="mt-0.5 h-3 w-3 shrink-0 text-amber-600" />
                  )}
                  <p className="text-[10px] leading-relaxed text-muted-foreground">
                    {status.llm_configured
                      ? `LLM ${status.llm_model} is ready. Minimum ${status.min_uses_per_hour} uses/hour triggers analysis.`
                      : "LLM is not configured. Direct runs and conversion need an API key in the environment."}
                  </p>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Metadata</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 text-[11px]">
              {[
                ["Version", `v${skill.version}`],
                ["Hash", skill.hash.slice(0, 12)],
                ["Created", formatDateTime(skill.created_at)],
                ["Updated", formatDateTime(skill.updated_at)],
                ["Last checked", formatDateTime(skill.last_checked_at)],
                ["Bundle files", String(skill.file_manifest.length + 1)],
              ].map(([label, value]) => (
                <div key={label} className="flex items-center justify-between gap-3">
                  <span className="text-muted-foreground">{label}</span>
                  <span className="truncate font-mono text-[10px] text-foreground">{value}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Downloads</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <Button variant="outline" size="sm" className="w-full justify-start" asChild>
                <a href={skill.bundle_url} download>
                  <Download className="h-3.5 w-3.5" /> Skill bundle (.zip)
                </a>
              </Button>
              {skill.script_url ? (
                <Button variant="outline" size="sm" className="w-full justify-start" asChild>
                  <a href={skill.script_url} download>
                    <Terminal className="h-3.5 w-3.5" /> Compiled script
                  </a>
                </Button>
              ) : (
                <p className="px-1 text-[10px] text-muted-foreground">No script has been generated.</p>
              )}
              <Button variant="ghost" size="sm" className="w-full justify-start" asChild>
                <Link to={`/invocations`}>
                  <History className="h-3.5 w-3.5" /> Invocation history
                </Link>
              </Button>
            </CardContent>
          </Card>

          <div className="rounded-xl border border-border bg-muted/25 p-3 text-[10px] leading-relaxed text-muted-foreground">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-foreground">
              <Sparkles className="h-3 w-3 text-violet-500" /> Compiled, not generated
            </div>
            Tools use the stored script with no LLM call. Audits re-check against direct execution on a fixed interval.
          </div>
        </div>
      </div>
    </div>
  );
}

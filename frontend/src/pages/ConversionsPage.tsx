import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock3,
  Code2,
  FlaskConical,
  Loader2,
  Play,
  RefreshCw,
  Rocket,
  Settings2,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  Workflow,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { ConversionRun, ConversionStatus, SkillSummary } from "@/lib/types";
import { cn, formatDateTime, formatNumber, relativeTime } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { StateBadge } from "@/components/StateBadge";
import { ErrorState, LoadingState } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const stages = [
  {
    key: "idle",
    label: "Used as skill",
    description: "Waiting for usage threshold",
    icon: Sparkles,
    tone: "border-slate-200 bg-slate-50 text-slate-600",
  },
  {
    key: "analysis",
    label: "Analysing",
    description: "Is it deterministic?",
    icon: Bot,
    tone: "border-sky-200 bg-sky-50 text-sky-600",
  },
  {
    key: "generating",
    label: "Compiling",
    description: "Writing and verifying",
    icon: Code2,
    tone: "border-amber-200 bg-amber-50 text-amber-600",
  },
  {
    key: "shadow",
    label: "Shadow",
    description: "100 verified runs",
    icon: FlaskConical,
    tone: "border-violet-200 bg-violet-50 text-violet-600",
  },
  {
    key: "published",
    label: "Published",
    description: "Live deterministic tool",
    icon: Rocket,
    tone: "border-emerald-200 bg-emerald-50 text-emerald-600",
  },
];

function runBadge(status: string) {
  if (status === "completed") return <Badge variant="success">Completed</Badge>;
  if (status === "running") return <Badge variant="info">Running</Badge>;
  if (status === "skipped") return <Badge variant="warning">Skipped</Badge>;
  if (status === "failed") return <Badge variant="danger">Failed</Badge>;
  return <Badge variant="muted">{status}</Badge>;
}

export function ConversionsPage() {
  const [status, setStatus] = useState<ConversionStatus | null>(null);
  const [runs, setRuns] = useState<ConversionRun[]>([]);
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [convertingId, setConvertingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [conversionStatus, runList, skillList] = await Promise.all([
        api.conversions(),
        api.conversionRuns(30),
        api.skills({ limit: 200 }),
      ]);
      setStatus(conversionStatus);
      setRuns(runList.items);
      setSkills(skillList.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const runNow = async () => {
    if (!status?.llm_configured) {
      toast.error("LLM is not configured", {
        description: "Set LLM_API_KEY in the environment before running the pipeline.",
      });
      return;
    }
    setStarting(true);
    try {
      await api.runConversion({ background: true });
      toast.info("Conversion cycle started", {
        description: "The worker is checking eligible skills. Results will appear shortly.",
      });
      window.setTimeout(load, 2500);
      window.setTimeout(load, 8000);
    } catch (err) {
      toast.error("Could not start conversion cycle", {
        description: err instanceof Error ? err.message : "Unknown error",
      });
    } finally {
      setStarting(false);
    }
  };

  const convertSkill = async (skill: SkillSummary) => {
    setConvertingId(skill.id);
    try {
      await api.convertSkill(skill.id, true);
      toast.info(`Conversion queued for ${skill.name}`);
      window.setTimeout(load, 3000);
      window.setTimeout(load, 9000);
    } catch (err) {
      toast.error("Could not queue conversion", {
        description: err instanceof Error ? err.message : "Unknown error",
      });
    } finally {
      setConvertingId(null);
    }
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Autopilot" title="Conversions" description="Loading pipeline state." />
        <LoadingState label="Reading conversion queue" />
      </div>
    );
  }
  if (error || !status) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="Autopilot" title="Conversions" />
        <ErrorState message={error ?? "No conversion data"} onRetry={load} />
      </div>
    );
  }

  const counts = status.states;
  const analysis = (counts.analyzing ?? 0) + (counts.generating ?? 0);
  const shadowSkills = skills.filter((skill) => skill.conversion_state === "shadow");
  const idleSkills = skills.filter((skill) => ["idle", "failed"].includes(skill.conversion_state));
  const lastRun = status.last_run;

  return (
    <div className="page-enter space-y-5">
      <PageHeader
        eyebrow="Autopilot"
        title="Conversions"
        description="The hourly worker finds heavily used skills, tests whether they are deterministic, compiles a script, and publishes only after shadow verification."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
            <Button
              size="sm"
              onClick={runNow}
              disabled={starting || status.running || !status.llm_configured}
              title={!status.llm_configured ? "Set LLM_API_KEY to run the pipeline" : undefined}
            >
              {starting || status.running ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              {status.running ? "Running…" : "Run now"}
            </Button>
          </>
        }
      />

      {!status.llm_configured ? (
        <div className="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50/70 p-4 sm:flex-row sm:items-center">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-amber-200 bg-amber-100">
            <TriangleAlert className="h-4 w-4 text-amber-700" />
          </div>
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold text-amber-950">Autopilot is paused</p>
            <p className="mt-0.5 text-[11px] leading-relaxed text-amber-800">
              The conversion worker needs an OpenAI-compatible LLM to analyze skills, generate scripts, verify
              output and run audits. Add <span className="font-mono">LLM_API_KEY</span> to the environment.
            </p>
          </div>
          <Button size="sm" variant="outline" className="border-amber-300 bg-amber-50" asChild>
            <Link to="/settings">
              <Settings2 className="h-3.5 w-3.5" /> Runtime settings
            </Link>
          </Button>
        </div>
      ) : null}

      <Card className="p-4">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Workflow className="h-4 w-4 text-violet-500" />
            <p className="text-xs font-semibold">Pipeline stages</p>
          </div>
          <span className="text-[10px] text-muted-foreground">
            {status.running ? "Worker active now" : `Next automatic check ${relativeTime(status.scheduler.next_run_at ?? status.next_cron_run_at)}`}
          </span>
        </div>
        <div className="grid gap-2 md:grid-cols-5">
          {stages.map((stage, index) => {
            const count =
              stage.key === "analysis"
                ? analysis
                : (status.states[stage.key] ?? 0);
            return (
              <div key={stage.key} className="relative">
                <div className={cn("h-full rounded-xl border p-3", stage.tone)}>
                  <div className="flex items-center justify-between">
                    <stage.icon className="h-4 w-4" />
                    <span className="text-xl font-semibold">{formatNumber(count)}</span>
                  </div>
                  <p className="mt-2 text-[11px] font-semibold text-foreground">{stage.label}</p>
                  <p className="mt-0.5 text-[10px] leading-snug opacity-80">{stage.description}</p>
                </div>
                {index < stages.length - 1 ? (
                  <ArrowRight className="absolute -right-[13px] top-1/2 z-10 hidden h-3 w-3 -translate-y-1/2 text-muted-foreground/50 md:block" />
                ) : null}
              </div>
            );
          })}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card className="overflow-hidden">
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <div>
                <CardTitle>Conversion runs</CardTitle>
                <CardDescription>Each hourly or manual cycle and its outcome.</CardDescription>
              </div>
              {lastRun ? (
                <div className="text-right">
                  <p className="text-[10px] text-muted-foreground">Last run</p>
                  <p className="text-[11px] font-medium">{relativeTime(lastRun.started_at)}</p>
                </div>
              ) : null}
            </CardHeader>
            <CardContent className="px-0 pb-0">
              <Table>
                <TableHeader>
                  <TableRow className="bg-muted/30 hover:bg-muted/30">
                    <TableHead className="pl-5">Run</TableHead>
                    <TableHead>Started</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Checked</TableHead>
                    <TableHead>Compiled</TableHead>
                    <TableHead className="pr-5 text-right">Errors</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {runs.slice(0, 10).map((run) => (
                    <TableRow key={run.id}>
                      <TableCell className="pl-5">
                        <span className="font-mono text-[11px]">#{run.id}</span>
                        <span className="ml-2 text-[10px] text-muted-foreground">{run.trigger}</span>
                      </TableCell>
                      <TableCell className="text-[11px] text-muted-foreground">
                        {formatDateTime(run.started_at)}
                      </TableCell>
                      <TableCell>{runBadge(run.status)}</TableCell>
                      <TableCell className="text-[11px]">{run.skills_checked}</TableCell>
                      <TableCell className="text-[11px]">
                        <span className={run.converted ? "text-emerald-700" : "text-muted-foreground"}>
                          {run.converted}
                        </span>
                      </TableCell>
                      <TableCell className="pr-5 text-right text-[11px]">
                        <span className={run.errors ? "text-rose-600" : "text-muted-foreground"}>{run.errors}</span>
                      </TableCell>
                    </TableRow>
                  ))}
                  {runs.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={6} className="py-10 text-center text-xs text-muted-foreground">
                        No cycles have run yet.
                      </TableCell>
                    </TableRow>
                  ) : null}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <div>
                <CardTitle>Skills waiting</CardTitle>
                <CardDescription>Manual analysis is available for any unclassified skill.</CardDescription>
              </div>
              <Badge variant="muted">{idleSkills.length + shadowSkills.length} in flight</Badge>
            </CardHeader>
            <CardContent className="space-y-3">
              {[...shadowSkills, ...idleSkills].slice(0, 8).map((skill) => (
                <div
                  key={skill.id}
                  className="flex flex-col gap-2 rounded-lg border border-border/80 bg-muted/15 p-3 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/skills/${skill.id}`}
                        className="truncate font-mono text-[11px] font-medium hover:text-primary"
                      >
                        {skill.name}
                      </Link>
                      <StateBadge state={skill.conversion_state} />
                    </div>
                    <p className="mt-1 text-[10px] text-muted-foreground">
                      {skill.description}
                    </p>
                    {skill.conversion_state === "shadow" ? (
                      <div className="mt-2 flex items-center gap-2">
                        <Progress
                          value={(skill.shadow_successes / Math.max(skill.shadow_target, 1)) * 100}
                          className="h-1 max-w-[220px]"
                          indicatorClassName="bg-violet-500"
                        />
                        <span className="text-[9px] text-muted-foreground">
                          {skill.shadow_successes}/{skill.shadow_target}
                        </span>
                      </div>
                    ) : null}
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={
                      convertingId === skill.id ||
                      status.running ||
                      !status.llm_configured ||
                      skill.conversion_state === "shadow"
                    }
                    onClick={() => convertSkill(skill)}
                  >
                    {convertingId === skill.id ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Zap className="h-3 w-3" />
                    )}
                    Analyze
                  </Button>
                </div>
              ))}
              {idleSkills.length + shadowSkills.length === 0 ? (
                <div className="flex flex-col items-center py-8 text-center">
                  <CheckCircle2 className="mb-2 h-5 w-5 text-emerald-500" />
                  <p className="text-xs font-medium">No skills waiting</p>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    All active skills are either published or marked not scriptable.
                  </p>
                </div>
              ) : null}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <CardTitle>Worker</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-muted-foreground">LLM</span>
                <span className={cn("inline-flex items-center gap-1.5 text-[11px]", status.llm_configured ? "text-emerald-700" : "text-amber-700")}>
                  <span className={cn("h-1.5 w-1.5 rounded-full", status.llm_configured ? "bg-emerald-500" : "bg-amber-500")} />
                  {status.llm_configured ? status.llm_model : "not configured"}
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-muted-foreground">Cron</span>
                <span>{status.cron_enabled ? "Every hour" : "Disabled"}</span>
              </div>
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-muted-foreground">Next run</span>
                <span>{formatDateTime(status.scheduler.next_run_at ?? status.next_cron_run_at)}</span>
              </div>
              <div className="flex items-center justify-between text-[11px]">
                <span className="text-muted-foreground">Last run</span>
                <span>{relativeTime(status.last_run?.started_at)}</span>
              </div>
              {status.scheduler.last_error ? (
                <div className="rounded-lg border border-rose-100 bg-rose-50 p-2 text-[10px] text-rose-700">
                  {status.scheduler.last_error}
                </div>
              ) : null}
              <div className="border-t border-border/60 pt-3">
                <div className="flex justify-between text-[10px] text-muted-foreground">
                  <span>Uses to trigger</span>
                  <span className="font-mono">{status.min_uses_per_hour}/hour</span>
                </div>
                <div className="mt-1.5 flex justify-between text-[10px] text-muted-foreground">
                  <span>Shadow success target</span>
                  <span className="font-mono">{status.shadow_runs_required}</span>
                </div>
                <div className="mt-1.5 flex justify-between text-[10px] text-muted-foreground">
                  <span>Generation retries</span>
                  <span className="font-mono">{status.generation_retries}</span>
                </div>
                <div className="mt-1.5 flex justify-between text-[10px] text-muted-foreground">
                  <span>Audit interval</span>
                  <span className="font-mono">{status.tool_audit_interval} calls</span>
                </div>
              </div>
              <Button variant="outline" size="sm" className="w-full" asChild>
                <Link to="/settings">
                  <Settings2 className="h-3.5 w-3.5" /> Tune configuration
                </Link>
              </Button>
            </CardContent>
          </Card>

          <Card className="bg-zinc-950 text-white">
            <CardHeader className="pb-2">
              <div className="flex items-center gap-2">
                <Bot className="h-4 w-4 text-violet-300" />
                <CardTitle className="text-white">How a skill becomes a tool</CardTitle>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {[
                ["Detect demand", "The hourly cron counts uses in the rolling last hour."],
                ["Ask the analyst", "An LLM decides if the workflow is deterministic and proposes JSON schemas."],
                ["Compile & retry", "A Python script is generated, executed, and verified. Up to 3 retries."],
                ["Shadow", "100 verified runs must pass before publishing."],
                ["Publish & audit", "The tool joins the global list and is rechecked every 100 calls."],
              ].map(([title, copy], index) => (
                <div key={title} className="flex gap-2.5">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-white/10 bg-white/[0.06] font-mono text-[9px] text-zinc-300">
                    {index + 1}
                  </span>
                  <div>
                    <p className="text-[11px] font-medium text-zinc-100">{title}</p>
                    <p className="mt-0.5 text-[10px] leading-relaxed text-zinc-500">{copy}</p>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-4 border-t border-border/60 pt-4 text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <Clock3 className="h-3 w-3" /> Fixed interval: every hour
        </span>
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="h-3 w-3" /> Not-scriptable skills are never checked again
        </span>
      </div>
    </div>
  );
}

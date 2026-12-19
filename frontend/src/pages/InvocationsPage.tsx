import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Coins,
  Filter,
  History,
  RefreshCw,
  Search,
  Users,
  XCircle,
} from "lucide-react";
import { api } from "@/lib/api";
import type { AgentUsage, LlmCall, SkillInvocation, ToolInvocationRecord } from "@/lib/types";
import { useDebouncedValue } from "@/lib/hooks";
import { cn, formatDateTime, formatDuration, formatNumber, formatPercent, relativeTime } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function SuccessIcon({ success }: { success: boolean }) {
  return success ? (
    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
  ) : (
    <XCircle className="h-3.5 w-3.5 text-rose-500" />
  );
}

export function InvocationsPage() {
  const [tab, setTab] = useState("skills");
  const [agentFilter, setAgentFilter] = useState("");
  const debouncedAgent = useDebouncedValue(agentFilter.trim(), 300);
  const [mode, setMode] = useState("all");
  const [skills, setSkills] = useState<SkillInvocation[]>([]);
  const [tools, setTools] = useState<ToolInvocationRecord[]>([]);
  const [llmCalls, setLlmCalls] = useState<LlmCall[]>([]);
  const [agents, setAgents] = useState<AgentUsage[]>([]);
  const [total, setTotal] = useState(0);
  const [pendingToolCalls, setPendingToolCalls] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (tab === "skills") {
        const result = await api.skillInvocations({
          limit: 100,
          agent_id: debouncedAgent || undefined,
          mode: mode === "all" ? undefined : mode,
        });
        setSkills(result.items);
        setTotal(result.total);
      } else if (tab === "tools") {
        const result = await api.toolInvocations({ limit: 100, agent_id: debouncedAgent || undefined });
        setTools(result.items);
        setTotal(result.total);
        setPendingToolCalls(result.pending_total);
      } else if (tab === "llm") {
        const result = await api.llmCalls({ limit: 100 });
        setLlmCalls(result.items);
        setTotal(result.total);
      } else {
        const result = await api.agents();
        setAgents(result.items);
        setTotal(result.items.length);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, [tab, debouncedAgent, mode]);

  useEffect(() => {
    load();
  }, [load]);

  const maxAgentCalls = Math.max(
    ...agents.map((agent) => agent.skill_invocations + agent.tool_calls),
    1,
  );

  return (
    <div className="page-enter space-y-5">
      <PageHeader
        eyebrow="Usage ledger"
        title="Invocations"
        description="Every skill run and tool call is attributed to an agent. Tool counters are cached in memory and flushed on an interval."
        actions={
          <Button variant="outline" size="sm" onClick={load}>
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </Button>
        }
      />

      <Card>
        <div className="flex flex-col gap-3 border-b border-border/70 p-4 lg:flex-row lg:items-center lg:justify-between">
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList>
              <TabsTrigger value="skills" className="gap-1.5">
                <History className="h-3 w-3" /> Skills
              </TabsTrigger>
              <TabsTrigger value="tools" className="gap-1.5">
                <Activity className="h-3 w-3" /> Tools
              </TabsTrigger>
              <TabsTrigger value="llm" className="gap-1.5">
                <Coins className="h-3 w-3" /> LLM calls
              </TabsTrigger>
              <TabsTrigger value="agents" className="gap-1.5">
                <Users className="h-3 w-3" /> Agents
              </TabsTrigger>
            </TabsList>
          </Tabs>
          {tab !== "llm" && tab !== "agents" ? (
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search className="absolute left-2.5 top-1/2 h-3 w-3 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={agentFilter}
                  onChange={(event) => setAgentFilter(event.target.value)}
                  placeholder="Filter by agent id"
                  className="h-8 w-[190px] pl-8 text-[11px]"
                />
              </div>
              {tab === "skills" ? (
                <Select value={mode} onValueChange={setMode}>
                  <SelectTrigger className="h-8 w-[125px] text-[11px]">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All modes</SelectItem>
                    <SelectItem value="direct">Direct</SelectItem>
                    <SelectItem value="shadow">Shadow</SelectItem>
                    <SelectItem value="verification">Verification</SelectItem>
                    <SelectItem value="script">Script</SelectItem>
                  </SelectContent>
                </Select>
              ) : null}
            </div>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-[11px] text-muted-foreground">
          <span>
            {loading ? "Loading…" : `${formatNumber(total)} record${total === 1 ? "" : "s"}`} · latest 100
          </span>
          {tab === "tools" ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] text-amber-700">
              <Coins className="h-2.5 w-2.5" /> {pendingToolCalls} calls still buffered
            </span>
          ) : null}
          {tab === "skills" ? (
            <span className="font-mono text-[10px]">Tokens are recorded for each direct and verification call</span>
          ) : null}
        </div>

        {error ? (
          <div className="p-4">
            <ErrorState message={error} onRetry={load} />
          </div>
        ) : loading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 7 }).map((_, index) => (
              <Skeleton key={index} className="h-9 w-full" />
            ))}
          </div>
        ) : (
          <>
            <Tabs value={tab}>
              <TabsContent value="skills" className="mt-0">
                <Table>
                  <TableHeader>
                    <TableRow className="bg-muted/30 hover:bg-muted/30">
                      <TableHead className="pl-5">Time</TableHead>
                      <TableHead>Skill</TableHead>
                      <TableHead>Agent</TableHead>
                      <TableHead>Mode</TableHead>
                      <TableHead>Tokens in / out</TableHead>
                      <TableHead>Latency</TableHead>
                      <TableHead className="pr-5 text-right">Status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {skills.map((row) => (
                      <TableRow key={row.id}>
                        <TableCell className="pl-5 text-[11px] text-muted-foreground">
                          {formatDateTime(row.created_at)}
                        </TableCell>
                        <TableCell>
                          <Link
                            to={`/skills/${row.skill_id}`}
                            className="font-mono text-[11px] hover:text-primary"
                          >
                            {row.skill_name}
                          </Link>
                        </TableCell>
                        <TableCell className="max-w-[150px] truncate font-mono text-[11px]">
                          {row.agent_id ?? "unattributed"}
                        </TableCell>
                        <TableCell>
                          <Badge variant="outline" className="font-mono text-[10px]">
                            {row.execution_mode}
                          </Badge>
                        </TableCell>
                        <TableCell className="font-mono text-[11px] text-muted-foreground">
                          {formatNumber(row.tokens_in)} / {formatNumber(row.tokens_out)}
                        </TableCell>
                        <TableCell className="text-[11px]">{formatDuration(row.latency_ms)}</TableCell>
                        <TableCell className="pr-5">
                          <div className="flex justify-end" title={row.error ?? undefined}>
                            <SuccessIcon success={row.success} />
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                    {skills.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={7} className="py-12 text-center text-xs text-muted-foreground">
                          No skill invocations match.
                        </TableCell>
                      </TableRow>
                    ) : null}
                  </TableBody>
                </Table>
              </TabsContent>

              <TabsContent value="tools" className="mt-0">
                <Table>
                  <TableHeader>
                    <TableRow className="bg-muted/30 hover:bg-muted/30">
                      <TableHead className="pl-5">Time</TableHead>
                      <TableHead>Tool</TableHead>
                      <TableHead>Agent</TableHead>
                      <TableHead>Calls</TableHead>
                      <TableHead>Success / error</TableHead>
                      <TableHead className="pr-5 text-right">Avg runtime</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {tools.map((row) => (
                      <TableRow key={row.id}>
                        <TableCell className="pl-5 text-[11px] text-muted-foreground">
                          {formatDateTime(row.created_at)}
                        </TableCell>
                        <TableCell>
                          <Link to={`/tools/${row.tool_id}`} className="font-mono text-[11px] hover:text-primary">
                            {row.tool_name}
                          </Link>
                        </TableCell>
                        <TableCell className="max-w-[150px] truncate font-mono text-[11px]">
                          {row.agent_id ?? "unattributed"}
                        </TableCell>
                        <TableCell className="text-[11px]">{formatNumber(row.count)}</TableCell>
                        <TableCell>
                          <span className="text-[11px] text-emerald-700">{formatNumber(row.success_count)}</span>
                          <span className="mx-1 text-muted-foreground">/</span>
                          <span className="text-[11px] text-rose-600">{formatNumber(row.error_count)}</span>
                        </TableCell>
                        <TableCell className="pr-5 text-right text-[11px]">
                          {formatDuration(row.total_duration_ms / Math.max(row.count, 1))}
                        </TableCell>
                      </TableRow>
                    ))}
                    {tools.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={6} className="py-12 text-center text-xs text-muted-foreground">
                          No tool call aggregates yet.
                        </TableCell>
                      </TableRow>
                    ) : null}
                  </TableBody>
                </Table>
              </TabsContent>

              <TabsContent value="llm" className="mt-0">
                <Table>
                  <TableHeader>
                    <TableRow className="bg-muted/30 hover:bg-muted/30">
                      <TableHead className="pl-5">Time</TableHead>
                      <TableHead>Purpose</TableHead>
                      <TableHead>Model</TableHead>
                      <TableHead>Tokens in / out</TableHead>
                      <TableHead>Latency</TableHead>
                      <TableHead className="pr-5 text-right">Status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {llmCalls.map((call) => (
                      <TableRow key={call.id}>
                        <TableCell className="pl-5 text-[11px] text-muted-foreground">
                          {formatDateTime(call.created_at)}
                        </TableCell>
                        <TableCell>
                          <span className="font-mono text-[10px]">{call.purpose}</span>
                        </TableCell>
                        <TableCell className="font-mono text-[11px] text-muted-foreground">{call.model}</TableCell>
                        <TableCell className="font-mono text-[11px]">
                          {formatNumber(call.tokens_in)} / {formatNumber(call.tokens_out)}
                        </TableCell>
                        <TableCell className="text-[11px]">{formatDuration(call.duration_ms)}</TableCell>
                        <TableCell className="pr-5">
                          <div className="flex justify-end">
                            <SuccessIcon success={call.success} />
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                    {llmCalls.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={6} className="py-12 text-center text-xs text-muted-foreground">
                          No LLM calls recorded.
                        </TableCell>
                      </TableRow>
                    ) : null}
                  </TableBody>
                </Table>
              </TabsContent>

              <TabsContent value="agents" className="mt-0">
                <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">
                  {agents.map((agent) => {
                    const calls = agent.skill_invocations + agent.tool_calls;
                    return (
                      <div key={agent.agent_id} className="rounded-xl border border-border/80 bg-muted/15 p-4">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-card">
                              <Bot className="h-3.5 w-3.5 text-muted-foreground" />
                            </div>
                            <div>
                              <p className="font-mono text-[11px] font-medium">{agent.agent_id}</p>
                              <p className="text-[10px] text-muted-foreground">Last active {relativeTime(agent.last_used_at)}</p>
                            </div>
                          </div>
                          <Badge variant="outline">{formatNumber(calls)} calls</Badge>
                        </div>
                        <div className="mt-3 grid grid-cols-2 gap-2">
                          <div className="rounded-lg bg-card p-2.5">
                            <p className="text-[9px] uppercase tracking-wider text-muted-foreground">Skills</p>
                            <p className="mt-0.5 text-sm font-semibold">{formatNumber(agent.skill_invocations)}</p>
                          </div>
                          <div className="rounded-lg bg-card p-2.5">
                            <p className="text-[9px] uppercase tracking-wider text-muted-foreground">Tools</p>
                            <p className="mt-0.5 text-sm font-semibold">{formatNumber(agent.tool_calls)}</p>
                          </div>
                        </div>
                        <div className="mt-3 flex items-center justify-between text-[10px] text-muted-foreground">
                          <span>
                            {formatNumber(agent.tokens_in)} in / {formatNumber(agent.tokens_out)} out
                          </span>
                          <span>{formatPercent(calls / maxAgentCalls)} of top</span>
                        </div>
                        <Progress value={(calls / maxAgentCalls) * 100} className="mt-1.5 h-1" />
                      </div>
                    );
                  })}
                  {agents.length === 0 ? (
                    <div className="col-span-full py-10 text-center text-xs text-muted-foreground">
                      No agent activity recorded yet.
                    </div>
                  ) : null}
                </div>
              </TabsContent>
            </Tabs>
          </>
        )}
      </Card>

      <div className="flex flex-wrap items-center gap-4 border-t border-border/60 pt-4 text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <Filter className="h-3 w-3" /> Agent IDs are free-form strings chosen by the caller.
        </span>
        <span className="flex items-center gap-1.5">
          <ArrowUpRight className="h-3 w-3" /> Use API offset parameters for deeper history.
        </span>
      </div>
    </div>
  );
}

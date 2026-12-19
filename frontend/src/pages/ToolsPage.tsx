import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Boxes,
  Braces,
  Filter,
  GitBranch,
  RefreshCw,
  Search,
  Terminal,
  Workflow,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { ToolSummary } from "@/lib/types";
import { useDebouncedValue } from "@/lib/hooks";
import { cn, formatNumber, relativeTime } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState, NoResults } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";

function ToolCard({ tool }: { tool: ToolSummary }) {
  const navigate = useNavigate();
  const inputCount = Object.keys((tool.input_schema as any)?.properties ?? {}).length;
  const auditPercent = tool.audit_interval
    ? Math.min(100, (tool.runs_since_audit / tool.audit_interval) * 100)
    : 0;
  return (
    <Card
      role="link"
      tabIndex={0}
      onClick={() => navigate(`/tools/${tool.id}`)}
      onKeyDown={(event) => event.key === "Enter" && navigate(`/tools/${tool.id}`)}
      className="group flex cursor-pointer flex-col p-4 transition-all hover:-translate-y-0.5 hover:border-violet-200 hover:shadow-md"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2.5">
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-violet-100 bg-violet-50">
            <Terminal className="h-3.5 w-3.5 text-violet-600" />
          </div>
          <div className="min-w-0">
            <Link
              to={`/tools/${tool.id}`}
              onClick={(event) => event.stopPropagation()}
              className="block truncate font-mono text-xs font-semibold hover:text-primary"
            >
              {tool.name}
            </Link>
            <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted-foreground">
              {tool.snippet || tool.description}
            </p>
          </div>
        </div>
        <Badge variant={tool.status === "active" ? "success" : tool.status === "degraded" ? "warning" : "muted"}>
          {tool.status}
        </Badge>
      </div>
      <div className="mt-3 flex flex-wrap gap-1">
        {tool.tags.slice(0, 4).map((tag) => (
          <span key={tag} className="rounded-full bg-muted px-1.5 py-0.5 text-[9px] font-medium text-muted-foreground">
            {tag}
          </span>
        ))}
      </div>
      <div className="mt-auto grid grid-cols-3 gap-2 border-t border-border/60 pt-3">
        <div>
          <p className="text-[9px] uppercase tracking-wider text-muted-foreground">Calls</p>
          <p className="mt-0.5 text-xs font-medium">{formatNumber(tool.use_count)}</p>
        </div>
        <div>
          <p className="text-[9px] uppercase tracking-wider text-muted-foreground">Inputs</p>
          <p className="mt-0.5 text-xs font-medium">{inputCount || "flex"}</p>
        </div>
        <div className="text-right">
          <p className="text-[9px] uppercase tracking-wider text-muted-foreground">Last used</p>
          <p className="mt-0.5 text-[10px] text-muted-foreground">{relativeTime(tool.last_used_at)}</p>
        </div>
      </div>
      <div className="mt-2">
        <div className="mb-1 flex items-center justify-between text-[9px] text-muted-foreground">
          <span className="flex items-center gap-1">
            <GitBranch className="h-2.5 w-2.5" /> audit in {Math.max(0, tool.audit_interval - tool.runs_since_audit)}
          </span>
          <span>
            {tool.runs_since_audit}/{tool.audit_interval}
          </span>
        </div>
        <div className="h-0.5 overflow-hidden rounded-full bg-zinc-100">
          <div className="h-full rounded-full bg-cyan-400" style={{ width: `${auditPercent}%` }} />
        </div>
      </div>
    </Card>
  );
}

export function ToolsPage() {
  const [tools, setTools] = useState<ToolSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const debouncedQuery = useDebouncedValue(query.trim(), 300);

  const load = useCallback(async () => {
    setError(null);
    try {
      const result = await api.tools({
        q: debouncedQuery || undefined,
        tags: selectedTags.length ? selectedTags : undefined,
        status: status === "all" ? undefined : status,
        limit: 200,
      });
      setTools(result.items);
      setTotal(result.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, [debouncedQuery, selectedTags, status]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  const tags = useMemo(
    () => Array.from(new Set(tools.flatMap((tool) => tool.tags))).sort(),
    [tools],
  );
  const activeFilters = status !== "all" || selectedTags.length > 0 || query.length > 0;

  return (
    <div className="page-enter space-y-5">
      <PageHeader
        eyebrow="Tool catalog"
        title="Tools"
        description="Stable skills become deterministic scripts with structured JSON input and output. Search tools by meaning; recent use wins."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
            <Button size="sm" asChild>
              <Link to="/conversions">
                <Workflow className="h-3.5 w-3.5" /> Pipeline
              </Link>
            </Button>
          </>
        }
      />

      <Card className="p-3">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <div className="relative min-w-0 flex-1">
            <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Find a tool by task, e.g. “turn json rows into a spreadsheet”"
              className="h-9 border-0 bg-muted/40 pl-9 shadow-none focus-visible:bg-card"
            />
            {query ? (
              <button
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:bg-muted"
                onClick={() => setQuery("")}
                aria-label="Clear search"
              >
                <X className="h-3 w-3" />
              </button>
            ) : null}
          </div>
          <div className="flex items-center gap-2">
            <Filter className="h-3.5 w-3.5 text-muted-foreground" />
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger className="h-9 w-[140px] bg-card">
                <SelectValue placeholder="All statuses" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All active</SelectItem>
                <SelectItem value="active">Active</SelectItem>
                <SelectItem value="degraded">Degraded</SelectItem>
                <SelectItem value="disabled">Disabled</SelectItem>
              </SelectContent>
            </Select>
            {activeFilters ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setQuery("");
                  setStatus("all");
                  setSelectedTags([]);
                }}
              >
                Reset
              </Button>
            ) : null}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-border/60 pt-3">
          <span className="mr-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Tags</span>
          {tags.slice(0, 14).map((tag) => (
            <button
              key={tag}
              onClick={() =>
                setSelectedTags((previous) =>
                  previous.includes(tag) ? previous.filter((item) => item !== tag) : [...previous, tag],
                )
              }
              className={cn(
                "rounded-full border px-2 py-0.5 text-[10px] font-medium transition-colors",
                selectedTags.includes(tag)
                  ? "border-cyan-300 bg-cyan-50 text-cyan-700"
                  : "border-border bg-card text-muted-foreground hover:border-zinc-300 hover:text-foreground",
              )}
            >
              {tag}
            </button>
          ))}
          {tags.length === 0 ? <span className="text-[10px] text-muted-foreground">Tags appear here.</span> : null}
        </div>
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <div className="flex items-center gap-2">
          <span>{loading ? "Searching…" : `${formatNumber(total)} tools`}</span>
          {debouncedQuery ? (
            <span className="rounded-full border border-cyan-200 bg-cyan-50 px-2 py-0.5 text-[10px] font-medium text-cyan-700">
              Hybrid · recency first
            </span>
          ) : null}
        </div>
        <span className="font-mono text-[10px]">Default list cap 200 · tool search cap 100</span>
      </div>

      {error ? (
        <ErrorState message={error} onRetry={load} />
      ) : loading ? (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-[214px] w-full" />
          ))}
        </div>
      ) : tools.length === 0 ? (
        activeFilters ? (
          <Card>
            <NoResults title="No tools match" description="Try a broader query or clear the tag and status filters." />
          </Card>
        ) : (
          <EmptyState
            icon={Boxes}
            title="No tools compiled yet"
            description="A tool is published after a skill is used enough, compiled, and passes 100 shadow runs. You can start the pipeline manually."
            action={
              <Button size="sm" asChild>
                <Link to="/conversions">
                  <Workflow className="h-3.5 w-3.5" /> Open conversions
                </Link>
              </Button>
            }
          />
        )
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {tools.map((tool) => (
            <ToolCard key={tool.id} tool={tool} />
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-4 border-t border-border/60 pt-4 text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <Braces className="h-3 w-3" /> Inputs and outputs support files as base64 JSON values.
        </span>
        <span className="flex items-center gap-1.5">
          <ArrowRight className="h-3 w-3" /> Sort order: latest use, then relevance.
        </span>
      </div>
    </div>
  );
}

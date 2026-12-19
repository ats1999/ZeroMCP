import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowUpRight,
  ChevronRight,
  Code2,
  FileCode2,
  Filter,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { SkillSummary } from "@/lib/types";
import { useDebouncedValue } from "@/lib/hooks";
import { cn, formatDateTime, formatNumber, relativeTime, truncate } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { RegisterSkillDialog } from "@/components/RegisterSkillDialog";
import { StateBadge } from "@/components/StateBadge";
import { EmptyState } from "@/components/EmptyState";
import { ErrorState, NoResults } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function SkillsPage() {
  const navigate = useNavigate();
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [state, setState] = useState("all");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [knownTags, setKnownTags] = useState<string[]>([]);
  const [searchMode, setSearchMode] = useState<string>("");
  const debouncedQuery = useDebouncedValue(query.trim(), 300);

  const load = useCallback(async () => {
    setError(null);
    try {
      const result = await api.skills({
        q: debouncedQuery || undefined,
        tags: selectedTags.length ? selectedTags : undefined,
        state: state === "all" ? undefined : state,
        limit: 100,
      });
      setSkills(result.items);
      setTotal(result.total);
      setSearchMode(result.mode ?? "");
      setKnownTags((previous) => {
        const next = new Set(previous);
        result.items.forEach((skill) => skill.tags.forEach((tag) => next.add(tag)));
        return Array.from(next).sort();
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, [debouncedQuery, selectedTags, state]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  const toggleTag = (tag: string) => {
    setSelectedTags((previous) =>
      previous.includes(tag) ? previous.filter((item) => item !== tag) : [...previous, tag],
    );
  };

  const activeFilters = selectedTags.length > 0 || state !== "all" || debouncedQuery.length > 0;
  const resetFilters = () => {
    setQuery("");
    setState("all");
    setSelectedTags([]);
  };

  const tagOptions = useMemo(() => knownTags, [knownTags]);

  return (
    <div className="page-enter space-y-5">
      <PageHeader
        eyebrow="Registry"
        title="Skills"
        description="Every agent skill has one source of truth. Search by meaning, filter by tag, and watch stable skills become tools."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </Button>
            <RegisterSkillDialog onCreated={() => load()} />
          </>
        }
      />

      <Card className="p-3">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-center">
          <div className="relative min-w-0 flex-1">
            <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search skills by meaning, e.g. “extract email addresses from tickets”"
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
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
              <Filter className="h-3.5 w-3.5" />
              Filters
            </div>
            <Select value={state} onValueChange={setState}>
              <SelectTrigger className="h-9 w-[150px] bg-card">
                <SelectValue placeholder="All states" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All states</SelectItem>
                <SelectItem value="published">Published</SelectItem>
                <SelectItem value="shadow">Shadow</SelectItem>
                <SelectItem value="idle">Idle</SelectItem>
                <SelectItem value="not_scriptable">Not scriptable</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
              </SelectContent>
            </Select>
            {activeFilters ? (
              <Button variant="ghost" size="sm" onClick={resetFilters}>
                Reset
              </Button>
            ) : null}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-border/60 pt-3">
          <span className="mr-1 text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Tags</span>
          {tagOptions.slice(0, 14).map((tag) => (
            <button
              key={tag}
              onClick={() => toggleTag(tag)}
              className={cn(
                "rounded-full border px-2 py-0.5 text-[10px] font-medium transition-colors",
                selectedTags.includes(tag)
                  ? "border-violet-300 bg-violet-50 text-violet-700"
                  : "border-border bg-card text-muted-foreground hover:border-zinc-300 hover:text-foreground",
              )}
            >
              {tag}
            </button>
          ))}
          {selectedTags.length ? (
            <span className="ml-1 text-[10px] text-violet-600">{selectedTags.length} active</span>
          ) : null}
        </div>
      </Card>

      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <div className="flex items-center gap-2">
          <span>
            {loading ? "Searching…" : `${formatNumber(total)} skill${total === 1 ? "" : "s"}`}
          </span>
          {searchMode === "hybrid_rrf" && debouncedQuery ? (
            <span className="rounded-full border border-violet-200 bg-violet-50 px-2 py-0.5 text-[10px] font-medium text-violet-700">
              Hybrid · BM25 + vector + RRF
            </span>
          ) : null}
          {selectedTags.length > 0 ? (
            <span className="text-[10px]">AND match on {selectedTags.join(", ")}</span>
          ) : null}
        </div>
        <span className="hidden font-mono text-[10px] sm:block">Sorted by relevance / recency</span>
      </div>

      {error ? (
        <ErrorState message={error} onRetry={load} />
      ) : loading ? (
        <Card className="overflow-hidden">
          <div className="space-y-1 p-3">
            {Array.from({ length: 6 }).map((_, index) => (
              <div key={index} className="flex items-center gap-4 px-2 py-3">
                <Skeleton className="h-8 w-8 rounded-lg" />
                <div className="flex-1 space-y-1.5">
                  <Skeleton className="h-3 w-40" />
                  <Skeleton className="h-2.5 w-72" />
                </div>
                <Skeleton className="h-5 w-20" />
                <Skeleton className="h-5 w-12" />
              </div>
            ))}
          </div>
        </Card>
      ) : skills.length === 0 ? (
        activeFilters ? (
          <Card>
            <NoResults
              title="No skills match these filters"
              description="Try a broader query, remove a tag, or clear the state filter."
            />
          </Card>
        ) : (
          <EmptyState
            icon={Sparkles}
            title="No skills registered"
            description="Register your first SKILL.md. ZeroMCP chunks and embeds it, indexes it for BM25, and starts tracking use."
            action={<RegisterSkillDialog onCreated={() => load()} />}
          />
        )
      ) : (
        <>
          <Card className="hidden overflow-hidden lg:block">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/30 hover:bg-muted/30">
                  <TableHead className="w-[36%] pl-5">Skill</TableHead>
                  <TableHead>State</TableHead>
                  <TableHead>Scriptable</TableHead>
                  <TableHead>Uses</TableHead>
                  <TableHead>Version</TableHead>
                  <TableHead>Updated</TableHead>
                  <TableHead className="w-10" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {skills.map((skill) => (
                  <TableRow
                    key={skill.id}
                    className="cursor-pointer"
                    onClick={() => navigate(`/skills/${skill.id}`)}
                  >
                    <TableCell className="pl-5">
                      <div className="flex items-start gap-3">
                        <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-muted/40">
                          {skill.has_script ? (
                            <Code2 className="h-3.5 w-3.5 text-violet-500" />
                          ) : (
                            <FileCode2 className="h-3.5 w-3.5 text-muted-foreground" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <Link
                            to={`/skills/${skill.id}`}
                            onClick={(event) => event.stopPropagation()}
                            className="font-mono text-xs font-medium text-foreground hover:text-primary"
                          >
                            {skill.name}
                          </Link>
                          <p className="mt-0.5 line-clamp-1 max-w-[500px] text-[11px] text-muted-foreground">
                            {skill.snippet || skill.description}
                          </p>
                          <div className="mt-1.5 flex flex-wrap gap-1">
                            {skill.tags.slice(0, 4).map((tag) => (
                              <span
                                key={tag}
                                className="rounded-full bg-muted px-1.5 py-0.5 text-[9px] font-medium text-muted-foreground"
                              >
                                {tag}
                              </span>
                            ))}
                          </div>
                        </div>
                      </div>
                    </TableCell>
                    <TableCell>
                      <StateBadge state={skill.conversion_state} />
                    </TableCell>
                    <TableCell>
                      <span
                        className={cn(
                          "inline-flex items-center gap-1.5 text-[11px]",
                          skill.is_scriptable === true
                            ? "text-emerald-700"
                            : skill.is_scriptable === false
                              ? "text-zinc-500"
                              : "text-muted-foreground",
                        )}
                      >
                        <span
                          className={cn(
                            "h-1.5 w-1.5 rounded-full",
                            skill.is_scriptable === true
                              ? "bg-emerald-500"
                              : skill.is_scriptable === false
                                ? "bg-zinc-400"
                                : "bg-amber-400",
                          )}
                        />
                        {skill.is_scriptable === true ? "Yes" : skill.is_scriptable === false ? "No" : "Unknown"}
                      </span>
                    </TableCell>
                    <TableCell>
                      <div className="text-xs font-medium">{formatNumber(skill.use_count ?? 0)}</div>
                      <div className="text-[10px] text-muted-foreground">{relativeTime(skill.last_used_at)}</div>
                    </TableCell>
                    <TableCell>
                      <span className="font-mono text-[11px] text-muted-foreground">v{skill.version}</span>
                    </TableCell>
                    <TableCell>
                      <span className="text-[11px] text-muted-foreground">{formatDateTime(skill.updated_at)}</span>
                    </TableCell>
                    <TableCell>
                      <ChevronRight className="h-4 w-4 text-muted-foreground/50" />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>

          <div className="grid gap-3 lg:hidden">
            {skills.map((skill) => (
              <Link
                key={skill.id}
                to={`/skills/${skill.id}`}
                className="rounded-xl border border-border bg-card p-4 shadow-soft transition-colors active:bg-muted/30"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-mono text-sm font-medium">{skill.name}</p>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted-foreground">
                      {skill.snippet || skill.description}
                    </p>
                  </div>
                  <ArrowUpRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <StateBadge state={skill.conversion_state} />
                  <span className="text-[10px] text-muted-foreground">v{skill.version}</span>
                  <span className="ml-auto text-[10px] text-muted-foreground">
                    {formatNumber(skill.use_count ?? 0)} uses
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </>
      )}

      {!loading && skills.length > 0 ? (
        <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
          <Code2 className="h-3 w-3" />
          Tags are GIN-indexed. Search fuses BM25 and pgvector results with RRF.
        </div>
      ) : null}
    </div>
  );
}

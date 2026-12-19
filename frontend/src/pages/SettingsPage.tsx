import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bot,
  Database,
  HardDrive,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Server,
  Settings2,
  Sparkles,
  Timer,
  Workflow,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { ConfigItem, RuntimeConfig } from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const groups: Record<string, { title: string; description: string; icon: typeof Workflow }> = {
  conversion: {
    title: "Conversion pipeline",
    description: "How usage becomes analysis, scripts, shadow runs and published tools.",
    icon: Workflow,
  },
  metrics: {
    title: "Metrics buffers",
    description: "Intervals for flushing in-memory invocation and tool counters.",
    icon: Timer,
  },
  search: {
    title: "Search engine",
    description: "Hybrid retrieval candidates and reciprocal rank fusion settings.",
    icon: Search,
  },
  tools: {
    title: "Tool catalog",
    description: "Limits for the global tool list returned to agents.",
    icon: Settings2,
  },
  skills: {
    title: "Skill bundles",
    description: "Chunking and upload constraints for registered skills.",
    icon: Sparkles,
  },
};

function humanize(key: string): string {
  const part = key.split(".")[1] ?? key;
  return part
    .replace(/_/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function Switch({
  checked,
  onChange,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-50",
        checked ? "border-violet-600 bg-violet-600" : "border-zinc-300 bg-zinc-200",
      )}
    >
      <span
        className={cn(
          "block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform",
          checked ? "translate-x-[18px]" : "translate-x-[3px]",
        )}
      />
    </button>
  );
}

export function SettingsPage() {
  const [items, setItems] = useState<ConfigItem[]>([]);
  const [saved, setSaved] = useState<Record<string, unknown>>({});
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [runtime, setRuntime] = useState<RuntimeConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [config, runtimeConfig] = await Promise.all([api.config(), api.runtimeConfig()]);
      setItems(config.items);
      const values = Object.fromEntries(config.items.map((item) => [item.key, item.value]));
      setSaved(values);
      setDraft(values);
      setRuntime(runtimeConfig);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const dirty = useMemo(
    () =>
      items
        .filter((item) => {
          const current = draft[item.key];
          if (item.type === "int") return Number(current) !== Number(saved[item.key]);
          return current !== saved[item.key];
        })
        .map((item) => item.key),
    [items, draft, saved],
  );

  const update = (key: string, value: unknown) => {
    setDraft((previous) => ({ ...previous, [key]: value }));
  };

  const save = async () => {
    if (!dirty.length) return;
    setSaving(true);
    try {
      const values: Record<string, unknown> = {};
      for (const item of items) {
        if (!dirty.includes(item.key)) continue;
        if (item.type === "int") values[item.key] = Number(draft[item.key]);
        else values[item.key] = draft[item.key];
      }
      await api.updateConfig(values);
      toast.success("Configuration saved", {
        description: "New intervals and limits apply to the next worker cycle.",
      });
      await load();
    } catch (err) {
      toast.error("Could not save configuration", {
        description: err instanceof Error ? err.message : "Unknown error",
      });
    } finally {
      setSaving(false);
    }
  };

  const reset = () => {
    setDraft(saved);
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="System" title="Settings" description="Loading configuration." />
        <div className="grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-[420px] lg:col-span-2" />
          <Skeleton className="h-[300px]" />
        </div>
      </div>
    );
  }
  if (error) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="System" title="Settings" />
        <ErrorState message={error} onRetry={load} />
      </div>
    );
  }

  const grouped = Object.entries(groups)
    .map(([prefix, meta]) => ({
      prefix,
      ...meta,
      items: items.filter((item) => item.key.startsWith(`${prefix}.`)),
    }))
    .filter((group) => group.items.length > 0);

  return (
    <div className="page-enter space-y-5">
      <PageHeader
        eyebrow="System"
        title="Settings"
        description="Operational configuration is stored in PostgreSQL as key/value rows. Secrets and infrastructure stay in environment variables."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={reset} disabled={!dirty.length || saving}>
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </Button>
            <Button size="sm" onClick={save} disabled={!dirty.length || saving}>
              <Save className="h-3.5 w-3.5" />
              {saving ? "Saving…" : dirty.length ? `Save ${dirty.length} change${dirty.length === 1 ? "" : "s"}` : "Saved"}
            </Button>
          </>
        }
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {grouped.map((group) => (
            <Card key={group.prefix}>
              <CardHeader className="flex-row items-start justify-between space-y-0 pb-3">
                <div className="flex items-start gap-3">
                  <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-muted/40">
                    <group.icon className="h-3.5 w-3.5 text-muted-foreground" />
                  </div>
                  <div>
                    <CardTitle>{group.title}</CardTitle>
                    <CardDescription>{group.description}</CardDescription>
                  </div>
                </div>
                {group.items.some((item) => dirty.includes(item.key)) ? (
                  <Badge variant="warning">modified</Badge>
                ) : null}
              </CardHeader>
              <CardContent className="space-y-1">
                {group.items.map((item) => {
                  const isDirty = dirty.includes(item.key);
                  const value = draft[item.key];
                  return (
                    <div
                      key={item.key}
                      className={cn(
                        "flex flex-col gap-2 rounded-lg px-2 py-3 transition-colors sm:flex-row sm:items-center sm:justify-between",
                        isDirty ? "bg-violet-50/50" : "hover:bg-muted/30",
                      )}
                    >
                      <div className="min-w-0 flex-1 pr-4">
                        <div className="flex items-center gap-2">
                          <p className="text-xs font-medium">{humanize(item.key)}</p>
                          <span className="font-mono text-[9px] text-muted-foreground/60">{item.key}</span>
                        </div>
                        <p className="mt-0.5 text-[10px] leading-relaxed text-muted-foreground">{item.description}</p>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {item.type === "bool" ? (
                          <Switch
                            checked={Boolean(value)}
                            onChange={(checked) => update(item.key, checked)}
                            disabled={saving}
                          />
                        ) : (
                          <Input
                            type="number"
                            min={0}
                            value={String(value ?? "")}
                            onChange={(event) => update(item.key, event.target.value)}
                            className="h-8 w-[104px] text-right font-mono text-[11px]"
                            disabled={saving}
                          />
                        )}
                        {isDirty ? <span className="h-1.5 w-1.5 rounded-full bg-violet-500" /> : null}
                      </div>
                    </div>
                  );
                })}
              </CardContent>
            </Card>
          ))}
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-3">
              <div className="flex items-center justify-between">
                <CardTitle>Runtime</CardTitle>
                <Button variant="ghost" size="icon-sm" onClick={load} aria-label="Refresh runtime">
                  <RefreshCw className="h-3.5 w-3.5" />
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-[11px] text-muted-foreground">Version</span>
                <span className="font-mono text-[11px]">v{runtime?.version}</span>
              </div>
              <div className="border-t border-border/60 pt-3">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                    <Bot className="h-3 w-3" /> LLM
                  </span>
                  <Badge variant={runtime?.llm.configured ? "success" : "warning"}>
                    {runtime?.llm.configured ? runtime.llm.model : "not configured"}
                  </Badge>
                </div>
                {runtime?.llm.configured ? (
                  <p className="mt-1 truncate font-mono text-[9px] text-muted-foreground">{runtime.llm.base_url}</p>
                ) : (
                  <p className="mt-1 text-[10px] leading-relaxed text-muted-foreground">
                    Add LLM_API_KEY to enable analysis, verification and audits.
                  </p>
                )}
              </div>
              <div className="flex items-center justify-between border-t border-border/60 pt-3">
                <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Sparkles className="h-3 w-3" /> Embeddings
                </span>
                <span className="text-[11px]">
                  {runtime?.embeddings.provider} · {runtime?.embeddings.dimension}d
                </span>
              </div>
              <div className="flex items-center justify-between border-t border-border/60 pt-3">
                <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <HardDrive className="h-3 w-3" /> Storage
                </span>
                <span className="text-[11px]">{runtime?.storage.backend}</span>
              </div>
              <div className="flex items-center justify-between border-t border-border/60 pt-3">
                <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Database className="h-3 w-3" /> Database
                </span>
                <span className="max-w-[160px] truncate font-mono text-[9px]" title={runtime?.database_url}>
                  {runtime?.database_url}
                </span>
              </div>
              <div className="flex items-center justify-between border-t border-border/60 pt-3">
                <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                  <Server className="h-3 w-3" /> Background workers
                </span>
                <span className="text-[11px]">{runtime?.workers_enabled ? "enabled" : "disabled"}</span>
              </div>
            </CardContent>
          </Card>

          <Card className="border-zinc-900 bg-zinc-950 text-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-white">Environment variables</CardTitle>
              <CardDescription className="text-zinc-500">
                Secrets and bootstrap settings are never stored in the config table.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="space-y-1.5 font-mono text-[10px]">
                {[
                  "DATABASE_URL",
                  "LLM_API_KEY",
                  "LLM_BASE_URL",
                  "LLM_MODEL",
                  "EMBEDDING_PROVIDER",
                  "S3_BUCKET",
                  "SEED_DEMO_DATA",
                ].map((name) => (
                  <div key={name} className="flex items-center gap-2 text-zinc-400">
                    <span className="h-1 w-1 rounded-full bg-zinc-600" />
                    {name}
                  </div>
                ))}
              </div>
              <p className="mt-3 border-t border-white/10 pt-3 text-[10px] leading-relaxed text-zinc-500">
                Change environment values in your deployment and restart the app. Everything else on this page is
                stored in PostgreSQL.
              </p>
            </CardContent>
          </Card>

          <div className="rounded-xl border border-border bg-muted/25 p-3 text-[10px] leading-relaxed text-muted-foreground">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-foreground">
              <Timer className="h-3 w-3 text-violet-500" /> Buffer intervals
            </div>
            Lower metric intervals flush faster but add more PostgreSQL writes. The hourly conversion interval is
            fixed by design.
          </div>
        </div>
      </div>

      {dirty.length ? (
        <div className="sticky bottom-4 z-20 flex items-center justify-between rounded-xl border border-violet-200 bg-card p-3 shadow-lg">
          <p className="text-xs text-muted-foreground">
            {dirty.length} unsaved change{dirty.length === 1 ? "" : "s"}
          </p>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={reset}>
              Discard
            </Button>
            <Button size="sm" onClick={save} disabled={saving}>
              <Save className="h-3.5 w-3.5" /> Save changes
            </Button>
          </div>
        </div>
      ) : (
        <p className="text-center text-[10px] text-muted-foreground">
          Last configuration change {formatDateTime(items.find((item) => item.updated_at)?.updated_at ?? null)}
        </p>
      )}
    </div>
  );
}

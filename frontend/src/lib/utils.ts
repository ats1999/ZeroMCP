import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatNumber(value: number | null | undefined, compact = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-US", {
    notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 1 : 0,
  }).format(value);
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

export function formatDateShort(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    ...(dateOnly ? { timeZone: "UTC" } : {}),
  }).format(date);
}

export function relativeTime(value: string | null | undefined): string {
  if (!value) return "never";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "never";
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const ranges: [Intl.RelativeTimeFormatUnit, number][] = [
    ["year", 31536000],
    ["month", 2592000],
    ["week", 604800],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
    ["second", 1],
  ];
  for (const [unit, range] of ranges) {
    if (Math.abs(seconds) >= range || unit === "second") {
      return formatter.format(Math.round(seconds / range), unit);
    }
  }
  return "just now";
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
  return `${(ms / 60000).toFixed(1)} min`;
}

export function truncate(text: string, length = 120): string {
  if (text.length <= length) return text;
  return `${text.slice(0, length - 1).trimEnd()}…`;
}

export function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function parseJson(text: string): unknown {
  return JSON.parse(text);
}

export const skillStateMeta: Record<string, { label: string; tone: string; dot: string }> = {
  idle: { label: "Idle", tone: "bg-slate-100 text-slate-700 border-slate-200", dot: "bg-slate-400" },
  analyzing: { label: "Analyzing", tone: "bg-sky-50 text-sky-700 border-sky-200", dot: "bg-sky-500" },
  generating: { label: "Generating", tone: "bg-amber-50 text-amber-700 border-amber-200", dot: "bg-amber-500" },
  shadow: { label: "Shadow", tone: "bg-violet-50 text-violet-700 border-violet-200", dot: "bg-violet-500" },
  published: { label: "Published", tone: "bg-emerald-50 text-emerald-700 border-emerald-200", dot: "bg-emerald-500" },
  not_scriptable: { label: "Not scriptable", tone: "bg-zinc-100 text-zinc-600 border-zinc-200", dot: "bg-zinc-400" },
  failed: { label: "Failed", tone: "bg-rose-50 text-rose-700 border-rose-200", dot: "bg-rose-500" },
};

export function stateMeta(state: string) {
  return skillStateMeta[state] ?? {
    label: state.replace(/_/g, " "),
    tone: "bg-slate-100 text-slate-700 border-slate-200",
    dot: "bg-slate-400",
  };
}

export function schemaExample(schema: unknown): unknown {
  if (!schema || typeof schema !== "object") return {};
  const node = schema as Record<string, any>;
  if (node.default !== undefined) return node.default;
  if (node.examples?.length) return node.examples[0];
  if (node.example !== undefined) return node.example;
  if (node.enum?.length) return node.enum[0];
  const type = Array.isArray(node.type) ? node.type[0] : node.type;
  if (type === "object" || node.properties) {
    const output: Record<string, unknown> = {};
    for (const [key, child] of Object.entries(node.properties ?? {})) {
      output[key] = schemaExample(child);
    }
    return output;
  }
  if (type === "array") return [schemaExample(node.items)];
  if (type === "string") return node.description ? "example text" : "text";
  if (type === "integer" || type === "number") return node.minimum ?? 0;
  if (type === "boolean") return true;
  if (type === "file") {
    return { filename: "example.txt", mime_type: "text/plain", content: "file contents" };
  }
  return null;
}

export async function copyText(text: string): Promise<void> {
  await navigator.clipboard.writeText(text);
}

export function classForStatus(status: "success" | "error" | "info" | string): string {
  if (status === "success") return "bg-emerald-500";
  if (status === "error") return "bg-rose-500";
  return "bg-sky-500";
}

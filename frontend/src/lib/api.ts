import type {
  AgentUsage,
  ConfigItem,
  ConversionRun,
  ConversionStatus,
  HealthResponse,
  LlmCall,
  MonitoringSummary,
  Overview,
  RuntimeConfig,
  SkillDetail,
  SkillEvent,
  SkillInvocation,
  SkillSummary,
  ToolAudit,
  ToolDetail,
  ToolInvocationRecord,
  ToolSummary,
} from "./types";

const BASE = "/api/v1";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData) ? { "content-type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (response.status === 204) return undefined as T;
  const raw = await response.text();
  let parsed: any = null;
  try {
    parsed = raw ? JSON.parse(raw) : null;
  } catch {
    parsed = raw;
  }
  if (!response.ok) {
    const detail =
      typeof parsed?.detail === "string"
        ? parsed.detail
        : parsed?.detail
          ? JSON.stringify(parsed.detail)
          : raw || `Request failed (${response.status})`;
    throw new ApiError(response.status, detail);
  }
  return parsed as T;
}

function qs(params: Record<string, string | number | boolean | string[] | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === "") continue;
    if (Array.isArray(value)) value.forEach((item) => search.append(key, item));
    else search.set(key, String(value));
  }
  const value = search.toString();
  return value ? `?${value}` : "";
}

export const api = {
  health: async (): Promise<HealthResponse> => {
    const response = await fetch("/health");
    if (!response.ok) throw new ApiError(response.status, "Health check failed");
    return (await response.json()) as HealthResponse;
  },

  overview: () => request<Overview>("/stats/overview"),

  skills: (params: { q?: string; tags?: string[]; state?: string; limit?: number; offset?: number } = {}) =>
    request<{ total: number; limit: number; offset: number; items: SkillSummary[]; mode?: string }>(
      `/skills${qs(params)}`,
    ),

  skill: (id: number) => request<SkillDetail>(`/skills/${id}`),

  registerSkill: (skill_md: string, files: Record<string, string> = {}) =>
    request<{ created: boolean; message: string; skill: SkillSummary }>("/skills", {
      method: "POST",
      body: JSON.stringify({ skill_md, files }),
    }),

  uploadSkill: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<{ created: boolean; message: string; skill: SkillSummary }>("/skills/upload", {
      method: "POST",
      body,
    });
  },

  deleteSkill: (id: number) => request<void>(`/skills/${id}`, { method: "DELETE" }),

  recordInvocation: (id: number, body: Record<string, unknown>) =>
    request<{ status: string; pending: number }>(`/skills/${id}/invocations`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  runSkill: (id: number, input: unknown, agentId?: string) =>
    request<{
      mode: string;
      output: unknown;
      tokens_in: number;
      tokens_out: number;
      latency_ms: number;
      verified?: boolean;
      shadow_successes?: number;
      shadow_target?: number;
      published?: boolean;
      tool_id?: number | null;
      audit_due?: boolean;
      state: string;
    }>(`/skills/${id}/run`, {
      method: "POST",
      body: JSON.stringify({ input, agent_id: agentId || undefined }),
    }),

  convertSkill: (id: number, background = true) =>
    request<Record<string, unknown>>(`/skills/${id}/convert${qs({ background })}`, { method: "POST" }),

  tools: (params: { q?: string; tags?: string[]; status?: string; limit?: number } = {}) =>
    request<{ total: number; limit: number; items: ToolSummary[]; note?: string; mode?: string }>(
      `/tools${qs(params)}`,
    ),

  tool: (id: number) => request<ToolDetail>(`/tools/${id}`),

  invokeTool: (id: number, input: unknown, agentId?: string) =>
    request<{
      status: string;
      tool_id: number;
      tool_name: string;
      output: unknown;
      duration_ms: number;
      agent_id: string | null;
      pending_calls: number;
      audit_due: boolean;
    }>(`/tools/${id}/invoke`, {
      method: "POST",
      body: JSON.stringify({ input, agent_id: agentId || undefined }),
    }),

  auditTool: (id: number, input: unknown) =>
    request<ToolAudit>(`/tools/${id}/audit`, {
      method: "POST",
      body: JSON.stringify({ input }),
    }),

  deleteTool: (id: number) => request<void>(`/tools/${id}`, { method: "DELETE" }),

  conversions: () => request<ConversionStatus>("/conversions/status"),
  conversionRuns: (limit = 20) => request<{ items: ConversionRun[] }>(`/conversions/runs${qs({ limit })}`),
  runConversion: (options: { skill_id?: number; background?: boolean } = {}) =>
    request<Record<string, unknown>>(`/conversions/run${qs(options)}`, { method: "POST" }),

  skillInvocations: (params: { limit?: number; offset?: number; skill_id?: number; agent_id?: string; mode?: string } = {}) =>
    request<{ total: number; items: SkillInvocation[] }>(`/invocations/skills${qs(params)}`),

  toolInvocations: (params: { limit?: number; offset?: number; tool_id?: number; agent_id?: string } = {}) =>
    request<{ total: number; pending_total: number; items: ToolInvocationRecord[] }>(
      `/invocations/tools${qs(params)}`,
    ),

  llmCalls: (params: { limit?: number; offset?: number; purpose?: string; success?: boolean } = {}) =>
    request<{ total: number; items: LlmCall[] }>(`/llm-calls${qs(params)}`),

  agents: () => request<{ items: AgentUsage[] }>("/agents"),

  config: () => request<{ items: ConfigItem[] }>("/config"),
  updateConfig: (values: Record<string, unknown>) =>
    request<{ message: string; values: Record<string, unknown> }>("/config", {
      method: "PUT",
      body: JSON.stringify({ values }),
    }),
  runtimeConfig: () => request<RuntimeConfig>("/config/runtime"),

  queues: () => request<Record<string, any>>("/monitoring/queues"),
  monitoringSummary: () => request<MonitoringSummary>("/monitoring/summary"),
  toolAudits: (params: { limit?: number; success?: boolean } = {}) =>
    request<{ total: number; items: ToolAudit[] }>(`/monitoring/tool-audits${qs(params)}`),
  events: (params: { limit?: number; skill_id?: number } = {}) =>
    request<{ total: number; items: SkillEvent[] }>(`/monitoring/events${qs(params)}`),
};

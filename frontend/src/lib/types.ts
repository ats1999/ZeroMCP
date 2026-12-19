export interface SkillSummary {
  id: number;
  name: string;
  slug: string;
  description: string;
  tags: string[];
  version: string;
  hash: string;
  is_scriptable: boolean | null;
  author: string | null;
  conversion_state: string;
  conversion_reason: string | null;
  conversion_error: string | null;
  last_checked_at: string | null;
  shadow_successes: number;
  shadow_target: number;
  published_tool_id: number | null;
  script_version: number;
  has_script: boolean;
  created_at: string;
  updated_at: string;
  use_count: number | null;
  last_used_at: string | null;
  score?: number;
  matched_chunks?: number;
  bm25_rank?: number | null;
  vector_rank?: number | null;
  bm25_score?: number | null;
  vector_score?: number | null;
  best_chunk_index?: number | null;
  snippet?: string | null;
}

export interface SkillEvent {
  id: number;
  skill_id: number;
  event: string;
  detail: Record<string, unknown>;
  created_at: string;
  skill_name?: string;
}

export interface SkillInvocation {
  id: number;
  skill_id?: number;
  skill_name?: string;
  agent_id: string | null;
  execution_mode: string;
  success: boolean;
  tokens_in: number;
  tokens_out: number;
  latency_ms: number;
  error: string | null;
  created_at: string;
}

export interface ToolSummary {
  id: number;
  skill_id: number | null;
  source_skill_name: string | null;
  name: string;
  slug: string;
  description: string;
  tags: string[];
  version: string;
  status: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  direct_stats: DirectStats | null;
  use_count: number;
  pending_count: number;
  last_used_at: string | null;
  runs_since_audit: number;
  audit_interval: number;
  created_at: string;
  updated_at: string;
  score?: number;
  matched_chunks?: number;
  bm25_rank?: number | null;
  vector_rank?: number | null;
  bm25_score?: number | null;
  vector_score?: number | null;
  best_chunk_index?: number | null;
  snippet?: string | null;
}

export interface NumericSummary {
  avg: number | null;
  min: number | null;
  max: number | null;
  p90: number | null;
}

export interface DirectStats {
  sample_size: number;
  window: number;
  tokens_in: NumericSummary;
  tokens_out: NumericSummary;
  total_tokens: NumericSummary;
  latency_ms: NumericSummary;
  computed_at: string;
}

export interface ToolAudit {
  id: number;
  tool_id: number;
  tool_name?: string;
  success: boolean;
  reason: string;
  script_output: unknown;
  direct_output: unknown;
  tokens_in: number;
  tokens_out: number;
  created_at: string;
}

export interface ToolDetail extends ToolSummary {
  metrics: {
    total_calls: number;
    successes: number;
    errors: number;
    success_rate: number | null;
    avg_duration_ms: number | null;
  };
  audits: ToolAudit[];
  audit_summary: { total: number; passed: number; pass_rate: number | null };
  recent_invocations: Array<{
    id: number;
    agent_id: string | null;
    count: number;
    success_count: number;
    error_count: number;
    total_duration_ms: number;
    created_at: string;
  }>;
  pending: Record<string, unknown>;
  llm_audits_enabled: boolean;
}

export interface SkillDetail extends SkillSummary {
  content: string;
  skill_md: string;
  file_manifest: Array<{ path: string; size: number; content_type: string }>;
  input_schema: Record<string, unknown> | null;
  output_schema: Record<string, unknown> | null;
  conversion_stats: DirectStats | null;
  last_conversion_attempt_at: string | null;
  bundle_url: string;
  script_url: string | null;
  recent_invocations: SkillInvocation[];
  events: SkillEvent[];
  direct_stats: DirectStats;
  pending_invocations: number;
  tool: ToolSummary | null;
}

export interface ActivityItem {
  type: string;
  title: string;
  subtitle: string;
  status: "success" | "error" | "info" | string;
  created_at: string;
}

export interface Overview {
  kpis: {
    skills: number;
    active_tools: number;
    skill_invocations_24h: number;
    tool_calls_24h: number;
    tokens_24h: number;
    tokens_in_24h: number;
    tokens_out_24h: number;
    llm_calls_24h: number;
    error_rate_24h: number;
  };
  series: Array<{
    date: string;
    skill_invocations: number;
    tool_calls: number;
    tokens_in: number;
    tokens_out: number;
  }>;
  conversion_states: Record<string, number>;
  top_skills: Array<{
    id: number;
    name: string;
    description: string;
    tags: string[];
    conversion_state: string;
    is_scriptable: boolean | null;
    use_count: number;
    tokens_in: number;
    tokens_out: number;
    last_used_at: string | null;
  }>;
  top_tools: Array<{
    id: number;
    name: string;
    description: string;
    status: string;
    use_count: number;
    success_rate: number | null;
    last_used_at: string | null;
    avg_latency_ms: number | null;
  }>;
  activity: ActivityItem[];
  queues: {
    pending_skill_invocations: number;
    pending_tool_calls: number;
    scheduler: SchedulerState;
    last_conversion_run: string | null;
  };
  generated_at: string;
}

export interface SchedulerState {
  last_attempt_at: string | null;
  next_run_at: string | null;
  last_error: string | null;
  scheduled_runs: number;
}

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  time: string;
  database: { ok: boolean; extensions: Record<string, string>; error: string | null };
  llm: { configured: boolean; model: string };
  embeddings: { provider: string; model: string; dimension: number };
  storage: { backend: string };
  buffers: { pending_skill_invocations: number; pending_tool_calls: number };
  scheduler: SchedulerState;
  workers_enabled: boolean;
}

export interface ConversionStatus {
  llm_configured: boolean;
  llm_model: string | null;
  running: boolean;
  interval_hours: number;
  min_uses_per_hour: number;
  shadow_runs_required: number;
  generation_retries: number;
  tool_audit_interval: number;
  cron_enabled: boolean;
  states: Record<string, number>;
  last_run: ConversionRun | null;
  last_cron_run: ConversionRun | null;
  next_cron_run_at: string | null;
  pending_shadow: number;
  scheduler: SchedulerState;
}

export interface ConversionRun {
  id: number;
  trigger: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  skills_checked: number;
  converted: number;
  not_scriptable: number;
  published: number;
  errors: number;
  detail: Record<string, unknown>;
}

export interface LlmCall {
  id: number;
  provider: string;
  model: string;
  purpose: string;
  skill_id: number | null;
  tool_id: number | null;
  tokens_in: number;
  tokens_out: number;
  duration_ms: number;
  success: boolean;
  error: string | null;
  created_at: string;
}

export interface ConfigItem {
  key: string;
  value: unknown;
  default: unknown;
  description: string;
  type: "int" | "bool" | "str";
  updated_at: string | null;
}

export interface RuntimeConfig {
  app_name: string;
  version: string;
  database_url: string;
  llm: { configured: boolean; base_url: string; model: string; timeout_seconds: number };
  embeddings: { provider: string; model: string; dimension: number; local: boolean };
  storage: { backend: string; s3_bucket: string | null; s3_prefix: string | null };
  workers_enabled: boolean;
  seeded_demo_data: boolean;
}

export interface AgentUsage {
  agent_id: string;
  skill_invocations: number;
  tool_calls: number;
  tokens_in: number;
  tokens_out: number;
  last_used_at: string | null;
}

export interface ToolInvocationRecord {
  id: number;
  tool_id: number;
  tool_name: string;
  agent_id: string | null;
  count: number;
  success_count: number;
  error_count: number;
  total_duration_ms: number;
  created_at: string;
}

export interface MonitoringSummary {
  tools: { total: number; active: number; degraded: number; disabled: number };
  tool_calls: { flushed: number; errors: number; pending: number };
  audits: { total: number; passed: number; failed: number; pass_rate: number | null };
  skills: number;
  queues: { pending_skill_invocations: number; pending_tool_calls: number };
  scheduler: SchedulerState;
}

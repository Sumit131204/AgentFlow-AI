import type { Summary } from "./api";
export type Agent =
  "supervisor" | "planner" | "research" | "analysis" | "writer" | "reviewer";
export type Plan = {
  tasks: { id: string; goal: string }[];
  research_scope: string;
  requests: { name: "http" | "fixture"; url: string }[];
};
export type Review = { passed: boolean; issues: string[] };
export type Evidence = {
  id: string;
  title: string;
  source: string;
  excerpt: string;
};
export type Source = {
  id: string;
  original_url: string;
  final_url: string;
  retrieved_at: number;
};
export type Report = {
  report: string;
  review: Review;
  evidence: Evidence[];
  sources_metadata: Source[];
  citations: string[];
};
export type Step = { ordinal: number } & (
  | { agent: "planner"; output: Plan | null }
  | { agent: "reviewer"; output: Review | null }
  | {
      agent: "research";
      output: { evidence: Evidence[]; gaps: string[] } | null;
    }
  | { agent: "writer" | "analysis" | "supervisor"; output: unknown }
);
export type Totals = {
  calls: number;
  known_input_tokens: number;
  known_output_tokens: number;
  unknown_usage_calls: number;
  missing_rate_calls: number;
  estimated_cost_usd: number | string | null;
};
export type Attempt = {
  ordinal: number;
  number: number;
  status: string;
  started_at: number;
  finished_at: number | null;
  error_code: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  model: string | null;
  provider?: string;
  agent?: Agent;
  estimated_cost_usd?: number | string | null;
  usage_source?: "estimated" | "reported" | "unknown";
  rate: {
    effective_date: string;
    input_usd_per_million: string;
    output_usd_per_million: string;
  } | null;
};
export type Run = Summary & {
  background: boolean;
  context: string;
  sources: string[];
  sources_metadata: Source[];
  evidence: { id: string; source_id: string; excerpt: string }[];
  steps: Step[];
  attempts: Attempt[];
  usage: Totals & { by_agent: Partial<Record<Agent, Totals>> };
  event_sequence: number;
  control: "pause" | "cancel" | null;
  approval: {
    id: string;
    plan_ordinal: number;
    requested_at: number;
    decision: "approve" | "reject" | null;
  } | null;
  failure_code: string | null;
};
export type RunEvent = {
  sequence: number;
  timestamp: number;
  kind: string;
  agent?: Agent;
  ordinal?: number;
  attempt?: number;
  outcome?: string;
  code?: string;
  decision?: string;
  retry_of?: string;
};

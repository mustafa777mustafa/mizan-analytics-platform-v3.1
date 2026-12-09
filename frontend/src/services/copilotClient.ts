import { ApiError, DEFAULT_API_BASE, fetchWithAuthRetry } from "./authClient";

export type CopilotSection =
  | "data_preparation"
  | "workflow"
  | "kpi_builder"
  | "chart_builder"
  | "exploration"
  | "reports";

export interface CopilotContextRef {
  workspace_id?: string | null;
  project_id?: string | null;
  dataset_id?: string | null;
  dataset_version?: number | null;
  workflow_run_id?: string | null;
  stage_number?: number | null;
  section: CopilotSection;
}

export interface CopilotCustomerPreview {
  what_i_understood: string;
  what_i_will_do: string[];
  data_i_will_use: Record<string, unknown>;
  expected_result: string;
  expected_impact: Record<string, unknown>;
  approval_requirements: Record<string, unknown>;
}

export interface CopilotPlanResponse {
  plan_id: string;
  conversation_id: string;
  lifecycle_state: string;
  intent: {
    operation_type: string;
    customer_objective: string;
    relevant_columns: string[];
    is_data_changing: boolean;
    needs_clarification: boolean;
    clarification_questions: string[];
    assumptions: string[];
    confidence: number;
  };
  operation_spec: Record<string, unknown>;
  preview: CopilotCustomerPreview;
  compiled_code_preview: string | null;
  compiled_language: string;
  validation_errors: string[];
  clarification_questions: string[];
  model_used: string;
}

export interface CopilotExecutionResponse {
  plan_id: string;
  execution_id: string;
  lifecycle_state: string;
  what_was_executed: string;
  data_used: Record<string, unknown>;
  what_changed: string[];
  actual_result: Record<string, unknown>;
  generated_artifact_id: string | null;
  dataset_version_before: number | null;
  dataset_version_after: number | null;
  output_references: string[];
  validation_outcome: Record<string, unknown>;
  warnings: string[];
  errors: string[];
  limitations: string[];
  provenance: Record<string, unknown>;
  executed_at: string;
}

async function parseCopilotResponse<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep fallback detail
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export async function planCopilotInstruction(params: {
  instruction: string;
  language: "ar" | "en";
  context: CopilotContextRef;
  conversation_id?: string | null;
  clarification_response?: string | null;
  csrfToken: string;
}): Promise<CopilotPlanResponse> {
  const resp = await fetchWithAuthRetry(`${DEFAULT_API_BASE}/api/v1/copilot/plan`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": params.csrfToken,
    },
    body: JSON.stringify({
      instruction: params.instruction,
      language: params.language,
      context: params.context,
      conversation_id: params.conversation_id ?? undefined,
      clarification_response: params.clarification_response ?? undefined,
    }),
  });
  return parseCopilotResponse<CopilotPlanResponse>(resp);
}

export async function executeCopilotPlan(params: {
  plan_id: string;
  approved: boolean;
  privileged_approved?: boolean;
  idempotency_key?: string;
  csrfToken: string;
}): Promise<CopilotExecutionResponse> {
  const resp = await fetchWithAuthRetry(`${DEFAULT_API_BASE}/api/v1/copilot/execute`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": params.csrfToken,
    },
    body: JSON.stringify({
      plan_id: params.plan_id,
      approved: params.approved,
      privileged_approved: params.privileged_approved ?? false,
      idempotency_key: params.idempotency_key,
    }),
  });
  return parseCopilotResponse<CopilotExecutionResponse>(resp);
}

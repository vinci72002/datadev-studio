import type { ProjectDelivery } from '../projects/projectsApi'
import type { TableRef } from '../requirements/requirementsApi'

export type Parameters = {
  compute_engine: string | null
  target_storage: string | null
  scheduler: string | null
  constraints: string | null
}

export type Engines = Omit<Parameters, 'constraints'>
export type DocumentUpdate = ProjectDelivery & { project_name: string; engines: Partial<Engines> }

export type Flow = {
  nodes: { id: string; label: string; description: string; technical_name?: string }[]
  edges: { source: string; target: string; label: string | null }[]
}

export type SolutionResult = {
  solution_overview: { background: string | null; objectives: string[]; solution_summary: string }
  technology_selection: {
    component: string; technology: string; basis: 'known_environment' | 'ai_recommendation' | null
    rationale: string; conditions: string[]
  }[]
  data_architecture: { flow: Flow; source_inputs: { table: TableRef; fields: string[] }[]; notes: string[] }
  processing_design: {
    field_calculations: {
      target_table: string; target_field: string; sources: { table: TableRef; field: string }[]
      target_dependencies: string[]; calculation: string
    }[]
    scenarios: {
      mode: 'initialization' | 'routine' | 'historical_recompute'
      status: 'proposed' | 'pending' | 'not_applicable'
      design: string
      conditions: string[]
    }[]
    common_mechanisms: {
      write_strategy: string | null
      transaction_boundary: string | null
      idempotency: string | null
      concurrency_control: string | null
      failure_rollback: string | null
      recovery: string | null
    }
  }
  physical_data_models: {
    name: string
    role: 'target' | 'intermediate'
    purpose: string
    fields: { name: string; data_type: string; nullable: boolean | null; description: string }[]
    primary_key: string[]
    indexes: { name: string; fields: string[]; purpose: string }[]
    partition: { fields: string[]; strategy: string } | null
  }[]
  orchestration_design: {
    flow: Flow
    schedule: string | null
    tasks: {
      id: string
      name: string
      task_type: string
      schedule: string | null
      dependencies: string[]
      parameters: string[]
      execution_order: number
    }[]
  }
  data_quality_and_operations: {
    quality_checks: string[]
    reconciliation: string[]
    monitoring: string[]
    alerts: string[]
    recovery: string[]
  }
  testing_and_acceptance: {
    environment: string | null
    data_preparation: string[]
    scenarios: {
      name: string
      category: 'normal' | 'boundary' | 'historical_change' | 'recovery'
      steps: string[]
      expected_result: string
      actual_result: 'pending'
    }[]
    acceptance_criteria: string[]
  }
  deployment_and_rollback: {
    prerequisites: string[]
    deployment_steps: string[]
    verification: string[]
    rollback_steps: string[]
  }
  assumptions_and_risks: {
    id: string
    open_question: string
    adopted_approach: string | null
    potential_impact: string
    risk_level: 'high' | 'medium' | 'low' | null
  }[]
}

export type SolutionView = {
  document: ProjectDelivery & {
    project_name: string
    engines: Engines
    title: string
    generated_at: string | null
    status: 'design_draft'
  }
  parameters: Parameters
  configured: boolean
  legacy: boolean
  analyses_ready: boolean
  stale: boolean
  result: SolutionResult | null
  result_model: string | null
  result_at: string | null
  run: {
    status: 'running' | 'succeeded' | 'failed'
    model: string
    input_tokens: number | null
    output_tokens: number | null
    duration_ms: number | null
    error: string | null
  } | null
}

export async function solutionRequest(
  id: string, action: 'read' | 'save' | 'generate' | 'document', body?: Parameters | DocumentUpdate, signal?: AbortSignal,
): Promise<SolutionView> {
  const [path, method] = { read: ['', 'GET'], save: ['/parameters', 'PUT'], generate: ['/generate', 'POST'], document: ['/document', 'PUT'] }[action]
  const response = await fetch(`/api/projects/${encodeURIComponent(id)}/solution${path}`, {
    method, signal, cache: 'no-store',
    ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload) {
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : '暂时无法访问技术方案服务。')
  }
  return payload
}

export type Evidence = { source: 'document' | 'ddl'; excerpt: string }
export type TableRef = { database_name: string | null; schema_name: string | null; name: string }

export type Stage1Result = {
  business_overview: {
    background: string | null
    objectives: string[]
    in_scope: string[]
    out_of_scope: string[]
    grain: string | null
    evidence: Evidence[]
    assumptions: string[]
    open_questions: string[]
  }
  data_sources: {
    tables: { table: TableRef; purpose: string | null; fields: string[]; primary_key: string[]; evidence: Evidence[] }[]
    relationships: {
      left_table: TableRef
      right_table: TableRef
      column_pairs: { left_field: string; right_field: string }[]
      cardinality: string | null
      basis: 'fact' | 'inference'
      explanation: string
      evidence: Evidence[]
    }[]
    dependencies: string[]
    assumptions: string[]
    open_questions: string[]
  }
}

type AnalysisView<Result> = {
  result: Result | null
  result_model: string | null
  result_at: string | null
  stale: boolean
  configured: boolean
  has_document: boolean
  has_metadata: boolean
  run: {
    status: 'running' | 'succeeded' | 'failed'
    model: string
    started_at: string
    finished_at: string | null
    input_tokens: number | null
    output_tokens: number | null
    duration_ms: number | null
    error: string | null
  } | null
}

export type Stage1View = AnalysisView<Stage1Result>

export type TargetField = {
  name: string
  data_type: string | null
  nullable: boolean | null
  meaning: string | null
  specified: ('name' | 'data_type' | 'nullable' | 'meaning')[]
  evidence: Evidence[]
}

export type TargetTable = {
  name: string
  purpose: string | null
  grain: string | null
  unique_key: string[] | null
  specified: ('name' | 'purpose' | 'grain' | 'unique_key')[]
  fields: TargetField[]
  evidence: Evidence[]
}

export type Stage2Result = {
  target_data_models: TargetTable[]
  mapping_and_calculation: {
    tables: {
      target_table: string
      table_rules: { kind: 'filter' | 'join' | 'grouping' | 'other'; logic: string; evidence: Evidence[] }[]
      field_mappings: {
        target_field: string
        source_fields: { table: TableRef; field: string }[]
        target_dependencies: string[]
        mapping_type: 'DIRECT' | 'LOOKUP' | 'AGGREGATE' | 'DERIVED' | 'SYSTEM' | null
        calculation: string | null
        open_question: string | null
        evidence: Evidence[]
      }[]
      open_questions: string[]
    }[]
    open_questions: string[]
  }
}

type Stage2View = AnalysisView<Stage2Result> & { stage_1_ready: boolean }
export type Basis = 'explicit' | 'suggestion' | 'pending'
export type NonFunctionalCategory =
  | 'performance' | 'freshness' | 'volume_scalability' | 'reliability'
  | 'security' | 'retention' | 'monitoring' | 'cost'

export type Stage3Result = {
  data_processing: {
    topic: string; item: string; requirement: string; basis: Basis; evidence: Evidence[]
  }[]
  quality_and_acceptance: {
    name: string
    check_type: 'completeness' | 'uniqueness' | 'accuracy' | 'consistency' | 'anomaly' | 'idempotency'
    check_object: string
    rule: string
    expected_result: string
    basis: Basis
    evidence: Evidence[]
  }[]
  non_functional_requirements: {
    category: NonFunctionalCategory; requirement: string | null; basis: Basis | 'unspecified'; evidence: Evidence[]
  }[]
}

type Stage3View = AnalysisView<Stage3Result> & { stage_1_ready: boolean; stage_2_ready: boolean }
export type ReviewRisk = {
  title: string
  type: 'REQUIREMENT_GAP' | 'RULE_CONFLICT' | 'DATA_FEASIBILITY' | 'DATA_RISK' | 'OPEN_QUESTION'
  severity: 'HIGH' | 'MEDIUM' | 'LOW'
  affected_objects: string[]
  description: string
  impact: string
  recommendation: string
  blocks_design: boolean
  evidence: Evidence[]
}

export type Stage4Result = { risks_and_open_questions: ReviewRisk[] }
type Stage4View = AnalysisView<Stage4Result> & { stage_1_ready: boolean; stage_2_ready: boolean; stage_3_ready: boolean }
export type StageViews = { 1: Stage1View; 2: Stage2View; 3: Stage3View; 4: Stage4View }

export async function stageRequest<S extends keyof StageViews>(
  id: string, stage: S, method: 'GET' | 'POST', signal?: AbortSignal,
): Promise<StageViews[S]> {
  const response = await fetch(`/api/projects/${encodeURIComponent(id)}/requirements/stage-${stage}`, {
    method, signal, cache: 'no-store',
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok || !payload) {
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : '暂时无法访问分析服务。')
  }
  return payload
}

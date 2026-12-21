/** Typed client for the Excel Flow tool. */

const BASE = '/api/tools/excel-flow'

export interface StepTypeSpec {
  type_id: string
  display_name: string
  description: string
  icon: string
  category: string
  input_schema: Record<string, { name: string; required: boolean }>
  output_schema: Record<string, { name: string; data_type: string }>
  config_schema: { properties?: Record<string, unknown>; required?: string[] }
}

export interface WpStep {
  id: string
  step_type: string
  name: string
  config: Record<string, unknown>
  position_x: number
  position_y: number
  status: 'pending' | 'done' | 'stale' | 'error'
}

export interface WpEdge {
  id: string
  source_step_id: string
  target_step_id: string
  output_key: string
  input_key: string
}

export interface Workpaper {
  id: string
  name: string
  description: string
  status: string
  owner: string
  steps: WpStep[]
  edges: WpEdge[]
}

export interface ColumnMeta {
  name: string
  type: 'number' | 'text' | 'date' | 'empty'
}

export interface StepOutputPayload {
  status: string
  active_key: string | null
  data_type: string
  non_tabular: unknown
  total: number
  offset: number
  limit: number
  columns: string[]
  column_meta: ColumnMeta[]
  rows: Record<string, unknown>[]
  outputs: { key: string; type: string; rows: number }[]
}

export interface WorkbookSheet {
  name: string
  rows: number
  columns: string[]
}

export interface WorkbookPayload {
  file_ref: string
  sheets: WorkbookSheet[]
  active: string
  total: number
  offset: number
  limit: number
  columns: string[]
  column_meta: ColumnMeta[]
  rows: Record<string, unknown>[]
}

export interface WorkpaperSummary {
  id: string
  name: string
  description: string
  status: string
  step_count: number
  updated_at: string | null
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    credentials: 'include',
    ...init,
    headers: {
      ...(init.body && !(init.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...(init.headers || {}),
    },
  })
  const json = (await response.json().catch(() => null)) as { data?: T; detail?: string } | null
  if (!response.ok) throw new Error(json?.detail || `${response.status} ${response.statusText}`)
  return (json && 'data' in json ? (json.data as T) : (json as T))
}

export const flowApi = {
  list: () => call<WorkpaperSummary[]>('/workpapers'),
  get: (id: string) => call<Workpaper>(`/workpapers/${id}`),
  create: (name: string) => call<{ id: string }>('/workpapers', { method: 'POST', body: JSON.stringify({ name }) }),
  remove: (id: string) => call(`/workpapers/${id}`, { method: 'DELETE' }),
  catalog: () => call<StepTypeSpec[]>('/step-types'),
  addStep: (wpId: string, body: Record<string, unknown>) =>
    call<WpStep>(`/workpapers/${wpId}/steps`, { method: 'POST', body: JSON.stringify(body) }),
  patchStep: (wpId: string, stepId: string, body: Record<string, unknown>) =>
    call<{ step: WpStep; stale_downstream: string[] }>(`/workpapers/${wpId}/steps/${stepId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  removeStep: (wpId: string, stepId: string) =>
    call(`/workpapers/${wpId}/steps/${stepId}`, { method: 'DELETE' }),
  addEdge: (wpId: string, body: Record<string, unknown>) =>
    call<WpEdge>(`/workpapers/${wpId}/edges`, { method: 'POST', body: JSON.stringify(body) }),
  removeEdge: (wpId: string, edgeId: string) =>
    call(`/workpapers/${wpId}/edges/${edgeId}`, { method: 'DELETE' }),
  run: (wpId: string, force = false) =>
    call<{ status: string; ran: number; skipped: number; results: unknown[] }>(
      `/workpapers/${wpId}/run?force=${force}`,
      { method: 'POST' },
    ),
  output: (
    wpId: string,
    stepId: string,
    opts: { outputKey?: string; offset?: number; limit?: number } = {},
  ) => {
    const params = new URLSearchParams()
    if (opts.outputKey) params.set('output_key', opts.outputKey)
    if (opts.offset) params.set('offset', String(opts.offset))
    if (opts.limit) params.set('limit', String(opts.limit))
    const qs = params.toString()
    return call<StepOutputPayload>(
      `/workpapers/${wpId}/steps/${stepId}/output${qs ? `?${qs}` : ''}`,
    )
  },
  workbook: (
    wpId: string,
    opts: { fileRef?: string; sheet?: string; offset?: number; limit?: number } = {},
  ) => {
    const params = new URLSearchParams()
    if (opts.fileRef) params.set('file_ref', opts.fileRef)
    if (opts.sheet) params.set('sheet', opts.sheet)
    if (opts.offset) params.set('offset', String(opts.offset))
    if (opts.limit) params.set('limit', String(opts.limit))
    const qs = params.toString()
    return call<WorkbookPayload>(`/workpapers/${wpId}/workbook${qs ? `?${qs}` : ''}`)
  },
  createDemo: () => call<{ id: string }>('/demo', { method: 'POST' }),
  upload: (wpId: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return call<{ file_ref: string; sheets: { name: string; rows: number; columns: string[] }[] }>(
      `/workpapers/${wpId}/upload`,
      { method: 'POST', body: form },
    )
  },
  exportUrl: (wpId: string) => `${BASE}/workpapers/${wpId}/export`,
  demoWorkbookUrl: `${BASE}/demo/workbook`,
}

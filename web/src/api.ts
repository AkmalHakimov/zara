/** Typed API client for Zara backend */

const BASE = '/api'

/**
 * Return the Telegram initData string if running inside a Mini App,
 * or null when running in a regular browser.
 *
 * The server validates this with HMAC-SHA256; it must NEVER be
 * spoofed or forwarded without the bot token on the server side.
 */
export function getTelegramInitData(): string | null {
  try {
    const tg = (window as any).Telegram?.WebApp
    if (tg?.initData) return tg.initData as string
  } catch {}
  return null
}

export function isMiniApp(): boolean {
  return getTelegramInitData() !== null
}

function buildHeaders(extra?: HeadersInit): HeadersInit {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(extra as Record<string, string>),
  }
  const initData = getTelegramInitData()
  if (initData) {
    headers['X-Telegram-InitData'] = initData
  }
  return headers
}

async function request<T>(path: string, opts?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: buildHeaders(opts?.headers as HeadersInit),
  })
  if (!res.ok) {
    const err = await res.text()
    throw new Error(`API ${res.status}: ${err}`)
  }
  return res.json()
}

// ── Types ───────────────────────────────────────────────────────────────────

export interface Source {
  title: string
  path: string
  score: number
  source: string
}

export interface MemoryCandidate {
  type: string
  text: string
  confidence: number
  links: string[]
}

export interface ChatResponse {
  answer: string
  sources: Source[]
  memory_candidates: MemoryCandidate[]
  memories_extracted: number
  pending_review: boolean
  // Tool confirmation
  requires_confirmation?: boolean
  action_id?: string
  action_summary?: string
  tool_name?: string
}

export interface Memory {
  id: string
  type: string
  text: string
  confidence: number
  status: string
  links: string[]
  tags: string[]
  source: string
  created_at: string | null
}

export interface GraphNode {
  id: string
  data: {
    label: string
    type: string
    path: string
    path_id: string
    tags: string[]
    color: string
  }
  position: { x: number; y: number }
}

export interface GraphEdge {
  id: string
  source: string
  target: string
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

/** Agent 1 graph shape returned by GET /api/graph/mini */
export interface MiniGraphNode {
  id: string
  type: string
  label: string
  summary?: string
  confidence?: number
  updated_at?: string
}

export interface MiniGraphEdge {
  id: string
  source: string
  target: string
  type?: string
}

export interface MiniGraphData {
  tenant_id: string
  nodes: MiniGraphNode[]
  edges: MiniGraphEdge[]
}

export interface NoteDetail {
  id: string
  title: string
  content: string
  frontmatter: Record<string, unknown>
  links: string[]
  tags: string[]
  path: string
}

export interface Tool {
  name: string
  description: string
  access_level: string
  configured: boolean
  setup_hint: string
  enabled: boolean
  last_used: number | null
  last_used_ago: string | null
}

// ── Endpoints ───────────────────────────────────────────────────────────────

export const api = {
  chat: (message: string, review = false) =>
    request<ChatResponse>('/chat', {
      method: 'POST',
      body: JSON.stringify({ message, source: 'web', review }),
    }),

  search: (q: string, top_k = 10) =>
    request<Memory[]>(`/search?q=${encodeURIComponent(q)}&top_k=${top_k}`),

  memories: (status?: string, type?: string) => {
    const params = new URLSearchParams()
    if (status) params.set('status', status)
    if (type) params.set('type', type)
    return request<Memory[]>(`/memories?${params}`)
  },

  approveMemory: (id: string) =>
    request<{ ok: boolean }>(`/memories/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'approved' }),
    }),

  rejectMemory: (id: string) =>
    request<{ ok: boolean }>(`/memories/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'rejected' }),
    }),

  deleteMemory: (id: string) =>
    request<{ ok: boolean }>(`/memories/${id}`, { method: 'DELETE' }),

  graph: () => request<GraphData>('/graph'),

  /** Telegram Mini App — tenant-scoped graph. Requires X-Telegram-InitData header (injected automatically). */
  miniGraph: (params?: { node_type?: string; search?: string; limit?: number }) => {
    const p = new URLSearchParams()
    if (params?.node_type) p.set('node_type', params.node_type)
    if (params?.search)    p.set('search', params.search)
    if (params?.limit)     p.set('limit', String(params.limit))
    const qs = p.toString() ? `?${p}` : ''
    return request<MiniGraphData>(`/graph/mini${qs}`)
  },

  research: (query: string) =>
    request<{ query: string; answer: string; sources: Array<{ title: string; url: string; excerpt: string; retrieved_at: string }> }>(
      '/research',
      { method: 'POST', body: JSON.stringify({ query }) },
    ),

  note: (id: string) => request<NoteDetail>(`/notes/${id}`),

  profile: (section: string) =>
    request<{ section: string; content: string }>(`/profile/${section}`),

  updateProfile: (section: string) =>
    request<{ section: string; updated: boolean; content: string }>(
      `/profile/${section}/update`,
      { method: 'POST' }
    ),

  tools: () => request<Tool[]>('/tools'),

  enableTool: (name: string) =>
    request<{ ok: boolean }>(`/tools/${name}/enable`, { method: 'POST' }),

  disableTool: (name: string) =>
    request<{ ok: boolean }>(`/tools/${name}/disable`, { method: 'POST' }),

  confirmAction: (action_id: string) =>
    request<{ ok: boolean; answer: string }>(
      `/chat/confirm/${action_id}`,
      { method: 'POST' }
    ),

  cancelAction: (action_id: string) =>
    request<{ ok: boolean }>(
      `/chat/cancel/${action_id}`,
      { method: 'POST' }
    ),

  audit: (lines = 100) => request<{ log: string }>(`/audit?lines=${lines}`),

  ingest: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return fetch(`${BASE}/ingest`, { method: 'POST', body: form }).then(r => r.json())
  },
}

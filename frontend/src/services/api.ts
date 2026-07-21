import type {
  AccessToken,
  DocumentUploadResult,
  IngestionJob,
  KnowledgeBase,
  KnowledgeBaseInput,
  KnowledgeDocument,
  Readiness,
  RetrievalSearchInput,
  RetrievalSearchResponse,
  User,
} from '@/types/api'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
export const API_DOCS_URL = import.meta.env.VITE_API_DOCS_URL
  || (import.meta.env.DEV ? 'http://127.0.0.1:8000/docs' : '/docs')

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly detail?: unknown,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

interface ApiOptions extends RequestInit {
  token?: string | null
}

async function apiRequest<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.token) {
    headers.set('Authorization', `Bearer ${options.token}`)
  }
  const response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers })
  if (!response.ok) {
    let detail: unknown
    try {
      detail = (await response.json() as { detail?: unknown }).detail
    } catch {
      detail = undefined
    }
    const message = typeof detail === 'string'
      ? detail
      : typeof detail === 'object' && detail && 'message' in detail
        ? String(detail.message)
        : `请求失败（HTTP ${response.status}）`
    throw new ApiError(message, response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return await response.json() as T
}

export function register(username: string, password: string): Promise<User> {
  return apiRequest<User>('/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
}

export function login(username: string, password: string): Promise<AccessToken> {
  const body = new URLSearchParams({ username, password })
  return apiRequest<AccessToken>('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
}

export function getCurrentUser(token: string): Promise<User> {
  return apiRequest<User>('/auth/me', { token })
}

export function listKnowledgeBases(token: string): Promise<KnowledgeBase[]> {
  return apiRequest<KnowledgeBase[]>('/knowledge-bases', { token })
}

export function getKnowledgeBase(token: string, knowledgeBaseId: string): Promise<KnowledgeBase> {
  return apiRequest<KnowledgeBase>(`/knowledge-bases/${knowledgeBaseId}`, { token })
}

export function createKnowledgeBase(
  token: string,
  input: KnowledgeBaseInput,
): Promise<KnowledgeBase> {
  return apiRequest<KnowledgeBase>('/knowledge-bases', {
    method: 'POST',
    token,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function updateKnowledgeBase(
  token: string,
  knowledgeBaseId: string,
  input: Partial<KnowledgeBaseInput>,
): Promise<KnowledgeBase> {
  return apiRequest<KnowledgeBase>(`/knowledge-bases/${knowledgeBaseId}`, {
    method: 'PATCH',
    token,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function deleteKnowledgeBase(token: string, knowledgeBaseId: string): Promise<void> {
  return apiRequest<void>(`/knowledge-bases/${knowledgeBaseId}`, {
    method: 'DELETE',
    token,
  })
}

export function listDocuments(
  token: string,
  knowledgeBaseId: string,
): Promise<KnowledgeDocument[]> {
  return apiRequest<KnowledgeDocument[]>(`/knowledge-bases/${knowledgeBaseId}/documents`, { token })
}

export function uploadDocument(
  token: string,
  knowledgeBaseId: string,
  file: File,
): Promise<DocumentUploadResult> {
  const body = new FormData()
  body.set('file', file)
  return apiRequest<DocumentUploadResult>(`/knowledge-bases/${knowledgeBaseId}/documents`, {
    method: 'POST',
    token,
    body,
  })
}

export function ingestWebPage(
  token: string,
  knowledgeBaseId: string,
  url: string,
): Promise<DocumentUploadResult> {
  return apiRequest<DocumentUploadResult>(`/knowledge-bases/${knowledgeBaseId}/web-pages`, {
    method: 'POST',
    token,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  })
}

export function getIngestionJob(token: string, jobId: string): Promise<IngestionJob> {
  return apiRequest<IngestionJob>(`/ingestion-jobs/${jobId}`, { token })
}

export function retryIngestionJob(token: string, jobId: string): Promise<IngestionJob> {
  return apiRequest<IngestionJob>(`/ingestion-jobs/${jobId}/retry`, {
    method: 'POST',
    token,
  })
}

export function searchKnowledgeBase(
  token: string,
  knowledgeBaseId: string,
  input: RetrievalSearchInput,
): Promise<RetrievalSearchResponse> {
  return apiRequest<RetrievalSearchResponse>(`/knowledge-bases/${knowledgeBaseId}/search`, {
    method: 'POST',
    token,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function getReadiness(): Promise<Readiness> {
  return apiRequest<Readiness>('/health/ready')
}

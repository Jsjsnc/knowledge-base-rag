import type {
  AccessToken,
  ChatInput,
  ChatResponse,
  ChatStreamEvent,
  ConversationMessagesResponse,
  ConversationSummary,
  DocumentUploadResult,
  EvaluationOverview,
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

export class ChatStreamError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly retryable: boolean,
  ) {
    super(message)
    this.name = 'ChatStreamError'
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
    throw await responseError(response)
  }
  if (response.status === 204) return undefined as T
  return await response.json() as T
}

async function responseError(response: Response): Promise<ApiError> {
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
  return new ApiError(message, response.status, detail)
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

export function getEvaluationOverview(token: string): Promise<EvaluationOverview> {
  return apiRequest<EvaluationOverview>('/evaluations/overview', { token })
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

export function listConversations(
  token: string,
  knowledgeBaseId: string,
): Promise<ConversationSummary[]> {
  return apiRequest<ConversationSummary[]>(
    `/knowledge-bases/${knowledgeBaseId}/conversations`,
    { token },
  )
}

export function getConversationMessages(
  token: string,
  conversationId: string,
): Promise<ConversationMessagesResponse> {
  return apiRequest<ConversationMessagesResponse>(`/conversations/${conversationId}/messages`, {
    token,
  })
}

export function deleteConversation(token: string, conversationId: string): Promise<void> {
  return apiRequest<void>(`/conversations/${conversationId}`, {
    method: 'DELETE',
    token,
  })
}

export async function streamChat(
  token: string,
  knowledgeBaseId: string,
  input: ChatInput,
  onEvent: (event: ChatStreamEvent) => void,
  signal?: AbortSignal,
): Promise<ChatResponse> {
  const response = await fetch(`${API_BASE_URL}/knowledge-bases/${knowledgeBaseId}/chat/stream`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify(input),
    signal,
  })
  if (!response.ok) throw await responseError(response)
  if (!response.body) throw new ChatStreamError('流式响应不可用', 'EMPTY_STREAM_BODY', true)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let doneResponse: ChatResponse | null = null

  const consumeBlock = (block: string): void => {
    const lines = block.split('\n')
    const eventName = lines.find((line) => line.startsWith('event:'))?.slice(6).trim()
    const dataText = lines
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n')
    if (!eventName || !dataText) return
    let data: unknown
    try {
      data = JSON.parse(dataText)
    } catch {
      throw new ChatStreamError('无法解析流式事件', 'INVALID_SSE_DATA', false)
    }
    const event = { event: eventName, data } as ChatStreamEvent
    onEvent(event)
    if (event.event === 'error') {
      throw new ChatStreamError(event.data.message, event.data.code, event.data.retryable)
    }
    if (event.event === 'done') doneResponse = event.data
  }

  while (true) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n')
    let separator = buffer.indexOf('\n\n')
    while (separator >= 0) {
      const block = buffer.slice(0, separator)
      buffer = buffer.slice(separator + 2)
      consumeBlock(block)
      separator = buffer.indexOf('\n\n')
    }
    if (done) break
  }
  if (buffer.trim()) consumeBlock(buffer.trim())
  if (!doneResponse) {
    throw new ChatStreamError('流式响应在完成事件前结束', 'INCOMPLETE_STREAM', true)
  }
  return doneResponse
}

export function getReadiness(): Promise<Readiness> {
  return apiRequest<Readiness>('/health/ready')
}

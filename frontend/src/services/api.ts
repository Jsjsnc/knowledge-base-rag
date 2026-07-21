import type { AccessToken, KnowledgeBase, Readiness, User } from '@/types/api'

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
    const message = typeof detail === 'string' ? detail : `请求失败（HTTP ${response.status}）`
    throw new ApiError(message, response.status, detail)
  }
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

export function getReadiness(): Promise<Readiness> {
  return apiRequest<Readiness>('/health/ready')
}

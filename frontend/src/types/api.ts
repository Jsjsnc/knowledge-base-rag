export interface User {
  id: string
  username: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface AccessToken {
  access_token: string
  token_type: 'bearer'
  expires_in: number
}

export interface KnowledgeBase {
  id: string
  name: string
  description: string | null
  embedding_model: string | null
  embedding_dimension: number | null
  created_at: string
  updated_at: string
}

export interface Readiness {
  status: 'ready' | 'not_ready'
  checks: {
    database: 'ok' | 'error'
    redis: 'ok' | 'error'
  }
}

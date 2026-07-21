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

export interface KnowledgeBaseInput {
  name: string
  description: string | null
}

export type DocumentStatus = 'UPLOADED' | 'PROCESSING' | 'READY' | 'FAILED'
export type DocumentVisibility = 'KNOWLEDGE_BASE' | 'RESTRICTED'
export type IngestionStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED'

export interface DocumentVersion {
  id: string
  document_id: string
  version_number: number
  original_filename: string
  content_type: string
  file_extension: string
  size_bytes: number
  sha256: string
  parser_name: string | null
  page_count: number | null
  character_count: number | null
  source_url: string | null
  source_fetched_at: string | null
  created_at: string
}

export interface IngestionJob {
  id: string
  document_version_id: string
  status: IngestionStatus
  error_code: string | null
  error_message: string | null
  celery_task_id: string | null
  stage: string
  progress_percent: number
  attempt_count: number
  retryable: boolean
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface KnowledgeDocument {
  id: string
  knowledge_base_id: string
  display_name: string
  status: DocumentStatus
  visibility: DocumentVisibility
  created_at: string
  updated_at: string
  latest_version: DocumentVersion | null
  ingestion_job: IngestionJob | null
}

export interface DocumentUploadResult {
  document: Omit<KnowledgeDocument, 'latest_version' | 'ingestion_job'>
  version: DocumentVersion
  ingestion_job: IngestionJob
}

export interface Readiness {
  status: 'ready' | 'not_ready'
  checks: {
    database: 'ok' | 'error'
    redis: 'ok' | 'error'
  }
}

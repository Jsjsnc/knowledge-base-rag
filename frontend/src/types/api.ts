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

export type RetrievalMode = 'vector' | 'keyword' | 'hybrid' | 'hybrid_rerank'

export interface RetrievalSearchInput {
  query: string
  mode: RetrievalMode
  top_k: number
}

export interface RetrievalHit {
  chunk_id: string
  document_id: string
  document_version_id: string
  document_name: string
  score: number
  content: string
  start_char: number
  end_char: number
  page_start: number | null
  page_end: number | null
  heading_path: string[] | null
  vector_score: number | null
  keyword_score: number | null
  fusion_score: number | null
  rerank_score: number | null
  vector_rank: number | null
  keyword_rank: number | null
}

export interface RetrievalSearchResponse {
  query: string
  mode: RetrievalMode
  embedding_model: string | null
  vector_candidate_count: number
  keyword_candidate_count: number
  rerank_provider: string | null
  rerank_model: string | null
  rerank_total_tokens: number
  rerank_latency_ms: number | null
  rerank_request_id: string | null
  cache_hit: boolean
  results: RetrievalHit[]
}

export interface ModelCall {
  id: string
  provider: string
  model: string
  purpose: 'QUERY_REWRITE' | 'ANSWER_GENERATION'
  status: 'SUCCEEDED' | 'FAILED'
  input_tokens: number
  output_tokens: number
  total_tokens: number
  latency_ms: number
  estimated_cost: string
  cost_currency: string
  provider_request_id: string | null
  created_at: string
}

export interface Citation {
  source_index: number
  source_label: string
  document_chunk_id: string | null
  document_id: string
  document_version_id: string
  document_name: string
  content: string
  score: number
  vector_score: number | null
  keyword_score: number | null
  fusion_score: number | null
  rerank_score: number | null
  vector_rank: number | null
  keyword_rank: number | null
  start_char: number
  end_char: number
  page_start: number | null
  page_end: number | null
  heading_path: string[] | null
}

export interface ChatInput {
  question: string
  conversation_id: string | null
  top_k: number
}

export interface ChatResponse {
  conversation_id: string
  user_message_id: string
  assistant_message_id: string
  answer: string
  raw_model_answer: string | null
  citation_alignment_applied: boolean
  retrieval_query: string
  refused: boolean
  refusal_reason: string | null
  retrieval_mode: RetrievalMode
  rerank_provider: string | null
  rerank_model: string | null
  rerank_total_tokens: number
  rerank_latency_ms: number | null
  citations: Citation[]
  query_rewrite_call: ModelCall | null
  model_call: ModelCall | null
}

export interface ChatStreamStatus {
  phase: string
  conversation_id?: string
  retrieval_query?: string
  retrieved_count?: number
}

export interface ChatStreamErrorData {
  code: string
  message: string
  retryable: boolean
}

export type ChatStreamEvent =
  | { event: 'status'; data: ChatStreamStatus }
  | { event: 'delta'; data: { text: string } }
  | { event: 'answer_reset'; data: { answer: string; reason: string | null } }
  | { event: 'citation'; data: Citation }
  | { event: 'done'; data: ChatResponse }
  | { event: 'error'; data: ChatStreamErrorData }

export interface ConversationSummary {
  id: string
  knowledge_base_id: string
  title: string | null
  message_count: number
  created_at: string
  updated_at: string
}

export interface ConversationMessage {
  id: string
  turn_index: number
  role: 'USER' | 'ASSISTANT'
  content: string
  raw_model_content: string | null
  citation_alignment_applied: boolean
  retrieval_query: string | null
  refused: boolean
  refusal_reason: string | null
  retrieval_mode: RetrievalMode | null
  rerank_model: string | null
  citations: Citation[]
  model_call: ModelCall | null
  created_at: string
}

export interface ConversationMessagesResponse {
  conversation_id: string
  knowledge_base_id: string
  title: string | null
  messages: ConversationMessage[]
}

export interface EvaluationDataset {
  name: string
  document_count: number
  question_count: number
  approved_question_count: number
  answerable_question_count: number
  unanswerable_question_count: number
  multi_evidence_question_count: number
  dataset_sha256: string
}

export interface EvaluationConfiguration {
  chunk_size: number
  chunk_overlap: number
  embedding_provider: string
  embedding_model: string
  embedding_dimension: number
  rerank_provider: string
  rerank_model: string
  retrieval_candidate_k: number
  retrieval_rrf_k: number
}

export interface RetrievalEvaluationMetrics {
  mode: RetrievalMode
  question_count: number
  successful_count: number
  success_rate: number
  hit_at_1: number
  hit_at_3: number
  recall_at_1: number
  recall_at_3: number
  mrr: number
  average_latency_ms: number
  p95_latency_ms: number
  rerank_total_tokens: number
}

export interface RetrievalEvaluationRun {
  run_id: string
  created_at: string
  official: boolean
  configuration: EvaluationConfiguration
  modes: RetrievalEvaluationMetrics[]
}

export interface ChunkEvaluationRun {
  run_id: string
  created_at: string
  official: boolean
  chunk_size: number
  chunk_overlap: number
  total_chunks: number
  selected: boolean
  metrics: RetrievalEvaluationMetrics
}

export interface AnswerQualityRun {
  run_id: string
  created_at: string
  official: boolean
  pilot: boolean
  human_reviewed: boolean
  dataset_question_count: number
  evaluated_question_count: number
  answerable_count: number
  unanswerable_count: number
  success_rate: number
  answer_correctness_rate: number
  average_faithfulness_score: number
  citation_accuracy: number
  citation_recall: number
  refusal_accuracy: number
  unanswerable_refusal_rate: number
  average_latency_ms: number
  p95_latency_ms: number
  answer_total_tokens: number
  judge_total_tokens: number
  answer_estimated_cost: string
  judge_estimated_cost: string
  cost_currency: string
  cost_estimate_available: boolean
  llm_model: string
  judge_model: string
}

export interface EvaluationDecision {
  title: string
  summary: string
  tone: 'positive' | 'warning' | 'neutral'
}

export interface EvaluationOverview {
  manifest_version: number
  dataset: EvaluationDataset
  retrieval: RetrievalEvaluationRun
  chunk_ablation: ChunkEvaluationRun[]
  answer_quality: AnswerQualityRun
  decisions: EvaluationDecision[]
}

export interface Readiness {
  status: 'ready' | 'not_ready'
  checks: {
    database: 'ok' | 'error'
    redis: 'ok' | 'error'
  }
}

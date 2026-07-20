class RAGError(Exception):
    """Base exception for answer-generation failures."""

    code = "RAG_ERROR"


class LLMProviderError(RAGError):
    """Raised when the configured LLM service cannot return a valid completion."""

    code = "LLM_PROVIDER_ERROR"


class RerankProviderError(RAGError):
    """Raised when a reranking provider cannot return valid candidate scores."""

    code = "RERANK_PROVIDER_ERROR"


class ConversationNotFoundError(RAGError):
    code = "CONVERSATION_NOT_FOUND"


class ConversationScopeError(RAGError):
    code = "CONVERSATION_SCOPE_MISMATCH"


class KnowledgeBaseIndexMismatchError(RAGError):
    code = "KNOWLEDGE_BASE_INDEX_MISMATCH"

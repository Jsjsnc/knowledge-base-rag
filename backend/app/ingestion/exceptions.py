class IngestionError(Exception):
    """Base exception carrying a stable machine-readable error code."""

    code = "INGESTION_ERROR"


class UnsupportedFileTypeError(IngestionError):
    code = "UNSUPPORTED_FILE_TYPE"


class FileTooLargeError(IngestionError):
    code = "FILE_TOO_LARGE"


class InvalidFileContentError(IngestionError):
    code = "INVALID_FILE_CONTENT"


class DocumentParseError(IngestionError):
    code = "DOCUMENT_PARSE_ERROR"


class EmptyDocumentError(DocumentParseError):
    code = "EMPTY_DOCUMENT"


class InvalidWebPageUrlError(IngestionError):
    code = "INVALID_WEB_PAGE_URL"


class WebPageFetchError(IngestionError):
    code = "WEB_PAGE_FETCH_ERROR"


class WebPageTooLargeError(FileTooLargeError):
    code = "WEB_PAGE_TOO_LARGE"


class UnsupportedWebContentTypeError(IngestionError):
    code = "UNSUPPORTED_WEB_CONTENT_TYPE"


class EmbeddingProviderError(IngestionError):
    code = "EMBEDDING_PROVIDER_ERROR"


class IndexingError(IngestionError):
    code = "INDEXING_ERROR"


class TaskQueueError(IngestionError):
    code = "TASK_QUEUE_UNAVAILABLE"

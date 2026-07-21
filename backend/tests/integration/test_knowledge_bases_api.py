import os
import shutil
import time
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api.v1 import chat as chat_api
from app.api.v1 import documents as documents_api
from app.api.v1 import retrieval as retrieval_api
from app.core.config import get_settings
from app.ingestion.web import FetchedWebPage
from app.main import app
from app.rag.embeddings import LocalHashEmbeddingProvider
from app.rag.llms import LLMChatMessage, LLMCompletion
from app.rag.rerankers import LocalOverlapRerankProvider
from app.tasks import ingestion as ingestion_tasks
from app.tasks.celery_app import celery_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="set RUN_INTEGRATION_TESTS=1 to run PostgreSQL integration tests",
    ),
]


class OfflineLLMProvider:
    @property
    def provider_name(self) -> str:
        return "test_stub"

    @property
    def model_name(self) -> str:
        return "test-model"

    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        assert any("[S1]" in message.content for message in messages)
        return LLMCompletion(
            content="Reimbursement requires an invoice [S1].",
            input_tokens=80,
            output_tokens=12,
            total_tokens=92,
            provider_request_id="integration-stub-request",
        )


class OfflineWebPageFetcher:
    async def fetch(self, url: str) -> FetchedWebPage:
        assert url == "https://policy.example/remote-work"
        return FetchedWebPage(
            requested_url=url,
            final_url="https://policy.example/remote-work",
            content=(
                "<!doctype html><html><head><title>远程办公制度</title></head>"
                "<body><main><h1>设备补贴</h1>"
                "<p>远程办公设备补贴上限为每年2000元。</p>"
                "</main></body></html>"
            ).encode(),
            content_type="text/html; charset=utf-8",
            filename="policy.example-remote-work.html",
            fetched_at=datetime(2026, 7, 21, tzinfo=UTC),
        )


class CountingEmbeddingProvider(LocalHashEmbeddingProvider):
    def __init__(self) -> None:
        super().__init__()
        self.query_count = 0

    async def embed_query(self, text: str) -> list[float]:
        self.query_count += 1
        return await super().embed_query(text)


@pytest.fixture(autouse=True)
def use_offline_model_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guarantee that integration tests never consume a real model API quota."""

    embedding_provider = LocalHashEmbeddingProvider()
    test_settings = get_settings().model_copy(
        update={
            "retrieval_mode": "hybrid",
            "ingestion_async_enabled": False,
            "retrieval_cache_enabled": False,
        }
    )
    for api_module in (chat_api, documents_api, retrieval_api):
        monkeypatch.setattr(api_module, "get_settings", lambda: test_settings)
    monkeypatch.setattr(
        documents_api,
        "create_embedding_provider",
        lambda settings: embedding_provider,
    )
    monkeypatch.setattr(
        documents_api,
        "create_web_page_fetcher",
        lambda settings: OfflineWebPageFetcher(),
    )
    monkeypatch.setattr(
        retrieval_api,
        "create_embedding_provider",
        lambda settings: embedding_provider,
    )
    monkeypatch.setattr(
        chat_api,
        "create_embedding_provider",
        lambda settings: embedding_provider,
    )
    monkeypatch.setattr(
        chat_api,
        "create_llm_provider",
        lambda settings: OfflineLLMProvider(),
    )
    monkeypatch.setattr(
        retrieval_api,
        "create_rerank_provider",
        lambda settings: LocalOverlapRerankProvider(),
    )
    monkeypatch.setattr(
        chat_api,
        "create_rerank_provider",
        lambda settings: LocalOverlapRerankProvider(),
    )


def test_knowledge_base_api_crud() -> None:
    knowledge_base_id: str | None = None
    unique_name = f"Integration Test {uuid4()}"

    with TestClient(app) as client:
        try:
            create_response = client.post(
                "/api/v1/knowledge-bases",
                json={
                    "name": unique_name,
                    "description": "Created by the integration test",
                },
            )
            assert create_response.status_code == 201
            knowledge_base_id = create_response.json()["id"]

            detail_response = client.get(
                f"/api/v1/knowledge-bases/{knowledge_base_id}",
            )
            assert detail_response.status_code == 200
            assert detail_response.json()["name"] == unique_name

            list_response = client.get("/api/v1/knowledge-bases")
            assert list_response.status_code == 200
            assert knowledge_base_id in {item["id"] for item in list_response.json()}

            update_response = client.patch(
                f"/api/v1/knowledge-bases/{knowledge_base_id}",
                json={"description": "Updated by the integration test"},
            )
            assert update_response.status_code == 200
            assert update_response.json()["description"] == ("Updated by the integration test")
        finally:
            if knowledge_base_id is not None:
                delete_response = client.delete(
                    f"/api/v1/knowledge-bases/{knowledge_base_id}",
                )
                assert delete_response.status_code == 204


def test_markdown_upload_is_parsed_and_persisted() -> None:
    knowledge_base_id: str | None = None
    storage_directory: Path | None = None

    with TestClient(app) as client:
        try:
            create_response = client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Upload Integration {uuid4()}"},
            )
            assert create_response.status_code == 201
            knowledge_base_id = create_response.json()["id"]
            storage_directory = get_settings().storage_root.resolve() / knowledge_base_id

            upload_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={
                    "file": (
                        "expense-policy.md",
                        (
                            "# Expense Policy\n\n"
                            "Invoices are required for reimbursement.\n\n"
                            "超过20000元的费用必须由总经理审批。"
                        ).encode(),
                        "text/markdown",
                    )
                },
            )
            assert upload_response.status_code == 201
            payload = upload_response.json()
            assert payload["document"]["status"] == "READY"
            assert payload["version"]["parser_name"] == "markdown-utf8"
            assert payload["version"]["character_count"] > 0
            assert payload["ingestion_job"]["status"] == "COMPLETED"
            assert payload["ingestion_job"]["stage"] == "COMPLETED"
            assert payload["ingestion_job"]["progress_percent"] == 100
            assert payload["ingestion_job"]["attempt_count"] == 1

            content_response = client.get(
                f"/api/v1/document-versions/{payload['version']['id']}/content"
            )
            assert content_response.status_code == 200
            assert "Invoices are required" in content_response.json()["text"]

            search_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/search",
                json={"query": "invoice reimbursement", "top_k": 3},
            )
            assert search_response.status_code == 200
            search_payload = search_response.json()
            assert search_payload["embedding_model"] == "local-hash-v1"
            assert search_payload["mode"] == "hybrid"
            assert search_payload["rerank_model"] is None
            assert search_payload["vector_candidate_count"] > 0
            assert search_payload["keyword_candidate_count"] > 0
            assert search_payload["results"]
            assert search_payload["results"][0]["document_id"] == (payload["document"]["id"])
            assert "Invoices are required" in search_payload["results"][0]["content"]
            assert search_payload["results"][0]["score"] > 0
            assert search_payload["results"][0]["fusion_score"] is not None
            assert search_payload["results"][0]["rerank_score"] is None

            vector_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/search",
                json={
                    "query": "invoice reimbursement",
                    "top_k": 3,
                    "mode": "vector",
                },
            )
            assert vector_response.status_code == 200
            assert vector_response.json()["mode"] == "vector"
            assert vector_response.json()["results"][0]["vector_rank"] == 1

            hybrid_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/search",
                json={
                    "query": "invoice reimbursement",
                    "top_k": 3,
                    "mode": "hybrid",
                },
            )
            assert hybrid_response.status_code == 200
            assert hybrid_response.json()["mode"] == "hybrid"
            assert hybrid_response.json()["rerank_model"] is None
            assert hybrid_response.json()["results"][0]["fusion_score"] is not None

            keyword_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/search",
                json={
                    "query": "超过20000元由谁审批",
                    "top_k": 3,
                    "mode": "keyword",
                },
            )
            assert keyword_response.status_code == 200
            keyword_payload = keyword_response.json()
            assert keyword_payload["mode"] == "keyword"
            assert keyword_payload["embedding_model"] is None
            assert keyword_payload["keyword_candidate_count"] > 0
            assert "总经理审批" in keyword_payload["results"][0]["content"]

            chat_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/chat",
                json={"question": "What is required for reimbursement?"},
            )
            assert chat_response.status_code == 200
            chat_payload = chat_response.json()
            assert chat_payload["refused"] is False
            assert chat_payload["retrieval_mode"] == "hybrid"
            assert chat_payload["citations"][0]["source_label"] == "S1"
            assert chat_payload["citations"][0]["fusion_score"] is not None
            assert chat_payload["citations"][0]["rerank_score"] is None
            assert chat_payload["model_call"]["total_tokens"] == 92

            conversation_response = client.get(
                f"/api/v1/conversations/{chat_payload['conversation_id']}/messages"
            )
            assert conversation_response.status_code == 200
            assert len(conversation_response.json()["messages"]) == 2

            job_response = client.get(f"/api/v1/ingestion-jobs/{payload['ingestion_job']['id']}")
            assert job_response.status_code == 200
            assert job_response.json()["status"] == "COMPLETED"

            documents_response = client.get(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents"
            )
            assert documents_response.status_code == 200
            assert documents_response.json()[0]["id"] == payload["document"]["id"]
        finally:
            if knowledge_base_id is not None:
                delete_response = client.delete(f"/api/v1/knowledge-bases/{knowledge_base_id}")
                assert delete_response.status_code == 204
            if storage_directory is not None and storage_directory.is_dir():
                shutil.rmtree(storage_directory)


def test_xlsx_upload_and_webpage_ingestion_are_auditable() -> None:
    knowledge_base_id: str | None = None
    storage_directory: Path | None = None
    workbook_bytes = BytesIO()
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "差旅标准"
    worksheet.append(["项目", "限额"])
    worksheet.append(["住宿", 500])
    workbook.save(workbook_bytes)
    workbook.close()

    with TestClient(app) as client:
        try:
            create_response = client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Multi-format Integration {uuid4()}"},
            )
            assert create_response.status_code == 201
            knowledge_base_id = create_response.json()["id"]
            storage_directory = get_settings().storage_root.resolve() / knowledge_base_id

            xlsx_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={
                    "file": (
                        "travel-limits.xlsx",
                        workbook_bytes.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
            assert xlsx_response.status_code == 201
            xlsx_payload = xlsx_response.json()
            assert xlsx_payload["document"]["status"] == "READY"
            assert xlsx_payload["version"]["parser_name"] == "openpyxl-read-only"
            assert xlsx_payload["version"]["source_url"] is None

            xlsx_content = client.get(
                f"/api/v1/document-versions/{xlsx_payload['version']['id']}/content"
            )
            assert xlsx_content.status_code == 200
            assert "A2=住宿" in xlsx_content.json()["text"]
            assert "B2=500" in xlsx_content.json()["text"]

            web_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/web-pages",
                json={"url": "https://policy.example/remote-work"},
            )
            assert web_response.status_code == 201
            web_payload = web_response.json()
            assert web_payload["document"]["status"] == "READY"
            assert web_payload["version"]["parser_name"] == "beautifulsoup-html"
            assert web_payload["version"]["source_url"] == ("https://policy.example/remote-work")
            assert web_payload["version"]["source_fetched_at"] is not None

            web_content = client.get(
                f"/api/v1/document-versions/{web_payload['version']['id']}/content"
            )
            assert web_content.status_code == 200
            assert "远程办公设备补贴上限为每年2000元" in web_content.json()["text"]
        finally:
            if knowledge_base_id is not None:
                delete_response = client.delete(f"/api/v1/knowledge-bases/{knowledge_base_id}")
                assert delete_response.status_code == 204
            if storage_directory is not None and storage_directory.is_dir():
                shutil.rmtree(storage_directory)


def test_async_upload_returns_queued_job_without_processing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge_base_id: str | None = None
    storage_directory: Path | None = None
    async_settings = get_settings().model_copy(
        update={
            "ingestion_async_enabled": True,
            "retrieval_cache_enabled": False,
        }
    )
    monkeypatch.setattr(documents_api, "get_settings", lambda: async_settings)
    monkeypatch.setattr(
        documents_api,
        "enqueue_ingestion_job",
        lambda job_id: f"mock-task-{job_id}",
    )

    with TestClient(app) as client:
        try:
            create_response = client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Async API {uuid4()}", "description": "test"},
            )
            assert create_response.status_code == 201
            knowledge_base_id = create_response.json()["id"]
            storage_directory = get_settings().storage_root.resolve() / knowledge_base_id

            upload_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={"file": ("policy.md", b"# Policy\n\nKeep receipts.", "text/markdown")},
            )
            assert upload_response.status_code == 201
            payload = upload_response.json()
            assert payload["document"]["status"] == "UPLOADED"
            assert payload["version"]["parser_name"] is None
            assert payload["ingestion_job"]["status"] == "PENDING"
            assert payload["ingestion_job"]["stage"] == "QUEUED"
            assert payload["ingestion_job"]["progress_percent"] == 0
            assert payload["ingestion_job"]["celery_task_id"].startswith("mock-task-")
        finally:
            if knowledge_base_id is not None:
                client.delete(f"/api/v1/knowledge-bases/{knowledge_base_id}")
            if storage_directory is not None and storage_directory.is_dir():
                shutil.rmtree(storage_directory)


def test_queue_failure_preserves_job_for_manual_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge_base_id: str | None = None
    storage_directory: Path | None = None
    async_settings = get_settings().model_copy(
        update={
            "ingestion_async_enabled": True,
            "retrieval_cache_enabled": False,
        }
    )
    monkeypatch.setattr(documents_api, "get_settings", lambda: async_settings)

    def fail_enqueue(job_id: object) -> str:
        raise RuntimeError(f"queue unavailable for {job_id}")

    monkeypatch.setattr(documents_api, "enqueue_ingestion_job", fail_enqueue)

    with TestClient(app) as client:
        try:
            create_response = client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Queue recovery {uuid4()}", "description": "test"},
            )
            assert create_response.status_code == 201
            knowledge_base_id = create_response.json()["id"]
            storage_directory = get_settings().storage_root.resolve() / knowledge_base_id

            upload_response = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={"file": ("policy.md", b"# Policy\n\nKeep receipts.", "text/markdown")},
            )
            assert upload_response.status_code == 503
            job_id = upload_response.json()["detail"]["job_id"]

            failed_response = client.get(f"/api/v1/ingestion-jobs/{job_id}")
            assert failed_response.status_code == 200
            assert failed_response.json()["status"] == "FAILED"
            assert failed_response.json()["error_code"] == "TASK_QUEUE_UNAVAILABLE"
            assert failed_response.json()["retryable"] is True

            monkeypatch.setattr(
                documents_api,
                "enqueue_ingestion_job",
                lambda queued_job_id: f"retry-task-{queued_job_id}",
            )
            retry_response = client.post(f"/api/v1/ingestion-jobs/{job_id}/retry")
            assert retry_response.status_code == 200
            assert retry_response.json()["status"] == "PENDING"
            assert retry_response.json()["stage"] == "QUEUED"
            assert retry_response.json()["celery_task_id"].startswith("retry-task-")
        finally:
            if knowledge_base_id is not None:
                client.delete(f"/api/v1/knowledge-bases/{knowledge_base_id}")
            if storage_directory is not None and storage_directory.is_dir():
                shutil.rmtree(storage_directory)


def test_search_cache_hit_and_index_version_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge_base_id: str | None = None
    storage_directory: Path | None = None
    provider = CountingEmbeddingProvider()
    cache_settings = get_settings().model_copy(
        update={
            "retrieval_mode": "hybrid",
            "ingestion_async_enabled": False,
            "retrieval_cache_enabled": True,
        }
    )
    monkeypatch.setattr(documents_api, "get_settings", lambda: cache_settings)
    monkeypatch.setattr(retrieval_api, "get_settings", lambda: cache_settings)
    monkeypatch.setattr(documents_api, "create_embedding_provider", lambda settings: provider)
    monkeypatch.setattr(retrieval_api, "create_embedding_provider", lambda settings: provider)

    with TestClient(app) as client:
        try:
            create_response = client.post(
                "/api/v1/knowledge-bases",
                json={"name": f"Cache API {uuid4()}", "description": "test"},
            )
            assert create_response.status_code == 201
            knowledge_base_id = create_response.json()["id"]
            storage_directory = get_settings().storage_root.resolve() / knowledge_base_id

            first_upload = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={"file": ("policy.md", b"# Policy\n\nKeep every receipt.", "text/markdown")},
            )
            assert first_upload.status_code == 201

            search_url = f"/api/v1/knowledge-bases/{knowledge_base_id}/search"
            first_search = client.post(search_url, json={"query": "receipt", "mode": "hybrid"})
            second_search = client.post(search_url, json={"query": "receipt", "mode": "hybrid"})
            assert first_search.status_code == 200
            assert second_search.status_code == 200
            assert first_search.json()["cache_hit"] is False
            assert second_search.json()["cache_hit"] is True
            assert provider.query_count == 1

            second_upload = client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={
                    "file": (
                        "travel-policy.md",
                        b"# Travel Policy\n\nTravel receipts are required.",
                        "text/markdown",
                    )
                },
            )
            assert second_upload.status_code == 201
            after_index = client.post(search_url, json={"query": "receipt", "mode": "hybrid"})
            assert after_index.status_code == 200
            assert after_index.json()["cache_hit"] is False
            assert provider.query_count == 2
        finally:
            if knowledge_base_id is not None:
                client.delete(f"/api/v1/knowledge-bases/{knowledge_base_id}")
            if storage_directory is not None and storage_directory.is_dir():
                shutil.rmtree(storage_directory)


def test_real_celery_worker_completes_queued_ingestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from celery.contrib.testing.worker import start_worker  # type: ignore[import-untyped]

    knowledge_base_id: str | None = None
    storage_directory: Path | None = None
    worker_settings = get_settings().model_copy(
        update={
            "ingestion_async_enabled": True,
            "retrieval_cache_enabled": True,
            "embedding_provider": "local_hash",
            "embedding_model": "local-hash-v1",
        }
    )
    monkeypatch.setattr(documents_api, "get_settings", lambda: worker_settings)
    monkeypatch.setattr(ingestion_tasks, "get_settings", lambda: worker_settings)

    with start_worker(
        celery_app,
        pool="solo",
        loglevel="WARNING",
        perform_ping_check=False,
    ):
        with TestClient(app) as client:
            try:
                create_response = client.post(
                    "/api/v1/knowledge-bases",
                    json={"name": f"Real Celery {uuid4()}", "description": "test"},
                )
                assert create_response.status_code == 201
                knowledge_base_id = create_response.json()["id"]
                storage_directory = get_settings().storage_root.resolve() / knowledge_base_id

                upload_response = client.post(
                    f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                    files={
                        "file": (
                            "celery-policy.md",
                            b"# Async Policy\n\nOriginal receipts are required.",
                            "text/markdown",
                        )
                    },
                )
                assert upload_response.status_code == 201
                job_id = upload_response.json()["ingestion_job"]["id"]

                deadline = time.monotonic() + 15
                job_payload: dict[str, object] = {}
                while time.monotonic() < deadline:
                    job_response = client.get(f"/api/v1/ingestion-jobs/{job_id}")
                    assert job_response.status_code == 200
                    job_payload = job_response.json()
                    if job_payload["status"] in {"COMPLETED", "FAILED"}:
                        break
                    time.sleep(0.1)

                assert job_payload["status"] == "COMPLETED"
                assert job_payload["stage"] == "COMPLETED"
                assert job_payload["progress_percent"] == 100
                assert job_payload["attempt_count"] == 1
                assert job_payload["celery_task_id"] is not None
            finally:
                if knowledge_base_id is not None:
                    client.delete(f"/api/v1/knowledge-bases/{knowledge_base_id}")
                if storage_directory is not None and storage_directory.is_dir():
                    shutil.rmtree(storage_directory)

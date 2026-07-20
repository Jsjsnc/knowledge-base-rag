import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import chat as chat_api
from app.api.v1 import documents as documents_api
from app.api.v1 import retrieval as retrieval_api
from app.core.config import get_settings
from app.main import app
from app.rag.embeddings import LocalHashEmbeddingProvider
from app.rag.llms import LLMChatMessage, LLMCompletion
from app.rag.rerankers import LocalOverlapRerankProvider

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


@pytest.fixture(autouse=True)
def use_offline_model_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Guarantee that integration tests never consume a real model API quota."""

    embedding_provider = LocalHashEmbeddingProvider()
    test_settings = get_settings().model_copy(update={"retrieval_mode": "hybrid"})
    for api_module in (chat_api, documents_api, retrieval_api):
        monkeypatch.setattr(api_module, "get_settings", lambda: test_settings)
    monkeypatch.setattr(
        documents_api,
        "create_embedding_provider",
        lambda settings: embedding_provider,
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
            assert knowledge_base_id in {
                item["id"] for item in list_response.json()
            }

            update_response = client.patch(
                f"/api/v1/knowledge-bases/{knowledge_base_id}",
                json={"description": "Updated by the integration test"},
            )
            assert update_response.status_code == 200
            assert update_response.json()["description"] == (
                "Updated by the integration test"
            )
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
            storage_directory = (
                get_settings().storage_root.resolve() / knowledge_base_id
            )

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
            assert search_payload["results"][0]["document_id"] == (
                payload["document"]["id"]
            )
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

            job_response = client.get(
                f"/api/v1/ingestion-jobs/{payload['ingestion_job']['id']}"
            )
            assert job_response.status_code == 200
            assert job_response.json()["status"] == "COMPLETED"

            documents_response = client.get(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents"
            )
            assert documents_response.status_code == 200
            assert documents_response.json()[0]["id"] == payload["document"]["id"]
        finally:
            if knowledge_base_id is not None:
                delete_response = client.delete(
                    f"/api/v1/knowledge-bases/{knowledge_base_id}"
                )
                assert delete_response.status_code == 204
            if storage_directory is not None and storage_directory.is_dir():
                shutil.rmtree(storage_directory)

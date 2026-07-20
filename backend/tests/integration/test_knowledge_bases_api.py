import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="set RUN_INTEGRATION_TESTS=1 to run PostgreSQL integration tests",
    ),
]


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
                        b"# Expense Policy\n\nInvoices are required for reimbursement.",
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
            assert search_payload["results"]
            assert search_payload["results"][0]["document_id"] == (
                payload["document"]["id"]
            )
            assert "Invoices are required" in search_payload["results"][0]["content"]
            assert search_payload["results"][0]["score"] > 0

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

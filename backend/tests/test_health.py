from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import app.api.v1.health as health_module
from app.main import app


def test_health_check() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Knowledge Base RAG",
        "version": "0.1.0",
        "environment": "development",
    }




def test_readiness_check_returns_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        health_module,
        "check_database",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        health_module,
        "check_redis",
        AsyncMock(return_value=True),
    )

    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {
            "database": "ok",
            "redis": "ok",
        },
    }


def test_readiness_check_returns_503_when_dependency_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        health_module,
        "check_database",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        health_module,
        "check_redis",
        AsyncMock(return_value=False),
    )

    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {
            "database": "ok",
            "redis": "error",
        },
    }
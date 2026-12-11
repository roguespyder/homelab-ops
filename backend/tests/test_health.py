from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/api/v1/health")
    settings = get_settings()

    assert response.status_code == 200

    payload = response.json()

    assert payload["status"] == "healthy"
    assert payload["service"] == settings.service_name
    assert payload["version"] == settings.app_version

    timestamp = datetime.fromisoformat(payload["timestamp"])

    assert timestamp.utcoffset() == timedelta(0)


def test_root():
    response = client.get("/")
    settings = get_settings()

    assert response.status_code == 200
    assert response.json() == {
        "application": settings.app_name,
        "version": settings.app_version,
    }


def test_openapi_health_route():
    response = client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/api/v1/health" in paths
    assert "get" in paths["/api/v1/health"]


def test_unknown_route():
    response = client.get("/api/v1/nonexistent")

    assert response.status_code == 404


def test_health_rejects_unsupported_method():
    response = client.post("/api/v1/health")

    assert response.status_code == 405


def test_configured_cors_origin():
    origin = get_settings().cors_origins[0]

    response = client.get(
        "/api/v1/health",
        headers={"Origin": origin},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin


def test_unconfigured_cors_origin():
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "https://untrusted.example.invalid"},
    )

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers

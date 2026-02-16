from fastapi.testclient import TestClient

from api.main import app


def test_healthz_open() -> None:
    client = TestClient(app)
    response = client.get("/healthz")
    assert response.status_code == 200


def test_protected_route_requires_api_key() -> None:
    client = TestClient(app)
    response = client.get("/v1/jobs/not-found")
    assert response.status_code == 401


def test_protected_route_rejects_invalid_key() -> None:
    client = TestClient(app)
    response = client.get("/v1/jobs/not-found", headers={"X-API-Key": "wrong"})
    assert response.status_code == 403

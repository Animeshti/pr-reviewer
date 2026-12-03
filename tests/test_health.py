from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_reports_dependencies():
    r = client.get("/ready")
    assert r.status_code == 200
    body = r.json()
    assert "postgres" in body and "redis" in body

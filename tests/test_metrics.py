from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

FAKE = {"total": 5, "completed": 3, "failed": 1, "prompt_tokens": 1000,
        "completion_tokens": 2000, "avg_latency_ms": 21000.0}


def test_stats_json(monkeypatch):
    monkeypatch.setattr("app.main.stats", lambda: FAKE)
    r = client.get("/stats")
    assert r.status_code == 200 and r.json()["completed"] == 3


def test_metrics_text(monkeypatch):
    monkeypatch.setattr("app.main.stats", lambda: FAKE)
    r = client.get("/metrics")
    assert r.status_code == 200
    assert 'pr_reviewer_reviews_total{status="completed"} 3' in r.text
    assert 'pr_reviewer_reviews_total{status="started"} 1' in r.text
    assert "pr_reviewer_review_latency_ms_avg 21000" in r.text


def test_metrics_503_when_db_down(monkeypatch):
    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr("app.main.stats", boom)
    assert client.get("/metrics").status_code == 503
    assert client.get("/stats").status_code == 503
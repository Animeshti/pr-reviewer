import hashlib
import hmac
import json 

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app

SECRET = "test-secret"
client = TestClient(app)


SCHEDULED: list[dict] = [] 


@pytest.fixture(autouse=True)
def _no_db(monkeypatch):
    monkeypatch.setattr("app.webhooks.db.claim_delivery", lambda *a, **k: True)


@pytest.fixture(autouse=True)
def set_secret(monkeypatch):
    monkeypatch.setattr(get_settings(), "github_webhook_secret", SECRET)
    # never hit the real GitHub API from tests
    SCHEDULED.clear()
    monkeypatch.setattr("app.webhooks.process_pr_event", SCHEDULED.append)


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def post(payload: dict, event: str, signature: str | None = None, raw: bytes | None = None):
    body = raw if raw is not None else json.dumps(payload).encode()
    headers = {
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": "abc-123",
        "X-Hub-Signature-256": signature if signature is not None else sign(body),
        "Content-Type": "application/json",
    }
    return client.post("/webhooks/github", content=body, headers=headers)


def pr_payload(action="opened", draft=False):
    return {
        "action": action,
        "installation": {"id": 99},
        "repository": {"full_name": "octo/demo"},
        "pull_request": {"number": 7, "draft": draft, "head": {"sha": "deadbeef"}},
    }


def test_ping_returns_pong():
    r = post({"zen": "hi"}, "ping")
    assert r.status_code == 202
    assert r.json()["status"] == "pong"


def test_invalid_signature_rejected():
    r = post(pr_payload(), "pull_request", signature="sha256=" + "0" * 64)
    assert r.status_code == 401


def test_missing_signature_rejected():
    body = json.dumps(pr_payload()).encode()
    r = client.post(
        "/webhooks/github",
        content=body,
        headers={"X-GitHub-Event": "pull_request", "Content-Type": "application/json"},
    )
    assert r.status_code == 401


def test_wrong_secret_rejected():
    body = json.dumps(pr_payload()).encode()
    r = post(pr_payload(), "pull_request", signature=sign(body, "other-secret"))
    assert r.status_code == 401


def test_opened_pr_accepted():
    r = post(pr_payload("opened"), "pull_request")
    assert r.status_code == 202
    data = r.json()
    assert data["status"] == "accepted"
    assert data["repo"] == "octo/demo"
    assert data["pr_number"] == 7
    assert data["head_sha"] == "deadbeef"
    assert data["installation_id"] == 99


def test_accepted_pr_schedules_processing():
    post(pr_payload("opened"), "pull_request")
    assert len(SCHEDULED) == 1
    assert SCHEDULED[0]["repo"] == "octo/demo"
    assert SCHEDULED[0]["pr_number"] == 7


def test_ignored_events_schedule_nothing():
    post(pr_payload("closed"), "pull_request")
    post(pr_payload("opened", draft=True), "pull_request")
    post({"zen": "hi"}, "ping")
    assert SCHEDULED == []


def test_closed_pr_ignored():
    r = post(pr_payload("closed"), "pull_request")
    assert r.json()["status"] == "ignored"


def test_draft_pr_ignored():
    r = post(pr_payload("opened", draft=True), "pull_request")
    assert r.json()["status"] == "ignored"


def test_other_event_ignored():
    r = post({"ref": "refs/heads/main"}, "push")
    assert r.json()["status"] == "ignored"


def test_invalid_json_rejected():
    raw = b"not json"
    r = post({}, "pull_request", raw=raw, signature=sign(raw))
    assert r.status_code == 400


def test_secret_not_configured(monkeypatch):
    monkeypatch.setattr(get_settings(), "github_webhook_secret", "")
    r = post(pr_payload(), "pull_request")
    assert r.status_code == 503

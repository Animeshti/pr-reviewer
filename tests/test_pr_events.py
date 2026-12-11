import httpx
import pytest
from app import pr_events
from app.reviewer import Finding, ReviewOutcome, ReviewResult

JOB = {"installation_id": 9, "repo": "octo/demo", "pr_number": 4, "head_sha": "abc1234"} 

@pytest.fixture(autouse=True)
def _fake_db(monkeypatch):
    monkeypatch.setattr("app.pr_events.db.start_review", lambda *a, **k: 1)
    for name in ("finish_review", "fail_review", "release_delivery"):
        monkeypatch.setattr(f"app.pr_events.db.{name}", lambda *a, **k: None)


def outcome():
    f = Finding(path="a.py", line=2, severity="high", category="bug", comment="boom")
    return ReviewOutcome(result=ReviewResult(summary="meh", findings=[f]), inline=[f], files=1)


def patch_common(monkeypatch):
    monkeypatch.setattr(pr_events, "get_installation_token", lambda iid: f"tok-{iid}")
    monkeypatch.setattr(pr_events, "fetch_pr_diff", lambda tok, repo, n: "diff")
    monkeypatch.setattr(pr_events, "review_diff", lambda diff: outcome())


def test_posts_inline_review(monkeypatch):
    patch_common(monkeypatch)
    sent = {}
    monkeypatch.setattr(
        pr_events, "post_review",
        lambda tok, repo, n, sha, body, comments: sent.update(
            tok=tok, repo=repo, n=n, sha=sha, body=body, comments=comments
        ),
    )
    pr_events.process_pr_event(JOB)

    assert sent["tok"] == "tok-9" and sent["repo"] == "octo/demo" and sent["n"] == 4
    assert sent["sha"] == "abc1234"
    assert "AI Code Review" in sent["body"]
    (c,) = sent["comments"]
    assert c["path"] == "a.py" and c["line"] == 2 and c["side"] == "RIGHT"
    assert "boom" in c["body"]


def test_falls_back_to_single_comment_when_github_rejects_review(monkeypatch):
    patch_common(monkeypatch)

    def reject(*args):
        raise httpx.HTTPStatusError(
            "422", request=httpx.Request("POST", "http://x"), response=httpx.Response(422)
        )

    posted = {}
    monkeypatch.setattr(pr_events, "post_review", reject)
    monkeypatch.setattr(
        pr_events, "post_pr_comment", lambda tok, repo, n, body: posted.update(body=body)
    )
    pr_events.process_pr_event(JOB)
    assert "a.py:2" in posted["body"]


def test_errors_never_escape(monkeypatch):
    def boom(_):
        raise RuntimeError("github is down")

    monkeypatch.setattr(pr_events, "get_installation_token", boom)
    pr_events.process_pr_event(JOB)  # must not raise

import base64
import json

import rsa

from app import pr_events
from app.github import create_app_jwt
from app.pr_events import process_pr_event, summarize_diff

DIFF = """diff --git a/demo.py b/demo.py
index 111..222 100644
--- a/demo.py
+++ b/demo.py
@@ -1,3 +1,4 @@
 import os
-x = 1
+x = 2
+y = 3
diff --git a/other.py b/other.py
--- a/other.py
+++ b/other.py
@@ -1 +1 @@
-a
+b
"""


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def test_app_jwt_is_valid_rs256():
    pub, priv = rsa.newkeys(1024)  # small key keeps the test fast
    pem = priv.save_pkcs1().decode()

    token = create_app_jwt("12345", pem, now=1_700_000_000)
    header_b64, payload_b64, sig_b64 = token.split(".")

    header = json.loads(_b64url_decode(header_b64))
    payload = json.loads(_b64url_decode(payload_b64))
    assert header == {"alg": "RS256", "typ": "JWT"}
    assert payload["iss"] == "12345"
    assert payload["iat"] == 1_700_000_000 - 60
    assert payload["exp"] - payload["iat"] <= 10 * 60  # GitHub's maximum

    # signature verifies with the public key
    signing_input = f"{header_b64}.{payload_b64}".encode()
    assert rsa.verify(signing_input, _b64url_decode(sig_b64), pub) == "SHA-256"


def test_summarize_diff_counts():
    assert summarize_diff(DIFF) == {"files": 2, "additions": 3, "deletions": 2}


def test_process_pr_event_posts_comment(monkeypatch):
    calls = {}
    monkeypatch.setattr(pr_events, "get_installation_token", lambda iid: f"tok-{iid}")
    monkeypatch.setattr(pr_events, "fetch_pr_diff", lambda tok, repo, n: DIFF)
    monkeypatch.setattr(
        pr_events,
        "post_pr_comment",
        lambda tok, repo, n, body: calls.update(tok=tok, repo=repo, n=n, body=body),
    )

    process_pr_event(
        {"installation_id": 9, "repo": "octo/demo", "pr_number": 4, "head_sha": "abcdef123456"}
    )

    assert calls["tok"] == "tok-9"
    assert calls["repo"] == "octo/demo" and calls["n"] == 4
    assert "2 file(s) changed" in calls["body"]
    assert "abcdef1" in calls["body"]


def test_process_pr_event_swallows_errors(monkeypatch):
    def boom(_):
        raise RuntimeError("github is down")

    monkeypatch.setattr(pr_events, "get_installation_token", boom)
    # must not raise: a failed background job should never crash the app
    process_pr_event({"installation_id": 1, "repo": "o/r", "pr_number": 1})

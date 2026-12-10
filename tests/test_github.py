import base64
import json

import rsa

from app import github


def _b64url_decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def test_app_jwt_is_valid_rs256():
    pub, priv = rsa.newkeys(1024)  # small key keeps the test fast
    pem = priv.save_pkcs1().decode()

    token = github.create_app_jwt("12345", pem, now=1_700_000_000)
    header_b64, payload_b64, sig_b64 = token.split(".")

    header = json.loads(_b64url_decode(header_b64))
    payload = json.loads(_b64url_decode(payload_b64))
    assert header == {"alg": "RS256", "typ": "JWT"}
    assert payload["iss"] == "12345"
    assert payload["iat"] == 1_700_000_000 - 60
    assert payload["exp"] - payload["iat"] <= 10 * 60  # GitHub's maximum

    signing_input = f"{header_b64}.{payload_b64}".encode()
    assert rsa.verify(signing_input, _b64url_decode(sig_b64), pub) == "SHA-256"


class FakeResponse:
    def __init__(self, data=None):
        self._data = data or {}

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def test_post_review_payload(monkeypatch):
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json)
        return FakeResponse({"id": 1})

    monkeypatch.setattr(github.httpx, "post", fake_post)
    comments = [{"path": "a.py", "line": 3, "side": "RIGHT", "body": "hi"}]
    github.post_review("tok", "octo/demo", 7, "abc123", "summary", comments)

    assert sent["url"].endswith("/repos/octo/demo/pulls/7/reviews")
    assert sent["headers"]["Authorization"] == "Bearer tok"
    assert sent["json"]["event"] == "COMMENT"
    assert sent["json"]["commit_id"] == "abc123"
    assert sent["json"]["comments"] == comments


def test_post_review_omits_missing_commit_id(monkeypatch):
    sent = {}
    monkeypatch.setattr(
        github.httpx, "post", lambda url, headers, json, timeout: sent.update(json=json) or FakeResponse()
    )
    github.post_review("tok", "o/r", 1, None, "s", [])
    assert "commit_id" not in sent["json"]

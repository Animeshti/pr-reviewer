"""GitHub helpers: webhook signature check, App authentication, REST calls.

The JWT is signed with the pure-Python `rsa` package instead of PyJWT +
cryptography, so it installs even on machines that block compiled extensions.
"""
import base64
import hashlib
import hmac
import json
import time
from pathlib import Path

import httpx
import rsa

from app.config import get_settings

GITHUB_API = "https://api.github.com"
API_VERSION = "2022-11-28"


def verify_signature(secret: str, body: bytes, signature_header: str | None) -> bool:
    """Check GitHub's X-Hub-Signature-256 header against the raw request body.

    Uses a constant-time comparison so timing can't leak the signature.
    """
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def load_private_key() -> str:
    """PEM text from GITHUB_PRIVATE_KEY, else from the file at GITHUB_PRIVATE_KEY_PATH."""
    s = get_settings()
    if s.github_private_key:
        return s.github_private_key.replace("\\n", "\n")
    return Path(s.github_private_key_path).read_text()


def create_app_jwt(app_id: str, private_key_pem: str, now: int | None = None) -> str:
    """Short-lived JWT (RS256) that proves we are the GitHub App."""
    now = int(time.time()) if now is None else now
    header = {"alg": "RS256", "typ": "JWT"}
    # iat backdated 60s for clock drift; GitHub allows at most 10 minutes of lifetime
    payload = {"iat": now - 60, "exp": now + 9 * 60, "iss": str(app_id)}
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode())
    )
    key = rsa.PrivateKey.load_pkcs1(private_key_pem.encode())
    signature = rsa.sign(signing_input.encode(), key, "SHA-256")
    return f"{signing_input}.{_b64url(signature)}"


def _headers(token: str, accept: str = "application/vnd.github+json") -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": accept,
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": "pr-reviewer",
    }


def get_installation_token(installation_id: int) -> str:
    """Exchange the App JWT for a token scoped to one installation (valid ~1 hour)."""
    app_jwt = create_app_jwt(get_settings().github_app_id, load_private_key())
    r = httpx.post(
        f"{GITHUB_API}/app/installations/{installation_id}/access_tokens",
        headers=_headers(app_jwt),
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["token"]


def fetch_pr_diff(token: str, repo: str, pr_number: int) -> str:
    r = httpx.get(
        f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}",
        headers=_headers(token, "application/vnd.github.diff"),
        timeout=30,
    )
    r.raise_for_status()
    return r.text


def post_pr_comment(token: str, repo: str, pr_number: int, body: str) -> dict:
    r = httpx.post(
        f"{GITHUB_API}/repos/{repo}/issues/{pr_number}/comments",
        headers=_headers(token),
        json={"body": body},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def post_review(
    token: str,
    repo: str,
    pr_number: int,
    commit_id: str | None,
    body: str,
    comments: list[dict],
) -> dict:
    """Post one review with inline comments (event=COMMENT, so it never blocks merging)."""
    payload: dict = {"body": body, "event": "COMMENT", "comments": comments}
    if commit_id:
        payload["commit_id"] = commit_id
    r = httpx.post(
        f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}/reviews",
        headers=_headers(token),
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()

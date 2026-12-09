import json
import logging

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from app.config import get_settings
from app.github import verify_signature
from app.pr_events import process_pr_event

logger = logging.getLogger("pr-reviewer.webhooks")
router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# PR actions that should trigger a review
REVIEWABLE_ACTIONS = {"opened", "synchronize", "reopened", "ready_for_review"}


@router.post("/github", status_code=202)
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
) -> dict:
    settings = get_settings()
    if not settings.github_webhook_secret:
        raise HTTPException(status_code=503, detail="Webhook secret not configured")

    # Signature must be checked against the RAW body, before any JSON parsing.
    body = await request.body()
    if not verify_signature(settings.github_webhook_secret, body, x_hub_signature_256):
        logger.warning("Rejected webhook with invalid signature (delivery=%s)", x_github_delivery)
        raise HTTPException(status_code=401, detail="Invalid signature")

    if x_github_event == "ping":
        return {"status": "pong"}

    if x_github_event != "pull_request":
        return {"status": "ignored", "reason": f"event '{x_github_event}' not handled"}

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    action = payload.get("action")
    pr = payload.get("pull_request") or {}

    if action not in REVIEWABLE_ACTIONS:
        return {"status": "ignored", "reason": f"action '{action}' not reviewable"}
    if pr.get("draft"):
        return {"status": "ignored", "reason": "draft pull request"}

    job = {
        "delivery_id": x_github_delivery,
        "installation_id": (payload.get("installation") or {}).get("id"),
        "repo": (payload.get("repository") or {}).get("full_name"),
        "pr_number": pr.get("number"),
        "head_sha": (pr.get("head") or {}).get("sha"),
        "action": action,
    }
    logger.info("Accepted PR event: %s", job)
    # Answer GitHub immediately; the work runs after the response is sent.
    # (Replaced by a real queue + worker later.)
    background_tasks.add_task(process_pr_event, job)
    return {"status": "accepted", **job}

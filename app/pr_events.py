import logging
import time

import httpx

from app import db
from app.config import get_settings
from app.github import fetch_pr_diff, get_installation_token, post_pr_comment, post_review
from app.reviewer import format_comment, format_fallback, format_summary, review_diff

logger = logging.getLogger("pr-reviewer.pr_events")

FAILURE_COMMENT = (
    "## AI Code Review\n\n"
    "Sorry, I couldn't complete the review of this pull request because of a "
    "temporary error. Pushing a new commit will trigger another attempt."
)


def _safe(fn, *args, **kwargs):
    """DB bookkeeping must never stop a review from being posted."""
    try:
        return fn(*args, **kwargs)
    except Exception:
        logger.exception("DB bookkeeping failed (%s)", getattr(fn, "__name__", fn))
        return None


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def process_pr_event(job: dict) -> None:
    """Runs after the webhook has already answered 202.

    auth -> fetch diff -> LLM review -> post inline review comments,
    recording the outcome in the reviews table.
    """
    settings = get_settings()
    delivery_id = job.get("delivery_id")
    started = time.monotonic()
    token = None
    review_id = _safe(
        db.start_review,
        delivery_id, job.get("repo"), job.get("pr_number"), job.get("head_sha"),
        settings.review_prompt_version, settings.llm_model,
    )

    try:
        repo, pr_number = job["repo"], job["pr_number"]
        token = get_installation_token(job["installation_id"])
        diff = fetch_pr_diff(token, repo, pr_number)

        outcome = review_diff(diff)
        comments = [
            {"path": f.path, "line": f.line, "side": "RIGHT", "body": format_comment(f)}
            for f in outcome.inline
        ]
        posted = len(comments)
        try:
            post_review(token, repo, pr_number, job.get("head_sha"), format_summary(outcome), comments)
        except httpx.HTTPStatusError:
            logger.exception("GitHub rejected the inline review; posting a single comment instead")
            post_pr_comment(token, repo, pr_number, format_fallback(outcome))
            posted = 0

        if review_id is not None:
            _safe(
                db.finish_review, review_id,
                findings_count=len(outcome.inline) + len(outcome.unplaced),
                posted_count=posted,
                prompt_tokens=outcome.tokens_in,
                completion_tokens=outcome.tokens_out,
                latency_ms=_ms(started),
            )
        logger.info(
            "Reviewed %s#%s: %d inline, %d unplaced, skipped_unchanged=%d, truncated=%s, %dms",
            repo, pr_number, len(outcome.inline), len(outcome.unplaced),
            outcome.skipped_unchanged, outcome.truncated, _ms(started),
        )
    except Exception as exc:
        logger.exception("Failed to process PR event: %s", job)
        if review_id is not None:
            _safe(db.fail_review, review_id, f"{type(exc).__name__}: {exc}", _ms(started))
        if delivery_id:
            _safe(db.release_delivery, delivery_id)  # lets a GitHub redelivery retry
        if token:  # without a token we can't talk to GitHub at all
            try:
                post_pr_comment(token, job["repo"], job["pr_number"], FAILURE_COMMENT)
            except Exception:
                logger.exception("Could not post the failure comment")
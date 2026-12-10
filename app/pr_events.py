import logging

import httpx

from app.github import fetch_pr_diff, get_installation_token, post_pr_comment, post_review
from app.reviewer import format_comment, format_fallback, format_summary, review_diff

logger = logging.getLogger("pr-reviewer.pr_events")


def process_pr_event(job: dict) -> None:
    """Runs after the webhook has already answered 202.

    auth -> fetch diff -> LLM review -> post inline review comments.
    """
    try:
        repo, pr_number = job["repo"], job["pr_number"]
        token = get_installation_token(job["installation_id"])
        diff = fetch_pr_diff(token, repo, pr_number)

        outcome = review_diff(diff)
        comments = [
            {"path": f.path, "line": f.line, "side": "RIGHT", "body": format_comment(f)}
            for f in outcome.inline
        ]
        try:
            post_review(token, repo, pr_number, job.get("head_sha"), format_summary(outcome), comments)
        except httpx.HTTPStatusError:
            logger.exception("GitHub rejected the inline review; posting a single comment instead")
            post_pr_comment(token, repo, pr_number, format_fallback(outcome))

        logger.info(
            "Reviewed %s#%s: %d inline, %d unplaced, truncated=%s",
            repo, pr_number, len(outcome.inline), len(outcome.unplaced), outcome.truncated,
        )
    except Exception:
        logger.exception("Failed to process PR event: %s", job)

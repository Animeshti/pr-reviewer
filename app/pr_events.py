import logging

from app.github import fetch_pr_diff, get_installation_token, post_pr_comment

logger = logging.getLogger("pr-reviewer.pr_events")


def summarize_diff(diff: str) -> dict:
    """Count files, added lines and removed lines in a unified diff."""
    files = additions = deletions = 0
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            files += 1
        elif line.startswith("+") and not line.startswith("+++"):
            additions += 1
        elif line.startswith("-") and not line.startswith("---"):
            deletions += 1
    return {"files": files, "additions": additions, "deletions": deletions}


def process_pr_event(job: dict) -> None:
    """Runs after the webhook has already answered 202.

    Day 3 stand-in: proves the full GitHub round trip works (auth -> diff -> comment).
    The Nemotron review replaces the comment body in a later step.
    """
    try:
        token = get_installation_token(job["installation_id"])
        diff = fetch_pr_diff(token, job["repo"], job["pr_number"])
        stats = summarize_diff(diff)
        body = (
            "**AI PR Reviewer is connected.**\n\n"
            f"Received this pull request at `{(job.get('head_sha') or '')[:7]}`: "
            f"{stats['files']} file(s) changed, "
            f"+{stats['additions']} / -{stats['deletions']} lines. "
            "Code review comments will appear here soon."
        )
        post_pr_comment(token, job["repo"], job["pr_number"], body)
        logger.info("Posted comment on %s#%s (%s)", job["repo"], job["pr_number"], stats)
    except Exception:
        logger.exception("Failed to process PR event: %s", job)

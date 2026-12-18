# AI PR Reviewer

![CI](https://github.com/Animeshti/pr-reviewer/actions/workflows/ci.yml/badge.svg)

Built by Animesh Tiwari as a backend and AI engineering project: a deployed service whose accuracy is measured against a benchmark instead of judged by eye.

A GitHub App that reviews pull requests with **NVIDIA Nemotron 3 Ultra** and posts inline review comments on the exact lines that need attention. It is deployed, tracks its own usage in Postgres, and is evaluated against a 55-case benchmark so claims about its accuracy can be checked.

**Live service:** https://pr-reviewer-ej84.onrender.com (`/health`, `/stats`, `/metrics`, `/docs`)
*Free-tier hosting: the first request after a quiet period can take up to ~50 seconds.*

## Demo

The app is installed on a public sandbox repo, so every review below is real output:

| Pull request | What it contains | What the bot did |
|---|---|---|
| [#2 Add user lookup](https://github.com/Animeshti/pr-reviewer-sandbox/pull/2) | SQL built by string concatenation, hardcoded password | Flagged both as critical, with a parameterized-query fix |
| [#3 Inventory reservation](https://github.com/Animeshti/pr-reviewer-sandbox/pull/3) | Check-then-act race on shared stock | Found the race, suggested a lock |
| [#4 Add clamp helper](https://github.com/Animeshti/pr-reviewer-sandbox/pull/4) | Correct code | "No issues found" |
| [#5 Add image converter](https://github.com/Animeshti/pr-reviewer-sandbox/pull/5) | `os.system` with an f-string filename | Flagged critical command injection, suggested `subprocess.run` with a list |

## How it works

```mermaid
flowchart LR
    GH["GitHub pull request event"] -->|webhook| API["FastAPI on Render"]
    API -->|"HMAC check, dedupe"| DB[("Postgres on Neon")]
    API --> BG["Background task"]
    BG -->|installation token| GHAPI["GitHub API"]
    GHAPI -->|diff| BG
    BG -->|prompt| LLM["Nemotron 3 Ultra"]
    LLM -->|JSON findings| BG
    BG -->|"inline review"| GHAPI
    BG -->|"history, tokens, latency"| DB
    API --> M["metrics and stats endpoints"]
```

1. **Webhook:** verifies the HMAC signature on the raw body, ignores drafts and irrelevant actions, and de-duplicates on GitHub's delivery id (stored in Postgres).
2. **Auth:** signs a short-lived RS256 JWT as the GitHub App (pure-Python `rsa`) and exchanges it for an installation token.
3. **Diff parsing:** fetches the PR diff and annotates every line with its new-file line number, so the model can point at an exact line. Lockfiles, images and other noise are skipped.
4. **Review:** the model returns structured JSON findings (path, line, severity, category, confidence, trigger, suggestion). The model's endpoint does not offer a structured-output mode, so the prompt asks for JSON, the parser is lenient (one malformed finding doesn't sink the review), and a bad reply is retried once.
5. **Filtering:** findings below the severity and confidence thresholds are dropped, and so are findings on lines the PR did not change.
6. **Posting:** one GitHub review with inline comments. If GitHub rejects the inline review, it falls back to a single comment. If the run fails, the PR gets a short "couldn't complete the review" comment.
7. **Bookkeeping:** every review is recorded (status, findings, tokens, latency, errors). Database failures never block a review from being posted.

## Evaluation

Accuracy is measured against a benchmark of **55 cases: 42 planted bugs (Python and JavaScript) and 14 clean PRs**. The clean PRs include code that looks dangerous but is correct (a locked counter, safe dynamic SQL, `subprocess` with a fixed argument list) and a decoy where a bug sits on an unchanged line that the PR does not touch.

A finding counts as catching a bug only if it is within 2 lines of the bug **and** its text mentions the defect. Early versions of the benchmark scored by line distance alone, which gave credit for reporting a different bug next to the planted one; that is how an apparent 100% recall turned into 96.9%.

| Setup | Cases | Scoring | Recall | Exact line | Precision | Noise on clean PRs |
|---|---|---|---|---|---|---|
| Prompt v1 | 39 | line only | 100% | 93.8% | 55–64% | 75% |
| Prompt v2 (4 runs) | 39 | line only | 100% | 93.8–96.9% | 84.2–94.1% | 12.5–25% |
| Prompt v2, same run re-scored | 39 | line + keywords | 96.9% | | 83.8% | 25% |
| **Prompt v2, final** | **55** | **line + keywords** | **95.2%** (40/42) | **92.5%** | **90.9%** | **7.1%** (1 of 14) |

- The final run used the deployed thresholds (`REVIEW_MIN_SEVERITY=medium`, `REVIEW_MIN_CONFIDENCE=0.7`). Some cases hit API rate limits and were re-run, then merged (`python -m evals.merge`).
- Prompt v2 cut noise on clean PRs from 75% to roughly 7–25% by requiring a concrete trigger for every finding and listing what not to report.
- Missed in the final run: an N+1 query pattern (missed in every run) and a regex-backtracking case (caught in about half of attempts).
- Results are stored in `evals/results/` so every number here can be re-derived.

Reproduce:

```bash
python -m evals.run --label my-run --prompt v2 --min-severity medium --min-confidence 0.7 --workers 2
python -m evals.rescore evals/results/<run>.json    # sweep thresholds without calling the model
```

## In production

Snapshot from the live service in December 2026 (7 reviews, so treat it as a smoke test, not a statistic):

| Metric | Value |
|---|---|
| Reviews completed / failed | 7 / 0 |
| Mean review latency | 15.5 s |
| Tokens per review | about 575 in, 550 out |

Live numbers: `/stats` (JSON) and `/metrics` (Prometheus text format).

## Stack

Python 3.12 · FastAPI · Postgres on Neon (SQLAlchemy + pg8000) · Redis on Upstash · OpenAI-compatible client pointed at NVIDIA's endpoint · httpx · pytest · Docker · GitHub Actions CI · Render

The code runs on pure-Python dependencies only (no compiled extensions).

## Setup

You need a GitHub App with pull request read/write permissions and a webhook pointing at `/webhooks/github`.

| Variable | Purpose |
|---|---|
| `GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY_PATH`, `GITHUB_WEBHOOK_SECRET` | GitHub App identity and webhook signature |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | OpenAI-compatible model endpoint |
| `DATABASE_URL` | Postgres connection string (`postgresql+pg8000://...`) |
| `REDIS_URL` | Redis connection string |
| `REVIEW_MIN_SEVERITY`, `REVIEW_MIN_CONFIDENCE` | Findings below these are not posted |
| `DEDUPE_WEBHOOKS` | Set to `false` to allow repeated redelivery while testing |

Keep all of these in environment variables or untracked files (`.env` and `secrets/` are git-ignored). Never put a key in a code file.

```bash
python -m pip install -r requirements.txt
python -m pytest
uvicorn app.main:app --reload
```

## Limitations

- **The benchmark is synthetic and small.** Most cases are short, single-function diffs, and the prompt was tuned on the same cases it is scored on, so real-world accuracy is probably lower. The keyword lists used for scoring were checked against a saved run, which makes the stricter figures slightly optimistic too.
- **No repository context.** The model sees only the diff, so bugs that depend on code in other files are invisible to it.
- **Noisy confidence scores.** The model reports 0.8 or higher on nearly everything, including wrong findings, so the confidence threshold has no effect. Severity is the only useful filter, and filtering to `high` and above loses real bugs.
- **Run-to-run variance.** Noise on clean PRs moved between runs (7–25%) with identical code, which is why results are reported as ranges.
- **Known weak spots:** query-in-a-loop patterns and catastrophic regex backtracking.
- **Free trial model endpoint.** It uses NVIDIA's free trial API, which is rate-limited and not meant for confidential data, so install it only on public or demo repositories. A real deployment would need a paid or self-hosted model.
- **Reviews run as in-process background tasks.** If the instance restarts mid-review, that review is lost. A queue and worker (Redis is already provisioned) is the next step.
- **Latency is 13–26 s per review** and depends on the model endpoint. Large diffs are truncated.
- **Not yet tested:** very large multi-file PRs, and diffs containing prompt-injection attempts (the prompt tells the model to ignore instructions inside the diff, but this has not been measured).

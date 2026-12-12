"""Run the reviewer over the evaluation set and report how well it does.

    python -m evals.run --label v1 --prompt v1
    python -m evals.run --label v2 --prompt v2 --workers 4
    python -m evals.run --only sql-injection,eval-input   # quick check on a few cases

Results are saved to evals/results/<label>-<timestamp>.json so runs can be compared.
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from app.llm import LLMClient
from app.reviewer import review_diff
from evals.cases import CASES
from evals.metrics import TOLERANCE, format_report, score_case, score_error, summarize

RESULTS_DIR = Path(__file__).parent / "results"


def run_case(case, llm, args):
    start = time.time()
    try:
        # Collect every finding the model produces (no filtering here); thresholds are
        # applied when scoring, and can be re-tuned later with `python -m evals.rescore`.
        outcome = review_diff(
            case.diff, llm, prompt_version=args.prompt, min_confidence=0.0, min_severity="low"
        )
    except Exception as exc:  # a failed review is a miss, not a crash
        return score_error(case, f"{type(exc).__name__}: {exc}")
    return score_case(
        case, outcome, time.time() - start, args.tolerance, args.min_confidence, args.min_severity
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default="run", help="name for this experiment")
    parser.add_argument("--workers", type=int, default=3, help="parallel model calls")
    parser.add_argument("--limit", type=int, default=0, help="only run the first N cases")
    parser.add_argument("--only", default="", help="comma-separated case ids")
    parser.add_argument("--prompt", default="v2", help="prompt version to test: v1 or v2")
    parser.add_argument("--min-confidence", type=float, default=0.0, help="report only findings at or above this")
    parser.add_argument("--min-severity", default="low", help="critical, high, medium or low")
    parser.add_argument("--tolerance", type=int, default=TOLERANCE, help="line distance that still counts as a catch")
    args = parser.parse_args()

    cases = CASES
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c.id in wanted]
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        raise SystemExit("no cases selected")

    print(f"Running {len(cases)} cases, prompt {args.prompt}, {args.workers} workers...")
    llm = LLMClient()
    llm._client = llm._client.with_options(max_retries=8)  # eval only: ride out 429s
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        scores = list(pool.map(lambda c: run_case(c, llm, args), cases))
    elapsed = time.time() - started

    summary = summarize(scores)
    print("\n" + format_report(summary, scores))
    print(f"\nTotal wall time: {elapsed:.0f}s")

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = RESULTS_DIR / f"{args.label}-{stamp}.json"
    out.write_text(
        json.dumps(
            {"label": args.label, "model": llm.model, "prompt": args.prompt,
             "tolerance": args.tolerance, "min_confidence": args.min_confidence,
             "min_severity": args.min_severity,
             "summary": summary, "cases": [asdict(s) for s in scores]},
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved {out}")


if __name__ == "__main__":
    main()

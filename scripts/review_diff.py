"""Run the reviewer on a local .diff file, no GitHub needed.

    python -m scripts.review_diff pr1.diff

Handy for tuning the prompt, and the basis for the evaluation harness.
"""
import sys
import time

from app.reviewer import format_summary, review_diff


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: python -m scripts.review_diff <file.diff>")
        sys.exit(1)

    with open(sys.argv[1], encoding="utf-8") as fh:
        diff = fh.read()

    start = time.time()
    outcome = review_diff(diff)
    elapsed = time.time() - start

    print(format_summary(outcome))
    print("\n--- inline findings ---")
    for f in outcome.inline:
        print(f"{f.path}:{f.line} [{f.severity}/{f.category}] {f.comment}")
        if f.suggestion:
            print(f"    fix: {f.suggestion}")
    print(f"\n{len(outcome.inline)} inline, {len(outcome.unplaced)} unplaced, {elapsed:.1f}s")


if __name__ == "__main__":
    main()

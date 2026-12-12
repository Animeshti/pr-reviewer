"""Replace errored cases in one eval run with their re-run results.

    python -m evals.merge evals/results/<base>.json evals/results/<retry>.json --label hard-v2-merged

Only cases that errored in the base run (e.g. 429 rate limits) AND succeeded in the
retry are replaced; everything else is kept as it was. Both runs must have used the
same prompt, tolerance and thresholds.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

from evals.metrics import CaseScore, format_report, summarize


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("base", help="the full run that had errors")
    p.add_argument("retry", help="a re-run of just the errored cases (--only ...)")
    p.add_argument("--label", default="merged")
    a = p.parse_args()

    base = json.loads(Path(a.base).read_text(encoding="utf-8"))
    retry = json.loads(Path(a.retry).read_text(encoding="utf-8"))
    for key in ("prompt", "tolerance", "min_confidence", "min_severity"):
        if base.get(key) != retry.get(key):
            raise SystemExit(f"runs differ in {key}: {base.get(key)!r} vs {retry.get(key)!r}")

    fresh = {c["case_id"]: c for c in retry["cases"] if not c.get("error")}
    cases, replaced = [], []
    for c in base["cases"]:
        if c.get("error") and c["case_id"] in fresh:
            cases.append(fresh[c["case_id"]])
            replaced.append(c["case_id"])
        else:
            cases.append(c)

    scores = [CaseScore(**c) for c in cases]
    summary = summarize(scores)
    print(f"Replaced {len(replaced)} errored case(s): {', '.join(replaced) or 'none'}\n")
    print(format_report(summary, scores))

    out = Path(a.base).parent / f"{a.label}-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(
        json.dumps(
            {
                "label": a.label,
                "model": base.get("model"),
                "prompt": base["prompt"],
                "tolerance": base["tolerance"],
                "min_confidence": base["min_confidence"],
                "min_severity": base["min_severity"],
                "merged_from": [Path(a.base).name, Path(a.retry).name],
                "summary": summary,
                "cases": cases,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()

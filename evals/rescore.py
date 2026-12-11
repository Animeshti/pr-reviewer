"""Re-score a saved run under different thresholds, with no model calls.

    python -m evals.rescore evals/results/v2-20261210-150000.json
    python -m evals.rescore evals/results/v2-....json --min-confidence 0.8 --min-severity medium

Without thresholds it prints a sweep, so you can pick the setting with the best
trade-off between catching bugs (recall) and staying quiet (precision, noise rate).
"""
import argparse
import json
from pathlib import Path

from evals.cases import CASES
from evals.metrics import TOLERANCE, format_report, rescore, summarize

CONFIDENCES = [0.0, 0.5, 0.6, 0.7, 0.8, 0.9]
SEVERITIES = ["low", "medium", "high"]


def _pct(x) -> str:
    return "  n/a" if x is None else f"{x * 100:5.1f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", help="a results JSON written by evals.run")
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--min-severity", default=None)
    parser.add_argument("--tolerance", type=int, default=TOLERANCE)
    args = parser.parse_args()

    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    by_id = {c.id: c for c in CASES}
    saved = [c for c in data["cases"] if c["case_id"] in by_id]
    if not any(c.get("findings") for c in saved):
        raise SystemExit("This run has no saved findings. Re-run it with the current evals.run.")

    def score(conf, sev):
        return [
            rescore(by_id[c["case_id"]], c, tolerance=args.tolerance, min_confidence=conf, min_severity=sev)
            for c in saved
        ]

    if args.min_confidence is not None or args.min_severity is not None:
        conf = args.min_confidence or 0.0
        sev = args.min_severity or "low"
        scores = score(conf, sev)
        print(f"{data['label']} (prompt {data.get('prompt', '?')}), min confidence {conf}, min severity {sev}\n")
        print(format_report(summarize(scores), scores))
        return

    print(f"{data['label']} (prompt {data.get('prompt', '?')}), {len(saved)} cases\n")
    print("min_conf  min_sev   recall  precision  clean-noise   f1    findings")
    for sev in SEVERITIES:
        for conf in CONFIDENCES:
            s = summarize(score(conf, sev))
            f1 = s["f1"]
            print(
                f"{conf:>8}  {sev:<8} {_pct(s['recall'])}   {_pct(s['precision'])}      "
                f"{_pct(s['clean_noise_rate'])}     {('  n/a' if f1 is None else f'{f1 * 100:5.1f}')}   {s['findings_total']:>5}"
            )
        print()


if __name__ == "__main__":
    main()

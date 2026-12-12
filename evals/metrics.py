"""Scoring: compare the reviewer's findings with the planted bugs."""
from dataclasses import dataclass, field
import os

from app.reviewer import Finding, ReviewOutcome, select_findings
from evals.cases import Case

TOLERANCE = 2  # a finding within this many lines of a bug counts as catching it 

REQUIRE_KEYWORDS = os.getenv("EVAL_LOOSE") != "1"


def _mentions(f: Finding, keywords) -> bool:
    if not (REQUIRE_KEYWORDS and keywords):
        return True
    text = " ".join(filter(None, [f.category, f.comment, f.suggestion, f.trigger])).lower()
    return any(k in text for k in keywords)



@dataclass
class CaseScore:
    case_id: str
    clean: bool
    bugs_total: int = 0
    bugs_detected: int = 0
    bugs_exact: int = 0
    findings_total: int = 0
    findings_matched: int = 0
    missed: list = field(default_factory=list)
    latency: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    error: str | None = None
    findings: list = field(default_factory=list)  # every finding the model produced, unfiltered


def score_findings(
    case: Case, findings: list[Finding], *, tolerance: int = TOLERANCE,
    latency: float = 0.0, tokens_in: int = 0, tokens_out: int = 0,
) -> CaseScore:
    bugs = case.bugs

    # One-to-one matching: each finding can account for at most one bug, so a single
    # comment can't claim two neighbouring bugs, and duplicates count as noise.
    used: set[int] = set()
    detected = exact = 0
    missed = []
    for bug in bugs:
        candidates = [
            (abs(f.line - bug["line"]), i)
            for i, f in enumerate(findings)
            if i not in used
            and f.path == bug["path"]
            and abs(f.line - bug["line"]) <= tolerance
            and _mentions(f, bug.get("keywords", ()))
        ]
        if candidates:
            distance, i = min(candidates)
            used.add(i)
            detected += 1
            if distance == 0:
                exact += 1
        else:
            missed.append(f"{case.id}:{bug['kind']}@{bug['line']}")

    return CaseScore(
        case_id=case.id, clean=case.is_clean, bugs_total=len(bugs), bugs_detected=detected,
        bugs_exact=exact, findings_total=len(findings), findings_matched=len(used), missed=missed,
        latency=latency, tokens_in=tokens_in, tokens_out=tokens_out,
    )  


def score_case(
    case: Case, outcome: ReviewOutcome, latency: float, tolerance: int = TOLERANCE,
    min_confidence: float = 0.0, min_severity: str = "low",
) -> CaseScore:
    raw = outcome.result.findings
    selected = select_findings(raw, min_confidence, min_severity)
    score = score_findings(
        case, selected, tolerance=tolerance, latency=latency,
        tokens_in=outcome.tokens_in, tokens_out=outcome.tokens_out,
    )
    score.findings = [f.model_dump() for f in raw]
    return score


def score_error(case: Case, message: str) -> CaseScore:
    """A failed review counts as a miss for every planted bug."""
    return CaseScore(
        case_id=case.id, clean=case.is_clean, bugs_total=len(case.bugs),
        missed=[f"{case.id}:{b['kind']}@{b['line']}" for b in case.bugs], error=message,
    )


def rescore(
    case: Case, saved: dict, *, tolerance: int = TOLERANCE,
    min_confidence: float = 0.0, min_severity: str = "low",
) -> CaseScore:
    """Re-score a saved case under different thresholds, without calling the model."""
    if saved.get("error"):
        return score_error(case, saved["error"])
    raw = [Finding.model_validate(d) for d in saved.get("findings", [])]
    selected = select_findings(raw, min_confidence, min_severity)
    score = score_findings(
        case, selected, tolerance=tolerance, latency=saved.get("latency", 0.0),
        tokens_in=saved.get("tokens_in", 0), tokens_out=saved.get("tokens_out", 0),
    )
    score.findings = saved.get("findings", [])
    return score


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def summarize(scores: list[CaseScore]) -> dict:
    ok = [s for s in scores if s.error is None]
    clean = [s for s in scores if s.clean and s.error is None]
    bugs_total = sum(s.bugs_total for s in scores)
    detected = sum(s.bugs_detected for s in scores)
    findings = sum(s.findings_total for s in ok)
    recall = _ratio(detected, bugs_total)
    precision = _ratio(sum(s.findings_matched for s in ok), findings)
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {
        "cases": len(scores),
        "errors": len(scores) - len(ok),
        "bugs_total": bugs_total,
        "bugs_detected": detected,
        "recall": recall,
        "exact_line_rate": _ratio(sum(s.bugs_exact for s in scores), detected),
        "findings_total": findings,
        "precision": precision,
        "f1": f1,
        "clean_cases": len(clean),
        "clean_noise_rate": _ratio(sum(1 for s in clean if s.findings_total > 0), len(clean)),
        "avg_latency_s": sum(s.latency for s in ok) / len(ok) if ok else None,
        "avg_tokens_in": sum(s.tokens_in for s in ok) / len(ok) if ok else None,
        "avg_tokens_out": sum(s.tokens_out for s in ok) / len(ok) if ok else None,
    }


def _pct(x) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def format_report(summary: dict, scores: list[CaseScore]) -> str:
    missed = [m for s in scores for m in s.missed]
    noisy = [s.case_id for s in scores if s.clean and s.findings_total > 0]
    errors = [f"{s.case_id}: {s.error}" for s in scores if s.error]
    lines = [
        f"Cases: {summary['cases']}  (errors: {summary['errors']})",
        f"Bug catch rate (recall): {_pct(summary['recall'])}  "
        f"({summary['bugs_detected']}/{summary['bugs_total']} planted bugs)",
        f"Exact-line accuracy:     {_pct(summary['exact_line_rate'])}  (of the bugs caught)",
        f"Precision:               {_pct(summary['precision'])}  "
        f"({summary['findings_total']} findings in total)",
        f"Clean-PR noise rate:     {_pct(summary['clean_noise_rate'])}  "
        f"(clean PRs that got any finding, of {summary['clean_cases']})",
    ]
    if summary["avg_latency_s"] is not None:
        lines.append(
            f"Avg latency: {summary['avg_latency_s']:.1f}s   "
            f"avg tokens in/out: {summary['avg_tokens_in']:.0f}/{summary['avg_tokens_out']:.0f}"
        )
    if missed:
        lines += ["", "Missed bugs:"] + [f"  - {m}" for m in missed]
    if noisy:
        lines += ["", "Noise on clean PRs: " + ", ".join(noisy)]
    if errors:
        lines += ["", "Errors:"] + [f"  - {e}" for e in errors]
    return "\n".join(lines)

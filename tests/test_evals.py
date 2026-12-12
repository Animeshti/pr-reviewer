from app.diff import commentable_lines, parse_diff
from app.reviewer import Finding, ReviewOutcome, ReviewResult
from evals.cases import CASES 
from evals.metrics import format_report, rescore, score_case, score_error, summarize 
import pytest 
from app.reviewer import Finding 

@pytest.fixture(autouse=True)
def _line_only_scoring(monkeypatch):
    """The existing tests use placeholder findings, so score them by line only."""
    monkeypatch.setattr("evals.metrics.REQUIRE_KEYWORDS", False)


def test_dataset_is_big_enough_and_ids_unique():
    ids = [c.id for c in CASES]
    assert len(ids) == len(set(ids))
    assert len(CASES) >= 30
    assert sum(c.is_clean for c in CASES) >= 6
    assert sum(len(c.bugs) for c in CASES) >= 30


def test_every_planted_bug_is_on_a_line_github_would_accept():
    for case in CASES:
        valid = commentable_lines(parse_diff(case.diff))
        for bug in case.bugs:
            assert (bug["path"], bug["line"]) in valid, f"{case.id}: line {bug['line']} not in diff"


def test_clean_cases_have_a_reviewable_diff_but_no_bugs():
    for case in CASES:
        if case.is_clean:
            assert case.bugs == []
            assert commentable_lines(parse_diff(case.diff)), f"{case.id} has an empty diff"


def finding(path, line, **kw):
    return Finding(path=path, line=line, severity=kw.pop("severity", "high"), category="bug", comment="x", **kw)


def outcome(*findings):
    return ReviewOutcome(result=ReviewResult(findings=list(findings)), tokens_in=100, tokens_out=50)


CASE = next(c for c in CASES if c.id == "eval-input")
BUG_LINE = CASE.bugs[0]["line"]


def test_exact_hit():
    s = score_case(CASE, outcome(finding(CASE.path, BUG_LINE)), latency=2.0)
    assert (s.bugs_detected, s.bugs_exact, s.findings_matched) == (1, 1, 1)
    assert s.missed == []


def test_near_hit_counts_as_caught_but_not_exact():
    s = score_case(CASE, outcome(finding(CASE.path, BUG_LINE - 2)), latency=1.0)
    assert (s.bugs_detected, s.bugs_exact) == (1, 0)


def test_far_hit_is_a_miss_and_a_false_positive():
    s = score_case(CASE, outcome(finding(CASE.path, BUG_LINE + 10)), latency=1.0)
    assert s.bugs_detected == 0 and s.findings_matched == 0
    assert s.missed and s.findings_total == 1


def test_wrong_file_is_a_miss():
    s = score_case(CASE, outcome(finding("other.py", BUG_LINE)), latency=1.0)
    assert s.bugs_detected == 0


def test_one_finding_cannot_claim_two_neighbouring_bugs():
    two = next(c for c in CASES if c.id == "two-bugs")
    b1, b2 = (b["line"] for b in two.bugs)
    s = score_case(two, outcome(finding(two.path, b1)), latency=1.0)
    assert s.bugs_detected == 1 and s.missed  # b2 sits within tolerance of the same finding
    s = score_case(two, outcome(finding(two.path, b1), finding(two.path, b2)), latency=1.0)
    assert s.bugs_detected == 2


def test_thresholds_filter_findings_before_scoring():
    weak = finding(CASE.path, BUG_LINE + 10, confidence=0.4, severity="low")  # noise
    good = finding(CASE.path, BUG_LINE, confidence=0.95)
    unfiltered = score_case(CASE, outcome(good, weak), latency=1.0)
    filtered = score_case(CASE, outcome(good, weak), latency=1.0, min_confidence=0.7, min_severity="medium")
    assert unfiltered.findings_total == 2 and filtered.findings_total == 1
    assert filtered.bugs_detected == 1
    assert len(filtered.findings) == 2  # the raw findings are kept for later re-scoring


def test_rescore_from_saved_results_matches_a_live_run():
    weak = finding(CASE.path, BUG_LINE + 10, confidence=0.4)
    good = finding(CASE.path, BUG_LINE, confidence=0.95)
    live = score_case(CASE, outcome(good, weak), latency=3.0, min_confidence=0.7)
    saved = score_case(CASE, outcome(good, weak), latency=3.0)  # what the runner writes to disk
    again = rescore(CASE, saved.__dict__, min_confidence=0.7)
    assert (again.findings_total, again.bugs_detected, again.latency) == (
        live.findings_total, live.bugs_detected, live.latency,
    )


def test_rescore_keeps_errors_as_misses():
    failed = score_error(CASE, "boom")
    again = rescore(CASE, failed.__dict__)
    assert again.error == "boom" and again.bugs_detected == 0 and again.bugs_total == 1


def test_summary_metrics():
    clean = next(c for c in CASES if c.is_clean)
    two_bugs = next(c for c in CASES if c.id == "two-bugs")
    b1, b2 = (b["line"] for b in two_bugs.bugs)

    scores = [
        score_case(CASE, outcome(finding(CASE.path, BUG_LINE)), 2.0),
        score_case(two_bugs, outcome(finding(two_bugs.path, b1), finding(two_bugs.path, 1)), 4.0),
        score_case(clean, outcome(finding(clean.path, 3)), 3.0),  # noise on a clean PR
        score_error(next(c for c in CASES if c.id == "mutable-default"), "boom"),
    ]
    s = summarize(scores)
    assert s["cases"] == 4 and s["errors"] == 1
    assert s["bugs_total"] == 4  # 1 + 2 + 0 + 1 (the errored case still counts)
    assert s["bugs_detected"] == 2
    assert s["recall"] == 0.5
    assert s["exact_line_rate"] == 1.0
    assert s["findings_total"] == 4  # the errored case contributes no findings
    assert s["precision"] == 0.5
    assert 0 < s["f1"] < 1
    assert s["clean_cases"] == 1 and s["clean_noise_rate"] == 1.0
    assert "Bug catch rate" in format_report(s, scores)
    assert b2 > b1 

def test_finding_must_mention_the_bug(monkeypatch):
    monkeypatch.setattr("evals.metrics.REQUIRE_KEYWORDS", True)
    case = next(c for c in CASES if c.id == "eval-input")
    line = case.bugs[0]["line"]

    unrelated = Finding(path=case.path, line=line, comment="variable name could be clearer")
    assert score_case(case, outcome(unrelated), latency=1.0).bugs_detected == 0

    relevant = Finding(path=case.path, line=line, comment="eval() runs arbitrary code")
    assert score_case(case, outcome(relevant), latency=1.0).bugs_detected == 1


def test_loose_mode_scores_by_line_only(monkeypatch):
    monkeypatch.setattr("evals.metrics.REQUIRE_KEYWORDS", False)
    case = next(c for c in CASES if c.id == "eval-input")
    f = Finding(path=case.path, line=case.bugs[0]["line"], comment="anything")
    assert score_case(case, outcome(f), latency=1.0).bugs_detected == 1

import json
from types import SimpleNamespace

import pytest

from app.reviewer import (
    MAX_FINDINGS,
    ReviewParseError,
    extract_json,
    format_comment,
    format_summary,
    parse_review,
    review_diff,
)

DIFF = "\n".join(
    [
        "diff --git a/app.py b/app.py",
        "--- a/app.py",
        "+++ b/app.py",
        "@@ -1,2 +1,4 @@",
        " import os",
        "+def f(x):",
        "+    return eval(x)",
        " print(1)",
    ]
)


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, prompt, system=None, max_tokens=0, temperature=0.0):
        self.calls += 1
        text = self.replies.pop(0)
        return SimpleNamespace(text=text, prompt_tokens=10, completion_tokens=5, model="fake")


def finding(path="app.py", line=3, **kw):
    return {"path": path, "line": line, "severity": "high", "category": "security",
            "comment": "eval on input", **kw}


def reply(*findings, summary="ok"):
    return json.dumps({"summary": summary, "findings": list(findings)})


def test_extract_json_handles_fences_think_tags_and_prose():
    obj = {"summary": "s", "findings": []}
    raw = json.dumps(obj)
    assert extract_json(raw) == obj
    assert extract_json(f"```json\n{raw}\n```") == obj
    assert extract_json(f"<think>hmm {{not json}}</think>\n{raw}") == obj
    assert extract_json(f"Here is my review:\n{raw}\nHope that helps") == obj


def test_extract_json_rejects_garbage():
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_parse_review_drops_malformed_findings_and_normalizes_severity():
    text = json.dumps(
        {
            "summary": "s",
            "findings": [
                {"path": "a.py", "line": 1, "severity": "HIGH", "comment": "ok"},
                {"path": "a.py", "line": 2, "severity": "banana", "comment": "odd severity"},
                {"path": "a.py", "line": "not-a-number", "comment": "bad line"},
                {"line": 3, "comment": "no path"},
            ],
        }
    )
    result = parse_review(text)
    assert [f.severity for f in result.findings] == ["high", "medium"]


def test_review_places_valid_lines_and_reports_the_rest():
    llm = FakeLLM(
        reply(
            finding(line=3),
            finding(path="b/app.py", line=2),  # model echoed a diff prefix: still placeable
            finding(line=999),  # not in the diff
        )
    )
    outcome = review_diff(DIFF, llm)
    assert sorted((f.path, f.line) for f in outcome.inline) == [("app.py", 2), ("app.py", 3)]
    assert [f.line for f in outcome.unplaced] == [999]
    assert outcome.files == 1


def test_retry_after_invalid_json():
    llm = FakeLLM("sorry, here you go: nothing", reply(finding()))
    outcome = review_diff(DIFF, llm)
    assert llm.calls == 2
    assert len(outcome.inline) == 1


def test_gives_up_after_two_bad_replies():
    llm = FakeLLM("nope", "still nope")
    with pytest.raises(ReviewParseError):
        review_diff(DIFF, llm)
    assert llm.calls == 2


def test_no_reviewable_files_skips_the_llm():
    llm = FakeLLM()
    diff = "diff --git a/img.png b/img.png\nBinary files a/img.png and b/img.png differ"
    outcome = review_diff(diff, llm)
    assert llm.calls == 0
    assert outcome.inline == [] and outcome.files == 0


def test_findings_are_sorted_by_severity_and_capped():
    many = [finding(line=2, severity="low", comment=f"nit {i}") for i in range(30)]
    many.append(finding(line=3, severity="critical", comment="serious"))
    outcome = review_diff(DIFF, FakeLLM(reply(*many)))
    assert len(outcome.inline) == MAX_FINDINGS
    assert outcome.inline[0].severity == "critical"


def test_formatting():
    outcome = review_diff(DIFF, FakeLLM(reply(finding(suggestion="use ast.literal_eval"))))
    comment = format_comment(outcome.inline[0])
    assert "HIGH" in comment and "ast.literal_eval" in comment
    summary = format_summary(outcome)
    assert "found 1 issue" in summary


def test_summary_when_clean():
    outcome = review_diff(DIFF, FakeLLM(reply(summary="Looks good.")))
    assert "No issues found" in format_summary(outcome)

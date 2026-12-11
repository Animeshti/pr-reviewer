from app.diff import commentable_lines, parse_diff, render_for_review 

from app.diff import added_lines, parse_diff

DIFF = "\n".join(
    [
        "diff --git a/app.py b/app.py",
        "index 111..222 100644",
        "--- a/app.py",
        "+++ b/app.py",
        "@@ -1,4 +1,5 @@",
        " import os",
        "-x = 1",
        "+x = 2",
        "+y = 3",
        " print(x)",
        " ",
        "@@ -20,2 +21,3 @@ def f():",
        " a",
        "+b",
        " c",
        "diff --git a/gone.py b/gone.py",
        "deleted file mode 100644",
        "--- a/gone.py",
        "+++ /dev/null",
        "@@ -1,2 +0,0 @@",
        "-a",
        "-b",
        "diff --git a/img.png b/img.png",
        "Binary files a/img.png and b/img.png differ",
        "diff --git a/poetry.lock b/poetry.lock",
        "--- a/poetry.lock",
        "+++ b/poetry.lock",
        "@@ -1 +1 @@",
        "-old",
        "+new",
    ]
) 


def test_added_lines_excludes_context():
    diff = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,2 +1,3 @@
 keep = 1
+new = 2
 tail = 3
"""
    assert added_lines(parse_diff(diff)) == {("a.py", 2)}


def test_parse_tracks_new_line_numbers():
    files = parse_diff(DIFF)
    app = next(f for f in files if f.path == "app.py")
    first, second = app.hunks
    nums = [(l.kind, l.new_line) for l in first.lines]
    assert nums == [("ctx", 1), ("del", None), ("add", 2), ("add", 3), ("ctx", 4), ("ctx", 5)]
    assert [(l.kind, l.new_line) for l in second.lines] == [("ctx", 21), ("add", 22), ("ctx", 23)]


def test_commentable_lines_only_new_side_of_reviewable_files():
    lines = commentable_lines(parse_diff(DIFF))
    assert lines == {("app.py", n) for n in (1, 2, 3, 4, 5, 21, 22, 23)}


def test_deleted_binary_and_lock_files_skipped():
    files = {f.path: f for f in parse_diff(DIFF)}
    assert files["gone.py"].deleted and not files["gone.py"].reviewable
    assert files["img.png"].binary and not files["img.png"].reviewable
    assert not files["poetry.lock"].reviewable


def test_removed_line_starting_with_dashes_is_not_a_header():
    diff = "\n".join(
        [
            "diff --git a/x.sql b/x.sql",
            "--- a/x.sql",
            "+++ b/x.sql",
            "@@ -1,2 +1,2 @@",
            "--- a comment",
            "+-- new comment",
            " select 1;",
        ]
    )
    (f,) = parse_diff(diff)
    assert [l.kind for l in f.hunks[0].lines] == ["del", "add", "ctx"]
    assert f.path == "x.sql"


def test_render_shows_line_numbers_and_skips_noise():
    text, truncated, included = render_for_review(parse_diff(DIFF), 10_000)
    assert "=== FILE: app.py ===" in text
    assert "    2 + x = 2" in text
    assert "      - x = 1" in text
    assert "gone.py" not in text and "img.png" not in text and "poetry.lock" not in text
    assert included == 1 and truncated is False


def test_render_truncates_large_diffs():
    big = "\n".join(
        ["diff --git a/big.py b/big.py", "--- a/big.py", "+++ b/big.py", "@@ -0,0 +1,500 @@"]
        + [f"+line number {i} with some padding text" for i in range(500)]
    )
    text, truncated, included = render_for_review(parse_diff(big), 2_000)
    assert truncated is True and included == 1 and len(text) <= 2_000

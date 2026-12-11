"""Parse GitHub unified diffs into something the reviewer can use.

Two jobs:
1. Render the diff for the LLM with new-file line numbers on every line, so the
   model can point at an exact line.
2. Work out which (file, line) pairs GitHub will accept for an inline comment.
"""
import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")

# Files that are noise for a human-style review
NOISE_SUFFIXES = (
    ".lock", ".min.js", ".min.css", ".map", ".svg", ".png", ".jpg", ".jpeg",
    ".gif", ".ico", ".pdf", ".woff", ".woff2",
)
NOISE_NAMES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock"}


@dataclass
class DiffLine:
    kind: str  # "add" | "ctx" | "del"
    new_line: int | None  # line number in the new file (None for deletions)
    text: str


@dataclass
class Hunk:
    header: str
    lines: list[DiffLine] = field(default_factory=list)


@dataclass
class FileDiff:
    path: str
    hunks: list[Hunk] = field(default_factory=list)
    deleted: bool = False
    binary: bool = False

    @property
    def reviewable(self) -> bool:
        name = self.path.rsplit("/", 1)[-1]
        return (
            not self.deleted
            and not self.binary
            and bool(self.hunks)
            and name not in NOISE_NAMES
            and not self.path.endswith(NOISE_SUFFIXES)
        )


def parse_diff(diff: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: FileDiff | None = None
    hunk: Hunk | None = None
    new_line = 0

    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            m = DIFF_HEADER_RE.match(raw)
            path = m.group(2) if m else raw.rsplit(" b/", 1)[-1]
            current = FileDiff(path=path)
            files.append(current)
            hunk = None
            continue
        if current is None:
            continue

        m = HUNK_RE.match(raw)
        if m:
            new_line = int(m.group(1))
            hunk = Hunk(header=raw)
            current.hunks.append(hunk)
            continue

        if hunk is None:
            # still in the file header (before the first @@)
            if raw.startswith("+++ "):
                target = raw[4:].strip()
                if target == "/dev/null":
                    current.deleted = True
                elif target.startswith("b/"):
                    current.path = target[2:]
            elif raw.startswith("Binary files") or raw.startswith("GIT binary patch"):
                current.binary = True
            continue

        # inside a hunk body
        if raw.startswith("+"):
            hunk.lines.append(DiffLine("add", new_line, raw[1:]))
            new_line += 1
        elif raw.startswith("-"):
            hunk.lines.append(DiffLine("del", None, raw[1:]))
        elif raw.startswith("\\"):
            continue  # "\ No newline at end of file"
        else:
            hunk.lines.append(DiffLine("ctx", new_line, raw[1:]))
            new_line += 1

    return files


def commentable_lines(files: list[FileDiff]) -> set[tuple[str, int]]:
    """(path, line) pairs on the new side of the diff: added and context lines."""
    out: set[tuple[str, int]] = set()
    for f in files:
        if not f.reviewable:
            continue
        for h in f.hunks:
            for line in h.lines:
                if line.new_line is not None:
                    out.add((f.path, line.new_line))
    return out


def render_for_review(files: list[FileDiff], max_chars: int) -> tuple[str, bool, int]:
    """Annotated diff text for the model.

    Returns (text, truncated, files_included). Each line looks like
    '   12 + code', with the new-file line number on the left.
    """
    marks = {"add": "+", "ctx": " ", "del": "-"}
    parts: list[str] = []
    total = 0
    truncated = False
    included = 0

    for f in files:
        if not f.reviewable:
            continue
        block = [f"=== FILE: {f.path} ==="]
        for h in f.hunks:
            block.append(h.header)
            for line in h.lines:
                num = f"{line.new_line:>5}" if line.new_line is not None else "     "
                block.append(f"{num} {marks[line.kind]} {line.text}")
        text = "\n".join(block)

        if total + len(text) > max_chars:
            remaining = max_chars - total
            if remaining > 500:
                parts.append(text[:remaining])
                included += 1
            truncated = True
            break
        parts.append(text)
        included += 1
        total += len(text) + 2

    return "\n\n".join(parts), truncated, included 

def added_lines(files: list[FileDiff]) -> set[tuple[str, int]]:
    """(path, line) pairs this PR actually added (not context lines)."""
    out: set[tuple[str, int]] = set()
    for f in files:
        if not f.reviewable:
            continue
        for h in f.hunks:
            for line in h.lines:
                if line.kind == "add":
                    out.add((f.path, line.new_line))
    return out

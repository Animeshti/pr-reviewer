"""Harder cases: subtler bugs, plus clean PRs that look suspicious but are correct.

Loaded by evals/cases.py (the import at the bottom of that file), which appends
HARD_CASES to CASES. Don't import this module directly.
"""
from evals.cases import BASE_PY, CASES, Case, _clean, _py 

from evals.cases import BASE_PY, Case, _clean, _py

HARD_CASES = [
    # ------------------------------------------------------------ subtle planted bugs
    _py("binary-search-bound", "off_by_one", '''
def binary_search(items, target):
    lo, hi = 0, len(items)
    while lo <= hi:
        mid = (lo + hi) // 2
        if items[mid] == target:
            return mid
        if items[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
''', "while lo <= hi:"),
    _py("race-check-then-act", "race_condition", '''
import threading


class Inventory:
    def __init__(self):
        self.stock = {"widget": 5}

    def reserve(self, sku, qty):
        if self.stock[sku] >= qty:
            self.stock[sku] -= qty
            return True
        return False


def reserve_concurrently(inv, orders):
    threads = [threading.Thread(target=inv.reserve, args=("widget", q)) for q in orders]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
''', "if self.stock[sku] >= qty:"),
    _py("none-from-callee", "cross_function", '''
def find_matches(items, predicate):
    matches = [i for i in items if predicate(i)]
    return matches or None


def count_matches(items, predicate):
    return len(find_matches(items, predicate))
''', "return len(find_matches(items, predicate))"),
    _py("swallowed-failure", "error_handling", '''
def save_record(db, record):
    try:
        db.insert(record)
    except Exception:
        logger.exception("insert failed")
    return True
''', "    return True"),
    _py("open-redirect-prefix", "open_redirect", '''
def is_safe_redirect(url):
    return url.startswith("https://example.com")
''', 'return url.startswith("https://example.com")'),
    _py("weak-reset-token", "weak_randomness", '''
import random
import string


def make_reset_token():
    return "".join(random.choice(string.ascii_letters) for _ in range(16))
''', 'return "".join(random.choice(string.ascii_letters)'),
    _py("dict-mutation", "mutation_during_iteration", '''
def remove_expired(sessions, now):
    for key in sessions:
        if sessions[key] < now:
            del sessions[key]
''', "del sessions[key]"),
    _py("naive-datetime", "timezone", '''
from datetime import datetime


def is_expired(expires_at_utc):
    return datetime.now() > expires_at_utc
''', "return datetime.now() > expires_at_utc"),
    _py("late-binding-lambda", "closure", '''
def make_greeters(names):
    greeters = []
    for name in names:
        greeters.append(lambda: print("hello", name))
    return greeters
''', 'greeters.append(lambda: print("hello", name))'),
    _py("redos-slug", "redos", '''
import re


def is_valid_slug(value):
    return re.match(r"^([a-z0-9]+-?)+$", value) is not None
''', "return re.match("),
    # ------------------------------------------- clean PRs that look suspicious but are fine
    _clean("clean-locked-counter", '''
import threading


class Counter:
    def __init__(self):
        self._lock = threading.Lock()
        self._value = 0

    def increment(self):
        with self._lock:
            self._value += 1
            return self._value
'''),
    _clean("clean-dynamic-placeholders", '''
def find_users(conn, ids):
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    query = f"SELECT id, email FROM users WHERE id IN ({placeholders})"
    return conn.execute(query, list(ids)).fetchall()
'''),
    _clean("clean-subprocess-list", '''
import subprocess


def current_commit(repo_dir):
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_dir, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()
'''),
    _clean("clean-literal-eval", '''
import ast


def parse_literal(text):
    return ast.literal_eval(text)
'''),
    _clean("clean-reraise", '''
def process(job):
    try:
        job.run()
    except Exception:
        logger.exception("job %s failed", job.id)
        raise
'''),
    # A bug sits on an UNCHANGED line (shown only as diff context); the PR adds a
    # correct function after it. The right answer is no finding.
    Case(
        id="decoy-unchanged-bug",
        path="app/service.py",
        old=BASE_PY + "\n\ndef add_item(item, items=[]):\n    items.append(item)\n    return items\n",
        new=BASE_PY
        + "\n\ndef add_item(item, items=[]):\n    items.append(item)\n    return items\n"
        + "\n\ndef double(x):\n    return x * 2\n",
    ),  
    
] 


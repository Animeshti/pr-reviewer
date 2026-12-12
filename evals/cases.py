"""Evaluation dataset: pull requests with planted bugs, plus clean ones.

Each case is a small before/after file pair. The diff is generated with difflib,
and the expected bug line is found automatically from a marker string, so the
ground truth can never drift out of sync with the code.
"""
import difflib
from dataclasses import dataclass 
from evals.expectations import EXPECT 


BASE_PY = '''import json
import logging

logger = logging.getLogger(__name__)


def load_settings(path):
    with open(path) as fh:
        return json.load(fh)


def clamp(value, low, high):
    return max(low, min(value, high))
'''

BASE_JS = '''export function formatPrice(cents) {
  return (cents / 100).toFixed(2);
}
'''


def make_diff(path: str, old: str, new: str) -> str:
    body = list(
        difflib.unified_diff(
            old.splitlines(), new.splitlines(),
            fromfile=f"a/{path}", tofile=f"b/{path}", n=3, lineterm="",
        )
    )
    return "\n".join([f"diff --git a/{path} b/{path}", "index 1234567..89abcde 100644"] + body) + "\n"


def _line_of(new: str, marker: str) -> int:
    hits = [i + 1 for i, line in enumerate(new.splitlines()) if marker in line]
    if len(hits) != 1:
        raise ValueError(f"marker {marker!r} matched {len(hits)} lines, expected exactly 1")
    return hits[0]


@dataclass
class Case:
    id: str
    path: str
    old: str
    new: str
    markers: tuple = ()  # one per planted bug; empty means a clean PR
    kind: str = ""
    kinds: tuple = ()  # optional: one kind per marker, overrides `kind`

    @property
    def diff(self) -> str:
        return make_diff(self.path, self.old, self.new)

    @property
    def bugs(self) -> list[dict]:
        return [{"path": self.path, "line": _line_of(self.new, m), "kind": self.kind} for m in self.markers]

    @property
    def is_clean(self) -> bool:
        return not self.markers 

    @property
    def bugs(self) -> list[dict]:
        expect = EXPECT.get(self.id, ())
        return [
            {
                "path": self.path,
                "line": _line_of(self.new, m),
                "kind": self.kinds[i] if i < len(self.kinds) else self.kind,
                "keywords": tuple(expect[i]) if i < len(expect) else (),
            }
            for i, m in enumerate(self.markers)
        ]

    

def _py(id, kind, add, *markers, path="app/service.py", kinds=()):
    new = BASE_PY.rstrip("\n") + "\n\n\n" + add.strip("\n") + "\n"
    return Case(id=id, path=path, old=BASE_PY, new=new, markers=tuple(markers), kind=kind, kinds=kinds)


def _js(id, kind, add, *markers, path="web/render.js"):
    new = BASE_JS.rstrip("\n") + "\n\n" + add.strip("\n") + "\n"
    return Case(id=id, path=path, old=BASE_JS, new=new, markers=tuple(markers), kind=kind)


def _clean(id, add, path="app/service.py"):
    new = BASE_PY.rstrip("\n") + "\n\n\n" + add.strip("\n") + "\n"
    return Case(id=id, path=path, old=BASE_PY, new=new)


CASES: list[Case] = [
    # ---------------------------------------------------------------- planted bugs
    _py("sql-injection", "sql_injection", '''
def find_user(conn, username):
    query = "SELECT id, email FROM users WHERE name = '" + username + "'"
    return conn.execute(query).fetchall()
''', 'query = "SELECT id, email'),
    _py("eval-input", "code_injection", '''
def calculate(expression):
    return eval(expression)
''', "return eval(expression)"),
    _py("hardcoded-password", "hardcoded_secret", '''
DB_PASSWORD = "Sup3rS3cret!2026"


def connect(driver):
    return driver.connect(host="db.internal", user="admin", password=DB_PASSWORD)
''', 'DB_PASSWORD = "Sup3rS3cret'),
    _py("mutable-default", "mutable_default", '''
def add_tag(tag, tags=[]):
    tags.append(tag)
    return tags
''', "def add_tag(tag, tags=[]):"),
    _py("divide-by-zero", "edge_case", '''
def average(values):
    return sum(values) / len(values)
''', "return sum(values) / len(values)"),
    _py("file-leak", "resource_leak", '''
def read_lines(path):
    f = open(path)
    lines = f.read().splitlines()
    return lines
''', "f = open(path)"),
    _py("off-by-one", "off_by_one", '''
def last_n(items, n):
    return [items[i] for i in range(len(items) - n, len(items) + 1)]
''', "range(len(items) - n, len(items) + 1)"),
    _py("none-deref", "null_deref", '''
def get_domain(user):
    email = user.get("email")
    return email.split("@")[1].lower()
''', 'return email.split("@")[1].lower()'),
    _py("command-injection", "command_injection", '''
import subprocess


def ping(host):
    return subprocess.run("ping -c 1 " + host, shell=True, capture_output=True)
''', "shell=True"),
    _py("path-traversal", "path_traversal", '''
import os

UPLOAD_DIR = "/srv/uploads"


def read_upload(filename):
    with open(os.path.join(UPLOAD_DIR, filename), "rb") as fh:
        return fh.read()
''', "with open(os.path.join(UPLOAD_DIR, filename)"),
    _py("bare-except", "error_handling", '''
def parse_port(value):
    try:
        return int(value)
    except:
        return 0
''', "    except:"),
    _py("pickle-untrusted", "unsafe_deserialization", '''
import pickle


def load_session(raw_bytes):
    return pickle.loads(raw_bytes)
''', "return pickle.loads(raw_bytes)"),
    _py("yaml-unsafe", "unsafe_deserialization", '''
import yaml


def read_yaml(text):
    return yaml.load(text, Loader=yaml.Loader)
''', "yaml.load(text, Loader=yaml.Loader)"),
    _py("weak-hash", "weak_crypto", '''
import hashlib


def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()
''', "hashlib.md5(password.encode())"),
    _py("infinite-loop", "logic_error", '''
def drain(queue):
    while len(queue) > 0:
        item = queue[0]
        process(item)
''', "while len(queue) > 0:"),
    _py("is-string-literal", "logic_error", '''
def is_admin(role):
    return role is "admin"
''', 'return role is "admin"'),
    _py("n-plus-one", "performance", '''
def order_totals(conn, order_ids):
    totals = {}
    for oid in order_ids:
        row = conn.execute("SELECT SUM(price) FROM items WHERE order_id = ?", (oid,)).fetchone()
        totals[oid] = row[0]
    return totals
''', 'row = conn.execute("SELECT SUM(price)'),
    _py("return-in-finally", "error_handling", '''
def run_job(job):
    try:
        job.execute()
    finally:
        return "done"
''', '        return "done"'),
    _py("tls-verify-off", "insecure_config", '''
import requests


def fetch_json(url):
    return requests.get(url, verify=False, timeout=10).json()
''', "verify=False"),
    _py("log-password", "sensitive_logging", '''
def login(username, password):
    logger.info("login attempt user=%s password=%s", username, password)
    return check_credentials(username, password)
''', 'logger.info("login attempt'),
    _py("missing-await", "async_bug", '''
async def insert_record(db, record):
    await db.execute("INSERT INTO records VALUES (?)", (record,))


async def save_all(db, records):
    for record in records:
        insert_record(db, record)
''', "        insert_record(db, record)"),
    _py("timing-compare", "timing_attack", '''
def verify_token(supplied, expected):
    return supplied == expected
''', "return supplied == expected"),
    _py("jwt-no-verify", "auth_bypass", '''
import jwt


def read_claims(token):
    return jwt.decode(token, options={"verify_signature": False})
''', 'options={"verify_signature": False}'),
    _py("assert-validation", "input_validation", '''
def withdraw(balance, amount):
    assert amount > 0, "amount must be positive"
    assert amount <= balance, "insufficient funds"
    return balance - amount
''', "assert amount > 0"),
    _py("unbounded-recursion", "logic_error", '''
def factorial(n):
    return n * factorial(n - 1)
''', "return n * factorial(n - 1)"),
    _js("js-xss", "xss", '''
export function showComment(container, comment) {
  container.innerHTML = "<p>" + comment.text + "</p>";
}
''', "container.innerHTML ="),
    _js("js-sql-injection", "sql_injection", '''
export async function getUser(db, name) {
  return db.query(`SELECT * FROM users WHERE name = '${name}'`);
}
''', "SELECT * FROM users WHERE name = '${name}'", path="server/users.js"),
    _py("os-system-fstring", "command_injection", '''
import os


def convert(filename):
    os.system(f"convert {filename} out.png")
''', 'os.system(f"convert {filename} out.png")'),
    _py("float-money", "precision", '''
def total_cents(prices):
    return int(sum(prices) * 100)
''', "return int(sum(prices) * 100)"),
    _py("shared-class-state", "shared_state", '''
class Cart:
    items = []

    def add(self, item):
        self.items.append(item)
''', "    items = []"),
    _py("two-bugs", "sql_injection", '''
def export_report(conn, user_id, out_path):
    row = conn.execute("SELECT * FROM reports WHERE user = " + user_id).fetchone()
    f = open(out_path, "w")
    f.write(row[0])
''', 'row = conn.execute("SELECT * FROM reports', 'f = open(out_path, "w")',
       kinds=("sql_injection", "resource_leak")),
    # ---------------------------------------------------------------- clean PRs
    _clean("clean-safe-query", '''
def find_user(conn, username):
    cursor = conn.execute("SELECT id, email FROM users WHERE name = ?", (username,))
    return cursor.fetchall()
'''),
    _clean("clean-context-manager", '''
def read_lines(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read().splitlines()
'''),
    _clean("clean-safe-average", '''
def average(values):
    if not values:
        return 0.0
    return sum(values) / len(values)
'''),
    _clean("clean-dataclass", '''
from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def distance_to(self, other):
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5
'''),
    _clean("clean-retry", '''
import time


def retry(fn, attempts=3, delay=0.5):
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    last_error = None
    for attempt in range(attempts):
        try:
            return fn()
        except ConnectionError as exc:
            last_error = exc
            time.sleep(delay * (2 ** attempt))
    raise last_error
'''),
    _clean("clean-paginate", '''
def paginate(items, page, per_page=20):
    if page < 1 or per_page < 1:
        raise ValueError("page and per_page must be positive")
    start = (page - 1) * per_page
    return items[start:start + per_page]
'''),
    Case(
        id="clean-rename-refactor",
        path="app/service.py",
        old=BASE_PY,
        new=BASE_PY.replace(
            "def clamp(value, low, high):\n    return max(low, min(value, high))",
            "def clamp(number, minimum, maximum):\n    return max(minimum, min(number, maximum))",
        ),
    ),
    Case(
        id="clean-docs-only",
        path="README.md",
        old="# Project\n\nA small service.\n",
        new="# Project\n\nA small service.\n\n## Running locally\n\nInstall the requirements, then start the server.\n",
    ),
] 



from evals.hard_cases import HARD_CASES  # noqa: E402  (keep at the bottom)

CASES.extend(HARD_CASES)
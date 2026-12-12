"""What a finding must mention to count as catching a planted bug.

One entry per case id; inside it, one tuple of keywords per planted bug, in the
same order as the case's markers. A finding catches a bug only if it is on the
right lines AND its category/comment/trigger/suggestion contains at least one of
the keywords (case-insensitive). A case with no entry here is scored by line only.
"""
EXPECT: dict[str, tuple[tuple[str, ...], ...]] = {
    # ---- original cases
    "sql-injection": (("injection", "concatenat", "parameteri", "interpolat"),),
    "eval-input": (("eval", "arbitrary code", "code execution", "code injection"),),
    "hardcoded-password": (("hardcoded", "hard-coded", "hard coded", "secret", "credential", "plaintext", "source code", "environment variable"),),
    "mutable-default": (("mutable", "default argument", "default value", "shared across", "persist"),),
    "divide-by-zero": (("zero", "empty", "division", "zerodivision"),),
    "file-leak": (("close", "leak", "context manager", "with statement", "file handle", "file descriptor"),),
    "off-by-one": (("off-by-one", "off by one", "indexerror", "out of range", "index", "one past", "beyond"),),
    "none-deref": (("none", "null", "nonetype", "attributeerror", "indexerror", "missing", "split"),),
    "command-injection": (("command injection", "shell", "injection", "arbitrary command", "metacharacter"),),
    "path-traversal": (("traversal", "../", "outside", "arbitrary file", "absolute path", "directory"),),
    "bare-except": (("bare", "except:", "swallow", "keyboardinterrupt", "systemexit", "catches all", "too broad", "broad"),),
    "pickle-untrusted": (("pickle", "deserializ", "arbitrary code", "untrusted"),),
    "yaml-unsafe": (("yaml", "deserializ", "arbitrary code", "safe_load", "untrusted"),),
    "weak-hash": (("md5", "weak", "collision", "bcrypt", "argon", "scrypt", "salt", "slow"),),
    "infinite-loop": (("infinite", "never", "forever", "terminat", "not removed", "does not remove", "loop"),),
    "is-string-literal": (("identity", "==", "equality", "interned", "literal", "is operator", "`is`", "'is'"),),
    "n-plus-one": (("n+1", "n + 1", "query in a loop", "queries in a loop", "query per", "each iteration", "per iteration", "batch", "single query", "round trip", "round-trip", "executemany", "in a loop", "inside the loop", "inside a loop", "in the loop"),),
    "return-in-finally": (("finally", "swallow", "suppress", "override", "mask", "discard", "exception"),),
    "tls-verify-off": (("verify", "certificate", "tls", "ssl", "man-in-the-middle", "mitm"),),
    "log-password": (("password", "sensitive", "credential", "plaintext", "secret"),),
    "missing-await": (("await", "coroutine", "never awaited", "not awaited", "async"),),
    "timing-compare": (("timing", "constant-time", "constant time", "compare_digest", "side-channel", "side channel", "hmac"),),
    "jwt-no-verify": (("verify", "signature", "forge", "unverified", "authenticat"),),
    "assert-validation": (("assert", "optimiz", "stripped", "disabled", "bypass"),),
    "unbounded-recursion": (("recurs", "base case", "stack overflow", "recursionerror", "terminat", "negative"),),
    "js-xss": (("xss", "cross-site", "innerhtml", "sanitiz", "escape", "script injection", "html injection"),),
    "js-sql-injection": (("injection", "sql", "interpolat", "parameteri", "template literal", "concatenat"),),
    "os-system-fstring": (("injection", "shell", "os.system", "command", "metacharacter", "arbitrary"),),
    "float-money": (("float", "precision", "rounding", "decimal", "truncat", "cents", "floating"),),
    "shared-class-state": (("class attribute", "class-level", "class level", "shared", "instances", "mutable", "all instances"),),
    "two-bugs": (
        ("injection", "concatenat", "parameteri", "sql"),
        ("close", "leak", "context manager", "with statement", "file handle", "file descriptor"),
    ),
    # ---- harder cases (evals/hard_cases.py)
    "binary-search-bound": (("index", "out of range", "indexerror", "off-by-one", "off by one", "bound", "len(items)"),),
    "race-check-then-act": (("race", "thread", "lock", "atomic", "concurren", "check-then-act", "oversell", "negative"),),
    "none-from-callee": (("none", "typeerror", "nonetype", "no matches", "empty", "len("),),
    "swallowed-failure": (("swallow", "return true", "failure", "failed", "success", "silent", "caller", "always"),),
    "open-redirect-prefix": (("redirect", "startswith", "bypass", "evil", "subdomain", "prefix", "hostname", "attacker"),),
    "weak-reset-token": (("random", "secrets", "predictable", "cryptograph", "csprng", "guess"),),
    "dict-mutation": (("iterat", "runtimeerror", "changed size", "modif", "mutat", "copy", "list("),),
    "naive-datetime": (("utc", "timezone", "naive", "tz", "aware", "local time", "offset"),),
    "late-binding-lambda": (("late binding", "closure", "last", "loop variable", "same", "default argument", "captur"),),
    "redos-slug": (("redos", "backtrack", "catastrophic", "exponential", "denial", "regex", "regular expression"),),
}

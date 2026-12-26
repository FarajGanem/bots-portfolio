"""Checks that need no AI. Python is read as a syntax tree, so text in strings is not code."""

from __future__ import annotations

import ast
import math
import re
from collections import Counter
from collections.abc import Iterator

from .diff import FileDiff
from .findings import Finding

KNOWN_SECRETS = re.compile(
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,}"
    r"|sk-ant-[A-Za-z0-9_-]{20,}|sk_live_[A-Za-z0-9]{16,}|xox[bpars]-[A-Za-z0-9-]{20,}"
    r"|AIza[A-Za-z0-9_-]{35}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
)
NAMED_SECRET = re.compile(
    r"(?i)(?:secret|token|passw(?:or)?d|api_?key|private_?key|access_?key)\w*['\"]?\s*[:=].*?"
    r"['\"]([A-Za-z0-9+/=_\-.]{16,})['\"]"
)
PLACEHOLDER = re.compile(r"(?i)example|changeme|your[_-]|placeholder|dummy|test|xxxx|0000|1234")
CONFLICT = re.compile(r"^(<{7} |>{7} |={7}$)")
JAVASCRIPT = re.compile(r"\.(js|jsx|ts|tsx|mjs|cjs)$")
JS_RULES = (
    (
        re.compile(r"^\s*debugger\s*;?\s*$"),
        "medium",
        "Leftover debugger statement",
        "It pauses the page for everyone who has developer tools open.",
    ),
    (
        re.compile(r"^\s*(?:describe|it|test)\.only\("),
        "high",
        "Only this test will run",
        "`.only` skips every other test in the run, so failures stay hidden.",
    ),
)
REQUESTS = {"get", "post", "put", "patch", "delete", "head", "request"}


def _entropy(text: str) -> float:
    counts = Counter(text)
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def find_secret(line: str) -> str | None:
    if match := KNOWN_SECRETS.search(line):
        return match.group(0)
    match = NAMED_SECRET.search(line)
    if match and not PLACEHOLDER.search(match[1]) and _entropy(match[1]) > 3.5:
        # os.environ["SHOP_PASSWORD"] names a secret without giving it away.
        return None if re.fullmatch(r"[A-Z_]+|[a-z_.\-]+", match[1]) else match[1]
    return None


def mask(line: str) -> str:
    """Hide secrets before a line leaves this machine."""
    while secret := find_secret(line):
        line = line.replace(secret, "[hidden]")
    return line


def check(file: FileDiff, content: str | None = None) -> list[Finding]:
    """All rule findings on added lines. `content` is the whole new file, when it is known."""
    found: list[Finding] = []

    def add(number: int, severity: str, title: str, why: str) -> None:
        quote = mask(file.visible[number].text)
        found.append(Finding(file.path, number, severity, title, why, quote))

    for line in file.added:
        if find_secret(line.text):
            why = (
                "Anyone who can read the repository can use it, also after it is deleted, because "
                "Git keeps the history. Revoke it and load it from an environment variable."
            )
            add(line.number, "high", "Secret in the code", why)
        if CONFLICT.match(line.text) and not file.path.endswith((".md", ".rst", ".txt")):
            why = "This merge conflict marker breaks the file."
            add(line.number, "high", "Unresolved merge conflict", why)
        if JAVASCRIPT.search(file.path):
            for pattern, severity, title, why in JS_RULES:
                if pattern.search(line.text):
                    add(line.number, severity, title, why)
    if file.path.endswith(".py") and content is not None:
        changed = {x.number for x in file.added}
        for number, severity, title, why in _python(content):
            if number in changed:
                add(number, severity, title, why)
    return found


def _python(content: str) -> Iterator[tuple[int, str, str, str]]:
    try:
        tree = ast.parse(content)
    except SyntaxError as error:
        yield (
            error.lineno or 1,
            "high",
            "Syntax error",
            f"Python cannot read this file: {error.msg}.",
        )
        return
    except ValueError:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _call(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for default in [*node.args.defaults, *node.args.kw_defaults]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    yield (
                        default.lineno,
                        "medium",
                        "Default value is shared between calls",
                        "Python creates this default once, so a change made in one call is still "
                        "there in the next. Use `None` and create the value inside the function.",
                    )
        elif isinstance(node, ast.ExceptHandler):
            silent = all(isinstance(x, (ast.Pass, ast.Continue)) for x in node.body)
            wide = node.type is None or (
                isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException")
            )
            if silent and wide:
                yield (
                    node.lineno,
                    "medium",
                    "All errors are hidden",
                    "This also swallows bugs such as typos in names. Catch the error you expect, "
                    "or log it.",
                )
        elif isinstance(node, ast.For):
            yield from _loop(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and _is_built_sql(node.value):
            yield _sql(node.value.lineno)


def _loop(node: ast.For) -> Iterator[tuple[int, str, str, str]]:
    if not isinstance(node.iter, ast.Name):
        return
    for inner in ast.walk(node):
        if (
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Attribute)
            and isinstance(inner.func.value, ast.Name)
            and inner.func.value.id == node.iter.id
            and inner.func.attr in ("remove", "pop", "insert")
        ):
            yield (
                inner.lineno,
                "high",
                "List changes while it is being read",
                f"Changing `{node.iter.id}` inside its own loop makes Python skip items. Loop over "
                "a copy, or build a new list.",
            )


def _sql(line: int) -> tuple[int, str, str, str]:
    return (
        line,
        "high",
        "SQL is built from text",
        "If a value comes from a user, they can change the query (SQL injection). Pass values as "
        "query parameters instead.",
    )


def _is_built_sql(node: ast.AST | None) -> bool:
    """An SQL statement with values pasted in, by f-string, %, + or format."""
    if isinstance(node, ast.JoinedStr):
        # Names in capitals are constants by convention, such as a list of columns.
        values = [v.value for v in node.values if isinstance(v, ast.FormattedValue)]
        if all(isinstance(v, ast.Name) and v.id.isupper() for v in values):
            return False
        text = "".join(str(v.value) if isinstance(v, ast.Constant) else "?" for v in node.values)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mod, ast.Add)):
        left = node
        while isinstance(left, ast.BinOp):
            left = left.left
        text = left.value if isinstance(left, ast.Constant) else ""
        if isinstance(node.right, ast.Constant):
            return False
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
        and isinstance(node.func.value, ast.Constant)
    ):
        text = node.func.value.value
    else:
        return False
    statement = r"\s*(SELECT\b.+\bFROM|INSERT INTO|UPDATE\b.+\bSET|DELETE FROM)\b"
    return isinstance(text, str) and bool(re.match(statement, text, re.IGNORECASE | re.DOTALL))


def _call(node: ast.Call) -> Iterator[tuple[int, str, str, str]]:
    name = node.func.id if isinstance(node.func, ast.Name) else ""
    attribute = node.func.attr if isinstance(node.func, ast.Attribute) else ""
    owner = node.func.value if isinstance(node.func, ast.Attribute) else None
    module = owner.id if isinstance(owner, ast.Name) else ""
    options = {k.arg: k.value for k in node.keywords}

    def is_true(key: str, value: bool) -> bool:
        return isinstance(options.get(key), ast.Constant) and options[key].value is value

    built = bool(node.args) and not isinstance(node.args[0], ast.Constant)
    if name in ("eval", "exec") and built:
        why = "If any part of the text comes from outside, it can run any command."
        yield node.lineno, "high", f"`{name}` runs text as code", why
    if module == "subprocess" and is_true("shell", True) and built:
        why = "Special characters in the values can start other commands. Pass a list instead."
        yield node.lineno, "high", "Shell command is built from values", why
    if module in ("requests", "httpx") and is_true("verify", False):
        why = "Anyone on the network can read and change the traffic."
        yield node.lineno, "high", "Certificate check is switched off", why
    no_timeout = "timeout" not in options and None not in options
    if module == "requests" and attribute in REQUESTS and no_timeout:
        why = "`requests` waits forever by default, so one slow server can block the program."
        yield node.lineno, "low", "Request without a timeout", why
    if module == "yaml" and attribute == "load" and len(node.args) < 2 and "Loader" not in options:
        why = "Unsafe loaders can run code from the file. Use `yaml.safe_load`."
        yield node.lineno, "high", "YAML is loaded without a safe loader", why
    if module in ("pickle", "marshal") and attribute in ("load", "loads"):
        why = "Loading data from outside this way can run any code. Use JSON for untrusted data."
        yield node.lineno, "medium", f"`{module}` can run code from its input", why
    if attribute in ("execute", "executemany") and node.args and _is_built_sql(node.args[0]):
        yield _sql(node.args[0].lineno)
    if (name == "breakpoint" and not node.args) or (module == "pdb" and attribute == "set_trace"):
        why = "The program stops here and waits for someone at the keyboard."
        yield node.lineno, "high", "Leftover breakpoint", why

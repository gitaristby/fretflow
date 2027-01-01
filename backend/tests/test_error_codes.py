"""Every error code is both in `core/error_codes.py` and in the API doc.

`docs/api.md` is the protocol and `core/error_codes.py` the code. The test
parses both, so a typo in a router, a new enum member without a doc row and a
documented code that nothing raises all fail here instead of at a client.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from app.core.error_codes import ErrorCode

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
API_DOC = ROOT / "docs" / "api.md"

# Fallbacks of `core/errors.py` for HTTP errors with no domain code: `405
# method_not_allowed` is Starlette's own and `500 http_error` the catch-all, so
# no call site raises them.
GENERATED = {"http_error", "method_not_allowed"}

# Backticked words inside the table that are not codes: `hour`/`day` are the
# `details.window` values and `retry_after` is a `details` key.
NOT_CODES = {"day", "hour", "retry_after"}

# Callable -> index of its code argument.
_CODE_CALLS = {"ApiError": 1, "fail": 1, "error_payload": 0}


def _documented_codes() -> set[str]:
    """Codes of the "Коды ошибок" list; statuses and payload fields are not."""
    text = API_DOC.read_text(encoding="utf-8")
    start = text.index("Коды ошибок")
    end = text.index("Общие правила API")
    # One entry per status; the code list wraps over several lines.
    entries = re.split(r"\n- ", text[start:end])[1:]
    return {
        span
        for entry in entries
        for span in re.findall(r"`([^`]+)`", entry)
        if re.fullmatch(r"[a-z][a-z0-9_]*", span) and span not in NOT_CODES
    }


def _source_codes() -> tuple[set[str], list[str]]:
    """Enum members used by the app, plus any code left as a string literal."""
    members: set[str] = set()
    stray: list[str] = []
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            index = _CODE_CALLS.get(node.func.id)
            if index is None or len(node.args) <= index:
                continue
            argument = node.args[index]
            if (
                isinstance(argument, ast.Attribute)
                and isinstance(argument.value, ast.Name)
                and argument.value.id == "ErrorCode"
            ):
                members.add(argument.attr)
            elif isinstance(argument, ast.Constant):
                where = path.relative_to(ROOT)
                stray.append(f"{where}:{node.lineno} {argument.value!r}")
    return members, stray


def _used() -> set[str]:
    members, _stray = _source_codes()
    return {ErrorCode[name].value for name in members}


def test_no_code_is_a_bare_string() -> None:
    """A literal bypasses the registry and cannot be checked by this test."""
    _members, stray = _source_codes()
    assert not stray, "raise ErrorCode members, not strings: " + ", ".join(stray)


def test_used_codes_are_documented() -> None:
    undocumented = _used() - _documented_codes()
    assert not undocumented, f"codes missing from docs/api.md: {sorted(undocumented)}"


def test_documented_codes_have_a_source() -> None:
    """A documented code must be raised somewhere, except the fallbacks."""
    orphaned = _documented_codes() - _used() - GENERATED
    assert not orphaned, f"codes nothing raises: {sorted(orphaned)}"


def test_enum_matches_the_documentation() -> None:
    documented = _documented_codes()
    # A broken parser would silently make both sides small.
    assert len(documented) >= 30, sorted(documented)
    assert {code.value for code in ErrorCode} == documented | GENERATED

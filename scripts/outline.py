#!/usr/bin/env python
"""Print a compact symbol outline of the source tree.

Rebuilding a mental map of the codebase is what costs context in a fresh
session: reading a 500-line module to find one function, or opening twenty files
to learn where a concept lives. This script prints the skeleton instead — one
line per class, function, method and route decorator, each with the line number
that `read(offset=...)` can then be pointed at.

Usage (from the repository root):
  python scripts/outline.py                        # whole repo
  python scripts/outline.py backend/app            # one subtree
  python scripts/outline.py backend/app/api -g like
  python scripts/outline.py frontend/src/stores/player.ts

Python is parsed with `ast`, so signatures, decorators and nesting are exact.
TypeScript, JavaScript and Vue are scanned with regular expressions (Vue: only
`<script>` blocks, since templates and styles carry no callable symbols). The
script has no dependencies outside the standard library and never writes.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# Artifacts, dependencies and data: generated code and binaries only add noise.
_SKIP_DIRS = frozenset(
    {
        ".git",
        ".idea",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        ".vite",
        ".vscode",
        "__pycache__",
        "build",
        "coverage",
        "data",
        "dist",
        "generated",
        "htmlcov",
        "node_modules",
        "site-packages",
        "venv",
    }
)

_CODE_SUFFIXES = frozenset(
    {".py", ".pyi", ".ts", ".tsx", ".vue", ".js", ".jsx", ".mjs", ".cjs"}
)

# One symbol line longer than this stops being skimmable.
_MAX_TEXT = 130

# A parsed symbol: source line, nesting depth, rendered text.
Symbol = tuple[int, int, str]


# --- Python -----------------------------------------------------------------


def _python_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render `@decorators def name(args) -> ret` on a single line."""
    parts: list[str] = []
    if node.decorator_list:
        parts.append(" ".join("@" + ast.unparse(item) for item in node.decorator_list))
    kernel = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    parts.append(f"{kernel} {node.name}({ast.unparse(node.args)}){returns}")
    return " ".join(parts)


def _python_class_header(node: ast.ClassDef) -> str:
    """Render `class Name(bases)` without the body."""
    inside = ", ".join(ast.unparse(item) for item in [*node.bases, *node.keywords])
    return f"class {node.name}({inside})" if inside else f"class {node.name}"


def _python_body(body: Iterable[ast.stmt], depth: int, out: list[Symbol]) -> None:
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.lineno, depth, _python_signature(node)))
        elif isinstance(node, ast.ClassDef):
            out.append((node.lineno, depth, _python_class_header(node)))
            _python_body(node.body, depth + 1, out)
        elif depth == 0 and isinstance(node, (ast.If, ast.Try)):
            # `if TYPE_CHECKING:` and `try:` blocks still declare real symbols.
            _python_body(node.body, depth, out)
            for extra in (
                getattr(node, "orelse", []),
                getattr(node, "finalbody", []),
                *(handler.body for handler in getattr(node, "handlers", [])),
            ):
                _python_body(extra, depth, out)
        elif depth == 0 and isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    out.append((node.lineno, depth, f"{target.id} = ..."))
        elif depth == 0 and isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and target.id.isupper():
                out.append(
                    (node.lineno, depth, f"{target.id}: {ast.unparse(node.annotation)}")
                )


def _python_symbols(source: str, path: Path) -> list[Symbol]:
    try:
        tree = ast.parse(source, filename=str(path))
    except (SyntaxError, ValueError) as error:
        line = getattr(error, "lineno", 0) or 0
        return [(line, 0, f"# unparsable: {error.__class__.__name__}")]
    out: list[Symbol] = []
    _python_body(tree.body, 0, out)
    return out


# --- TypeScript / JavaScript / Vue ------------------------------------------

_ANNOTATION = r"(?::\s*[^=]+?)?"  # optional `: Type` on the left of `=`

_TS_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?"
            r"class\s+(\w+)([^{]*?)\s*(?:\{|$)"
        ),
        "class",
    ),
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:declare\s+)?interface\s+(\w+)([^{]*?)\s*(?:\{|$)"
        ),
        "interface",
    ),
    (
        re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?type\s+(\w+)\s*(?:<[^>]*>)?\s*="),
        "type",
    ),
    (re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?(?:const\s+)?enum\s+(\w+)"), "enum"),
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*"
            r"(\w+)\s*(?:<[^>]*>)?\s*\(([^)]*)\)"
        ),
        "function",
    ),
    # Pinia stores, router, i18n: a call on the right of `=` that *is* the symbol.
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*"
            + _ANNOTATION
            + r"=\s*(define[A-Z]\w*|create[A-Z]\w*)\s*\("
        ),
        "declare",
    ),
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*"
            + _ANNOTATION
            + r"=\s*(?:async\s*)?(?:function\b\s*\w*\s*)?\(([^)]*)\)\s*"
            r"(?::\s*[^=>]+?)?\s*(?:=>|\{)"
        ),
        "arrow",
    ),
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*"
            + _ANNOTATION
            + r"=\s*(?:async\s+)?(\w+)\s*=>"
        ),
        "arrow1",
    ),
    # `const props = withDefaults(defineProps<…>(), …)`: one symbol, two lines.
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*"
            + _ANNOTATION
            + r"=\s*(withDefaults|defineProps|defineEmits)\s*[<(]"
        ),
        "component",
    ),
    (
        re.compile(
            r"^\s*(withDefaults|defineProps|defineEmits|defineExpose|defineModel)\b"
        ),
        "macro",
    ),
    (
        re.compile(r"^\s*export\s+const\s+(\w+)\s*" + _ANNOTATION + r"=\s*(.+)$"),
        "const",
    ),
    (
        re.compile(r"^\s*const\s+([A-Z][A-Z0-9_]{2,})\s*" + _ANNOTATION + r"=\s*(.+)$"),
        "const",
    ),
)

_SFC_SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.S | re.I)


def _blank_comments(source: str) -> str:
    """Replace comments with spaces, keeping newlines and offsets intact."""
    out: list[str] = []
    index, length = 0, len(source)
    while index < length:
        char = source[index]
        if char in "\"'`":
            end = index + 1
            while end < length and source[end] != char:
                end += 2 if source[end] == "\\" else 1
            end = min(end + 1, length)
            out.append(source[index:end])
            index = end
        elif source.startswith("//", index):
            end = source.find("\n", index)
            end = length if end < 0 else end
            out.append(" " * (end - index))
            index = end
        elif source.startswith("/*", index):
            end = source.find("*/", index + 2)
            end = length if end < 0 else end + 2
            out.append(
                "".join("\n" if text == "\n" else " " for text in source[index:end])
            )
            index = end
        else:
            out.append(char)
            index += 1
    return "".join(out)


def _render_ts(kind: str, name: str, detail: str) -> str:
    detail = detail.strip().rstrip("{").strip()
    if kind in {"class", "interface"}:
        # `<T>` is glued to the name, `extends Foo` gets a space.
        glued = (
            f"{name}{detail}" if detail.startswith("<") else f"{name} {detail}".strip()
        )
        return f"{kind} {glued}"
    if kind == "component":
        if detail == "withDefaults":
            return f"const {name} = withDefaults(defineProps<…>)"
        return f"const {name} = {detail}<…>"
    if kind == "type":
        return f"type {name}"
    if kind == "enum":
        return f"enum {name}"
    if kind == "function":
        return f"function {name}({_one_line(detail)})"
    if kind == "declare":
        return f"{name} = {detail}("
    if kind == "arrow":
        return f"const {name} = ({_one_line(detail)}) =>"
    if kind == "arrow1":
        return f"const {name} = {detail} =>"
    if kind == "macro":
        return name
    value = _one_line(detail).rstrip(";").strip()
    return f"const {name} = {value or '{…}'}"


def _one_line(text: str) -> str:
    """Collapse whitespace so a wrapped signature fits on one outline line."""
    return re.sub(r"\s+", " ", text).strip()


def _ts_symbols(source: str, offset: int = 0) -> list[Symbol]:
    out: list[Symbol] = []
    merged = 0  # lines a `const x = withDefaults(defineProps<…>)` macro is spread over
    for number, line in enumerate(source.splitlines(), start=offset + 1):
        if not line.strip():
            continue
        for pattern, kind in _TS_RULES:
            match = pattern.match(line)
            if match is None:
                continue
            if kind == "macro" and merged:
                merged -= 1
                break
            merged = 0
            groups = match.groups()
            name = groups[0]
            detail = groups[1] if len(groups) > 1 and groups[1] is not None else ""
            depth = min((len(line) - len(line.lstrip())) // 2, 4)
            out.append((number, depth, _render_ts(kind, name, detail)))
            if kind == "component":
                merged = 2
            break
    return out


def _ts_file_symbols(source: str, path: Path) -> list[Symbol]:
    if path.suffix.lower() != ".vue":
        return _ts_symbols(_blank_comments(source))
    blocks: list[Symbol] = []
    for match in _SFC_SCRIPT.finditer(source):
        offset = source.count("\n", 0, match.start(1))
        blocks.extend(_ts_symbols(_blank_comments(match.group(1)), offset))
    return sorted(blocks)


# --- Driver -----------------------------------------------------------------


def _iter_files(targets: Sequence[Path]) -> Iterator[Path]:
    seen: set[Path] = set()
    for target in targets:
        if target.is_file():
            candidates = [target]
        else:
            candidates = sorted(
                path
                for path in target.rglob("*")
                if path.is_file()
                and path.suffix.lower() in _CODE_SUFFIXES
                and not _SKIP_DIRS.intersection(path.relative_to(target).parts)
            )
        for path in candidates:
            resolved = path.resolve()
            if resolved in seen or path.suffix.lower() not in _CODE_SUFFIXES:
                continue
            seen.add(resolved)
            yield path


def _symbols_of(path: Path) -> list[Symbol]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        return [(0, 0, f"# unreadable: {error.strerror}")]
    if path.suffix.lower() in {".py", ".pyi"}:
        return _python_symbols(source, path)
    return _ts_file_symbols(source, path)


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="outline.py",
        description="Print a symbol outline (classes, functions, methods) of Python and JS/TS/Vue sources.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="files or directories to scan, relative to the current directory (default: the repository root)",
    )
    parser.add_argument(
        "-g",
        "--grep",
        metavar="REGEX",
        help="print only symbols whose line matches REGEX (case-insensitive)",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="drop the trailing file/symbol counters",
    )
    args = parser.parse_args(argv)

    targets = [Path(item) for item in args.paths] or [REPO_ROOT]
    missing = [str(item) for item in targets if not item.exists()]
    if missing:
        parser.error("no such path: " + ", ".join(missing))

    matcher = re.compile(args.grep, re.I) if args.grep else None

    files = symbols = 0
    report: list[str] = []
    for path in _iter_files(targets):
        found = _symbols_of(path)
        if matcher is not None:
            found = [item for item in found if matcher.search(item[2])]
        if not found:
            continue
        files += 1
        symbols += len(found)
        report.append(f"{_display_path(path)} ({len(found)})")
        for line, depth, text in found:
            if len(text) > _MAX_TEXT:
                text = text[: _MAX_TEXT - 1] + "…"
            report.append(f"{line:>5}  {'  ' * depth}{text}")

    sys.stdout.write("\n".join(report) + ("\n" if report else ""))
    if not args.quiet:
        sys.stderr.write(f"# {files} files, {symbols} symbols\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

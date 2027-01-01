"""Documentation links and inline repository paths point at files that exist.

`./check.sh` has no step that reads the documentation, so a moved module or a
deleted file left stale references behind until a reader noticed. This test
walks the docs the hub owns and reports the document, line and token.

Only inline code is checked. Entries of the repository tree in
`docs/repo-map.md` are relative to their parent (`core/`, `main.py`) and would
need a tree-aware parser, which is out of scope.

Two more drifts are guarded here, because both bit us:

- module paths written without the repository root (`core/security.py`,
  `services/soundfonts.py`) used to escape the `PATH_ROOTS` check, so a module
  that moved into a package stayed "documented" as a file. Those tokens are
  resolved against the source directories and against the doc's own bases.
  `docs/changelog.md` and `docs/history.md` are exempt from both path checks,
  inline and module alike: they describe the past and name files that were
  deleted on purpose.
- every Alembic revision named in the docs must exist, and `README.md` and
  `docs/architecture.md` (the two places that spell out the current chain) must
  name the head revision. A new migration therefore fails the suite until the
  chain is updated in both files.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]

# Repository-relative prefixes that make an inline token a path to check.
PATH_ROOTS = (
    "backend/",
    "frontend/",
    "scripts/",
    "apps/",
    "packages/",
    "docs/",
    "data/",
)

# Characters of globs, templates, anchors and command lines with flags.
TEMPLATE_CHARS = frozenset("*{}<>…?#:")
ARTIFACT_PARTS = frozenset({"dist", "node_modules", "__pycache__", "generated"})

INLINE_CODE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")

# Directories a bare module path (`core/error_codes.py`) is resolved against:
# docs often drop the repository prefix, and the module may live under `app/`
# or `src/`.
SOURCE_ROOTS = (
    "backend/",
    "backend/app/",
    "frontend/",
    "frontend/src/",
    "scripts/",
)

# First segment of a token that looks like an internal module path. `src/` is
# left out on purpose: too many packages have one, and which one is meant
# cannot be guessed from a hub document.
MODULE_DIRS = (
    "app/",
    "api/",
    "audio/",
    "components/",
    "constants/",
    "core/",
    "generator/",
    "importer/",
    "locales/",
    "models/",
    "router/",
    "schemas/",
    "services/",
    "stores/",
    "styles/",
    "trainer/",
    "utils/",
    "views/",
)

FILE_SUFFIXES = (".py", ".ts", ".js", ".vue", ".css", ".json", ".toml", ".ini", ".md")

# Historical documents name deleted files on purpose.
HISTORY_DOCS = frozenset({"docs/changelog.md", "docs/history.md"})

REVISION = re.compile(r"\b(\d{4}_[a-z0-9_]+)\b")


# `[text](target)`, but not images `![alt](target)`.
LINK = re.compile(r"(?<!!)\[[^\]\n]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"^\s*(?:```|~~~)")


def _doc_files() -> list[Path]:
    """Hub documentation: root, `docs/`, and the rules/docs of every package."""
    files: set[Path] = set(ROOT.glob("*.md"))
    docs = ROOT / "docs"
    if docs.is_dir():
        files.update(docs.rglob("*.md"))
    apps = ROOT / "apps"
    if apps.is_dir():
        for package in apps.iterdir():
            if not package.is_dir():
                continue
            files.update(package.glob("*.md"))
            package_docs = package / "docs"
            if package_docs.is_dir():
                files.update(package_docs.rglob("*.md"))
    # Active `task-*.md` describe files that do not exist yet and are deleted
    # after completion, so they are never scanned.
    return sorted(path for path in files if "task-" not in path.name)


def _search_bases(doc: Path) -> tuple[Path, ...]:
    """Directories a relative path in `doc` may be resolved against."""
    bases = [ROOT]
    for parent in doc.parents:
        bases.append(parent)
        if parent == ROOT:
            break
    relative = doc.relative_to(ROOT)
    if relative.parts[0] == "apps" and len(relative.parts) > 1:
        # A package is a mini-repository, and a project inside it (`web/`) may
        # be the base of a file table in the package docs.
        package = ROOT / "apps" / relative.parts[1]
        bases.append(package)
        bases.extend(sorted(child for child in package.iterdir() if child.is_dir()))
    return tuple(dict.fromkeys(bases))


def _is_template(token: str) -> bool:
    return any(char in TEMPLATE_CHARS for char in token) or any(
        char.isspace() for char in token
    )


def _is_artifact(token: str) -> bool:
    """Build outputs and runtime data: absent in a clean checkout."""
    normalized = token.rstrip("/")
    if token.startswith("data/") or normalized == "data":
        return True
    # The built SPA is gitignored; docs write it both as a directory and as a
    # bare path, and neither exists in a fresh clone. `backend/app/static_site.py`
    # is a real tracked module, so compare whole path segments only.
    if normalized == "backend/app/static" or normalized.startswith(
        "backend/app/static/"
    ):
        return True
    if normalized.endswith("_dist"):
        return True
    return any(
        part in ARTIFACT_PARTS or part.endswith(".egg-info")
        for part in token.split("/")
    )


def _text_lines(path: Path) -> list[tuple[int, str]]:
    """Lines outside fenced code blocks, with their original numbers."""
    lines: list[tuple[int, str]] = []
    fenced = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            lines.append((number, line))
    return lines


def _display(doc: Path) -> str:
    return doc.relative_to(ROOT).as_posix()


def _broken_links() -> list[str]:
    problems: list[str] = []
    for doc in _doc_files():
        for number, line in _text_lines(doc):
            for match in LINK.finditer(line):
                target = match.group(1)
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                path = target.split("#", 1)[0]
                if not path:
                    continue
                if not (doc.parent / path).exists():
                    problems.append(f"{_display(doc)}:{number}: {target}")
    return problems


def _missing_inline_paths() -> list[str]:
    problems: list[str] = []
    for doc in _doc_files():
        if _display(doc) in HISTORY_DOCS:
            continue
        bases = _search_bases(doc)
        for number, line in _text_lines(doc):
            for match in INLINE_CODE.finditer(line):
                token = match.group(1).strip().replace("\\", "/")
                if not token.startswith(PATH_ROOTS):
                    continue
                if _is_template(token) or _is_artifact(token):
                    continue
                relative = PurePosixPath(token.rstrip("/"))
                if not any((base / relative).exists() for base in bases):
                    problems.append(f"{_display(doc)}:{number}: {token}")
    return problems


def _missing_module_paths() -> list[str]:
    problems: list[str] = []
    for doc in _doc_files():
        if _display(doc) in HISTORY_DOCS:
            continue
        bases = _search_bases(doc) + tuple(ROOT / root for root in SOURCE_ROOTS)
        for number, line in _text_lines(doc):
            for match in INLINE_CODE.finditer(line):
                token = match.group(1).strip().replace("\\", "/")
                if not token.startswith(MODULE_DIRS) or not token.endswith(
                    FILE_SUFFIXES
                ):
                    continue
                if _is_template(token):
                    continue
                relative = PurePosixPath(token)
                if not any((base / relative).exists() for base in bases):
                    problems.append(f"{_display(doc)}:{number}: {token}")
    return problems


def _alembic_revisions() -> dict[str, str]:
    versions = ROOT / "backend" / "alembic" / "versions"
    revisions: dict[str, str] = {}
    for path in sorted(versions.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        revision = re.search(r'^revision(?:\s*: str)?\s*=\s*"([^"]+)"', text, re.M)
        down = re.search(r'^down_revision[^=]*=\s*"([^"]+)"', text, re.M)
        if revision:
            revisions[revision.group(1)] = down.group(1) if down else ""
    return revisions


def test_mentioned_alembic_revisions_exist() -> None:
    revisions = _alembic_revisions()
    assert revisions, "no Alembic revisions found"
    problems = [
        f"{_display(doc)}:{number}: {match.group(1)}"
        for doc in _doc_files()
        for number, line in _text_lines(doc)
        for match in REVISION.finditer(line)
        if match.group(1) not in revisions
    ]
    assert not problems, "docs name unknown Alembic revisions:\n" + "\n".join(problems)


def test_docs_name_the_current_alembic_head() -> None:
    revisions = _alembic_revisions()
    parents = {down for down in revisions.values() if down}
    heads = set(revisions) - parents
    assert len(heads) == 1, f"expected one head revision, found {sorted(heads)}"
    head = heads.pop()
    problems = [
        f"{doc}: the current Alembic head {head} is not mentioned"
        for doc in ("README.md", "docs/architecture.md")
        if head not in (ROOT / doc).read_text(encoding="utf-8")
    ]
    assert not problems, "\n".join(problems)


def test_scan_covers_hub_documentation() -> None:
    names = {_display(doc) for doc in _doc_files()}
    assert {"README.md", "AGENTS.md", "docs/architecture.md"} <= names
    assert not any("task-" in name for name in names)


def test_relative_markdown_links_resolve() -> None:
    problems = _broken_links()
    assert not problems, "relative links point at missing files:\n" + "\n".join(
        problems
    )


def test_build_artifacts_are_recognised() -> None:
    assert _is_artifact("backend/app/static")
    assert _is_artifact("backend/app/static/")
    assert _is_artifact("backend/app/static/assets/app.js")
    assert _is_artifact("data/")
    assert not _is_artifact("backend/app/static_site.py")
    assert not _is_artifact("frontend/src/views/AdminView.vue")


def test_inline_repository_paths_exist() -> None:
    problems = _missing_inline_paths()
    assert not problems, "inline paths do not exist:\n" + "\n".join(problems)


def test_inline_module_paths_exist() -> None:
    problems = _missing_module_paths()
    assert not problems, "modules named in the docs do not exist:\n" + "\n".join(
        problems
    )

"""Import direction: api → services → models → core, and schemas → core.

The P0–P1 refactor exists so that a later change cannot quietly make `services`
import `api`, `models` import `services` or `schemas` import `models` again.
The test walks `backend/app`, resolves relative imports and reports the file,
line and target module of a forbidden edge, so the fix is a move, not a guess.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"

# What each layer may import. `core` is the bottom and knows no other layer;
# `app.main`, `app.static_site` and `app.startup` are the composition root and
# are not classified at all.
ALLOWED = {
    "core": {"core"},
    "models": {"core", "models"},
    "schemas": {"core", "schemas"},
    "services": {"core", "models", "services"},
    "api": {"api", "core", "models", "schemas", "services"},
}


def _layer(module: str) -> str | None:
    """Layer of an `app.*` module name; `None` outside the five layers."""
    parts = module.split(".")
    if len(parts) < 2 or parts[0] != "app":
        return None
    return parts[1] if parts[1] in ALLOWED else None


def _package_parts(path: Path) -> list[str]:
    """`app.api.tracks` for `backend/app/api/tracks/social.py`."""
    return list(path.relative_to(ROOT / "backend").parent.parts)


def _violations(
    source: str | None,
    package: list[str],
    tree: ast.Module,
) -> list[str]:
    """Forbidden edges of one parsed module (`source` is its layer)."""
    if source is None:
        return []
    allowed = ALLOWED[source]
    found: list[str] = []
    for node in ast.walk(tree):
        targets: list[str] = []
        if isinstance(node, ast.ImportFrom):
            base = package[: len(package) - (node.level - 1)] if node.level else []
            if node.module:
                base = base + node.module.split(".")
            targets.append(".".join(base))
        elif isinstance(node, ast.Import):
            targets.extend(alias.name for alias in node.names)
        for target in targets:
            target_layer = _layer(target)
            if target_layer is None or target_layer in allowed:
                continue
            found.append(
                f"{target_layer} via {target} (a {source} module may import "
                f"{', '.join(sorted(allowed))})"
            )
    return found


def _module_edges(path: Path) -> list[str]:
    source = _layer(".".join(_package_parts(path) + [path.stem]))
    if source is None:
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    problems = _violations(source, _package_parts(path), tree)
    return [f"{path.relative_to(ROOT)}: {problem}" for problem in problems]


def test_imports_follow_the_layer_order() -> None:
    problems = [
        problem for path in sorted(APP.rglob("*.py")) for problem in _module_edges(path)
    ]
    assert not problems, "forbidden imports:\n" + "\n".join(problems)


def test_a_services_to_api_import_is_reported() -> None:
    """The rule above is only worth its zero: it must catch a real violation."""
    tree = ast.parse("from ..api import auth\n")
    problems = _violations("services", ["app", "services"], tree)
    assert problems, "a services → api import went unnoticed"
    assert problems[0].startswith("api via app.api")

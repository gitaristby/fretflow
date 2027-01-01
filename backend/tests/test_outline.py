"""`scripts/outline.py`: the symbol outline used to orient in the source tree.

The outline is what a session reads instead of whole files, so the tests pin the
things that make it trustworthy: real signatures with decorators, line numbers
that `read(offset=...)` can be pointed at, no symbols leaking out of comments,
strings or Vue templates, and the `-g` filter.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import outline  # noqa: E402


def texts(symbols: list[outline.Symbol]) -> list[str]:
    return [text for _line, _depth, text in symbols]


PYTHON_SOURCE = '''"""Module."""

import typing

LIMIT: int = 20
OTHER = object()

if typing.TYPE_CHECKING:
    from app.models.track import Track

    def guarded() -> None: ...


class Repo(Base):
    """Doc."""

    TABLE = "repos"

    def load(self, key: str, *, limit: int = 1) -> "Track | None":
        """Doc."""

        def nested() -> None: ...

        return None

    @property
    def size(self) -> int:
        return 1

    class Inner:
        async def run(self) -> None: ...


@lru_cache(maxsize=8)
def build(name: str = "x") -> str:
    return name
'''


def test_python_symbols_keep_signatures_decorators_and_nesting() -> None:
    symbols = outline._python_symbols(PYTHON_SOURCE, Path("sample.py"))
    lines = {text: line for line, _depth, text in symbols}

    assert "LIMIT: int" in lines
    assert "OTHER = ..." in lines
    # Module-level `if TYPE_CHECKING:` still declares callables.
    assert "def guarded() -> None" in texts(symbols)
    # Signatures survive: defaults, keyword-only markers and return types.
    assert "def load(self, key: str, *, limit: int=1) -> 'Track | None'" in texts(
        symbols
    )
    assert "@property def size(self) -> int" in texts(symbols)
    assert "class Repo(Base)" in texts(symbols)
    assert "class Inner" in texts(symbols)
    assert "async def run(self) -> None" in texts(symbols)
    assert "@lru_cache(maxsize=8) def build(name: str='x') -> str" in texts(symbols)
    # Line numbers point at the `def`, not at the decorator.
    assert lines["@lru_cache(maxsize=8) def build(name: str='x') -> str"] == (
        PYTHON_SOURCE.splitlines().index('def build(name: str = "x") -> str:') + 1
    )


def test_python_nesting_depth_follows_the_tree() -> None:
    symbols = outline._python_symbols(PYTHON_SOURCE, Path("sample.py"))
    depths = {text: depth for _line, depth, text in symbols}
    assert depths["class Repo(Base)"] == 0
    assert depths["def load(self, key: str, *, limit: int=1) -> 'Track | None'"] == 1
    assert depths["class Inner"] == 1
    assert depths["async def run(self) -> None"] == 2


def test_python_unparsable_file_reports_one_line() -> None:
    symbols = outline._python_symbols("def broken(:\n", Path("broken.py"))
    assert len(symbols) == 1
    assert symbols[0][2].startswith("# unparsable: SyntaxError")


TS_SOURCE = """// Header comment: function fake() {}
import { defineStore } from "pinia";

export class Store extends Base implements Api {
  method(arg: string): void {}
}

export interface Options<T> {
  value: T;
}

export type Scope = "mine" | "all";
export enum Kind {
  A,
}

export function parse(input: string, limit = 10): void {}

export const loadTracks = (scope: string, page = 1) => scope;
const single = item => item;
const bare = async (item) => item;

export const usePlayerStore = defineStore("player", () => {
  const volume = ref(0);

  function setVolume(next: number) {
    volume.value = next;
  }

  return { setVolume };
});

export const CSRF_HEADER = "X-Requested-With";
export const api = {
  get: () => 1,
};
/* function commented() {} */
const TEMPLATE = `
  // function inString() {}
`;
"""


def test_ts_symbols_cover_declarations_without_noise() -> None:
    symbols = outline._ts_file_symbols(TS_SOURCE, Path("sample.ts"))
    found = texts(symbols)

    assert "class Store extends Base implements Api" in found
    assert "interface Options<T>" in found
    assert "type Scope" in found
    assert "enum Kind" in found
    assert "function parse(input: string, limit = 10)" in found
    assert "const loadTracks = (scope: string, page = 1) =>" in found
    assert "const single = item =>" in found
    assert "const bare = (item) =>" in found
    assert "usePlayerStore = defineStore(" in found
    assert 'const CSRF_HEADER = "X-Requested-With"' in found
    assert "const api = {…}" in found
    # Comments, strings and local refs never become symbols.
    assert not any("fake" in text for text in found)
    assert not any("commented" in text for text in found)
    assert not any("inString" in text for text in found)
    assert not any("volume" in text for text in found)
    # Store members keep their nesting so the reader sees the boundary.
    assert dict((text, depth) for _line, depth, text in symbols)[
        "function setVolume(next: number)"
    ] == (1)


VUE_SOURCE = """<template>
  <button @click="toggle">{{ label }}</button>
  <Foo function ignored() />
</template>

<script setup lang="ts">
import { ref } from "vue";

const active = ref(false);

function toggle() {
  active.value = !active.value;
}
</script>

<style scoped>
.rule {
  color: red;
}
</style>
"""


def test_vue_scans_only_the_script_block_with_real_line_numbers() -> None:
    symbols = outline._ts_file_symbols(VUE_SOURCE, Path("Button.vue"))
    assert texts(symbols) == ["function toggle()"]
    assert symbols[0][0] == VUE_SOURCE.splitlines().index("function toggle() {") + 1


def test_component_props_render_once(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    component = tmp_path / "Card.vue"
    component.write_text(
        '<script setup lang="ts">\n'
        "const props = withDefaults(\n"
        "  defineProps<{\n"
        "    track: Track;\n"
        "  }>(),\n"
        "  { actions: false },\n"
        ");\n"
        "const emit = defineEmits<{ change: [count: number] }>();\n"
        "</script>\n",
        encoding="utf-8",
    )
    assert outline.main([str(component), "-q"]) == 0
    printed = capsys.readouterr().out
    assert "const props = withDefaults(defineProps<…>)" in printed
    assert "const emit = defineEmits<…>" in printed
    # The type parameters of the macro are not reported as a second symbol.
    assert printed.count("defineProps") == 1
    assert len(printed.strip().splitlines()) == 3  # header + two symbols


def test_grep_filter_and_summary(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = tmp_path / "module.py"
    module.write_text(
        "def load() -> None: ...\ndef save() -> None: ...\n", encoding="utf-8"
    )

    assert outline.main([str(module), "--grep", "LOAD"]) == 0
    captured = capsys.readouterr()
    assert "def load() -> None" in captured.out
    assert "def save() -> None" not in captured.out
    assert captured.err == "# 1 files, 1 symbols\n"

    assert outline.main([str(module), "-g", "load", "-q"]) == 0
    assert capsys.readouterr().err == ""

    assert outline.main([str(module), "-g", "missing"]) == 0
    assert capsys.readouterr().out == ""


def test_skipped_directories_and_unknown_path(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text(
        "def kept() -> None: ...\n", encoding="utf-8"
    )
    for skipped in ("node_modules", "dist", "__pycache__"):
        (tmp_path / skipped).mkdir()
        (tmp_path / skipped / "noise.py").write_text(
            "def dropped() -> None: ...\n", encoding="utf-8"
        )
    (tmp_path / "README.md").write_text(
        "def not_code() -> None: ...\n", encoding="utf-8"
    )

    assert outline.main([str(tmp_path), "-q"]) == 0
    printed = capsys.readouterr().out
    assert "def kept() -> None" in printed
    assert "dropped" not in printed
    assert "not_code" not in printed

    with pytest.raises(SystemExit):
        outline.main([str(tmp_path / "absent.py")])

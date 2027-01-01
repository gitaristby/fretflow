"""Params — единственный источник доменов, умолчаний и правил (контракт A)."""

from __future__ import annotations

import pytest

from app.services.generator import core as mg
from app.services.generator.core.forms import resolve_form
from app.services.generator.core.theory import MODE_SUFFIX, MODE_TITLE


def test_defaults_are_the_dataclass():
    """Умолчания GUI/CLI/хаба читаются из `Params`, а не живут копией."""
    defaults = mg.Params.defaults()
    assert defaults["bpm"] == 96
    assert defaults["key"] == "C"
    assert defaults["form"] == "auto"
    assert defaults["n16"] is None
    assert defaults["seed"] == 1


def test_domains_are_the_package_tables():
    """`Params.domains()` — те же списки, что у теории и паттернов."""
    domains = mg.Params.domains()
    assert domains["keys"] == list(mg.KEY_PC)
    assert domains["modes"] == list(mg.MODES)
    assert domains["forms"] == list(mg.FORMS)
    assert domains["bars"] == list(range(mg.BARS_MIN, mg.BARS_MAX + 1, mg.BARS_STEP))
    assert domains["strings"] == sorted(mg.STRING_LO)
    assert domains["seed"] == [mg.SEED_MIN, mg.SEED_MAX]
    assert domains["instruments"] == [inst.key for inst in mg.POOL]


def test_every_mode_has_suffix_and_title():
    """Новый лад без суффикса/подписи ломает имя файла и GUI."""
    assert set(MODE_SUFFIX) == set(MODE_TITLE) == set(mg.MODES)


@pytest.mark.parametrize(
    "kwargs, code, field",
    [
        ({"bpm": mg.BPM_MIN - 1}, "bpm_out_of_range", "bpm"),
        ({"bpm": mg.BPM_MAX + 1}, "bpm_out_of_range", "bpm"),
        ({"bars": 12}, "bars_not_multiple", "bars"),
        ({"form": "aaba", "bars": 8}, "form_bars_mismatch", "form"),
        ({"form": "nope"}, "unknown_form", "form"),
        ({"mode": "locrian"}, "unknown_mode", "mode"),
        ({"key": "H"}, "unknown_key", "key"),
        ({"borrowed": "nope"}, "unknown_borrowed", "borrowed"),
        ({"strings": 7}, "unknown_strings", "strings"),
        ({"n16": 4 * 8 + 1}, "n16_out_of_range", "n16"),
        ({"seed": -1}, "seed_out_of_range", "seed"),
        ({"seed": True}, "seed_out_of_range", "seed"),
        ({"extra_instruments": "flute"}, "not_a_list", "extra_instruments"),
        ({"extra_instruments": ["drums"]}, "unknown_instrument", "extra_instruments"),
        (
            {"extra_instruments": ["flute", "flute"]},
            "duplicate_instrument",
            "extra_instruments",
        ),
    ],
)
def test_validate_rejects_with_a_code(kwargs, code, field):
    """Отказ несёт стабильный `code` и поле: хабу не нужно матчить текст."""
    with pytest.raises(mg.GenerationError) as caught:
        mg.Params(**kwargs).validate()
    assert caught.value.code == code
    assert caught.value.field == field
    assert isinstance(caught.value, ValueError)


def test_validate_accepts_the_defaults():
    assert mg.Params().validate() == mg.Params()


def test_resolved_expands_auto():
    """`auto` нормализуется явно; всё остальное validate уже проверил."""
    resolved = mg.Params(bars=32, form="auto").validate().resolved()
    assert resolved.form == "aaba"


def test_resolve_form_raises_instead_of_substituting():
    """Молчаливая подмена на `aa` прятала бы опечатку в `--form`."""
    assert resolve_form("auto", 2) == "aa"
    assert resolve_form("aaba", 4) == "aaba"
    with pytest.raises(mg.UnknownForm) as caught:
        resolve_form("nope", 4)
    assert caught.value.code == "unknown_form"
    with pytest.raises(mg.FormBarsMismatch):
        resolve_form("aaba", 2)


def test_web_constants_are_generated_from_the_same_domains():
    """Сгенерированный TS не расходится с `Params.domains()` по составу."""
    from pathlib import Path

    ts = (
        Path(__file__).resolve().parents[3]
        / "frontend"
        / "src"
        / "generator"
        / "constants.generated.ts"
    ).read_text(encoding="utf-8")
    for name, key in (
        ("KEYS", "keys"),
        ("MODES", "modes"),
        ("FORMS", "forms"),
        ("BORROWED", "borrowed"),
        ("INSTRUMENTS", "instruments"),
    ):
        values = mg.Params.domains()[key]
        assert f"export const {name} = [" in ts
        for value in values:
            assert f'"{value}"' in ts, f"{name}: нет {value!r}"


def test_file_stem_encodes_the_whole_config():
    """Темп в имя не входит, плотность и borrowed — входят."""
    stem = mg.file_stem("A", "minor", 16, "aa", 3, 42, n16=None, borrowed="auto")
    assert "borrow-auto" in stem and "n16-auto" in stem
    assert "bpm" not in stem
    assert stem.startswith("melody_Am_16b_aa_3str_borrow-auto")

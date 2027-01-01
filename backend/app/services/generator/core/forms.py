"""Форма: набор форм, цикл секций и допустимые длины."""

from __future__ import annotations

from . import errors

FORMS = (
    "auto",
    "aa",
    "aaba",
    "ab",
    "abab",
    "aabc",
    "aa'b",
    "aaba'",
    "rondo",
    "head_solo",
    "aab",
    "abcd",
)
FORM_TITLE = {
    "auto": "авто",
    "aa": "A A",
    "aaba": "A A B A",
    "ab": "A B",
    "abab": "A B A B",
    "aabc": "A A B C",
    "aa'b": "A A' B",
    "aaba'": "A A B A'",
    "rondo": "A B A C A",
    "head_solo": "A A' A",
    "aab": "A A B",
    "abcd": "A B C D",
}

# --------------------------------------------------------------------- форма
# Цикл формы: (материал, роль) на каждую 8-тактовую секцию. Цикл
# повторяется, пока хватает секций, поэтому `aa`/`aaba` принимают любые
# допустимые `bars`, а у новых форм длину проверяет `form_fits()`.
FORM_CYCLES = {
    "aa": [("A", "theme"), ("A", "repeat")],
    "aaba": [("A", "theme"), ("A", "repeat"), ("B", "bridge"), ("A", "repeat")],
    "ab": [("A", "theme"), ("B", "bridge")],
    "abab": [("A", "theme"), ("B", "bridge"), ("A", "repeat"), ("B", "repeat")],
    "aabc": [("A", "theme"), ("A", "repeat"), ("B", "bridge"), ("C", "contrast")],
    "aa'b": [("A", "theme"), ("A'", "variation"), ("B", "bridge")],
    "aaba'": [("A", "theme"), ("A", "repeat"), ("B", "bridge"), ("A'", "variation")],
    "rondo": [
        ("A", "theme"),
        ("B", "bridge"),
        ("A", "repeat"),
        ("C", "contrast"),
        ("A", "repeat"),
    ],
    "head_solo": [("A", "theme"), ("A'", "solo"), ("A", "repeat")],
    "aab": [("A", "theme"), ("A", "repeat"), ("B", "bridge")],
    # Материал создают только три роли (theme/bridge/contrast), поэтому
    # четвёртый материал `abcd` получает роль `contrast`: новый материал —
    # это роль, а не буква, и пятой роли для этого не нужно.
    "abcd": [("A", "theme"), ("B", "bridge"), ("C", "contrast"), ("D", "contrast")],
}

# Подсказки для ValueError/GUI: какие `bars` подходят форме.
FORM_BARS_HINT = {
    "auto": "8, 16, 24, 32, ...",
    "aa": "8, 16, 24, 32, ...",
    "aaba": "32, 64, 96 ...",
    "ab": "16",
    "abab": "32, 64, 96 ...",
    "aabc": "32, 64, 96 ...",
    "aa'b": "24, 48, 72 ...",
    "aaba'": "32, 64, 96 ...",
    "rondo": "40, 80, 120 ...",
    "head_solo": "24, 48, 72 ...",
    "aab": "24, 48, 72 ...",
    "abcd": "32, 64, 96 ...",
}

ROLES = ("theme", "repeat", "variation", "solo", "bridge", "contrast")
FRESH_ROLES = ("theme", "bridge", "contrast")  # создают материал
COPY_ROLES = ("repeat", "variation", "solo")  # нужен готовый материал


def material_key(material):
    """A' — вариация материала A, а не новый материал."""
    return material.rstrip("'")


def form_fits(form, sections):
    """Хватает ли секций для формы (у каждой свой шаг цикла)."""
    if form in ("auto", "aa"):
        return True
    if form == "ab":
        return sections == 2
    step = {
        "aaba": 4,
        "abab": 4,
        "aabc": 4,
        "aaba'": 4,
        "abcd": 4,
        "aa'b": 3,
        "head_solo": 3,
        "aab": 3,
        "rondo": 5,
    }[form]
    return sections >= step and sections % step == 0


def form_bars_hint(form):
    """Человеческая подсказка допустимых длин для формы."""
    return FORM_BARS_HINT.get(form, "кратные 8")


def resolve_form(form, sections):
    """'auto' -> 'aaba' для 32/64 тактов (кратно 4 секциям), иначе 'aa'.

    Явная, но неподходящая форма — ошибка, а не молчаливая подмена на `aa`:
    подмена прятала бы опечатку в `--form` и делала бы имя файла ложью.
    """
    if form == "auto":
        return "aaba" if sections >= 4 and sections % 4 == 0 else "aa"
    if form not in FORMS:
        raise errors.UnknownForm(f"form должно быть из {FORMS}", field="form")
    if not form_fits(form, sections):
        if form == "aaba":
            raise errors.FormBarsMismatch(
                "форма aaba требует bars = 32, 64, 96 ...", field="form"
            )
        raise errors.FormBarsMismatch(
            f"форма {form} требует bars = {form_bars_hint(form)}", field="form"
        )
    return form


def section_plan(form, sections):
    """[(материал, роль)] на каждую 8-тактовую секцию."""
    cycle = FORM_CYCLES["aa" if form == "auto" else form]
    return [cycle[i % len(cycle)] for i in range(sections)]

"""Коды отказов генератора.

Хабу и GUI не нужно матчить русский текст: каждый отказ — экземпляр
:class:`GenerationError` со стабильным ``code``. Сам текст остаётся
пользовательским, поэтому :class:`GenerationError` наследуется от
``ValueError``: старые вызывающие (и тесты) ловят его как раньше.
"""

from __future__ import annotations


class GenerationError(ValueError):
    """Отказ по параметрам: пользовательский текст плюс стабильный код."""

    code = "invalid_params"

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field


class NotInteger(GenerationError):
    """Параметр должен быть целым (``bool`` целым не считается)."""

    code = "not_integer"


class UnknownKey(GenerationError):
    code = "unknown_key"


class UnknownMode(GenerationError):
    code = "unknown_mode"


class UnknownForm(GenerationError):
    code = "unknown_form"


class UnknownStrings(GenerationError):
    code = "unknown_strings"


class UnknownBorrowed(GenerationError):
    code = "unknown_borrowed"


class UnknownInstrument(GenerationError):
    code = "unknown_instrument"


class DuplicateInstrument(GenerationError):
    code = "duplicate_instrument"


class NotAList(GenerationError):
    code = "not_a_list"


class BarsNotMultiple(GenerationError):
    code = "bars_not_multiple"


class FormBarsMismatch(GenerationError):
    code = "form_bars_mismatch"


class BpmOutOfRange(GenerationError):
    code = "bpm_out_of_range"


class SeedOutOfRange(GenerationError):
    code = "seed_out_of_range"


class N16OutOfRange(GenerationError):
    code = "n16_out_of_range"

"""Параметры генерации: единственный источник доменов, умолчаний и правил.

CLI, GUI, веб-форма (через ``scripts/export_ui_constants.py``) и хаб
берут списки значений отсюда, а не держат свои копии. Правила проверки
живут в :meth:`Params.validate`; вызывающие только рендерят
:class:`core.errors.GenerationError`. ``auto`` нормализуется явно
(:meth:`Params.resolved`), всё остальное — ошибка, а не молчаливая подмена.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any

from . import errors
from .forms import FORMS, resolve_form
from .instruments import BY_KEY, POOL
from .theory import KEY_PC, MODES, STRING_LO

BPM_MIN, BPM_MAX = 40, 160

# Форма длиной кратно 8 тактов; хаб ограничивает сверху 64.
BARS_MIN, BARS_MAX, BARS_STEP = 8, 64, 8
# Сколько 16-х в такте — предел для ``n16``.
N16_PER_BAR = 4

# The only definition of the seed range. SQLite stores a signed 64-bit integer
# and `random.Random` ignores the sign, so the useful set is 0..2**63 - 1.
SEED_MIN = 0
SEED_MAX = 2**63 - 1

BORROWED = ("off", "auto")
BARS = tuple(range(BARS_MIN, BARS_MAX + 1, BARS_STEP))


def _is_int(value: Any) -> bool:
    """``bool`` — подкласс ``int``, но параметром-числом он не является."""
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class Params:
    """Один запрос генерации: значения плюс их домены.

    Порядок полей — порядок схемы API и колонок модели в хабе.
    """

    bpm: int = 96
    key: str = "C"
    mode: str = "major"
    form: str = "auto"
    bars: int = BARS_MIN
    strings: int = 4
    borrowed: str = "off"
    n16: int | None = None
    extra_instruments: list[str] | None = None
    seed: int = 1

    def validate(self) -> Params:
        """Проверить типы и домены; вернуть себя для цепочки."""
        if not _is_int(self.bpm):
            raise errors.NotInteger("bpm должно быть целым", field="bpm")
        if not BPM_MIN <= self.bpm <= BPM_MAX:
            raise errors.BpmOutOfRange(
                f"bpm должно быть {BPM_MIN}..{BPM_MAX}", field="bpm"
            )

        if self.key not in KEY_PC:
            raise errors.UnknownKey(f"неизвестная тональность: {self.key}", field="key")
        if self.mode not in MODES:
            raise errors.UnknownMode(f"mode должно быть из {MODES}", field="mode")

        if not _is_int(self.bars):
            raise errors.NotInteger("bars должно быть целым", field="bars")
        if self.bars < BARS_MIN or self.bars % BARS_STEP:
            raise errors.BarsNotMultiple(
                f"bars должно быть кратно {BARS_STEP} "
                f"({', '.join(str(b) for b in BARS[:3])} ...)",
                field="bars",
            )

        # домен формы и совместимость с bars — правило forms.resolve_form():
        # у него та же таблица циклов, что у генератора, и свои коды отказов
        resolve_form(self.form, self.bars // 8)

        if self.strings not in STRING_LO:
            raise errors.UnknownStrings(
                f"strings должно быть из {sorted(STRING_LO)}", field="strings"
            )

        if self.borrowed not in BORROWED:
            raise errors.UnknownBorrowed(
                f"borrowed должно быть из {BORROWED}", field="borrowed"
            )

        if self.n16 is not None:
            if not _is_int(self.n16) or self.n16 < 0:
                raise errors.N16OutOfRange(
                    "n16 должно быть целым >= 0 или None", field="n16"
                )
            if self.n16 > N16_PER_BAR * self.bars:
                raise errors.N16OutOfRange(
                    f"n16 не может превышать {N16_PER_BAR} × bars", field="n16"
                )

        if self.extra_instruments is not None:
            if not isinstance(self.extra_instruments, (list, tuple)):
                raise errors.NotAList(
                    "extra_instruments должно быть списком или None",
                    field="extra_instruments",
                )
            seen: set[str] = set()
            for key in self.extra_instruments:
                if not isinstance(key, str) or key not in BY_KEY:
                    raise errors.UnknownInstrument(
                        f"неизвестный инструмент: {key!r}",
                        field="extra_instruments",
                    )
                if key in seen:
                    raise errors.DuplicateInstrument(
                        f"инструмент повторяется: {key}",
                        field="extra_instruments",
                    )
                seen.add(key)

        if not _is_int(self.seed) or not SEED_MIN <= self.seed <= SEED_MAX:
            raise errors.SeedOutOfRange(
                f"seed должно быть целым {SEED_MIN}..{SEED_MAX}", field="seed"
            )

        return self

    def resolved(self) -> Params:
        """Развернуть ``auto`` в конкретику; прочие домены уже проверены."""
        return replace(
            self,
            form=resolve_form(self.form, self.bars // 8),
        )

    def as_dict(self) -> dict[str, Any]:
        """Поля как dict — для ``**kwargs`` вызова генератора."""
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def defaults(cls) -> dict[str, Any]:
        """Умолчания полей; хаб сверяет с ними свой реестр параметров."""
        return {f.name: f.default for f in fields(cls)}

    @classmethod
    def domains(cls) -> dict[str, Any]:
        """Списки значений для UI: GUI и веб-форма рендерят их как есть."""
        return {
            "bpm": [BPM_MIN, BPM_MAX],
            "bars": list(BARS),
            "keys": list(KEY_PC),
            "modes": list(MODES),
            "forms": list(FORMS),
            "strings": sorted(STRING_LO),
            "borrowed": list(BORROWED),
            "n16_per_bar": N16_PER_BAR,
            "instruments": [inst.key for inst in POOL],
            "seed": [SEED_MIN, SEED_MAX],
        }


__all__ = [
    "BARS",
    "BARS_MAX",
    "BARS_MIN",
    "BARS_STEP",
    "BORROWED",
    "BPM_MAX",
    "BPM_MIN",
    "N16_PER_BAR",
    "Params",
    "SEED_MAX",
    "SEED_MIN",
]

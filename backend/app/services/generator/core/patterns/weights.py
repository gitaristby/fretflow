"""Веса выбора ноты и инвариант статических данных."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ScoringWeights:
    """Веса выбора ноты: «характер» музыки, который можно настроить и сравнить.

    Раньше это были числа в теле `pitch.choose_deg()`; в датаклассе их можно
    передать в `choose_deg(..., weights=...)`, сравнить A/B и объяснить в
    отчёте, не читая функцию.
    """

    target: float = 1.10  # держим контур
    smooth: float = 0.95  # плавность к предыдущей ноте
    chord_strong: float = 3.0  # аккордовый тон на сильной доле
    chord_weak: float = 1.4  # аккордовый тон на слабой
    off_strong: float = 3.2  # штраф неаккордового тона на сильной
    off_weak: float = 0.35  # штраф неаккордового тона на слабой
    alt_16: float = 1.2  # штраф хроматики в 16-х
    alt_long: float = 0.6  # хроматика на длинной ноте
    tendency: float = 1.10  # свободная b6/7 вне аккорда; столько же за
    # разрешение b6 -> 5 и 7 -> 1 (гарм. лады)
    repeat: float = 4.2  # штраф повтора предыдущей ноты
    repeat_16: float = 3.0  # повтор в 16-х — почти запрет
    repeat_3: float = 2.5  # штраф третьего раза подряд
    direction: float = 0.45  # продолжение движения
    against: float = -0.15  # смена направления


# Профиль по умолчанию: единственный, который использует генератор.
WEIGHTS = ScoringWeights()


def _require(condition, message):
    """Инвариант статических данных: живёт и под `python -O`.

    ``assert`` исчезает с оптимизацией, а эти проверки — часть формата:
    синтаксическая ошибка в пулах должна падать, а не молча играть.
    """
    if not condition:
        raise RuntimeError(message)

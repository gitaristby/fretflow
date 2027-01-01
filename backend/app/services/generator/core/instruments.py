"""Пул инструментов аккомпанемента: GM-программы, ключи и семейства.

Чистые данные без `mido` и файловой системы: им пользуются генератор,
пресеты производного банка и локализация интерфейса.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    """Инструмент пула: канонический ключ, программа GM, имя и семейство."""

    key: str
    program: int
    name: str
    family: str


POOL: tuple[Instrument, ...] = (
    Instrument("piano", 0, "Acoustic Grand Piano", "keys"),
    Instrument("steel_guitar", 25, "Acoustic Guitar (steel)", "guitar"),
    Instrument("nylon_guitar", 24, "Acoustic Guitar (nylon)", "guitar"),
    Instrument("clean_guitar", 27, "Electric Guitar (clean)", "guitar"),
    Instrument("electric_piano", 4, "Electric Piano 1", "keys"),
    Instrument("finger_bass", 33, "Electric Bass (finger)", "bass"),
    Instrument("violin", 40, "Violin", "strings"),
    Instrument("cello", 42, "Cello", "strings"),
    Instrument("pizzicato", 45, "Pizzicato Strings", "strings"),
    Instrument("strings", 48, "String Ensemble 1", "strings"),
    Instrument("flute", 73, "Flute", "winds"),
    Instrument("clarinet", 71, "Clarinet", "winds"),
    Instrument("tenor_sax", 66, "Tenor Sax", "winds"),
    Instrument("trumpet", 56, "Trumpet", "winds"),
)
BY_KEY: dict[str, Instrument] = {inst.key: inst for inst in POOL}


def instrument(key: str) -> Instrument:
    """Инструмент пула по каноническому ключу."""
    return BY_KEY[key]


def canonical_keys(keys) -> tuple[str, ...]:
    """Deduplicate and order pool keys by their canonical POOL order."""
    chosen = set(keys)
    return tuple(inst.key for inst in POOL if inst.key in chosen)


__all__ = ["Instrument", "POOL", "BY_KEY", "instrument", "canonical_keys"]

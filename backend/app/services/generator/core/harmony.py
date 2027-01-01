"""Питч-классы, аккорды и ладовая гармония.

Единица гармонии здесь — :class:`Chord` (основание + вид), а не номер
ступени лада. Это развязывает гармонию и мелодию:

* аккорд можно построить от любого питч-класса и любым составом
  (``maj``, ``min``, ``dim``, ``aug``, ``7``, ``maj7``, ``m7``, ``sus4``, ``5``);
* в миноре появляется мажорная доминанта (V/VII♯) и вторичные доминанты
  (V/vi, V/IV, V/V);
* проверка «нота входит в аккорд» считается в полутонах, а не по
  ``(deg - chord) % 7``, поэтому альтерации больше не запрещены.

Диатонические аккорды по-прежнему строятся из ступеней лада
(:func:`diatonic_chord`), поэтому мажорный вывод не меняется.
"""

from __future__ import annotations

from dataclasses import dataclass

from .theory import FLAT_NAMES, NAMES, key_prefers_flats, midi_of_deg, scale_of

INTERVALS = {
    "maj": [0, 4, 7],
    "min": [0, 3, 7],
    "dim": [0, 3, 6],
    "aug": [0, 4, 8],
    "7": [0, 4, 7, 10],
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
    "sus4": [0, 5, 7],
    "5": [0, 7],
}
CHORD_KINDS = list(INTERVALS)
CHORD_SUFFIX = {
    "maj": "",
    "min": "m",
    "dim": "dim",
    "aug": "aug",
    "7": "7",
    "maj7": "maj7",
    "m7": "m7",
    "sus4": "sus4",
    "5": "5",
}
# трезвучия: по составу определяем вид диатонического аккорда
_TRIADS = {tuple(v): k for k, v in INTERVALS.items() if len(v) == 3}


@dataclass(frozen=True)
class Chord:
    """Аккорд: питч-класс основания + вид (см. INTERVALS)."""

    root_pc: int
    kind: str = "maj"

    def __post_init__(self):
        if self.kind not in INTERVALS:
            raise ValueError(
                f"неизвестный вид аккорда: {self.kind}; ожидалось {CHORD_KINDS}"
            )
        if not 0 <= self.root_pc < 12:
            raise ValueError(f"root_pc должно быть 0..11, а не {self.root_pc}")

    def intervals(self):
        """Полутоны от основания аккорда."""
        return list(INTERVALS[self.kind])

    def pcs(self):
        """Множество питч-классов аккорда (0..11)."""
        return frozenset((self.root_pc + i) % 12 for i in INTERVALS[self.kind])

    def __str__(self):  # pragma: no cover
        return f"Chord({self.root_pc}, {self.kind})"


def chord_symbol(chord: Chord, *, key: str = "C", mode: str = "major") -> str:
    """Human-readable chord symbol, e.g. `C`, `Am7`, `F#dim`.

    Root spelling follows the key signature: flat keys write `Bb`, sharp keys
    write `A#`.
    """
    names = FLAT_NAMES if key_prefers_flats(key, mode) else NAMES
    return names[chord.root_pc] + CHORD_SUFFIX[chord.kind]


def scale_pcs(root: int, mode: str = "major"):
    """Питч-классы лада."""
    return frozenset((root + s) % 12 for s in scale_of(mode))


def degree_pc(root: int, mode: str, deg: int) -> int:
    """Питч-класс ступени ``deg`` (ступени за пределами октавы работают)."""
    return midi_of_deg(deg, root, mode) % 12


def diatonic_chord(root: int, mode: str, deg: int) -> Chord:
    """Трезвие на ступени лада — ровно ``(deg, deg+2, deg+4)`` по составу."""
    pcs = [degree_pc(root, mode, deg + k) for k in (0, 2, 4)]
    ivs = tuple((pc - pcs[0]) % 12 for pc in pcs)
    return Chord(pcs[0], _TRIADS.get(ivs, "maj"))


def chord_of(root: int, mode: str, spec) -> Chord:
    """Спека гармонии -> :class:`Chord`.

    Спека — это ``Chord``, номер ступени (диатоника) или кортеж
    ``(ступень, вид)`` / ``(ступень, вид, альтерация_основания)``.
    ``вид = None`` означает «диатонический аккорд на этой ступени».
    """
    if isinstance(spec, Chord):
        return spec
    if isinstance(spec, int):
        return diatonic_chord(root, mode, spec)
    deg = spec[0]
    kind = spec[1] if len(spec) > 1 else None
    if kind is None:
        return diatonic_chord(root, mode, deg)
    pc = degree_pc(root, mode, deg)
    if len(spec) > 2 and spec[2]:
        pc = (pc + spec[2]) % 12
    return Chord(pc, kind)


def spec_degree(spec) -> int:
    """Номер ступени из спеки гармонии (для фильтров пулов)."""
    if isinstance(spec, Chord):
        raise TypeError("у Chord нет ступени лада")
    return spec if isinstance(spec, int) else spec[0]


def is_chord_pc(pc: int, chord: Chord) -> bool:
    """Питч-класс входит в аккорд."""
    return pc % 12 in chord.pcs()


def nearest_pc_step(pc: int, chord: Chord):
    """Ближайший хроматический шаг к тону аккорда: +1/+2/-1/-2 или None."""
    best = None
    for step in (1, -1, 2, -2):
        if (pc + step) % 12 in chord.pcs() and (best is None or abs(step) < abs(best)):
            best = step
    return best

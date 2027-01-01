"""Вступление и финал: рамка формы, фигуры и затакт вступления."""

from __future__ import annotations

from itertools import pairwise

from ..tuning import INTRO_PICKUP_CHANCE
from .weights import _require


# Вступление и финал — рамка вокруг формы: их такты не входят в `bars`.
INTRO_BARS = 2  # такты вступления: два такта по два аккорда
OUTRO_BARS = 2  # такты финала: каденция + задержание тоники

# Фигура вступления: ступень на каждый из трёх первых полутактов; четвёртый
# — всегда доминанта к первой доле темы (`intro.intro_chords()`), иначе
# вступление спорило бы с тем, чем начинается тема.
#   classic — I–vi–IV–V: как вступление звучало до вариантов;
#   pedal   — I–I–IV–V: тоника держится педалью, вход темы на смене;
#   plagal  — I–IV–I–V: плагальный оборот, самый мягкий вход;
#   descent — I–iii–IV–V (в миноре i–bIII–iv–V): ход по терциям вниз;
#   strong  — I–IV–V/V–V: вторичная доминанта, самый настойчивый вход;
#   modal   — i–bVII–iv–V: краска дорийского, миксолидийского, фригийского;
#   bright  — I–vi–II–V: мажорная II вместо IV (лидийская краска);
#   terrace — I–iii–vi–V: терции по ладу вверх, мягкая секвенция.
INTRO_SHAPES = {
    "classic": (0, 5, 3),
    "pedal": (0, 0, 3),
    "plagal": (0, 3, 0),
    "descent": (0, 2, 3),
    "strong": (0, 3, 1),
    "modal": (0, 6, 3),
    "bright": (0, 5, 1),
    "terrace": (0, 2, 5),
}
# Веса по ладу: фигура, у которой ступень в этом ладу даёт не трезвучие
# (уменьшённое, увеличенное или сложенное из секунд), в веса не попадает —
# вступление не должно начинаться с аккорда, которого лад не даёт. В миноре
# логична i–bVII, в мажоре — I–IV–V/V, в лидийском — мажорная II (все фигуры
# с IV там упираются в #iv°).
INTRO_WEIGHTS = {
    "major": {"classic": 4, "pedal": 2, "plagal": 2, "descent": 3, "strong": 3},
    "minor": {"classic": 3, "pedal": 2, "plagal": 2, "descent": 3, "modal": 4},
    "harmonic_minor": {"classic": 4, "pedal": 3, "plagal": 3},
    "harmonic_major": {"pedal": 3, "plagal": 3, "descent": 3},
    "dorian": {"pedal": 2, "plagal": 2, "descent": 3, "strong": 2, "modal": 4},
    "phrygian": {"classic": 3, "pedal": 3, "plagal": 2, "descent": 2, "modal": 4},
    "lydian": {"bright": 4, "terrace": 3, "strong": 2},
    "mixolydian": {"classic": 4, "pedal": 2, "plagal": 2, "strong": 3, "modal": 3},
}
# Затакт гитары во вступлении: редкая краска, а не замена аккомпанемента.
# Мотив — пары (позиция в такте, длительность) в 16-х, только последний
# полутакт второго такта вступления (8…16): затакт не добавляет тактов и
# заканчивается до первой доли темы. Высоты даёт `intro._pickup_notes()`.
# Позиции и длительности — в 1/48 такта, как и у мелодии (позиции внутри
# второго такта: 24…48).
INTRO_PICKUP = (
    ((24, 6), (30, 6)),  # две восьмых по доминанте
    ((36, 12),),  # четверть на 4-й доле
    ((24, 12), (42, 6)),  # четверть + короткая восьмая в конце
)
_require(
    all(len(shape) == 3 and shape[0] == 0 for shape in INTRO_SHAPES.values()),
    "фигура вступления не из трёх полутактов от тоники",
)
_require(
    all(0 <= deg < 7 for shape in INTRO_SHAPES.values() for deg in shape),
    "фигура вступления: ступень вне лада",
)
_require(
    all(set(weights) <= set(INTRO_SHAPES) for weights in INTRO_WEIGHTS.values()),
    "веса вступления ссылаются на незнакомую фигуру",
)
_require(
    all(all(w > 0 for w in weights.values()) for weights in INTRO_WEIGHTS.values()),
    "веса вступления: неположительный вес",
)
_require(len(INTRO_PICKUP) >= 3, "затакт вступления: слишком мало мотивов")
_require(
    all(
        motif and all(dur > 0 and pos >= 24 and pos + dur <= 48 for pos, dur in motif)
        for motif in INTRO_PICKUP
    ),
    "затакт вступления: мотив вне последнего полутакта",
)
_require(
    all(all(a[0] + a[1] <= b[0] for a, b in pairwise(motif)) for motif in INTRO_PICKUP),
    "затакт вступления: мотив не отсортирован или наложения",
)
_require(0 < INTRO_PICKUP_CHANCE < 1, "затакт вступления: шанс вне (0, 1)")

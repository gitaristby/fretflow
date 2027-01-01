"""Вступление: два такта, которые вводят тональность и подводят к теме.

Вступление — рамка, а не параметр: его такты не входят в `bars`, а аккорды
идут в `prog` перед формой. Гитара, как правило, молчит — тему начинает она,
— а аккомпанемент вступает на втором такте. Редкое исключение —
затакт (`INTRO_PICKUP`, шанс `INTRO_PICKUP_CHANCE`): один-два звука по
доминанте в последнем полутакте, чтобы тема началась «с разбега».

Форма вступления — не одна на всех: `resolve_intro()` выбирает из
`patterns.INTRO_WEIGHTS` фигуру аккордов и пару фактур пианино. Как и `outro.resolve_outro()`, это музыкальная настройка, а не
параметр: у варианта свой поток байесов, поэтому вступление не сдвигает
броски мелодии и воспроизводится по `seed`.
"""

from __future__ import annotations

from dataclasses import dataclass

from .harmony import Chord, chord_of, degree_pc, diatonic_chord
from .patterns import (
    CADENCE,
    INTRO_BARS,
    INTRO_PICKUP,
    INTRO_SHAPES,
    INTRO_WEIGHTS,
    PIANO_INTROS,
)
from .theory import BAR_S48, MEL_HI, MEL_LO, MODES
from .tuning import get_tuning

# Полутоны трезвучий: всё остальное (увеличенное, уменьшённое, стопка
# секунд) во вступление не годится.
_TRIAD_KIND = {(0, 4, 7): "maj", (0, 3, 7): "min"}
# Чем заменить «неудобную» ступень фигуры: сначала субдоминанта и медианта,
# затем остальные ступени лада.
_FALLBACK_DEGS = (3, 2, 5, 1, 6, 0)


@dataclass(frozen=True)
class Intro:
    """Вариант вступления: фигура и фактура пианино и затакт.

    ``pickup`` — мотив затакта из ``INTRO_PICKUP`` или ``None``: затакт
    есть не всегда, и это часть варианта, а не параметр.
    """

    shape: str
    figures: tuple
    pickup: tuple | None = None


def _triad(root, mode, deg):
    """Трезвучие на ступени лада или ``None``, если по ступеням выходит не оно.

    ``diatonic_chord()`` на гармонических ладах даёт увеличенное или
    уменьшённое трезвучие, но молча называет его ``maj``/``min``: для
    вступления нужен аккорд, который действительно звучит как трезвучие.
    """
    pcs = [degree_pc(root, mode, deg + k) for k in (0, 2, 4)]
    ivs = (0, (pcs[1] - pcs[0]) % 12, (pcs[2] - pcs[0]) % 12)
    kind = _TRIAD_KIND.get(ivs)
    return None if kind is None else Chord(pcs[0], kind)


# ступени, к которым вступление подводит доминантой: только настоящие
# трезвучия. У уменьшённого/увеличенного аккорда (ii°/vii° в гармонических
# ладах, bVI+ в гармоническом мажоре) своей доминанты нет — V от него уводит
# в лад, где диатоника запроса уже не звучит.
SECONDARY_TARGETS = ("maj", "min")


def _approach_chord(root, mode, first_chord):
    """Аккорд последнего полутакта вступления: доминанта к первой доле темы.

    Если тема начинается не с тоники, вступление подводит к ней вторичной
    доминантой (V от первой доли). Подводка имеет смысл только к настоящему
    трезвучию: в гармоническом мажоре тема может начать с bVI, а это
    увеличенное Ab–C–E — «доминанта» к нему (Eb major) уводит в лад,
    которого в запросе нет, и с диатонической мелодией спорит. В этом
    случае остаётся доминанта лада (`CADENCE[mode]['half']`).
    """
    dom = chord_of(root, mode, CADENCE[mode]["half"])
    if first_chord is None:
        return dom
    tonic = diatonic_chord(root, mode, 0)
    if first_chord.root_pc in tonic.pcs():
        return dom
    if first_chord.kind not in SECONDARY_TARGETS:
        return dom
    return Chord((first_chord.root_pc + 7) % 12, "maj")


def _half_chord(root, mode, deg, prev):
    """Аккорд полутакта: ступень фигуры или ближайшая удобная замена.

    Повтор ступени — это педаль (`pedal`), а не ошибка: фигура возвращает
    свой аккорд, даже если он совпал с предыдущим. Замена ищется только
    тогда, когда по ступеням выходит не трезвучие, и не повторяет уже
    отзвучавший аккорд.
    """
    chord = _triad(root, mode, deg)
    if chord is not None:
        return chord
    for cand in _FALLBACK_DEGS:
        chord = _triad(root, mode, cand)
        if chord is not None and chord != prev:
            return chord
    return diatonic_chord(root, mode, 0)


def resolve_intro(mode, rng):
    """Вариант вступления для лада из потока бросков.

    Веса по ладу (`INTRO_WEIGHTS`), фактура — равномерно: фигура
    отвечает за гармонию, она за «характер» вступления. Затакт выпадает с
    общим для всех ладов шансом `INTRO_PICKUP_CHANCE`, мотив — равномерно.
    Бросок — из своего потока ``rng_for(seed, 'intro')``, поэтому выбор не
    влияет на порядок бросков в мелодии и пианино.
    """
    if mode not in INTRO_WEIGHTS:
        raise ValueError(f"mode должно быть из {MODES}")
    table = INTRO_WEIGHTS[mode]
    names = list(table)
    shape = rng.choices(names, weights=[table[n] for n in names])[0]
    # Оба броска делаются всегда (ловушка 5): включённый затакт не должен
    # менять порядок байесов для остальных решений вступления.
    has_pickup = rng.random() < get_tuning().intro_pickup_chance
    motif = rng.choice(INTRO_PICKUP)
    return Intro(
        shape=shape,
        figures=rng.choice(PIANO_INTROS),
        pickup=motif if has_pickup else None,
    )


def intro_chords(root, mode, first_chord=None, shape=None):
    """Четыре аккорда вступления по полутактам.

    Фигура (``INTRO_SHAPES``, по умолчанию ``classic``) задаёт три первых
    полутакта. Последний — доминанта к первой доле темы: ``CADENCE[mode]
    ['half']`` (в миноре мажорная V, во фригийском низкая II). Если тема
    начинается не с тоники (пулы прогрессий это позволяют), последний
    полутакт становится доминантой первой доли темы — ``V`` от неё, как у
    вторичной доминанты.
    """
    if mode not in INTRO_WEIGHTS:
        raise ValueError(f"mode должно быть из {MODES}")
    degs = INTRO_SHAPES[shape or "classic"]
    tonic = diatonic_chord(root, mode, 0)
    chords = [tonic]
    for deg in degs[1:]:
        chords.append(_half_chord(root, mode, deg, chords[-1]))
    chords.append(_approach_chord(root, mode, first_chord))
    return chords


def _pickup_notes(root, chord, first_chord, motif, lo, hi):
    """Затакт: арпеджио последнего аккорда вступления.

    Высоты — только тоны аккорда, который реально звучит в последнем
    полутакте (``chord``), а не доминанты лада: когда тема начинается не с
    тоники, вступление подводит к ней вторичной доминантой, и затакт обязан
    следовать за ней, иначе гитара спорит с пианино. В диапазоне струн
    запроса: сначала тоны ниже тоники первого аккорда темы — тогда затакт
    разрешается вверх, в первую долю. Позиции мотива даны внутри второго
    такта (24…48), здесь они пересчитываются в координаты вступления
    (`0…2 * BAR_S48`).
    """
    lo = MEL_LO if lo is None else lo
    hi = MEL_HI if hi is None else hi
    pool = [m for m in range(lo, hi + 1) if m % 12 in chord.pcs()]
    if not pool:
        return []
    target_pc = first_chord.root_pc if first_chord is not None else root % 12
    mid = (lo + hi) // 2
    tonics = [m for m in range(lo, hi + 1) if m % 12 == target_pc]
    anchor = min(tonics, key=lambda m: (abs(m - mid), -m)) if tonics else mid
    below = [m for m in pool if m < anchor]
    # мало тонов под тоникой — берём нижний отрезок доминанты по порядку
    line = below[-len(motif) :] if len(below) >= len(motif) else pool[: len(motif)]
    while len(line) < len(motif):  # узкий диапазон: повтор тона
        line.append(line[-1])
    return [(line[i], dur, BAR_S48 + pos) for i, (pos, dur) in enumerate(motif)]


def gen_intro(root, mode, first_chord=None, shape=None, pickup=None, lo=None, hi=None):
    """Такты вступления -> ``(notes, prog)``.

    ``notes`` пустой, когда затакта нет: гитарная тема начинается с формы.
    Если ``pickup`` задан (мотив из ``INTRO_PICKUP``), гитара играет его в
    последнем полутакте второго такта — позиции уже в координатах
    вступления (``(midi, dur48, pos48)``, как у ``section.gen_melody``), а
    высоты берутся из аккорда, который там звучит (``prog[-1]``).
    ``lo``/``hi`` — диапазон струн запроса в MIDI (``None`` — ``MEL_LO`` и
    ``MEL_HI``). ``prog`` содержит по аккорду на полутакт — ровно
    ``2 * INTRO_BARS`` записей, как и у формы. ``first_chord`` — первая
    доля формы: к ней подводит последний полутакт, ``shape`` — фигура из
    ``INTRO_SHAPES`` (``None`` — ``classic``).
    """
    prog = intro_chords(root, mode, first_chord, shape)
    if len(prog) != 2 * INTRO_BARS:
        raise RuntimeError("вступление не равно INTRO_BARS")
    notes = _pickup_notes(root, prog[-1], first_chord, pickup, lo, hi) if pickup else []
    return notes, prog


__all__ = ["Intro", "gen_intro", "intro_chords", "resolve_intro"]

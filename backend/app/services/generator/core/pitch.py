"""Высота ноты и выбор ступени.

Pitch — ступень лада плюс альтерация; здесь же расстояния, кандидаты,
софтмакс и веса выбора ноты.
"""

from __future__ import annotations

import math
import random
from typing import NamedTuple

from .harmony import is_chord_pc, scale_pcs
from .patterns import WEIGHTS
from .theory import midi_of_deg, tendencies


# --------------------------------------------------------------- высота ноты
class Pitch(NamedTuple):
    """Ступень лада + полутоновая альтерация (0 — чистая ступень).

    Диатоника всегда ``alt == 0`` — в этом случае все расстояния считаются
    в ступенях, ровно как до перехода на питч-классы. Это и держит мажорный
    вывод побайтово тем же.
    """

    deg: int
    alt: int = 0


def as_pitch(x) -> Pitch:
    return x if isinstance(x, Pitch) else Pitch(x, 0)


def midi_of_pitch(p: Pitch, root: int, mode: str = "major") -> int:
    return midi_of_deg(p.deg, root, mode) + p.alt


def pitch_pos(p: Pitch) -> float:
    """Непрерывная «позиция» для контура: альтерация сдвигает на полшага."""
    return p.deg + 0.5 * p.alt


def pitch_dist(a: Pitch, b: Pitch, root: int, mode: str = "major") -> int:
    """Знаковое расстояние: ступени для диатоники, полутоны при альтерации."""
    if a.alt == 0 and b.alt == 0:
        return a.deg - b.deg
    return midi_of_pitch(a, root, mode) - midi_of_pitch(b, root, mode)


def in_range(p: Pitch, lo: int, hi: int, root: int, mode: str) -> bool:
    if not (lo <= p.deg <= hi):
        return False
    return (
        midi_of_deg(lo, root, mode)
        <= midi_of_pitch(p, root, mode)
        <= midi_of_deg(hi, root, mode)
    )


def pitch_from_midi(
    m: int, root: int, mode: str = "major", lo: int = -7, hi: int = 28
) -> Pitch:
    """MIDI -> (ступень, альтерация) в окрестности lo..hi."""
    d_lo, d_hi = lo - 2, hi + 2
    for d in range(d_lo, d_hi + 1):
        if midi_of_deg(d, root, mode) == m:
            return Pitch(d, 0)
    best = None
    for d in range(d_lo, d_hi + 1):
        diff = m - midi_of_deg(d, root, mode)
        if 0 < abs(diff) <= 2 and (best is None or abs(diff) < abs(best[0])):
            best = (diff, d)
    if best is not None:
        return Pitch(best[1], best[0])
    return Pitch(d_lo, 0)


SEQ_LEAP = 4  # максимальный стык темы и её секвенции, ступени
SEQ_LEAP_MIDI = 7  # то же в полутонах, когда в ход попала альтерация


def leap_limit(a: Pitch, b: Pitch, base: int) -> int:
    """Предел скачка: ступени для диатоники, полутоны при альтерации."""
    if a.alt == 0 and b.alt == 0:
        return base
    return SEQ_LEAP_MIDI


# ------------------------------------------------------------------ выбор нот
def softmax_pick(rng: random.Random, items, scores, temp):
    mx = max(scores)
    ws = [math.exp((s - mx) / max(temp, 1e-6)) for s in scores]
    total = sum(ws)
    r = rng.random() * total
    acc = 0.0
    for it, w in zip(items, ws, strict=True):
        acc += w
        if r <= acc:
            return it
    return items[-1]


def chromatic_candidates(chord, root, mode, lo, hi, prev_deg, span):
    """Ноты аккорда вне лада (например VII♯ в минорной доминанте).

    Возвращаются только там, где гармония сама хроматична, поэтому чисто
    диатонический мажор их не видит и остаётся байт-в-байт прежним.
    """
    extra = chord.pcs() - scale_pcs(root, mode)
    if not extra:
        return []
    m_lo, m_hi = midi_of_deg(lo, root, mode), midi_of_deg(hi, root, mode)
    found = {}
    for d in range(max(lo, prev_deg - span - 2), min(hi, prev_deg + span + 2) + 1):
        base = midi_of_deg(d, root, mode)
        for alt in (1, -1):
            m = base + alt
            if m_lo <= m <= m_hi and m % 12 in extra:
                found.setdefault(m, Pitch(d, alt))
    return list(found.values())


def choose_deg(
    rng,
    cands,
    prev: Pitch | None,
    prev2: Pitch | None,
    last_dir,
    target,
    chord,
    strong,
    dur,
    temp,
    root=48,
    mode="major",
    weights=None,
):
    """Взвешенный выбор ступени; ``weights`` — профиль `ScoringWeights`.

    В гармонических ладах (см. :data:`theory.TENDENCIES`) действует ещё одно
    правило: b6 и натуральная 7 — вводные тоны, а не свободные ступени.
    Вне аккорда такая нота штрафуется (`tendency`), а приход в неё с
    разрешения — поощряется: ухо ждёт b6 -> 5 и 7 -> 1, а не b6 над
    тоникой или доминантой (та самая «фальшивая нота» в гармоническом
    мажоре). В остальных ладах таблица пустая и счёт не меняется.

    ``prev``/``prev2`` — предыдущая и позапрошлая ступени; ``None`` значит
    «первой ноты ещё нет»: тогда плавность, направление и повторы не с чем
    сравнивать, а контур, аккорд и тенденции работают как обычно.
    """
    w = WEIGHTS if weights is None else weights
    tend = tendencies(root, mode)
    prev_pc = None if prev is None else midi_of_pitch(prev, root, mode) % 12
    prev_pull = None if prev_pc is None else tend.get(prev_pc)
    # Разрешение вводного тона (b6 -> 5, 7 -> 1); None — разрешать некуда.
    resolve_pc = (
        None if prev_pc is None or prev_pull is None else (prev_pc + prev_pull) % 12
    )
    scores = []
    for p in cands:
        pc = midi_of_pitch(p, root, mode) % 12
        s = 0.0
        s -= w.target * abs(pitch_pos(p) - target)  # держим контур
        # Шаг нужен и плавности, и направлению: без `prev` его нет.
        step = 0 if prev is None else pitch_dist(p, prev, root, mode)
        s -= w.smooth * abs(step)  # плавность
        if is_chord_pc(pc, chord):
            s += w.chord_strong if strong else w.chord_weak
        else:
            s -= w.off_strong if strong else w.off_weak
            if pc in tend:
                # 16-я — проходящая, а четверть и длиннее — выдержанная:
                # свободная b6 на ней и есть «фальшивая нота»
                s -= w.tendency if dur == 3 else 2 * w.tendency
        if p.alt:
            # хроматика — краска/проходящая: мягче, чем бонус аккордового тона
            s -= w.alt_16 if dur == 3 else w.alt_long
        if p == prev:
            s -= w.repeat
            if dur == 3:  # повтор в 16-х — почти запрет
                s -= w.repeat_16
        if prev2 is not None and p == prev and p == prev2:
            s -= w.repeat_3
        if last_dir and prev is not None and p != prev:
            s += w.direction if step * last_dir > 0 else w.against
        if resolve_pc is not None and p != prev and pc == resolve_pc:
            s += w.tendency  # разрешение b6 -> 5, 7 -> 1
        scores.append(s)
    return softmax_pick(rng, cands, scores, temp)

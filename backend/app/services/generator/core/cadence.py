"""Каденции: выбор типа, подгонка последней ноты, хроматический тон."""

from __future__ import annotations

from .harmony import chord_of, scale_pcs
from .patterns import (
    CADENCE,
    CADENCE_PREV,
    CADENCE_REPLIES,
    CADENCE_WEIGHTS,
)
from .pitch import (
    Pitch,
    as_pitch,
    midi_of_pitch,
    pitch_dist,
    pitch_from_midi,
)
from .theory import BAR_S48, midi_of_deg


def cadence_for(index, sections, role, close, rng):
    """Тип каденции секции: тема спрашивает, повтор/середина отвечают.

    Новые виды (`modal`/`backdoor`) — краска именно ответа: только
    повторная секция и только по весам `CADENCE_WEIGHTS` (доля 15–20 %),
    чтобы они не вытесняли `plagal` и `deceptive`. Последняя секция
    всегда закрывается известным ходом: `open` при `close=True` (финал
    разрешает её в тонику), `authentic` — для внутренних вызовов.
    """
    if index == sections - 1:
        return "open" if close else "authentic"
    if role in ("theme", "bridge", "contrast", "variation", "solo"):
        return "half"
    weights = [CADENCE_WEIGHTS[kind] for kind in CADENCE_REPLIES]
    return rng.choices(CADENCE_REPLIES, weights=weights, k=1)[0]


def snap_last(notes, cad_kind, root, lo, hi, mode="major", next_deg=None):
    """Последнюю ноту — в цель каденции; длительность и позиция не меняются.

    authentic/plagal -> ближайшая тоника, остальные -> ближайший тон
    аккорда каденции (CADENCE; у open это V — дальше разрешает финал).
    Цели теперь в питч-классах, поэтому в миноре сюда попадает VII♯.
    У backdoor цель — bVII: секция кончается «не туда», а разрешение
    приходит с началом следующей фразы (его учитывает ``next_deg``).
    """
    if not notes or not cad_kind:
        return notes
    if cad_kind in ("authentic", "plagal"):
        targets = [Pitch(d, 0) for d in range(lo, hi + 1) if d % 7 == 0]
    else:
        chord = chord_of(root, mode, CADENCE[mode][cad_kind])
        m_lo, m_hi = midi_of_deg(lo, root, mode), midi_of_deg(hi, root, mode)
        targets = [
            pitch_from_midi(m, root, mode, lo, hi)
            for m in range(m_lo, m_hi + 1)
            if m % 12 in chord.pcs()
        ]
    if not targets:
        return notes
    last = as_pitch(notes[-1][3])
    if next_deg is None:
        near = min(
            targets,
            key=lambda p: (
                abs(pitch_dist(p, last, root, mode)),
                -midi_of_pitch(p, root, mode),
            ),
        )
    else:
        nxt = as_pitch(next_deg)
        # из трёх ближайших к последней ноте целей берём ту, что ближе
        # к началу следующей фразы: подъём и спад делятся на два шага
        nearest = sorted(
            targets,
            key=lambda p: (
                abs(pitch_dist(p, last, root, mode)),
                -midi_of_pitch(p, root, mode),
            ),
        )[:3]
        near = min(
            nearest,
            key=lambda p: (
                abs(pitch_dist(p, nxt, root, mode)),
                abs(pitch_dist(p, last, root, mode)),
                -midi_of_pitch(p, root, mode),
            ),
        )
    _m, dur, pos, _ = notes[-1]
    return [*notes[:-1], (midi_of_pitch(near, root, mode), dur, pos, near)]


def cadence_specs(mode, cad_kind):
    """Аккорд 8-го такта каденции и (если нужен) её аккорд в 7-м такте."""
    return CADENCE[mode][cad_kind], CADENCE_PREV.get(cad_kind)


def enforce_chromatic_color(notes, prog, root, mode, lo, hi):
    """Гарантировать, что хроматический тон аккорда звучит на сильной доле.

    Нужно для минорной доминанты: аккорд V может быть выбран, но мелодия
    по мягким весам не обязана взять именно VII♯. Правило ничего не делает
    для диатонических аккордов, поэтому мажор не затрагивает. Окно —
    полутакт: иначе нота первой половины «закрывала» бы хроматику второй.
    """
    m_lo = midi_of_deg(lo, root, mode)
    m_hi = midi_of_deg(hi, root, mode)
    for half, chord in enumerate(prog):
        extra = chord.pcs() - scale_pcs(root, mode)
        if not extra:
            continue
        base = half * (BAR_S48 // 2)
        strong = [
            i
            for i, (_m, _d, pos) in enumerate(notes)
            if base <= pos < base + BAR_S48 // 2 and pos % 12 == 0
        ]
        if not strong or any(notes[i][0] % 12 in extra for i in strong):
            continue
        cands = [m for m in range(m_lo, m_hi + 1) if m % 12 in extra]
        if not cands:
            continue
        best = None
        for i in strong:
            m0 = notes[i][0]
            prev_m = notes[i - 1][0] if i else m0
            next_m = notes[i + 1][0] if i + 1 < len(notes) else m0
            for cm in cands:
                cost = abs(cm - m0) + 0.5 * abs(cm - prev_m) + 0.5 * abs(cm - next_m)
                if best is None or cost < best[0]:
                    best = (cost, i, cm)
        if best is None:  # strong непуст, но типы этого не знают
            continue
        _, i, cm = best
        notes[i] = (cm, notes[i][1], notes[i][2])
    return notes

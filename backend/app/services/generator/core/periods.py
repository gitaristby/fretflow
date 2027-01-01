"""Периоды: 4-тактная тема и её секвенция."""

from __future__ import annotations

from .cadence import snap_last
from .harmony import chord_of, is_chord_pc, scale_pcs
from .pitch import (
    Pitch,
    as_pitch,
    chromatic_candidates,
    choose_deg,
    in_range,
    SEQ_LEAP,
    SEQ_LEAP_MIDI,
    leap_limit,
    midi_of_pitch,
    pitch_dist,
    pitch_from_midi,
)
from .theory import BAR_S48


# ------------------------------------------------------------------- периоды
def gen_period(
    rng,
    root,
    chord_specs,
    cells,
    contours,
    lo,
    hi,
    start_deg,
    cad_kind=None,
    mode="major",
):
    """4-тактный период -> [(midi, dur48, pos48_local, Pitch)].

    ``chord_specs`` — по аккорду на ПОЛУТАКТ (8 записей на 4 такта): аккорд
    для скоринга берётся по позиции ноты, иначе вторая половина такта не
    влияла бы на мелодию. Отрицательная длительность в ячейке — пауза:
    позиция двигается, нота не пишется, `prev` не меняется (мелодия идёт
    сквозь паузу).
    """
    notes = []
    prev, prev2, last_dir = as_pitch(start_deg), None, 0
    last_half = max(len(chord_specs) - 1, 0)
    tpos = 0
    for b, cell in enumerate(cells):
        lvl_a, lvl_b = contours[b]
        pos = 0
        for dur in cell:
            if dur < 0:  # пауза — дыхание фразы
                pos -= dur
                continue
            chord = chord_of(
                root, mode, chord_specs[min((tpos + pos) // 24, last_half)]
            )
            frac = pos / 48.0
            lvl = lvl_a + (lvl_b - lvl_a) * frac
            target = lo + lvl * (hi - lo)
            strong = pos % 12 == 0
            # 16-е — почти поступенно (гаммообразные пассажи); длинные ноты
            # (пунктир 9, четверть 12, четверть с точкой 18) шагают шире
            # и выбираются мягче: на длинной ноте слышен любой скачок
            if strong:
                span = 4
            elif dur == 3:
                span = 2
            elif dur == 6:
                span = 3
            else:
                span = 4
            cands = [
                Pitch(d, 0)
                for d in range(max(lo, prev.deg - span), min(hi, prev.deg + span) + 1)
            ]
            cands += chromatic_candidates(chord, root, mode, lo, hi, prev.deg, span)
            if not cands:
                cands = [Pitch(max(lo, min(hi, prev.deg)), prev.alt)]
            temp = 1.0 if dur == 3 else (1.45 if dur >= 18 else 1.25)
            d = choose_deg(
                rng,
                cands,
                prev,
                prev2,
                last_dir,
                target,
                chord,
                strong,
                dur,
                temp=temp,
                root=root,
                mode=mode,
            )
            prev2, last_dir = prev, pitch_dist(d, prev, root, mode)
            prev = d
            notes.append((midi_of_pitch(d, root, mode), dur, tpos + pos, d))
            pos += dur
        tpos += BAR_S48
    if cad_kind is None:
        return notes
    return snap_last(notes, cad_kind, root, lo, hi, mode)


def seq_shift(notes, lo, hi, max_shift=2):
    """На сколько ступеней сдвинуть тему для A'.

    Шаблон переезжает целиком, поэтому сдвиг выбирается по стыку
    (первая нота A' против последней ноты A) и по числу нот, которые
    вылезли бы за диапазон и были бы обрезаны.
    """
    first, last = as_pitch(notes[0][3]), as_pitch(notes[-1][3])
    degs = [as_pitch(n[3]).deg for n in notes]
    best = None
    for sh in (-max_shift, -1, 1, max_shift):
        out = sum(1 for d in degs if not lo <= d + sh <= hi)
        cost = abs(first.deg + sh - last.deg) + 1.2 * out + 0.25 * abs(sh)
        if best is None or cost < best[0]:
            best = (cost, sh)
    return best[1]


def chord_pull(nd, chord, prev, root, mode, lo, hi, max_step):
    """Ближайшая к nd нота аккорда в пределах скачка (или None)."""
    best = None

    def consider(cand):
        nonlocal best
        if not in_range(cand, lo, hi, root, mode):
            return
        if not is_chord_pc(midi_of_pitch(cand, root, mode) % 12, chord):
            return
        if prev is not None and abs(pitch_dist(cand, prev, root, mode)) > leap_limit(
            cand, prev, max_step
        ):
            return
        if best is None or abs(pitch_dist(cand, nd, root, mode)) < abs(
            pitch_dist(best, nd, root, mode)
        ):
            best = cand

    for off in (-1, 1, -2, 2):
        consider(Pitch(nd.deg + off, nd.alt))
    if chord.pcs() - scale_pcs(root, mode):
        for off in (0, -1, 1, -2, 2):
            for alt in (1, -1):
                consider(Pitch(nd.deg + off, alt))
    return best


def sequence_period(
    notes, chord_specs, shift, root, lo, hi, mode="major", prev_end=None
):
    """A': тот же ритм, ступени сдвинуты на shift; сильные доли — по аккорду.

    prev_end — последняя нота темы: с неё считается стык. Скачки внутри
    секвенции ограничены SEQ_LEAP (полутоны — SEQ_LEAP_MIDI), иначе
    транспозиция + подгонка под аккорд дают ходы шире, чем допускает тема.
    """
    out = []
    prev = None if prev_end is None else as_pitch(prev_end)
    last_half = max(len(chord_specs) - 1, 0)
    for _m, dur, pos, dp in notes:
        d = as_pitch(dp)
        nd = Pitch(max(lo, min(hi, d.deg + shift)), d.alt)
        chord = chord_of(root, mode, chord_specs[min(pos // 24, last_half)])
        if prev is not None and abs(pitch_dist(nd, prev, root, mode)) > leap_limit(
            nd, prev, SEQ_LEAP
        ):
            if nd.alt == 0 and prev.alt == 0:
                nd = Pitch(
                    prev.deg + (SEQ_LEAP if nd.deg > prev.deg else -SEQ_LEAP), prev.alt
                )
            else:
                step = (
                    SEQ_LEAP_MIDI
                    if midi_of_pitch(nd, root, mode) > midi_of_pitch(prev, root, mode)
                    else -SEQ_LEAP_MIDI
                )
                nd = pitch_from_midi(
                    midi_of_pitch(prev, root, mode) + step, root, mode, lo, hi
                )
        strong = pos % 12 == 0
        if strong and not is_chord_pc(midi_of_pitch(nd, root, mode) % 12, chord):
            # тянем сильную долю в аккорд, но только в пределах скачка
            best = chord_pull(nd, chord, prev, root, mode, lo, hi, SEQ_LEAP)
            if best is not None:
                nd = best
        if prev is not None and nd == prev and dur == 3 and not strong:
            nd = Pitch(nd.deg + (1 if nd.deg + 1 <= hi else -1), nd.alt)
        nd = Pitch(max(lo, min(hi, nd.deg)), nd.alt)
        out.append((midi_of_pitch(nd, root, mode), dur, pos, nd))
        prev = nd
    return out

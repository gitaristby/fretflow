"""Финал: два такта каденции и задержанной тоники."""

from __future__ import annotations

from .harmony import chord_of, diatonic_chord, spec_degree
from .patterns import CADENCE
from .theory import MODES, SCALES, midi_of_deg


def gen_outro(root, last_note, style, lo, hi, mode="major"):
    """2 такта финала.

    Такт 1: две половинные ноты на IV (``plagal``) или V (``authentic``,
            ``picardy``), выбранные по плавному голосоведению от последней
            ноты.
    Такт 2: тоника целым тактом — «задержание» вместо обрыва. У ``picardy``
            тоника мажорная даже в миноре (пикардийская терция).

    Возвращает (notes, аккорд_такта_1, тоника): аккорды — harmony.Chord.
    """
    # lo/hi — это СТУПЕНИ лада; переводим в границы по MIDI
    m_lo, m_hi = midi_of_deg(lo, root, mode), midi_of_deg(hi, root, mode)
    tonic_pc = root % 12
    tns = [m for m in range(m_lo, m_hi + 1) if m % 12 == tonic_pc]
    if not tns:
        return [], None, None
    t = min(tns, key=lambda x: (abs(x - last_note), -x))
    while t + 2 > m_hi and t - 12 >= m_lo:
        t -= 12
    while t < m_lo:
        t += 12

    # IV (или iv в миноре) у plagal, V у authentic/picardy (в миноре мажорная)
    spec = (3, None) if style == "plagal" else CADENCE[mode]["half"]
    chord = chord_of(root, mode, spec)
    root_m = midi_of_deg(spec_degree(spec), root, mode)
    base = [root_m + i for i in chord.intervals()]
    cand = sorted(
        {p + 12 * o for p in base for o in range(-2, 3) if m_lo <= p + 12 * o <= m_hi}
    )

    # ищем пару (x, y): last_note -> x -> y -> тоника минимальными шагами
    best = None
    for x in cand:
        for y in cand:
            if x == y:
                continue
            cost = 1.2 * abs(x - last_note) + 1.0 * abs(y - x) + 1.6 * abs(t - y)
            if best is None or cost < best[0]:
                best = (cost, x, y)
    if best is None:
        x = y = t
    else:
        _, x, y = best

    # picardy: пикардийская терция — мажорная тоника даже в миноре
    final = (
        chord_of(root, mode, (0, "maj"))
        if style == "picardy"
        else diatonic_chord(root, mode, 0)
    )

    notes = [(x, 24, 0), (y, 24, 24), (t, 48, 48)]
    return notes, chord, final


def resolve_outro(mode, rng):
    """Вариант финала, который генератор выбирает для лада из потока.

    Это музыкальная настройка, а не параметр: `authentic` (V–I), `plagal`
    (IV–I) и `picardy` (V–I с мажорной тоникой) отличаются только двумя
    тактами финала, поэтому вызывающая сторона их не выбирает. У лада с
    мажорной терцией нет минорной тоники, которую можно «осветлить», и
    `picardy` дал бы тот же файл, что `authentic`: там он не выпадает.

    Бросок — из своего потока ``rng_for(seed, 'outro')``: порядок бросков
    в мелодии на финал больше не влияет.
    """
    if mode not in SCALES:
        raise ValueError(f"mode должно быть из {MODES}")
    if 4 in SCALES[mode]:
        table = (("authentic", 0.7), ("plagal", 0.3))
    elif mode == "minor":
        # A plagal close is the natural one for plain minor.
        table = (("plagal", 0.45), ("authentic", 0.40), ("picardy", 0.15))
    else:
        table = (("authentic", 0.55), ("plagal", 0.30), ("picardy", 0.15))
    names = [name for name, _weight in table]
    weights = [weight for _name, weight in table]
    return rng.choices(names, weights=weights)[0]

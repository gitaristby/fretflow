"""Секции и мелодия целиком: повтор, вариация, форма, финал формы."""

from __future__ import annotations

from typing import TypedDict

from .cadence import (
    cadence_for,
    cadence_specs,
    enforce_chromatic_color,
    snap_last,
)
from .forms import (
    COPY_ROLES,
    FRESH_ROLES,
    ROLES,
    material_key,
    resolve_form,
    section_plan,
)
from .harmony import chord_of, is_chord_pc, spec_degree
from . import patterns
from .patterns import (
    BORROWED_PROGS,
    BORROWED_TURNAROUNDS,
    CADENCE_CELLS,
    CONTOUR_BRIDGES,
    CONTOUR_SOLOS,
    CONTOUR_THEME,
    CONTOUR_VARIATIONS,
    PROG_POOLS,
    TURNAROUND_POOLS,
    fits_chords,
)
from .periods import chord_pull, gen_period, seq_shift, sequence_period
from .pitch import as_pitch, midi_of_pitch
from .rng import rng_for
from .rhythm import (
    cell_n16,
    count_n16,
    melody_cells,
    pick_bar_cell,
    role_pool,
    section_weights,
    split_halves,
)
from .theory import BAR_S48, MEL_HI, MEL_LO, deg_range


# --------------------------------------------------------------------- секция
def reharmonize_bar(notes, bar, chord_spec, root, lo, hi, mode="major", max_step=3):
    """Переложить сильные доли второй половины такта на другой аккорд.

    Окно — ``[bar*48+24, bar*48+48)``, сильные доли 24 и 36: каденция и
    подводка к ней занимают только полутакт, поэтому первая половина
    (аккорд темы) не задевается. Нужно для повторов темы: ритм и рисунок
    остаются, а последний полутакт подгоняется под новую каденцию.
    """
    chord = chord_of(root, mode, chord_spec)
    base = bar * BAR_S48 + BAR_S48 // 2
    out = []
    prev = None
    for _m, dur, pos, dp in notes:
        d = as_pitch(dp)
        if (
            base <= pos < base + BAR_S48 // 2
            and pos % 12 == 0
            and not is_chord_pc(midi_of_pitch(d, root, mode) % 12, chord)
        ):
            best = chord_pull(d, chord, prev, root, mode, lo, hi, max_step)
            if best is not None:
                d = best
        out.append((midi_of_pitch(d, root, mode), dur, pos, d))
        prev = d
    return out


def _as_spec(x):
    """Номер ступени -> спека (ступень, None) для диатонического аккорда."""
    return x if isinstance(x, tuple) else (x, None)


def half_bar_only(sect, mode):
    """Аккорд, который лад даёт только как краску, не держится целый такт.

    ``patterns.PASSING_ONLY`` перечисляет ступени, которые диатоника даёт не
    трезвучием (bVI в гармоническом мажоре — увеличенное Ab–C–E). Пока он
    звучит полтакта, это проходящая краска; целый такт — и он читается как
    самостоятельный аккорд, фальшивый для этого лада. Поэтому такт, обе
    половины которого пришли на такую ступень, уступает вторую половину
    следующему аккорду — тем же приёмом, что антиципация в `split_halves()`;
    в последнем такте секции — тонике.

    Применяется до мелодии: `gen_period()` получает уже готовую гармонию, и
    иначе нота, взятая как тон bVI, осталась бы звучать над новым аккордом.
    """
    degs = patterns.PASSING_ONLY.get(mode, ())
    if not degs:
        return sect
    out = list(sect)
    for b in range(len(out) // 2):
        first, second = 2 * b, 2 * b + 1
        if spec_degree(out[first]) not in degs or spec_degree(out[second]) not in degs:
            continue
        nxt = out[first + 2] if first + 2 < len(out) else None
        out[second] = nxt if nxt is not None and spec_degree(nxt) not in degs else 0
    return out


def bar_cell(notes, index):
    """Ритм одного такта периода по нотам (пауза — отрицательная длина).

    Секвенция копирует ритм темы, но её ноты уже сдвинуты и распеты; чтобы
    проверить её гармонию, рисунок восстанавливается из самих нот, а не
    берётся из `cells` — после `rephrase_last_bar()` они расходятся.
    """
    start = index * BAR_S48
    out, pos = [], start
    for n in notes:
        _m, dur, p = n[0], n[1], n[2]
        if p < start or p >= start + BAR_S48:
            continue
        if p > pos:
            out.append(pos - p)  # пауза
        out.append(dur)
        pos = p + dur
    if pos < start + BAR_S48:
        out.append(pos - (start + BAR_S48))
    return out


def rephrase_bar(
    rng, notes, index, sect, cell, contour, root, lo, hi, mode="major", start_deg=None
):
    """Такт секвенции — заново: своя гармония и своя ячейка.

    Позиции такта остаются на месте, высота считается от последней ноты
    предыдущего такта, поэтому стык плавный. Восьмой такт секции так
    получает каденционный ритм (`CADENCE_CELLS`), которого секвенция
    иначе не играет вовсе; остальные — когда скопированная из темы
    синкопа скрыла бы смену гармонии на 3-й доле.

    ``start_deg`` нужен для первого такта: предыдущих нот у него нет.
    """
    start = index * BAR_S48
    head = [n for n in notes if n[2] < start]
    if start_deg is None:
        if not head:
            return notes
        start_deg = head[-1][3]
    tail = [n for n in notes if n[2] >= start + BAR_S48]
    bar = gen_period(
        rng,
        root,
        sect[2 * index : 2 * index + 2],
        [cell],
        [contour],
        lo,
        hi,
        start_deg,
        None,
        mode,
    )
    return head + [(m, d, p + start, dp) for m, d, p, dp in bar] + tail


def rephrase_last_bar(rng, notes, sect, cell, contour, root, lo, hi, mode="major"):
    """Восьмой такт секции — по каденционной ячейке.

    Секвенция копирует ритм темы, поэтому восьмой такт секции звучал ритмом
    четвёртого такта темы, а `CADENCE_CELLS` не играли вовсе. Теперь такт
    перегенерируется через `rephrase_bar()`. Восьмой такт секции звучит
    на одном аккорде (`split_halves()` его не делит), так что длинная
    каденционная нота (36, 48) не спорит со сменой гармонии.
    """
    return rephrase_bar(rng, notes, 3, sect[-8:], cell, contour, root, lo, hi, mode)


def fit_sequence_chords(
    rng,
    notes,
    cells,
    sect,
    contour,
    root,
    lo,
    hi,
    mode="major",
    role="theme",
    n16=None,
    start_deg=None,
):
    """Перегенерировать такты секвенции, где синкопа скрыла смену гармонии.

    Секвенция копирует ритм темы (или материала повтора), а гармония
    у неё своя: `split_halves()` мог поставить на 3-ю долю второй аккорд,
    и нота, тянущаяся сквозь эту долю или пауза на ней, лишила бы смену
    атаки. Каждый такой такт получает ячейку роли для своей гармонии
    (`rhythm.pick_bar_cell`); при явном `--n16` — с тем же числом 16-х,
    иначе поедет цель плотности.
    """
    pool = role_pool(role)
    halves = [chord_of(root, mode, spec) for spec in sect]
    for b in range(4):
        chords = 1 if halves[8 + 2 * b] == halves[9 + 2 * b] else 2
        if chords < 2:
            continue
        cell = bar_cell(notes, b)
        if fits_chords(cell, chords):
            continue
        cells[4 + b] = pick_bar_cell(
            rng, pool, chords, None if n16 is None else cell_n16(cell)
        )
        notes = rephrase_bar(
            rng,
            notes,
            b,
            sect[8:],
            cells[4 + b],
            contour[b],
            root,
            lo,
            hi,
            mode,
            start_deg=start_deg if b == 0 else None,
        )
    return notes


class Section(TypedDict):
    """8-тактовая секция: гармония по полутактам, ячейки и два периода."""

    chords: list
    cells: list
    contour: list
    p1: list
    p2: list
    cad: str


def gen_section(
    rng,
    root,
    lo,
    hi,
    mode,
    cad_kind,
    start_deg,
    bridge=False,
    stored=None,
    role="theme",
    n16=None,
    borrow_mode="off",
) -> Section:
    """8-тактовая секция: тема (4 такта) + её секвенция (4 такта).

    Возвращает dict: 'chords' (16 спек гармонии — по полутакту), 'cells'
    (ритмические ячейки: 4 темы, 3 первых такта секвенции и каденционный
    такт), 'contour' (выбранная дуга) и 'p1'/'p2' — ноты со Pitch и
    локальными позициями.
    role='repeat' копирует stored и перегармонизирует вторую половину
    последнего такта;
    role='variation'/'solo' берут аккорды stored, но генерируют новую
    мелодию (новый ритм и контур), не перезаписывая материал.
    n16 — желаемое число 16-х в четырёх тактах темы (None — как выйдет);
    секвенция копирует ритм, поэтому в секции их будет вдвое больше.
    borrow_mode — 'off' | 'auto': брать ли заимствованные пулы (при `auto` —
    с вероятностью :data:`patterns.BORROWED_CHANCE`); на новую секцию
    приходится ровно один бросок ``rng.random()`` в обоих режимах.
    """
    if role not in ROLES:
        raise ValueError(f"role: {ROLES}")
    if role == "repeat":
        if stored is None:
            raise ValueError("repeat требует stored")
        chords = list(stored["chords"])
        chords[15], prep = cadence_specs(mode, cad_kind)
        if prep is not None:  # plagal -> IV, backdoor -> iv
            chords[13] = prep
        p2 = list(stored["p2"])
        p2 = reharmonize_bar(p2, 3, chords[15], root, lo, hi, mode)
        if chords[13] != stored["chords"][13]:
            p2 = reharmonize_bar(p2, 2, chords[13], root, lo, hi, mode)
        cells = list(stored["cells"])
        # Последний такт повтора перегармонизован (V|I, V|IV): если смена
        # теперь приходится на 3-ю долю, каденционная ячейка материала
        # (например на весь такт) её скрыла бы — такт перегенерируется.
        sect = half_bar_only(chords, mode)
        p2 = fit_sequence_chords(
            rng,
            p2,
            cells,
            sect,
            stored["contour"],
            root,
            lo,
            hi,
            mode,
            role="theme",
            start_deg=stored["p1"][-1][3],
        )
        return {
            "chords": sect,
            "cells": cells,
            "contour": stored["contour"],
            "p1": list(stored["p1"]),
            "p2": p2,
            "cad": cad_kind,
        }

    if role in ("variation", "solo"):
        if stored is None:
            raise ValueError(f"{role} требует stored")
        sect = list(stored["chords"])  # та же гармония, что у A
        sect[15], prep = cadence_specs(mode, cad_kind)
        if prep is not None:
            sect[13] = prep
    else:
        if borrow_mode not in ("off", "auto"):
            raise ValueError("borrow_mode: off | auto")
        # Один бросок на секцию в обоих режимах: порядок rng не зависит от
        # того, включена ли интервенция (ловушка 5). Бросок вычисляется до
        # выбора режима, короткое замыкание съело бы его при `off`.
        roll = rng.random()
        # Chance читается из модуля, а не копией в импорте: проверки
        # подменяют patterns.BORROWED_CHANCE и должны на это влиять.
        use_borrowed = borrow_mode == "auto" and roll < patterns.BORROWED_CHANCE

        pool = BORROWED_PROGS[mode] if use_borrowed else PROG_POOLS[mode]
        tpl = [_as_spec(x) for x in rng.choice(pool)]
        turns = BORROWED_TURNAROUNDS[mode] if use_borrowed else TURNAROUND_POOLS[mode]
        cad_spec, prep = cadence_specs(mode, cad_kind)
        bars = tpl + [_as_spec(x) for x in rng.choice(turns)]
        bars[7] = cad_spec
        if prep is not None:
            bars[6] = prep
        sect = split_halves(rng, bars)

    # краска, которую лад даёт не трезвучием (bVI+ в гармоническом мажоре),
    # держится полтакта — иначе она звучит как самостоятельный аккорд
    sect = half_bar_only(sect, mode)

    # Сколько аккордов звучит в каждом такте секции. Смена возможна только
    # на 3-й доле (`split_halves`), поэтому в таком такте синкопу ставить
    # нельзя: новая краска пришла бы без атаки. Сравниваются аккорды, а не
    # спеки: (0, None) и (0, 'maj') — один и тот же аккорд.
    halves = [chord_of(root, mode, spec) for spec in sect]
    chord_counts = [1 if halves[2 * b] == halves[2 * b + 1] else 2 for b in range(8)]
    base_cells = melody_cells(rng, n16, role=role, chords=chord_counts[:4])
    cad_cell = rng.choice(CADENCE_CELLS)
    cells = base_cells + base_cells[:3] + [cad_cell]

    # Контур (дуга баров 1–4) выбирается из пула роли: один и тот же
    # рисунок не должен начинать каждую 8-тактную секцию одинаково.
    if role in ("bridge", "contrast") or bridge:
        ca = rng.choice(CONTOUR_BRIDGES)
    elif role == "variation":
        ca = rng.choice(CONTOUR_VARIATIONS)
    elif role == "solo":
        ca = rng.choice(CONTOUR_SOLOS)
    else:
        ca = rng.choice(CONTOUR_THEME)

    p1 = gen_period(rng, root, sect[:8], cells[:4], ca, lo, hi, start_deg, None, mode)
    p2 = sequence_period(
        p1, sect[8:], seq_shift(p1, lo, hi), root, lo, hi, mode, prev_end=p1[-1][3]
    )
    if n16 is None:
        # при явном `--n16` плотность важнее: секвенция остаётся буквальной
        p2 = rephrase_last_bar(rng, p2, sect, cad_cell, ca[3], root, lo, hi, mode)
    # Секвенция копирует ритм темы, а гармония у неё другая: такт с двумя
    # аккордами требует атаки в середине, иначе смена придёт без звука.
    p2 = fit_sequence_chords(
        rng,
        p2,
        cells,
        sect,
        ca,
        root,
        lo,
        hi,
        mode,
        role=role,
        n16=n16,
        start_deg=p1[-1][3],
    )
    return {
        "chords": sect,
        "cells": cells,
        "contour": ca,
        "p1": p1,
        "p2": p2,
        "cad": cad_kind,
    }


def gen_melody(
    seed,
    root,
    bars=8,
    close=True,
    lo=MEL_LO,
    mode="major",
    form="auto",
    n16=None,
    borrow_mode="off",
):
    """Мелодия целиком: сид плюс параметры, без внешнего потока rng.

    Каждая НОВАЯ секция берёт свой поток ``rng_for(seed, 'section', s)``:
    бросок в одной секции не сдвигает материал остальных, поэтому эталоны
    и regress-проверки считаются по секциям, а не по всему файлу.

    Возвращает (notes, prog, lo, hi):
      * notes = [(midi, dur48, pos48_global)];
      * prog  — по аккорду (harmony.Chord) на ПОЛУТАКТ основной формы
        (2 × bars записей): в части тактов вторая половина получает аккорд
        следующего такта (`split_halves()`), остальные такты — один аккорд;
      * lo, hi — границы диапазона в ступенях лада.

    close=False — последнюю секцию оставить «открытой» (без тоники),
    чтобы финальные 2 такта было куда разрешаться.
    n16 — примерное число 16-х во ВСЕЙ основной форме (None — авто).
    borrow_mode — 'off' | 'auto': модальная интервенция, один бросок
    ``rng`` на каждую новую секцию (при `auto`).
    """
    lo_d, hi_d = deg_range(root, lo, MEL_HI, mode)
    sections = max(1, bars // 8)
    form = resolve_form(form, sections)
    plan = section_plan(form, sections)

    # плотность: цель делится между НОВЫМИ секциями с учётом повторов
    weights = section_weights(plan) if n16 is not None else {}
    fresh_left = len(weights)  # новых секций ещё не сделано
    goal_left = n16 if n16 is not None else 0

    # первый проход: материал секций (повторы копируют тему как есть)
    secs = []
    start = lo_d + (hi_d - lo_d) // 3
    materials = {}  # материал -> сохранённая секция
    for s, (material, role) in enumerate(plan):
        sec_rng = rng_for(seed, "section", str(s))
        cad_kind = cadence_for(s, sections, role, close, sec_rng)
        key = material_key(material)
        stored = materials.get(key) if role in COPY_ROLES else None
        if role in COPY_ROLES and stored is None:
            raise ValueError(f"{role} без материала {material!r}")
        cell_target = None
        if n16 is not None and role != "repeat":
            wgt = weights[s]
            # повтор темы сыграет её ноты ещё wgt-1 раз — делим на кратность
            sec_target = goal_left / (fresh_left * wgt)
            cell_target = max(0, min(16, round(sec_target / 2)))
        sec = gen_section(
            sec_rng,
            root,
            lo_d,
            hi_d,
            mode,
            cad_kind,
            start,
            bridge=(role in ("bridge", "contrast")),
            stored=stored,
            role=role,
            n16=cell_target,
            borrow_mode=borrow_mode,
        )
        if role in FRESH_ROLES:
            materials[key] = sec
        if n16 is not None and role != "repeat":
            goal_left -= weights[s] * count_n16(sec)
            fresh_left -= 1
        secs.append(sec)
        start = sec["p2"][-1][3]

    # второй проход: каденция знает, с какой ноты начнётся следующая фраза
    for s, sec in enumerate(secs):
        nxt = secs[s + 1]["p1"][0][3] if s + 1 < len(secs) else None
        sec["p2"] = snap_last(
            sec["p2"], sec["cad"], root, lo_d, hi_d, mode, next_deg=nxt
        )

    out, prog = [], []
    for s, sec in enumerate(secs):
        offset = s * 8 * BAR_S48
        for m, dur, pos, _ in sec["p1"]:
            out.append((m, dur, pos + offset))
        for m, dur, pos, _ in sec["p2"]:  # второй период — через 4 такта
            out.append((m, dur, pos + 4 * BAR_S48 + offset))
        prog.extend(chord_of(root, mode, spec) for spec in sec["chords"])
    enforce_chromatic_color(out, prog, root, mode, lo_d, hi_d)
    return out, prog, lo_d, hi_d

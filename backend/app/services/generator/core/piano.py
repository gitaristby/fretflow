"""Аккомпанемент: перебор правой руки, окно баса, рисунки, подходы."""

from __future__ import annotations

from .harmony import scale_pcs
from .patterns import (
    PIANO_ATTACKS,
    PIANO_DENSITY,
    PIANO_DIRECTION,
    PIANO_FIGURES,
    PIANO_HIGH,
    PIANO_INTROS,
    PIANO_LEAD,
    PIANO_NARROW,
    PIANO_PAIRS,
    PIANO_WEIGHTS,
    PIANO_WIDE,
)
from .theory import BAR_S48, S48, scale_of
from .tuning import PIANO_VEL_SCALE as PIANO_VEL_SCALE
from .tuning import get_tuning


HALF = BAR_S48 // 2  # 24 единицы 1/48: граница полутактов (3-я доля)

# Подгонка выбора пар. Плотность — фильтр, остальное — штрафы: регистр и
# направление не должны запрещать рисунок совсем (нисходящих в наборе три,
# и жёсткое правило превратило бы падающий бас в луп из них).
REGISTER_MISFIT = 0.3
DIR_MISFIT = 0.2
DIR_MATCH = 2.0

BLOCK_LO, BLOCK_HI = 48, 66  # правая рука: C3..F#4
VOICES = 4  # состав блока одинаков во всех тактах
# Левая рука: C2..C#3. Октава с запасом на полутон: без него у C# было
# одно положение (37), и bII в фригийском (i -> bII) бросал бас на 11
# полутонов вниз (C3 -> C#2) — это слышимый разрыв линии.
BASS_LO, BASS_HI = 36, 49
BASS_HOME = 43  # G2 — «дом» левой руки


def _chord_order(chord):
    """Тоны аккорда по порядку интервалов, основание первым."""
    return [(chord.root_pc + i) % 12 for i in chord.intervals()]


def _stack(bottom, order):
    """``VOICES`` нот от ``bottom`` вверх: тоны ``order`` по кругу.

    Октавное удвоение — явное правило, а не «если влезло»: на первом
    обороте круга добавляется нижний тон на октаву выше, поэтому состав
    голосов одинаков у трезвучия, у ``5`` и у септаккорда.
    """
    out = [bottom]
    for i in range(1, VOICES):
        out.append(
            bottom + (order[i % len(order)] - order[0]) % 12 + 12 * (i // len(order))
        )
    return out


def _block_candidates(chord):
    """Все обращения аккорда, целиком помещающиеся в окно правой руки."""
    order = _chord_order(chord)
    out = []
    for i, pc in enumerate(order):
        rot = order[i:] + order[:i]
        start = BLOCK_LO + (pc - BLOCK_LO) % 12
        for bottom in (start, start + 12):
            if bottom > BLOCK_HI:
                continue
            block = _stack(bottom, rot)
            if block[-1] > BLOCK_HI or block in out:
                continue
            out.append(block)
    return out


def chord_pitches(chord, root: int = 48, mode: str = "major", prev=None):
    """Аккордовый блок правой руки: ``VOICES`` голосов в окне C3..F#4.

    С ``prev`` (предыдущий блок) низ выбирается по обращениям: минимум по
    шагу низа, тай-брейк — шаг верхнего голоса. Так аккомпанемент ведёт
    голоса, а не прыгает с трезвучия на септаккорд целой октавой.
    Без ``prev`` — основание в C3..B3, как было до инверсий: значение
    функции публичное (``__all__``, ``tests/test_checks.py``). ``chord`` —
    :class:`harmony.Chord`, номер ступени не принимается.
    """
    cands = _block_candidates(chord)
    if prev is None:  # основание в C3..B3, если влезает
        root_pos = [b for b in cands if b[0] % 12 == chord.root_pc]
        return min(root_pos or cands, key=lambda b: b[0])
    return min(cands, key=lambda b: (abs(b[0] - prev[0]), abs(b[-1] - prev[-1])))


def bass_pitch(chord, prev=None):
    """Основание в левой руке: ближайшая к ``prev`` октава в окне баса.

    Без этого бас прыгал вслед за октавой трезвучия (F3 → E2): окно в
    одну октаву запрещает такие броски, а выбор ближайшей к предыдущему
    басу ноты не даёт руке уползать вверх. У C в окне две октавы — как
    раз чтобы B2 → C3 было шагом, а не падением на ундециму.
    """
    cands = [m for m in range(BASS_LO, BASS_HI + 1) if m % 12 == chord.root_pc]
    if prev is None:
        return min(cands, key=lambda m: abs(m - BASS_HOME))
    return min(cands, key=lambda m: abs(m - prev))


def _walk_offset(deg, chord, root, mode):
    """Полутоны от основания аккорда до его ``deg``-й ступени лада.

    Считаем от основания аккорда, а не от тоники: на V ходячий бас должен
    идти по ступеням доминанты, а не тоники. Для аккорда, которого нет в
    ладу (заимствованный, вторичная доминанта), берём ступени лада от его
    основания — линия остаётся диатоничной относительно своей гармонии.
    """
    semi = scale_of(mode)
    pcs = [(root + s) % 12 for s in semi]
    i = pcs.index(chord.root_pc) if chord.root_pc in pcs else None
    if i is None:
        return semi[deg % 7] + 12 * (deg // 7)
    d = i + deg
    return semi[d % 7] + 12 * (d // 7) - semi[i]


def bass_degree(deg, chord, root, mode, prev=None):
    """``deg``-я ступень лада от основания аккорда в окне левой руки.

    Окно — ``BASS_LO..BASS_HI`` (C2..C#3): у питч-класса не больше двух
    положений, из них берётся ближайшее к предыдущей ноте левой руки
    ``prev``. Ступень считается от основания аккорда, а не от тоники: на V
    линия идёт по ступеням доминанты, а для аккорда вне лада (заимствованный,
    вторичная доминанта) — по ладу от его же основания.
    """
    pc = (chord.root_pc + _walk_offset(deg, chord, root, mode)) % 12
    cands = [m for m in range(BASS_LO, BASS_HI + 1) if m % 12 == pc]
    if prev is None:  # начало линии: снизу, есть куда идти
        return min(cands)
    return min(cands, key=lambda m: (abs(m - prev), m))


def _approach(next_chord, root, mode, step, prev=None):
    """Подход к основанию следующего такта: ``step`` полутонов снизу.

    Целится в то положение основания, которое сыграет левая рука, а затем
    спускается на ``step`` (1 — хроматический подход, 2 — тоновый) с
    переносом в окно на октаву, если вышли ниже C2.
    """
    m = bass_degree(0, next_chord, root, mode, prev) - step
    while m < BASS_LO:
        m += 12
    while m > BASS_HI:
        m -= 12
    return m


def _ladder(ch):
    """Ступени разложенного аккорда от низа блока вверх, две октавы.

    Блок — обращение (см. :func:`chord_pitches`), поэтому низ ладдера — это
    низ блока, а не обязательно основание аккорда: арпеджио начинается с
    той ноты, которую держит правая рука, и звучит связно с блоками.
    """
    seq = [m for m in sorted({p + o for p in ch for o in (0, 12)}) if m <= 76]
    while len(seq) < 6:
        seq.append(seq[-1] + 12)
    return seq[:6]


def _tone_note(rng, chord, ch, scale):
    """Одиночная нота между аккордами: аккордовый тон или диатоника рядом."""
    up = ch[1:] or ch
    m = rng.choice(up) if rng is not None else up[0]
    if rng is not None and rng.random() < 0.4:  # проходящая нота лада
        cand = [
            s
            for s in (-2, -1, 1, 2)
            if (m + s) % 12 in scale and (m + s) % 12 not in chord.pcs()
        ]
        if cand:
            m += rng.choice(cand)
    if rng is not None and rng.random() < 0.25:
        m += 12
    while m > 74:
        m -= 12
    return m


def piano_bar(
    chord,
    figure,
    root,
    mode,
    rng,
    prev_bass=None,
    boost=0,
    prev_ch=None,
    next_chord=None,
    second=None,
):
    """Такт пианино: ``([(pos48, dur48, midi, velocity)], bass, block)``.

    ``figure`` — список пар (роль, длительность) из ``patterns.PIANO_FIGURES``
    на сетке 1/48 такта; `S48` — 40 тиков, 16-я — 3, восьмая — 6,
    четверть — 12; ``HALF`` = 24 — 3-я доля;
    ``rng`` может быть None — тогда все выборы детерминированы.
    ``prev_bass``/``prev_ch`` — бас и блок предыдущего такта для плавного
    голосоведения; возвращается и выбранный блок, чтобы звать такт за
    тактом и вести обращения. ``next_chord`` нужен только подходам
    (``ap``/``apN``): они целятся в основание следующего такта, и ``None``
    на последнем такте — подход становится обычной ступенью текущего.
    ``boost`` — добавка к velocity (финал звучит громче середины).
    ``second`` — аккорд второй половины такта (``None`` — аккорд один на
    такт). Рисунок делится по позиции `HALF`: роли, пересекающие границу,
    режутся, на 3-й доле звучит бас нового аккорда. Бас и блок ведут
    голосоведение внутри такта и возвращаются уже от второй половины.
    """
    first_ch = chord_pitches(chord, root, mode, prev_ch)
    first_bass = bass_pitch(chord, prev_bass)
    halves = [(chord, first_ch, first_bass, _ladder(first_ch))]
    if second is not None and second != chord:
        ch2 = chord_pitches(second, root, mode, first_ch)
        bass2 = bass_pitch(second, first_bass)
        halves.append((second, ch2, bass2, _ladder(ch2)))
    else:
        halves.append(halves[0])
    scale = scale_pcs(root, mode)
    out, pos = [], 0
    beat1 = False  # левая рука звучит на первой доле
    beat3 = False  # ... и на 3-й, если аккорд сменился
    low = prev_bass  # последняя нота левой руки
    for role, dur in figure:
        pieces = [(pos, dur)]
        if halves[0] != halves[1] and pos < HALF < pos + dur:
            pieces = [(pos, HALF - pos), (HALF, pos + dur - HALF)]
        for start, length in pieces:
            cur_chord, cur_ch, cur_bass, cur_lad = halves[0 if start < HALF else 1]
            if role != "rest":
                if role == "chord":
                    notes, vel = cur_ch, 64
                elif role == "bass":
                    notes, vel = [cur_bass], 76
                elif role == "oct":
                    notes, vel = [cur_bass, cur_bass + 12], 72
                elif role == "tone":
                    notes, vel = [_tone_note(rng, cur_chord, cur_ch, scale)], 60
                elif role.startswith("w"):  # 'wN' — ступень в левой руке
                    notes, vel = (
                        [bass_degree(int(role[1:]), cur_chord, root, mode, low)],
                        70,
                    )
                elif role.startswith("ap"):
                    step = int(role[2:]) if role[2:] else 1
                    target = cur_chord if next_chord is None else next_chord
                    notes, vel = [_approach(target, root, mode, step, low)], 66
                else:  # 'aN' — ступень разложенного аккорда
                    notes, vel = [cur_lad[min(int(role[1:]), len(cur_lad) - 1)]], 58
                left = role in ("bass", "oct") or role.startswith("w")
                if start == 0 and left:
                    beat1 = True  # бас на первой доле уже есть
                if start == HALF and left:
                    beat3 = True  # бас нового аккорда уже есть
                if left:
                    low = min(notes)  # от этой ноты считается ступень
                vel += boost
                # акценты: 1-я и 3-я доли громче, слабые восьмые — тише
                vel += 6 if start % 12 == 0 else (3 if start % 6 == 0 else 0)
                if rng is not None:
                    vel += rng.randint(-5, 5)
                for m in notes:
                    out.append((start, length, m, max(30, min(112, vel))))
        pos += dur
    # левая рука звучит на первой доле всегда, даже если рисунок только
    # про правую: иначе низкий голос пропадает и «бас» скачет на октаву
    if not beat1:
        vel = 82 + boost
        if rng is not None:
            vel += rng.randint(-5, 5)
        out.insert(0, (0, 12, first_bass, max(30, min(112, vel))))
    # смену аккорда слушатель должен услышать с атакой баса на 3-й доле
    if halves[0] != halves[1] and not beat3:
        vel = 82 + boost
        if rng is not None:
            vel += rng.randint(-5, 5)
        out.append((HALF, 12, halves[1][2], max(30, min(112, vel))))
    scale = get_tuning().piano_vel_scale
    if scale != 1:
        out = [
            (pos, dur, m, max(30, min(112, round(v * scale)))) for pos, dur, m, v in out
        ]
    return out, halves[1][2], halves[1][1]


def _bass_dir(bass_line, bar):
    """Куда идёт бас на такте ``bar`` относительно предыдущего: 1/0/−1."""
    line = bass_line or []
    if bar <= 0 or bar >= len(line):
        return 0
    return (line[bar] > line[bar - 1]) - (line[bar] < line[bar - 1])


def _density_ok(names, pos, lead):
    """Плотность пары по месту в 8-тачке: начало разрежено, 7-й такт плотнее."""
    for i, name in enumerate(names):
        if i == 1 and lead:
            break  # второй такт — подводка, её и играем
        lo, hi = PIANO_DENSITY[min(pos + i, len(PIANO_DENSITY) - 1)]
        if not lo <= PIANO_ATTACKS[name] <= hi:
            return False
    return True


def _register_fit(name, high=None):
    """Множитель веса: рисунок не в регистре мелодии этого такта.

    Решает первый такт пары, как и у направления: он задаёт жест, а вариация
    отвечает. Поэтому широкая пара на высокой мелодии просто разворачивается
    (первым идёт рисунок от баса), а не выпадает из выбора.
    """
    if high is None:
        return 1.0
    # штраф только за ПРОТИВОПОЛОЖНЫЙ регистр: рисунки, которым регистр
    # безразличен (`arp8`, `arpslow`, `stab`), не наказываются
    other = PIANO_WIDE if high >= PIANO_HIGH else PIANO_NARROW
    return REGISTER_MISFIT if name in other else 1.0


def _direction_fit(names, bass_dir):
    """Множитель веса: перебор идёт за басом или против него.

    Решает первый такт пары — по нему слышно жест; вариация может
    разворачиваться (зеркальные пары `arp8`/`cascade` так и устроены).
    """
    d = PIANO_DIRECTION[names[0]]
    if not bass_dir or not d:
        return 1.0
    return DIR_MATCH if d == bass_dir else DIR_MISFIT


def _pair_choices(pos, bar, bass_line, mel_hi, prev, lead=False, strict=True):
    """Все пары ``PIANO_PAIRS`` в обоих порядках с весом для этих тактов.

    Вес пары — сумма весов рисунков (одна пара не должна вытеснять
    остальные), помноженная на регистр и направление. Порядок внутри пары
    выбирается тем же весом: на падающем басу пара начинается с
    нисходящего рисунка, и жест идёт за линией.
    ``lead`` — второй такт пары заменяется подводкой из `PIANO_LEAD`:
    тогда его плотность не важна.
    ``strict`` — плотность фильтрует (по умолчанию), а не только штрафует;
    ``_pick_pair()`` отпускает фильтр, если строгих вариантов не осталось.
    """
    bass_dir = _bass_dir(bass_line, bar)
    high = None if not mel_hi or bar >= len(mel_hi) else mel_hi[bar]
    choices, weights = [], []
    for first, second in PIANO_PAIRS:
        for names in ((first, second), (second, first)):
            if prev is not None and frozenset(names) == frozenset(prev):
                continue  # пара подряд не повторяется
            if strict and not _density_ok(names, pos, lead):
                continue
            w = PIANO_WEIGHTS[first] + PIANO_WEIGHTS[second]
            w *= _register_fit(names[0], high)
            w *= _direction_fit(names, bass_dir)
            choices.append(names)
            weights.append(w)
    return choices, weights


def _pick_pair(pos, bar, bass_line, mel_hi, prev, rng, lead=False):
    """Пара рисунков на два такта: первый такт пары и его вариация.

    Без ``rng`` выбор детерминирован: берётся пара с наибольшим весом
    (тай-брейк — порядок в `PIANO_PAIRS`), поэтому ``piano_bar()`` и
    `piano_figures()` остаются воспроизводимыми без сида.
    """
    choices, weights = _pair_choices(pos, bar, bass_line, mel_hi, prev, lead)
    if not choices:  # все пары — предыдущая: запрет не вечен
        choices, weights = _pair_choices(pos, bar, bass_line, mel_hi, None, lead)
    if not choices:  # строгая плотность не нашла вариантов
        choices, weights = _pair_choices(
            pos, bar, bass_line, mel_hi, None, lead, strict=False
        )
    if rng is None:
        return list(choices[weights.index(max(weights))])
    return list(rng.choices(choices, weights)[0])


def _intro_pair(pair, theme_first, bass_dir):
    """Вступление под первую пару темы: не плотнее её и за направлением.

    Вступление — окно в тему: если оно вдруг плотнее её первой доли или его
    подводка идёт против линии баса, берётся другой вариант из
    `PIANO_INTROS`. Подходящего может не быть — тогда остаётся исходный:
    неидеальная подводка лучше потерянного вступления.
    """
    want = PIANO_ATTACKS[theme_first]
    for first, second in [tuple(pair), *PIANO_INTROS]:
        if PIANO_ATTACKS[first] > want:
            continue
        d = PIANO_DIRECTION[second]
        if bass_dir and d and d != bass_dir:
            continue
        return first, second
    return tuple(pair)


def _music_figures(bars, rng, prev, bass_line, mel_hi):
    """Имена фактур на блок тактов: пары, а последний такт — подводка.

    Пара — это два такта одного жеста (см. `patterns.PIANO_PAIRS`);
    подводка `PIANO_LEAD` заменяет вариацию в 8-м такте, потому что она уже
    ведёт в следующую секцию.
    """
    out = []
    for i in range(0, len(bars), 2):
        pos = i % 8
        bar = bars[i]
        lead = i + 1 < len(bars) and (pos + 1) % 8 == 7  # 8-й такт: подводка
        pair = _pick_pair(pos, bar, bass_line, mel_hi, prev, rng, lead)
        prev = pair
        out.append(pair[0])
        if i + 1 >= len(bars):
            break
        if lead:
            out.append(rng.choice(PIANO_LEAD) if rng is not None else PIANO_LEAD[0])
        else:
            out.append(pair[1])
    return out, prev


def piano_figures(
    n_bars,
    music_bars,
    rng,
    intro_bars=0,
    intro_figures=None,
    bass_line=None,
    mel_hi=None,
):
    """Фактура на каждый такт: парами, а не броском на такт.

    Такты вступления (`intro_figures`, по умолчанию первая пара
    `PIANO_INTROS`) идут до формы и не участвуют в нумерации 8-тачек;
    подводка (`PIANO_LEAD`) ставится в конце каждой 8-тачки основной формы,
    финал — выдержанный блок.

    ``bass_line`` — бас левой руки по тактам, ``mel_hi`` — верхняя нота
    мелодии в такте (их считает ``compose._piano_notes``): по ним выбирается
    направление перебора и его регистр. Без них (как в тестах однотактовых
    проверок) выбор идёт только по весам и плотности — детерминированно
    при ``rng=None``.
    """
    if intro_figures is None:
        intro_figures = PIANO_INTROS[0]
    intro = [intro_figures[min(b, len(intro_figures) - 1)] for b in range(intro_bars)]
    music = list(range(intro_bars, intro_bars + music_bars))
    names, prev, first = [], None, None
    for start in range(0, len(music), 8):  # 8-тачки: пары и подводка
        chunk, prev = _music_figures(
            music[start : start + 8], rng, prev, bass_line, mel_hi
        )
        if first is None:
            first = (chunk[0], chunk[1] if len(chunk) > 1 else chunk[0])
        names.extend(chunk)
    if first is not None:  # вступление — окно в тему
        intro = list(_intro_pair(intro, first[0], _bass_dir(bass_line, intro_bars)))
    names = [*intro, *names]
    names += ["block"] * (n_bars - len(names))  # финал: выдержанный блок
    return [PIANO_FIGURES[name] for name in names]


def avoid_unison(events, melody, floors=None):
    """Не дублировать гитару: нота в унисон уезжает на октаву или снимается.

    Аккомпанемент и мелодия живут в одном регистре, поэтому совпадение по
    высоте и по времени превращает две ноты в одну — звучит как «дырка»
    в аккорде. Аккордовые тоны октавно-эквивалентны, так что сдвиг на
    октаву не ломает гармонию.

    ``melody`` — ``[(midi, dur_ticks, start_ticks)]``: мелодия на своей
    сетке (1/48), поэтому унисон считается в тиках, а не в слотах.
    События пианино тоже приходят на 1/48 (`pos48`), и тики считаются по
    `S48`.

    ``floors`` — ``{такт: бас левой руки}``. Блок правой руки не опускается
    ниже своего баса (обращение не уезжает под левую руку) и вверх не выше
    ``BLOCK_HI + 12``: если мелодия заняла весь аккорд, пианино уходит на
    октаву вверх, а не проваливается в бас и не глушит такт.
    """
    spans = {}
    for m, dur, start in melody:
        spans.setdefault(m, []).append((start, start + dur))
    busy = {}  # что уже занято самим пианино
    out = []
    for pos, dur, m, vel in events:
        # события пианино — в 1/48, сравнение с мелодией — в тиках
        start, end = pos * S48, (pos + dur) * S48
        bar = pos // BAR_S48
        if m >= BLOCK_LO:  # блок правой руки
            lo, hi = (floors or {}).get(bar, BASS_LO), BLOCK_HI + 12
        else:  # бас левой руки
            lo, hi = BASS_LO, BASS_HI + 12
        # высокие ноты уводим вниз, низкие — вверх: так пианино не лезет
        # в верхний регистр мелодии и не проваливается в субконтроктаву
        shifts = (0, -12, 12, -24, 24) if m >= 64 else (0, 12, -12, 24, -24)
        for shift in shifts:
            cand = m + shift
            if not lo <= cand <= hi:
                continue
            if any(a < end and start < b for a, b in spans.get(cand, ())):
                continue  # унисон с гитарой
            if any(a < end and start < b for a, b in busy.get(cand, ())):
                continue  # наезд на собственную ноту
            busy.setdefault(cand, []).append((start, end))
            out.append((pos, dur, cand, vel))
            break
    return out

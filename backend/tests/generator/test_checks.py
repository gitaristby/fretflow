"""Инварианты генератора как pytest-проверки.

Заменяет «помнить про ловушку» на исполняемую проверку. Каждая функция
`check_*` — отдельный тест (`python_functions = ["test_*", "check_*"]` в
backend/pyproject.toml), поэтому
падение одного инварианта не роняет весь прогон. `check()` оставлен тонкой
обёрткой над `assert`: сообщение — часть проверки, а не принт в конце.
Все MIDI/TXT создаются во временной папке; эталоны лежат в `golden.json`
и обновляются запуском с `MELODYGEN_UPDATE_GOLDEN=1`.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from mido import MidiFile

from app.services.generator import core as mg
from app.services.generator.core import accompaniment, cadence, forms, guitar
from app.services.generator.core import piano, rhythm, section
from app.services.generator.core import outro as outro_mod
from app.services.generator.core import patterns as pat
from app.services.generator.core.harmony import (
    Chord,
    chord_of,
    diatonic_chord,
    scale_pcs,
    spec_degree,
)
from app.services.generator.core.theory import (
    BAR_S48,
    BAR_TICKS,
    KEY_PC,
    MEL_HI,
    MODES,
    MODE_SIGNATURE_OFFSET,
    S16,
    S48,
    SCALES,
    STRING_LO,
    key_signature,
)

DEFAULTS = dict(
    key="C",
    mode="major",
    bpm=96,
    bars=8,
    strings=4,
    form="aa",
    n16=None,
    borrowed="off",
)

CONFIGS = [
    dict(seed=1),
    dict(seed=42, bpm=80, key="G", bars=16, strings=3),
    dict(seed=7, mode="minor", key="A", bars=32, form="aaba"),
    dict(seed=5, mode="harmonic_minor", key="A"),
    dict(seed=9, bpm=72),
    dict(seed=11, bpm=140),
    # заданная плотность не должна ломать обычные инварианты
    dict(seed=21, bars=16, n16=12),
    dict(seed=22, bars=32, form="aaba", mode="minor", key="D", n16=40),
    # новые лады должны проходить тот же пайплайн и AABA
    dict(seed=31, mode="harmonic_major", key="C", bars=8),
    dict(seed=32, mode="dorian", key="D", bars=16),
    dict(seed=33, mode="mixolydian", key="G", bars=32, form="aaba"),
    # модальная интервенция: auto во всех ладах
    dict(seed=41, borrowed="auto"),
    dict(seed=42, borrowed="auto", mode="minor", key="A", bars=16),
    dict(seed=43, borrowed="auto", mode="dorian", key="D", bars=16),
    # новые формы
    dict(seed=51, form="ab", bars=16),
    dict(seed=52, form="abab", bars=32),
    dict(seed=53, form="aabc", bars=32),
    dict(seed=54, form="aa'b", bars=24),
    dict(seed=55, form="aaba'", bars=32),
    dict(seed=56, form="rondo", bars=40),
    dict(seed=57, form="head_solo", bars=24),
    # новые формы на новых ладах и с модальной интервенцией
    dict(seed=60, form="rondo", bars=40, mode="dorian", key="D", borrowed="auto"),
    dict(seed=61, form="head_solo", bars=24, mode="mixolydian", key="G"),
    # фригийский и лидийский: полный пайплайн и заимствованные пулы
    dict(seed=34, mode="phrygian", key="E", bars=16),
    dict(seed=35, mode="lydian", key="F", bars=32, form="aaba"),
    dict(seed=36, mode="phrygian", key="E", bars=8, borrowed="auto"),
    dict(seed=37, mode="lydian", key="C", bars=16, borrowed="auto"),
    # новые формы: aab на 24 и abcd на 32, с новыми ладами и borrowed
    dict(seed=58, form="aab", bars=24, mode="phrygian", key="E"),
    dict(seed=59, form="abcd", bars=32, mode="lydian", key="F", borrowed="auto"),
    dict(seed=62, form="abcd", bars=32, borrowed="auto"),
]

GOLDEN_PATH = Path(__file__).with_name("golden.json")


def _golden():
    """Эталоны из `golden.json`: мелодии, borrowed и хэши MIDI по конфигам."""
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


def _save_golden(data):
    GOLDEN_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8"
    )


def _updating():
    """`MELODYGEN_UPDATE_GOLDEN=1` при запуске pytest перезаписывает эталоны."""
    return os.environ.get("MELODYGEN_UPDATE_GOLDEN") == "1"


def _golden_case_id(entry):
    """Читаемый id параметра: `major_C_8b_aa_auto`."""
    bits = [entry["mode"], entry["key"], f"{entry['bars']}b", entry["form"]]
    if "borrowed" in entry:
        bits.append(f"borrow-{entry['borrowed']}")
    return "_".join(bits)


GOLDEN_CASES = _golden()["melody"] + _golden()["borrowed"]


# Лады с собственными (не переиспользованными) пулами прогрессий и
# оборотов; «мажор» и оба минора живут на старых пулах.
NEW_MODES = ("harmonic_major", "dorian", "phrygian", "lydian", "mixolydian")
# базовые (диатонические) обороты новых ладов: пул = база + цветные
NEW_MODE_TURNAROUNDS = {
    "harmonic_major": pat.TURNAROUNDS_HARMONIC_MAJOR,
    "dorian": pat.TURNAROUNDS_DORIAN,
    "phrygian": pat.TURNAROUNDS_PHRYGIAN,
    "lydian": pat.TURNAROUNDS_LYDIAN,
    "mixolydian": pat.TURNAROUNDS_MIXOLYDIAN,
}


@contextmanager
def forced_borrowed():
    """Принудительно включить заимствованные пулы в режиме `auto`.

    Покрытие пулов не должно зависеть от броска вероятности: проверка
    подменяет ``BORROWED_CHANCE`` на 1.0 и возвращает прежнее значение.
    """
    saved = pat.BORROWED_CHANCE
    pat.BORROWED_CHANCE = 1.0
    try:
        yield
    finally:
        pat.BORROWED_CHANCE = saved


def check(cond, msg):
    """Инвариант: сообщение само объясняет ловушку, если он сломан."""
    assert cond, msg


def track_events(path):
    """Все треки за одно чтение: [(start, end, note, velocity)] на трек.

    Позиции в тиках, velocity — та, что была в ``note_on``: по ней
    проверяется артикуляция. Рваные пары note_on/note_off ловятся здесь же.
    """
    mid = MidiFile(path)
    res = []
    for idx, track in enumerate(mid.tracks):
        out, t, opened = [], 0, {}
        for msg in track:
            t += msg.time
            if msg.type == "note_on" and msg.velocity > 0:
                opened[msg.note] = (t, msg.velocity)
            elif msg.type == "note_off" or (
                msg.type == "note_on" and msg.velocity == 0
            ):
                got = opened.pop(msg.note, None)
                if got is None:
                    check(
                        False,
                        f"{os.path.basename(path)}: трек {idx}: note_off без note_on",
                    )
                else:
                    out.append((got[0], t, msg.note, got[1]))
        check(not opened, f"{os.path.basename(path)}: трек {idx}: note_on без note_off")
        res.append(sorted(out))
    return res


def tracks(path):
    """Все треки за одно чтение: [(start, end, note)] на трек.

    Обёртка над :func:`track_events`: большинству проверок velocity не нужна.
    """
    return [[(s, e, n) for s, e, n, _v in ev] for ev in track_events(path)]


def overlaps(spans):
    """Первая пара пересекающихся нот одной высоты или None."""
    last = {}
    for start, end, note in spans:
        if last.get(note, 0) > start:
            return note
        last[note] = end
    return None


def unison_with(melody, other):
    """Нота, звучащая одновременно в двух треках, или None."""
    by_pitch = {}
    for start, end, note in melody:
        by_pitch.setdefault(note, []).append((start, end))
    for start, end, note in other:
        for a, b in by_pitch.get(note, ()):
            if a < end and start < b:
                return note
    return None


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def chord_markers(path):
    """Marker events of the first track as [(tick, text)]."""
    out, t = [], 0
    for msg in MidiFile(path).tracks[0]:
        t += msg.time
        if msg.type == "marker":
            out.append((t, msg.text))
    return out


def tempo_marks(path):
    """Все set_tempo файла в микросекундах на четверть."""
    return [
        msg.tempo
        for track in MidiFile(path).tracks
        for msg in track
        if msg.type == "set_tempo"
    ]


FIG_ROLES = {"chord", "bass", "oct", "tone", "rest", "ap"}


def known_role(role):
    """Роль фактуры: фиксированная, `aN` (ладдер), `wN`/`apN` (ходячий бас)."""
    if role in FIG_ROLES:
        return True
    for head in ("ap", "a", "w"):
        if role.startswith(head) and role[len(head) :].isdigit():
            return True
    return False


# Словарь длительностей мелодии в 1/48 такта: 16-я (3), 8-я (6),
# пунктирная 8-я (9), четверть (12), четверть с точкой (18), половинная (24),
# половинная с точкой (36), такт (48).
# Единственное место с числами — patterns.CELL_DURS; здесь только ссылка.
CELL_DURS = pat.CELL_DURS
# Доля в единицах сетки мелодии (1/48 такта): 12.
BEAT = BAR_S48 // 4
CELL_POOL_NAMES = ("CELLS", "CELLS_ACTIVE", "CELLS_LONG", "FILL_CELLS", "CADENCE_CELLS")


def check_patterns():
    for name in CELL_POOL_NAMES:
        for cell in getattr(pat, name):
            check(
                sum(abs(d) for d in cell) == BAR_S48,
                f"{name}: ячейка {cell} не равна такту",
            )
            # словарь длительностей; по нему cell_n16() и pick_cells()
            # ищут бакеты
            check(
                all(abs(d) in CELL_DURS for d in cell),
                f"{name}: {cell}: длительность не из {CELL_DURS}",
            )
            check(cell[0] > 0, f"{name}: {cell} начинается с паузы")
            # каденционный такт обязан кончиться звучащей нотой
            check(
                name != "CADENCE_CELLS" or cell[-1] > 0,
                f"{name}: ячейка {cell} кончается паузой",
            )
            # Слышимость гармонии — вопрос числа аккордов в такте, а не
            # позиции паузы (см. `patterns.fits_chords`): смена возможна
            # только на 3-й доле, и в такт с двумя аккордами ячейка обязана
            # её атаковать. Отбирает ячейки по гармонии `rhythm.harmony_pool()`,
            # поэтому у пула должен быть запас таких ячеек — иначе такт
            # с антиципацией будет не из чего собрать.
            check(
                any(pat.fits_chords(c) for c in getattr(pat, name)),
                f"{name}: нет ячейки для такта с двумя аккордами",
            )
    # синкопы есть и отличаются от обычных ячеек: без них «исключение
    # по числу аккордов» было бы пустым (ритм просто стал бы строже)
    synco = [c for c in pat.ALL_CELLS if not pat.fits_chords(c)]
    check(synco, "CELLS: нет ни одной синкопы (перенос/пауза сквозь 3-ю долю)")
    # пунктир — краска, а не основная сетка
    dotted = [c for c in pat.CELLS if any(abs(d) == 9 for d in c)]
    check(
        len(dotted) <= 0.3 * len(pat.CELLS),
        f"CELLS: пунктирных {len(dotted)} из {len(pat.CELLS)} (>30 %)",
    )
    # pick_cells() берёт ячейку по точному числу 16-х 0..4:
    # пустой бакет сломал бы `--n16` (rng.choice от пустого списка);
    # в такте с двумя аккордами бакет обязан остаться непустым тоже
    for want in (0, 1, 2, 3, 4):
        check(
            any(rhythm.cell_n16(c) == want for c in pat.CELLS),
            f"CELLS: нет ячейки ровно с {want} шестнадцатыми",
        )
        check(
            any(rhythm.cell_n16(c) == want and pat.fits_chords(c) for c in pat.CELLS),
            f"CELLS: нет ячейки с {want} 16-ми для двух аккордов в такте",
        )
    # роль задаёт пул: длинные ноты — не для соло, движение — не для бриджа
    check(
        all(not any(abs(d) >= 24 for d in c) for c in pat.CELLS_ACTIVE),
        "CELLS_ACTIVE: длинная нота в активном пуле",
    )
    check(
        any(any(abs(d) == 24 for d in c) for c in pat.CELLS_LONG),
        "CELLS_LONG: нет ни одной длинной ноты",
    )
    check(
        any(any(d < 0 for d in c) for c in pat.CELLS_LONG),
        "CELLS_LONG: нет ни одного вдоха",
    )
    check(len(pat.FILL_CELLS) >= 4, "FILL_CELLS: слишком мало подводок")
    # конец 4-тактовки — приход или вдох на 4-й доле: пауза перед новым
    # периодом допустима, но не посреди такта
    check(
        all(
            c[-1] > 0
            or (c[-1] == -BEAT and sum(abs(d) for d in c[:-1]) == BAR_S48 - BEAT)
            for c in pat.FILL_CELLS
        ),
        "FILL_CELLS: подводка кончается паузой не на 4-й доле",
    )
    check(
        any(c == [48] for c in pat.CADENCE_CELLS),
        "CADENCE_CELLS: нет тоники целым тактом",
    )
    # пул роли обязан существовать: melody_cells() берёт его по имени
    check(
        set(pat.CELL_POOLS) >= {"theme", "variation", "solo", "bridge", "contrast"},
        f"CELL_POOLS: роли {sorted(pat.CELL_POOLS)}",
    )
    for name in (
        "CONTOUR_THEME",
        "CONTOUR_BRIDGES",
        "CONTOUR_VARIATIONS",
        "CONTOUR_SOLOS",
    ):
        for contour in getattr(pat, name):
            check(len(contour) == 4, f"{name}: контур {contour} не на 4 такта")
            check(
                all(0 <= a <= 1 and 0 <= b <= 1 for a, b in contour),
                f"{name}: уровень контура {contour} вне 0..1",
            )
    for name, fig in pat.PIANO_FIGURES.items():
        check(
            sum(d for _r, d in fig) == BAR_S48, f"PIANO_FIGURES[{name}]: не равно такту"
        )
        pos = 0
        for role, d in fig:
            check(known_role(role), f"PIANO_FIGURES[{name}]: неизвестная роль {role}")
            check(d > 0, f"PIANO_FIGURES[{name}]: длительность <= 0")
            # пауза внутри такта допустима (бас на первой доле уже задал
            # гармонию), но такт не может начинаться с тишины
            check(
                role != "rest" or pos != 0,
                f"PIANO_FIGURES[{name}]: такт начинается с паузы",
            )
            pos += d
    # перебор, а не блоки: четверть — предел длительности, аккорд целиком
    # бьётся только в финальном 'block'
    for name, fig in pat.PIANO_FIGURES.items():
        if name == "block":
            check(
                fig == [("chord", BAR_S48)],
                f"PIANO_FIGURES[block]: {fig} вместо одного блока",
            )
            continue
        check(
            all(d <= BEAT for _r, d in fig),
            f"PIANO_FIGURES[{name}]: нота длиннее четверти",
        )
        check(
            all(r != "chord" for r, _d in fig),
            f"PIANO_FIGURES[{name}]: аккорд целиком вне финала",
        )
    # одинаковый рисунок не должен появиться под двумя именами: порядок
    # длительностей и порядок ролей в паре совпадать не могут
    shapes = [
        (tuple(d for _r, d in f), tuple(r for r, _d in f))
        for f in pat.PIANO_FIGURES.values()
    ]
    check(len(shapes) == len(set(shapes)), "PIANO_FIGURES: фактуры дублируются")
    check(
        set(pat.PIANO_FIGURES) == set(pat.PIANO_WEIGHTS),
        "PIANO_WEIGHTS: набор фактур не совпадает с PIANO_FIGURES",
    )
    # финальный блок — не кандидат на такт формы
    check(
        pat.PIANO_WEIGHTS["block"] == 0,
        "PIANO_WEIGHTS[block]: блок должен остаться только в финале",
    )
    out_of_bar = [n for n, w in pat.PIANO_WEIGHTS.items() if n != "block" and w <= 0]
    check(not out_of_bar, f"PIANO_WEIGHTS: без веса {out_of_bar}")
    names = [n for n in pat.PIANO_WEIGHTS if n != "block"]
    total = sum(pat.PIANO_WEIGHTS[n] for n in names)
    top = max(names, key=lambda n: pat.PIANO_WEIGHTS[n])
    check(
        pat.PIANO_WEIGHTS[top] / total <= 0.15,
        f"PIANO_WEIGHTS: {top} занимает {pat.PIANO_WEIGHTS[top] / total:.0%} "
        "тактов (>15 %)",
    )
    check(
        all(n in pat.PIANO_FIGURES for n in pat.PIANO_LEAD),
        "PIANO_LEAD: подводка не из фактур",
    )
    check(
        all(
            not any(role == "chord" for role, _d in pat.PIANO_FIGURES[n])
            for n in pat.PIANO_LEAD
        ),
        f"PIANO_LEAD: в подводке блок ({pat.PIANO_LEAD})",
    )
    check(
        all(n in pat.PIANO_FIGURES for pair in pat.PIANO_INTROS for n in pair)
        and all(
            not any(role == "chord" for role, _d in pat.PIANO_FIGURES[n])
            for pair in pat.PIANO_INTROS
            for n in pair
        ),
        f"PIANO_INTROS: во вступлении блок ({pat.PIANO_INTROS})",
    )
    check(
        isinstance(pat.OUTRO_BARS, int) and pat.OUTRO_BARS == 2,
        "OUTRO_BARS: финал должен занимать 2 такта",
    )


def _check_blocks(mode, pool, root, label):
    """Голосоведение по одному пулу: окно, состав и шаги низа/верха."""
    prev = None
    for spec in pool:
        chord = chord_of(root, mode, spec)
        ch = piano.chord_pitches(chord, root, mode, prev)
        where = f"{mode}/{label}: блок {ch}"
        check(len(ch) == piano.VOICES, f"{where} из {len(ch)} голосов")
        check(
            piano.BLOCK_LO <= ch[0] and ch[-1] <= piano.BLOCK_HI,
            f"{where} вне окна C3..F#4",
        )
        check(
            set(p % 12 for p in ch) <= chord.pcs(), f"{where} содержит ноту вне {chord}"
        )
        check(ch[0] >= piano.bass_pitch(chord), f"{where} ниже баса левой руки")
        if prev is not None:
            check(
                abs(ch[0] - prev[0]) <= 4,
                f"{where}: низ прыгнул на {abs(ch[0] - prev[0])} от {prev}",
            )
            check(
                abs(ch[-1] - prev[-1]) <= 5,
                f"{where}: верх прыгнул на {abs(ch[-1] - prev[-1])} от {prev}",
            )
        prev = ch


def check_harmony():
    """Регистры пианино: блок в C3..F#4, бас в C2..C3 без больших скачков."""
    root = 48 + KEY_PC["C"]
    foreach = [(m, d) for m in MODES for d in range(7)]
    for mode, deg in foreach:
        chord = diatonic_chord(root, mode, deg)
        ch = piano.chord_pitches(chord, root, mode)
        check(len(ch) == piano.VOICES, f"{mode}: блок {ch} из {len(ch)} голосов")
        check(
            set(p % 12 for p in ch) <= chord.pcs(),
            f"{mode}: в блоке {ch} есть нота вне {chord}",
        )
    for mode, pools in pat.PROG_POOLS.items():
        for pool in pools:
            _check_blocks(mode, pool, root, "прогрессия")
    for mode, pools in pat.TURNAROUND_POOLS.items():
        for pool in pools:
            _check_blocks(mode, pool, root, "оборот")
    for mode, pools in pat.BORROWED_PROGS.items():
        for pool in pools:
            _check_blocks(mode, pool, root, "заимствованная прогрессия")
    for mode, pools in pat.BORROWED_TURNAROUNDS.items():
        for pool in pools:
            _check_blocks(mode, pool, root, "заимствованный оборот")
    for mode, pools in pat.PROG_POOLS.items():
        for pool in pools + pat.TURNAROUND_POOLS[mode]:
            bass = None
            seq = []
            for spec in pool:
                bass = piano.bass_pitch(chord_of(root, mode, spec), bass)
                seq.append(bass)
            check(
                piano.BASS_LO <= min(seq) and max(seq) <= piano.BASS_HI,
                f"{mode}: бас {seq} вне C2..C3",
            )
            steps = [abs(a - b) for a, b in zip(seq, seq[1:], strict=False)]
            check(
                not steps or max(steps) <= 10,
                f"{mode}: бас прыгает на {max(steps)} полутонов в {seq}",
            )
    for mode, pools in pat.BORROWED_PROGS.items():
        for pool in pools:
            bass = None
            seq = []
            for spec in pool:
                bass = piano.bass_pitch(chord_of(root, mode, spec), bass)
                seq.append(bass)
            check(
                piano.BASS_LO <= min(seq) and max(seq) <= piano.BASS_HI,
                f"{mode}: заимствованный бас {seq} вне C2..C3",
            )
            steps = [abs(a - b) for a, b in zip(seq, seq[1:], strict=False)]
            check(
                not steps or max(steps) <= 10,
                f"{mode}: заимствованный бас прыгает на {max(steps)} полутонов в {seq}",
            )
    for mode, pools in pat.BORROWED_TURNAROUNDS.items():
        for pool in pools:
            bass = None
            seq = []
            for spec in pool:
                bass = piano.bass_pitch(chord_of(root, mode, spec), bass)
                seq.append(bass)
            check(
                piano.BASS_LO <= min(seq) and max(seq) <= piano.BASS_HI,
                f"{mode}: заимствованный оборот {seq} вне C2..C3",
            )
            steps = [abs(a - b) for a, b in zip(seq, seq[1:], strict=False)]
            check(
                not steps or max(steps) <= 10,
                f"{mode}: заимствованный оборот прыгает на {max(steps)} "
                f"полутонов в {seq}",
            )
    for mode, chords in pat.BORROWED_CHORDS.items():
        for spec in chords:
            try:
                chord_of(root, mode, spec)
            except ValueError as e:
                check(False, f"{mode}: заимствованный аккорд {spec} не строится: {e}")
            else:
                check(True, "")


def check_walking():
    """Ходячий бас: ступени в C2..B2, шаг <= 5, подход в следующий такт."""
    walks = [n for n in pat.PIANO_FIGURES if n.startswith("walk")]
    check(len(walks) >= 2, f"PIANO_FIGURES: ходячих фактур {walks}")
    for name in walks:
        check(
            pat.PIANO_WEIGHTS[name] == 2,
            f"PIANO_WEIGHTS[{name}]: ходячий бас должен идти с весом 2",
        )
        check(
            known_role(pat.PIANO_FIGURES[name][-1][0])
            and pat.PIANO_FIGURES[name][-1][0].startswith("ap"),
            f"PIANO_FIGURES[{name}]: такт кончается не подходом",
        )
    root = 48 + KEY_PC["C"]
    pools = [(m, "прогрессия", p) for m, ps in pat.PROG_POOLS.items() for p in ps] + [
        (m, "оборот", p) for m, ps in pat.TURNAROUND_POOLS.items() for p in ps
    ]
    for mode, label, pool in pools:
        chords = [chord_of(root, mode, spec) for spec in pool]
        for a, b in zip(chords, [*chords[1:], None], strict=True):
            for name in walks:
                bar, _bass, _ch = piano.piano_bar(
                    a, pat.PIANO_FIGURES[name], root, mode, None, next_chord=b
                )
                low = [(pos, m) for pos, _d, m, _v in bar if m <= piano.BASS_HI]
                where = f"{mode}/{label}/{name}: {[m for _p, m in low]}"
                check(
                    all(piano.BASS_LO <= m <= piano.BASS_HI for _p, m in low),
                    f"{where}: ступень вне C2..C3",
                )
                # шаг линии меряем по звучанию (питч-классам): окно — одна
                # октава, перенос через C3 — не скачок линии
                n_ap = len(
                    [r for r, _d in pat.PIANO_FIGURES[name] if r.startswith("ap")]
                )
                line = low[:-n_ap] if n_ap else low
                steps = [
                    min(abs(m1 - m2), 12 - abs(m1 - m2))
                    for (_p1, m1), (_p2, m2) in zip(line, line[1:], strict=False)
                ]
                check(
                    not steps or max(steps) <= 5,
                    f"{where}: шаг линии {max(steps)} > 5 полутонов",
                )
                check(
                    any(p == 0 and m <= piano.BASS_HI for p, m in low),
                    f"{where}: нет баса на первой доле",
                )
                if b is not None and n_ap:
                    want = piano.bass_degree(0, b, root, mode, low[-1][1])
                    for role, (p, m) in zip(
                        [r for r, _d in pat.PIANO_FIGURES[name] if r.startswith("ap")],
                        low[-n_ap:],
                    ):
                        step = int(role[2:]) if role[2:] else 1
                        d = min(abs(m - want), 12 - abs(m - want))
                        check(
                            d == step,
                            f"{where}: подход {m} в {d} полутонах "
                            f"от {want}, ждали {step}",
                        )


def check_modes():
    """У каждого лада есть полные пулы и рабочий plagal (такты 7–8 IV -> I)."""
    for mode in MODES:
        check(mode in pat.PROG_POOLS, f"{mode}: нет пула прогрессий")
        check(mode in pat.TURNAROUND_POOLS, f"{mode}: нет пула оборотов")
        check(mode in pat.CADENCE, f"{mode}: нет таблицы каденций")
        check(
            6 <= len(pat.PROG_POOLS[mode]) <= 16,
            f"{mode}: прогрессий {len(pat.PROG_POOLS[mode])}, ждали 6–16",
        )
        if mode in NEW_MODES:
            check(
                len(pat.PROG_POOLS[mode]) >= 14,
                f"{mode}: прогрессий {len(pat.PROG_POOLS[mode])}, ждали 14–16",
            )
            check(
                5 <= len(pat.BORROWED_CHORDS[mode]) <= 7,
                f"{mode}: заимствованных аккордов "
                f"{len(pat.BORROWED_CHORDS[mode])}, ждали 5–7",
            )
            base = NEW_MODE_TURNAROUNDS[mode]
            check(
                13 <= len(base) <= 16,
                f"{mode}: базовых оборотов {len(base)}, ждали 13–14",
            )
            check(
                len(pat.TURNAROUND_POOLS[mode]) >= len(base),
                f"{mode}: цветные обороты потерялись в пуле",
            )
        check(
            set(pat.CADENCE[mode])
            == {
                "authentic",
                "plagal",
                "half",
                "deceptive",
                "open",
                "modal",
                "backdoor",
            },
            f"{mode}: каденции {sorted(pat.CADENCE[mode])}",
        )
        # полный прогон секции: такты 7–8 действительно IV -> I
        root = 48 + KEY_PC["C"]
        lo, hi = mg.deg_range(root, STRING_LO[4], mg.MEL_HI, mode)
        for seed in (1, 2, 3):
            sec = section.gen_section(
                random.Random(seed), root, lo, hi, mode, "plagal", lo + 2
            )
            check(
                spec_degree(sec["chords"][13]) == 3
                and spec_degree(sec["chords"][15]) == 0,
                f"{mode}: plagal seed {seed} дал такты 7–8 "
                f"{sec['chords'][12:]} вместо IV -> I",
            )
        # заимствованные пулы: те же требования и рабочий plagal
        check(mode in pat.BORROWED_PROGS, f"{mode}: нет заимствованных прогрессий")
        check(mode in pat.BORROWED_TURNAROUNDS, f"{mode}: нет заимствованных оборотов")
        check(
            6 <= len(pat.BORROWED_PROGS[mode]) <= 10,
            f"{mode}: заимствованных прогрессий "
            f"{len(pat.BORROWED_PROGS[mode])}, ждали 6–10",
        )
        check(
            6 <= len(pat.BORROWED_TURNAROUNDS[mode]) <= 10,
            f"{mode}: заимствованных оборотов "
            f"{len(pat.BORROWED_TURNAROUNDS[mode])}, ждали 6–10",
        )
        for seed in (1, 2, 3):
            with forced_borrowed():
                sec = section.gen_section(
                    random.Random(seed),
                    root,
                    lo,
                    hi,
                    mode,
                    "plagal",
                    lo + 2,
                    borrow_mode="auto",
                )
            check(
                spec_degree(sec["chords"][13]) == 3
                and spec_degree(sec["chords"][15]) == 0,
                f"{mode}: заимствованный plagal seed {seed} дал такты "
                f"7–8 {sec['chords'][12:]} вместо IV -> I",
            )
        # modal/backdoor: 8-й такт — bVII (тоника + 10 полутонов),
        # у backdoor 7-й такт — минорная субдоминанта (iv → bVII)
        bvii = (root + 10) % 12
        for kind in pat.CADENCE_NEW:
            chord = chord_of(root, mode, pat.CADENCE[mode][kind])
            check(
                chord.root_pc == bvii and chord.kind == "maj",
                f"{mode}: {kind} должен ставить bVII, а ставит {chord}",
            )
        prep = pat.CADENCE_PREV["backdoor"]
        check(
            spec_degree(prep) == 3, f"CADENCE_PREV[backdoor]: ступень {prep} вместо iv"
        )
        for seed in (1, 2, 3):
            for kind in pat.CADENCE_NEW:
                sec = section.gen_section(
                    random.Random(seed), root, lo, hi, mode, kind, lo + 2
                )
                check(
                    chord_of(root, mode, sec["chords"][15]).root_pc == bvii,
                    f"{mode}: {kind} seed {seed} дал в такте 8 "
                    f"{sec['chords'][15]} вместо bVII",
                )
            sec = section.gen_section(
                random.Random(seed), root, lo, hi, mode, "backdoor", lo + 2
            )
            check(
                spec_degree(sec["chords"][13]) == 3
                and chord_of(root, mode, sec["chords"][13]).kind == "min",
                f"{mode}: backdoor seed {seed} дал в такте 7 "
                f"{sec['chords'][13]} вместо iv",
            )


def check_mode_names():
    """Лады различимы в имени файла и в подписи (ловушка 1).

    Суффикс и заголовок лада — часть формата: два лада с одним суффиксом
    перезаписывали бы один файл, а два с одной подписью — путали GUI.
    """
    check(
        set(mg.MODE_SUFFIX) == set(MODES),
        f"MODE_SUFFIX: нет записи для ладов {sorted(set(MODES) - set(mg.MODE_SUFFIX))}",
    )
    check(
        set(mg.MODE_TITLE) == set(MODES),
        f"MODE_TITLE: нет записи для ладов {sorted(set(MODES) - set(mg.MODE_TITLE))}",
    )
    suffixes = [mg.MODE_SUFFIX[m] for m in MODES]
    check(
        len(set(suffixes)) == len(suffixes),
        f"MODE_SUFFIX: суффиксы не уникальны: {suffixes}",
    )
    titles = [mg.MODE_TITLE[m] for m in MODES]
    check(
        len(set(titles)) == len(titles), f"MODE_TITLE: подписи не уникальны: {titles}"
    )
    for mode in MODES:
        others = [m for m in MODES if m != mode]
        base = ("C", mode, 8, "aa", 4, 1)
        for other in others:
            check(
                mg.file_stem(*base) != mg.file_stem("C", other, 8, "aa", 4, 1),
                f"file_stem: {mode} и {other} дают одинаковое имя",
            )
            # мажор без суффикса не должен совпадать с другим ладом
            check(
                mg.MODE_SUFFIX[mode] != mg.MODE_SUFFIX[other],
                f"MODE_SUFFIX: {mode} и {other} с одним суффиксом",
            )


def check_names():
    """Имя кодирует параметры и не зависит от темпа воспроизведения."""
    base = ("C", "major", 8, "aa", 4, 1)
    check(
        "bpm" not in mg.file_stem(*base),
        "file_stem: темп воспроизведения попал в имя файла",
    )

    off = mg.file_stem(*base, borrowed="off")
    auto = mg.file_stem(*base, borrowed="auto")
    check(off != auto, "file_stem: off/auto дают одинаковое имя")
    check("_borrow-off" in off, "file_stem: borrowed=off не попал в имя")
    check("_borrow-auto" in auto, "file_stem: borrowed=auto не попал в имя")


def check_cadences():
    """Новые каденции — только ответ повтора, доля 15–20 %, финал закрыт."""
    kinds = pat.CADENCE_REPLIES
    total = sum(pat.CADENCE_WEIGHTS[k] for k in kinds)
    share = sum(pat.CADENCE_WEIGHTS[k] for k in pat.CADENCE_NEW) / total
    check(
        0.15 <= share <= 0.20,
        f"CADENCE_WEIGHTS: доля новых видов {share:.1%} вне 15–20 %",
    )
    draws = [
        cadence.cadence_for(1, 3, "repeat", True, random.Random(s)) for s in range(600)
    ]
    got = sum(1 for k in draws if k in pat.CADENCE_NEW) / len(draws)
    check(
        abs(got - share) <= 0.04,
        f"cadence_for: новых видов {got:.1%}, ждали ~{share:.1%}",
    )

    # отвечают только повторные секции; последняя — open (close=True)
    # или authentic (close=False), тема и середина — half
    for seed in range(20):
        for sections in (2, 3, 4, 5):
            for role in ("theme", "bridge", "contrast", "variation", "solo"):
                check(
                    cadence.cadence_for(0, sections, role, True, random.Random(seed))
                    == "half",
                    f"cadence_for: {role} должен получать half",
                )
            check(
                cadence.cadence_for(
                    sections - 1, sections, "repeat", True, random.Random(seed)
                )
                == "open",
                "cadence_for: последняя секция при close=True — open",
            )
            check(
                cadence.cadence_for(
                    sections - 1, sections, "repeat", False, random.Random(seed)
                )
                == "authentic",
                "cadence_for: последняя секция при close=False — authentic",
            )

    # настоящие мелодии: новые виды реально доходят до повторных секций
    root = 48 + KEY_PC["C"]
    seen = set()
    for form, bars in (("rondo", 40), ("abab", 32), ("aaba", 32)):
        for seed in range(1, 41):
            _n, prog, _lo, _hi = section.gen_melody(
                seed, root, bars, close=True, form=form
            )
            plan = forms.section_plan(form, bars // 8)
            for s, (_material, role) in enumerate(plan):
                if role != "repeat" or s == len(plan) - 1:
                    continue
                b7, b8 = prog[s * 16 + 13], prog[s * 16 + 15]
                if b8 != chord_of(root, "major", pat.CADENCE["major"]["modal"]):
                    continue
                # у backdoor 7-й такт — iv, у modal — то, что было в обороте
                if b7.kind == "min" and b7.root_pc == (root + 5) % 12:
                    seen.add("backdoor")
                else:
                    seen.add("modal")
    check(
        seen == set(pat.CADENCE_NEW),
        f"повторные секции не дали новых каденций: {sorted(seen)}",
    )


# Пары, на которых проверяется сам файл: тональности с теоретическим
# написанием (mido знает только <= 7 знаков) плюс модальные лады, у которых
# тоника знака — родительский мажор (сдвиг MODE_SIGNATURE_OFFSET).
KEY_SIGNATURE_FILES = (
    ("C", "major"),
    ("G#", "major"),  # пишется Ab
    ("D#", "major"),  # пишется Eb
    ("Db", "minor"),  # пишется C#m
    ("Gb", "minor"),  # пишется F#m
    ("A", "mixolydian"),  # сдвиг -7: знак D
    ("C", "dorian"),  # сдвиг -2: знак Bb
    ("F#", "lydian"),  # сдвиг -5: знак B
)


def check_key_signatures():
    """Любая тональность из KEY_PC даёт знак, который читается обратно.

    mido знает только знаки с <= 7 диезами/бемолями, а в KEY_PC есть
    теоретические написания (G#/D#/A# мажор, Db/Gb минор) — раньше такой
    запрос падал с ValueError уже на записи файла. У хаб было 17 тональностей
    вместо 12 в GUI, поэтому он и ловил этот баг.

    Таблицы сверяются на всём KEY_PC × MODES (это чистые функции), а файл
    пишется и перечитывается только на KEY_SIGNATURE_FILES: 96 генераций
    ради одного meta-события стоили больше, чем весь прогон до них.
    """
    for key in KEY_PC:
        for mode in MODES:
            # лад от запрошенной тоники совпадает с SCALES[mode]
            root = 48 + KEY_PC[key]
            check(
                scale_pcs(root, mode)
                == frozenset((KEY_PC[key] + s) % 12 for s in SCALES[mode]),
                f"{key}/{mode}: питч-классы лада не совпадают с SCALES[{mode!r}]",
            )

            want = key_signature(key, mode)
            name = want[:-1] if want.endswith("m") else want
            expected = (KEY_PC[key] + MODE_SIGNATURE_OFFSET[mode]) % 12
            check(
                KEY_PC.get(name) == expected,
                f"key_signature({key!r}, {mode!r}) = {want!r}: "
                f"ожидали тонику с pc {expected}, а не "
                f"{KEY_PC.get(name)}",
            )

    with tempfile.TemporaryDirectory() as tmp:
        for i, (key, mode) in enumerate(KEY_SIGNATURE_FILES):
            want = key_signature(key, mode)
            info = mg.generate(
                outdir=os.path.join(tmp, f"c{i}"),
                key=key,
                mode=mode,
                seed=3,
                bpm=96,
                bars=8,
            )
            got = [
                msg.key
                for track in MidiFile(info["path"]).tracks
                for msg in track
                if msg.type == "key_signature"
            ]
            check(got == [want], f"{key}/{mode}: в файле знак {got}, ждали {want!r}")


def check_tempo_in_file():
    """bpm пишется в set_tempo, но ноты и имя от него не зависят."""
    params = dict(seed=13, key="G", bars=16)
    with tempfile.TemporaryDirectory() as tmp:
        runs = []
        for bpm in (60, 96, 150):
            outdir = os.path.join(tmp, str(bpm))
            info = mg.generate(outdir=outdir, bpm=bpm, **params)
            runs.append((bpm, info))
        check(
            len({i["name"] for _b, i in runs}) == 1,
            f"bpm попал в имя файла: {sorted(i['name'] for _b, i in runs)}",
        )
        check(len({md5(i["path"]) for _b, i in runs}) == 3, "bpm не попал в байты MIDI")
        streams = [tracks(i["path"]) for _b, i in runs]
        check(streams[0] == streams[1] == streams[2], "bpm меняет поток нот в MIDI")
        for bpm, info in runs:
            want_tempo = round(60_000_000 / bpm)
            marks = tempo_marks(info["path"])
            check(
                marks == [want_tempo],
                f"{info['name']}: set_tempo {marks} вместо [{want_tempo}]",
            )
            check(
                info["bpm"] == bpm, f"{info['name']}: bpm = {info['bpm']} вместо {bpm}"
            )
            want_secs = info["total_bars"] * 4 * 60 / bpm
            check(
                abs(info["secs"] - want_secs) < 1e-9,
                f"{info['name']}: secs {info['secs']} вместо {want_secs}",
            )
        secs = {bpm: info["secs"] for bpm, info in runs}
        check(len(set(secs.values())) == 3, f"secs не зависит от темпа: {secs}")


def check_generation():
    with tempfile.TemporaryDirectory() as tmp:
        for i, cfg in enumerate(CONFIGS):
            params = dict(DEFAULTS, **cfg)
            outdir = os.path.join(tmp, f"c{i}")
            info = mg.generate(outdir=outdir, **cfg)
            name = os.path.basename(info["path"])[:-4]
            check(os.path.exists(info["path"]), f"{name}: нет MIDI")
            check(
                name
                == mg.file_stem(
                    params["key"],
                    params["mode"],
                    params["bars"],
                    info["form"],
                    params["strings"],
                    info["seed"],
                    n16=params.get("n16"),
                    borrowed=params["borrowed"],
                ),
                f"{name}: имя не совпадает с file_stem()",
            )
            check(
                info["guitar_notes"] == info["notes"],
                f"{name}: guitar_notes не равно melody",
            )
            check(
                info["borrowed"] == params["borrowed"],
                f'{name}: info["borrowed"] = {info["borrowed"]} '
                f"вместо {params['borrowed']}",
            )
            if params["borrowed"] == "off":
                check(
                    info["borrowed_chords"] == 0,
                    f"{name}: при off нашлись заимствованные аккорды "
                    f"({info['borrowed_chords']})",
                )
            else:
                check(
                    isinstance(info["borrowed_chords"], int)
                    and info["borrowed_chords"] >= 0,
                    f'{name}: info["borrowed_chords"] = {info["borrowed_chords"]}',
                )
            expect = params["bars"] + pat.INTRO_BARS + pat.OUTRO_BARS
            check(
                info["total_bars"] == expect,
                f"{name}: {info['total_bars']} тактов вместо {expect}",
            )
            check(info["final_dur"] == 16, f"{name}: финал не выдержан 16/16")

            gtr, piano = tracks(info["path"])[:2]
            total = info["total_bars"]
            check(len(gtr) > 10, f"{name}: подозрительно мало нот")
            check(
                len(gtr) == info["notes"],
                f"{name}: в Guitar {len(gtr)} нот, а melody = {info['notes']}",
            )
            # две разные высоты могут звучать одновременно; одна и та же — нет
            check(
                overlaps(gtr) is None,
                f"{name}: перекрытие нот одной высоты ({overlaps(gtr)})",
            )
            check(
                all(0 <= s < total * BAR_TICKS for s, _e, _n in gtr),
                f"{name}: нота за пределами формы",
            )

            check(
                overlaps(piano) is None,
                f"{name}: пианино перекрывает ноту {overlaps(piano)}",
            )
            check(
                unison_with(gtr, piano) is None,
                f"{name}: пианино дублирует гитару в унисон "
                f"({unison_with(gtr, piano)})",
            )
            check(
                all(0 <= s < total * BAR_TICKS for s, _e, _n in piano),
                f"{name}: нота пианино за пределами формы",
            )
            per_bar = {}
            for s, _e, _n in piano:
                b = s // BAR_TICKS
                per_bar[b] = per_bar.get(b, 0) + 1
            music_end = info["intro_bars"] + info["music_bars"]
            thin = [
                b
                for b in range(total)
                if per_bar.get(b, 0) < (2 if b < music_end else 1)
            ]
            check(not thin, f"{name}: пианино молчит в тактах {thin}")

            sounding = {s // BAR_TICKS for s, _e, _n in gtr}
            # во вступлении гитара молчит — тему начинает форма
            empty = [b for b in range(info["intro_bars"], total) if b not in sounding]
            check(not empty, f"{name}: пустые такты {empty}")


def check_piano_texture():
    """Пианино — перебор: без аккордовых ударов, с четвертью как пределом.

    Фактуры в \u00abстатике\u00bb уже проверяет `check_patterns()`; здесь играется
    настоящий трек, поэтому проверка ловит то, что видно только в MIDI:
    авто-бас на первой доле, разрезание по 3-й доле и `avoid_unison()`.
    Одновременные ноты допустимы только в одном случае — вступление левой
    руки (бас или бас октавой): оно бывает только на первой доле и на
    3-й, когда там меняется гармония. Проверка по интервалу была бы
    ошибочной: `avoid_unison()` может сдвинуть бас на октаву вверх, и
    пара бас+нота перестаёт быть октавой.
    """
    with tempfile.TemporaryDirectory() as tmp:
        for i, cfg in enumerate(CONFIGS):
            info = mg.generate(outdir=os.path.join(tmp, f"p{i}"), **cfg)
            name = os.path.basename(info["path"])[:-4]
            _gtr, keys = tracks(info["path"])[:2]
            music_end = info["intro_bars"] + info["music_bars"]
            per_bar, starts = {}, {}
            for s, e, n in keys:
                bar = s // BAR_TICKS
                per_bar.setdefault(bar, []).append((s, e, n))
                starts.setdefault(s, []).append(n)
            for s, group in starts.items():
                if len(group) < 2 or s >= music_end * BAR_TICKS:
                    continue  # в финале живёт единственный блок
                check(
                    len(group) == 2 and s % BAR_TICKS in (0, BEAT * 2 * S48),
                    f"{name}: одновременных нот {group} на тике {s} — не перебор",
                )
            for b in range(info["intro_bars"], music_end):
                bar = per_bar.get(b, [])
                attacks = len({s for s, _e, _n in bar})
                check(
                    attacks >= 4,
                    f"{name}: в такте {b + 1} всего {attacks} атак пианино",
                )
                long = [(s, e - s) for s, e, _n in bar if e - s > BEAT * S48]
                check(not long, f"{name}: в такте {b + 1} нота длиннее четверти {long}")


def check_piano_pairs():
    """Пары тактов: второй рисунок — вариация первого из `PIANO_PAIRS`.

    Аккомпанемент выбирается парой, а не броском на такт: 8-тачка — это пары
    (1–2), (3–4), (5–6) и подводка в 8-м такте (`PIANO_LEAD`). Проверяется
    готовый выбор, а не только данные: рисунки набора различаются по форме
    (`check_patterns()`), поэтому фактуру можно назвать по её виду и
    восстановить, что было выбрано. Отдельно проверяется, что линии баса
    действительно слышна в выборе: восходящий бас сдвигает перебор вверх
    заметно чаще, чем нисходящий.
    """
    by_fig = {tuple((r, d) for r, d in f): n for n, f in pat.PIANO_FIGURES.items()}
    check(
        len(by_fig) == len(pat.PIANO_FIGURES),
        "PIANO_FIGURES: две фактуры совпали по форме",
    )
    pairs = {frozenset(p) for p in pat.PIANO_PAIRS}
    check(len(pairs) == len(pat.PIANO_PAIRS), "PIANO_PAIRS: пара повторяется")
    working = {n for n, w in pat.PIANO_WEIGHTS.items() if w > 0}
    check(
        {n for p in pat.PIANO_PAIRS for n in p} == working,
        "PIANO_PAIRS: рабочий рисунок не попадает ни в одну пару",
    )
    check(
        {1, -1, 0} <= set(pat.PIANO_DIRECTION.values()),
        "PIANO_DIRECTION: в наборе нет восходящих или нисходящих рисунков",
    )
    check(
        all(pat.PIANO_ATTACKS[a] <= 5 for a, _b in pat.PIANO_INTROS),
        "PIANO_INTROS: первый такт вступления плотнее первой пары темы",
    )

    rise = [38, 40, 41, 43, 45, 47, 48, 40, 43, 46, 48, 44]
    fall = rise[::-1]
    dirs = {"rise": [0, 0], "fall": [0, 0]}  # [за басом, против]
    sparse = 0
    for label, line in (("rise", rise), ("fall", fall)):
        want = 1 if label == "rise" else -1
        for seed in range(1, 13):
            figs = piano.piano_figures(
                12, 8, random.Random(seed), intro_bars=2, bass_line=line
            )
            got = [by_fig[tuple((r, d) for r, d in f)] for f in figs]
            where = f"piano_figures(бас {label}, seed {seed})"
            check(got[-2:] == ["block", "block"], f"{where}: финал не block")
            check(got[9] in pat.PIANO_LEAD, f"{where}: 8-й такт не подводка ({got[9]})")
            for pos in (0, 2, 4, 6):
                start = 2 + pos
                a, b = got[start], got[start + 1]
                if pos < 6:  # в паре с 8-м тактом живёт подводка
                    check(
                        frozenset((a, b)) in pairs,
                        f"{where}: такты {pos + 1}–{pos + 2} — {a} + {b} "
                        "не пара из PIANO_PAIRS",
                    )
                d = pat.PIANO_DIRECTION[a]
                if d:
                    dirs[label][d != want] += 1
            seq = [frozenset((got[2 + p], got[3 + p])) for p in (0, 2, 4)]
            check(
                all(x != y for x, y in zip(seq, seq[1:])),
                f"{where}: пара повторилась подряд",
            )
            # плотность фильтрует, а не штрафует: 1–2-й такт 8-тачки
            # разрежены, 3–6-й рабочие, 7-й плотнее
            sparse += all(pat.PIANO_ATTACKS[got[2 + p]] <= 5 for p in (0, 1))
            check(
                not any(pat.PIANO_ATTACKS[got[2 + p]] > 8 for p in (2, 3)),
                f"{where}: плотный рисунок в середине 8-тачки ({got[4]}, {got[5]})",
            )
    check(
        sparse == 24,
        f"piano_figures: разрежённое начало 8-тачки только в {sparse}/24 прогонов",
    )
    # направление — предпочтение, а не запрет: нейтральные рисунки (ходячий
    # бас, альбертиевы, блок) разрешены всегда, а противоположных должно
    # быть заметно меньше, чем согласных
    for label in ("rise", "fall"):
        agree, against = dirs[label]
        check(
            against * 2 < agree,
            f"piano_figures({label}): перебор против баса не реже согласного "
            f"(за басом {agree}, против {against})",
        )


def check_articulation():
    """Гитара: velocity из позиции (акцент + дуга), 16-е — стаккато."""
    span = 16 * BAR_S48  # 16 тактов в 1/48
    strong = guitar.guitar_velocity(0, span)
    eighth = guitar.guitar_velocity(2 * BEAT, span)
    # дробные позиции: 16-я и позиции между сетками
    offs = [guitar.guitar_velocity(p, span) for p in (3, 4, 2, 5, 7, 8)]
    check(
        strong > eighth > max(offs),
        f"guitar_velocity: акцент не сходится: {strong}/{eighth}/{max(offs)}",
    )
    # дуга: одинаковые по акценту позиции, но разные части пьесы
    early = guitar.guitar_velocity(3, span)
    middle = guitar.guitar_velocity(8 * BAR_S48 + 3, span)
    late = guitar.guitar_velocity(15 * BAR_S48 + 3, span)
    check(
        middle > early > late,
        f"guitar_velocity: дуга {early}/{middle}/{late} не "
        f"«громче к середине, тише к концу»",
    )
    sweep = [guitar.guitar_velocity(p, span) for p in range(span)]
    check(
        min(sweep) >= guitar.GUITAR_VEL_LO and max(sweep) <= guitar.GUITAR_VEL_HI,
        f"guitar_velocity: {min(sweep)}..{max(sweep)} вне "
        f"{guitar.GUITAR_VEL_LO}..{guitar.GUITAR_VEL_HI}",
    )
    check(min(sweep) > 0, "guitar_velocity: нулевая velocity = note_off")
    check(
        guitar.guitar_gate(3) == guitar.STACCATO_TICKS < S16,
        f"guitar_gate(16-я) = {guitar.guitar_gate(3)}: "
        f"ждали ровно {guitar.STACCATO_TICKS} тиков (1/32)",
    )
    check(
        guitar.STACCATO_TICKS % (S16 // 4) == 0,
        "guitar_gate: стаккато должно сидеть на сетке 1/32",
    )
    check(guitar.guitar_gate(6) == 6 * S48, "guitar_gate: восьмая сжата")
    check(
        guitar.guitar_gate(BAR_S48) == BAR_S48 * S48,
        "guitar_gate: выдержанная тоника не должна сокращаться",
    )
    with tempfile.TemporaryDirectory() as tmp:
        for bars in (8, 16):
            info = mg.generate(outdir=os.path.join(tmp, f"b{bars}"), seed=5, bars=bars)
            name = os.path.basename(info["path"])[:-4]
            gtr = track_events(info["path"])[0]
            full = info["total_bars"] * BAR_S48
            check(
                all(
                    v == guitar.guitar_velocity(s // S48, full) for s, _e, _n, v in gtr
                ),
                f"{name}: velocity в файле не совпадает с guitar_velocity",
            )
            check(
                len({v for _s, _e, _n, v in gtr}) > 3,
                f"{name}: velocity одинаковой у всей мелодии",
            )
            short = [(s, e, v) for s, e, _n, v in gtr if e - s <= guitar.STACCATO_TICKS]
            check(short, f"{name}: ни одной стаккато-16-й")
            check(
                all(e - s <= guitar.STACCATO_TICKS for s, e, _v in short),
                f"{name}: снятие 16-х не 1/32 "
                f"({sorted({e - s for s, e, _v in short})})",
            )
            check(
                gtr[-1][1] - gtr[-1][0] == 16 * S16,
                f"{name}: последняя нота не выдержана 16/16",
            )
            acc = [v for s, _e, _n, v in gtr if (s // S48) % BEAT == 0]
            off = [v for s, _e, _n, v in gtr if (s // S48) % BEAT]
            check(
                acc and off and sum(acc) / len(acc) > sum(off) / len(off),
                f"{name}: средний акцент на долях не выше дробных",
            )


def _melody_md5(entry):
    """Хэш выхода `gen_melody()` для записи эталона."""
    extra = {"borrow_mode": entry["borrowed"]} if "borrowed" in entry else {}
    notes, _prog, _lo, _hi = section.gen_melody(
        entry["seed"],
        48 + KEY_PC[entry["key"]],
        entry["bars"],
        close=True,
        lo=STRING_LO[entry["strings"]],
        mode=entry["mode"],
        form=entry["form"],
        **extra,
    )
    return hashlib.md5(repr(notes).encode()).hexdigest()


@pytest.mark.parametrize("entry", GOLDEN_CASES, ids=_golden_case_id)
def check_golden_melody(entry):
    """Тот же сид — та же мелодия; поток rng режется по секциям (ловушка 5)."""
    got = _melody_md5(entry)
    if _updating():
        data = _golden()
        for bucket in ("melody", "borrowed"):
            for stored in data[bucket]:
                if stored == entry:
                    stored["md5"] = got
        _save_golden(data)
        return
    check(
        got == entry["md5"],
        f"seed {entry['seed']}, {entry['bars']} тактов, {entry['mode']}: "
        f"мелодия изменилась ({got} вместо {entry['md5']}); "
        f"намеренно — `pytest --update-golden`",
    )


def check_golden_midi():
    """Хэш MIDI на конфиг: ловит «мелодия стала другой», а не только недетерминизм."""
    data = _golden()
    changed = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, cfg in enumerate(CONFIGS):
            info = mg.generate(outdir=os.path.join(tmp, f"g{i}"), **cfg)
            got = md5(info["path"])
            want = data["midi"].get(f"c{i}")
            if got != want:
                changed.append((i, cfg, got, want))
    if _updating():
        for i, _cfg, got, _want in changed:
            data["midi"][f"c{i}"] = got
        _save_golden(data)
        return
    check(
        not changed,
        "MIDI изменился на конфигах "
        + ", ".join(f"c{i}" for i, *_ in changed)
        + "; намеренно — `pytest --update-golden`",
    )


def check_chord_markers():
    """Chords are marker events of the first track on the half-bar grid."""
    with tempfile.TemporaryDirectory() as tmp:
        for i, cfg in enumerate(CONFIGS):
            info = mg.generate(outdir=os.path.join(tmp, f"m{i}"), **cfg)
            name = os.path.basename(info["path"])
            markers = chord_markers(info["path"])
            check(markers, f"{name}: нет маркеров аккордов")
            ticks = [t for t, _text in markers]
            check(ticks[0] == 0, f"{name}: первый аккорд не на тике 0")
            check(
                ticks == sorted(set(ticks)),
                f"{name}: маркеры не по возрастанию ({ticks[:5]})",
            )
            half = BAR_TICKS // 2
            check(
                all(t % half == 0 for t in ticks),
                f"{name}: маркер вне сетки полутакта ({ticks})",
            )
            check(
                all(0 <= t < info["total_bars"] * BAR_TICKS for t in ticks),
                f"{name}: маркер за пределами формы",
            )
            texts = [text for _t, text in markers]
            check(
                all(a != b for a, b in zip(texts, texts[1:])),
                f"{name}: повторный маркер подряд",
            )
            other = [
                msg
                for track in MidiFile(info["path"]).tracks[1:]
                for msg in track
                if msg.type == "marker"
            ]
            check(not other, f"{name}: маркер не в первом треке")


ACCOMPANIMENT_POOL = {
    "piano": (0, "Acoustic Grand Piano", "keys"),
    "steel_guitar": (25, "Acoustic Guitar (steel)", "guitar"),
    "nylon_guitar": (24, "Acoustic Guitar (nylon)", "guitar"),
    "clean_guitar": (27, "Electric Guitar (clean)", "guitar"),
    "electric_piano": (4, "Electric Piano 1", "keys"),
    "finger_bass": (33, "Electric Bass (finger)", "bass"),
    "violin": (40, "Violin", "strings"),
    "cello": (42, "Cello", "strings"),
    "pizzicato": (45, "Pizzicato Strings", "strings"),
    "strings": (48, "String Ensemble 1", "strings"),
    "flute": (73, "Flute", "winds"),
    "clarinet": (71, "Clarinet", "winds"),
    "tenor_sax": (66, "Tenor Sax", "winds"),
    "trumpet": (56, "Trumpet", "winds"),
}


def _note_md5(notes):
    return hashlib.md5(
        repr([(n.pitch, n.start, n.dur, n.vel, n.channel) for n in notes]).encode()
    ).hexdigest()


def _track_midi_info(path):
    """Имя, программа/канал и CC до первой ноты плюс ноты каждого трека."""
    infos = []
    for track in MidiFile(path).tracks:
        info = {
            "name": None,
            "program": None,
            "channel": None,
            "controls": {},
            "notes": [],
            "first_note": None,
        }
        t = 0
        for msg in track:
            t += msg.time
            if msg.type == "track_name":
                info["name"] = msg.name
            elif msg.type == "program_change":
                info["channel"] = msg.channel
                if info["first_note"] is None:
                    info["program"] = msg.program
            elif msg.type == "control_change":
                info["channel"] = msg.channel
                if info["first_note"] is None:
                    info["controls"][msg.control] = msg.value
            elif msg.type == "note_on" and msg.velocity > 0:
                if info["first_note"] is None:
                    info["first_note"] = t
                info["notes"].append((t, msg.note, msg.velocity, msg.channel))
                info["channel"] = msg.channel
        infos.append(info)
    return infos


def check_accompaniment_pool():
    """Пул из 14 инструментов: ключи, программы GM, имена и семейства."""
    pool = mg.POOL
    check(len(pool) == 14, f"пул: {len(pool)} инструментов вместо 14")
    got = {inst.key: (inst.program, inst.name, inst.family) for inst in pool}
    check(got == ACCOMPANIMENT_POOL, f"пул: {got}")
    check(len(got) == 14, "пул: ключи инструментов повторяются")
    check(
        len({inst.program for inst in pool}) == 14,
        "пул: программы GM повторяются",
    )
    check(
        mg.BY_KEY == {inst.key: inst for inst in pool},
        "пул: BY_KEY не совпадает с POOL",
    )
    check(
        mg.instrument("flute") == mg.BY_KEY["flute"],
        'instrument("flute") не из пула',
    )
    check(
        set(accompaniment.INSTRUMENT_VOLUME) == set(got),
        "пул: INSTRUMENT_VOLUME покрывает не все ключи",
    )
    check(
        all(0 < value <= 0.74 for value in accompaniment.INSTRUMENT_VOLUME.values()),
        "пул: громкость инструмента вне (0, 0.74]",
    )


def check_accompaniment_selection():
    """Выбор 2–4 дорожек: повторы ≤ 2, порядок детерминирован."""
    sizes = set()
    orders = set()
    repeated = False
    for seed in range(80):
        picked = mg.select_instruments(seed)
        again = mg.select_instruments(seed)
        check(picked == again, f"выбор аккомпанемента: seed {seed} не детерминирован")
        check(
            mg.ACCOMPANIMENT_MIN <= len(picked) <= mg.ACCOMPANIMENT_MAX,
            f"выбор аккомпанемента: seed {seed} дал {len(picked)} дорожек",
        )
        sizes.add(len(picked))
        counts = {}
        for inst in picked:
            check(inst in mg.POOL, f"выбор аккомпанемента: {inst.key} не из пула")
            counts[inst.key] = counts.get(inst.key, 0) + 1
        check(
            max(counts.values()) <= mg.MAX_REPEATS,
            f"выбор аккомпанемента: seed {seed} повторы {counts}",
        )
        repeated = repeated or mg.MAX_REPEATS in counts.values()
        orders.add(tuple(inst.key for inst in picked))
    check(sizes == {2, 3, 4}, f"выбор аккомпанемента: размеры {sorted(sizes)}")
    check(repeated, "выбор аккомпанемента: ни одного повтора инструмента")
    check(len(orders) > 40, f"выбор аккомпанемента: всего {len(orders)} наборов")


def check_accompaniment_base_unchanged():
    """Базовые ноты гитары и пианино совпадают с эталоном до изменения."""
    changed = []
    for entry in _golden()["base"]:
        cfg = {k: v for k, v in entry.items() if k not in ("guitar", "piano")}
        score = mg.compose(mg.Params(**cfg).validate())
        for index, key in ((0, "guitar"), (1, "piano")):
            got = _note_md5(score.tracks[index].notes)
            if got != entry[key]:
                changed.append((entry["seed"], key, got, entry[key]))
    check(
        not changed,
        f"базовые ноты изменились: {changed}",
    )


def check_accompaniment_parts():
    """Дополнительные партии: непустые, по аккорду, LEGATO, свои каналы."""
    for i, cfg in enumerate(CONFIGS):
        score = mg.compose(mg.Params(**dict(DEFAULTS, **cfg)).validate())
        extras = score.tracks[2:]
        check(
            2 <= len(extras) <= 4,
            f"аккомпанемент c{i}: {len(extras)} дополнительных дорожек",
        )
        check(
            score.accompaniments == tuple(t.instrument for t in extras),
            f"аккомпанемент c{i}: список инструментов не совпадает с дорожками",
        )
        for offset, track in enumerate(extras):
            where = f"аккомпанемент c{i} [{track.name}]"
            check(track.notes, f"{where}: пустая партия")
            check(track.channel == 2 + offset, f"{where}: канал {track.channel}")
            check(
                track.articulation is mg.Articulation.LEGATO,
                f"{where}: артикуляция {track.articulation}",
            )
            check(track.instrument in mg.BY_KEY, f"{where}: неизвестный инструмент")
            inst = mg.BY_KEY[track.instrument]
            check(track.program == inst.program, f"{where}: программа {track.program}")
            check(track.name == inst.name, f"{where}: имя {track.name}")
            spans = [(n.start, n.start + n.dur, n.pitch) for n in track.notes]
            check(overlaps(spans) is None, f"{where}: перекрытие {overlaps(spans)}")
            half = BAR_TICKS // 2
            scale = scale_pcs(score.song.root, score.song.mode)
            for n in track.notes:
                check(
                    0 <= n.start < score.total_ticks
                    and n.dur > 0
                    and n.start + n.dur <= score.total_ticks,
                    f"{where}: нота вне формы ({n})",
                )
                check(n.channel == track.channel, f"{where}: канал ноты {n.channel}")
                check(
                    1 <= n.vel <= 112,
                    f"{where}: velocity {n.vel} вне 1..112",
                )
                chord = score.prog[n.start // half]
                pos48 = n.start // S48
                if pos48 % 12 == 0:
                    check(
                        n.pitch % 12 in chord.pcs(),
                        f"{where}: сильная доля {n.pitch} не в аккорде {chord}",
                    )
                else:
                    check(
                        n.pitch % 12 in chord.pcs() or n.pitch % 12 in scale,
                        f"{where}: проходящая нота {n.pitch} вне лада/аккорда",
                    )
                check(
                    n.start // half == (n.start + n.dur - 1) // half,
                    f"{where}: нота пересекает смену полутакта ({n})",
                )


def check_accompaniment_midi():
    """MIDI: 4–6 дорожек, каналы без 9, программы/имена, CC и громкость."""
    with tempfile.TemporaryDirectory() as tmp:
        for i, cfg in enumerate(CONFIGS):
            info = mg.generate(outdir=os.path.join(tmp, f"a{i}"), **cfg)
            name = os.path.basename(info["path"])[:-4]
            selected = mg.select_instruments(info["seed"])
            infos = _track_midi_info(info["path"])
            check(
                4 <= len(infos) <= 6,
                f"{name}: {len(infos)} треков вместо 4–6",
            )
            check(
                len(infos) == 2 + len(selected),
                f"{name}: треков {len(infos)}, выбрано {len(selected)}",
            )
            channels = [track["channel"] for track in infos]
            check(
                channels == list(range(2 + len(selected))),
                f"{name}: каналы {channels}",
            )
            check(9 not in channels, f"{name}: занят канал барабанов 9")
            names = [track["name"] for track in infos]
            check(
                mg.MELODY_MARKER in names[0] and names[0].startswith("Guitar"),
                f"{name}: метка базовой гитары потеряна ({names[0]})",
            )
            check(names[1] == "Piano", f"{name}: имя пианино {names[1]}")
            check(
                names[2:] == [inst.name for inst in selected],
                f"{name}: имена дополнительных {names[2:]}",
            )
            check(
                [track["program"] for track in infos[:2]] == [25, 0],
                f"{name}: программы базы {[t['program'] for t in infos[:2]]}",
            )
            check(
                [track["program"] for track in infos[2:]]
                == [inst.program for inst in selected],
                f"{name}: программы дополнительных",
            )
            for index, track in enumerate(infos):
                where = f"{name} [трек {index}]"
                check(track["first_note"] is not None, f"{where}: нет нот")
                controls = track["controls"]
                check(
                    all(c in controls for c in (7, 11, 10)),
                    f"{where}: CC до первой ноты {sorted(controls)}",
                )
                check(
                    controls[7] == 127 and controls[11] == 127,
                    f"{where}: CC7/CC11 = {controls[7]}/{controls[11]}",
                )
                if index < 2:
                    check(
                        controls[10] == accompaniment.PAN_CENTER,
                        f"{where}: панорама базы {controls[10]}",
                    )
                else:
                    check(
                        accompaniment.PAN_MIN <= controls[10] <= accompaniment.PAN_MAX,
                        f"{where}: панорама {controls[10]}",
                    )
                    prng = mg.rng_for(info["seed"], "accompaniment", index - 2)
                    want = prng.randint(accompaniment.PAN_MIN, accompaniment.PAN_MAX)
                    check(
                        controls[10] == want,
                        f"{where}: панорама {controls[10]} не из потока ({want})",
                    )
            melody_vel = [v for _t, _n, v, _c in infos[0]["notes"]]
            melody_avg = sum(melody_vel) / len(melody_vel)
            for index, track in enumerate(infos[2:], start=2):
                vals = [v for _t, _n, v, _c in track["notes"]]
                check(
                    all(1 <= v <= guitar.GUITAR_VEL_HI for v in vals),
                    f"{name} [трек {index}]: velocity вне 1..112",
                )
                check(
                    max(vals) < max(melody_vel),
                    f"{name} [трек {index}]: max velocity {max(vals)} "
                    f"не ниже мелодии {max(melody_vel)}",
                )
                check(
                    sum(vals) / len(vals) < melody_avg,
                    f"{name} [трек {index}]: средняя velocity не ниже мелодии",
                )


def check_accompaniment_dynamics():
    """Дополнительные дорожки: нарастание входа, затухание, тише потолок."""
    long_runs = 0
    short_runs = 0
    max_vel = 0
    for i, cfg in enumerate(CONFIGS):
        params = mg.Params(**dict(DEFAULTS, **cfg)).validate()
        score = mg.compose(params)
        total48 = score.song.total_bars * BAR_S48
        for track in score.tracks[2:]:
            scale = accompaniment.INSTRUMENT_VOLUME[track.instrument]
            by_bar = {}
            for note in track.notes:
                pos48 = note.start // S48
                by_bar.setdefault(pos48 // BAR_S48, []).append((pos48, note))
            runs = []
            for bar in sorted(by_bar):
                if runs and bar == runs[-1][-1] + 1:
                    runs[-1].append(bar)
                else:
                    runs.append([bar])
            for run in runs:
                notes = [item for bar in run for item in by_bar[bar]]
                first = min(pos for pos, _note in notes)
                ramp_len = BAR_S48 if len(run) >= 2 else BAR_S48 // 2
                starts = {pos for pos, _note in notes}
                fade_run = len(run) >= 3 and len(starts) > 1
                where = (
                    f"динамика c{i} [{track.name}]: фрагмент тактов {run[0]}..{run[-1]}"
                )
                for pos, note in notes:
                    ramp = accompaniment.VEL_RAMP_START + (
                        1.0 - accompaniment.VEL_RAMP_START
                    ) * min(1.0, (pos - first) / ramp_len)
                    factor = ramp
                    if fade_run and pos // BAR_S48 == run[-1]:
                        offset = (pos % BAR_S48) / BAR_S48
                        factor *= 1.0 - (1.0 - accompaniment.VEL_FADE_END) * offset
                    want = max(
                        accompaniment.VEL_FLOOR,
                        min(
                            guitar.GUITAR_VEL_HI,
                            round(
                                guitar.guitar_velocity(pos, total48) * scale * factor
                            ),
                        ),
                    )
                    check(
                        note.vel == want,
                        f"{where}: velocity {note.vel} вместо {want} в {pos}",
                    )
                    max_vel = max(max_vel, note.vel)
                first_vel = next(note.vel for pos, note in notes if pos == first)
                want_first = max(
                    accompaniment.VEL_FLOOR,
                    min(
                        guitar.GUITAR_VEL_HI,
                        round(
                            guitar.guitar_velocity(first, total48)
                            * scale
                            * accompaniment.VEL_RAMP_START
                        ),
                    ),
                )
                check(
                    first_vel == want_first,
                    f"{where}: вход {first_vel} вместо {want_first}",
                )
                if fade_run:
                    long_runs += 1
                    last = [
                        pos % BAR_S48
                        for pos, _note in notes
                        if pos // BAR_S48 == run[-1]
                    ]
                    check(
                        max(last) > 0,
                        f"{where}: в последнем такте нет нот для затухания",
                    )
                elif len(run) <= 2:
                    short_runs += 1
    check(long_runs > 0, "динамика: не нашлось длинных фрагментов")
    check(short_runs > 0, "динамика: не нашлось коротких фрагментов")
    top = max(accompaniment.INSTRUMENT_VOLUME.values())
    peak = round(guitar.GUITAR_VEL_HI * top)
    check(
        max_vel <= peak,
        f"динамика: потолок velocity {max_vel} выше {peak}",
    )
    check(
        top <= 0.74,
        f"динамика: максимальный множитель {top} не снижен",
    )


def _accompaniment_cases():
    """Representative matrix covering every mode, form and several seeds."""
    cases = []
    for mode in MODES:
        for seed in (3, 47):
            cases.append(dict(seed=seed, mode=mode, key="C", bars=8))
    form_bars = {
        "aa": 8,
        "aaba": 32,
        "ab": 16,
        "abab": 32,
        "aabc": 32,
        "aa'b": 24,
        "aaba'": 32,
        "rondo": 40,
        "head_solo": 24,
        "aab": 24,
        "abcd": 32,
    }
    for form, bars in form_bars.items():
        cases.append(dict(seed=13, mode="major", key="G", bars=bars, form=form))
    return cases


def _track_signature(track):
    """Rhythm/pitch signature of the whole track for duplicate checks."""
    return tuple((n.start, n.pitch, n.dur) for n in track.notes)


def check_accompaniment_harmony():
    """Additional parts: harmony by half-bar, >=30 % main bars, rests, registers."""
    scale_cache = {}
    any_poly = False
    for i, cfg in enumerate(_accompaniment_cases()):
        params = mg.Params(**dict(DEFAULTS, **cfg)).validate()
        score = mg.compose(params)
        song = score.song
        main_start = song.intro_bars * BAR_TICKS
        main_end = (song.intro_bars + song.music_bars) * BAR_TICKS
        half = BAR_TICKS // 2
        scale = scale_cache.setdefault(
            (song.root, song.mode), scale_pcs(song.root, song.mode)
        )
        melody = [(n.start, n.start + n.dur, n.pitch) for n in score.tracks[0].notes]
        for track in score.tracks[2:]:
            where = f"музыка c{i} [{track.name}]"
            check(track.notes, f"{where}: пустая партия")
            lo, hi = accompaniment.INSTRUMENT_RANGES[track.instrument]
            inst = mg.BY_KEY[track.instrument]
            bars = {}
            for n in track.notes:
                pos48 = n.start // S48
                chord = score.prog[n.start // half]
                strong = pos48 % 12 == 0
                check(
                    lo <= n.pitch <= hi,
                    f"{where}: нота {n.pitch} вне регистра {lo}..{hi}",
                )
                check(
                    n.start // half == (n.start + n.dur - 1) // half,
                    f"{where}: нота пересекает смену полутакта ({n})",
                )
                if strong:
                    check(
                        n.pitch % 12 in chord.pcs(),
                        f"{where}: сильная доля {n.pitch} не в аккорде {chord}",
                    )
                else:
                    check(
                        n.pitch % 12 in chord.pcs() or n.pitch % 12 in scale,
                        f"{where}: слабая нота {n.pitch} вне лада/аккорда",
                    )
                for mel_start, mel_end, mel_pitch in melody:
                    if mel_end <= n.start or mel_start >= n.start + n.dur:
                        continue
                    check(
                        n.pitch != mel_pitch,
                        f"{where}: унисон с мелодией ({n.pitch})",
                    )
                    if strong and (n.pitch - mel_pitch) % 12 in (1, 11):
                        check(
                            False,
                            f"{where}: {n.pitch} и мелодия {mel_pitch} "
                            "дают m2/M7 на сильной доле",
                        )
                if main_start <= n.start < main_end:
                    bar = (n.start - main_start) // BAR_TICKS
                    offset = (n.start - main_start) % BAR_TICKS
                    bars.setdefault(bar, []).append((offset, n.dur))
            check(
                len(bars) / song.music_bars >= 0.30,
                f"{where}: заполнено {len(bars)} из {song.music_bars} тактов (<30 %)",
            )
            check(
                len(bars) < song.music_bars,
                f"{where}: нет ни одного такта отдыха в основной части",
            )
            check(
                not any(
                    n.start < main_start or n.start >= main_end for n in track.notes
                ),
                f"{where}: дорожка не отдыхает во вступлении/финале",
            )
            for bar, starts in bars.items():
                first = score.prog[2 * (song.intro_bars + bar)]
                second = score.prog[2 * (song.intro_bars + bar) + 1]
                if first == second:
                    continue
                check(
                    any(offset < half for offset, _dur in starts)
                    and any(offset >= half for offset, _dur in starts),
                    f"{where}: такт {bar} не атакует обе половины при смене аккорда",
                )
            if accompaniment.is_monophonic(inst):
                spans = sorted((n.start, n.start + n.dur) for n in track.notes)
                for (_a, end), (start, _b) in zip(spans, spans[1:]):
                    check(
                        end <= start,
                        f"{where}: одновременные ноты у монофонического инструмента",
                    )
            else:
                starts = {}
                for n in track.notes:
                    starts.setdefault(n.start, []).append(n.pitch)
                any_poly = any_poly or any(len(p) >= 2 for p in starts.values())
    check(any_poly, "аккомпанемент: ни одной полифонической партии")


def check_accompaniment_roles():
    """Roles cover the pool, duplicate instruments get different roles/parts."""
    check(
        set(accompaniment.ROLE_POOLS) == set(mg.BY_KEY),
        "роли: не у всех инструментов пула есть роли",
    )
    for key, pool in accompaniment.ROLE_POOLS.items():
        check(len(pool) >= 2, f"роли {key}: меньше двух ролей")
        styles = accompaniment.ROLE_STYLES[key]
        for role in pool:
            check(role in styles, f"роли {key}: нет стиля для {role}")
            check(
                styles[role] in accompaniment.RHYTHM_POOLS,
                f"роли {key}/{role}: неизвестный ритмический пул",
            )
    check(
        {
            "finger_bass",
            "flute",
            "clarinet",
            "tenor_sax",
            "trumpet",
            "violin",
            "cello",
        }
        <= accompaniment.MONOPHONIC_KEYS,
        "роли: бас/духовые/скрипка/виолончель не помечены монофоническими",
    )
    seen = {key: set() for key in mg.BY_KEY}
    duplicate_seeds = []
    for seed in range(160):
        selected = mg.select_instruments(seed)
        roles = accompaniment.assign_roles(seed, selected)
        again = accompaniment.assign_roles(seed, selected)
        check(roles == again, f"роли: seed {seed} не детерминирован")
        by_key = {}
        for inst, role in zip(selected, roles):
            check(
                role in accompaniment.ROLE_POOLS[inst.key],
                f"роли: {inst.key} получил {role} не из пула",
            )
            seen[inst.key].add(role)
            by_key.setdefault(inst.key, []).append(role)
        for key, got in by_key.items():
            if len(got) > 1:
                check(
                    len(set(got)) == len(got),
                    f"роли: две дорожки {key} получили одинаковые роли {got}",
                )
                if len(duplicate_seeds) < 6:
                    duplicate_seeds.append(seed)
    for key, roles in seen.items():
        check(
            roles == set(accompaniment.ROLE_POOLS[key]),
            f"роли {key}: встретились {sorted(roles)} из {list(accompaniment.ROLE_POOLS[key])}",
        )
    check(duplicate_seeds, "роли: не нашлось сида с двумя одинаковыми инструментами")
    for seed in duplicate_seeds:
        score = mg.compose(mg.Params(**dict(DEFAULTS, seed=seed, bars=16)).validate())
        extra = score.tracks[2:]
        for i in range(len(extra)):
            for j in range(i + 1, len(extra)):
                if extra[i].instrument != extra[j].instrument:
                    continue
                where = f"повтор {extra[i].instrument} seed {seed}"
                check(
                    _track_signature(extra[i]) != _track_signature(extra[j]),
                    f"{where}: две дорожки совпали нотами/ритмом",
                )
                left = [(n.start, n.start + n.dur, n.pitch) for n in extra[i].notes]
                right = [(n.start, n.start + n.dur, n.pitch) for n in extra[j].notes]
                unison = any(
                    a_pitch == b_pitch and a_start < b_end and b_start < a_end
                    for a_start, a_end, a_pitch in left
                    for b_start, b_end, b_pitch in right
                )
                check(not unison, f"{where}: дорожки идут в унисон")


def check_accompaniment_variety():
    """Rhythm varies by bars/sections and differs between tracks statistically."""
    profiles = set()
    checked_tracks = 0
    for seed in range(1, 13):
        bars = 16 if seed % 2 else 32
        form = "aa" if bars == 16 else "aaba"
        score = mg.compose(
            mg.Params(seed=seed, bars=bars, form=form, mode="major").validate()
        )
        song = score.song
        main_start = song.intro_bars * BAR_TICKS
        main_end = (song.intro_bars + song.music_bars) * BAR_TICKS
        run_profiles = []
        for track in score.tracks[2:]:
            checked_tracks += 1
            bars_sig = {}
            for n in track.notes:
                if not (main_start <= n.start < main_end):
                    continue
                bar = (n.start - main_start) // BAR_TICKS
                offset = (n.start - main_start) % BAR_TICKS
                bars_sig.setdefault(bar, set()).add((offset // S48, n.dur // S48))
            signatures = {tuple(sorted(notes)) for notes in bars_sig.values()}
            check(
                len(bars_sig) < 4 or len(signatures) >= 2,
                f"разнообразие seed {seed} [{track.name}]: "
                f"один рисунок во всех тактах ({signatures})",
            )
            profile = tuple(
                sorted((bar, tuple(sorted(notes))) for bar, notes in bars_sig.items())
            )
            profiles.add(profile)
            run_profiles.append(profile)
        check(
            len(run_profiles) < 2 or len(set(run_profiles)) >= 2,
            f"разнообразие seed {seed}: у всех дорожек одинаковый ритм",
        )
    check(
        checked_tracks > 20, f"разнообразие: проверено всего {checked_tracks} дорожек"
    )
    check(
        len(profiles) >= 10,
        f"разнообразие: всего {len(profiles)} разных ритмических профилей",
    )


def check_n16():
    """Плотность 16-х: авто не меняет старые мелодии, цель управляет ими."""
    with tempfile.TemporaryDirectory() as tmp:
        # n16=0 — ни одной шестнадцатой
        notes, _prog, _lo, _hi = section.gen_melody(
            3, 48 + KEY_PC["C"], 8, lo=STRING_LO[4], n16=0
        )
        check(all(d != 1 for _m, d, _p in notes), "n16=0: в мелодии остались 16-е")
        info = mg.generate(outdir=tmp, seed=3, n16=0)
        check(info["n16"] == 0, f"n16=0: сгенерировано {info['n16']} 16-х")
        check(info["n16_target"] == 0, "n16=0: цель не попала в info")

        # цель «примерная», но реально попадает близко
        for target in (4, 8, 12, 24):
            for seed in (1, 2, 5):
                info = mg.generate(outdir=tmp, seed=seed, n16=target)
                check(
                    abs(info["n16"] - target) <= 4,
                    f"n16={target}, seed {seed}: вышло {info['n16']}",
                )
                check(
                    info["n16_target"] == target, f"n16={target}: цель не попала в info"
                )

        # плотность видна в имени и не даёт делить файл разным целям
        base = ("C", "major", 8, "aa", 4, 1)
        auto = mg.file_stem(*base)
        names = {mg.file_stem(*base, n16=v) for v in (0, 12, 13)}
        check(auto not in names, "file_stem: n16 не попал в имя файла")
        check(len(names) == 3, "file_stem: разные n16 дают одинаковое имя")
        check(
            all(f"_n16-{v}_s001" in mg.file_stem(*base, n16=v) for v in (0, 12)),
            "file_stem: сегмент n16 стоит не на своём месте",
        )
        check("_n16-auto_s001" in auto, "file_stem: авто-режим не попал в имя файла")

        # Детерминизм при заданной плотности не гоняется отдельно: конфиги
        # с `n16` лежат в `golden.json` (`check_golden_midi`).
        for bad in (4 * 8 + 1, -1, 3.5, "8"):
            try:
                mg.generate(outdir=tmp, seed=1, n16=bad)
                check(False, f"n16={bad!r}: нет ValueError")
            except ValueError:
                check(True, "")


def check_determinism():
    """Один seed — одни файлы.

    `borrowed=auto` и `rondo` не гоняются отдельно: их хеши лежат в
    `golden.json` (`check_golden_midi`), и недетерминизм на этих конфигах
    краснит именно эталон — второй пары прогонов не нужно.
    """
    with tempfile.TemporaryDirectory() as tmp:
        got = []
        for sub in ("a", "b"):
            d = os.path.join(tmp, sub)
            mg.generate(outdir=d, seed=11, bars=16)
            got.append({f: md5(os.path.join(d, f)) for f in sorted(os.listdir(d))})
        check(got[0] == got[1], "детерминизм: одинаковый seed даёт разные файлы")


def _section_notes(notes, section):
    """Ноты одной 8-тактовой секции без глобального сдвига."""
    base = section * 8 * BAR_S48
    return [
        ((m, d, pos - base)) for m, d, pos in notes if base <= pos < base + 8 * BAR_S48
    ]


def _bar_map(notes):
    """{pos_в_такте: (midi, dur), ...} на весь кусок мелодии."""
    return {pos: (m, d) for m, d, pos in notes}


def check_repeat_copies_theme():
    """Повтор совпадает с темой, кроме каденционного 8-го такта.

    Сравниваем первые 6 тактов секции: 7-8-й такты перегармонизируются
    под каденцию и обязаны отличаться.
    """
    root = 48 + KEY_PC["C"]

    def same_prefix(form, bars, first, second):
        notes, _prog, _lo, _hi = section.gen_melody(
            3, root, bars=bars, close=True, form=form
        )
        a = _section_notes(notes, first)
        b = _section_notes(notes, second)
        for i in range(6):
            lo, hi = i * BAR_S48, (i + 1) * BAR_S48
            check(
                _bar_map([n for n in a if lo <= n[2] < hi])
                == _bar_map([n for n in b if lo <= n[2] < hi]),
                f"repeat {form}: такт {i + 1} секции {second + 1} "
                f"не совпадает с секцией {first + 1}",
            )

    same_prefix("aa", 16, 0, 1)
    same_prefix("abab", 32, 0, 2)
    same_prefix("abab", 32, 1, 3)
    same_prefix("rondo", 40, 0, 2)
    same_prefix("rondo", 40, 0, 4)
    same_prefix("aaba'", 32, 0, 1)
    same_prefix("head_solo", 24, 0, 2)
    same_prefix("aab", 24, 0, 1)

    def section_pair(form, bars, first, second):
        notes, prog, _lo, _hi = section.gen_melody(
            3, root, bars=bars, close=True, form=form
        )
        return (
            _section_notes(notes, first),
            _section_notes(notes, second),
            prog[first * 16 : (first + 1) * 16],
            prog[second * 16 : (second + 1) * 16],
        )

    # A' в aa'b — вариация, а не повтор
    a, v, _ca, _cv = section_pair("aa'b", 24, 0, 1)
    check(_bar_map(a) != _bar_map(v), "aa'b: A' не отличается от A по нотам")
    # A' в aaba' и solo в head_solo — тоже вариации на тех же аккордах
    a, v, ca, cv = section_pair("aaba'", 32, 0, 3)
    check(_bar_map(a) != _bar_map(v), "aaba': A' не отличается от A по нотам")
    check(ca == cv, "aaba': A' сгенерирован не на аккордах A")
    a, v, ca, cv = section_pair("head_solo", 24, 0, 1)
    check(_bar_map(a) != _bar_map(v), "head_solo: solo не отличается от head по нотам")
    check(ca == cv, "head_solo: solo сгенерирован не на аккордах head")


def check_borrowed():
    """Модальная интервенция: пулы, домен и хроматика на сильной доле."""
    check(set(mg.BORROWED) == {"off", "auto"}, f"BORROWED: {mg.BORROWED}")
    check(pat.BORROWED_CHANCE == 0.35, f"BORROWED_CHANCE: {pat.BORROWED_CHANCE}")
    for mode in MODES:
        for name in ("BORROWED_PROGS", "BORROWED_TURNAROUNDS"):
            pools = getattr(pat, name)
            check(mode in pools, f"{name}: нет пула для {mode}")
            for pool in pools.get(mode, []):
                check(len(pool) == 4, f"{name}[{mode}]: прогрессия {pool} не 4 такта")

    # enforce_chromatic_color(): заимствованный аккорд звучит на сильной доле
    root = 48 + KEY_PC["C"]
    for mode in MODES:
        for seed in (1, 2, 3):
            with forced_borrowed():
                notes, prog, _lo, _hi = section.gen_melody(
                    seed,
                    root,
                    bars=8,
                    close=False,
                    lo=STRING_LO[4],
                    mode=mode,
                    form="aa",
                    borrow_mode="auto",
                )
            for half, chord in enumerate(prog):
                extra = chord.pcs() - scale_pcs(root, mode)
                if not extra:
                    continue
                base = half * (BAR_S48 // 2)
                strong = [
                    i
                    for i, (_m, _d, pos) in enumerate(notes)
                    if base <= pos < base + BAR_S48 // 2 and pos % BEAT == 0
                ]
                check(
                    any(notes[i][0] % 12 in extra for i in strong),
                    f"{mode} seed {seed}: хроматический аккорд {chord} "
                    f"в полутакте {half + 1} не звучит на сильной доле",
                )

    with tempfile.TemporaryDirectory() as tmp:
        for mode in MODES:
            for borrowed in ("off", "auto"):
                info = mg.generate(
                    outdir=os.path.join(tmp, mode, borrowed),
                    seed=7,
                    mode=mode,
                    bars=8,
                    borrowed=borrowed,
                )
                check(
                    info["borrowed"] == borrowed,
                    f'{mode}/{borrowed}: info["borrowed"] = {info["borrowed"]}',
                )

        # `auto` — именно бросок: часть треков остаётся диатонической.
        hits = 0
        seeds = 20
        for seed in range(seeds):
            info = mg.generate(
                outdir=os.path.join(tmp, "auto"),
                seed=seed,
                mode="major",
                bars=8,
                borrowed="auto",
            )
            hits += bool(info["borrowed_chords"])
        check(
            0 < hits < seeds,
            f"auto: заимствованные аккорды в {hits}/{seeds} треках, ждали часть",
        )


def check_outros():
    """Финал выбирает генератор: правило по ладу, сид и ровно два такта.

    Настройки ``outro`` больше нет: вариант финала меняет только аккорд
    первого такта финала, поэтому лад с мажорной терцией не может получить
    ``picardy`` (там он дал бы тот же файл, что ``authentic``).
    """
    for mode in MODES:
        allowed = {"authentic", "plagal"}
        if 4 not in SCALES[mode]:  # минорная терция
            allowed.add("picardy")
        seen = {}
        for seed in range(1, 201):
            outro = mg.resolve_outro(mode, random.Random(seed))
            seen[outro] = seen.get(outro, 0) + 1
            check(
                outro in allowed,
                f"resolve_outro[{mode}] seed {seed}: {outro} вне {sorted(allowed)}",
            )
            check(
                outro == mg.resolve_outro(mode, random.Random(seed)),
                f"resolve_outro[{mode}] seed {seed}: выбор не воспроизводится",
            )
        check(
            len(seen) > 1, f"resolve_outro[{mode}]: финал однообразен ({sorted(seen)})"
        )
    # натуральный минор: плагальный финал — самый частый
    minor = {}
    for seed in range(1, 401):
        outro = mg.resolve_outro("minor", random.Random(seed))
        minor[outro] = minor.get(outro, 0) + 1
    check(
        minor.get("plagal", 0) > minor.get("authentic", 0),
        "resolve_outro[minor]: plagal "
        f"{minor.get('plagal')} не чаще authentic "
        f"{minor.get('authentic')}",
    )

    # Механика финала не изменилась: picardy даёт мажорную тонику даже в
    # миноре, plagal в миноре — iv.
    root = 48 + KEY_PC["A"]
    for style in ("authentic", "plagal", "picardy"):
        notes, c1, c2 = outro_mod.gen_outro(root, 69, style, 0, 14, "minor")
        check(
            len(notes) == 3 and notes[-1][1] == BAR_S48,
            f"gen_outro[{style}]: нет выдержанной тоники 48/48",
        )
        check(
            c1 is not None and c2 is not None,
            f"gen_outro[{style}]: не построены аккорды финала",
        )
        check(
            c2.root_pc == root % 12,
            f"gen_outro[{style}]: финальный аккорд не на тонике",
        )
        want = 4 if style == "picardy" else 3
        expect = "мажорную" if want == 4 else "минорную"
        check(
            want in c2.intervals(),
            f"gen_outro[{style}]: терция {c2.kind}, ждали {expect}",
        )
    _notes, c1, _c2 = outro_mod.gen_outro(root, 69, "plagal", 0, 14, "minor")
    check(c1.kind == "min", f"gen_outro[plagal]: в миноре ждали iv, а не {c1.kind}")

    with tempfile.TemporaryDirectory() as tmp:
        for mode in MODES:
            first = mg.generate(
                outdir=os.path.join(tmp, mode, "a"), seed=7, mode=mode, bars=8
            )
            second = mg.generate(
                outdir=os.path.join(tmp, mode, "b"), seed=7, mode=mode, bars=8
            )
            # финал — своё обращение к выводимому потоку, как в generate()
            want = mg.resolve_outro(mode, mg.rng_for(7, "outro"))
            check(
                first["outro"] == want,
                f'{mode}: info["outro"] = {first["outro"]} вместо {want}',
            )
            check(
                second["outro"] == want and second["name"] == first["name"],
                f"{mode}: тот же сид дал другой финал или имя",
            )
            check(
                md5(first["path"]) == md5(second["path"]),
                f"{mode}: тот же сид дал разные байты MIDI",
            )
            check(
                first["total_bars"] == 8 + pat.INTRO_BARS + pat.OUTRO_BARS,
                f"{mode}: рамка вступления и финала не 2+2 такта",
            )
            check(first["final_dur"] == 16, f"{mode}: тоника финала не выдержана 16/16")
            leaked = [
                style
                for style in ("authentic", "plagal", "picardy")
                if style in first["name"]
            ]
            check(
                not leaked,
                f"{mode}: вариант финала {leaked} попал в имя {first['name']}",
            )


def check_form_fits():
    """Таблица допустимых `bars` для всех форм совпадает с form_fits()."""
    bars_all = list(range(8, 81, 8))
    allowed = {
        "auto": set(bars_all),
        "aa": set(bars_all),
        "aaba": {32, 64},
        "ab": {16},
        "abab": {32, 64},
        "aabc": {32, 64},
        "aa'b": {24, 48, 72},
        "aaba'": {32, 64},
        "rondo": {40, 80},
        "head_solo": {24, 48, 72},
        "aab": {24, 48, 72},
        "abcd": {32, 64},
    }
    check(
        set(allowed) == set(mg.FORMS), f"FORMS: {mg.FORMS} не совпадает с таблицей форм"
    )
    for form, ok in allowed.items():
        for bars in bars_all:
            check(
                mg.form_fits(form, bars // 8) == (bars in ok),
                f"form_fits({form!r}, {bars // 8}) не совпадает "
                f"с таблицей ({bars} тактов)",
            )
    check(
        mg.resolve_form("auto", 2) == "aa",
        "resolve_form(auto, 16 тактов) должен давать aa",
    )
    check(
        mg.resolve_form("auto", 4) == "aaba",
        "resolve_form(auto, 32 такта) должен давать aaba",
    )
    with tempfile.TemporaryDirectory() as tmp:
        for form, ok in allowed.items():
            try:
                mg.generate(
                    outdir=os.path.join(tmp, form), seed=1, form=form, bars=min(ok)
                )
            except ValueError as e:  # pragma: no cover
                check(False, f"{form}: допустимые bars {min(ok)} отвергнуты: {e}")
            else:
                check(True, "")
        for form, bars in (
            ("rondo", 32),
            ("ab", 32),
            ("head_solo", 32),
            ("aa'b", 32),
            ("aaba", 16),
            ("aab", 32),
            ("abcd", 24),
            ("abcd", 40),
        ):
            try:
                mg.generate(
                    outdir=os.path.join(tmp, "bad"), seed=1, form=form, bars=bars
                )
            except ValueError:
                check(True, "")
            else:
                check(False, f"{form}: bars={bars} должен быть отвергнут")


def check_variation():
    """A'/solo — новая мелодия на аккордах A, а не буквальный повтор."""
    root = 48 + KEY_PC["C"]
    for form, bars, second in (("aa'b", 24, 1), ("aaba'", 32, 3), ("head_solo", 24, 1)):
        for seed in (1, 2, 3):
            notes, prog, _lo, _hi = section.gen_melody(
                seed, root, bars=bars, close=True, form=form
            )
            theme = _section_notes(notes, 0)
            var = _section_notes(notes, second)
            check(
                prog[0:16] == prog[second * 16 : (second + 1) * 16],
                f"{form} seed {seed}: вариация не на аккордах темы",
            )
            check(
                _bar_map(theme) != _bar_map(var),
                f"{form} seed {seed}: вариация совпала с темой",
            )
            # это не секвенция всей темы: сдвиг на константу не спасает
            degs = [m for m, _d, _p in theme]
            vdegs = [m for m, _d, _p in var]
            if len(degs) == len(vdegs):
                shifts = {a - b for a, b in zip(vdegs, degs, strict=True)}
                check(
                    len(shifts) > 1,
                    f"{form} seed {seed}: вариация — секвенция всей темы",
                )


def check_cadence_bar():
    """Восьмой такт секции — ритм из `CADENCE_CELLS`, а не копия темы.

    Секвенция копирует ритм темы, поэтому раньше пул каденционных ячеек
    рисовался и ни разу не играл: восьмой такт брал рисунок четвёртого.
    Теперь такт перегенерируется (`section.rephrase_last_bar()`), и его
    ритм обязан быть одной из каденционных ячеек.
    """
    root = 48 + KEY_PC["C"]
    durs_of = {tuple(d for d in cell if d > 0) for cell in pat.CADENCE_CELLS}
    seen = set()
    for seed in (1, 2, 3, 5, 8, 13, 21, 34, 55, 89):
        notes, _prog, _lo, _hi = section.gen_melody(seed, root, bars=8)
        durs = tuple(d for _m, d, p in notes if 7 * BAR_S48 <= p < 8 * BAR_S48)
        check(durs in durs_of, f"seed {seed}: восьмой такт {durs} не из CADENCE_CELLS")
        seen.add(durs)
    check(len(seen) > 1, f"каденционный такт всегда один и тот же: {seen}")
    # при заданной плотности секвенция остаётся буквальной: ритм 8-го
    # такта = ритм 4-го такта темы, иначе точная цель `--n16` сдвигается
    notes, _prog, _lo, _hi = section.gen_melody(4, root, bars=8, n16=12)
    theme = [d for _m, d, p in notes if 3 * BAR_S48 <= p < 4 * BAR_S48]
    seq = [d for _m, d, p in notes if 7 * BAR_S48 <= p < 8 * BAR_S48]
    check(theme == seq, f"--n16: восьмой такт {seq} не копирует четвёртый {theme}")


def check_harmonic_rhythm():
    """Два аккорда в такте: доля 15–25 % и смена только на 3-й доле.

    Доля меряется по прогону, а не по одному такту: кроме \u00abплотностных\u00bb
    тактов (`split_halves`) два аккорда дают такт с каденцией и такт с
    подводкой к ней, поэтому отдельный такт может выпасть из коридора.
    """
    root = 48 + KEY_PC["C"]
    two = total = 0
    for form, bars in (("aa", 8), ("ab", 16), ("aaba", 32), ("rondo", 40)):
        for seed in range(1, 11):
            _n, prog, _lo, _hi = section.gen_melody(
                seed, root, bars, close=True, form=form
            )
            for bar in range(bars):
                total += 1
                if prog[2 * bar] != prog[2 * bar + 1]:
                    two += 1
    share = two / total
    check(
        0.15 <= share <= 0.25,
        f"гармония: тактов с двумя аккордами {share:.1%} вне 15–25 %",
    )
    check(two > 0, "гармония: ни одного такта с двумя аккордами")

    # Синкопы — исключение по числу аккордов в такте, а не по позиции:
    # в такте с двумя аккордами смена на 3-й доле обязана быть атакована,
    # а в такте с одним аккордом пауза на доле и перенос сквозь долю —
    # норма. Проверяется готовый прогон, а не пул: ячейки отбираются по
    # гармонии (`rhythm.harmony_pool`), включая такты скопированного
    # ритма секвенции (`section.fit_sequence_chords`).
    synco = 0
    for form, bars in (("aa", 8), ("ab", 16), ("rondo", 40)):
        for seed in (1, 2, 3, 5, 8, 13):
            notes, prog, _lo, _hi = section.gen_melody(
                seed, root, bars, close=True, form=form
            )
            attacks = {pos for _m, _d, pos in notes}
            for bar in range(bars):
                start = bar * BAR_S48
                if prog[2 * bar] != prog[2 * bar + 1]:
                    check(
                        start + BAR_S48 // 2 in attacks,
                        f"{form} seed {seed}: смена гармонии в такте "
                        f"{bar + 1} пришла без атаки на 3-й доле",
                    )
                elif not all(
                    start + q in attacks for q in (0, BEAT, 2 * BEAT, 3 * BEAT)
                ):
                    synco += 1
    check(synco > 0, "синкопы ни разу не сыграли: такт с одним аккордом их разрешает")

    # piano_bar(): половины такта играют свои аккорды, смена — на 3-й доле
    for name in ("block", "alberti", "arp8", "pedal8"):
        for seed in (None, 1):
            first = diatonic_chord(root, "major", 0)
            second = diatonic_chord(root, "major", 4)
            events, _bass, _ch = piano.piano_bar(
                first,
                pat.PIANO_FIGURES[name],
                root,
                "major",
                None if seed is None else random.Random(seed),
                second=second,
            )
            where = f"PIANO_FIGURES[{name}]: два аккорда в такте"
            check(
                not any(pos < piano.HALF < pos + dur for pos, dur, _m, _v in events),
                f"{where}: нота пересекает границу полутактов",
            )
            check(
                any(pos == piano.HALF for pos, _d, _m, _v in events),
                f"{where}: на 3-й доле нет атаки",
            )
            for pos, _dur, m, _v in events:
                want = first if pos < piano.HALF else second
                check(
                    m % 12 in want.pcs(),
                    f"{where}: нота {m} на позиции {pos} не из {want}",
                )
    # один аккорд на такт рисуется как есть: роли не разрезаются
    events, _bass, _ch = piano.piano_bar(
        diatonic_chord(root, "major", 0),
        pat.PIANO_FIGURES["alberti"],
        root,
        "major",
        None,
    )
    check(
        len(events) == len(pat.PIANO_FIGURES["alberti"])
        and all(
            dur == BEAT and pos in (0, BEAT, 2 * BEAT, 3 * BEAT)
            for pos, dur, _m, _v in events
        ),
        "piano_bar(): один аккорд на такт не должен резаться",
    )


def check_passing_only():
    """bVI+ в гармоническом мажоре — полтакта, а не целый такт.

    Диатоника даёт на bVI увеличенное трезвучие (Ab–C–E). Как задержанный
    аккорд на весь такт оно читается как самостоятельный аккорд и звучит
    фальшиво: параметр — про то, что ухо слышит именно такт. Поэтому обе
    половины такта не могут остаться на такой ступени.
    """
    check(
        pat.PASSING_ONLY == {"harmonic_major": (5,)},
        f"PASSING_ONLY: {pat.PASSING_ONLY}",
    )
    root = 48
    # синтетическая секция: I | bVI+ | iv | V, в конце такт целого bVI+
    whole = [
        (0, None),
        (0, None),
        (5, None),
        (5, None),
        (3, None),
        (3, None),
        (4, None),
        (4, None),
        (0, None),
        (0, None),
        (5, None),
        (5, None),
        (3, None),
        (3, None),
        (5, None),
        (5, None),
    ]
    out = section.half_bar_only(whole, "harmonic_major")
    for b in range(len(out) // 2):
        halves = (spec_degree(out[2 * b]), spec_degree(out[2 * b + 1]))
        check(
            halves != (5, 5), f"half_bar_only: такт {b + 1} остался целым bVI+ ({out})"
        )
    check(
        out[3] == whole[4] and out[11] == whole[12],
        f"half_bar_only: вторая половина не уступила следующему аккорду ({out})",
    )
    check(
        spec_degree(out[15]) == 0,
        f"half_bar_only: последний такт не разрешился в тонику ({out})",
    )
    for mode in set(MODES) - set(pat.PASSING_ONLY):
        check(
            section.half_bar_only(whole, mode) == whole,
            f"half_bar_only({mode}): трогает лад с настоящим bVI",
        )

    # в живой секции ни один такт не держит bVI+ целиком
    lo, hi = mg.deg_range(root, STRING_LO[4], mg.MEL_HI, "harmonic_major")
    seen = 0
    for seed in range(1, 21):
        sec = section.gen_section(
            random.Random(seed), root, lo, hi, "harmonic_major", "half", lo + 2
        )
        for b in range(len(sec["chords"]) // 2):
            halves = [
                chord_of(root, "harmonic_major", sec["chords"][2 * b + k])
                for k in (0, 1)
            ]
            check(
                not (halves[0] == halves[1] and halves[0].kind == "aug"),
                f"half_bar_only: секция seed {seed} держит bVI+ весь такт "
                f"{b + 1} ({halves[0]})",
            )
            seen += halves[0].kind == "aug"
    check(seen > 0, "half_bar_only: bVI+ пропал из лада совсем")


def check_tendency():
    """b6 и натуральная 7 в гармонических ладах — вводные тоны, не устои.

    Свободная b6 над тоникой/доминантой и есть та «фальшивая нота», из-за
    которой гармонический мажор не слушается как мажор: ухо ждёт b6 -> 5.
    Проверка держит оба правила выбора ноты (штраф и разрешение) и то, что
    в остальных ладах они не включаются (мажорный вывод не меняется).
    """
    root = 48
    b6, nat7 = (root + 8) % 12, (root + 11) % 12
    check(
        mg.tendencies(root, "harmonic_major") == {b6: -1, nat7: 1},
        f"tendencies(harmonic_major): {mg.tendencies(root, 'harmonic_major')}",
    )
    check(
        mg.tendencies(root, "harmonic_minor") == mg.tendencies(root, "harmonic_major"),
        "tendencies: у гармонического минора другое тяготение",
    )
    for mode in set(MODES) - set(mg.TENDENCIES):
        check(
            mg.tendencies(root, mode) == {},
            f"tendencies({mode}): тяготение попало в лад без альтераций",
        )

    # штраф: две неаккордовые ноты с равным счётом (4 и b6 от тоники),
    # побеждает та, что не вводный тон (температура ~0 — берём максимум)
    tonic = diatonic_chord(root, "harmonic_major", 0)
    rng = random.Random(1)
    free = [mg.Pitch(3, 0), mg.Pitch(5, 0)]
    picked = mg.choose_deg(
        rng,
        free,
        mg.Pitch(4, 0),
        None,
        0,
        4.0,
        tonic,
        False,
        2,
        0.01,
        root=root,
        mode="harmonic_major",
    )
    check(
        picked.deg == 3, f"choose_deg: свободная b6 выиграла у 4-й ступени ({picked})"
    )

    # разрешение: b6 -> 5 получает бонус и выигрывает у более близкой к
    # контуру ноты; с обнулённым весом побеждает контур, а не тяготение
    iv = diatonic_chord(root, "harmonic_major", 3)  # F Ab C
    res = [mg.Pitch(4, 0), mg.Pitch(6, 0)]
    for weights, want in ((None, 4), (mg.ScoringWeights(tendency=0.0), 6)):
        rng = random.Random(1)
        picked = mg.choose_deg(
            rng,
            res,
            mg.Pitch(5, 0),
            None,
            0,
            5.4,
            iv,
            False,
            2,
            0.01,
            root=root,
            mode="harmonic_major",
            weights=weights,
        )
        check(
            picked.deg == want,
            f"choose_deg: разрешение b6 -> 5 не сработало "
            f"(tendency={weights and weights.tendency}, {picked})",
        )

    # контроль: без веса тяготения те же две ноты равны по счёту и выбор
    # свободный — значит, 4-ю ступень выше выбрало именно правило
    zero = mg.ScoringWeights(tendency=0.0)
    loose = {
        mg.choose_deg(
            random.Random(s),
            free,
            mg.Pitch(4, 0),
            None,
            0,
            4.0,
            tonic,
            False,
            2,
            0.01,
            root=root,
            mode="harmonic_major",
            weights=zero,
        ).deg
        for s in range(40)
    }
    check(loose == {3, 5}, f"choose_deg: контроль без тяготения дал {sorted(loose)}")

    # первой ноты ещё нет: prev=None не роняет выбор — плавность, повторы и
    # направление считать не от чего, остальные правила работают как обычно
    for last_dir in (0, 1):
        picked = mg.choose_deg(
            random.Random(1),
            free,
            None,
            None,
            last_dir,
            4.0,
            tonic,
            False,
            2,
            0.01,
            root=root,
            mode="harmonic_major",
        )
        check(picked.deg == 3, f"choose_deg(prev=None, last_dir={last_dir}): {picked}")


def check_intro():
    """Вступление: варианты по ладам, два такта аккомпанемента."""
    check(pat.INTRO_BARS == 2, f"INTRO_BARS: {pat.INTRO_BARS}")
    check(
        set(pat.INTRO_WEIGHTS) == set(MODES),
        f"intro: веса не на все лады ({sorted(set(MODES) - set(pat.INTRO_WEIGHTS))})",
    )
    check(
        all(n in pat.PIANO_FIGURES for pair in pat.PIANO_INTROS for n in pair),
        f"PIANO_INTROS: {pat.PIANO_INTROS}",
    )
    check(
        len(set(pat.PIANO_INTROS)) >= 3,
        "intro: слишком мало вариантов фактуры",
    )

    root = 48
    first = diatonic_chord(root, "major", 5)  # тема с vi
    want_dom = Chord((first.root_pc + 7) % 12, "maj")
    for mode in MODES:
        tonic = diatonic_chord(root, mode, 0)
        for shape in pat.INTRO_WEIGHTS[mode]:
            chords = mg.intro_chords(root, mode, first, shape)
            dup = [a for a, b in zip(chords, chords[1:]) if a == b]
            check(
                len(chords) == 2 * pat.INTRO_BARS
                and chords[0] == tonic
                and chords[-1] == want_dom,
                f"intro_chords({mode}/{shape}): {chords}",
            )
            check(
                all(c.kind in ("maj", "min") for c in chords),
                f"intro_chords({mode}/{shape}): ступень дала не трезвучие ({chords})",
            )
            check(
                dup == ([tonic] if shape == "pedal" else []),
                f"intro_chords({mode}/{shape}): повтор аккорда ({chords})",
            )

    # варианты различаются, но не разбрасываются: один сид — одно вступление
    variants = {
        (v.shape, v.figures)
        for v in (mg.resolve_intro("major", random.Random(s)) for s in range(40))
    }
    check(len(variants) >= 6, f"resolve_intro: всего {len(variants)} вариантов")
    check(
        len({v[0] for v in variants}) >= 3,
        "resolve_intro: фигуры вступления почти не меняются",
    )
    check(
        len({v[1] for v in variants}) >= 3,
        "resolve_intro: фактуры вступления почти не меняются",
    )
    check(
        mg.resolve_intro("minor", random.Random(7))
        == mg.resolve_intro("minor", random.Random(7)),
        "resolve_intro: тот же сид дал другой вариант",
    )
    check(
        {mg.resolve_intro(m, random.Random(1)).shape for m in MODES} - {"classic"}
        != set(),
        "resolve_intro: все лады получают одну фигуру",
    )

    figs = piano.piano_figures(12, 8, random.Random(1), intro_bars=2)
    check(
        figs[:2] == [pat.PIANO_FIGURES[n] for n in pat.PIANO_INTROS[0]],
        "piano_figures: вступление не PIANO_INTROS[0]",
    )
    pair = pat.PIANO_INTROS[-1]
    figs = piano.piano_figures(
        12, 8, random.Random(1), intro_bars=2, intro_figures=pair
    )
    check(
        figs[:2] == [pat.PIANO_FIGURES[n] for n in pair],
        "piano_figures: пара фактур из варианта не применилась",
    )
    check(
        figs[-2:] == [pat.PIANO_FIGURES["block"]] * 2, "piano_figures: финал не block"
    )

    with tempfile.TemporaryDirectory() as tmp:
        info = mg.generate(outdir=tmp, seed=1, bars=8)
        check(
            info["intro"] is True and info["intro_bars"] == pat.INTRO_BARS,
            f"intro: {info.get('intro')} / {info.get('intro_bars')}",
        )
        check(
            info["intro_style"] in pat.INTRO_SHAPES,
            f"intro: неизвестная фигура {info.get('intro_style')}",
        )
        check(
            info["total_bars"] == pat.INTRO_BARS + 8 + pat.OUTRO_BARS,
            f"intro: total_bars = {info['total_bars']}",
        )
        check(
            info["name"]
            == mg.file_stem(
                "C",
                "major",
                8,
                info["form"],
                4,
                info["seed"],
                borrowed=info["borrowed"],
            ),
            "intro: вступление попало в имя файла",
        )
        check(
            info["secs"] == info["total_bars"] * 4 * 60 / info["bpm"],
            "intro: secs не учитывает вступление",
        )
        check(
            "вступ." in mg.format_info(info),
            f"format_info: нет вступления ({mg.format_info(info)})",
        )

        events = track_events(info["path"])
        gtr, piano_notes = events[0], events[1]
        # гитара во вступлении молчит, кроме возможного затакта:
        # его ноты — только в последнем полутакте второго такта
        intro_half = pat.INTRO_BARS * BAR_TICKS - BAR_TICKS // 2
        early = [(s, e) for s, e, _n, _v in gtr if s < pat.INTRO_BARS * BAR_TICKS]
        check(
            all(intro_half <= s and e <= pat.INTRO_BARS * BAR_TICKS for s, e in early),
            f"intro: гитара звучит раньше затакта ({early})",
        )
        check(
            any(s < pat.INTRO_BARS * BAR_TICKS for s, _e, _n, _v in piano_notes),
            "intro: пианино молчит во вступлении",
        )
        check(
            md5(info["path"])
            == md5(
                mg.generate(outdir=os.path.join(tmp, "again"), seed=1, bars=8)["path"]
            ),
            "intro: тот же сид дал другой файл",
        )


def check_intro_pickup():
    """Затакт: редкий, только в последнем полутакте, в диапазоне, по сиду."""
    check(
        0 < pat.INTRO_PICKUP_CHANCE < 1,
        f"INTRO_PICKUP_CHANCE: {pat.INTRO_PICKUP_CHANCE}",
    )
    check(len(pat.INTRO_PICKUP) >= 3, "INTRO_PICKUP: мало мотивов затакта")
    for motif in pat.INTRO_PICKUP:
        check(
            motif
            and all(
                BAR_S48 // 2 <= pos and dur > 0 and pos + dur <= BAR_S48
                for pos, dur in motif
            ),
            f"INTRO_PICKUP: мотив вне последнего полутакта ({motif})",
        )
        check(
            all(a[0] + a[1] <= b[0] for a, b in zip(motif, motif[1:])),
            f"INTRO_PICKUP: наложение или порядок ({motif})",
        )

    # шанс: на 40 сидах затакт есть, но не всегда; тот же сид — тот же мотив
    picks = [
        mg.resolve_intro("major", mg.rng_for(s, "intro")).pickup for s in range(40)
    ]
    got = [p for p in picks if p is not None]
    check(0 < len(got) < 40, f"intro_pickup: затакт на {len(got)}/40 сидах")
    check(
        all(p in pat.INTRO_PICKUP for p in got),
        "intro_pickup: мотив не из INTRO_PICKUP",
    )
    check(
        picks
        == [
            mg.resolve_intro("major", mg.rng_for(s, "intro")).pickup for s in range(40)
        ],
        "intro_pickup: тот же сид дал другой затакт",
    )
    check(len({p for p in got}) > 1, "intro_pickup: на всех сидах один мотив")

    # без мотива гитара во вступлении молчит — как раньше
    root = 48
    first = diatonic_chord(root, "major", 0)
    notes, prog = mg.gen_intro(root, "major", first)
    check(
        notes == [] and len(prog) == 2 * pat.INTRO_BARS,
        f"gen_intro: без затакта notes = {notes}",
    )

    # мотивы и высоты: только последний полутакт, только диапазон струн
    lo, hi = STRING_LO[2], MEL_HI
    start = pat.INTRO_BARS * BAR_S48 - BAR_S48 // 2
    for mode in MODES:
        first = diatonic_chord(root, mode, 5)  # тема с vi
        for motif in pat.INTRO_PICKUP:
            notes, prog = mg.gen_intro(root, mode, first, "classic", motif, lo, hi)
            check(
                len(notes) == len(motif),
                f"gen_intro({mode}): нот {len(notes)} вместо {len(motif)}",
            )
            check(
                all(
                    start <= pos and pos + dur <= BAR_S48 * 2 for _m, dur, pos in notes
                ),
                f"gen_intro({mode}): затакт вне последнего полутакта ({notes})",
            )
            check(
                all(lo <= m <= hi for m, _d, _p in notes),
                f"gen_intro({mode}): высота вне диапазона струн ({notes})",
            )
            # затакт идёт по аккорду, который реально звучит в последнем
            # полутакте: доминанте лада или вторичной доминанте к теме
            check(
                all(m % 12 in prog[-1].pcs() for m, _d, _p in notes),
                f"gen_intro({mode}): затакт не по аккорду вступления "
                f"({notes} при {prog[-1]})",
            )
            check(
                [(p - BAR_S48, d) for _m, d, p in notes] == list(motif),
                f"gen_intro({mode}): ритм затакта не из мотива ({notes})",
            )

    # тема с bVI в гармоническом мажоре: bVI — увеличенное трезвучие, и
    # подводить к нему вторичной доминантой (Eb major в C) нельзя —
    # вступление остаётся на доминанте лада (ловушка: затакт тогда играет
    # G-B-D над Eb, то есть D в малую септиму от чужого основания)
    aug = diatonic_chord(root, "harmonic_major", 5)
    check(aug.kind == "aug", f"лад не дал увеличенное bVI: {aug}")
    chords = mg.intro_chords(root, "harmonic_major", aug)
    check(
        chords[-1] == chord_of(root, "harmonic_major", (4, None)),
        f"intro_chords: подводка к bVI+ ушла из лада ({chords[-1]})",
    )
    for motif in pat.INTRO_PICKUP:
        notes, prog = mg.gen_intro(
            root, "harmonic_major", aug, "classic", motif, lo, hi
        )
        check(
            all(m % 12 in prog[-1].pcs() for m, _d, _p in notes),
            f"gen_intro(harmonic_major/bVI+): затакт не по аккорду "
            f"вступления ({notes} при {prog[-1]})",
        )

    # в файле: затакт в треке Guitar и info честные, гитара с пианино
    # не в унисон (ловушка 18: `avoid_unison()` видит и затакт)
    seed = next(s for s, p in enumerate(picks) if p is not None)
    with tempfile.TemporaryDirectory() as tmp:
        info = mg.generate(outdir=tmp, seed=seed, bars=8)
        gtr = track_events(info["path"])[0]
        gtr3, piano3 = tracks(info["path"])[:2]
        end = pat.INTRO_BARS * BAR_TICKS
        intro = [ev for ev in gtr if ev[0] < end]
        check(
            len(intro) == len(picks[seed]),
            f"intro_pickup: в файле {len(intro)} нот затакта вместо {len(picks[seed])}",
        )
        check(
            all(end - BAR_TICKS // 2 <= s and e <= end for s, e, _n, _v in intro),
            f"intro_pickup: затакт вне последнего полутакта ({intro})",
        )
        check(
            all(STRING_LO[4] <= n <= MEL_HI for _s, _e, n, _v in intro),
            f"intro_pickup: высота вне диапазона струн ({intro})",
        )
        check(
            unison_with(gtr3, piano3) is None,
            f"intro_pickup: пианино дублирует затакт ({unison_with(gtr3, piano3)})",
        )
        check(
            info["notes"] == len(gtr),
            f'intro_pickup: info["notes"] = {info["notes"]}, в треке {len(gtr)}',
        )
        score = mg.compose(mg.Params(seed=seed, bars=8))
        check(
            info["n16"] == sum(1 for n in score.tracks[0].notes if n.dur == S16),
            'intro_pickup: info["n16"] не совпадает с 16-ми партитуры',
        )


def check_outro_layout():
    """Длина песни и финальная фактура: 2 такта финала без креша."""
    check(
        mg.Song(root=48, key="C", music_bars=8).total_bars == 12,
        "Song.total_bars: вступление и финал не добавлены",
    )
    check(
        mg.Song(root=48, key="C", music_bars=8, intro=False).total_bars == 10,
        "Song.total_bars: intro=False изменил длину",
    )
    check(
        mg.Song(root=48, key="C", music_bars=8, outro=False).total_bars == 10,
        "Song.total_bars: outro=False изменил длину",
    )
    check(
        mg.Song(root=48, key="C", music_bars=8, intro=False, outro=False).total_bars
        == 8,
        "Song.total_bars: без рамки осталось не 8 тактов",
    )

    root = 48
    first = diatonic_chord(root, "major", 5)  # тема с vi
    chords = mg.intro_chords(root, "major", first)
    check(
        len(chords) == 2 * pat.INTRO_BARS and chords[0].root_pc == root % 12,
        f"intro_chords: {chords}",
    )
    check(
        chords[-1] == Chord((first.root_pc + 7) % 12, "maj"),
        f"intro_chords: нет доминанты к первой доле темы ({chords[-1]})",
    )
    check(
        all(c.kind in ("maj", "min") for c in chords),
        f"intro_chords: не трезвучие ({chords})",
    )

    figs = piano.piano_figures(12, 8, random.Random(1), intro_bars=2)
    check(
        figs[-2:] == [pat.PIANO_FIGURES["block"]] * 2, "piano_figures: финал не block"
    )

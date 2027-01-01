"""Музыкальная теория и базовые единицы времени."""

from __future__ import annotations

PPQ = 480
S16 = PPQ // 4  # тик на 16-ю = 120
BAR_S16 = 16  # 16-х в такте
# Сетка мелодии — 1/48 такта (40 тиков): 16-я = 3, 8-я = 6, четверть = 12.
# Сетка осталась от триольного этапа (триоли из мелодии убраны): она кратна
# трём, поэтому длительности словаря — целые числа сетки, и тики совпадают
# с 1/16.
S48 = PPQ // 12  # тик на 1/48 такта = 40
BAR_S48 = 48  # 1/48 в такте
BAR_TICKS = BAR_S16 * S16  # 1920 тиков в такте

SEMI = [0, 2, 4, 5, 7, 9, 11]  # мажорная гамма
MINOR_SEMI = [0, 2, 3, 5, 7, 8, 10]  # натуральный минор
HARMONIC_MINOR_SEMI = [0, 2, 3, 5, 7, 8, 11]  # гармонический минор (VII♯)
HARMONIC_MAJOR_SEMI = [0, 2, 4, 5, 7, 8, 11]  # мажор с низкой 6-й
DORIAN_SEMI = [0, 2, 3, 5, 7, 9, 10]  # минор с высокой 6-й
PHRYGIAN_SEMI = [0, 1, 3, 5, 7, 8, 10]  # минор с низкой 2-й
LYDIAN_SEMI = [0, 2, 4, 6, 7, 9, 11]  # мажор с высокой 4-й
MIXOLYDIAN_SEMI = [0, 2, 4, 5, 7, 9, 10]  # мажор с низкой 7-й
SCALES = {
    "major": SEMI,
    "minor": MINOR_SEMI,
    "harmonic_minor": HARMONIC_MINOR_SEMI,
    "harmonic_major": HARMONIC_MAJOR_SEMI,
    "dorian": DORIAN_SEMI,
    "phrygian": PHRYGIAN_SEMI,
    "lydian": LYDIAN_SEMI,
    "mixolydian": MIXOLYDIAN_SEMI,
}
MODES = list(SCALES)

# Тяготения гармонических ладов. Лад получен альтерацией 6-й и 7-й ступени
# мажора/минора, поэтому эти ступени ведут себя как вводные тоны: низкая 6-я
# (b6, полутон от тоники — 8) тяготеет вниз в 5, натуральная 7-я (11) — вверх
# в 1. Значение — направление в полутонах: -1 вниз, +1 вверх. У остальных
# ладов таблицы нет: там все ступени равноправны, и мелодия вправе брать
# любую (#4 в лидийском — не «вводный тон», а устой).
TENDENCIES = {"harmonic_minor": {8: -1, 11: 1}, "harmonic_major": {8: -1, 11: 1}}


def tendencies(root: int, mode: str = "major") -> dict:
    """``питч-класс -> направление тяготения`` (-1 вниз, +1 вверх)."""
    return {
        ((root + semi) % 12): step for semi, step in TENDENCIES.get(mode, {}).items()
    }


# для имён файлов; суффиксы должны быть различимы (ловушка 1 в AGENTS.md)
MODE_SUFFIX = {
    "major": "",
    "minor": "m",
    "harmonic_minor": "hm",
    "harmonic_major": "hmaj",
    "dorian": "dor",
    "phrygian": "phr",
    "lydian": "lyd",
    "mixolydian": "mix",
}
MODE_TITLE = {
    "major": "мажор",
    "minor": "натуральный минор",
    "harmonic_minor": "гармонический минор",
    "harmonic_major": "гармонический мажор",
    "dorian": "дорийский",
    "phrygian": "фригийский",
    "lydian": "лидийский",
    "mixolydian": "миксолидийский",
}

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
KEY_PC = {
    "C": 0,
    "C#": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Eb": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "Bb": 10,
    "B": 11,
}

MEL_HI = 76  # E5 — верх (1-я струна, 12-й лад)
# нижняя граница мелодии в зависимости от того, сколько струн задействовать
STRING_LO = {2: 59, 3: 55, 4: 50, 5: 45}  # 2:B3, 3:G3, 4:D3, 5:A2
MEL_LO = STRING_LO[4]
STRINGS = [64, 59, 55, 50, 45, 40]  # открытые струны 1..6 (E4 B3 G3 D3 A2 E2)


def scale_of(mode: str = "major"):
    """Ступени лада в полутонах от тоники."""
    try:
        return SCALES[mode]
    except KeyError:
        raise ValueError(f"неизвестный лад: {mode}; ожидалось {MODES}") from None


def midi_of_deg(d: int, root: int, mode: str = "major") -> int:
    """Ступень лада -> MIDI-нота. d = 0 -> тоника (root)."""
    semi = scale_of(mode)
    return root + 12 * (d // 7) + semi[d % 7]


def deg_range(root: int, lo: int = MEL_LO, hi: int = MEL_HI, mode: str = "major"):
    degs = [d for d in range(-7, 29) if lo <= midi_of_deg(d, root, mode) <= hi]
    return degs[0], degs[-1]


def note_name(m: int) -> str:
    return f"{NAMES[m % 12]}{m // 12 - 1}"


def tonics(root: int, lo: int, hi: int, mode: str = "major"):
    return [midi_of_deg(d, root, mode) for d in range(lo, hi + 1) if d % 7 == 0]


# mido знает только знаки с <= 7 диезами/бемолями, а в KEY_PC есть
# теоретические написания по 8 и больше: G#/D#/A# мажор, Db/Gb минор.
# Для мета-события ключа такие написания заменяются энгармоническим
# эквивалентом: питч-классы те же, ноты не меняются, а имя файла
# по-прежнему берут key из запроса (file_stem).
MIDI_ENHARMONIC = {
    "G#": "Ab",
    "D#": "Eb",
    "A#": "Bb",  # 8, 9 и 10 диезов
    "Dbm": "C#m",
    "Gbm": "F#m",  # 8 и 9 бемолей
}

# Для модальных ладов ключ — это знак родительского мажора. Смещение
# считается от тоники лада: дорийский на 2 полутона ниже, фригийский —
# на 4 (E phrygian -> C), лидийский — на 5 (F lydian -> C),
# миксолидийский — на 7 (G mixolydian -> C). Гармонический мажор и минор
# ключ не меняют: их характерные ступени — альтерации.
MODE_SIGNATURE_OFFSET = {
    "major": 0,
    "minor": 0,
    "harmonic_minor": 0,
    "harmonic_major": 0,
    "dorian": -2,
    "phrygian": -4,
    "lydian": -5,
    "mixolydian": -7,
}
MAJOR_KEY_BY_PC = {
    0: "C",
    1: "Db",
    2: "D",
    3: "Eb",
    4: "E",
    5: "F",
    6: "F#",
    7: "G",
    8: "Ab",
    9: "A",
    10: "Bb",
    11: "B",
}

# Key signatures of the enharmonic spelling `key_signature()` returns:
# negative values prefer flats in chord symbols, positive ones prefer sharps.
MAJOR_FIFTHS = {
    "Cb": -7,
    "Gb": -6,
    "Db": -5,
    "Ab": -4,
    "Eb": -3,
    "Bb": -2,
    "F": -1,
    "C": 0,
    "G": 1,
    "D": 2,
    "A": 3,
    "E": 4,
    "B": 5,
    "F#": 6,
    "C#": 7,
}
MINOR_FIFTHS = {
    "Ab": -7,
    "Eb": -6,
    "Bb": -5,
    "F": -4,
    "C": -3,
    "G": -2,
    "D": -1,
    "A": 0,
    "E": 1,
    "B": 2,
    "F#": 3,
    "C#": 4,
    "G#": 5,
    "D#": 6,
    "A#": 7,
}


def key_signature(key: str, mode: str = "major") -> str:
    """'C' + major -> 'C'; 'A' + minor/harmonic_minor -> 'Am' (формат mido).

    Ключевых знаков для гармонического минора и новых ладов в MIDI нет:
    повышенная/пониженная ступень — это альтерация, а не ключ. Поэтому
    гармонический мажор пишется как мажор с тем же именем, а модальные
    лады — как их родительский мажор (D dorian -> C, E phrygian -> C,
    F lydian -> C, G mixolydian -> C). Написания, для которых у mido нет
    знака (больше 7 диезов/
    бемолей), отдаются энгармоническим эквивалентом: 'G#' мажор -> 'Ab',
    'Gb' минор -> 'F#m'. На сами ноты это не влияет — питч-классы совпадают.
    """
    if mode in ("minor", "harmonic_minor"):
        sig = key + "m"
    elif mode in ("dorian", "phrygian", "lydian", "mixolydian"):
        pc = (KEY_PC[key] + MODE_SIGNATURE_OFFSET[mode]) % 12
        sig = MAJOR_KEY_BY_PC[pc]
    else:  # major, harmonic_major
        sig = key
    return MIDI_ENHARMONIC.get(sig, sig)


def key_fifths(key: str, mode: str = "major") -> int:
    """Fifth count of the key signature for a requested key and mode."""
    sig = key_signature(key, mode)
    if sig.endswith("m"):
        return MINOR_FIFTHS[sig[:-1]]
    return MAJOR_FIFTHS[sig]


def key_prefers_flats(key: str, mode: str = "major") -> bool:
    """Whether chord roots in this key should be spelled with flats."""
    return key_fifths(key, mode) < 0

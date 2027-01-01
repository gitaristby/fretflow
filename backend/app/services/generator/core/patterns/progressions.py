"""Гармония: прогрессии и обороты по ладам."""

from __future__ import annotations

from .weights import _require


# ------------------------------------------------------------------ гармония
# прогрессии как ступени лада (0 = I). Вторая половина секции — turnarounds.
PROGS = [
    [0, 4, 5, 3],  # I  V  vi IV
    [0, 4, 5, 0],  # I  V  vi I
    [0, 5, 3, 4],  # I  vi IV V
    [5, 3, 0, 4],  # vi IV I  V
    [0, 3, 5, 4],  # I  IV vi V
    [0, 4, 3, 4],  # I  V  IV V
    [3, 4, 5, 0],  # IV V  vi I
    [0, 2, 3, 4],  # I  iii IV V
    [0, 5, 1, 4],  # I  vi ii V
    [0, 3, 1, 4],  # I  IV ii V
    [0, 2, 5, 3],  # I  iii vi IV
    [0, 1, 3, 4],  # I  ii IV V
    [3, 0, 4, 0],  # IV I  V  I
    [2, 3, 0, 4],  # iii IV I  V
    [0, 5, 4, 3],  # I  vi V  IV
    [4, 5, 3, 0],  # V  vi IV I
]
PROGS_MINOR = [
    [0, 5, 3, 4],  # i  VI iv v
    [0, 3, 5, 6],  # i  iv VI VII
    [5, 3, 0, 4],  # VI iv i  v
    [0, 6, 5, 3],  # i  VII VI iv
    [0, 3, 4, 0],  # i  iv v  i
    [2, 5, 0, 4],  # III VI i v
    [0, 5, 6, 0],  # i  VI VII i
    [0, 2, 5, 4],  # i  III VI v
    [0, 5, 2, 6],  # i  VI III VII
    [0, 6, 2, 5],  # i  VII III VI
    [0, 2, 6, 3],  # i  III VII iv
    [2, 6, 0, 4],  # III VII i  v
    [0, 4, 6, 0],  # i  v  VII i
    [3, 6, 0, 4],  # iv VII i  v
    [5, 6, 0, 4],  # VI VII i  v
]

# harmonic major: C D E F G Ab B. Характерные аккорды — мажорная I,
# минорная субдоминанта iv и низкая bVI; vii° диатоничен.
PROGS_HARMONIC_MAJOR = [
    [0, 3, 4, 0],  # I  iv V  I
    [0, 5, 3, 4],  # I  bVI iv V
    [0, 4, 5, 0],  # I  V  bVI I
    [0, 3, 5, 4],  # I  iv bVI V
    [0, 2, 3, 4],  # I  iii iv V
    [0, 5, 1, 4],  # I  bVI ii V
    [0, 3, 0, 4],  # I  iv I  V
    [0, 4, 3, 0],  # I  V  iv I
    [0, 2, 4, 0],  # I  iii V  I
    [0, 5, 4, 0],  # I  bVI V  I
    [0, 2, 5, 4],  # I  iii bVI V
    [3, 4, 0, 0],  # iv V  I  I
    [0, 1, 4, 0],  # I  ii° V  I
    [5, 3, 4, 0],  # bVI iv V  I
]

# phrygian: E F G A B C D. Минорная тоника с низкой II и низкой VII.
# Классика лада — ход i -> bII (неаполитанский) и iv; v — уменьшённый.
PROGS_PHRYGIAN = [
    [0, 1, 0, 0],  # i  bII i  i
    [0, 1, 6, 0],  # i  bII bVII i
    [0, 3, 1, 0],  # i  iv bII i
    [0, 5, 1, 0],  # i  bVI bII i
    [0, 6, 5, 0],  # i  bVII bVI i
    [0, 5, 3, 1],  # i  bVI iv bII
    [0, 2, 5, 6],  # i  bIII bVI bVII
    [0, 3, 5, 6],  # i  iv bVI bVII
    [1, 0, 1, 0],  # bII i bII i
    [0, 1, 3, 0],  # i  bII iv i
    [0, 6, 3, 0],  # i  bVII iv i
    [0, 5, 6, 0],  # i  bVI bVII i
    [0, 2, 0, 1],  # i  bIII i  bII
    [0, 3, 0, 1],  # i  iv i  bII
    [0, 1, 5, 0],  # i  bII bVI i
    [3, 0, 1, 0],  # iv i  bII i
]

# lydian: C D E F# G A B. Мажорная тоника с высокой IV (#iv°)
# и мажорной II: II — главная краска лада, IV диатонически уменьшён.
PROGS_LYDIAN = [
    [0, 1, 0, 0],  # I  II I  I
    [0, 1, 4, 0],  # I  II V  I
    [0, 4, 1, 0],  # I  V  II I
    [0, 2, 1, 0],  # I  iii II I
    [0, 5, 1, 0],  # I  vi II I
    [0, 1, 5, 4],  # I  II vi V
    [0, 4, 5, 4],  # I  V  vi V
    [0, 1, 2, 4],  # I  II iii V
    [0, 5, 4, 1],  # I  vi V  II
    [0, 2, 5, 1],  # I  iii vi II
    [1, 0, 1, 0],  # II I  II I
    [0, 4, 0, 1],  # I  V  I  II
    [0, 1, 4, 1],  # I  II V  II
    [0, 6, 1, 0],  # I  vii° II I
    [0, 3, 1, 0],  # I  #iv° II I
    [0, 2, 0, 4],  # I  iii I  V
]

# dorian: D E F G A B C. Минорная тоника с мажорной IV и низкой VII.
PROGS_DORIAN = [
    [0, 3, 0, 3],  # i  IV i  IV
    [0, 6, 3, 0],  # i  VII IV i
    [0, 3, 6, 3],  # i  IV VII IV
    [0, 4, 3, 0],  # i  v  IV i
    [0, 2, 3, 0],  # i  III IV i
    [0, 3, 4, 0],  # i  IV v  i
    [0, 6, 2, 3],  # i  VII III IV
    [0, 3, 0, 6],  # i  IV i  VII
    [0, 3, 4, 3],  # i  IV v  IV
    [0, 6, 4, 0],  # i  VII v  i
    [0, 2, 6, 0],  # i  III VII i
    [0, 4, 6, 3],  # i  v  VII IV
    [3, 6, 4, 0],  # IV VII v  i
    [0, 6, 3, 4],  # i  VII IV v
    [0, 2, 4, 3],  # i  III v  IV
    [6, 3, 0, 4],  # VII IV i  v
]

# mixolydian: G A B C D E F. Мажорная тоника с низкой VII и минорной v.
PROGS_MIXOLYDIAN = [
    [0, 6, 3, 0],  # I  VII IV I
    [0, 3, 6, 0],  # I  IV VII I
    [0, 6, 4, 0],  # I  VII v  I
    [0, 3, 4, 0],  # I  IV v  I
    [0, 6, 3, 4],  # I  VII IV v
    [0, 3, 0, 6],  # I  IV I  VII
    [0, 2, 6, 3],  # I  iii VII IV
    [0, 4, 6, 0],  # I  v  VII I
    [0, 3, 4, 3],  # I  IV v  IV
    [0, 4, 3, 4],  # I  v  IV v
    [0, 3, 6, 3],  # I  IV VII IV
    [0, 6, 3, 6],  # I  VII IV VII
    [3, 6, 4, 0],  # IV VII v  I
    [0, 5, 6, 3],  # I  vi VII IV
    [0, 2, 3, 4],  # I  iii° IV v
    [6, 3, 0, 4],  # VII IV I  v
]
PROG_POOLS = {
    "major": PROGS,
    "minor": PROGS_MINOR,
    "harmonic_minor": PROGS_MINOR,
    "harmonic_major": PROGS_HARMONIC_MAJOR,
    "dorian": PROGS_DORIAN,
    "phrygian": PROGS_PHRYGIAN,
    "lydian": PROGS_LYDIAN,
    "mixolydian": PROGS_MIXOLYDIAN,
}

# такты 5-8: первые три аккорда темы заменены на оборот с уходом от тоники
TURNAROUNDS = [
    [0, 3, 5, 4],  # I  IV vi V
    [5, 3, 4, 4],  # vi IV V  V
    [0, 3, 4, 4],  # I  IV V  V
    [0, 2, 3, 4],  # I  iii IV V
    [3, 4, 0, 0],  # IV V  I  I
    [5, 4, 3, 0],  # vi V  IV I
    [0, 4, 3, 0],  # I  V  IV I
    [0, 5, 3, 0],  # I  vi IV I
    [0, 1, 4, 0],  # I  ii V  I
    [5, 3, 4, 0],  # vi IV V  I
    [3, 5, 4, 0],  # IV vi V  I
    [0, 3, 1, 4],  # I  IV ii V
    [2, 5, 3, 0],  # iii vi IV I
    [0, 4, 1, 0],  # I  V  ii I
]
TURNAROUNDS_MINOR = [
    [0, 5, 6, 4],  # i  VI VII v
    [5, 3, 4, 4],  # VI iv v  v
    [0, 3, 4, 4],  # i  iv v  v
    [0, 2, 3, 4],  # i  III iv v
    [3, 4, 0, 0],  # iv v  i  i
    [5, 4, 3, 0],  # VI v  iv i
    [0, 4, 3, 0],  # i  v  iv i
    [0, 5, 3, 0],  # i  VI iv i
    [0, 2, 5, 4],  # i  III VI v
    [0, 6, 3, 0],  # i  VII iv i
    [3, 0, 4, 0],  # iv i  v  i
    [5, 2, 3, 4],  # VI III iv v
    [0, 5, 4, 0],  # i  VI v  i
    [0, 3, 6, 4],  # i  iv VII v
]
TURNAROUNDS_HARMONIC_MAJOR = [
    [0, 3, 4, 4],  # I  iv V  V
    [5, 3, 4, 0],  # bVI iv V I
    [0, 5, 4, 0],  # I  bVI V I
    [0, 2, 4, 4],  # I  ii V  V
    [0, 5, 1, 4],  # I  bVI ii V
    [0, 4, 5, 0],  # I  V  bVI I
    [0, 3, 0, 0],  # I  iv I  I
    [0, 5, 3, 0],  # I  bVI iv I
    [0, 2, 4, 0],  # I  iii V  I
    [0, 5, 2, 4],  # I  bVI iii V
    [3, 0, 4, 0],  # iv I  V  I
    [0, 3, 1, 4],  # I  iv ii° V
    [5, 3, 0, 0],  # bVI iv I  I
]
TURNAROUNDS_DORIAN = [
    [0, 3, 6, 6],  # i  IV VII VII
    [0, 6, 4, 4],  # i  VII v  v
    [0, 3, 4, 4],  # i  IV v  v
    [0, 2, 3, 4],  # i  III IV v
    [3, 4, 0, 0],  # IV v  i  i
    [6, 4, 3, 0],  # VII v IV i
    [0, 4, 3, 0],  # i  v  IV i
    [0, 6, 3, 0],  # i  VII IV i
    [0, 3, 4, 0],  # i  IV v  i
    [6, 3, 4, 0],  # VII IV v  i
    [0, 2, 4, 0],  # i  III v  i
    [0, 4, 6, 0],  # i  v  VII i
    [3, 6, 4, 0],  # IV VII v  i
    [0, 6, 2, 4],  # i  VII III v
]
TURNAROUNDS_PHRYGIAN = [
    [0, 3, 0, 0],  # i  iv i  i
    [0, 1, 0, 0],  # i  bII i  i
    [0, 6, 3, 0],  # i  bVII iv i
    [0, 5, 3, 0],  # i  bVI iv i
    [0, 2, 3, 0],  # i  bIII iv i
    [0, 1, 3, 0],  # i  bII iv i
    [3, 1, 0, 0],  # iv bII i  i
    [0, 3, 1, 1],  # i  iv bII bII
    [0, 1, 6, 5],  # i  bII bVII bVI
    [0, 3, 5, 6],  # i  iv bVI bVII
    [0, 6, 5, 3],  # i  bVII bVI iv
    [1, 3, 0, 0],  # bII iv i  i
    [0, 2, 6, 3],  # i  bIII bVII iv
    [0, 5, 1, 0],  # i  bVI bII i
]
TURNAROUNDS_LYDIAN = [
    [0, 1, 3, 0],  # I  II #iv° I
    [0, 4, 3, 0],  # I  V  #iv° I
    [0, 3, 0, 0],  # I  #iv° I  I
    [0, 2, 3, 0],  # I  iii #iv° I
    [0, 5, 3, 0],  # I  vi #iv° I
    [3, 1, 0, 0],  # #iv° II I  I
    [0, 1, 4, 4],  # I  II V  V
    [0, 4, 1, 1],  # I  V  II II
    [0, 2, 1, 4],  # I  iii II V
    [0, 5, 4, 1],  # I  vi V  II
    [0, 1, 2, 5],  # I  II iii vi
    [0, 4, 5, 1],  # I  V  vi II
    [1, 4, 0, 0],  # II V  I  I
    [0, 6, 1, 0],  # I  vii° II I
]
TURNAROUNDS_MIXOLYDIAN = [
    [0, 6, 3, 3],  # I  VII IV IV
    [0, 3, 4, 4],  # I  IV v  v
    [0, 6, 4, 4],  # I  VII v  v
    [0, 2, 3, 4],  # I  iii IV v
    [3, 4, 0, 0],  # IV v  I  I
    [6, 4, 3, 0],  # VII v IV I
    [0, 4, 3, 0],  # I  v  IV I
    [0, 6, 3, 0],  # I  VII IV I
    [0, 3, 4, 0],  # I  IV v  I
    [6, 3, 4, 0],  # VII IV v  I
    [0, 4, 6, 0],  # I  v  VII I
    [0, 2, 4, 0],  # I  iii° v  I
    [3, 6, 4, 0],  # IV VII v  I
    [0, 5, 4, 0],  # I  vi v  I
]
# Цветные обороты: спеки (ступень, вид). Вид явный, поэтому в мажоре
# появляются вторичные доминанты, а в миноре — настоящая V7.
TURNAROUNDS_COLOR = [
    [(0, "maj"), (5, "min"), (4, "7"), (0, "maj")],  # I  vi V7 I
    [(0, "maj"), (2, "7"), (5, "min"), (4, "7")],  # I  V/vi vi V7
    [(0, "7"), (3, "maj"), (4, "7"), (0, "maj")],  # I7(V/IV) IV V7 I
    [(0, "maj"), (1, "7"), (4, "7"), (0, "maj")],  # I  V/V V7 I
    [(0, "maj"), (3, "maj"), (4, "7"), (0, "maj")],  # I  IV V7 I
    [(0, "maj"), (1, "7"), (4, "7"), (4, "7")],  # I  V/V V7 V7
    [(3, "maj"), (0, "maj"), (1, "7"), (4, "7")],  # IV I  V/V V7
    [(0, "maj7"), (1, "m7"), (4, "7"), (0, "maj")],  # I  ii7 V7 I
]
TURNAROUNDS_COLOR_MINOR = [
    [(0, "min"), (5, "maj"), (4, "7"), (0, "min")],  # i  VI V7 i
    [(0, "min"), (3, "min"), (4, "7"), (0, "min")],  # i  iv V7 i
    [(0, "min"), (4, "7"), (3, "min"), (0, "min")],  # i  V7 iv i
    [(0, "min"), (1, "7"), (5, "maj"), (4, "7")],  # i  V/VII VI V7
    [(0, "min"), (2, "maj"), (5, "maj"), (4, "7")],  # i  III VI V7
    [(0, "min"), (6, "maj"), (2, "maj"), (4, "7")],  # i  VII III V7
    [(5, "maj"), (3, "min"), (4, "7"), (0, "min")],  # VI iv V7 i
    [(0, "min"), (5, "maj"), (2, "maj"), (4, "7")],  # i  VI III V7
    [(0, "min"), (3, "min"), (5, "maj"), (0, "min")],  # i  iv VI i
    [(0, "m7"), (3, "min"), (4, "7"), (0, "min")],  # i7 iv V7 i
]
# Характерные обороты новых ладов остаются диатоническими: краску даёт сам
# лад (bVI в гармоническом мажоре, мажорная IV в дорийском, низкая VII
# в миксолидийском), а не вторичная доминанта.
TURNAROUNDS_COLOR_HARMONIC_MAJOR = [
    [(0, None), (3, None), (4, None), (0, None)],  # I iv V I
    [(0, None), (5, None), (4, None), (0, None)],  # I bVI V I
    [(0, None), (2, None), (3, None), (4, None)],  # I iii iv V
    [(0, None), (5, None), (1, None), (4, None)],  # I bVI ii V
    [(0, None), (2, None), (4, None), (0, None)],  # I iii V I
    [(0, None), (3, None), (1, None), (4, None)],  # I iv ii° V
    [(5, None), (3, None), (4, None), (0, None)],  # bVI iv V I
    [(0, None), (5, None), (2, None), (4, None)],  # I bVI iii V
]
TURNAROUNDS_COLOR_DORIAN = [
    [(0, None), (3, None), (4, None), (0, None)],  # i IV v i
    [(0, None), (6, None), (3, None), (4, None)],  # i VII IV v
    [(0, None), (2, None), (6, None), (4, None)],  # i III VII v
    [(0, None), (3, None), (6, None), (4, None)],  # i IV VII v
    [(0, None), (6, None), (3, None), (0, None)],  # i VII IV i
    [(0, None), (2, None), (4, None), (0, None)],  # i III v i
    [(6, None), (3, None), (4, None), (0, None)],  # VII IV v i
    [(0, None), (6, None), (2, None), (4, None)],  # i VII III v
]
TURNAROUNDS_COLOR_PHRYGIAN = [
    [(0, None), (1, None), (0, None), (0, None)],  # i bII i  i
    [(0, None), (3, None), (1, None), (0, None)],  # i iv bII i
    [(0, None), (6, None), (1, None), (0, None)],  # i bVII bII i
    [(0, None), (5, None), (6, None), (0, None)],  # i bVI bVII i
    [(0, None), (2, None), (5, None), (1, None)],  # i bIII bVI bII
    # мажорная V — из гармонического фригийского (низкая II разрешается)
    [(0, None), (4, "maj"), (1, "maj"), (0, None)],  # i V bII i
    [(0, None), (4, "maj"), (0, None), (0, None)],  # i V i  i
    [(0, None), (3, None), (0, None), (1, None)],  # i iv i bII
]
TURNAROUNDS_COLOR_LYDIAN = [
    [(0, "maj7"), (1, None), (0, None), (0, None)],  # I  II I  I
    [(0, None), (1, None), (4, None), (0, None)],  # I  II V  I
    [(0, None), (1, None), (5, None), (4, None)],  # I  II vi V
    [(0, "maj7"), (4, None), (1, None), (0, None)],  # I  V  II I
    [(0, None), (2, None), (1, None), (4, None)],  # I  iii II V
    [(0, None), (4, None), (1, None), (0, None)],  # I  V  II I
    [(0, None), (1, None), (3, None), (0, None)],  # I  II #iv° I
    [(0, None), (5, None), (4, None), (0, None)],  # I  vi V  I
]
TURNAROUNDS_COLOR_MIXOLYDIAN = [
    [(0, None), (6, None), (3, None), (0, None)],  # I VII IV I
    [(0, None), (3, None), (6, None), (4, None)],  # I IV VII v
    [(0, None), (6, None), (4, None), (0, None)],  # I VII v I
    [(0, None), (3, None), (4, None), (6, None)],  # I IV v VII
    [(0, None), (2, None), (6, None), (3, None)],  # I iii° VII IV
    [(0, None), (4, None), (3, None), (0, None)],  # I v IV I
    [(0, None), (3, None), (6, None), (0, None)],  # I IV VII I
    [(6, None), (3, None), (4, None), (0, None)],  # VII IV v I
]
# В мажоре цветные обороты соседствуют с диатоническими: часть мелодий
# остаётся простой, часть получает V/vi, V/IV или V/V.
TURNAROUND_POOLS = {
    "major": TURNAROUNDS + TURNAROUNDS_COLOR,
    "minor": TURNAROUNDS_COLOR_MINOR,
    "harmonic_minor": TURNAROUNDS_MINOR,
    "harmonic_major": TURNAROUNDS_HARMONIC_MAJOR + TURNAROUNDS_COLOR_HARMONIC_MAJOR,
    "dorian": TURNAROUNDS_DORIAN + TURNAROUNDS_COLOR_DORIAN,
    "phrygian": TURNAROUNDS_PHRYGIAN + TURNAROUNDS_COLOR_PHRYGIAN,
    "lydian": TURNAROUNDS_LYDIAN + TURNAROUNDS_COLOR_LYDIAN,
    "mixolydian": TURNAROUNDS_MIXOLYDIAN + TURNAROUNDS_COLOR_MIXOLYDIAN,
}

# Ступени, которые лад даёт только увеличенным трезвучием. bVI в
# гармоническом мажоре — это Ab–C–E: как проходящая краска на полтакта
# увеличенный аккорд звучит, как самостоятельный аккорд на весь такт —
# фальшиво. Поэтому такт, где обе половины пришли на такую ступень, уступает
# вторую половину следующему аккорду (тот же приём, что антиципация в
# `rhythm.split_halves()`), а в последнем такте секции — тонике.
PASSING_ONLY = {"harmonic_major": (5,)}

_require(
    all(
        mode in PROG_POOLS and 0 <= deg < 7
        for mode, degs in PASSING_ONLY.items()
        for deg in degs
    ),
    "PASSING_ONLY: лад или ступень вне словаря",
)

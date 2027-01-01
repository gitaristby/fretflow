"""Заимствованные аккорды и прогрессии: модальная интервенция."""

from __future__ import annotations


# ------------------------------------------------ заимствованные аккорды
# Модальная интервенция: аккорды из параллельного/соседнего лада. Спеки —
# те же, что и в обычных пулах: (ступень, вид[, альтерация основания]).
# Альтерация применяется к основанию ступени, поэтому (5, 'maj', -1) — это
# bVI, а не bV.
# Доля новых секций, получающих заимствованные пулы при `auto`. Один бросок
# на секцию: 0.35 — примерно треть тем, а не «почти всегда».
BORROWED_CHANCE = 0.35

BORROWED_CHORDS = {
    "major": [
        (3, "min"),  # iv
        (5, "maj", -1),  # bVI
        (6, "maj", -1),  # bVII
        (2, "maj", -1),  # bIII
        (4, "min"),  # v (из параллельного минора)
        (0, "min"),  # i (из параллельного минора)
        (1, "maj", -1),  # bII (неаполитанский)
    ],
    "minor": [
        (0, "maj"),  # I
        (3, "maj"),  # IV
        (5, "maj"),  # VI
        (6, "maj"),  # VII (из натурального минора)
        (1, "maj", -1),  # bII (неаполитанский)
        (5, "maj", -1),  # bVI (из фригийского)
        (4, "maj"),  # V (из гармонического минора)
    ],
    "harmonic_minor": [
        (0, "maj"),  # I
        (3, "maj"),  # IV
        (5, "maj"),  # VI
        (6, "maj", -1),  # VII (G, а не G#)
        (2, "min"),  # bIII (из натурального минора)
        (4, "min"),  # v (из натурального минора)
        (1, "maj", -1),  # bII (неаполитанский)
    ],
    "harmonic_major": [
        (0, "min"),  # i
        (2, "maj", -1),  # bIII
        (6, "maj", -1),  # bVII
        (4, "min"),  # v (из натурального мажора)
        (1, "maj", -1),  # bII (неаполитанский)
    ],
    "dorian": [
        (3, "min"),  # iv
        (5, "maj", -1),  # bVI
        (1, "maj", -1),  # bII
        (0, "maj"),  # I (из мажора)
        (4, "maj"),  # V (из гармонического дорийского)
    ],
    "phrygian": [
        (3, "maj"),  # IV (из мажора)
        (4, "maj"),  # V (из гармонического фригийского)
        (4, "7"),  # V7
        (6, "maj"),  # bVII (из миксолидийского)
        (0, "maj"),  # I (из лидийского/мажора)
        (1, "min"),  # bII (неаполитанский минор)
        (2, "min"),  # bIII (из натурального минора)
    ],
    "lydian": [
        (3, "min"),  # iv (из дорийского/минора)
        (4, "min"),  # v (из миксолидийского)
        (5, "maj", -1),  # bVI
        (6, "maj", -1),  # bVII
        (2, "maj"),  # III (из мажора)
        (0, "min"),  # i (из параллельного минора)
        (1, "maj", -1),  # bII (неаполитанский)
    ],
    "mixolydian": [
        (4, "maj"),  # V (мажорная доминанта)
        (3, "min"),  # iv
        (5, "maj", -1),  # bVI
        (2, "maj", -1),  # bIII
        (4, "7"),  # V7 (мажорная доминанта)
        (1, "maj"),  # II (из мажора)
        (0, "min"),  # i (из параллельного минора)
    ],
}

# 4-тактовые заготовки, в которых есть хотя бы один заимствованный аккорд.
BORROWED_PROGS = {
    "major": [
        [0, (3, "min"), 4, 0],  # I  iv V  I
        [0, (5, "maj", -1), 4, 0],  # I  bVI V I
        [0, (6, "maj", -1), 3, 0],  # I  bVII IV I
        [0, (2, "maj", -1), 4, 0],  # I  bIII V I
        [0, (3, "min"), (5, "maj", -1), 4],  # I iv bVI V
        [0, (4, "min"), 3, 0],  # I  v  IV I
        [(0, "maj"), (3, "min"), (1, "maj", -1), (4, "7")],  # I iv bII V7
        [0, (0, "min"), 4, 0],  # I  i  V  I
        [(3, "min"), (5, "maj", -1), 4, 0],  # iv bVI V I
    ],
    "minor": [
        [0, (3, "maj"), 4, 0],  # i  IV V  i
        [0, (5, "maj"), 6, 0],  # i  VI VII i
        [0, (0, "maj"), 3, 4],  # i  I  IV V
        [0, (6, "maj"), 3, 4],  # i  VII IV V
        [0, (4, "maj"), 3, 4],  # i  V  IV V
        [(0, "min"), (3, "maj"), (1, "maj", -1), (4, "7")],  # i IV bII V7
        [0, (5, "maj", -1), 3, 4],  # i  bVI IV V
        [(5, "maj", -1), 3, 4, 0],  # bVI IV V i
    ],
    "harmonic_minor": [
        [0, (3, "maj"), 4, 0],  # i  IV V  i
        [0, (5, "maj"), 6, 0],  # i  VI VII i
        [0, (0, "maj"), 3, 4],  # i  I  IV V
        [0, (6, "maj", -1), 3, 4],  # i  VII IV V
        [0, (2, "min"), 4, 0],  # i  bIII V I
        [(0, "min"), (3, "maj"), (1, "maj", -1), (4, "7")],  # i IV bII V7
        [(2, "min"), 3, 4, 0],  # bIII iv V i
        [0, (4, "min"), 3, 0],  # i  v  iv i
    ],
    "harmonic_major": [
        [0, (0, "min"), 4, 0],  # I  i  V  I
        [0, (2, "maj", -1), 3, 4],  # I  bIII iv V
        [0, (6, "maj", -1), 3, 4],  # I  bVII iv V
        [0, (2, "maj", -1), 4, 0],  # I  bIII V  I
        [(0, None), (3, None), (1, "maj", -1), (4, None)],  # I iv bII V
        [(3, "maj"), 4, 0, 0],  # IV V  I  I
        [0, (6, "maj", -1), 4, 0],  # I  bVII V I
        [0, (4, "min"), 3, 0],  # I  v  iv I
    ],
    "dorian": [
        [0, (3, "min"), 4, 0],  # i  iv v  i
        [0, (5, "maj", -1), 3, 4],  # i  bVI IV v
        [0, 3, (1, "maj", -1), 4],  # i  IV bII v
        [0, 3, (1, "maj", -1), 0],  # i  IV bII i
        [0, (4, "maj"), 3, 0],  # i  V  IV i
        [(0, "maj"), 3, 4, 0],  # I  IV v  i
        [0, (4, "maj"), 6, 0],  # i  V  VII i
        [(3, "min"), 4, 0, 0],  # iv v  i  i
    ],
    "phrygian": [
        [0, (3, "maj"), 1, 0],  # i  IV bII i
        [0, (4, "maj"), 1, 0],  # i  V  bII i
        [0, (6, "maj"), 3, 0],  # i  bVII IV i
        [0, (0, "maj"), 1, 0],  # i  I  bII i
        [(1, "maj"), 0, 3, 0],  # bII i iv i
        [0, (2, "min"), 1, 0],  # i  bIII bII i
        [0, (3, "maj"), 6, 0],  # i  IV bVII i
        [0, (4, "7"), 1, 0],  # i  V7 bII i
        [0, (1, "min"), 3, 0],  # i  bII iv i
    ],
    "lydian": [
        [0, (3, "min"), 4, 0],  # I  iv V  I
        [0, (4, "min"), 1, 0],  # I  v  II I
        [0, (6, "maj", -1), 4, 0],  # I  bVII V I
        [0, (5, "maj", -1), 1, 0],  # I  bVI II I
        [0, (2, "maj"), 4, 0],  # I  III V  I
        [0, (1, "maj", -1), 4, 0],  # I  bII V  I
        [0, (3, "min"), 1, 0],  # I  iv II I
        [(0, "min"), 1, 4, 0],  # I  i  II V
        [0, (4, "min"), 3, 0],  # I  v  #iv° I
    ],
    "mixolydian": [
        [0, (4, "maj"), 3, 0],  # I  V  IV I
        [0, (3, "min"), 6, 0],  # I  iv VII I
        [0, (5, "maj", -1), 3, 0],  # I  bVI IV I
        [0, (2, "maj", -1), 6, 0],  # I  bIII VII I
        [0, (1, "maj"), 4, 0],  # I  II V  I
        [0, (0, "min"), 3, 0],  # I  i  IV I
        [(3, "min"), (4, "7"), 3, 0],  # iv V7 IV I
        [0, (1, "maj"), 3, 4],  # I  II IV v
    ],
}

# Такты 5–8: оборот уводит от тоники и остаётся в характере лада.
BORROWED_TURNAROUNDS = {
    "major": [
        [0, (3, "min"), 4, 0],  # I  iv V  I
        [0, (5, "maj", -1), 3, 0],  # I  bVI IV I
        [0, (6, "maj", -1), 3, 0],  # I  bVII IV I
        [0, (2, "maj", -1), 3, 0],  # I  bIII IV I
        [(5, "maj", -1), (3, "min"), 4, 4],  # bVI iv V V
        [0, (4, "min"), 3, 0],  # I  v  IV I
        [(0, "maj"), (3, "min"), (1, "maj", -1), (3, "min")],
        [(4, "min"), 3, 4, 0],  # v  IV V  I
        [0, (0, "min"), 3, 0],  # I  i  IV I
    ],
    "minor": [
        [0, (3, "maj"), 4, 4],  # i  IV V  V
        [0, (5, "maj"), 3, 0],  # i  VI IV i
        [0, (0, "maj"), 3, 0],  # i  I  IV i
        [(5, "maj"), (3, "maj"), 4, 0],  # VI IV V  i
        [0, (4, "maj"), 3, 0],  # i  V  IV i
        [(1, "maj", -1), 3, 4, 0],  # bII IV V  i
        [0, (2, "min"), 3, 0],  # i  bIII IV i
        [0, (5, "maj", -1), 3, 0],  # i  bVI IV i
    ],
    "harmonic_minor": [
        [0, (3, "maj"), 4, 4],  # i  IV V  V
        [0, (5, "maj"), 3, 0],  # i  VI IV i
        [0, (0, "maj"), 3, 0],  # i  I  IV i
        [(5, "maj"), (3, "maj"), 4, 0],  # VI IV V  i
        [0, (2, "min"), 3, 0],  # i  bIII IV i
        [(1, "maj", -1), 4, 0, 0],  # bII V  i  i
        [0, (4, "min"), 3, 0],  # i  v  iv i
        [(2, "min"), 3, 4, 0],  # bIII iv V i
    ],
    "harmonic_major": [
        [0, (0, "min"), 4, 4],  # I  i  V  V
        [0, (2, "maj", -1), 3, 0],  # I  bIII iv I
        [0, (6, "maj", -1), 3, 0],  # I  bVII iv I
        [(5, "maj"), (3, "min"), 4, 0],  # bVI iv V I
        [(0, None), (4, "min"), (1, "maj", -1), (4, None)],
        [(4, "min"), 3, 0, 0],  # v  iv I  I
        [0, (4, "min"), 3, 0],  # I  v  iv I
        [0, (2, "maj", -1), 4, 0],  # I  bIII V I
    ],
    "dorian": [
        [0, (3, "min"), 4, 4],  # i  iv v  v
        [0, (5, "maj", -1), 3, 0],  # i  bVI IV i
        [0, 3, (1, "maj", -1), 0],  # i  IV bII i
        [(6, "maj"), (3, "min"), 4, 0],  # VII iv v i
        [(0, "maj"), 3, 4, 0],  # I  IV v  i
        [0, (4, "maj"), 3, 0],  # i  V  IV i
        [(4, "maj"), 6, 0, 0],  # V  VII i  i
        [0, (3, "min"), 4, 0],  # i  iv v  i
    ],
    "phrygian": [
        [0, (3, "maj"), 1, 0],  # i  IV bII i
        [0, (4, "maj"), 3, 0],  # i  V  iv i
        [0, (6, "maj"), 3, 0],  # i  bVII iv i
        [(4, "maj"), 0, 1, 1],  # V  i  bII bII
        [0, (1, "min"), 3, 0],  # i  bII iv i
        [0, (0, "maj"), 3, 0],  # i  I  iv i
        [0, (2, "min"), 3, 0],  # i  bIII iv i
        [0, (3, "maj"), 4, 0],  # i  IV V  i
        [0, (4, "7"), 3, 0],  # i  V7 iv i
    ],
    "lydian": [
        [0, (3, "min"), 1, 0],  # I  iv II I
        [0, (4, "min"), 3, 0],  # I  v  #iv° I
        [0, (6, "maj", -1), 3, 0],  # I  bVII #iv° I
        [0, (5, "maj", -1), 3, 0],  # I  bVI #iv° I
        [(2, "maj"), 1, 3, 0],  # III II #iv° I
        [0, (1, "maj", -1), 3, 0],  # I  bII #iv° I
        [0, (3, "min"), 4, 0],  # I  iv V  I
        [0, (2, "maj"), 3, 0],  # I  III #iv° I
        [0, (4, "min"), 1, 0],  # I  v  II I
    ],
    "mixolydian": [
        [0, (4, "maj"), 3, 3],  # I  V  IV IV
        [0, (3, "min"), 6, 0],  # I  iv VII I
        [0, (5, "maj", -1), 3, 0],  # I  bVI IV I
        [(6, "maj"), (2, "maj", -1), 3, 0],  # VII bIII IV I
        [0, (0, "min"), 3, 0],  # I  i  IV I
        [(4, "7"), 3, 0, 0],  # V7 IV I  I
        [0, (1, "maj"), 3, 0],  # I  II IV I
        [(4, "7"), 6, 0, 0],  # V7 VII I  I
    ],
}

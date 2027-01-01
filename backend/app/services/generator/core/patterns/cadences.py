"""Каденции: чем закрывается секция и как отвечает повтор."""

from __future__ import annotations

from .weights import _require


# каким аккордом закрывается 8-й такт секции (тип каденции), по ладам
# мажорная доминанта V в миноре — это и есть повышенная 7-я ступень
# modal/backdoor закрывают секцию на bVII (тоника + 10 полутонов).
# В дорийском и миксолидийском bVII диатонична, в мажоре и гармонических
# ладах это низкая VII — хроматика, которую страхует enforce_chromatic_color().
CADENCE = {
    "major": {
        "authentic": (0, "maj"),
        "plagal": (0, "maj"),
        "half": (4, "maj"),
        "deceptive": (5, "min"),
        "open": (4, "maj"),
        "modal": (6, "maj", -1),
        "backdoor": (6, "maj", -1),
    },
    "minor": {
        "authentic": (0, "min"),
        "plagal": (0, "min"),
        "half": (4, "maj"),
        "deceptive": (5, "maj"),
        "open": (4, "maj"),
        "modal": (6, "maj"),
        "backdoor": (6, "maj"),
    },
    "harmonic_minor": {
        "authentic": (0, "min"),
        "plagal": (0, "min"),
        "half": (4, "maj"),
        "deceptive": (5, "maj"),
        "open": (4, "maj"),
        "modal": (6, "maj", -1),
        "backdoor": (6, "maj", -1),
    },
    # в гармоническом мажоре bVI — увеличенное трезвучие (Ab–C–E), а не
    # минорная/мажорная секста: обманчивая каденция закрывается на iv —
    # единственный устой этого лада ниже тоники (см. PASSING_ONLY)
    "harmonic_major": {
        "authentic": (0, None),
        "plagal": (0, None),
        "half": (4, None),
        "deceptive": (3, None),
        "open": (4, None),
        "modal": (6, "maj", -1),
        "backdoor": (6, "maj", -1),
    },
    "dorian": {
        "authentic": (0, None),
        "plagal": (0, None),
        "half": (4, None),
        "deceptive": (2, None),
        "open": (3, None),
        "modal": (6, "maj"),
        "backdoor": (6, "maj"),
    },
    # в фригийском V — уменьшённый, поэтому половинная каденция стоит
    # на bII (неаполитанский), а не на v°
    "phrygian": {
        "authentic": (0, None),
        "plagal": (0, None),
        "half": (1, "maj"),
        "deceptive": (5, None),
        "open": (3, None),
        "modal": (6, "maj"),
        "backdoor": (6, "maj"),
    },
    # в лидийском IV диатонически уменьшён: плагиальная каденция идёт
    # через #iv° (своя IV ступень лада), а краска — мажорная II
    # в лидийском bVII — хроматика: VI ступень лада высокая (B), нижняя VII
    # получается только альтерацией основания
    "lydian": {
        "authentic": (0, None),
        "plagal": (0, None),
        "half": (4, None),
        "deceptive": (5, None),
        "open": (1, None),
        "modal": (6, "maj", -1),
        "backdoor": (6, "maj", -1),
    },
    "mixolydian": {
        "authentic": (0, None),
        "plagal": (0, None),
        "half": (4, None),
        "deceptive": (5, None),
        "open": (6, None),
        "modal": (6, "maj"),
        "backdoor": (6, "maj"),
    },
}
# аккорд 7-го такта, который готовит каденцию (остальные виды — как вышло)
CADENCE_PREV = {"plagal": (3, None), "backdoor": (3, "min")}
# отвечающая каденция повторной секции: веса, а не rng.choice, чтобы
# modal/backdoor оставались краской (15–20 %), а plagal/deceptive не вытеснялись
CADENCE_REPLIES = ("authentic", "plagal", "deceptive", "modal", "backdoor")
CADENCE_WEIGHTS = {
    "authentic": 4,
    "plagal": 4,
    "deceptive": 3,
    "modal": 1,
    "backdoor": 1,
}
CADENCE_NEW = ("modal", "backdoor")

_require(set(CADENCE_NEW) <= set(CADENCE_REPLIES), "CADENCE_NEW: вид без веса")

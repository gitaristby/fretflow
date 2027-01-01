"""Ритм: пулы ячеек по ролям, мотив фразы, плотность 16-х."""

from __future__ import annotations

from .forms import FRESH_ROLES, material_key
from .patterns import (
    CELL_DURS,
    CELL_POOLS,
    CELLS,
    DOTTED_PAIR_CHANCE,
    FILL_CELLS,
    fits_chords,
)
from .tuning import get_tuning

# Длительность 16-й в единицах сетки мелодии (1/48 такта).
N16 = 3
# Длиннее этого — уже не «короткая нота» роли: склейка в `vary_cell()`
# останавливается на половинной. Смену гармонии на 3-й доле охраняет не
# этот предел, а `fits_chords()`: склейка, которая съела бы атаку в
# середине такта, отбрасывается, если в такте два аккорда.
MERGE_MAX = 24


def cell_n16(cell) -> int:
    """Сколько шестнадцатых нот в одной ритмической ячейке."""
    return sum(1 for d in cell if d == N16)


def section_weights(plan):
    """Сколько раз материал каждой НОВОЙ секции попадёт в итоговую форму.

    ``repeat`` копирует последнюю созданную секцию материала, поэтому его
    ноты уже посчитаны в весе источника. ``variation``/``solo`` реально
    генерируют новые ноты на тех же аккордах — у них свой вес 1. Ключ —
    индекс секции, которая генерируется заново; значение — её кратность.
    """
    mult = {}
    source = {}
    for i, (material, role) in enumerate(plan):
        key = material_key(material)
        if role == "repeat":
            if key not in source:
                raise ValueError(f"repeat без источника материала {material!r}")
            mult[source[key]] += 1
            continue
        mult[i] = 1
        if role in FRESH_ROLES:
            source[key] = i
    return mult


def role_pool(role):
    """Пул ячеек роли (неизвестная роль получает пул темы)."""
    return CELL_POOLS.get(role, CELLS)


def harmony_pool(pool, chords=1):
    """Ячейки пула, которые слышны в такте с ``chords`` аккордами.

    Смена гармонии возможна только в середине такта, поэтому в такте с
    двумя аккордами годится ячейка с атакой там (`patterns.fits_chords`),
    а синкопы — пауза на доле и перенос сквозь долю — остаются такту с
    одним аккордом. Исключение именно по числу аккордов, а не по позиции:
    пауза на 2-й или 4-й доле смены не скрывает и разрешена в любом такте.
    """
    if chords < 2:
        return list(pool)
    return [c for c in pool if fits_chords(c, chords)]


def pick_bar_cell(rng, pool, chords=1, n16=None):
    """Одна ячейка такта под готовую гармонию (``chords`` аккордов).

    Нужна секвенции: она копирует ритм темы, но её такты гармонизованы
    иначе, и синкопу, скрывающую смену на 3-й доле, туда ставить нельзя.
    При явном ``--n16`` сохраняется и число 16-х в такте — иначе поедет
    цель плотности.
    """
    cands = harmony_pool(pool, chords)
    if n16 is not None:
        exact = [c for c in cands if cell_n16(c) == n16]
        if exact:
            cands = exact
    return rng.choice(cands)


def pick_cells(rng, target, chords=(1, 1, 1, 1)):
    """4 ячейки, в которых ровно ``target`` нот длиной 1/16 (0..16).

    Счётчик точный: в такте бывает 0..4 шестнадцатых (пунктирные ячейки
    дают и 1, и 3), поэтому парами цель больше не делится. Внутри
    допустимого вилка такта ячейка выбирается через ``rng``, чтобы рисунок
    оставался разнообразным; бакеты 0..4 обязаны быть непустыми — это
    проверяет `tests/test_checks.py`. ``chords`` — число аккордов в каждом
    такте: синкопу в такт с двумя аккордами не ставит и точная плотность
    (бакеты непусты для обеих гармоний, это тоже проверка).
    """
    target = max(0, min(int(target), 16))
    picked = []
    left = target
    for i in range(4):
        bars_left = 4 - i
        low = max(0, left - 4 * (bars_left - 1))
        high = min(4, left)
        take = rng.randint(low, high)
        left -= take
        bucket = [c for c in CELLS if cell_n16(c) == take]
        picked.append(rng.choice(harmony_pool(bucket, chords[i])))
    return picked


def count_n16(sec) -> int:
    """Сколько нот длительностью 1/16 в готовой секции."""
    return sum(1 for n in sec["p1"] + sec["p2"] if n[1] == N16)


def is_dotted(cell) -> bool:
    """Есть ли в ячейке пунктир (9) или пунктирная пауза."""
    return any(abs(d) == 9 for d in cell)


def pick_motif(rng, pool_a, pool_b):
    """Две ячейки фразы (a, b): пунктир тянет за собой пунктир.

    Раньше четыре такта темы были четырьмя независимыми бросками, и фраза
    не повторялась. Теперь первые два такта — мотив: ``a`` задаёт идею,
    ``b`` её продолжает, а с ``DOTTED_PAIR_CHANCE`` пунктирный ``a``
    получает пунктирный ``b`` — краска звучит фразой, а не одиночной
    вспышкой. Пулы разные, потому что гармония тактов разная: синкопа
    годится не в каждый такт (`harmony_pool`).
    """
    a = rng.choice(pool_a)
    if is_dotted(a) and rng.random() < DOTTED_PAIR_CHANCE:
        dotted = [c for c in pool_b if is_dotted(c)]
        if dotted:
            return a, rng.choice(dotted)
    return a, rng.choice(pool_b)


def vary_cell(rng, cell, chords=1):
    """Ритмическая вариация ячейки: дробление или укрупнение одной ноты.

    Дробим ноту пополам (12 -> 6+6, 18 -> 9+9) или склеиваем две соседние
    одинаковые (6+6 -> 12, 12+12 -> 24). Сумма модулей и словарь
    длительностей сохраняются, паузы не двигаются.

    Операция разрешена только если её результат есть в словаре
    (`CELL_DURS`): половина 16-й (1.5) — не длительность. Склейка
    ограничена половинной (`MERGE_MAX`): 36 и 48 — длительности
    каденционного такта, где аккорд один на весь такт (`CADENCE_CELLS`).

    ``chords`` — число аккордов в такте. Если в такте два аккорда, склейка
    не имеет права съесть атаку в середине такта (там меняется гармония):
    вариант проверяется `patterns.fits_chords()`, и такой оператор просто
    выпадает из выбора.
    """
    options = []
    for i, d in enumerate(cell):
        if d > 0 and d % 2 == 0 and d // 2 in CELL_DURS:
            options.append([*cell[:i], d // 2, d // 2, *cell[i + 1 :]])
        if (
            d > 0
            and i + 1 < len(cell)
            and cell[i + 1] == d
            and 2 * d in CELL_DURS
            and 2 * d <= MERGE_MAX
        ):
            options.append([*cell[:i], 2 * d, *cell[i + 2 :]])
    options = [c for c in options if fits_chords(c, chords)]
    if not options:
        return list(cell)
    return rng.choice(options)


def melody_cells(rng, n16, role="theme", chords=(1, 1, 1, 1)):
    """4 ячейки темы: точная цель плотности или мотив ``a b a' fill``.

    ``--n16`` важнее фразы: при заданной цели ячейки подбираются точным
    счётчиком (`pick_cells`), и рисунок остаётся независимым по тактам.
    Без цели — мотив из двух тактов, его вариация третьим и подводка
    четвёртым: фраза повторяется и развивается, а не идёт случайным рядом.

    ``chords`` — число аккордов в каждом из четырёх тактов: в такт с двумя
    аккордами синкопа не попадает (`harmony_pool`), иначе смена гармонии
    на 3-й доле пришла бы без атаки.
    """
    if n16 is not None:
        return pick_cells(rng, n16, chords)
    pool = role_pool(role)
    a, b = pick_motif(rng, harmony_pool(pool, chords[0]), harmony_pool(pool, chords[1]))
    return [
        a,
        b,
        vary_cell(rng, a, chords[2]),
        rng.choice(harmony_pool(FILL_CELLS, chords[3])),
    ]


def split_halves(rng, specs):
    """8 спек на такт -> 16 спек на полутакт (плотность `HALF_CHANCE`).

    В части тактов вторая половина берёт аккорд следующего такта
    (антиципация): смена приходится ровно на 3-ю долю, новых ступеней не
    появляется, а гармония остаётся узнаваемой. Такт с подводкой к
    каденции и такт каденции (7-й и 8-й) не трогаем: их вторые половины
    задаёт `gen_section()`.
    """
    out = []
    last = len(specs) - 2  # 7-й и 8-й такты — каденция
    for b, spec in enumerate(specs):
        second = spec
        if b < last and rng.random() < get_tuning().half_chance:
            nxt = specs[b + 1]
            if nxt != spec:
                second = nxt
        out.append(spec)
        out.append(second)
    return out

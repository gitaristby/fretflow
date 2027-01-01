"""Гитара: velocity из позиции (сетка 1/48) и стаккато коротких нот."""

from __future__ import annotations

from .theory import S16, S48
from .tuning import (
    GUITAR_ARC_END as GUITAR_ARC_END,
    GUITAR_ARC_VEL as GUITAR_ARC_VEL,
    GUITAR_BASE_VEL as GUITAR_BASE_VEL,
    get_tuning,
)


# Артикуляция гитары: velocity считается из позиции, а не пишется константой.
GUITAR_VEL_LO, GUITAR_VEL_HI = 30, 112
GUITAR_ACCENT = ((48, 14), (24, 8), (12, 4))  # доля > восьмая > 16-я
ARC_VEL = GUITAR_ARC_VEL  # подъём дуги к середине пьесы
ARC_END = GUITAR_ARC_END  # спад к последнему такту
# Стаккато 16-х — ровно 1/32, а не доля от 1/16. Длительность вне сетки
# (86 тиков) сбивала нотные редакторы: они выводят минимальное деление из
# длительностей и переквантовывают остальное. 1/32 читается всеми.
STACCATO_TICKS = S16 // 2


def guitar_velocity(pos48, total48):
    """Velocity гитарной ноты: акцент позиции плюс медленная дуга пьесы.

    Акцент считается по сетке мелодии 1/48 (доля → восьмая → 16-я →
    дробные), дуга медленно
    поднимает громкость к середине и опускает её к концу: без этого вся
    мелодия звучит одинаково ровно, как метроном.
    """
    tuning = get_tuning()
    accent = next((a for grid, a in GUITAR_ACCENT if pos48 % grid == 0), 0)
    f = pos48 / max(1, total48)  # 0 — начало, 1 — конец
    arc = round(
        tuning.guitar_arc_vel * (1 - abs(2 * f - 1)) - tuning.guitar_arc_end * f
    )
    return max(
        GUITAR_VEL_LO,
        min(GUITAR_VEL_HI, tuning.guitar_base_vel + accent + arc),
    )


def guitar_gate(dur48):
    """Длина звучания в тиках: 16-е — стаккато на 1/32.

    Короткая нота (16-я = 3 единицы 1/48) звучит половину своей длины, но
    не дольше 1/32 (`STACCATO_TICKS`) — так мелодия не слипается. Остальные
    ноты звучат целиком; выдержанная финальная (`dur48 == 48`) не
    сокращается никогда: иначе каденция обрывается на полуслове.
    """
    if dur48 <= 3:
        return min(STACCATO_TICKS, dur48 * S48 // 2)
    return dur48 * S48

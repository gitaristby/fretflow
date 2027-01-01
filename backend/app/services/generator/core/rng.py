"""Выводимые подпотоки rng: seed плюс теги -> независимый random.Random.

Один поток на всю пьесу связывал все решения: новый бросок в середине
пайплайна сдвигал мелодии на всех сидах, а golden-эталоны ловили регресс
только целиком. Поток, выведенный из сида и тегов, живёт сам по себе:
``rng_for(seed, "section", "2")`` не зависит от того, сколько раз бросили
в секции 1 или в пианино.
"""

from __future__ import annotations

import hashlib
import random


def rng_for(seed: int, *tags: str) -> random.Random:
    """Поток ``seed`` для тегов (``"section", "2"``, ``"piano"``, ...).

    Теги — имена решений, а не числа бросков: одинаковый набор тегов даёт
    одинаковый поток при любом порядке вызовов в других потоках. Тег
    приводится к строке, чтобы ``rng_for(seed, "section", 2)`` работал.
    """
    key = f"{seed}:" + ":".join(str(tag) for tag in tags)
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))

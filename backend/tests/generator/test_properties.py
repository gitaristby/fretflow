"""Свойства чистых функций: hypothesis вместо перебора примеров."""

from __future__ import annotations

import random

from hypothesis import given, strategies as st

from app.services.generator.core.harmony import midi_of_deg
from app.services.generator.core.patterns import (
    ALL_CELLS,
    CELL_DURS,
    CELLS,
    CELLS_ACTIVE,
    FILL_CELLS,
    fits_chords,
)
from app.services.generator.core.pitch import (
    Pitch,
    as_pitch,
    midi_of_pitch,
    pitch_from_midi,
)
from app.services.generator.core.rhythm import harmony_pool, split_halves, vary_cell
from app.services.generator.core.theory import KEY_PC, MODES

ROOTS = st.sampled_from(sorted({48 + pc for pc in KEY_PC.values()}))
MODES_ST = st.sampled_from(MODES)
DEGREES = st.integers(min_value=-5, max_value=26)


@given(deg=DEGREES, root=ROOTS, mode=MODES_ST)
def test_pitch_from_midi_is_inverse(deg, root, mode):
    """pitch_from_midi ∘ midi_of_pitch == id на сетке лада."""
    pitch = Pitch(deg, 0)
    midi = midi_of_pitch(pitch, root, mode)
    back = pitch_from_midi(midi, root, mode, lo=-7, hi=28)
    assert back == pitch
    assert midi_of_pitch(back, root, mode) == midi


def covers_quarters(cell):
    """Атака на каждой четверти — прежнее, более строгое правило.

    Оставлено для контраста: синкопа в такте с одним аккордом его нарушает,
    и это законно — смены гармонии, к которой готовила атака, там нет.
    """
    return all(q in [pos for pos, _d in _attacks(cell)] for q in (0, 12, 24, 36))


def _attacks(cell):
    pos, out = 0, []
    for d in cell:
        if d > 0:
            out.append((pos, d))
        pos += abs(d)
    return out


@given(chords=st.sampled_from((1, 2)))
def test_harmony_pool_keeps_change_audible(chords):
    """Отбор по гармонии: в такт с двумя аккордами синкопа не попадает.

    В такте с одним аккордом менять нечего, поэтому пул отдаётся целиком:
    пауза на доле и перенос сквозь долю — легальная синкопа, а не ошибка.
    """
    for pool in (CELLS, FILL_CELLS, CELLS_ACTIVE):
        out = harmony_pool(pool, chords)
        assert out, "пул роли опустел: генерация упала бы на rng.choice"
        if chords == 2:
            assert all(fits_chords(c, 2) for c in out)
        else:
            assert len(out) == len(pool)


def test_syncopation_is_legal():
    """Синкопа — легальный рисунок, а не ошибка.

    В такте с ОДНИМ аккордом пауза на доле и перенос сквозь долю ничего не
    скрывают, поэтому такие ячейки живут в пулах, а отбор по гармонии
    (`harmony_pool`) не пускает их в такт с двумя аккордами.
    """
    synco = [c for c in ALL_CELLS if not covers_quarters(c)]
    assert synco, "в пулах нет ни одной синкопы"
    assert any(not fits_chords(c, 2) for c in synco), (
        "ни одна синкопа не требует такта с одним аккордом"
    )


@given(cell=st.sampled_from(ALL_CELLS))
def test_cell_is_exactly_one_bar(cell):
    """Каждая ячейка любого пула (и пунктир, и пауза) — ровно такт."""
    assert sum(abs(d) for d in cell) == 48
    assert all(abs(d) in CELL_DURS for d in cell)


@given(
    cell=st.sampled_from(ALL_CELLS),
    chords=st.sampled_from((1, 2)),
    seed=st.integers(0, 2**63 - 1),
)
def test_vary_cell_keeps_invariants(cell, chords, seed):
    """Дробление/укрупнение ноты не ломает ни одного инварианта ячейки.

    `rhythm.vary_cell()` пишет третий такт темы: сумма такта, словарь
    длительностей и позиции пауз обязаны сохраниться, иначе фраза тихо
    ломает `--n16`. Кроме того в такте с ДВУМЯ аккордами вариация не имеет
    права съесть атаку на 3-й доле: там меняется гармония, и слушатель
    должен услышать смену (`fits_chords`). В такте с одним аккордом
    сквозь долю тянуть можно — это синкопа, а не ошибка.
    """
    out = vary_cell(random.Random(seed), cell, chords=chords)
    assert sum(abs(d) for d in out) == 48
    assert all(abs(d) in CELL_DURS for d in out)
    assert out[0] > 0
    assert [d for d in out if d < 0] == [d for d in cell if d < 0]
    if chords == 2 and fits_chords(cell, 2):
        assert fits_chords(out, 2)


@given(
    specs=st.lists(st.integers(min_value=-3, max_value=9), min_size=1, max_size=12),
    seed=st.integers(min_value=0, max_value=2**63 - 1),
)
def test_split_halves_keeps_pitch_classes(specs, seed):
    """Антиципация не вводит новых ступеней: только уже бывшие в такте."""
    out = split_halves(random.Random(seed), specs)
    assert len(out) == 2 * len(specs)
    assert set(out) <= set(specs)
    assert set(specs) <= set(out)


@given(deg=st.integers(min_value=-20, max_value=40), alt=st.integers(-2, 2))
def test_as_pitch_keeps_alteration(deg, alt):
    """Pitch не теряет альтерацию: расстояние считается в полутонах."""
    p = as_pitch(Pitch(deg, alt))
    assert (p.deg, p.alt) == (deg, alt)
    assert midi_of_deg(deg, 48) + alt == midi_of_pitch(p, 48)

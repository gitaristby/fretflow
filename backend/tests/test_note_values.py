"""Every standard value has exactly one code in each export format.

`NOTE_VALUES`/`TRIPLET_VALUES` (`midi_score.notation`) are the only list of note
values the hub knows. The MusicXML `<type>` and the GuitarPro `Duration.value`
are derived from a `Value` by `value_name`/`value_gp`, so a new value or tuplet
is one edit instead of three parallel tables that can drift apart.

The expectations below are the tables the writers used to carry themselves,
copied here once as the reference. If a codec disagrees with them, the export of
every stored track changed — which is exactly what these tests are for.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from app.services import midi_score

# The retired `guitarpro.GP_VALUES`: quarter-note length → (code, dotted, tuplet).
GP_REFERENCE: dict[Fraction, tuple[int, bool, tuple[int, int] | None]] = {
    Fraction(6): (1, True, None),
    Fraction(4): (1, False, None),
    Fraction(3): (2, True, None),
    Fraction(2): (2, False, None),
    Fraction(3, 2): (4, True, None),
    Fraction(1): (4, False, None),
    Fraction(3, 4): (8, True, None),
    Fraction(1, 2): (8, False, None),
    Fraction(3, 8): (16, True, None),
    Fraction(1, 4): (16, False, None),
    Fraction(3, 16): (32, True, None),
    Fraction(1, 8): (32, False, None),
    Fraction(3, 32): (64, True, None),
    Fraction(1, 16): (64, False, None),
    Fraction(2, 3): (4, False, (3, 2)),
    Fraction(1, 3): (8, False, (3, 2)),
    Fraction(1, 6): (16, False, (3, 2)),
    Fraction(1, 12): (32, False, (3, 2)),
    Fraction(1, 24): (64, False, (3, 2)),
}

# The retired `musicxml._NAME_BY_QUARTERS`: quarter-note length → (`<type>`, dots).
MUSICXML_REFERENCE: dict[Fraction, tuple[str, int]] = {
    Fraction(6): ("whole", 1),
    Fraction(4): ("whole", 0),
    Fraction(3): ("half", 1),
    Fraction(2): ("half", 0),
    Fraction(3, 2): ("quarter", 1),
    Fraction(1): ("quarter", 0),
    Fraction(3, 4): ("eighth", 1),
    Fraction(1, 2): ("eighth", 0),
    Fraction(3, 8): ("16th", 1),
    Fraction(1, 4): ("16th", 0),
    Fraction(3, 16): ("32nd", 1),
    Fraction(1, 8): ("32nd", 0),
    Fraction(3, 32): ("64th", 1),
    Fraction(1, 16): ("64th", 0),
}

# The MusicXML vocabulary by plain (undotted) quarter length: a dot adds a
# `<dot>` element, it does not rename the value.
MIDI_VALUE_NAMES: dict[Fraction, str] = {
    Fraction(4): "whole",
    Fraction(2): "half",
    Fraction(1): "quarter",
    Fraction(1, 2): "eighth",
    Fraction(1, 4): "16th",
    Fraction(1, 8): "32nd",
    Fraction(1, 16): "64th",
}

ALL_VALUES = midi_score.NOTE_VALUES + midi_score.TRIPLET_VALUES


@pytest.mark.parametrize("value", ALL_VALUES, ids=lambda value: str(value.quarters))
def test_gp_code_matches_the_reference(value: midi_score.Value) -> None:
    assert midi_score.value_gp(value) == GP_REFERENCE[value.quarters]


@pytest.mark.parametrize("value", midi_score.NOTE_VALUES, ids=lambda v: str(v.quarters))
def test_musicxml_type_matches_the_reference(value: midi_score.Value) -> None:
    assert midi_score.value_name(value) == MUSICXML_REFERENCE[value.quarters][0]


def test_the_references_cover_exactly_the_standard_values() -> None:
    """A value added to the list must be checked here, not export-untested."""
    quarters = {value.quarters for value in ALL_VALUES}
    assert quarters == set(GP_REFERENCE)
    assert {value.quarters for value in midi_score.NOTE_VALUES} == set(
        MUSICXML_REFERENCE
    )
    assert {name for name, _dots in MUSICXML_REFERENCE.values()} == set(
        MIDI_VALUE_NAMES.values()
    )


def test_dots_are_reported_next_to_the_base_name() -> None:
    """A dotted value is its plain value plus dots, in both formats alike.

    The code of a dotted whole is the code of a whole: the dot doubles what is
    written, not what is named, which is why `value_base` strips it first.
    """
    for value in midi_score.NOTE_VALUES:
        number, dotted, tuplet = midi_score.value_gp(value)
        base = midi_score.value_base(value)
        assert dotted is (value.dots > 0)
        assert tuplet is None
        assert number == Fraction(4) / base
        assert midi_score.value_name(value) == MIDI_VALUE_NAMES[base]
        if not value.dots:
            assert base == value.quarters


def test_tuplets_keep_their_ratio_and_no_dot() -> None:
    """A 3:2 value is written as the value it takes the time of."""
    for value in midi_score.TRIPLET_VALUES:
        number, dotted, tuplet = midi_score.value_gp(value)
        enters, times = tuplet or (0, 0)
        assert (enters, times) == (3, 2)
        assert dotted is False
        base = value.quarters * Fraction(enters, times)
        assert midi_score.value_base(value) == base
        assert number == Fraction(4) / base


def test_off_grid_lengths_have_no_value_and_no_code() -> None:
    """A staccato of the old generator ends off the grid: `snap` handles it.

    Nothing here may raise `KeyError`: the writers ask for a value first and
    fall back to decomposition when there is none.
    """
    assert midi_score.value_at(4, 48) is None
    assert midi_score.value_at(86, 480) is None
    assert midi_score.value_at(360, 480) == midi_score.Value(Fraction(3, 4), 1)

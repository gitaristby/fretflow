"""The base-melody marker shared by the generator, exports and the trainer."""

from __future__ import annotations

import re
from pathlib import Path

from app.services import midi_score
from app.services.generator.core import MELODY_MARKER

from .test_musicxml import _midi

ROOT = Path(__file__).resolve().parents[2]


def test_frontend_melody_marker_matches_the_backend() -> None:
    """The trainer keeps its own copy of the literal; a test keeps them equal."""
    source = (ROOT / "frontend" / "src" / "trainer" / "model" / "score.ts").read_text(
        encoding="utf-8"
    )
    match = re.search(r'export const MELODY_MARKER = "([^"]+)";', source)

    assert match is not None
    assert match.group(1) == MELODY_MARKER == "[FF-MELODY]"


def test_track_name_marker_is_not_a_chord_marker() -> None:
    """The marker lives in track_name; chord markers are `marker` meta events."""
    score = midi_score.read(_midi([(0, 480, 69, 100)], name=f"Guitar {MELODY_MARKER}"))

    assert score.tracks[0].name == f"Guitar {MELODY_MARKER}"
    assert score.markers == []

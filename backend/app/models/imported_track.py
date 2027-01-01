"""Detail row of a user-uploaded MIDI file.

Imported files keep the fields that describe the upload itself: the original
name, the checksum, the selected voices and the tempo of the file (a float,
because uploaded MIDI is not restricted to whole BPM). The columns the library
reads — id, owner, title, counts, dates, `import_hash` — live in `tracks`
(`models/track.py`), shared with generated tracks.

The stored selection is a column like any other: counting the voices it holds
for the `import` block of `TrackOut` is `schemas/track.py`'s job.
"""

from __future__ import annotations

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .track import KIND_IMPORTED, Track


class ImportedTrack(Track):
    __tablename__ = "imported_tracks"

    id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tracks.id", ondelete="CASCADE"),
        primary_key=True,
    )

    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # `{"include": ["0:0", "3:1"], "display": "3:1"}`, as reported by the import page.
    selection_json: Mapped[str] = mapped_column(Text, nullable=False)
    # Index of the voice shown on the fretboard in the assembled MIDI file.
    display_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_voices: Mapped[int] = mapped_column(Integer, nullable=False)

    # Tempo of the uploaded file; fractional values are normal.
    bpm: Mapped[float] = mapped_column(Float, nullable=False)
    time_signature: Mapped[str] = mapped_column(String(16), nullable=False)

    __mapper_args__ = {"polymorphic_identity": KIND_IMPORTED}

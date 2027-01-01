"""Detail row of a track produced by the generator.

The MIDI payload lives in `data/midi/{id}.mid`; the row is the only place that
binds the file to its metadata (owner, tempo, title, parameters), so a copy of a
track owns its own file. What both kinds share — id, owner, title, counts,
dates, `config_hash` — lives in `tracks` (`models/track.py`); this table holds
only the generator parameters and what the run reported.
"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .track import KIND_GENERATED, Track


class GeneratedTrack(Track):
    __tablename__ = "generated_tracks"

    id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tracks.id", ondelete="CASCADE"),
        primary_key=True,
    )

    seed: Mapped[int] = mapped_column(Integer, nullable=False)

    # Tempo of playback (whole BPM): the MIDI itself is always written at 120.
    bpm: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(4), nullable=False)
    mode: Mapped[str] = mapped_column(String(24), nullable=False)
    # Widened for the longer form names (`head_solo`).
    form: Mapped[str] = mapped_column(String(16), nullable=False)
    bars: Mapped[int] = mapped_column(Integer, nullable=False)
    strings: Mapped[int] = mapped_column(Integer, nullable=False)
    borrowed: Mapped[str] = mapped_column(String(8), nullable=False, default="off")
    n16: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # JSON list of explicitly selected extra instruments, `NULL` means the
    # generator rolled them automatically.
    extra_instruments: Mapped[str | None] = mapped_column(Text, nullable=True)

    total_bars: Mapped[int] = mapped_column(Integer, nullable=False)
    lo: Mapped[str] = mapped_column(String(8), nullable=False)
    hi: Mapped[str] = mapped_column(String(8), nullable=False)
    # JSON list of extra-accompaniment pool keys in MIDI track order, e.g.
    # `["nylon_guitar", "nylon_guitar", "flute"]`; `[]` for old rows.
    extra_instruments_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]"
    )

    __mapper_args__ = {"polymorphic_identity": KIND_GENERATED}

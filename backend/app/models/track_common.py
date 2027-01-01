"""Columns shared by every kind of library track.

The library, the feed, the catalog and the API address all tracks through the
same contract: an id, an owner, a title, visibility, counting fields and a
creation time. Declaring them once keeps the base table and the
detail tables from drifting apart and makes a new common field (e.g. soft
deletion or a play counter) a single edit.

Only the shared surface lives here. Anything that describes how the track came
to be (generator parameters, upload metadata) stays in the concrete model, and
`bpm` is deliberately not shared: integer for generated tracks, float for files.

How a track is *shown* is not here either: the download URLs are built by the
response schemas (`schemas/track.py`), so a model row never spells an API path.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..core.time import utcnow
from .visibility import VISIBILITY_DRAFT, VISIBILITY_PUBLIC


class TrackColumnsMixin:
    """Common columns and accessors of a library track.

    `sort_order=-1` keeps these columns ahead of the concrete model's own ones,
    so `id` stays the first column of the table (otherwise declarative puts
    mixin columns after the class columns).
    """

    id: Mapped[str] = mapped_column(String(36), primary_key=True, sort_order=-1)
    owner_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        sort_order=-1,
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False, sort_order=-1)
    visibility: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=VISIBILITY_PUBLIC,
        sort_order=-1,
    )

    notes_count: Mapped[int] = mapped_column(Integer, nullable=False, sort_order=-1)
    secs: Mapped[float] = mapped_column(Float, nullable=False, sort_order=-1)
    # Size of the MIDI file on disk; the per-user disk quota sums this column
    # instead of stat-ing every file of the owner on each request. Callers store
    # the real size; `0` keeps a row constructible on its own (fixtures, tests).
    bytes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, sort_order=-1
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, sort_order=-1
    )

    @property
    def saved(self) -> bool:
        """Whether the row is in a library; a preview draft is not.

        Serialized as `saved` in `TrackOut`, so the SPA can offer "add to the
        library" instead of the actions of a stored track.
        """
        return self.visibility != VISIBILITY_DRAFT


__all__ = ["TrackColumnsMixin"]

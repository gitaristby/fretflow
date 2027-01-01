"""Upload and selection schemas of the MIDI import flow.

The response of an upload is everything the import page needs: a same-origin
`src` for the draft bytes, the display name and the optional full SoundFont URL.
The selection sent back is validated against the real voices in the file, not
only against its shape.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .common import UtcDateTime

VOICE_ID_PATTERN = r"^\d{1,3}:\d{1,3}$"


class ImportDraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    src: str
    title: str
    original_name: str
    bytes: int
    created_at: UtcDateTime
    # `None` while the full bank is not provisioned; the import page then works
    # without listening instead of failing on a 404.
    sf: str | None = None


class ImportSelectionIn(BaseModel):
    """Full snapshot from the import page: voices to import and the display one."""

    model_config = ConfigDict(extra="forbid", strict=True)

    # An empty list is a business error (`import_invalid_selection`), not a
    # Pydantic one: the service knows the difference and the frontend shows the
    # dedicated message.
    include: list[str] = Field(max_length=64)
    display: str = Field(pattern=VOICE_ID_PATTERN)


__all__ = ["ImportDraftOut", "ImportSelectionIn"]

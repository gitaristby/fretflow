"""Track request/response schemas.

Both kinds share the fields the library needs. `TrackOut` is a discriminated
union on `kind`, so the frontend can narrow to generator parameters or to the
import summary without guessing from missing fields.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    computed_field,
)

from .common import UtcDateTime

TitleStr = Annotated[str, Field(min_length=1, max_length=120)]


class TrackGenerateIn(BaseModel):
    """Generator parameters; `count` is not part of the contract at all."""

    model_config = ConfigDict(extra="forbid", strict=True)

    bpm: int = 96
    key: str = "C"
    mode: str = "major"
    form: str = "auto"
    bars: int = 8
    strings: int = 4
    borrowed: str = "off"
    n16: int | None = None
    # Explicit pool keys (unique); null lets the generator pick 2-4 at random.
    extra_instruments: list[str] | None = None
    # A decimal string: the range reaches 2**63 - 1, which a JSON number cannot
    # carry safely in a browser.
    seed: str = "1"


class TrackRenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: TitleStr


class TrackOwnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str


class TrackBaseOut(BaseModel):
    """Fields present in both tables; no joins needed for a union listing."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    owner: TrackOwnerOut
    visibility: str
    # False for a freshly generated preview: playable and practiseable, but not
    # in any library until `POST /api/tracks/{id}/save`.
    saved: bool

    bpm: float
    notes_count: int
    secs: float

    created_at: UtcDateTime

    # Versioned URL of the SoundFont bank this kind should play, if provisioned.
    soundfont_url: str | None = None

    # Social fields: the count is public, `liked` is relative to the viewer.
    likes_count: int = 0
    liked: bool = False

    # The download URLs are representation, not storage: they are built from the
    # id here, so the row itself never spells an API path.
    @computed_field
    @property
    def midi_url(self) -> str:
        return f"/api/tracks/{self.id}/midi/download"

    @computed_field
    @property
    def musicxml_url(self) -> str:
        return f"/api/tracks/{self.id}/musicxml"

    @computed_field
    @property
    def gp_url(self) -> str:
        return f"/api/tracks/{self.id}/gp"

    @computed_field
    @property
    def layout_url(self) -> str:
        """String and fret of every note, for the trainer's fretboard."""
        return f"/api/tracks/{self.id}/layout"


class GeneratedTrackOut(TrackBaseOut):
    kind: Literal["generated"] = "generated"

    # Stored and hashed as an int, serialized as the same decimal string the
    # request used: the wire format is symmetric.
    seed: Annotated[int, PlainSerializer(str, return_type=str)]
    key: str
    mode: str
    form: str
    bars: int
    strings: int
    borrowed: str
    n16: int | None

    total_bars: int
    lo: str
    hi: str

    # Read to parse the accompaniment keys, never sent to the SPA as-is.
    extra_instruments_json: str = Field(exclude=True)
    # Raw request parameter: JSON list of selected keys, null means auto.
    extra_instruments_param: str | None = Field(
        default=None, exclude=True, validation_alias="extra_instruments"
    )

    @computed_field
    @property
    def extra_instruments(self) -> list[str]:
        """Canonical keys of the extra accompaniment tracks, in MIDI order."""
        try:
            parsed = json.loads(self.extra_instruments_json)
        except (ValueError, TypeError):
            return []
        if not isinstance(parsed, list):
            return []
        return [item for item in parsed if isinstance(item, str)]

    @computed_field
    @property
    def extra_instruments_selected(self) -> list[str] | None:
        """Selected pool keys; `null` means the automatic 2-4 roll."""
        if self.extra_instruments_param is None:
            return None
        try:
            parsed = json.loads(self.extra_instruments_param)
        except (ValueError, TypeError):
            return []
        if not isinstance(parsed, list):
            return []
        return [item for item in parsed if isinstance(item, str)]


class ImportSummary(BaseModel):
    """What an imported track reports instead of generator parameters."""

    model_config = ConfigDict(from_attributes=True)

    original_name: str
    source_voices: int
    included_voices: int
    display_index: int
    time_signature: str


class ImportedTrackOut(TrackBaseOut):
    """An uploaded file: its own columns plus the `import` summary.

    The summary's fields are row columns, so they are declared here only to be
    read and then hidden from the JSON (`exclude=True`): the response reports
    them nested under `import`, exactly as before.
    """

    kind: Literal["imported"] = "imported"

    original_name: str = Field(exclude=True)
    source_voices: int = Field(exclude=True)
    display_index: int = Field(exclude=True)
    time_signature: str = Field(exclude=True)
    # Read to count the included voices, never sent to the SPA.
    selection_json: str = Field(exclude=True)

    # `import` is a Python keyword; the field is serialized under that key.
    @computed_field(alias="import")
    @property
    def import_info(self) -> ImportSummary:
        """What the SPA shows instead of generator parameters.

        `included_voices` comes from the stored selection, so the UI can say
        "N of M voices" without a second column that could disagree with it. A
        damaged value reports no included voices instead of failing the whole
        response.
        """
        try:
            included = len(json.loads(self.selection_json).get("include", []))
        except (ValueError, TypeError, AttributeError):
            included = 0
        return ImportSummary(
            original_name=self.original_name,
            source_voices=self.source_voices,
            included_voices=included,
            display_index=self.display_index,
            time_signature=self.time_signature,
        )


TrackOut = Annotated[
    GeneratedTrackOut | ImportedTrackOut,
    Field(discriminator="kind"),
]


class TrackPage(BaseModel):
    items: list[TrackOut]
    total: int
    limit: int
    offset: int


class CatalogFacets(BaseModel):
    """Filter values present in the public generated-track catalog."""

    keys: list[str]
    modes: list[str]
    strings: list[int]


class LikeState(BaseModel):
    """Result of a like/unlike toggle; the count is already updated."""

    liked: bool
    likes_count: int

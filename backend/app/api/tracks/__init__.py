"""Track generation, previews, listing, renaming, deletion and MIDI download.

Both generated and imported tracks are addressed by the same public id: every
lookup goes through `services.tracks.find_any`, which reads the base `tracks`
row and hands back the concrete kind, and only `POST /api/tracks` writes the
generated detail.

The routes are split by what they touch, so a change reads only its own part:
`common.py` — lookups, ownership checks and download headers; `reads.py` —
listings and one track by id; `lifecycle.py` — preview, save, take, rename,
delete; `social.py` — likes; `files.py` — MIDI, layout, MusicXML and GuitarPro
downloads.
Import order below is route order: `/catalog/facets` must register before
`/{track_id}`.
"""

from __future__ import annotations

from ._router import router
from . import reads, lifecycle, social, files  # noqa: F401  (register the routes)

__all__ = ["router"]

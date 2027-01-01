"""Names of a track: the download attachment and the default generated title.

The download name is derived from the stored title only; the HTTP layer adds the
ASCII fallback and the RFC 5987 form (`api/tracks/http.py`). The default title
is the generator's own naming, re-exported so a caller that already holds a
track row does not import `services.generator` for one string.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from ...models.track import Track
from .. import generator

# Letters of any script, digits and `.`, `_`, `-`, `#` survive; everything else
# (path separators, quotes, `:`, `*`, control chars) becomes `_`. `#` is kept
# because a key like `C#m` is a musical name, not a fragment marker: the file
# name travels in `Content-Disposition`, never in a URL.
_UNSAFE_FILENAME = re.compile(r"[^\w.#-]+")


def download_name(row: Track, *, ext: str = "mid") -> str:
    """Attachment name derived from the (public) title.

    Any script is allowed (a Russian title stays readable);
    `api/tracks/http.py:_content_disposition` adds the ASCII fallback and the
    RFC 5987 UTF-8 form.
    """
    title = unicodedata.normalize("NFC", row.title)
    cleaned = _UNSAFE_FILENAME.sub("_", title).strip("._-")
    cleaned = cleaned[:80] or row.id
    return f"{cleaned}.{ext}"


def default_title(params: dict[str, Any]) -> str:
    """Default title of a generated track (`Am - aa - 96 BPM`)."""
    return generator.default_title(params)


__all__ = ["default_title", "download_name"]

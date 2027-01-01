"""HTTP-only parts of serving a stored track: download headers.

Lookups and ownership checks are domain policy and live in
`services/access.py`; what is left here is the wire format of the response. A
download name is sanitized by `services.tracks.download_name`, so neither the
ASCII fallback nor the RFC 5987 form can carry a quote or a path separator.
"""

from __future__ import annotations

import re
from urllib.parse import quote

_ASCII_GAP = re.compile(r"_{2,}")


def _ascii_fallback(filename: str) -> str:
    """Name for clients that ignore `filename*`: same stem, Latin where possible.

    A Cyrillic stem loses its letters (`Фа диез` → `aa_-_96_BPM`); that is the
    price of an ASCII-only header, and the RFC 5987 parameter is what modern
    browsers actually read. An empty stem falls back to `track`.
    """
    stem, dot, ext = filename.rpartition(".")
    if not dot:
        stem, ext = filename, ""
    ascii_stem = _ASCII_GAP.sub("_", stem.encode("ascii", "ignore").decode())
    ascii_stem = ascii_stem.strip("_.-") or "track"
    return f"{ascii_stem}.{ext}" if ext else ascii_stem


def _content_disposition(filename: str) -> str:
    """`attachment` header with an ASCII fallback and the RFC 5987 UTF-8 name.

    Modern clients read `filename*`, so a Russian title arrives intact; the
    quoted `filename` keeps old clients and download managers working.
    """
    header = f'attachment; filename="{_ascii_fallback(filename)}"'
    if quote(filename) != filename:
        header = f"{header}; filename*=UTF-8''{quote(filename)}"
    return header


def _attachment(filename: str) -> dict[str, str]:
    return {"content-disposition": _content_disposition(filename)}


__all__ = ["_attachment"]

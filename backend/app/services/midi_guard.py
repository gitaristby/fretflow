"""Structural check of untrusted MIDI bytes.

The upload is attacker-controlled input for a parser, so the byte layout is
verified before `mido` ever sees it: header shape, chunk boundaries, track
count. Anything that does not add up is rejected with `bad_midi` or a more
specific code; `mido` then runs a second pass over a structure that cannot
contain out-of-bounds reads.
"""

from __future__ import annotations

from ..core.error_codes import ErrorCode
from ..core.errors import fail

HEADER = b"MThd"
TRACK = b"MTrk"
HEADER_LENGTH = 14  # 4-byte chunk id + 4-byte length + 6-byte payload
MAX_TRACKS = 64
# Leftover bytes after the last complete chunk are tolerated only if tiny.
MAX_TRAILING_BYTES = 1024


def check_structure(data: bytes) -> None:
    """Raise `ApiError` unless `data` is a structurally sound type 0/1 file."""
    if len(data) < HEADER_LENGTH or data[:4] != HEADER:
        raise fail(422, ErrorCode.BAD_MIDI)
    if int.from_bytes(data[4:8], "big") != 6:
        raise fail(422, ErrorCode.BAD_MIDI)

    fmt = int.from_bytes(data[8:10], "big")
    if fmt not in (0, 1):
        # Type 2 tracks are asynchronous; one timeline is not defined.
        raise fail(422, ErrorCode.MIDI_FORMAT_UNSUPPORTED)

    track_count = int.from_bytes(data[10:12], "big")
    if track_count < 1:
        raise fail(422, ErrorCode.BAD_MIDI)
    if track_count > MAX_TRACKS:
        raise fail(422, ErrorCode.TOO_MANY_TRACKS)

    division = int.from_bytes(data[12:14], "big")
    # SMPTE timing sets the high bit and is not what the hub accepts.
    if division < 1 or division > 32767:
        raise fail(422, ErrorCode.BAD_MIDI)

    offset = HEADER_LENGTH
    seen_tracks = 0
    size = len(data)
    while offset < size:
        remaining = size - offset
        if remaining < 8:
            # Trailing padding, not a chunk. Bounded so a file cannot smuggle
            # an unbounded payload past the header check.
            if remaining > MAX_TRAILING_BYTES:
                raise fail(422, ErrorCode.BAD_MIDI)
            break
        chunk_type = data[offset : offset + 4]
        chunk_size = int.from_bytes(data[offset + 4 : offset + 8], "big")
        end = offset + 8 + chunk_size
        if end > size:
            # Truncated chunk: the declared length runs past the file.
            raise fail(422, ErrorCode.BAD_MIDI)
        if chunk_type != TRACK:
            raise fail(422, ErrorCode.BAD_MIDI)
        seen_tracks += 1
        if seen_tracks > track_count:
            raise fail(422, ErrorCode.BAD_MIDI)
        offset = end

    if seen_tracks != track_count:
        raise fail(422, ErrorCode.BAD_MIDI)


__all__ = ["check_structure", "MAX_TRAILING_BYTES", "MAX_TRACKS"]

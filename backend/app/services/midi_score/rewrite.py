"""Rewriting stored MIDI bytes for downloads without touching the source file."""

from __future__ import annotations

import io

import mido

from ..generator.core.score import clean_track_name


def clean_track_names(data: bytes) -> bytes:
    """Return the same MIDI with the internal melody marker removed from names."""
    midi = mido.MidiFile(file=io.BytesIO(data), clip=True)
    for track in midi.tracks:
        for index, message in enumerate(track):
            if message.is_meta and message.type == "track_name":
                track[index] = mido.MetaMessage(
                    "track_name",
                    name=clean_track_name(str(message.name)),
                    time=message.time,
                )
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()

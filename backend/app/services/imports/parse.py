"""Reading and validating an uploaded MIDI file.

The upload is untrusted input, so it is handled in layers: the byte structure
is verified by `midi_guard`, then `mido` parses a structure that cannot contain
out-of-bounds reads, then the musical content is checked (notes, length, one
tempo). Only after all of that is the draft stored.

A "voice" is a `(track, channel)` pair: type 0 files put every instrument into
one track on different channels, type 1 files usually have one channel per
track. `id` is `"{track}:{channel}"` and is exactly what the import page reports.
"""

from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

import mido

from ...core.error_codes import ErrorCode
from ...core.errors import fail
from .. import midi_guard

if TYPE_CHECKING:  # pragma: no cover - typing only
    from fastapi import UploadFile

CHUNK_SIZE = 64 * 1024
MAX_NOTE_EVENTS = 200_000
MAX_SECONDS = 2 * 60 * 60
DEFAULT_BPM = 120.0
TEXT_LIMIT = 80


# ---------------------------------------------------------------------------
# Text and names
# ---------------------------------------------------------------------------


def clean_text(value: str | None, limit: int = TEXT_LIMIT) -> str:
    """Display-safe single line: no control characters, bounded length."""
    if not value:
        return ""
    printable = "".join(
        character for character in value if unicodedata.category(character)[0] != "C"
    )
    return " ".join(printable.split())[:limit].strip()


def clean_original_name(filename: str | None) -> str:
    """Sanitized upload name for display; never used as a path."""
    return clean_text(filename, TEXT_LIMIT) or "import.mid"


def stem_from_name(name: str) -> str:
    """Track title: the upload name without its extension."""
    base, _dot, _extension = name.rpartition(".")
    return clean_text(base or name, TEXT_LIMIT) or "import"


# ---------------------------------------------------------------------------
# Reading the upload
# ---------------------------------------------------------------------------


async def read_limited(upload: "UploadFile", limit: int) -> bytes:
    """Read the stream in chunks and abort as soon as the limit is exceeded.

    `Content-Length` is not trusted: a client may lie about it, so the limit is
    enforced on the bytes that actually arrive.
    """
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise fail(413, ErrorCode.FILE_TOO_LARGE)
        chunks.append(chunk)
    if total == 0:
        raise fail(422, ErrorCode.BAD_MIDI)
    return b"".join(chunks)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VoiceInfo:
    track: int
    channel: int
    name: str
    notes: int
    is_drums: bool

    @property
    def id(self) -> str:
        return f"{self.track}:{self.channel}"


@dataclass(frozen=True)
class ParsedMidi:
    midi: mido.MidiFile
    voices: tuple[VoiceInfo, ...]
    bpm: float
    time_signature: str
    notes_count: int
    secs: float

    def voice(self, voice_id: str) -> VoiceInfo | None:
        for voice in self.voices:
            if voice.id == voice_id:
                return voice
        return None


def _track_channel_counts(track: mido.MidiTrack) -> dict[int, int]:
    counts: dict[int, int] = {}
    for message in track:
        if getattr(message, "channel", None) is None:
            continue
        if message.type == "note_on" and message.velocity > 0:
            counts[message.channel] = counts.get(message.channel, 0) + 1
    return counts


def parse_bytes(data: bytes) -> ParsedMidi:
    """Validate the structure, then the musical content of an upload."""
    midi_guard.check_structure(data)
    try:
        midi = mido.MidiFile(file=io.BytesIO(data), clip=True)
    except Exception as exc:  # mido raises ValueError/OSError/EOFError
        raise fail(422, ErrorCode.BAD_MIDI) from exc

    tempos: set[int] = set()
    time_signature: str | None = None
    voices: list[VoiceInfo] = []

    for index, track in enumerate(midi.tracks):
        counts = _track_channel_counts(track)
        name = clean_text(track.name) or f"Track {index + 1}"
        for message in track:
            if message.type == "set_tempo":
                tempos.add(int(message.tempo))
            elif message.type == "time_signature" and time_signature is None:
                time_signature = f"{message.numerator}/{message.denominator}"

        if not counts:
            continue
        # A track split into several channels is reported with its channel so
        # the two voices are distinguishable in the assembled file.
        for channel in sorted(counts):
            label = name
            if len(counts) > 1:
                label = f"{name} · ch {channel + 1}"
            voices.append(
                VoiceInfo(
                    track=index,
                    channel=channel,
                    name=clean_text(label) or name,
                    notes=counts[channel],
                    is_drums=channel == 9,
                )
            )

    notes_count = sum(voice.notes for voice in voices)
    if notes_count == 0:
        raise fail(422, ErrorCode.MIDI_NO_NOTES)
    if notes_count > MAX_NOTE_EVENTS:
        raise fail(422, ErrorCode.TOO_MANY_NOTES)
    if len(tempos) > 1:
        raise fail(422, ErrorCode.TEMPO_MAP_VARIABLE)

    try:
        secs = float(midi.length)
    except ValueError as exc:
        raise fail(422, ErrorCode.BAD_MIDI) from exc
    if secs > MAX_SECONDS:
        raise fail(422, ErrorCode.TOO_LONG)

    bpm = DEFAULT_BPM if not tempos else round(60_000_000 / tempos.pop(), 3)

    return ParsedMidi(
        midi=midi,
        voices=tuple(voices),
        bpm=bpm,
        time_signature=time_signature or "4/4",
        notes_count=notes_count,
        secs=secs,
    )

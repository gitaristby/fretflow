"""Voice selection and the assembled file.

The final file contains a conductor track with the preserved meta events (the
tempo, time signature and similar), followed by one MIDI track per selected
voice, in file order. That makes the display voice index stable: it is the
voice's position in the assembled file plus one.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import mido

from ...core.error_codes import ErrorCode
from ...core.errors import fail
from .. import storage
from .parse import ParsedMidi, VoiceInfo


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Selection:
    """Ordered voices and the one shown on the fretboard."""

    voices: tuple[VoiceInfo, ...]
    display: VoiceInfo

    @property
    def include(self) -> list[str]:
        return [voice.id for voice in self.voices]

    @property
    def display_index(self) -> int:
        """Index in the assembled file: conductor track is 0."""
        return 1 + self.voices.index(self.display)


def validate_selection(
    parsed: ParsedMidi, include: list[str], display: str
) -> Selection:
    known = {voice.id: voice for voice in parsed.voices}
    picked: set[str] = set()
    for raw in include:
        # Silently dropping unknown ids would import something the user did not
        # see in the list; reject the whole snapshot instead.
        if raw not in known:
            raise fail(422, ErrorCode.IMPORT_INVALID_SELECTION)
        picked.add(raw)

    if not picked:
        raise fail(422, ErrorCode.IMPORT_INVALID_SELECTION)
    ordered = tuple(voice for voice in parsed.voices if voice.id in picked)

    display_voice = known.get(display)
    if display_voice is None or display not in picked:
        raise fail(422, ErrorCode.IMPORT_INVALID_SELECTION)
    if display_voice.is_drums:
        # Drums have no place on the fretboard.
        raise fail(422, ErrorCode.IMPORT_INVALID_SELECTION)
    if not any(not voice.is_drums for voice in ordered):
        raise fail(422, ErrorCode.IMPORT_INVALID_SELECTION)

    return Selection(voices=ordered, display=display_voice)


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------


def _absolute_times(track: mido.MidiTrack):  # noqa: ANN202 - generator
    """Messages with absolute ticks instead of per-message deltas."""
    time = 0
    for message in track:
        time += message.time
        yield time, message


def assemble(parsed: ParsedMidi, selection: Selection) -> bytes:
    """Build the final file: meta events plus one track per selected voice."""
    output = mido.MidiFile(type=1, ticks_per_beat=parsed.midi.ticks_per_beat)

    # Conductor: every meta event of the source (except track names and the
    # per-track end marker), in chronological order.
    meta: list[tuple[int, tuple[int, int], mido.Message]] = []
    for track_index, track in enumerate(parsed.midi.tracks):
        for position, (time, message) in enumerate(_absolute_times(track)):
            if not message.is_meta:
                continue
            if message.type in ("end_of_track", "track_name"):
                continue
            meta.append((time, (track_index, position), message))
    meta.sort(key=lambda item: (item[0], item[1]))

    conductor = mido.MidiTrack()
    previous = 0
    for time, _key, message in meta:
        conductor.append(message.copy(time=time - previous))
        previous = time
    output.tracks.append(conductor)

    for voice in selection.voices:
        out_track = mido.MidiTrack(
            [mido.MetaMessage("track_name", name=voice.name, time=0)]
        )
        # Only channel messages of this voice: meta events live in the
        # conductor, sysex belongs to no channel.
        messages = [
            (time, message)
            for time, message in _absolute_times(parsed.midi.tracks[voice.track])
            if not message.is_meta
            and getattr(message, "channel", None) == voice.channel
        ]
        # One parsed track per voice: the trainer counts `?track=` in the list
        # `@tonejs/midi` builds, and that parser splits a track whenever the
        # program changes after a CC event. Hoisting the first program change
        # to the top and dropping the rest keeps the invariant that
        # `test_assembled_file_keeps_one_parsed_track_per_voice` checks; the
        # rule itself is contract B in docs/contracts.md.
        first_program = next(
            (
                message
                for _time, message in messages
                if message.type == "program_change"
            ),
            None,
        )
        if first_program is not None:
            out_track.append(first_program.copy(time=0))
        previous = 0
        for time, message in messages:
            if message.type == "program_change":
                continue
            out_track.append(message.copy(time=time - previous))
            previous = time
        output.tracks.append(out_track)

    buffer = io.BytesIO()
    output.save(file=buffer)
    return buffer.getvalue()


def store_assembled(data: bytes, track_id: str) -> None:
    """Store the assembled file under the id of the track it belongs to.

    The name is the row id, so two rows with the same bytes keep separate
    files; a checksum of the assembled bytes is not part of the name.
    """
    storage.write_bytes(storage.midi_path(track_id), data)

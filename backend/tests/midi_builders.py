"""MIDI builders and request helpers shared by the import tests.

Kept out of `conftest.py`: these are plain helpers, not fixtures, and they are
only used by `test_imports_*.py`.
"""

from __future__ import annotations

import io

import mido

from .conftest import CSRF_HEADERS

TICKS = 480


def meta_track(*, tempo: int = 500_000, signature: tuple[int, int] = (4, 4)):
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    track.append(
        mido.MetaMessage(
            "time_signature", numerator=signature[0], denominator=signature[1], time=0
        )
    )
    return track


def voice_track(
    channel: int,
    notes: list[int],
    *,
    name: str = "Guitar",
    program: int = 25,
    step: int = TICKS,
):
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("track_name", name=name, time=0))
    track.append(
        mido.Message("program_change", channel=channel, program=program, time=0)
    )
    for note in notes:
        track.append(
            mido.Message("note_on", channel=channel, note=note, velocity=80, time=0)
        )
        track.append(
            mido.Message("note_off", channel=channel, note=note, velocity=0, time=step)
        )
    return track


def realistic_voice(
    channel: int,
    notes: list[int],
    *,
    name: str = "Guitar",
    program: int = 25,
):
    """Voice track shaped like a real GM file: CC and sysex before the program."""
    track = voice_track(channel, [], name=name)
    track.append(
        mido.Message("control_change", channel=channel, control=7, value=100, time=0)
    )
    track.append(mido.Message("sysex", data=(0x7E, 0x7F, 0x09, 0x01), time=0))
    track.append(
        mido.Message("program_change", channel=channel, program=program, time=0)
    )
    for note in notes:
        track.append(
            mido.Message("note_on", channel=channel, note=note, velocity=80, time=0)
        )
        track.append(
            mido.Message("note_off", channel=channel, note=note, velocity=0, time=TICKS)
        )
    return track


def trainer_tracks(midi: mido.MidiFile) -> list[list[mido.Message]]:
    """The trainer's track list, as `@tonejs/midi` builds it from the file.

    That parser splits every file track into one track per (program, channel)
    pair and drops the leading track when it has no notes (the conductor). The
    trainer counts `?track=` in that list, so the assembled file has to keep one
    parsed track per voice and `display_index - 1` must land on the chosen one.
    """
    tracks: list[list[mido.Message]] = []
    for file_track in midi.tracks:
        default = len(tracks)
        keys: dict[tuple[int, int], int] = {}
        programs: dict[int, int] = {}
        for message in file_track:
            channel = getattr(message, "channel", None)
            if channel is None:
                index = default
            else:
                if message.type == "program_change":
                    programs[channel] = message.program
                key = (programs.get(channel, 0), channel)
                if key not in keys:
                    keys[key] = default + len(keys)
                index = keys[key]
            if index == len(tracks):
                tracks.append([])
            tracks[index].append(message)
    if midi.type == 1 and tracks and not any(m.type == "note_on" for m in tracks[0]):
        tracks.pop(0)
    return tracks


def midi_bytes(*tracks, type_: int = 1, ticks_per_beat: int = TICKS) -> bytes:
    midi = mido.MidiFile(type=type_, ticks_per_beat=ticks_per_beat)
    for track in tracks:
        midi.tracks.append(track)
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


def two_voice_file() -> bytes:
    return midi_bytes(
        meta_track(),
        voice_track(0, [64, 66], name="Lead"),
        voice_track(1, [48], name="Bass", program=33),
    )


def upload(client, data: bytes, name: str = "My Song.mid"):
    return client.post(
        "/api/imports",
        files={"file": (name, data, "audio/midi")},
        headers=CSRF_HEADERS,
    )


def confirm(client, draft_id: str, include: list[str], display: str):
    return client.post(
        f"/api/imports/{draft_id}/confirm",
        json={"include": include, "display": display},
        headers=CSRF_HEADERS,
    )

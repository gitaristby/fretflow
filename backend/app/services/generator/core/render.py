"""Рендер партитуры в MIDI: единственное место, где живёт `mido`.

Артикуляция тоже здесь: партитура хранит музыкальную длительность, а
звучащую длину выводит рендер (`gate_ticks`). Поэтому стаккато гитары
описано один раз — и для файлов, и для партитуры.
"""

from __future__ import annotations

import io

from mido import Message, MetaMessage, MidiFile, MidiTrack

from .guitar import guitar_gate
from .harmony import chord_symbol
from .score import Articulation, Score, Track
from .theory import BAR_TICKS, PPQ, S48, key_signature


def gate_ticks(articulation, dur: int) -> int:
    """Звучащая длина ноты в тиках из записанной длительности в тиках."""
    if articulation is Articulation.GUITAR:
        return guitar_gate(dur // S48)
    return dur


def _events(track: Track):
    """[(tick, on/off, pitch, velocity)]: снятия раньше атак в том же тике."""
    ev = []
    for note in track.notes:
        ev.append((note.start, 1, note.pitch, note.vel))  # атака
        ev.append(
            (note.start + gate_ticks(track.articulation, note.dur), 0, note.pitch, 0)
        )  # снятие
    # В одном тике note_off идёт раньше note_on: повтор одной высоты не
    # превращается в «мёртвую» ноту.
    ev.sort(key=lambda e: (e[0], e[1], e[2]))
    return ev


def _chord_markers(score: Score):
    """[(tick, symbol)] for every chord change in ``score.prog``."""
    step = BAR_TICKS // 2
    out, previous = [], None
    for index, chord in enumerate(score.prog):
        if chord == previous:
            continue
        previous = chord
        symbol = chord_symbol(chord, key=score.song.key, mode=score.song.mode)
        out.append((index * step, symbol))
    return out


def _write_events(track: MidiTrack, channel: int, events, markers=()) -> int:
    """Write notes and marker events in chronological order."""
    stream = [(tick, 1, kind, pitch, vel) for tick, kind, pitch, vel in events]
    stream.extend((tick, 0, None, text, None) for tick, text in markers)
    stream.sort(key=lambda e: (e[0], e[1]))
    t = 0
    for tick, order, kind, pitch, vel in stream:
        if order == 0:
            track.append(MetaMessage("marker", text=pitch, time=max(0, tick - t)))
        else:
            track.append(
                Message(
                    "note_on" if kind else "note_off",
                    note=pitch,
                    velocity=vel,
                    channel=channel,
                    time=max(0, tick - t),
                )
            )
        t = tick
    return t


def to_midi_bytes(score: Score) -> bytes:
    """Партитура -> байты type-1 MIDI: гитара и пианино."""
    mid = MidiFile(ticks_per_beat=PPQ, type=1)
    mid.tracks = []
    for index, part in enumerate(score.tracks):
        track = MidiTrack()
        track.append(MetaMessage("track_name", name=part.name, time=0))
        if index == 0:  # первый трек несёт метаданные
            track.append(
                MetaMessage(
                    "set_tempo", tempo=round(60_000_000 / score.song.bpm), time=0
                )
            )
            track.append(
                MetaMessage("time_signature", numerator=4, denominator=4, time=0)
            )
        if part.channel == 0:  # гитара: тональность в ключе
            track.append(
                MetaMessage(
                    "key_signature",
                    key=key_signature(score.song.key, score.song.mode),
                    time=0,
                )
            )
        if part.program is not None:
            track.append(
                Message(
                    "program_change", program=part.program, channel=part.channel, time=0
                )
            )
        # Громкость канала в GM по умолчанию 100 из 127, поэтому записанная
        # velocity звучала тише, чем написана. CC7 и CC11 ставятся в максимум
        # до первой ноты: событие в том же тике после note_on на неё уже не
        # действует, и первая доля осталась бы на дефолте. CC10 (панорама)
        # тоже идёт до первой ноты; у базовых дорожек это центр 64.
        for control, value in ((7, 127), (11, 127), (10, part.pan)):
            track.append(
                Message(
                    "control_change",
                    control=control,
                    value=value,
                    channel=part.channel,
                    time=0,
                )
            )
        markers = _chord_markers(score) if index == 0 else ()
        _write_events(track, part.channel, _events(part), markers)
        track.append(MetaMessage("end_of_track", time=0))
        mid.tracks.append(track)
    buffer = io.BytesIO()
    mid.save(file=buffer)
    return buffer.getvalue()


def save(score: Score, path) -> None:
    """Записать партитуру в файл одним куском (никаких полуфайлов)."""
    with open(path, "wb") as fh:
        fh.write(to_midi_bytes(score))


__all__ = ["gate_ticks", "save", "to_midi_bytes"]

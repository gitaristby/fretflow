"""Score/compose/render: шов «параметры -> партитура -> байты»."""

from __future__ import annotations

import io
import os

import mido

from app.services.generator import core as mg
from app.services.generator.core.guitar import guitar_gate
from app.services.generator.core.theory import BAR_S16, BAR_TICKS, S16


def _score(**kwargs):
    return mg.compose(mg.Params(**kwargs).validate())


def _events(score, index):
    """[(tick, kind, note, channel)] одного трека из байтов партитуры."""
    mid = mido.MidiFile(file=io.BytesIO(mg.to_midi_bytes(score)))
    out, t = [], 0
    for message in mid.tracks[index]:
        t += message.time
        if message.type == "note_on" and message.velocity:
            out.append((t, 1, message.note, message.channel))
        elif message.type == "note_off" or (
            message.type == "note_on" and not message.velocity
        ):
            out.append((t, 0, message.note, message.channel))
    return out


def _markers(score):
    """[(tick, text)] marker events of the first track from score bytes."""
    mid = mido.MidiFile(file=io.BytesIO(mg.to_midi_bytes(score)))
    out, t = [], 0
    for message in mid.tracks[0]:
        t += message.time
        if message.type == "marker":
            out.append((t, message.text))
    return out


def _pairs(events):
    """[(start, end, note)]: каждая пара note_on/note_off."""
    opened, out = {}, []
    for tick, kind, note, _channel in events:
        if kind:
            opened[note] = tick
        else:
            out.append((opened.pop(note), tick, note))
    return out


def test_compose_returns_base_and_accompaniment_tracks():
    """База (гитара и пианино) плюс 2–4 дополнительных дорожки."""
    score = _score(seed=1)
    assert [track.name for track in score.tracks[:2]] == [
        "Guitar [FF-MELODY]",
        "Piano",
    ]
    assert [track.channel for track in score.tracks[:2]] == [0, 1]
    assert [track.program for track in score.tracks[:2]] == [25, 0]
    assert score.tracks[0].notes, "гитара пустая"
    assert score.tracks[1].notes, "пианино пустое"
    assert 2 <= len(score.tracks) - 2 <= 4
    keys = [track.instrument for track in score.tracks[2:]]
    assert score.accompaniments == tuple(keys)
    for offset, track in enumerate(score.tracks[2:]):
        assert track.channel == 2 + offset
        assert track.name == mg.BY_KEY[track.instrument].name
        assert track.program == mg.BY_KEY[track.instrument].program
        assert track.notes, f"дополнительная дорожка {track.name} пустая"


def test_compose_manual_instruments_and_empty_selection():
    """A manual list is canonical, unique and skips the drum channel 9."""
    picked = ["trumpet", "flute", "violin", "piano", "steel_guitar"]
    score = _score(seed=1, extra_instruments=picked)
    assert score.accompaniments == (
        "piano",
        "steel_guitar",
        "violin",
        "flute",
        "trumpet",
    )
    channels = [track.channel for track in score.tracks[2:]]
    assert channels == [1, 0, 2, 3, 4]
    assert 9 not in channels
    # Base tracks and their notes are unchanged by the selection.
    base = _score(seed=1)
    assert score.tracks[0].notes == base.tracks[0].notes
    assert score.tracks[1].notes == base.tracks[1].notes

    all_score = _score(seed=1, extra_instruments=[inst.key for inst in mg.POOL])
    all_channels = [track.channel for track in all_score.tracks[2:]]
    assert len(all_score.tracks) == 16
    assert 9 not in all_channels
    assert len(set(all_channels)) == len(all_channels)

    only_base = _score(seed=1, extra_instruments=[])
    assert len(only_base.tracks) == 2
    assert only_base.accompaniments == ()


def test_compose_does_not_touch_the_disk(tmp_path, monkeypatch):
    """Чистое ядро: ни файловой системы, ни mido до рендера."""
    monkeypatch.chdir(tmp_path)
    _score(seed=7, bars=16, n16=12)
    assert os.listdir(tmp_path) == []


def test_compose_resolves_auto_and_frames_the_form():
    score = _score(seed=7, bars=32, form="auto")
    assert score.form == "aaba"
    assert score.song.total_bars == mg.INTRO_BARS + 32 + mg.OUTRO_BARS
    assert len(score.prog) == 2 * score.song.total_bars
    starts = [note.start for note in score.tracks[0].notes]
    assert starts == sorted(starts), "гитара не отсортирована по позиции"
    assert all(0 <= start < score.total_ticks for start in starts)


def test_render_is_deterministic_and_matches_generate(tmp_path):
    """Одна партитура — одни байты; generate() просто пишет их в файл."""
    score = _score(seed=11, bars=16)
    first = mg.to_midi_bytes(score)
    assert first == mg.to_midi_bytes(score)
    info = mg.generate(outdir=str(tmp_path), seed=11, bars=16)
    with open(info["path"], "rb") as fh:
        assert fh.read() == first


def test_guitar_articulation_is_decided_in_render():
    """Партитура хранит записанную длину, рендер — стаккато 16-х и выдержку."""
    score = _score(seed=5, bars=8)
    assert any(note.dur == S16 for note in score.tracks[0].notes), "нет 16-х"
    assert guitar_gate(3) == S16 // 2 < S16

    pairs = _pairs(_events(score, 0))
    lengths = {end - start for start, end, _note in pairs}
    assert guitar_gate(3) in lengths, "16-е не сняты стаккато 1/32"
    assert max(end for _start, end, _note in pairs) == score.total_ticks, (
        "финальная тоника сокращена"
    )


def test_gate_ticks_covers_every_articulation():
    assert mg.gate_ticks(mg.Articulation.LEGATO, 4 * S16) == 4 * S16
    assert mg.gate_ticks(mg.Articulation.GUITAR, S16) == guitar_gate(3)


def test_song_total_bars_is_the_frame():
    song = mg.Song(root=48, key="C", music_bars=8)
    assert song.total_bars == 8 + mg.INTRO_BARS + mg.OUTRO_BARS
    assert BAR_TICKS == BAR_S16 * S16


def test_chord_symbol_covers_every_kind_and_key_spelling():
    suffixes = {
        "maj": "",
        "min": "m",
        "dim": "dim",
        "aug": "aug",
        "7": "7",
        "maj7": "maj7",
        "m7": "m7",
        "sus4": "sus4",
        "5": "5",
    }
    assert set(suffixes) == set(mg.INTERVALS)
    for kind, suffix in suffixes.items():
        assert mg.chord_symbol(mg.Chord(0, kind), key="C") == "C" + suffix
    assert mg.chord_symbol(mg.Chord(10, "maj"), key="F") == "Bb"
    assert mg.chord_symbol(mg.Chord(1, "maj"), key="C") == "C#"
    assert mg.chord_symbol(mg.Chord(1, "maj"), key="Db") == "Db"
    assert mg.chord_symbol(mg.Chord(8, "dim"), key="A", mode="minor") == "G#dim"
    assert mg.chord_symbol(mg.Chord(3, "maj7"), key="D", mode="minor") == "Ebmaj7"
    assert mg.chord_symbol(mg.Chord(6, "m7"), key="D", mode="dorian") == "F#m7"


def test_render_writes_chord_markers_only_on_changes():
    cases = [
        dict(seed=1),
        dict(seed=7, bars=16, key="F"),
        dict(seed=7, bars=32, mode="minor", key="A", form="aaba"),
        dict(seed=33, bars=32, mode="mixolydian", key="G", form="aaba"),
        dict(seed=41, borrowed="auto"),
    ]
    for kwargs in cases:
        score = _score(**kwargs)
        expected, previous = [], None
        for index, chord in enumerate(score.prog):
            if chord == previous:
                continue
            previous = chord
            symbol = mg.chord_symbol(chord, key=score.song.key, mode=score.song.mode)
            expected.append((index * (BAR_TICKS // 2), symbol))
        assert _markers(score) == expected
        mid = mido.MidiFile(file=io.BytesIO(mg.to_midi_bytes(score)))
        assert not [
            message
            for track in mid.tracks[1:]
            for message in track
            if message.type == "marker"
        ], "chord markers leaked into a non-first track"


def test_render_places_marker_before_note_at_same_tick():
    score = _score(seed=1)
    mid = mido.MidiFile(file=io.BytesIO(mg.to_midi_bytes(score)))
    kinds = [message.type for message in mid.tracks[0]]
    assert kinds.index("marker") < kinds.index("note_on")

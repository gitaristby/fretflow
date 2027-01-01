"""Чистые данные пьесы: Song, партитура и её треки.

Здесь нет ни `mido`, ни файловой системы: :func:`core.compose.compose`
кладёт сюда ноты, а рендерер (`core.render`) пишет из них MIDI.

Позиции и длительности — в тиках: так партитура одинаково точно описывает
все ноты. Articulation решается при рендере (16-е гитары снимаются стаккато),
чтобы партитура оставалась музыкальной.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .harmony import Chord
from .patterns import INTRO_BARS, OUTRO_BARS
from .theory import BAR_S16, S16

MELODY_MARKER = "[FF-MELODY]"


def clean_track_name(name: str) -> str:
    """Track name without the internal melody marker, as the SPA shows it."""
    return " ".join(name.replace(MELODY_MARKER, " ").split())


@dataclass(frozen=True)
class Song:
    """Всё, что нужно для записи одного MIDI-файла."""

    root: int
    key: str
    mode: str = "major"
    bpm: int = 96
    music_bars: int = 8
    intro: bool = True
    outro: bool = True

    @property
    def intro_bars(self) -> int:
        return INTRO_BARS if self.intro else 0

    @property
    def total_bars(self) -> int:
        return self.intro_bars + self.music_bars + (OUTRO_BARS if self.outro else 0)


class Articulation(str, Enum):
    """Как звучащая длина ноты выводится из записанной.

    ``legato`` — длительность как записана (пианино), ``guitar`` — 16-е
    снимаются стаккато 1/32 (`guitar.guitar_gate`).
    """

    LEGATO = "legato"
    GUITAR = "guitar"


@dataclass(frozen=True)
class Note:
    """Нота партитуры: высота, позиция и длительность в тиках, velocity.

    ``start``/``dur`` — абсолютные тики от начала пьесы (``PPQ`` в theory).
    ``dur`` — записанная длительность; звучащую выводит ``render``.
    """

    pitch: int
    start: int
    dur: int
    vel: int
    channel: int


@dataclass(frozen=True)
class Track:
    """Один MIDI-трек: имя, канал, программа и ноты."""

    name: str
    channel: int
    program: int | None
    articulation: Articulation
    notes: tuple[Note, ...] = ()
    pan: int = 64
    instrument: str | None = None


@dataclass(frozen=True)
class Score:
    """Партитура целиком: песня, треки и гармония по полутактам."""

    song: Song
    tracks: tuple[Track, ...]
    prog: tuple[Chord, ...] = ()
    form: str = "auto"
    intro: str = ""
    outro: str = ""
    borrowed_chords: int = 0

    @property
    def total16(self) -> int:
        return self.song.total_bars * BAR_S16

    @property
    def accompaniments(self) -> tuple[str, ...]:
        """Ключи выбранных дополнительных инструментов по порядку дорожек."""
        return tuple(
            track.instrument
            for track in self.tracks[2:]
            if track.instrument is not None
        )

    @property
    def total_ticks(self) -> int:
        return self.total16 * S16

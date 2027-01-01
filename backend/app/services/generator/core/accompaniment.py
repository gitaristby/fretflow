"""Additional accompaniment tracks: instrument pool, roles and musical parts.

Instrument selection uses :func:`rng_for` with the ``"accompaniment"`` tag.
Each track then gets its own stream ``rng_for(seed, "accompaniment", index)``
for loudness, panorama, role and note generation; the base melody, guitar and
piano streams never depend on these draws.

The parts follow the harmony of ``Score.prog`` by half-bar: strong beats are
chord tones, weak off-beats may take passing scale notes, each active bar
attacks both halves when two chords meet there, and every instrument has
instrument-specific roles (single-line winds/bass/violin/cello, sustained
polyphonic strings and guitar/keyboard arpeggios, stabs or pads).  Main-form
bars may rest for variety, but every track still sounds in most of them.
"""

from __future__ import annotations

from .forms import section_plan
from .guitar import GUITAR_VEL_HI, guitar_velocity
from .instruments import POOL, Instrument
from .rng import rng_for
from .score import Articulation, Note, Song, Track
from .theory import BAR_S48, S48, scale_of
from .tuning import (
    ACCOMPANIMENT_MAX,
    ACCOMPANIMENT_MIN,
    INSTRUMENT_VOLUME,
    MAX_REPEATS,
    PAN_MAX,
    PAN_MIN,
    VEL_FADE_END,
    VEL_FLOOR,
    VEL_RAMP_START,
    get_tuning,
)

FIRST_CHANNEL = 2
PAN_CENTER = 64
HALF_BAR = BAR_S48 // 2
BEAT = BAR_S48 // 4  # quarter note on the 1/48 grid

# Working windows (MIDI) by family, kept for callers that group instruments.
FAMILY_RANGES = {
    "bass": (36, 55),
    "strings": (48, 81),
    "winds": (53, 91),
    "guitar": (50, 76),
    "keys": (55, 81),
}
FAMILY_HOME = {
    "bass": 43,
    "strings": 60,
    "winds": 67,
    "guitar": 60,
    "keys": 60,
}

# Narrow per-instrument windows separate the new tracks from each other and
# from the base melody (guitar D3..E5, piano C3..F#4).
INSTRUMENT_RANGES = {
    "finger_bass": (33, 57),
    "cello": (40, 64),
    "violin": (59, 88),
    "flute": (69, 93),
    "clarinet": (55, 81),
    "tenor_sax": (48, 74),
    "trumpet": (57, 83),
    "pizzicato": (48, 74),
    "strings": (46, 78),
    "nylon_guitar": (46, 76),
    "clean_guitar": (48, 78),
    "steel_guitar": (48, 76),
    "piano": (52, 84),
    "electric_piano": (52, 82),
}

# Fixed loudness multiplier per instrument (defaults live in `tuning`).
if set(INSTRUMENT_VOLUME) != {inst.key for inst in POOL}:
    raise RuntimeError("INSTRUMENT_VOLUME keys must match POOL")
if any(not 0 < value <= 1 for value in INSTRUMENT_VOLUME.values()):
    raise RuntimeError("INSTRUMENT_VOLUME values must be in (0, 1]")

# Roles per instrument.  Every pool has at least two entries so two copies of
# the same instrument always get different roles.  Base-program copies
# (programme 25 steel guitar, 0 acoustic piano) get their own non-base roles.
ROLE_POOLS = {
    "finger_bass": ("roots", "walk"),
    "flute": ("lead", "answer"),
    "clarinet": ("lead", "answer"),
    "tenor_sax": ("lead", "answer"),
    "trumpet": ("lead", "answer"),
    "violin": ("lead", "answer"),
    "cello": ("counter", "bassline"),
    "pizzicato": ("pluck", "accent"),
    "strings": ("pad", "swell"),
    "nylon_guitar": ("arpeggio", "stabs", "pad"),
    "clean_guitar": ("arpeggio", "stabs", "pad"),
    "steel_guitar": ("stabs", "pad"),
    "piano": ("stabs", "pad"),
    "electric_piano": ("arpeggio", "stabs", "pad"),
}

# Instruments that must stay strictly monophonic.
MONOPHONIC_KEYS = {
    "finger_bass",
    "flute",
    "clarinet",
    "tenor_sax",
    "trumpet",
    "violin",
    "cello",
    "pizzicato",
}

# Role -> generation style.
ROLE_STYLES = {
    "finger_bass": {"roots": "bass_roots", "walk": "bass_walk"},
    "flute": {"lead": "winds_lead", "answer": "winds_answer"},
    "clarinet": {"lead": "winds_lead", "answer": "winds_answer"},
    "tenor_sax": {"lead": "winds_lead", "answer": "winds_answer"},
    "trumpet": {"lead": "winds_lead", "answer": "winds_answer"},
    "violin": {"lead": "violin_lead", "answer": "violin_answer"},
    "cello": {"counter": "cello_counter", "bassline": "cello_bassline"},
    "pizzicato": {"pluck": "pizz_pluck", "accent": "pizz_accent"},
    "strings": {"pad": "strings_pad", "swell": "strings_swell"},
    "nylon_guitar": {
        "arpeggio": "arpeggio",
        "stabs": "stabs",
        "pad": "pad",
    },
    "clean_guitar": {
        "arpeggio": "arpeggio",
        "stabs": "stabs",
        "pad": "pad",
    },
    "steel_guitar": {"stabs": "stabs", "pad": "pad"},
    "piano": {"stabs": "stabs", "pad": "pad"},
    "electric_piano": {
        "arpeggio": "arpeggio",
        "stabs": "stabs",
        "pad": "pad",
    },
}

# Rhythm templates in 1/48 of a bar.  Each template attacks the first half
# (offset 0) and the second half (offset 24) and stays inside its half-bar, so
# a chord change on beat 3 is always articulated.
RHYTHM_POOLS = {
    "bass_roots": (
        ((0, 12), (12, 12), (24, 12), (36, 12)),
        ((0, 24), (24, 24)),
        ((0, 12), (24, 12), (36, 12)),
        ((0, 6), (6, 6), (12, 12), (24, 6), (30, 6), (36, 12)),
    ),
    "bass_walk": (
        ((0, 6), (6, 6), (12, 6), (18, 6), (24, 6), (30, 6), (36, 6), (42, 6)),
        ((0, 6), (6, 12), (18, 6), (24, 6), (30, 12), (42, 6)),
        ((0, 12), (12, 6), (18, 6), (24, 12), (36, 12)),
        ((0, 6), (6, 6), (12, 6), (18, 6), (24, 12), (36, 6), (42, 6)),
    ),
    "winds_lead": (
        ((0, 12), (12, 12), (24, 12), (36, 12)),
        ((0, 18), (18, 6), (24, 18), (42, 6)),
        ((0, 6), (6, 6), (12, 6), (18, 6), (24, 18), (42, 6)),
        ((0, 12), (12, 6), (18, 6), (24, 12), (36, 12)),
    ),
    "winds_answer": (
        ((0, 18), (24, 18)),
        ((0, 12), (24, 12), (36, 12)),
        ((0, 6), (6, 12), (24, 6), (30, 12)),
        ((0, 24), (24, 12), (36, 12)),
    ),
    "violin_lead": (
        ((0, 12), (12, 12), (24, 12), (36, 12)),
        ((0, 18), (18, 6), (24, 12), (36, 12)),
        ((0, 6), (6, 6), (12, 12), (24, 18), (42, 6)),
        ((0, 12), (12, 6), (18, 6), (24, 12), (36, 12)),
    ),
    "violin_answer": (
        ((0, 18), (24, 12), (36, 12)),
        ((0, 12), (12, 12), (24, 12), (36, 12)),
        ((0, 6), (6, 12), (18, 6), (24, 12), (36, 12)),
        ((0, 12), (12, 12), (24, 18)),
    ),
    "cello_counter": (
        ((0, 18), (18, 6), (24, 12), (36, 12)),
        ((0, 24), (24, 24)),
        ((0, 12), (12, 12), (24, 18), (42, 6)),
        ((0, 12), (24, 12), (36, 12)),
    ),
    "cello_bassline": (
        ((0, 12), (12, 6), (18, 6), (24, 12), (36, 12)),
        ((0, 24), (24, 12), (36, 12)),
        ((0, 6), (6, 6), (12, 6), (18, 6), (24, 12), (36, 12)),
        ((0, 12), (12, 12), (24, 24)),
    ),
    "pizz_pluck": (
        ((0, 6), (12, 6), (24, 6), (36, 6)),
        ((0, 3), (6, 3), (12, 6), (24, 6), (30, 3), (36, 6)),
        ((0, 6), (12, 6), (18, 6), (24, 6), (30, 6), (36, 6)),
        ((0, 6), (12, 6), (18, 6), (24, 6), (36, 6), (42, 6)),
    ),
    "pizz_accent": (
        ((0, 6), (24, 6)),
        ((0, 6), (18, 6), (24, 6), (42, 6)),
        ((0, 12), (24, 6), (36, 6)),
        ((0, 6), (12, 6), (24, 6), (36, 6)),
    ),
    "strings_pad": (
        ((0, 24), (24, 24)),
        ((0, 18), (18, 6), (24, 24)),
        ((0, 24), (24, 18), (42, 6)),
        ((0, 12), (12, 12), (24, 24)),
    ),
    "strings_swell": (
        ((0, 18), (24, 18)),
        ((0, 12), (12, 12), (24, 12), (36, 12)),
        ((0, 24), (24, 12), (36, 12)),
        ((0, 18), (24, 12), (36, 12)),
    ),
    "arpeggio": (
        ((0, 6), (6, 6), (12, 6), (18, 6), (24, 6), (30, 6), (36, 6), (42, 6)),
        ((0, 6), (6, 6), (12, 6), (18, 6), (24, 12), (36, 12)),
        ((0, 12), (12, 6), (18, 6), (24, 12), (36, 6), (42, 6)),
        (
            (0, 3),
            (3, 3),
            (6, 3),
            (9, 3),
            (12, 3),
            (15, 3),
            (18, 3),
            (21, 3),
            (24, 6),
            (30, 6),
            (36, 6),
            (42, 6),
        ),
    ),
    "stabs": (
        ((0, 6), (24, 6)),
        ((0, 6), (18, 6), (24, 6), (42, 6)),
        ((0, 12), (24, 6), (36, 6)),
        ((0, 6), (12, 6), (24, 6), (30, 6)),
    ),
    "pad": (
        ((0, 24), (24, 24)),
        ((0, 18), (18, 6), (24, 24)),
        ((0, 24), (24, 18), (42, 6)),
        ((0, 12), (12, 12), (24, 24)),
    ),
}

LINE_STYLES = {
    "winds_lead",
    "winds_answer",
    "violin_lead",
    "violin_answer",
    "cello_counter",
    "cello_bassline",
}
BASS_STYLES = {"bass_roots", "bass_walk"}
PIZZ_STYLES = {"pizz_pluck", "pizz_accent"}
POLY_STYLES = {"strings_pad", "strings_swell", "stabs", "pad"}
ARPEGGIO_STYLES = {"arpeggio"}

ROLE_OFFSET = {
    "roots": -1,
    "walk": 1,
    "lead": 2,
    "answer": -4,
    "counter": 0,
    "bassline": -3,
    "pluck": 0,
    "accent": -2,
    "pad": 1,
    "swell": 3,
    "arpeggio": 0,
    "stabs": -2,
}

SECTION_SHIFT = {
    "theme": 0,
    "repeat": 0,
    "variation": 2,
    "solo": 2,
    "bridge": -4,
    "contrast": -4,
}

ARP_SHAPES = (
    (0, 1, 2, 1),
    (0, 2, 1, 2),
    (0, 1, 2, 3),
    (0, 2, 3, 2),
    (0, 1, 0, 1),
    (0, 3, 2, 1),
)


def select_instruments(seed: int) -> tuple[Instrument, ...]:
    """Pick 2-4 instruments from the pool, at most two copies of one."""
    tuning = get_tuning()
    rng = rng_for(seed, "accompaniment")
    middle = (
        tuning.accompaniment_min
        + (tuning.accompaniment_max - tuning.accompaniment_min) // 2
    )
    count = rng.choice((tuning.accompaniment_min, tuning.accompaniment_max, middle))
    picked: list[Instrument] = []
    counts: dict[str, int] = {}
    while len(picked) < count:
        options = [
            inst for inst in POOL if counts.get(inst.key, 0) < tuning.max_repeats
        ]
        choice = rng.choice(options)
        picked.append(choice)
        counts[choice.key] = counts.get(choice.key, 0) + 1
    return tuple(picked)


# Manual selection assigns melodic channels without the drum channel 9; the
# two pool keys that duplicate the base programs share the base channels.
BASE_INSTRUMENT_CHANNELS = {"steel_guitar": 0, "piano": 1}
MELODIC_CHANNELS = tuple(ch for ch in range(16) if ch not in (0, 1, 9))


def manual_channels(instruments) -> tuple[int, ...]:
    """Channels of an explicit selection, skipping the drum channel 9."""
    extra = iter(MELODIC_CHANNELS)
    out: list[int] = []
    for inst in instruments:
        base = BASE_INSTRUMENT_CHANNELS.get(inst.key)
        out.append(base if base is not None else next(extra))
    return tuple(out)


def assign_roles(seed: int, instruments) -> tuple[str, ...]:
    """Choose a role per track in its own stream; repeated keys differ."""
    tuning = get_tuning()
    roles: list[str] = []
    taken: dict[str, set[str]] = {}
    for index, inst in enumerate(instruments):
        rng = rng_for(seed, "accompaniment", index)
        # Keep the same prefix as the track stream: panorama, role.
        rng.randint(tuning.pan_min, tuning.pan_max)
        pool = ROLE_POOLS[inst.key]
        used = taken.setdefault(inst.key, set())
        options = [role for role in pool if role not in used] or list(pool)
        role = rng.choice(options)
        roles.append(role)
        used.add(role)
    return tuple(roles)


def is_monophonic(inst: Instrument) -> bool:
    """True for parts that must never sound two notes at once."""
    return inst.key in MONOPHONIC_KEYS


def _chord_pitches(chord, lo: int, hi: int) -> list[int]:
    """All chord tones inside the window, ascending."""
    pcs = chord.pcs()
    return [m for m in range(lo, hi + 1) if m % 12 in pcs]


def _scale_pitches(song: Song, lo: int, hi: int) -> list[int]:
    """Scale pitches inside the window on the 1/48 grid."""
    pcs = {(song.root + step) % 12 for step in scale_of(song.mode)}
    return [m for m in range(lo, hi + 1) if m % 12 in pcs]


def _nearest(pitches: list[int], target: int) -> int:
    return min(pitches, key=lambda m: (abs(m - target), m))


def _chord_at(prog, pos48: int):
    """Chord of the half-bar containing ``pos48`` (form and frame included)."""
    bar = pos48 // BAR_S48
    half = 0 if pos48 % BAR_S48 < HALF_BAR else 1
    index = 2 * bar + half
    if 0 <= index < len(prog):
        return prog[index]
    return prog[-1]


def _clamp_to_half(offset48: int, dur48: int) -> int:
    """Trim a note so it never crosses the next half-bar boundary."""
    in_bar = offset48 % BAR_S48
    limit = HALF_BAR - in_bar if in_bar < HALF_BAR else BAR_S48 - in_bar
    return max(1, min(dur48, limit))


def _melody_index(melody) -> dict[int, list[tuple[int, int, int]]]:
    """Melody spans grouped by bar: [(start48, end48, pitch)]."""
    by_bar: dict[int, list[tuple[int, int, int]]] = {}
    for pitch, dur, pos in melody:
        if dur <= 0:
            continue
        first = pos // BAR_S48
        last = (pos + dur - 1) // BAR_S48
        for bar in range(first, last + 1):
            by_bar.setdefault(bar, []).append((pos, pos + dur, pitch))
    return by_bar


def _conflicts(pitch: int, start: int, dur: int, midx) -> bool:
    """Unison or a sounding m2/M7 against an overlapping melody note."""
    end = start + dur
    for mel_start, mel_end, mel_pitch in midx.get(start // BAR_S48, ()):
        if mel_end <= start or mel_start >= end:
            continue
        if pitch == mel_pitch:
            return True
        if (pitch - mel_pitch) % 12 in (1, 11):
            return True
    return False


def _unison_conflict(pitch: int, start: int, dur: int, avoid) -> bool:
    """True when a previous duplicate track already sounds this exact pitch."""
    if not avoid:
        return False
    end = start + dur
    for other_start, other_end, other_pitch in avoid.get(start // BAR_S48, ()):
        if other_pitch == pitch and other_end > start and other_start < end:
            return True
    return False


def _first_clear(candidates, start: int, dur: int, midx, avoid=None):
    """First candidate free of melody and duplicate-track conflicts."""
    for pitch in candidates:
        if not _conflicts(pitch, start, dur, midx) and not _unison_conflict(
            pitch, start, dur, avoid
        ):
            return pitch
    return None


def _clear_with_fallback(primary, fallback, start: int, dur: int, midx, avoid=None):
    """Try the preferred pool, then wider pool, then melody-only last resort."""
    pick = _first_clear(primary, start, dur, midx, avoid)
    if pick is not None:
        return pick
    pick = _first_clear(fallback, start, dur, midx, avoid)
    if pick is not None:
        return pick
    # Melody freedom is mandatory; duplicate avoidance yields to a gap.
    return _first_clear(fallback, start, dur, midx)


def _style_of(inst: Instrument, role: str) -> str:
    return ROLE_STYLES[inst.key][role]


def _center(inst: Instrument, role: str, lo: int, hi: int) -> int:
    return max(lo, min(hi, (lo + hi) // 2 + ROLE_OFFSET.get(role, 0)))


def _plans(song: Song, form: str, style: str, rng) -> dict[int, tuple]:
    """Per main-form bar decisions: pattern, section role, section index, parity."""
    sections = max(1, song.music_bars // 8)
    plan = section_plan(form, sections)
    pool = RHYTHM_POOLS[style]
    out: dict[int, tuple] = {}
    for section_index in range(sections):
        sec_role = plan[section_index % len(plan)][1]
        base = rng.randrange(len(pool))
        if len(pool) > 1:
            alt = (base + 1 + rng.randrange(len(pool) - 1)) % len(pool)
        else:
            alt = base
        rest_candidates = list(range(1, 8))
        rest_count = min(rng.choice((1, 2)), len(rest_candidates))
        rests = set(rng.sample(rest_candidates, rest_count))
        phrase_len = rng.choice((2, 4))
        for local in range(8):
            if local in rests:
                continue
            phrase = local // phrase_len
            step = local % phrase_len
            swapped = phrase % 2 == 1
            use_alt = (step % 2 == 1) ^ swapped
            index = alt if use_alt else base
            if sec_role in ("bridge", "contrast") and local % 4 == 3:
                index = (index + 1) % len(pool)
            bar = section_index * 8 + local
            if bar < song.music_bars:
                out[bar] = (pool[index], sec_role, section_index, local % 2)
    return out


def _line_note(
    song: Song,
    chord,
    prev: int | None,
    target: int,
    direction: int,
    strong: bool,
    style: str,
    lo: int,
    hi: int,
    start: int,
    dur: int,
    midx,
    rng,
    avoid=None,
) -> int | None:
    """Chord-tone line on strong beats, occasional passing note off-beat."""
    chord_tones = _chord_pitches(chord, lo, hi)
    if not chord_tones:
        return None
    desired = (prev + direction * 2) if prev is not None else target
    if strong:
        pool = chord_tones
    else:
        chord_pcs = chord.pcs()
        scale_tones = _scale_pitches(song, lo, hi)
        passing = [m for m in scale_tones if m % 12 not in chord_pcs]
        if passing and rng.random() < 0.45:
            pool = passing + chord_tones
        else:
            pool = chord_tones

    def cost(m: int) -> float:
        value = abs(m - desired) + 0.25 * abs(m - target)
        if prev is not None:
            value += 0.35 * abs(m - prev)
            if m == prev:
                value += 4.0
        if style in PIZZ_STYLES:
            value += 0.1 * abs(m - prev if prev is not None else m)
        return value

    ordered = sorted(pool, key=lambda m: (cost(m), m))
    fallback = sorted(chord_tones, key=lambda m: (cost(m), m))
    return _clear_with_fallback(ordered, fallback, start, dur, midx, avoid)


def _bass_note(
    song: Song,
    chord,
    next_chord,
    prev: int | None,
    target: int,
    strong: bool,
    off_in_half: int,
    lo: int,
    hi: int,
    start: int,
    dur: int,
    midx,
    avoid=None,
) -> int | None:
    """Root/fifth bass line with scale approaches to the next chord."""
    chord_tones = _chord_pitches(chord, lo, hi)
    if not chord_tones:
        return None
    anchor = prev if prev is not None else target
    if strong:
        if off_in_half == 0:
            roots = [m for m in chord_tones if m % 12 == chord.root_pc]
            pool = roots or chord_tones
        else:
            fifth_pc = (chord.root_pc + 7) % 12
            fifths = [m for m in chord_tones if m % 12 == fifth_pc]
            pool = fifths or chord_tones
        ordered = sorted(pool, key=lambda m: (abs(m - anchor), m))
    elif off_in_half in (18, 42) and dur <= 6:
        next_tones = _chord_pitches(next_chord, lo, hi)
        roots = [m for m in next_tones if m % 12 == next_chord.root_pc]
        next_root = _nearest(roots or next_tones or chord_tones, anchor)
        scale_tones = _scale_pitches(song, lo, hi)
        approaches = [m for m in scale_tones if abs(m - next_root) in (1, 2)]
        ordered = sorted(
            approaches or chord_tones,
            key=lambda m: (
                abs(m - anchor) + (4 if prev is not None and m == prev else 0),
                m,
            ),
        )
        ordered = ordered + [m for m in chord_tones if m not in ordered]
    else:
        ordered = sorted(chord_tones, key=lambda m: (abs(m - anchor), m))
    fallback = sorted(chord_tones, key=lambda m: (abs(m - anchor), m))
    return _clear_with_fallback(ordered, fallback, start, dur, midx, avoid)


def _arp_note(
    chord,
    anchor: int,
    index_in_half: int,
    shape: tuple[int, ...],
    direction: int,
    lo: int,
    hi: int,
    start: int,
    dur: int,
    midx,
    avoid=None,
) -> int | None:
    """Arpeggio pitch from a chord-tone shape around the anchor."""
    chord_tones = _chord_pitches(chord, lo, hi)
    if not chord_tones:
        return None
    base_index = min(
        range(len(chord_tones)),
        key=lambda i: (abs(chord_tones[i] - anchor), chord_tones[i]),
    )
    step = shape[index_in_half % len(shape)]
    want = chord_tones[(base_index + direction * step) % len(chord_tones)]
    ordered = sorted(
        chord_tones,
        key=lambda m: (abs(m - want) + 0.2 * abs(m - anchor), m),
    )
    return _clear_with_fallback(ordered, ordered, start, dur, midx, avoid)


def _voicing(
    chord,
    lo: int,
    hi: int,
    target: int,
    voices: int,
    start: int,
    dur: int,
    midx,
    avoid=None,
) -> list[int]:
    """Clear chord tones stacked around ``target`` for pad/stab chords."""
    chord_tones = _chord_pitches(chord, lo, hi)
    if not chord_tones:
        return []
    anchor = min(
        range(len(chord_tones)),
        key=lambda i: (abs(chord_tones[i] - target), chord_tones[i]),
    )
    wanted: list[int] = []
    step = 0
    while len(wanted) < min(voices, len(chord_tones)) and step < len(chord_tones) * 2:
        pitch = chord_tones[(anchor + step) % len(chord_tones)]
        if pitch not in wanted:
            wanted.append(pitch)
        step += 1
    out: list[int] = []
    for pref in wanted:
        ordered = sorted(chord_tones, key=lambda m: (abs(m - pref), m))
        for pitch in ordered:
            if pitch in out:
                continue
            if not _conflicts(pitch, start, dur, midx) and not _unison_conflict(
                pitch, start, dur, avoid
            ):
                out.append(pitch)
                break
    if not out:
        fallback = _first_clear(chord_tones, start, dur, midx, avoid)
        if fallback is not None:
            out.append(fallback)
        elif avoid:
            fallback = _first_clear(chord_tones, start, dur, midx)
            if fallback is not None:
                out.append(fallback)
    return sorted(out)


def _py(inst: Instrument, role: str) -> str:
    return _style_of(inst, role)


def _voice_count(style: str, parity: int, section_index: int) -> int:
    if style == "strings_swell":
        return 3
    if style in ("strings_pad", "pad"):
        return 2 + ((parity + section_index) % 2)
    if style == "stabs":
        return 2 + (parity % 2)
    return 1


def _part_events(
    song: Song,
    prog,
    inst: Instrument,
    role: str,
    style: str,
    form: str,
    melody,
    rng,
    avoid=(),
) -> list[tuple[int, int, int]]:
    """Build (pitch, pos48, dur48) events for one additional track."""
    lo, hi = INSTRUMENT_RANGES[inst.key]
    center = _center(inst, role, lo, hi)
    midx = _melody_index(melody)
    avoid_index: dict[int, list[tuple[int, int, int]]] = {}
    for a_pos, a_dur, a_pitch in avoid:
        avoid_index.setdefault(a_pos // BAR_S48, []).append(
            (a_pos, a_pos + a_dur, a_pitch)
        )
    plans = _plans(song, form, style, rng)
    out: list[tuple[int, int, int]] = []
    prev: int | None = None
    direction = 1
    arp_shape = ARP_SHAPES[rng.randrange(len(ARP_SHAPES))]
    arp_anchor = center
    half_count = 0

    for local_bar in sorted(plans):
        pattern, sec_role, section_index, parity = plans[local_bar]
        shift = SECTION_SHIFT.get(sec_role, 0)
        target = max(lo, min(hi, center + shift))
        bar = song.intro_bars + local_bar
        bar_start = bar * BAR_S48
        if style in ARPEGGIO_STYLES and local_bar % 2 == 1:
            arp_shape = ARP_SHAPES[rng.randrange(len(ARP_SHAPES))]
        direction = -direction if local_bar % 4 == 3 else direction
        if local_bar == 0:
            direction = 1 if section_index % 2 == 0 else -1

        for offset, raw_dur in pattern:
            pos = bar_start + offset
            dur = _clamp_to_half(offset, raw_dur)
            chord = _chord_at(prog, pos)
            off_half = offset % HALF_BAR
            strong = pos % BEAT == 0

            if style in BASS_STYLES:
                next_pos = pos + dur
                next_chord = _chord_at(prog, next_pos)
                pitch = _bass_note(
                    song,
                    chord,
                    next_chord,
                    prev,
                    target,
                    strong,
                    off_half,
                    lo,
                    hi,
                    pos,
                    dur,
                    midx,
                    avoid=avoid_index,
                )
                if pitch is None:
                    continue
                out.append((pitch, pos, dur))
                prev = pitch
                continue

            if style in ARPEGGIO_STYLES:
                if off_half == 0:
                    half_count = 0
                    arp_anchor = prev if prev is not None else target
                half_count += 1
                pitch = _arp_note(
                    chord,
                    arp_anchor,
                    half_count - 1,
                    arp_shape,
                    direction,
                    lo,
                    hi,
                    pos,
                    dur,
                    midx,
                    avoid=avoid_index,
                )
                if pitch is None:
                    continue
                out.append((pitch, pos, dur))
                prev = pitch
                continue

            if style in LINE_STYLES or style in PIZZ_STYLES:
                pitch = _line_note(
                    song,
                    chord,
                    prev,
                    target,
                    direction,
                    strong,
                    style,
                    lo,
                    hi,
                    pos,
                    dur,
                    midx,
                    rng,
                    avoid=avoid_index,
                )
                if pitch is None:
                    continue
                out.append((pitch, pos, dur))
                prev = pitch
                continue

            if style in POLY_STYLES:
                voices = _voice_count(style, parity, section_index)
                pitches = _voicing(
                    chord,
                    lo,
                    hi,
                    target,
                    voices,
                    pos,
                    dur,
                    midx,
                    avoid=avoid_index,
                )
                for pitch in pitches:
                    out.append((pitch, pos, dur))
                if pitches:
                    prev = pitches[-1]
                continue

    return out


def _bar_runs(events: list[tuple[int, int, int]]) -> list[list[int]]:
    """Consecutive bars with notes; a silent bar splits fragments."""
    bars = sorted({pos // BAR_S48 for _pitch, pos, _dur in events})
    runs: list[list[int]] = []
    for bar in bars:
        if runs and bar == runs[-1][-1] + 1:
            runs[-1].append(bar)
        else:
            runs.append([bar])
    return runs


def _dynamics_factors(events: list[tuple[int, int, int]]) -> list[float]:
    """Velocity multipliers: entry ramp for each run and fade on long runs.

    A run starts at 40 % loudness at its first note and ramps to full level
    over a bar (half a bar for single-bar runs). Runs longer than two bars
    fade from full level to 40 % across their last bar; a run with a single
    sustained attack gets no fade because its velocity lives only on attack.
    """
    tuning = get_tuning()
    factors = [1.0] * len(events)
    by_bar: dict[int, list[int]] = {}
    for index, (_pitch, pos, _dur) in enumerate(events):
        by_bar.setdefault(pos // BAR_S48, []).append(index)
    for run in _bar_runs(events):
        indices = [i for bar in run for i in by_bar[bar]]
        first = min(events[i][1] for i in indices)
        ramp_len = BAR_S48 if len(run) >= 2 else HALF_BAR
        for i in indices:
            offset = events[i][1] - first
            ramp = tuning.vel_ramp_start + (1.0 - tuning.vel_ramp_start) * min(
                1.0, offset / ramp_len
            )
            factors[i] *= ramp
        if len(run) < 3:
            continue
        if len({events[i][1] for i in indices}) <= 1:
            continue
        bar_start = run[-1] * BAR_S48
        for i in by_bar[run[-1]]:
            offset = (events[i][1] - bar_start) / BAR_S48
            fade = 1.0 - (1.0 - tuning.vel_fade_end) * min(1.0, offset)
            factors[i] *= fade
    return factors


def build_accompaniment_track(
    song: Song,
    prog,
    inst: Instrument,
    index: int,
    seed: int,
    *,
    melody=(),
    form: str = "aa",
    role: str | None = None,
    avoid=(),
    channel: int | None = None,
) -> Track:
    """Build one accompaniment track: part, loudness and panorama."""
    tuning = get_tuning()
    rng = rng_for(seed, "accompaniment", index)
    scale = tuning.instrument_volume.get(inst.key, INSTRUMENT_VOLUME[inst.key])
    pan = rng.randint(tuning.pan_min, tuning.pan_max)
    assigned = FIRST_CHANNEL + index if channel is None else channel
    if channel is not None and assigned in (0, 1):
        # Shared with a base track: keep the base panorama, same channel anyway.
        pan = PAN_CENTER
    if role is None:
        pool = ROLE_POOLS[inst.key]
        role = rng.choice(pool)
    style = _py(inst, role)
    total48 = song.total_bars * BAR_S48
    events = _part_events(song, prog, inst, role, style, form, melody, rng, avoid=avoid)
    dynamics = _dynamics_factors(events)
    notes = tuple(
        Note(
            pitch,
            pos * S48,
            dur * S48,
            max(
                VEL_FLOOR,
                min(
                    GUITAR_VEL_HI,
                    round(guitar_velocity(pos, total48) * scale * fade),
                ),
            ),
            assigned,
        )
        for (pitch, pos, dur), fade in zip(events, dynamics)
    )
    return Track(
        inst.name,
        assigned,
        inst.program,
        Articulation.LEGATO,
        notes,
        pan=pan,
        instrument=inst.key,
    )


__all__ = [
    "ACCOMPANIMENT_MIN",
    "ACCOMPANIMENT_MAX",
    "MAX_REPEATS",
    "FIRST_CHANNEL",
    "PAN_CENTER",
    "PAN_MIN",
    "PAN_MAX",
    "INSTRUMENT_VOLUME",
    "VEL_FLOOR",
    "VEL_RAMP_START",
    "VEL_FADE_END",
    "FAMILY_RANGES",
    "FAMILY_HOME",
    "INSTRUMENT_RANGES",
    "ROLE_POOLS",
    "MONOPHONIC_KEYS",
    "RHYTHM_POOLS",
    "BASE_INSTRUMENT_CHANNELS",
    "MELODIC_CHANNELS",
    "select_instruments",
    "manual_channels",
    "assign_roles",
    "is_monophonic",
    "build_accompaniment_track",
]

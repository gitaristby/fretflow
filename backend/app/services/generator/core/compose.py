"""Параметры -> Score: детерминированная музыка без записи на диск.

Чистый шов «параметры -> партитура»: ни `mido`, ни файловой системы.
`generator.generate()` остаётся тонким адаптером (проверка, имя файла,
отчёт), а MIDI собирает `core.render` из готовой партитуры.
"""

from __future__ import annotations

from .accompaniment import (
    assign_roles,
    build_accompaniment_track,
    manual_channels,
    select_instruments,
)
from .instruments import BY_KEY, canonical_keys
from .forms import resolve_form
from .guitar import guitar_velocity
from .harmony import diatonic_chord, scale_pcs
from .intro import gen_intro, resolve_intro
from .outro import gen_outro, resolve_outro
from .params import Params
from .patterns import INTRO_BARS
from .piano import avoid_unison, bass_pitch, piano_bar, piano_figures
from .rng import rng_for
from .score import MELODY_MARKER, Articulation, Note, Score, Song, Track
from .section import gen_melody
from .theory import BAR_S48, KEY_PC, MEL_HI, S48, STRING_LO


def compose(params: Params) -> Score:
    """Партитура одного запроса: музыка и темп файла из ``params.bpm``."""
    params.validate()
    form = resolve_form(params.form, params.bars // 8)
    root = 48 + KEY_PC[params.key]
    mel_lo = STRING_LO[params.strings]
    song = Song(
        root=root,
        key=params.key,
        mode=params.mode,
        bpm=params.bpm,
        music_bars=params.bars,
        intro=True,
        outro=True,
    )

    # у финала и вступления свои потоки: число бросков в мелодии на них
    # не влияет
    outro = resolve_outro(params.mode, rng_for(params.seed, "outro"))
    intro = resolve_intro(params.mode, rng_for(params.seed, "intro"))

    melody, prog, lo, hi = gen_melody(
        params.seed,
        root,
        params.bars,
        close=True,
        lo=mel_lo,
        mode=params.mode,
        form=form,
        n16=params.n16,
        borrow_mode=params.borrowed,
    )
    # сколько тактов основной формы содержат аккорд вне лада: prog хранит
    # по аккорду на полутакт, поэтому считаем не записи, а такты
    borrowed_chords = (
        0
        if params.borrowed == "off"
        else sum(
            1
            for b in range(params.bars)
            if any(
                ch.pcs() - scale_pcs(root, params.mode)
                for ch in prog[2 * b : 2 * b + 2]
            )
        )
    )

    # вступление: два такта аккомпанемента до темы; позиции мелодии
    # сдвигаются на его такты, аккорды идут в начало prog. Гитара там
    # молчит, если вариант не выбрал затакт (`intro.pickup`): его ноты уже
    # в координатах вступления и идут перед сдвинутой мелодией, поэтому
    # `avoid_unison()` видит и их.
    intro_notes, intro_prog = gen_intro(
        root, params.mode, prog[0], intro.shape, intro.pickup, lo=mel_lo, hi=MEL_HI
    )
    base = INTRO_BARS * BAR_S48
    melody = intro_notes + [(m, d, p + base) for m, d, p in melody]
    prog = intro_prog + prog

    # финал есть всегда: вариант меняет только аккорд его первого такта
    tail, c1, c2 = gen_outro(root, melody[-1][0], outro, lo, hi, params.mode)
    base = (INTRO_BARS + params.bars) * BAR_S48
    melody = melody + [(m, d, p + base) for m, d, p in tail]
    if c1 is None:  # в диапазоне не нашлось тоник
        c1 = c2 = diatonic_chord(root, params.mode, 0)
    prog = [*prog, c1, c1, c2, c2]  # финал: аккорд на оба полутакта

    # мелодия и пианино живут на сетке 1/48
    total48 = song.total_bars * BAR_S48
    guitar = tuple(
        Note(m, pos * S48, d * S48, guitar_velocity(pos, total48), 0)
        for m, d, pos in melody
    )
    tracks = [
        Track(
            f"Guitar {MELODY_MARKER}",
            0,
            25,
            Articulation.GUITAR,
            guitar,
            instrument="steel_guitar",
        ),
        Track(
            "Piano",
            1,
            0,
            Articulation.LEGATO,
            _piano_notes(song, prog, params.seed, melody, intro.figures),
            instrument="piano",
        ),
    ]
    if params.extra_instruments is None:
        selected = select_instruments(params.seed)
        channels: tuple[int, ...] | None = None
    else:
        selected = tuple(
            BY_KEY[key] for key in canonical_keys(params.extra_instruments)
        )
        channels = manual_channels(selected)
    roles = assign_roles(params.seed, selected)
    built: dict[str, list[tuple[int, int, int]]] = {}
    for index, (inst, role) in enumerate(zip(selected, roles)):
        avoid = built.get(inst.key, ())
        track = build_accompaniment_track(
            song,
            prog,
            inst,
            index,
            params.seed,
            melody=melody,
            form=form,
            role=role,
            avoid=avoid,
            channel=None if channels is None else channels[index],
        )
        tracks.append(track)
        built[inst.key] = [
            *avoid,
            *((note.start // S48, note.dur // S48, note.pitch) for note in track.notes),
        ]
    return Score(
        song=song,
        tracks=tuple(tracks),
        prog=tuple(prog),
        form=form,
        intro=intro.shape,
        outro=outro,
        borrowed_chords=borrowed_chords,
    )


def _bass_line(song, prog):
    """Бас левой руки по тактам — для направления перебора.

    Считается той же цепочкой, что в ``piano_bar()``: бас ищется от баса
    предыдущего полутакта, поэтому смена гармонии внутри такта переносит
    линию во вторую половину.
    """
    out, prev = [], None
    for b in range(song.total_bars):
        first, second = prog[2 * b], prog[2 * b + 1]
        out.append(bass_pitch(first, prev))
        prev = out[-1] if second == first else bass_pitch(second, out[-1])
    return out


def _melody_top(song, melody):
    """Верхняя нота мелодии по тактам: от неё зависит регистр перебора."""
    top = [None] * song.total_bars
    for m, _d, pos in melody:
        bar = pos // BAR_S48
        if 0 <= bar < len(top) and (top[bar] is None or m > top[bar]):
            top[bar] = m
    return top


def _piano_notes(song, prog, seed, melody, intro_figures=None):
    """Аккомпанемент: аккорд на полутакт, фактуру выбирает ``piano_figures``.

    Сетка пианино — 1/48 такта, как у мелодии: рисунок даёт пунктирный и
    триольный перебор, которого на 1/16 нет, а позиции совпадают с сеткой
    гитары без пересчёта. Фактуры выбираются парами тактов, поэтому
    ``piano_figures()`` получает линию баса и верх мелодии: от них зависят
    направление перебора и его регистр.
    """
    prng = rng_for(seed, "piano")
    figures = piano_figures(
        song.total_bars,
        song.music_bars,
        prng,
        intro_bars=song.intro_bars,
        intro_figures=intro_figures,
        bass_line=_bass_line(song, prog),
        mel_hi=_melody_top(song, melody),
    )
    events, prev_bass, prev_ch, floors = [], None, None, {}
    for b, fig in enumerate(figures):
        first, second = prog[2 * b], prog[2 * b + 1]
        bar, prev_bass, prev_ch = piano_bar(
            first,
            fig,
            song.root,
            song.mode,
            prng,
            prev_bass,
            boost=8 if b >= song.intro_bars + song.music_bars else 0,
            prev_ch=prev_ch,
            next_chord=prog[2 * b + 2] if 2 * b + 2 < len(prog) else None,
            second=second,
        )
        # низкий голос такта: блок не должен опускаться под свою левую руку
        floors[b] = min((m for _p, _d, m, _v in bar), default=prev_bass)
        events += [(pos + b * BAR_S48, dur, m, vel) for pos, dur, m, vel in bar]
    # avoid_unison() ждёт (midi, dur_ticks, start_ticks): длительность
    # мелодии — второе поле, позиция — третье, поэтому порядок именно такой
    mel_ticks = [(m, d * S48, p * S48) for m, d, p in melody]
    return tuple(
        Note(m, pos * S48, dur * S48, vel, 1)
        for pos, dur, m, vel in avoid_unison(events, mel_ticks, floors)
    )


__all__ = ["compose"]

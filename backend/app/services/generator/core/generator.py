"""Публичный API генерации: тонкий адаптер над compose/render и отчёт.

Вся музыка живёт в :func:`core.compose.compose` (чистые данные), запись
файлов — в :func:`core.render.save`. Здесь только параметры, имя файла
и словарь ``info`` для CLI/GUI/хаба.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import TypedDict

from .compose import compose
from .forms import FORM_TITLE
from .params import BORROWED, Params
from .patterns import INTRO_BARS
from .render import save
from .theory import MODE_SUFFIX, MODE_TITLE, S16, note_name
from .tuning import Tuning, use_tuning


class Info(TypedDict):
    """Отчёт `generate()` — единственный контракт для CLI/GUI/хаба."""

    seed: int
    name: str
    path: str
    total_bars: int
    music_bars: int
    intro: bool
    intro_bars: int
    intro_style: str
    secs: float
    bpm: int
    mode: str
    form: str
    outro: str
    borrowed: str
    borrowed_chords: int
    guitar_notes: int
    notes: int
    n16: int
    n16_target: int | None
    lo: str
    hi: str
    final: str
    final_dur: int
    extra_instruments: list[str]


def file_stem(key, mode, bars, form, strings, seed, n16=None, borrowed="off"):
    """Имя кодирует ВСЮ конфигурацию, кроме темпа воспроизведения.

    ``borrowed`` и ``n16`` попадают в имя всегда: ``_borrow-{off|auto}``
    и ``_n16-{N|auto}``. ``bpm`` в имя не входит: один и тот же результат
    на разных темпах — один файл. Варианта финала и вступления в имени нет:
    их выбирают :func:`resolve_outro` и :func:`resolve_intro`.
    Пример: melody_Am_16b_aaba_5str_borrow-off_n16-auto_s96757
    """
    if borrowed not in BORROWED:
        raise ValueError(f"borrowed: {BORROWED}")
    borrow = f"borrow-{borrowed}"
    density = f"_n16-{'auto' if n16 is None else n16}"
    return (
        f"melody_{key}{MODE_SUFFIX[mode]}_{bars}b_"
        f"{form}_{strings}str_"
        f"{borrow}{density}_s{seed:03d}"
    )


def generate(
    outdir="generated",
    seed=1,
    bpm=96,
    key="C",
    bars=8,
    strings=4,
    log: Callable[[Info], None] | None = None,
    mode="major",
    form="auto",
    n16=None,
    borrowed="off",
    extra_instruments=None,
    tuning: Tuning | None = None,
) -> Info:
    """Сгенерировать одну мелодию и записать её в `outdir`.

    ``bpm`` — темп файла (20..300): он пишется в MIDI и в ``secs``, но не
    влияет ни на ноты, ни на имя файла.
    ``seed`` — целое 0..:data:`SEED_MAX`; одинаковый сид и те же параметры
    дают тот же файл.
    Возвращает словарь с описанием созданного файла. Вариант финала не
    принимается: его выбирает :func:`resolve_outro` по ладу в своём потоке
    ``rng_for(seed, 'outro')``, и он остаётся только в ``info['outro']``.
    Так же выбирается вариант вступления (``info['intro_style']``):
    фигуру и фактуру нельзя задать параметром.
    `tuning` — константы звучания (громкости, панорама, шансы) из админки;
    `None` — базовые значения из :mod:`core.tuning`.
    `log(info)` вызывается после готовой мелодии.

    Отказы по параметрам — :class:`core.errors.GenerationError`
    (подкласс ``ValueError``) со стабильным ``code``: хабу не нужно
    матчить русский текст.
    """
    params = Params(
        bpm=bpm,
        key=key,
        mode=mode,
        form=form,
        bars=bars,
        strings=strings,
        borrowed=borrowed,
        n16=n16,
        extra_instruments=extra_instruments,
        seed=seed,
    ).validate()
    with use_tuning(tuning):
        score = compose(params)
    song = score.song
    total = song.total_bars
    secs = total * 4 * 60 / params.bpm  # длина при запрошенном темпе

    name = file_stem(
        params.key,
        params.mode,
        params.bars,
        score.form,
        params.strings,
        params.seed,
        n16=params.n16,
        borrowed=params.borrowed,
    )
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, name + ".mid")
    save(score, path)

    guitar = score.tracks[0].notes

    info: Info = {
        "seed": params.seed,
        "name": name,
        "path": path,
        "total_bars": total,
        "music_bars": params.bars,
        "intro": True,
        "intro_bars": INTRO_BARS,
        "intro_style": score.intro,
        "secs": secs,
        "bpm": params.bpm,
        "mode": params.mode,
        "form": score.form,
        "outro": score.outro,
        "borrowed": params.borrowed,
        "borrowed_chords": score.borrowed_chords,
        "guitar_notes": len(guitar),
        "notes": len(guitar),
        "n16": sum(1 for n in guitar if n.dur == S16),
        "n16_target": params.n16,
        "lo": note_name(min(n.pitch for n in guitar)),
        "hi": note_name(max(n.pitch for n in guitar)),
        "final": note_name(guitar[-1].pitch),
        "final_dur": guitar[-1].dur // S16,
        "extra_instruments": list(score.accompaniments),
    }
    if log:
        log(info)
    return info


def format_info(info: Info):
    intro = info.get("intro_bars", 0)
    extra = info["total_bars"] - info["music_bars"] - intro
    parts = []
    if intro:
        parts.append(f"{intro} вступ.")
    parts.append(str(info["music_bars"]))
    if extra:
        parts.append(f"{extra} финал")
    bars_txt = " + ".join(parts)
    mode = MODE_TITLE[info.get("mode", "major")]
    form = FORM_TITLE.get(info.get("form", "aa"), info.get("form", "-"))
    n16_txt = f"{info['n16']} шт. 16-х"
    if info.get("n16_target") is not None:
        n16_txt += f", цель ~{info['n16_target']}"
    tempo_txt = f"{info['secs']:.1f} с при {info.get('bpm', '-')} BPM"
    borrowed_txt = (
        ""
        if info.get("borrowed", "off") == "off"
        else f", заимствованные {info['borrowed']}"
    )
    return (
        f"[{info['seed']:03d}] {info['name']}.mid  "
        f"{info['total_bars']} тактов ({bars_txt}), "
        f"{mode} {form}{borrowed_txt}, "
        f"{tempo_txt}, {info['notes']} нот "
        f"({n16_txt}), регистр "
        f"{info['lo']}-{info['hi']}, финал {info['final']} "
        f"×{info['final_dur']}/16"
    )

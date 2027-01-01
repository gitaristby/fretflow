// Сцена грифа: императивный рендерер нот поверх DOM-контейнера.
//
// Та же геометрия (`layoutStage`), тот же кадр (`render`), тот же шарик и
// вспышки удара.
// В отличие от Vue-шаблона с `v-for`, ноты двигаются прямым присваиванием
// `transform`: сотни реактивных узлов на 60 fps перерисовывать нельзя.
//
// Модуль не знает ни стора, ни локалей — время,
// песня и подписи приходят аргументами, поэтому его можно проверить с фейковым
// контейнером (`tests/practice-stage.spec.ts`).

import type { NoteLabels } from "../labels";
import { TUNING } from "../model/layout";
import type { Chord, Note, Song, Track } from "../model/score";

import {
  createNoteViews,
  refreshNoteLabels,
  type LabelMode,
  type NoteView,
} from "./notes";

// A beat always keeps the same width on screen, so the bar never shrinks with
// tempo (15 px per sixteenth is enough for a readable chip plus a gap).
export const STAGE_BEAT_PX = 160;
// A note rectangle spans its real sounding time (so a quarter is twice as
// wide as an eighth) with a small gap before the next note of the same string.
// The minimum keeps the fret label readable on very short notes.
export const NOTE_WIDTH_MIN = 34;
export const NOTE_GAP = 6;
// Chords keep their real span too; a tiny gap separates two neighbours and a
// short imported marker still fits its symbol.
export const CHORD_WIDTH_MIN = 38;
export const CHORD_GAP = 4;
// Chord chips are 28 px tall at 16 px text (the CSS `.chord-chip` matches);
// the row hugs the top edge of the stage so it never reaches the first string.
export const CHORD_HEIGHT = 28;
export const CHORD_TOP_GAP = 6;
// A note chip is 34 px tall and centred on its string (`.practice .note-chip`).
export const NOTE_HEIGHT = 34;

/** Узлы сцены, которые компонент находит в своей разметке. */
export interface StageElements {
  stage: HTMLElement;
  grid: HTMLElement;
  laneBands: HTMLElement;
  strings: HTMLElement;
  notesLayer: HTMLElement;
  /** Row of chord markers above the first string; scrolls with the notes. */
  chordsLayer: HTMLElement;
  playhead: HTMLElement;
  ball: HTMLElement;
  stringLabels: HTMLElement;
  hitLayer: HTMLElement;
  /** Плитка выбранных тактов; двигается вместе с нотами. */
  loopRegion: HTMLElement;
}

/** Дорожка, которую рисует гриф: выбранная при импорте или гитарная. */
export function activeTrack(song: Song | null): Track | null {
  if (!song) return null;
  const index = song.melodyTrackIndex;
  if (index !== null && song.tracks[index]) return song.tracks[index];
  return song.tracks.find((track) => track.isMelody && track.notes.length) ?? null;
}

export class StageRenderer {
  private readonly el: StageElements;
  private labels: NoteLabels;

  private width = 1;
  private height = 1;
  private laneY: number[] = [];
  private playheadX = 0;
  private chordY = 12;
  private beatPx = STAGE_BEAT_PX;
  private barPx = STAGE_BEAT_PX * 4;
  private pxPerSec = STAGE_BEAT_PX;
  private lastRenderTime: number | null = null;
  private lastBounceAt = 0;

  private song: Song | null = null;
  private labelMode: LabelMode = "fret";
  private views: NoteView[] = [];
  private chordViews: Array<{ chord: Chord; el: HTMLElement }> = [];
  private chordsVisible = true;
  private loop: { start: number; end: number } | null = null;

  constructor(elements: StageElements, labels: NoteLabels) {
    this.el = elements;
    this.labels = labels;
    this.setupChrome();
  }

  /** Пикселей на секунду при текущей ширине бита; нужен жесту драга. */
  get secondsPerPx(): number {
    return 1 / Math.max(1, this.pxPerSec);
  }

  get geometry(): { width: number; height: number } {
    return { width: this.width, height: this.height };
  }

  /** Строки-подписи грифа (они не зависят от трека, но зависят от языка). */
  setupChrome(): void {
    const bandFragment = document.createDocumentFragment();
    const stringFragment = document.createDocumentFragment();
    const labelFragment = document.createDocumentFragment();

    TUNING.forEach((tuning, index) => {
      const band = document.createElement("div");
      band.className = "lane-band";
      band.dataset.string = String(index);
      bandFragment.append(band);

      const line = document.createElement("div");
      line.className = "string-line";
      line.dataset.string = String(index);
      line.style.height = `${2.75 - index * 0.33}px`;
      line.style.opacity = String(0.78 - index * 0.035);
      stringFragment.append(line);

      const label = document.createElement("div");
      label.className = "string-label";
      label.textContent = tuning.label;
      label.title = this.labels.stringLabel(tuning.number);
      labelFragment.append(label);
    });

    this.el.laneBands.replaceChildren(bandFragment);
    this.el.strings.replaceChildren(stringFragment);
    this.el.stringLabels.replaceChildren(labelFragment);
  }

  /** Перерисовать подписи струн: смена языка не пересобирает ноты. */
  refreshStringLabels(): void {
    TUNING.forEach((tuning, index) => {
      const label = this.el.stringLabels.children[index] as HTMLElement | undefined;
      if (!label) return;
      label.textContent = tuning.label;
      label.title = this.labels.stringLabel(tuning.number);
    });
  }

  setSong(song: Song | null, labelMode: LabelMode = this.labelMode): void {
    this.song = song;
    this.labelMode = labelMode;
    this.lastRenderTime = null;
    this.buildNotes();
    this.buildChords();
    this.layout();
  }

  /** Show or hide the chord row (the extra-panel switch). */
  setChordsVisible(visible: boolean): void {
    this.chordsVisible = visible;
    this.syncChordsLayer();
    this.renderChords(this.lastRenderTime ?? 0);
  }

  setLabelMode(mode: LabelMode): void {
    this.labelMode = mode;
    refreshNoteLabels(this.views, this.labels, mode);
  }

  /** Заменить подписи (смена языка) и перерисовать струны и чипы. */
  setLabels(labels: NoteLabels): void {
    this.labels = labels;
    this.setupChrome();
    refreshNoteLabels(this.views, labels, this.labelMode);
    this.layout();
  }

  /** Плитка повтора: `null` — повтор на всю песню. */
  setLoop(loop: { start: number; end: number } | null): void {
    this.loop = loop;
    this.renderLoop(this.lastRenderTime ?? 0);
  }

  setTime(time: number): void {
    this.render(time);
  }

  private buildNotes(): void {
    const track = activeTrack(this.song);
    this.views = track
      ? createNoteViews(this.el.notesLayer, track, this.labels, this.labelMode)
      : [];
    if (!track) this.el.notesLayer.replaceChildren();
  }

  private buildChords(): void {
    this.chordViews = [];
    const fragment = document.createDocumentFragment();
    for (const chord of this.song?.chords ?? []) {
      if (chord.duration <= 0) continue;
      const el = document.createElement("button");
      el.type = "button";
      el.className = "chord-chip";
      el.dataset.symbol = chord.symbol;
      el.textContent = chord.symbol;
      fragment.append(el);
      this.chordViews.push({ chord, el });
    }
    this.el.chordsLayer.replaceChildren(fragment);
    this.syncChordsLayer();
  }

  private syncChordsLayer(): void {
    this.el.chordsLayer.hidden = !this.chordsVisible || !this.chordViews.length;
  }

  /** Пересчитать геометрию под размер контейнера; ноты встают на места. */
  layout(): void {
    const rect = this.el.stage.getBoundingClientRect();
    const width = Math.max(1, rect.width);
    const height = Math.max(1, rect.height);

    this.width = width;
    this.height = height;

    // The first string sits low enough for the chord row above it: the chord
    // row's gap, chips and the upper half of the note chip on that string.
    const chordReserve = CHORD_TOP_GAP * 2 + CHORD_HEIGHT + NOTE_HEIGHT / 2;
    const basePad = height < 310 ? 38 : Math.max(45, Math.min(78, height * 0.16));
    const topPad = Math.max(basePad, chordReserve);
    const bottomPad = height < 310 ? 30 : Math.max(36, Math.min(62, height * 0.135));
    const usable = Math.max(135, height - topPad - bottomPad);
    const spacing = usable / (TUNING.length - 1);

    // Lane index is the physical string (0 = low E, the thickest one); on screen
    // the strings are flipped so the 1st string (high E) sits on top.
    this.laneY = TUNING.map(
      (_, index) => topPad + spacing * (TUNING.length - 1 - index),
    );
    this.playheadX = Math.max(112, Math.min(width * 0.24, 260));
    // The chord row hugs the top edge of the stage; `topPad` reserves room for
    // it above the first string and its note chips.
    this.chordY = CHORD_TOP_GAP;

    const beatSeconds = 60 / (this.song?.bpm || 120);
    const [numerator = 4, denominator = 4] = this.song?.timeSignature || [];
    const beatsPerBar = (numerator * 4) / denominator;
    // The time scale follows the fixed beat width instead of the viewport, so a
    // bar keeps the same size at any tempo and the grid stays aligned with the
    // notes. Visible lookahead is therefore shorter on fast songs, not narrower.
    this.beatPx = STAGE_BEAT_PX;
    this.barPx = this.beatPx * beatsPerBar;
    this.pxPerSec = this.beatPx / beatSeconds;

    this.el.stage.style.setProperty("--beat-w", `${this.beatPx}px`);
    this.el.stage.style.setProperty("--bar-w", `${this.barPx}px`);
    this.el.playhead.style.left = `${this.playheadX}px`;
    this.el.ball.style.left = `${this.playheadX}px`;

    const bandHeight = Math.max(28, spacing * 0.82);

    const bands = this.el.laneBands.children;
    const lines = this.el.strings.children;
    const labels = this.el.stringLabels.children;

    for (let i = 0; i < TUNING.length; i += 1) {
      const y = this.laneY[i];
      (lines[i] as HTMLElement | undefined)?.style.setProperty("top", `${y}px`);
      (labels[i] as HTMLElement | undefined)?.style.setProperty("top", `${y}px`);
      const band = bands[i] as HTMLElement | undefined;
      if (band) {
        band.style.top = `${y}px`;
        band.style.height = `${bandHeight}px`;
      }
    }

    this.render(this.lastRenderTime ?? 0);
  }

  /** Кадр: сдвинуть ноты под `time`, подсветить активные, показать шарик. */
  render(time: number): void {
    const song = this.song;
    if (!song) return;

    const track = activeTrack(song);
    const limit = track?.duration || song.duration;
    const t = Math.max(0, Math.min(limit, time));
    const { playheadX, pxPerSec, width, laneY } = this;

    // The grid is anchored to the playhead: a bar separator must land exactly
    // where a downbeat note sits, so it scrolls together with the notes.
    const scrolled = t * pxPerSec;
    const gridOffset = (step: number): number => {
      const offset = (playheadX - scrolled) % step;
      return offset < 0 ? offset + step : offset;
    };
    this.el.grid.style.backgroundPosition =
      `${gridOffset(this.beatPx)}px 0, ${gridOffset(this.barPx)}px 0`;

    const previousTime = this.lastRenderTime;

    if (track) {
      for (const view of this.views) {
        const { note, el } = view;

        const x = playheadX + (note.time - t) * pxPerSec;
        const totalWidth = noteRectWidth(view, pxPerSec);

        if (x > width + 160 || x + totalWidth < -120) {
          if (el.style.display !== "none") el.style.display = "none";
          continue;
        }

        if (el.style.display === "none") el.style.display = "";

        el.style.width = `${totalWidth}px`;
        el.style.transform = `translate3d(${x}px, ${laneY[note.lane ?? 0] - 17}px, 0)`;

        const activeEnd = note.time + Math.max(note.duration, 0.16);
        const isActive = t >= note.time - 0.025 && t <= activeEnd;
        const isPast = t > activeEnd;

        el.classList.toggle("is-active", isActive);
        el.classList.toggle("is-past", isPast);

        if (
          previousTime !== null &&
          t > previousTime &&
          t - previousTime < 0.55 &&
          note.time > previousTime &&
          note.time <= t
        ) {
          this.triggerHit(note);
        }
      }
      this.updateBall(t);
    } else {
      this.el.ball.classList.remove("is-visible");
    }

    this.lastRenderTime = t;
    this.renderLoop(t);
    this.renderChords(t);
  }

  /** Двигать чипы аккордов тем же сдвигом, что и ноты. */
  private renderChords(time: number): void {
    if (!this.chordsVisible || !this.chordViews.length) {
      this.el.chordsLayer.hidden = true;
      return;
    }
    this.el.chordsLayer.hidden = false;

    const { playheadX, pxPerSec, width, chordY } = this;

    for (const { chord, el } of this.chordViews) {
      const x = playheadX + (chord.time - time) * pxPerSec;
      const totalWidth = Math.max(
        CHORD_WIDTH_MIN,
        chord.duration * pxPerSec - CHORD_GAP,
      );

      if (x > width + 160 || x + totalWidth < -120) {
        if (el.style.display !== "none") el.style.display = "none";
        continue;
      }

      if (el.style.display === "none") el.style.display = "";

      el.style.width = `${totalWidth}px`;
      el.style.transform = `translate3d(${x}px, ${chordY}px, 0)`;

      const end = chord.time + chord.duration;
      const isActive = time >= chord.time - 0.025 && time < end;
      const isPast = time >= end;
      el.classList.toggle("is-active", isActive);
      el.classList.toggle("is-past", isPast);
    }
  }

  /** Двигать плитку повтора тем же сдвигом, что и чипы нот. */
  private renderLoop(time: number): void {
    const el = this.el.loopRegion;
    const loop = this.loop;

    if (!loop) {
      el.hidden = true;
      return;
    }

    const width = Math.max(0, (loop.end - loop.start) * this.pxPerSec);
    const x = this.playheadX + (loop.start - time) * this.pxPerSec;

    el.style.transform = `translate3d(${x}px, 0, 0)`;
    el.style.width = `${width}px`;
    el.hidden = x > this.width || x + width < 0;
  }

  /** Секунда, к которой ведёт сдвиг пальца/мыши на `dx` пикселей. */
  scrubTime(startTime: number, dx: number): number {
    // One pixel of travel is worth more than one pixel of scroll so a short drag
    // covers a whole phrase; exact bar lines are what the arrow keys are for.
    return startTime - (dx * 2.5) / Math.max(1, this.pxPerSec);
  }

  private updateBall(time: number): void {
    const track = activeTrack(this.song);
    const notes = track?.notes ?? [];
    const next = notes.find((note) => note.time >= time - 0.02) ?? null;

    if (!next) {
      this.el.ball.classList.remove("is-visible");
      return;
    }

    this.el.ball.style.top = `${this.laneY[next.lane ?? 0]}px`;
    this.el.ball.classList.add("is-visible");
  }

  private triggerHit(note: Note): void {
    // The palette lives in the stylesheet; a custom-property reference keeps the
    // ripple in sync with the legend without a second copy in JS.
    const finger = Math.min(4, Math.max(0, Number(note.finger) || 0));

    const ripple = document.createElement("div");
    ripple.className = "hit-ripple";
    ripple.style.left = `${this.playheadX}px`;
    ripple.style.top = `${this.laneY[note.lane ?? 0]}px`;
    ripple.style.borderColor = `var(--f${finger})`;
    this.el.hitLayer.append(ripple);
    window.setTimeout(() => ripple.remove(), 460);

    const now = performance.now();
    if (now - this.lastBounceAt > 55) {
      this.lastBounceAt = now;
      this.el.ball.classList.remove("is-bouncing");
      // Force a reflow so fast repeated notes retrigger the animation.
      void this.el.ball.offsetWidth;
      this.el.ball.classList.add("is-bouncing");
    }
  }

  /** Убрать узлы струн и нот при размонтировании компонента. */
  destroy(): void {
    this.views = [];
    this.chordViews = [];
    this.song = null;
    this.loop = null;
    this.el.notesLayer.replaceChildren();
    this.el.chordsLayer.replaceChildren();
    this.el.hitLayer.replaceChildren();
  }
}

function noteRectWidth(view: NoteView, pxPerSec: number): number {
  const span = Math.min(view.note.duration, view.nextLaneTime - view.note.time);
  return Math.max(NOTE_WIDTH_MIN, span * pxPerSec - NOTE_GAP);
}

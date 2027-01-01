// Сцена практики: императивный рендерер с фейковым контейнером.
//
// Ноты двигает `StageRenderer`, а не Vue, поэтому проверяется он: положение по
// струне (`lane`) и ладу, сдвиг по времени, подпись чипа и метка «вне грифа».
// happy-dom отдаёт нулевой размер контейнера, поэтому `getBoundingClientRect`
// подменяется — этого достаточно, чтобы геометрия была настоящей.

import { describe, expect, it } from "vitest";

import { i18n } from "@/locales";
import { createLabels } from "@/trainer/labels";
import type { Chord, Note, Song, Track } from "@/trainer/model/score";
import { StageRenderer, type StageElements } from "@/trainer/stage/renderer";

const labels = createLabels((key, named, plural) =>
  String(
    (i18n.global.t as (...args: unknown[]) => string)(
      key,
      named ?? {},
      plural ?? 1,
    ),
  ),
);

function node(className = ""): HTMLElement {
  const element = document.createElement("div");
  element.className = className;
  return element;
}

function makeStage(width = 800, height = 400): StageElements {
  const stage = node("stage");
  stage.getBoundingClientRect = () =>
    ({
      x: 0,
      y: 0,
      top: 0,
      left: 0,
      right: width,
      bottom: height,
      width,
      height,
      toJSON: () => ({}),
    }) as DOMRect;

  document.body.append(stage);

  return {
    stage,
    grid: node(),
    laneBands: node(),
    strings: node(),
    notesLayer: node(),
    chordsLayer: node(),
    playhead: node(),
    ball: node(),
    stringLabels: node(),
    hitLayer: node(),
    loopRegion: node(),
  };
}

function note(overrides: Partial<Note> = {}): Note {
  return {
    noteIndex: 0,
    time: 0,
    duration: 1,
    ticks: 0,
    midi: 60,
    velocity: 0.8,
    name: "C4",
    lane: 5,
    fret: 3,
    finger: 2,
    handBase: 1,
    fallback: false,
    ...overrides,
  };
}

function chord(overrides: Partial<Chord> = {}): Chord {
  return {
    symbol: "C",
    time: 0,
    duration: 2,
    ticks: 0,
    ...overrides,
  };
}

function song(notes: Note[], chords: Chord[] = []): Song {
  const track: Track = {
    index: 0,
    name: "guitar",
    instrument: "guitar",
    family: "guitar",
    program: 25,
    channel: 0,
    isDrums: false,
    isMelody: true,
    notes,
    duration: Math.max(...notes.map((item) => item.time + item.duration), 0),
  };

  return {
    fileName: "test.mid",
    title: "Test",
    bpm: 120,
    timeSignature: [4, 4],
    keySignature: null,
    chords,
    contentDuration: track.duration,
    duration: track.duration + 0.3,
    tracks: [track],
    melodyTrackIndex: 0,
  };
}

/** `translate3d(x, y, 0)` из стиля ноты. */
function transform(element: HTMLElement): { x: number; y: number } {
  const match = /translate3d\((-?[\d.]+)px,\s*(-?[\d.]+)px/.exec(
    element.style.transform,
  );
  if (!match) throw new Error(`no transform: "${element.style.transform}"`);

  return { x: Number(match[1]), y: Number(match[2]) };
}

function chips(elements: StageElements): HTMLElement[] {
  return Array.from(elements.notesLayer.querySelectorAll<HTMLElement>(".note"));
}

function chordChips(elements: StageElements): HTMLElement[] {
  return Array.from(
    elements.chordsLayer.querySelectorAll<HTMLElement>(".chord-chip"),
  );
}

describe("StageRenderer", () => {
  it("puts a note on its string and fret", () => {
    const elements = makeStage();
    const renderer = new StageRenderer(elements, labels);

    renderer.setSong(
      song([
        note({ lane: 5, fret: 3, time: 0.5 }),
        note({ lane: 0, fret: 7, time: 0.5 }),
      ]),
    );
    renderer.render(0);

    const [high, low] = chips(elements);
    // Screen order is flipped: the 1st string (high E, lane 5) sits on top.
    expect(transform(high).y).toBeLessThan(transform(low).y);
    expect(high.textContent).toBe("3");
    expect(low.textContent).toBe("7");
  });

  it("moves the notes with the playhead", () => {
    const elements = makeStage();
    const renderer = new StageRenderer(elements, labels);
    renderer.setSong(song([note({ time: 1 })]));

    renderer.render(0);
    const start = transform(chips(elements)[0]).x;
    renderer.render(0.5);

    // 120 BPM and a fixed beat width: half a second is one beat, 160 px.
    expect(transform(chips(elements)[0]).x).toBeCloseTo(start - 160, 5);
  });

  it("writes the out-of-range note as a name with a hint", () => {
    const elements = makeStage();
    const renderer = new StageRenderer(elements, labels);
    renderer.setSong(
      song([note({ lane: 0, fret: null, name: "C6", fallback: true })]),
    );
    renderer.render(0);

    const chip = chips(elements)[0];
    expect(chip.textContent).toBe("C6");
    expect(chip.classList.contains("note-name-mode")).toBe(true);
    expect(chip.getAttribute("title")).toContain("C6");
  });

  it("scrolls chord markers above the first string", () => {
    const elements = makeStage();
    const renderer = new StageRenderer(elements, labels);
    renderer.setSong(
      song([note({ lane: 5, time: 0.5, duration: 5 })], [
        chord({ symbol: "C", time: 0, duration: 2 }),
        chord({ symbol: "Am7", time: 2, duration: 2 }),
      ]),
    );
    renderer.render(0);

    const chordEls = chordChips(elements);
    expect(chordEls.map((el) => el.textContent)).toEqual(["C", "Am7"]);
    expect(chordEls.every((el) => el.tagName === "BUTTON")).toBe(true);
    expect(elements.chordsLayer.hidden).toBe(false);

    const [high] = chips(elements);
    expect(transform(chordEls[0]).y).toBeLessThan(transform(high).y);

    const start = transform(chordEls[0]).x;
    expect(chordEls[0].classList.contains("is-active")).toBe(true);
    expect(chordEls[1].classList.contains("is-active")).toBe(false);

    // Half a second is one beat, 160 px at the fixed beat width.
    renderer.render(0.5);
    expect(transform(chordEls[0]).x).toBeCloseTo(start - 160, 5);

    renderer.render(2);
    expect(chordEls[0].classList.contains("is-active")).toBe(false);
    expect(chordEls[0].classList.contains("is-past")).toBe(true);
    expect(chordEls[1].classList.contains("is-active")).toBe(true);
  });

  it("hides chords when switched off and stays empty without them", () => {
    const elements = makeStage();
    const renderer = new StageRenderer(elements, labels);
    renderer.setSong(
      song([note()], [chord({ symbol: "C", time: 0, duration: 2 })]),
    );
    renderer.render(0);
    expect(elements.chordsLayer.hidden).toBe(false);

    renderer.setChordsVisible(false);
    expect(elements.chordsLayer.hidden).toBe(true);

    renderer.setChordsVisible(true);
    expect(elements.chordsLayer.hidden).toBe(false);

    renderer.setSong(song([note()]));
    expect(chordChips(elements)).toHaveLength(0);
    expect(elements.chordsLayer.hidden).toBe(true);
  });

  it("draws the selected bars as a plate on the stage", () => {
    const elements = makeStage(800, 400);
    const renderer = new StageRenderer(elements, labels);
    renderer.setSong(song([note()]));

    renderer.setLoop({ start: 0, end: 2 });
    renderer.render(0);

    expect(elements.loopRegion.hidden).toBe(false);
    expect(elements.loopRegion.style.width).toBeTruthy();

    renderer.setLoop(null);
    expect(elements.loopRegion.hidden).toBe(true);
  });
});

// Neck layout of the practice screen (`frontend/src/trainer/model/layout.ts` and
// the layout half of `score.ts`).
//
// The hub is the reference layout (contract B): the answer wins, and anything
// that can go wrong with it — a missing track, a broken note, a different
// number of notes, a seventh string, a fret past the neck — falls back to the
// local greedy assigner as a whole. Mirrors `scripts/smoke/layout.mjs`.

import { describe, expect, it } from "vitest";

import type { TrackLayout } from "@/api/types";
import { MAX_FRET, STRINGS, TUNING, assignGuitar } from "@/trainer/model/layout";
import type { Note, Song } from "@/trainer/model/score";

import { demoSong, spots } from "./trainer-fixtures";

type Position = { string: number | null; fret: number | null };

function melodyOf(song: Song) {
  const index = song.melodyTrackIndex;
  if (index === null) throw new Error("у демо нет мелодии");
  return song.tracks[index];
}

/** Every note of the demo's melody at one position, the way the hub answers. */
function layoutAt(position: Position, song: Song = demoSong()): TrackLayout {
  const melody = melodyOf(song);
  return {
    tracks: [
      {
        index: melody.index,
        notes: melody.notes.map((note) => ({
          ticks: note.ticks,
          pitch: note.midi,
          string: position.string,
          fret: position.fret,
        })),
      },
    ],
  };
}

function withLayout(layout: TrackLayout | null, bpm = 75): Song {
  return demoSong({ layout, bpm });
}

describe("the hub's layout", () => {
  it("puts the notes where the hub said", () => {
    const served = withLayout(layoutAt({ string: 3, fret: 7 }));
    const melody = melodyOf(served);

    expect(melody.notes).toHaveLength(115);
    expect(melody.notes.every((note) => note.lane === 3 && note.fret === 7)).toBe(true);
    expect(melody.notes.every((note) => note.fallback === false)).toBe(true);
  });

  it("gives fingers from the same position", () => {
    const melody = melodyOf(withLayout(layoutAt({ string: 3, fret: 7 })));

    expect(melody.notes.every((note) => (note.finger ?? 0) > 0)).toBe(true);
    expect(melody.notes.every((note) => note.handBase === 7)).toBe(true);
  });

  it("numbers the strings as a tablature does (lane = 6 - string)", () => {
    for (const string of [1, 3, 6]) {
      const melody = melodyOf(withLayout(layoutAt({ string, fret: 3 })));

      expect(melody.notes.every((note) => note.lane === STRINGS - string)).toBe(true);
    }
    // The sixth string is the low E of the stage.
    expect(TUNING[STRINGS - 6].midi).toBe(40);
  });

  it("keeps the position when the tempo changes", () => {
    const layout = layoutAt({ string: 3, fret: 7 });
    const slow = withLayout(layout, 75);
    const fast = withLayout(layout, 150);

    expect(spots(melodyOf(fast).notes)).toBe(spots(melodyOf(slow).notes));
    expect(fast.bpm).toBe(150);
  });

  it("takes a track by its index, not by its place in the answer", () => {
    const layout = layoutAt({ string: 3, fret: 7 });
    const picked = withLayout(layout);

    expect(picked.melodyTrackIndex).toBe(melodyOf(picked).index);
  });
});

describe("unusable answers", () => {
  const local = () => spots(melodyOf(demoSong()).notes);

  it("has no answer at all", () => {
    expect(spots(melodyOf(withLayout(null)).notes)).toBe(local());
  });

  it("answers for another track", () => {
    const layout = layoutAt({ string: 3, fret: 7 });
    layout.tracks[0].index += 1;

    expect(spots(melodyOf(withLayout(layout)).notes)).toBe(local());
  });

  it("has a broken body", () => {
    // `GET /api/tracks/{id}/layout` parsed into something that is not a list.
    const broken = { tracks: null } as unknown as TrackLayout;

    expect(spots(melodyOf(withLayout(broken)).notes)).toBe(local());
  });

  it("holds a different number of notes", () => {
    const layout = layoutAt({ string: 3, fret: 7 });
    layout.tracks[0].notes = layout.tracks[0].notes.slice(1);

    expect(spots(melodyOf(withLayout(layout)).notes)).toBe(local());
  });

  it("holds a different pitch", () => {
    const layout = layoutAt({ string: 3, fret: 7 });
    for (const note of layout.tracks[0].notes) note.pitch += 1;

    expect(spots(melodyOf(withLayout(layout)).notes)).toBe(local());
  });

  it("holds a broken note", () => {
    const layout = layoutAt({ string: 3, fret: 7 });
    layout.tracks[0].notes[0].ticks = 0.5;

    expect(spots(melodyOf(withLayout(layout)).notes)).toBe(local());
  });

  it("still reports the mismatch without throwing", () => {
    const reports: unknown[][] = [];
    const original = console.error;
    console.error = (...args: unknown[]) => reports.push(args);
    try {
      const layout = layoutAt({ string: 3, fret: 7 });
      layout.tracks[0].notes.pop();
      withLayout(layout);
    } finally {
      console.error = original;
    }

    expect(reports).toHaveLength(1);
    expect(String(reports[0][0])).toContain("layout of track 0");
  });
});

describe("positions outside the neck", () => {
  const outOfRange = (position: Position) => {
    const melody = melodyOf(withLayout(layoutAt(position)));
    expect(melody.notes.every((note) => note.fret === null)).toBe(true);
    expect(melody.notes.every((note) => note.fallback === true)).toBe(true);
    expect(melody.notes.every((note) => note.finger === 0)).toBe(true);
    expect(melody.notes.every((note) => (note.lane ?? -1) >= 0)).toBe(true);
    expect(melody.notes.every((note) => (note.lane ?? 6) < 6)).toBe(true);
  };

  it("a seventh string", () => outOfRange({ string: 7, fret: 3 }));
  it("an unknown string", () => outOfRange({ string: null, fret: 3 }));
  it("a fret past the trainer's neck", () => outOfRange({ string: 2, fret: MAX_FRET + 1 }));
  it("a missing fret", () => outOfRange({ string: 2, fret: null }));
  it("a broken string", () => outOfRange({ string: 2.5, fret: 3 }));

  it("an open string is playable without a finger", () => {
    const melody = melodyOf(withLayout(layoutAt({ string: 5, fret: 0 })));

    expect(melody.notes.every((note) => note.fret === 0)).toBe(true);
    expect(melody.notes.every((note) => note.finger === 0)).toBe(true);
    expect(melody.notes.every((note) => note.fallback === false)).toBe(true);
  });
});

describe("the local assigner", () => {
  function note(midi: number, time: number): Note {
    return {
      noteIndex: midi,
      time,
      duration: 0.12,
      ticks: Math.round(time * 1000),
      midi,
      velocity: 0.8,
      name: String(midi),
    };
  }

  // A phrase of `scripts/smoke/model.mjs`, one onset at a time.
  const melody = [75, 75, 75, 73, 70, 68, 70, 65, 63, 65].map((midi, index) => ({
    midi,
    time: index * 0.125,
  }));

  it("places every note on a string the neck can hold", () => {
    const placed = assignGuitar(
      melody.map((item) => note(item.midi, item.time)),
      MAX_FRET,
    );

    expect(placed).toHaveLength(melody.length);
    for (const placedNote of placed) {
      expect(Number.isInteger(placedNote.lane)).toBe(true);
      expect(placedNote.fret).not.toBeNull();
      expect(TUNING[placedNote.lane].midi + (placedNote.fret ?? 0)).toBe(placedNote.midi);
    }
  });

  it("follows the hand instead of picking the lowest fret", () => {
    const placed = assignGuitar(
      melody.map((item) => note(item.midi, item.time)),
      MAX_FRET,
    );
    const naive = melody.map((item) => {
      let best: { lane: number; fret: number } | null = null;
      for (const [lane, string] of TUNING.entries()) {
        const fret = item.midi - string.midi;
        if (fret < 0 || fret > MAX_FRET) continue;
        if (best === null || fret < best.fret) best = { lane, fret };
      }
      if (!best) throw new Error(`нота ${item.midi} вне грифа`);
      return `${best.lane}:${best.fret}`;
    });

    expect(spots(placed)).not.toBe(naive.join(" "));
  });

  it("reproduces the trainer's demo layout", () => {
    // `scripts/smoke/layout.mjs` compares the fallback of the demo part with
    // itself; the port must keep the same strings and frets.
    expect(spots(melodyOf(demoSong()).notes.slice(0, 16))).toBe(
      "4:1 5:1 5:5 4:6 5:5 4:6 3:7 2:8 1:8 2:0 0:8 1:0 0:6 0:8 2:0 1:8",
    );
  });

  it("hands the same chord to different strings", () => {
    const chord = assignGuitar(
      [48, 52, 55].map((midi, index) => note(midi, index * 0.001)),
      MAX_FRET,
    );
    const lanes = chord.map((placed) => placed.lane);

    expect(new Set(lanes).size).toBe(lanes.length);
  });

  it("keeps a pitch the neck cannot hold", () => {
    const [placed] = assignGuitar([note(100, 0)], MAX_FRET);

    expect(placed.fret).toBeNull();
    expect(placed.fallback).toBe(true);
    expect(placed.lane).toBe(100 % STRINGS);
  });

  it("returns nothing for an empty part", () => {
    expect(assignGuitar([], MAX_FRET)).toEqual([]);
  });

  it("is deterministic", () => {
    const first = assignGuitar(
      melody.map((item) => note(item.midi, item.time)),
      MAX_FRET,
    );
    const second = assignGuitar(
      melody.map((item) => note(item.midi, item.time)),
      MAX_FRET,
    );

    expect(spots(first)).toBe(spots(second));
    expect(first.map((placed) => placed.finger)).toEqual(
      second.map((placed) => placed.finger),
    );
  });
});

describe("model constants", () => {
  it("declares the six strings of the standard tuning", () => {
    expect(STRINGS).toBe(6);
    expect(TUNING.map((string) => string.midi)).toEqual([40, 45, 50, 55, 59, 64]);
    expect(TUNING.map((string) => string.number)).toEqual([6, 5, 4, 3, 2, 1]);
    expect(MAX_FRET).toBe(22);
  });
});

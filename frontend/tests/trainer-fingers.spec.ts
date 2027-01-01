// Left-hand fingers (`frontend/src/trainer/model/fingers.ts`).
//
// A finger only means something inside a hand position, so these play the
// assignment itself: `lane` and `fret` arrive as the hub's layout (or the local
// fallback) hands them over.

import { describe, expect, it } from "vitest";

import {
  FINGER_COUNT,
  POSITION_SPAN,
  applyFingerings,
  fingerForFret,
  type FingerableNote,
} from "@/trainer/model/fingers";
import { TUNING } from "@/trainer/model/layout";

/** Notes of a phrase, one onset every half second unless `step` says otherwise. */
function phrase(spots: [number, number | null][], step = 0.5): FingerableNote[] {
  return spots.map(([lane, fret], index) => ({
    time: index * step,
    duration: 0.4,
    midi: TUNING[lane].midi + (fret ?? 0),
    lane,
    fret,
  }));
}

const fingers = (notes: FingerableNote[]): string =>
  notes.map((note) => note.finger ?? -1).join("");

const bases = (notes: FingerableNote[]): number[] =>
  notes.map((note) => note.handBase ?? -1);

describe("a hand position", () => {
  it("walks an ascending phrase 1-2-3-4", () => {
    const notes = applyFingerings(
      phrase([
        [5, 5],
        [5, 6],
        [5, 7],
        [5, 8],
      ]),
    );

    expect(fingers(notes)).toBe("1234");
    expect(bases(notes)).toEqual([5, 5, 5, 5]);
  });

  it("keeps a five-fret phrase under one hand", () => {
    const notes = applyFingerings(
      phrase([
        [5, 7],
        [5, 9],
        [5, 10],
        [5, 11],
        [5, 11],
        [5, 10],
        [5, 7],
      ]),
    );

    expect(fingers(notes)).toBe("1234441");
    expect(new Set(fingers(notes)).size).toBe(FINGER_COUNT);
    const positions = bases(notes);
    // The hand may step one fret for the tail of the phrase, not run up the
    // neck with the line.
    expect(Math.max(...positions) - Math.min(...positions)).toBeLessThanOrEqual(1);
  });

  it("follows a line that really walks down the neck", () => {
    const notes = applyFingerings(
      phrase([
        [5, 12],
        [5, 10],
        [5, 8],
        [5, 5],
      ]),
    );

    expect(fingers(notes)).toBe("4241");
    // Two positions, not one position held over four frets.
    expect(Math.max(...bases(notes)) - Math.min(...bases(notes))).toBeGreaterThan(1);
  });

  it("does not pin a descending phrase to one finger", () => {
    const notes = applyFingerings(
      phrase([
        [5, 12],
        [5, 10],
        [5, 8],
        [5, 5],
      ]),
    );

    expect(new Set(fingers(notes)).size).toBeGreaterThanOrEqual(3);
  });
});

describe("fingers inside the position", () => {
  it("rolls the same fret to the neighbouring finger", () => {
    const notes = applyFingerings(
      phrase([
        [3, 7],
        [4, 7],
      ]),
    );

    expect(fingers(notes)).toBe("12");
    expect(bases(notes)).toEqual([7, 7]);
  });

  it("keeps one finger per fret inside a chord", () => {
    // A barre: both notes sound together, so the next string does not roll.
    const chord = applyFingerings([
      { time: 0, duration: 0.4, midi: 55, lane: 3, fret: 7 },
      { time: 0, duration: 0.4, midi: 59, lane: 4, fret: 7 },
    ]);

    expect(fingers(chord)).toBe("11");
  });

  it("repeats a note on the same string with the same finger", () => {
    const notes = applyFingerings(
      phrase([
        [3, 7],
        [3, 7],
      ]),
    );

    expect(fingers(notes)).toBe("11");
  });

  it("needs no left hand for an open string", () => {
    const notes = applyFingerings(
      phrase([
        [5, 7],
        [5, 0],
        [5, 7],
      ]),
    );

    expect(fingers(notes)).toBe("101");
    expect(bases(notes)).toEqual([7, 7, 7]);
  });

  it("gives a note outside the neck no finger", () => {
    const notes = applyFingerings([
      { time: 0, duration: 0.4, midi: 40, lane: 0, fret: null },
      { time: 0.5, duration: 0.4, midi: 47, lane: 1, fret: 2 },
    ]);

    expect(fingers(notes)).toBe("01");
    expect(bases(notes)).toEqual([2, 2]);
  });

  it("does not fail on an empty part or an entirely open chord", () => {
    expect(applyFingerings([])).toEqual([]);
    const chord = applyFingerings(
      phrase([
        [0, 0],
        [1, 0],
        [2, 0],
      ], 0),
    );
    expect(fingers(chord)).toBe("000");
  });

  it("writes the position into every note of the chord", () => {
    const notes = applyFingerings(
      phrase(
        [
          [5, 7],
          [4, 5],
        ],
        0,
      ),
    );

    expect(notes[0].handBase).toBe(notes[1].handBase);
    expect(new Set(bases(notes)).size).toBe(1);
  });
});

describe("fingerForFret", () => {
  it("counts from the index finger of the position", () => {
    expect(fingerForFret(7, 7)).toBe(1);
    expect(fingerForFret(8, 7)).toBe(2);
    expect(fingerForFret(10, 7)).toBe(4);
    expect(fingerForFret(7, 5)).toBe(3);
  });

  it("clamps to the four fingers and skips the open string", () => {
    expect(fingerForFret(1, 1)).toBe(1);
    expect(fingerForFret(15, 1)).toBe(FINGER_COUNT);
    expect(fingerForFret(0)).toBe(0);
    expect(fingerForFret(null)).toBe(0);
    expect(fingerForFret(undefined)).toBe(0);
    expect(fingerForFret(-3)).toBe(0);
    expect(fingerForFret(Number.NaN)).toBe(0);
  });

  it("documents the span of one position", () => {
    // Four fingers cover four frets: index on `base`, pinky on `base + 3`.
    expect(POSITION_SPAN).toBe(FINGER_COUNT - 1);
  });
});

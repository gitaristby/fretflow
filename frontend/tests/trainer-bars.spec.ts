// Bar arithmetic (`frontend/src/trainer/model/bars.ts`): the grid of the ruler
// and of the bar-range loop. The label is data — the page words it from its
// locale.

import { describe, expect, it } from "vitest";

import {
  END_EPSILON,
  barAtTime,
  barLabel,
  computeBars,
  type BarSong,
} from "@/trainer/model/bars";

function song(overrides: Partial<BarSong> = {}): BarSong {
  return { timeSignature: [4, 4], bpm: 75, contentDuration: 57.6, ...overrides };
}

describe("computeBars", () => {
  it("counts the bars of a 4/4 piece", () => {
    const grid = computeBars(song());

    expect(grid.beatsPerBar).toBe(4);
    expect(grid.barSeconds).toBeCloseTo(3.2, 9);
    expect(grid.barCount).toBe(18);
  });

  it("follows a change of the time signature", () => {
    expect(computeBars(song({ timeSignature: [3, 4], bpm: 60, contentDuration: 10 }))).toEqual({
      beatsPerBar: 3,
      barSeconds: 3,
      barCount: 4,
    });
    const sixEight = computeBars(song({ timeSignature: [6, 8], bpm: 120 }));
    expect(sixEight.beatsPerBar).toBe(3);
    expect(sixEight.barSeconds).toBeCloseTo(1.5, 9);
  });

  it("does not add an empty bar for a note ending on the bar line", () => {
    // 3.2 s is exactly one bar: the epsilon absorbs the rounding.
    expect(computeBars(song({ contentDuration: 3.2 })).barCount).toBe(1);
    expect(computeBars(song({ contentDuration: 9.6 })).barCount).toBe(3);
  });

  it("counts the content, not the release tail", () => {
    const withTail = computeBars(song({ contentDuration: 9.6, duration: 30 }));

    expect(withTail.barCount).toBe(3);
    expect(END_EPSILON).toBe(1e-3);
  });

  it("falls back to duration and to 4/4 at 120 BPM", () => {
    expect(computeBars({ duration: 6.4 })).toEqual({
      beatsPerBar: 4,
      barSeconds: 2,
      barCount: 4,
    });
    expect(computeBars(null)).toEqual({ beatsPerBar: 4, barSeconds: 2, barCount: 1 });
    expect(computeBars({})).toEqual({ beatsPerBar: 4, barSeconds: 2, barCount: 1 });
  });
});

describe("barAtTime", () => {
  const { barSeconds, barCount } = computeBars(song());

  it("lands on the bar the time is in", () => {
    expect(barAtTime(barSeconds, barCount, 0)).toBe(0);
    expect(barAtTime(barSeconds, barCount, 3.199)).toBe(0);
    expect(barAtTime(barSeconds, barCount, 3.2)).toBe(1);
    expect(barAtTime(barSeconds, barCount, 6.4)).toBe(2);
  });

  it("clamps to the grid", () => {
    expect(barAtTime(barSeconds, barCount, -1)).toBe(0);
    expect(barAtTime(barSeconds, barCount, 57.6)).toBe(17);
    expect(barAtTime(barSeconds, barCount, 1000)).toBe(17);
  });

  it("returns the first bar for a time it cannot place", () => {
    expect(barAtTime(barSeconds, barCount, Number.NaN)).toBe(0);
    expect(barAtTime(barSeconds, barCount, Number.POSITIVE_INFINITY)).toBe(0);
    expect(barAtTime(0, barCount, 5)).toBe(0);
    expect(barAtTime(barSeconds, 0, 5)).toBe(0);
  });
});

describe("barLabel", () => {
  it("numbers the bars from one", () => {
    expect(barLabel(0, 3.2, 57.6)).toEqual({ number: 1, incomplete: false });
    expect(barLabel(4, 3.2, 57.6)).toEqual({ number: 5, incomplete: false });
  });

  it("marks the bar the piece ends inside", () => {
    expect(barLabel(17, 3.2, 57.6)).toEqual({ number: 18, incomplete: false });
    expect(barLabel(17, 3.2, 50)).toEqual({ number: 18, incomplete: true });
  });

  it("tolerates a note ending on the bar line", () => {
    expect(barLabel(0, 3.2, 3.2).incomplete).toBe(false);
    expect(barLabel(0, 3.2, 3.2 - 1e-7).incomplete).toBe(false);
    expect(barLabel(0, 3.2, 3.2 - 1e-3).incomplete).toBe(true);
  });
});

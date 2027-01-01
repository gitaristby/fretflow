// Bar-range arithmetic (`frontend/src/trainer/time/barloop.ts`): the A–B
// selection, its time bounds and the bar under the playhead. The start bar of
// a range being picked is state of the page, and the label is data, not text.

import { describe, expect, it } from "vitest";

import {
  activeBarAt,
  applyLoopBars,
  applyWholeSongLoop,
  clampBar,
  loopRangeLabel,
  pickBarRange,
  type BarGrid,
} from "@/trainer/time/barloop";

function grid(overrides: Partial<BarGrid> = {}): BarGrid {
  return { barCount: 10, barSeconds: 3, duration: 30, ...overrides };
}

describe("clampBar", () => {
  it("keeps a bar on the grid", () => {
    expect(clampBar(0, 10)).toBe(0);
    expect(clampBar(9, 10)).toBe(9);
    expect(clampBar(9.8, 10)).toBe(9);
  });

  it("clamps the ends", () => {
    expect(clampBar(-4, 10)).toBe(0);
    expect(clampBar(400, 10)).toBe(9);
  });

  it("turns junk into the first bar", () => {
    expect(clampBar(undefined, 10)).toBe(0);
    expect(clampBar(null, 10)).toBe(0);
    expect(clampBar("abc", 10)).toBe(0);
    expect(clampBar(Number.NaN, 10)).toBe(0);
    expect(clampBar(3, 0)).toBe(0);
  });
});

describe("pickBarRange", () => {
  it("only arms the anchor on the first pick", () => {
    const pick = pickBarRange(4, null, 10);

    expect(pick).toEqual({ range: null, pendingBar: 4 });
  });

  it("closes the range in either direction", () => {
    expect(pickBarRange(6, 2, 10)).toEqual({
      range: { from: 2, to: 6 },
      pendingBar: null,
    });
    expect(pickBarRange(2, 6, 10)).toEqual({
      range: { from: 2, to: 6 },
      pendingBar: null,
    });
  });

  it("picks the same bar twice as a one-bar repeat", () => {
    expect(pickBarRange(3, 3, 10)).toEqual({
      range: { from: 3, to: 3 },
      pendingBar: null,
    });
  });

  it("clamps both picks to the grid", () => {
    expect(pickBarRange(400, -2, 10)).toEqual({
      range: { from: 0, to: 9 },
      pendingBar: null,
    });
    expect(pickBarRange(12, Math.trunc(400), 10).range).toEqual({ from: 9, to: 9 });
  });

  it("selects nothing without bars", () => {
    expect(pickBarRange(2, 4, 0)).toEqual({ range: null, pendingBar: null });
  });
});

describe("applyLoopBars", () => {
  it("turns bars into their time bounds", () => {
    // The end of the range is the start of the bar after it: [start, end).
    expect(applyLoopBars(2, 4, grid())).toEqual({
      loopBars: { from: 2, to: 4 },
      loopStart: 6,
      loopEnd: 15,
    });
  });

  it("accepts the pair in any order and clamps it", () => {
    expect(applyLoopBars(7, 3, grid())).toEqual({
      loopBars: { from: 3, to: 7 },
      loopStart: 9,
      loopEnd: 24,
    });
    expect(applyLoopBars(-5, 99, grid())?.loopBars).toEqual({ from: 0, to: 9 });
  });

  it("never passes the song duration", () => {
    const short = grid({ barCount: 10, barSeconds: 3, duration: 25 });

    expect(applyLoopBars(0, 9, short)?.loopEnd).toBe(25);
  });

  it("selects nothing without a grid", () => {
    expect(applyLoopBars(0, 1, grid({ barCount: 0 }))).toBeNull();
    expect(applyLoopBars(0, 1, grid({ barSeconds: 0 }))).toBeNull();
  });
});

describe("applyWholeSongLoop", () => {
  it("drops the selection and covers the song", () => {
    expect(applyWholeSongLoop(42.5)).toEqual({
      loopBars: null,
      loopStart: 0,
      loopEnd: 42.5,
    });
  });

  it("never goes negative", () => {
    expect(applyWholeSongLoop(Number.NaN).loopEnd).toBe(0);
    expect(applyWholeSongLoop(-3).loopEnd).toBe(0);
  });
});

describe("loopRangeLabel", () => {
  it("has no numbers for the whole song", () => {
    expect(loopRangeLabel(null)).toBeNull();
  });

  it("numbers the bars as the ruler shows them", () => {
    expect(loopRangeLabel({ from: 2, to: 2 })).toEqual({ first: 3, last: 3 });
    expect(loopRangeLabel({ from: 0, to: 4 })).toEqual({ first: 1, last: 5 });
  });
});

describe("activeBarAt", () => {
  it("finds the bar under the playhead", () => {
    expect(activeBarAt(3, 10, 0)).toBe(0);
    expect(activeBarAt(3, 10, 2.99)).toBe(0);
    expect(activeBarAt(3, 10, 3)).toBe(1);
    expect(activeBarAt(3, 10, 29.5)).toBe(9);
  });

  it("stays on the grid outside the song", () => {
    expect(activeBarAt(3, 10, -5)).toBe(0);
    expect(activeBarAt(3, 10, 500)).toBe(9);
    expect(activeBarAt(3, 10, Number.NaN)).toBe(0);
  });
});

// Speed ramp (`frontend/src/trainer/model/ramp.ts`). The arithmetic is the
// trainer's own (25–150 %, step 1–50); the summary text is the page's business
// now, so only numbers are checked here.

import { describe, expect, it } from "vitest";

import {
  SPEED_LEVELS,
  SPEED_MAX,
  SPEED_MIN,
  normalizeRamp,
  rampFromState,
  rampPassesToMax,
  rampSpeedAt,
} from "@/trainer/model/ramp";

describe("normalizeRamp", () => {
  it("keeps the bounds in order", () => {
    const ramp = normalizeRamp({ min: 120, max: 40, step: 10 });

    expect(ramp).toEqual({ min: 40, max: 120, step: 10 });
    expect(ramp.max - ramp.min).toBeGreaterThanOrEqual(ramp.step);
  });

  it("clamps to the speed and step domains", () => {
    expect(normalizeRamp({ min: 400, max: 10, step: 0 })).toEqual({
      min: 25,
      max: 150,
      step: 1,
    });
    expect(normalizeRamp({ min: -100, max: 999, step: 99 })).toEqual({
      min: 25,
      max: 150,
      step: 50,
    });
    expect(normalizeRamp({ min: 0, max: 0, step: -3 })).toEqual({
      min: 25,
      max: 150,
      step: 1,
    });
  });

  it("leaves room for at least one step", () => {
    expect(normalizeRamp({ min: 145, max: 150, step: 10 })).toEqual({
      min: 140,
      max: 150,
      step: 10,
    });
    // The floor wins: the range may not fall below 25 %.
    expect(normalizeRamp({ min: 25, max: 30, step: 50 })).toEqual({
      min: 25,
      max: 30,
      step: 50,
    });
  });

  it("fills a missing or junk value with the default", () => {
    expect(normalizeRamp({})).toEqual({ min: 25, max: 150, step: 1 });
    expect(normalizeRamp({ min: "x", max: undefined, step: Number.NaN })).toEqual({
      min: 25,
      max: 150,
      step: 1,
    });
    expect(normalizeRamp({ min: "60", max: "120", step: "10.4" })).toEqual({
      min: 60,
      max: 120,
      step: 10,
    });
  });
});

describe("rampFromState", () => {
  it("reads the ramp fields of a state object", () => {
    expect(rampFromState({ rampMin: 60, rampMax: 120, rampStep: 10 })).toEqual({
      min: 60,
      max: 120,
      step: 10,
    });
    expect(rampFromState({})).toEqual({ min: 25, max: 150, step: 1 });
  });
});

describe("rampSpeedAt", () => {
  const ramp = { min: 50, max: 100, step: 5 };

  it("starts on the minimum", () => {
    expect(rampSpeedAt(0, ramp)).toBe(0.5);
  });

  it("climbs one step per pass", () => {
    expect(rampSpeedAt(1, ramp)).toBe(0.55);
    expect(rampSpeedAt(3, ramp)).toBe(0.65);
    expect(rampSpeedAt(10, ramp)).toBe(1);
  });

  it("holds the ceiling after the last pass", () => {
    expect(rampSpeedAt(50, ramp)).toBe(1);
    expect(rampSpeedAt(1000, ramp)).toBe(1);
  });

  it("does not go below the minimum", () => {
    expect(rampSpeedAt(-4, ramp)).toBe(0.5);
  });

  it("rounds away float noise", () => {
    // 0.55 + 0.05 === 0.6000000000000001 in binary floating point.
    expect(rampSpeedAt(1, { min: 55, max: 100, step: 5 })).toBe(0.6);
  });
});

describe("speed levels", () => {
  it("lists 25, 30, … 150 %", () => {
    expect(SPEED_MIN).toBe(25);
    expect(SPEED_MAX).toBe(150);
    expect(SPEED_LEVELS).toHaveLength(26);
    expect(SPEED_LEVELS[0]).toBe(25);
    expect(SPEED_LEVELS.at(-1)).toBe(150);
    expect(SPEED_LEVELS.every((level) => level % 5 === 0)).toBe(true);
  });

  it("counts the passes to the ceiling", () => {
    expect(rampPassesToMax({ min: 50, max: 100, step: 5 })).toBe(11);
    expect(rampPassesToMax({ min: 95, max: 100, step: 10 })).toBe(2);
    expect(rampPassesToMax({ min: 100, max: 100, step: 5 })).toBe(1);
  });
});

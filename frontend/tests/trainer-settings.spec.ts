// Trainer settings snapshot (`frontend/src/trainer/model/settings.ts`).
//
// The snapshot comes from the host and may be old, partial or broken: unknown
// fields are dropped, gaps filled with defaults and numbers clamped. Applying a
// snapshot to a live state is the practice store's job, not this module's.

import { describe, expect, it } from "vitest";

import { DEFAULT_SETTINGS, normalizeSettings } from "@/trainer/model/settings";

describe("DEFAULT_SETTINGS", () => {
  it("matches the trainer defaults", () => {
    expect(DEFAULT_SETTINGS).toEqual({
      volume: 72,
      muted: false,
      melodyMuted: false,
      labelMode: "fret",
      speed: 100,
      ramp: { enabled: false, min: 50, max: 100, step: 6 },
      showChords: true,
    });
  });

  it("is returned for a missing snapshot", () => {
    expect(normalizeSettings(null)).toEqual(DEFAULT_SETTINGS);
    expect(normalizeSettings(undefined)).toEqual(DEFAULT_SETTINGS);
    expect(normalizeSettings({})).toEqual(DEFAULT_SETTINGS);
  });
});

describe("normalizeSettings", () => {
  it("keeps a full snapshot", () => {
    const snapshot = {
      volume: 40,
      muted: true,
      melodyMuted: true,
      labelMode: "name" as const,
      speed: 80,
      ramp: { enabled: true, min: 60, max: 120, step: 10 },
      showChords: false,
    };

    expect(normalizeSettings(snapshot)).toEqual(snapshot);
  });

  it("fills a partial snapshot with defaults", () => {
    const partial = normalizeSettings({ volume: 40 });

    expect(partial.volume).toBe(40);
    expect(partial.muted).toBe(false);
    expect(partial.melodyMuted).toBe(false);
    expect(partial.labelMode).toBe("fret");
    expect(partial.speed).toBe(DEFAULT_SETTINGS.speed);
    expect(partial.ramp).toEqual(DEFAULT_SETTINGS.ramp);
    expect(partial.showChords).toBe(true);
  });

  it("completes an old snapshot that knows neither chords nor the rest", () => {
    // An older browser snapshot stores `{ volume, labelMode }`; the rest must
    // come back as the trainer defaults, with the chord badge on.
    expect(normalizeSettings({ volume: 55, labelMode: "name" })).toEqual({
      ...DEFAULT_SETTINGS,
      volume: 55,
      labelMode: "name",
    });
  });

  it("drops unknown fields", () => {
    const normalized = normalizeSettings({
      volume: 50,
      unknownField: "ignored",
      ramp: { enabled: true, extra: 1 },
    });

    expect(normalized).not.toHaveProperty("unknownField");
    expect(normalized.ramp).toEqual({ enabled: true, min: 50, max: 100, step: 6 });
  });

  it("normalizes junk with clamps", () => {
    const junk = normalizeSettings({
      volume: 500,
      muted: "yes",
      melodyMuted: 1,
      showChords: "yes",
      labelMode: "solfa",
      speed: 999,
      ramp: { enabled: true, min: 400, max: 10, step: 0 },
    });

    expect(junk.volume).toBe(100);
    // Only real booleans count.
    expect(junk.muted).toBe(false);
    expect(junk.melodyMuted).toBe(false);
    expect(junk.labelMode).toBe("fret");
    expect(junk.showChords).toBe(true);
    expect(junk.speed).toBe(150);
    expect(junk.ramp).toEqual({ enabled: true, min: 25, max: 150, step: 1 });
  });

  it("clamps the speed to the ramp domain", () => {
    expect(normalizeSettings({ speed: 0 }).speed).toBe(25);
    expect(normalizeSettings({ speed: 25 }).speed).toBe(25);
    expect(normalizeSettings({ speed: -10 }).speed).toBe(25);
    expect(normalizeSettings({ speed: 150 }).speed).toBe(150);
    expect(normalizeSettings({ speed: 200 }).speed).toBe(150);
    expect(normalizeSettings({ speed: 99.6 }).speed).toBe(100);
  });

  it("clamps the volume to 0–100", () => {
    expect(normalizeSettings({ volume: -5 }).volume).toBe(0);
    expect(normalizeSettings({ volume: 0 }).volume).toBe(0);
    expect(normalizeSettings({ volume: 100 }).volume).toBe(100);
    expect(normalizeSettings({ volume: 72.4 }).volume).toBe(72);
  });

  it("falls back for non-numeric values", () => {
    const broken = normalizeSettings({
      volume: "abc",
      speed: null,
      ramp: { min: "x", max: undefined, step: Number.NaN },
    });

    expect(broken.volume).toBe(DEFAULT_SETTINGS.volume);
    expect(broken.speed).toBe(DEFAULT_SETTINGS.speed);
    expect(broken.ramp).toEqual(DEFAULT_SETTINGS.ramp);
  });

  it("ignores a broken ramp object", () => {
    expect(normalizeSettings({ ramp: "fast" }).ramp).toEqual(DEFAULT_SETTINGS.ramp);
    expect(normalizeSettings({ ramp: null }).ramp).toEqual(DEFAULT_SETTINGS.ramp);
  });

  it("accepts only the two label modes", () => {
    expect(normalizeSettings({ labelMode: "name" }).labelMode).toBe("name");
    expect(normalizeSettings({ labelMode: "fret" }).labelMode).toBe("fret");
    expect(normalizeSettings({ labelMode: 42 }).labelMode).toBe("fret");
  });
});

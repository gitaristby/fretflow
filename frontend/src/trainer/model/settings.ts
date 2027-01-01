// The trainer settings snapshot stored in the browser. Normalization only: this
// module does not apply a snapshot to a live state (the practice store does
// that), so it depends on nothing but `ramp.ts`.
//
// Percent values live only on this border; the store state keeps its usual
// units (volume and speed as fractions).

import { normalizeRamp, SPEED_MAX, SPEED_MIN } from "./ramp";

export interface TrainerRampSettings {
  enabled: boolean;
  /** Percent, 25–150. */
  min: number;
  /** Percent, 25–150. */
  max: number;
  /** Percent per pass, 1–50. */
  step: number;
}

/** Full snapshot of the practice session. */
export interface TrainerSettingsReport {
  /** Percent, 0–100. */
  volume: number;
  muted: boolean;
  melodyMuted: boolean;
  labelMode: "fret" | "name";
  /** Percent, 25–150. */
  speed: number;
  ramp: TrainerRampSettings;
  /** Show the current chord marker on the practice stage. */
  showChords: boolean;
}

/**
 * The only settings stored in the browser: the fretboard labels, the master
 * volume and the chord badge. Speed, ramp and mute stay in the practice session
 * and return to the defaults on the next page load.
 */
export interface TrainerSettings {
  /** Percent, 0–100. */
  volume: number;
  labelMode: "fret" | "name";
  showChords: boolean;
}

/** Defaults of the snapshot; the trainer applies them as-is. */
export const DEFAULT_SETTINGS: TrainerSettingsReport = {
  volume: 72,
  muted: false,
  melodyMuted: false,
  labelMode: "fret",
  speed: 100,
  ramp: { enabled: false, min: 50, max: 100, step: 6 },
  showChords: true,
};

function finiteOr(value: unknown, fallback: number): number {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

function percentOr(value: unknown, min: number, max: number, fallback: number): number {
  return Math.max(min, Math.min(max, Math.round(finiteOr(value, fallback))));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/**
 * Full snapshot from a possibly old, partial or broken host value: unknown
 * fields are dropped, gaps filled with defaults and numbers clamped.
 */
export function normalizeSettings(raw: unknown): TrainerSettingsReport {
  const source = isRecord(raw) ? raw : {};
  const rampSource = isRecord(source.ramp) ? source.ramp : {};
  const ramp = normalizeRamp({
    min: finiteOr(rampSource.min, DEFAULT_SETTINGS.ramp.min),
    max: finiteOr(rampSource.max, DEFAULT_SETTINGS.ramp.max),
    step: finiteOr(rampSource.step, DEFAULT_SETTINGS.ramp.step),
  });

  return {
    volume: percentOr(source.volume, 0, 100, DEFAULT_SETTINGS.volume),
    muted: source.muted === true,
    melodyMuted: source.melodyMuted === true,
    labelMode: source.labelMode === "name" ? "name" : "fret",
    speed: percentOr(source.speed, SPEED_MIN, SPEED_MAX, DEFAULT_SETTINGS.speed),
    ramp: {
      enabled: rampSource.enabled === true,
      min: ramp.min,
      max: ramp.max,
      step: ramp.step,
    },
    // Unknown or missing values keep the badge on; only a real false hides it.
    showChords: source.showChords !== false,
  };
}

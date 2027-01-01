// Speed-ramp arithmetic for the "speed trainer" loop: no DOM, no shared state.
//
// The page formats the summary text with its locale
// (`practice.ramp.summary`), so this module only returns the values.

export const SPEED_MIN = 25; // %
export const SPEED_MAX = 150; // %

// Speed select levels: 25, 30, … 150 %.
export const SPEED_LEVELS = Array.from(
  { length: (SPEED_MAX - SPEED_MIN) / 5 + 1 },
  (_, index) => SPEED_MIN + index * 5,
);

/** Ramp bounds and step, in percent; `min <= max - step` always holds. */
export interface Ramp {
  min: number;
  max: number;
  step: number;
}

/** A ramp as stored or received: every field may be missing or junk. */
export interface RampInput {
  min?: unknown;
  max?: unknown;
  step?: unknown;
}

const clamp = (value: number, min: number, max: number): number =>
  Math.max(min, Math.min(max, value));

/** Keep the ramp bounds in order: min <= max - step. */
export function normalizeRamp({ min, max, step }: RampInput): Ramp {
  const s = clamp(Math.round(Number(step) || 1), 1, 50);
  const a = clamp(Math.round(Number(min) || SPEED_MIN), SPEED_MIN, SPEED_MAX);
  const b = clamp(Math.round(Number(max) || SPEED_MAX), SPEED_MIN, SPEED_MAX);
  const lo = Math.min(a, b);
  const hi = Math.max(a, b);

  // Room for at least one step, but never below the speed floor.
  return { min: Math.max(SPEED_MIN, Math.min(lo, hi - s)), max: hi, step: s };
}

/** Ramp config from a state object (or any object with `ramp*` fields). */
export function rampFromState(source: {
  rampMin?: unknown;
  rampMax?: unknown;
  rampStep?: unknown;
}): Ramp {
  return normalizeRamp({
    min: source.rampMin,
    max: source.rampMax,
    step: source.rampStep,
  });
}

/** Speed (fraction) on pass `pass`; the ceiling holds after the max. */
export function rampSpeedAt(pass: number, { min, max, step }: Ramp): number {
  const percent = Math.min(max, min + step * Math.max(0, pass));
  // Round away float noise (0.55 + 0.05 === 0.6000000000000001).
  return Math.round(percent) / 100;
}

/** How many passes until the ceiling (for labels). */
export function rampPassesToMax({ min, max, step }: Ramp): number {
  return Math.max(1, Math.ceil((max - min) / step) + 1);
}

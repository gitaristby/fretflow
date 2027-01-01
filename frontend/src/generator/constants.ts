// Parameter domains come from the generator (`constants.generated.ts` is
// written by `scripts/export_ui_constants.py`). This module adds the UI-side
// limits, the defaults the form rolls and the few helpers it needs.
//
// The server stays the source of truth: the hub whitelist re-validates every
// field, so these lists only shape the controls and catch obvious mistakes
// before a round trip.

import {
  BARS,
  BORROWED,
  BPM_MAX,
  BPM_MIN,
  FORMS,
  INSTRUMENTS,
  INTRO_BARS,
  KEYS,
  MODES,
  N16_PER_BAR,
  OUTRO_BARS,
  SEED_MAX,
  SEED_MIN,
} from "./constants.generated";

export {
  BARS,
  BORROWED,
  BPM_MAX,
  BPM_MIN,
  FORMS,
  INSTRUMENTS,
  INTRO_BARS,
  KEYS,
  MODES,
  N16_PER_BAR,
  OUTRO_BARS,
  SEED_MAX,
  SEED_MIN,
  STRINGS,
} from "./constants.generated";

export type Key = (typeof KEYS)[number];
export type Mode = (typeof MODES)[number];
export type Form = (typeof FORMS)[number];
export type Borrowed = (typeof BORROWED)[number];
export type InstrumentKey = (typeof INSTRUMENTS)[number];

export const LIMITS = {
  bpmMin: BPM_MIN,
  bpmMax: BPM_MAX,
  // `seed` is a bigint in the form: `Number` is only exact up to 2^53-1 and
  // the generator accepts the whole signed 64-bit range.
  seedMin: SEED_MIN,
  seedMax: SEED_MAX,
  barsMin: BARS[0],
  barsMax: BARS[BARS.length - 1],
  n16PerBar: N16_PER_BAR,
  // Range of the tempo rolled for a fresh random sketch.
  randomBpmMin: 80,
  randomBpmMax: 120,
} as const;

// Rolls of a fresh sketch: the plain settings dominate, the coloured ones stay
// rare. Weights are integers out of 100 so the roll cannot drift with float
// rounding.
export const RANDOM_BORROWED: readonly (readonly [Borrowed, number])[] = [
  ["off", 60],
  ["auto", 40],
];

/** `auto` keeps `n16` at `null`; the other bands roll an explicit density. */
export type DensityBand = "auto" | "low" | "high";

export const RANDOM_DENSITY: readonly (readonly [DensityBand, number])[] = [
  ["auto", 60],
  ["low", 25],
  ["high", 15],
];

// Upper bound of the `low` density band as a share of `maxN16()`.
export const RANDOM_N16_LOW_SHARE = 0.6;

// `strings` is the lower bound of the melody (the open pitch of that string),
// but a tab may put the same pitch on one or two thicker strings: the hub picks
// the position that keeps the hand in place. The option therefore shows the
// span the melody can be laid out on, not a count — the number sent to the hub
// stays plain. The pairs are digits only, so they stay out of the locales.
const STRINGS_SPAN: Record<number, number> = { 2: 4, 3: 5, 4: 5, 5: 6 };

/** `4` -> `"4–5"`: the strings the melody may be laid out on. */
export function stringsLabel(value: string | number): string {
  const first = Number(value);
  const last = STRINGS_SPAN[first];
  return last === undefined ? String(value) : `${first}–${last}`;
}

/**
 * Reads a domain value out of an `<input>`/`<select>` string.
 * Returns `null` for anything the contract does not accept.
 */
export function asOption<T extends string | number>(
  domain: readonly T[],
  value: string,
): T | null {
  for (const option of domain) {
    if (String(option) === value) return option;
  }
  return null;
}

/** `core.form_fits(form, bars // 8)`: the same table as the generator core. */
export function formAllowed(form: Form, bars: number): boolean {
  switch (form) {
    case "ab":
      return bars === 16;
    case "aaba":
    case "abab":
    case "aabc":
    case "aaba'":
      return bars >= 32 && bars % 32 === 0;
    case "aa'b":
    case "head_solo":
    case "aab":
      return bars >= 24 && bars % 24 === 0;
    case "abcd":
      return bars >= 32 && bars % 32 === 0;
    case "rondo":
      return bars >= 40 && bars % 40 === 0;
    default:
      return true;
  }
}

/**
 * Concrete forms that fit these bars. `auto` is never a choice here: the form
 * resolves it into one of these values before the hub sees the parameters.
 * "aa" always fits, so the list is never empty.
 */
export function formsFor(bars: number): Form[] {
  return FORMS.filter((form) => form !== "auto" && formAllowed(form, bars));
}

/** Compatible wrapper: AABA needs a whole four-section group. */
export function aabaAllowed(bars: number): boolean {
  return formAllowed("aaba", bars);
}

/** The generator frames the main form with an intro and an outro. */
export function totalBarsFor(bars: number): number {
  return INTRO_BARS + bars + OUTRO_BARS;
}

export function trackSeconds(bars: number, bpm: number): number {
  return (totalBarsFor(bars) * 4 * 60) / bpm;
}

export function formatDuration(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
  const minutes = Math.floor(safe / 60);
  const rest = Math.round(safe % 60);
  return `${minutes}:${rest.toString().padStart(2, "0")}`;
}

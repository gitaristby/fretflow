// Form state of the generator UI. Everything here is plain data plus pure
// functions: the UI lives in `GeneratorView.vue` and its `useGeneratorForm` composable.
//
// The parameters mirror `POST /api/tracks` in the hub — the form validates them only for UX,
// the hub whitelist remains the source of truth.

import {
  BARS,
  BORROWED,
  FORMS,
  INSTRUMENTS,
  KEYS,
  LIMITS,
  MODES,
  RANDOM_BORROWED,
  RANDOM_DENSITY,
  RANDOM_N16_LOW_SHARE,
  STRINGS,
  formAllowed,
  formsFor,
  asOption,
  type Borrowed,
  type DensityBand,
  type Form,
  type InstrumentKey,
  type Key,
  type Mode,
} from "./constants";

export interface GeneratorParams {
  bpm: number;
  key: Key;
  mode: Mode;
  form: Form;
  bars: number;
  strings: number;
  borrowed: Borrowed;
  n16: number | null;
  extra_instruments: InstrumentKey[];
  seed: bigint;
}

/**
 * Wire payload of `submit`: the seed leaves as a decimal string because JSON
 * has no bigint and the hub stores the value in a 64-bit column.
 */
export interface WireParams
  extends Omit<GeneratorParams, "seed" | "extra_instruments"> {
  seed: string;
  extra_instruments: string[] | null;
}

/** Prefill parameters (route query): the seed is already a decimal string. */
export type PrefillParams = Partial<
  Omit<GeneratorParams, "seed" | "extra_instruments">
> & {
  seed?: string;
  extra_instruments?: string[] | null;
};

export interface FormState {
  params: GeneratorParams;
  /** `true` keeps `n16` at `null` (the generator picks the density). */
  densityAuto: boolean;
  /** `true` sends `extra_instruments: null` (the generator picks 2-4). */
  extraInstrumentsAuto: boolean;
  /** Raw text of the seed field: it may be invalid while the user types. */
  seedText: string;
}

/** A translation key plus the values its placeholders need. */
export interface Message {
  key: string;
  vars?: Record<string, number | string | bigint>;
}

type Random = () => number;

function randomInt(random: Random, min: number, max: number): number {
  return Math.floor(random() * (max - min + 1)) + min;
}

function pick<T>(random: Random, list: readonly T[]): T {
  return list[randomInt(random, 0, list.length - 1)] as T;
}

/** Picks a value by integer weights; the last entry catches `random() === 1`. */
function pickWeighted<T>(
  random: Random,
  options: readonly (readonly [T, number])[],
): T {
  const total = options.reduce((sum, [, weight]) => sum + weight, 0);
  let shot = Math.floor(random() * total);
  for (const [value, weight] of options) {
    if (shot < weight) return value;
    shot -= weight;
  }
  return options[options.length - 1]![0];
}

/**
 * `Number` cannot hold the whole seed range, so four 16-bit chunks are drawn
 * and the result is mapped into `[min, max]`.
 */
function randomBigInt(random: Random, min: bigint, max: bigint): bigint {
  const span = max - min + 1n;
  let value = 0n;
  for (let chunk = 0; chunk < 4; chunk += 1) {
    value = (value << 16n) | BigInt(Math.floor(random() * 0x10000));
  }
  return min + (value % span);
}

/** Digits of the largest seed: the roll picks a length first, then a value. */
const SEED_DIGITS = String(LIMITS.seedMax).length;

/**
 * A seed with the digit count rolled first: 1..19 digits are equally likely.
 * A uniform draw over the whole 64-bit domain would be 19 digits ~89% of the
 * time, which reads as "the field is always at its maximum".
 */
export function rollSeed(random: Random = Math.random): bigint {
  const digits = randomInt(random, 1, SEED_DIGITS);
  const min = digits === 1 ? LIMITS.seedMin : 10n ** BigInt(digits - 1);
  const max =
    digits === SEED_DIGITS ? LIMITS.seedMax : 10n ** BigInt(digits) - 1n;
  return randomBigInt(random, min, max);
}

/** A typed seed, or `null` when the text is not a seed the hub would accept. */
export function parseSeed(text: string): bigint | null {
  if (!/^\d{1,19}$/.test(text)) return null;
  const seed = BigInt(text);
  if (seed < LIMITS.seedMin || seed > LIMITS.seedMax) return null;
  return seed;
}

/**
 * Writes the raw field text. A valid value also updates the parsed seed, so a
 * partially typed field never loses the last good value.
 */
export function setSeedText(state: FormState, text: string): void {
  state.seedText = text;
  const seed = parseSeed(text);
  if (seed !== null) state.params.seed = seed;
}

/** Highest density the generator accepts for these bars (`n16 <= 4 × bars`). */
export function maxN16(params: Pick<GeneratorParams, "bars">): number {
  return params.bars * LIMITS.n16PerBar;
}

/**
 * A fresh sketch for every visit: seed, tempo, key, borrowed chords and the
 * rest are rolled. Density stays on "auto" more often than not, and the
 * explicit values it does roll split into a low and a high band of the cap.
 */
export function createRandomForm(random: Random = Math.random): FormState {
  const bars = pick(random, BARS);
  // Mirrors the backend rule: a form only offers the bar counts it fits, and
  // `auto` is not rolled — the window shows a concrete form instead.
  const forms = formsFor(bars);
  const mode = pick(random, MODES);
  const seed = rollSeed(random);
  const density = pickWeighted(random, RANDOM_DENSITY);
  const densityAuto = density === "auto";

  return {
    params: {
      bpm: randomInt(random, LIMITS.randomBpmMin, LIMITS.randomBpmMax),
      key: pick(random, KEYS),
      mode,
      form: pick(random, forms),
      bars,
      strings: pick(random, STRINGS),
      borrowed: pickWeighted(random, RANDOM_BORROWED),
      n16: densityAuto ? null : rollDensity(random, bars, density),
      extra_instruments: [],
      seed,
    },
    densityAuto,
    extraInstrumentsAuto: true,
    seedText: seed.toString(),
  };
}

/**
 * Explicit 16th density for a rolled band: `low` stays below
 * `RANDOM_N16_LOW_SHARE` of the cap, `high` above it. The boundary value
 * belongs to the low band, so both ranges keep the same chance per value.
 */
function rollDensity(random: Random, bars: number, band: DensityBand): number {
  const cap = maxN16({ bars });
  const split = Math.floor(cap * RANDOM_N16_LOW_SHARE);
  return band === "low"
    ? randomInt(random, 0, split)
    : randomInt(random, split + 1, cap);
}

/** Keeps the dependent fields valid after the bar count changed. */
export function applyBars(
  state: FormState,
  bars: number,
  random: Random = Math.random,
): void {
  state.params.bars = bars;
  if (!formAllowed(state.params.form, bars)) {
    // The form no longer fits: the window picks a fitting one instead of
    // falling back to `auto`, which would defer the choice to the generator.
    state.params.form = pick(random, formsFor(bars));
  }
  if (!state.densityAuto && state.params.n16 !== null) {
    state.params.n16 = Math.min(state.params.n16, maxN16(state.params));
  }
}

/**
 * Turns the `auto` placeholders into concrete values: a form that fits the bar
 * count and one of the rolled grooves. The window picks, the hub stores what it
 * sees, so the track card never shows "auto" as an unresolved choice.
 */
export function resolveAuto(
  state: FormState,
  random: Random = Math.random,
): void {
  if (state.params.form === "auto") {
    state.params.form = pick(random, formsFor(state.params.bars));
  }
}

export function applyMode(state: FormState, mode: Mode): void {
  state.params.mode = mode;
}

export function setDensityAuto(state: FormState, auto: boolean): void {
  state.densityAuto = auto;
  if (auto) {
    state.params.n16 = null;
    return;
  }
  if (state.params.n16 === null) {
    state.params.n16 = Math.min(state.params.bars * 2, maxN16(state.params));
  }
}

/** Clamps typed input into the range the generator accepts. */
export function setDensityValue(state: FormState, raw: number): void {
  const parsed = Number.isFinite(raw) ? Math.round(raw) : 0;
  state.params.n16 = Math.min(Math.max(parsed, 0), maxN16(state.params));
}

export function setExtraInstrumentsAuto(
  state: FormState,
  auto: boolean,
): void {
  state.extraInstrumentsAuto = auto;
}

/** Adds or removes one pool key; the list stays in canonical pool order. */
export function toggleExtraInstrument(
  state: FormState,
  key: InstrumentKey,
  checked: boolean,
): void {
  const chosen = new Set(state.params.extra_instruments);
  if (checked) chosen.add(key);
  else chosen.delete(key);
  state.params.extra_instruments = INSTRUMENTS.filter((item) =>
    chosen.has(item),
  );
}

/** The payload of `submit`: numbers stay numbers, the seed is a string. */
export function payloadOf(state: FormState): WireParams {
  return {
    ...state.params,
    bpm: Math.round(state.params.bpm),
    seed: state.params.seed.toString(),
    n16: state.densityAuto ? null : state.params.n16,
    extra_instruments: state.extraInstrumentsAuto
      ? null
      : [...state.params.extra_instruments],
  };
}

/**
 * Applies the settings of an existing track (the prefill link).
 *
 * The payload is partial: fields this build no longer knows, or values that
 * left their domain, keep what the form already shows. Every field is applied
 * on its own, so one bad value never drops the rest of the track.
 */
export function applyPrefill(state: FormState, raw: unknown): void {
  if (typeof raw !== "object" || raw === null) return;
  const params = raw as Record<string, unknown>;

  const bars = optionOf(BARS, params.bars);
  if (bars !== null) applyBars(state, bars);

  const form = optionOf(FORMS, params.form);
  if (form && formAllowed(form, state.params.bars)) {
    state.params.form = form;
  }

  const mode = optionOf(MODES, params.mode);
  if (mode) applyMode(state, mode);

  const borrowed = optionOf(BORROWED, params.borrowed);
  if (borrowed) state.params.borrowed = borrowed;
  // An unknown or retired value (there is no `always` any more) leaves the
  // checkbox as the form already shows it.

  // `n16: null` (or no `n16` at all) means the track used automatic density.
  if (params.n16 === null || params.n16 === undefined) {
    setDensityAuto(state, true);
  } else if (Number.isInteger(params.n16)) {
    setDensityAuto(state, false);
    setDensityValue(state, params.n16 as number);
  }

  if (params.extra_instruments === null || params.extra_instruments === undefined) {
    setExtraInstrumentsAuto(state, true);
  } else if (Array.isArray(params.extra_instruments)) {
    setExtraInstrumentsAuto(state, false);
    const picked = new Set(
      params.extra_instruments.filter((item): item is InstrumentKey =>
        INSTRUMENTS.includes(item as InstrumentKey),
      ),
    );
    state.params.extra_instruments = INSTRUMENTS.filter((item) =>
      picked.has(item),
    );
  }

  const key = optionOf(KEYS, params.key);
  if (key) state.params.key = key;
  const strings = optionOf(STRINGS, params.strings);
  if (strings !== null) state.params.strings = strings;

  const bpm = params.bpm;
  if (
    Number.isInteger(bpm) &&
    (bpm as number) >= LIMITS.bpmMin &&
    (bpm as number) <= LIMITS.bpmMax
  ) {
    state.params.bpm = bpm as number;
  }
  // The seed arrives as a decimal string: a JSON number could not carry the
  // whole signed 64-bit range.
  if (typeof params.seed === "string") {
    const seed = parseSeed(params.seed);
    if (seed !== null) {
      state.params.seed = seed;
      state.seedText = seed.toString();
    }
  }

  // An old track may carry `auto`: the form shows the concrete value it picks.
  resolveAuto(state);
}

/** A domain value out of an untrusted payload; `null` means "keep current". */
function optionOf<T extends string | number>(
  domain: readonly T[],
  value: unknown,
): T | null {
  if (typeof value !== "string" && typeof value !== "number") return null;
  return asOption(domain, String(value));
}

export function validate(state: FormState): Message | null {
  const { bpm, n16, form, bars, borrowed } = state.params;

  if (!Number.isInteger(bpm) || bpm < LIMITS.bpmMin || bpm > LIMITS.bpmMax) {
    return { key: "validation.bpmRange" };
  }
  if (!BORROWED.includes(borrowed)) {
    return { key: "validation.borrowedDomain" };
  }
  if (parseSeed(state.seedText) === null) {
    return {
      key: "validation.seedRange",
      vars: { min: LIMITS.seedMin, max: LIMITS.seedMax },
    };
  }
  if (!state.densityAuto && n16 !== null) {
    if (!Number.isInteger(n16) || n16 < 0 || n16 > maxN16(state.params)) {
      return { key: "validation.n16Range", vars: { max: maxN16(state.params) } };
    }
  }
  if (!formAllowed(form, bars)) {
    return { key: "validation.formFits", vars: { form } };
  }
  return null;
}

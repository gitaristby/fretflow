// Prefill link between a track card and the generator form.
//
// The button carries the generator parameters as route query parameters, never
// a track id: the form stays independent of the hub API and the hub needs no
// extra request, because the card already holds every field.
//
// The canonical form is one compact parameter `?g=<token>` (see `codec.ts`).
// The old field-by-field form (`?bpm=...&key=...`) is still read, so old
// bookmarks and cards keep working. Only the shape of the legacy fields is
// checked here — the form owns the parameter domains (`asOption`, clamps) and
// the backend whitelist stays the source of truth for `submit`. A link from an
// older track therefore cannot break a newer form: a field the form no longer
// knows is simply ignored there.

import type { LocationQuery } from "vue-router";

import type { GeneratedTrack, GeneratorParams } from "@/api/types";

import { decodeParams, encodeParams } from "./codec";

/** Parameters the card puts into the generator URL. */
export type GeneratorPrefill = Partial<GeneratorParams>;

const TEXT_FIELDS = ["key", "mode", "form", "borrowed"] as const;
const INT_FIELDS = ["bpm", "bars", "strings"] as const;
// The seed travels as a decimal string: `Number` is only exact up to 2^53-1
// and the generator accepts the whole signed 64-bit range.
const SEED_FIELDS = ["seed"] as const;

// Shape, not domain: `key=H` or `form=xyz` travel through and the form drops
// them field by field instead of refusing the whole prefill. The apostrophe is
// part of two form names (`aa'b`, `aaba'`), so it has to pass the shape check.
const TEXT_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_#+.'-]{0,31}$/;
const INT_PATTERN = /^\d{1,6}$/;
const SEED_PATTERN = /^\d{1,19}$/;

function first(value: unknown): unknown {
  return Array.isArray(value) ? value[0] : value;
}

function readText(value: unknown): string | null {
  const raw = first(value);
  if (typeof raw !== "string" || !TEXT_PATTERN.test(raw)) return null;
  return raw;
}

function readInt(value: unknown): number | null {
  const raw = first(value);
  if (typeof raw !== "string" || !INT_PATTERN.test(raw)) return null;
  return Number(raw);
}

/** Keeps the decimal string: parsing it to a number would lose precision. */
function readSeed(value: unknown): string | null {
  const raw = first(value);
  if (typeof raw !== "string" || !SEED_PATTERN.test(raw)) return null;
  return raw;
}

/**
 * Legacy field-by-field query, kept as a fallback for cards from older builds
 * and for a track whose fields somehow fall outside the current domains.
 */
function legacyQueryOf(track: GeneratedTrack): Record<string, string> {
  const query: Record<string, string> = {
    bpm: String(Math.round(track.bpm)),
    key: track.key,
    mode: track.mode,
    form: track.form,
    bars: String(track.bars),
    strings: String(track.strings),
    borrowed: track.borrowed,
    extra_instruments: track.extra_instruments_selected?.join(",") ?? "",
    seed: String(track.seed),
  };
  if (track.n16 !== null) query.n16 = String(track.n16);
  return query;
}

/** Query of the "Open in generator" link. */
export function prefillQueryOf(track: GeneratedTrack): Record<string, string> {
  const token = encodeParams({
    bpm: Math.round(track.bpm),
    key: track.key,
    mode: track.mode,
    form: track.form,
    bars: track.bars,
    strings: track.strings,
    borrowed: track.borrowed,
    n16: track.n16,
    extra_instruments: track.extra_instruments_selected,
    seed: track.seed,
  });
  if (token !== null) return { g: token };
  return legacyQueryOf(track);
}

function legacyFromQuery(query: LocationQuery): GeneratorPrefill {
  const prefill: GeneratorPrefill = {};

  for (const field of TEXT_FIELDS) {
    const value = readText(query[field]);
    if (value !== null) prefill[field] = value;
  }
  for (const field of INT_FIELDS) {
    const value = readInt(query[field]);
    if (value !== null) prefill[field] = value;
  }
  for (const field of SEED_FIELDS) {
    const value = readSeed(query[field]);
    if (value !== null) prefill[field] = value;
  }

  // Absent `n16` means "auto"; an explicit value is clamped by the form.
  const n16 = readInt(query.n16);
  if (n16 !== null) prefill.n16 = n16;

  // Empty string is the manual "base only" list, absent keeps "auto";
  // malformed keys are dropped by the form's domain filter.
  const rawExtra = first(query.extra_instruments);
  if (typeof rawExtra === "string") {
    prefill.extra_instruments =
      rawExtra === ""
        ? []
        : rawExtra.split(",").filter((item) => TEXT_PATTERN.test(item));
  }

  return prefill;
}

/**
 * Reads the generator parameters out of the route query: the compact `g` token
 * first, the legacy field-by-field query as a fallback. Unknown keys,
 * malformed tokens and malformed legacy values are dropped: the form keeps its
 * rolled defaults for them.
 */
export function prefillFromQuery(query: LocationQuery): GeneratorPrefill {
  const token = first(query.g);
  if (typeof token === "string") {
    const decoded = decodeParams(token);
    if (decoded !== null) return decoded;
  }
  return legacyFromQuery(query);
}

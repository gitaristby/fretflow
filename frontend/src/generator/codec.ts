// Compact prefill codec for the generator URL (`/generator?g=<token>`).
//
// All ten generator parameters fit into a 120-bit mixed-radix number: the
// domains are small, the seed takes 63 bits and the explicit instrument subset
// is a 15-bit choice (auto + 2^14 subsets). A token is 20 base64url chars of
// data (2-bit format version + 118-bit payload) plus one checksum char (low 6
// bits of CRC-8 over the data). A malformed token therefore fails the checksum
// or the domain checks instead of producing a random form.
//
// Field order and radices depend on the generated domains: a new key or groove
// changes them, so the layout is versioned. Version 1 is current; older
// layouts are not decoded.

import {
  BARS,
  BORROWED,
  FORMS,
  INSTRUMENTS,
  KEYS,
  LIMITS,
  MODES,
  STRINGS,
  formAllowed,
} from "./constants";

/** Generator parameters as they travel in a track/prefill (seed is decimal). */
export type DecodedParams = {
  bpm: number;
  key: string;
  mode: string;
  form: string;
  bars: number;
  strings: number;
  borrowed: string;
  n16: number | null;
  extra_instruments: string[] | null;
  seed: string;
};

export type CodecInput = Omit<DecodedParams, "seed"> & {
  seed: string | bigint;
};

/** Fields in mixed-radix order, lowest digit first. */
export const CODEC_FIELDS = [
  "bpm",
  "key",
  "mode",
  "form",
  "bars",
  "strings",
  "borrowed",
  "n16",
  "extra_instruments",
  "seed",
] as const;

type CodecField = (typeof CODEC_FIELDS)[number];

const RADIX: Record<CodecField, bigint> = {
  bpm: BigInt(LIMITS.bpmMax - LIMITS.bpmMin + 1),
  key: BigInt(KEYS.length),
  mode: BigInt(MODES.length),
  form: BigInt(FORMS.length),
  bars: BigInt(BARS.length),
  strings: BigInt(STRINGS.length),
  borrowed: BigInt(BORROWED.length),
  n16: BigInt(LIMITS.barsMax * LIMITS.n16PerBar + 2),
  extra_instruments: (1n << BigInt(INSTRUMENTS.length)) + 1n,
  seed: LIMITS.seedMax + 1n,
};

const PAYLOAD_RANGE = CODEC_FIELDS.reduce(
  (total, field) => total * RADIX[field],
  1n,
);

const ALPHABET =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
const DATA_LENGTH = 20;
export const TOKEN_LENGTH = DATA_LENGTH + 1;
const VERSION = 1n;
const VERSION_BITS = 2n;

function indexIn(
  domain: readonly (string | number)[],
  value: string | number,
): number {
  return domain.indexOf(value);
}

function parseSeed(raw: string | bigint): bigint | null {
  let seed: bigint;
  if (typeof raw === "bigint") {
    seed = raw;
  } else {
    if (!/^\d{1,19}$/.test(raw)) return null;
    seed = BigInt(raw);
  }
  if (seed < LIMITS.seedMin || seed > LIMITS.seedMax) return null;
  return seed;
}

function instrumentsDigit(value: string[] | null): bigint | null {
  if (value === null) return 0n;
  let mask = 0;
  const seen = new Set<string>();
  for (const key of value) {
    const index = indexIn(INSTRUMENTS, key);
    if (index < 0 || seen.has(key)) return null;
    seen.add(key);
    mask |= 1 << index;
  }
  return BigInt(mask) + 1n;
}

function digitsOf(params: CodecInput): Record<CodecField, bigint> | null {
  const { bpm, key, mode, form, bars, strings, borrowed, n16 } = params;

  if (
    !Number.isInteger(bpm) ||
    bpm < LIMITS.bpmMin ||
    bpm > LIMITS.bpmMax
  ) {
    return null;
  }
  const keyIndex = indexIn(KEYS, key);
  const modeIndex = indexIn(MODES, mode);
  const formIndex = indexIn(FORMS, form);
  const barsIndex = indexIn(BARS, bars);
  const stringsIndex = indexIn(STRINGS, strings);
  const borrowedIndex = indexIn(BORROWED, borrowed);
  if (
    keyIndex < 0 ||
    modeIndex < 0 ||
    formIndex < 0 ||
    barsIndex < 0 ||
    stringsIndex < 0 ||
    borrowedIndex < 0
  ) {
    return null;
  }
  if (!formAllowed(form as (typeof FORMS)[number], bars)) return null;

  if (n16 !== null) {
    if (
      !Number.isInteger(n16) ||
      n16 < 0 ||
      n16 > bars * LIMITS.n16PerBar
    ) {
      return null;
    }
  }

  const extra = instrumentsDigit(params.extra_instruments);
  if (extra === null) return null;

  const seed = parseSeed(params.seed);
  if (seed === null) return null;

  return {
    bpm: BigInt(bpm - LIMITS.bpmMin),
    key: BigInt(keyIndex),
    mode: BigInt(modeIndex),
    form: BigInt(formIndex),
    bars: BigInt(barsIndex),
    strings: BigInt(stringsIndex),
    borrowed: BigInt(borrowedIndex),
    n16: n16 === null ? 0n : BigInt(n16 + 1),
    extra_instruments: extra,
    seed,
  };
}

function crc8(text: string): number {
  let crc = 0;
  for (let i = 0; i < text.length; i += 1) {
    crc ^= text.charCodeAt(i);
    for (let bit = 0; bit < 8; bit += 1) {
      crc = crc & 0x80 ? ((crc << 1) ^ 0x07) & 0xff : (crc << 1) & 0xff;
    }
  }
  return crc;
}

function checksumChar(data: string): string {
  return ALPHABET[crc8(data) & 0x3f]!;
}

/** Packs all generator parameters into one 21-char base64url token. */
export function encodeParams(params: CodecInput): string | null {
  const digits = digitsOf(params);
  if (digits === null) return null;

  let payload = 0n;
  let scale = 1n;
  for (const field of CODEC_FIELDS) {
    payload += digits[field] * scale;
    scale *= RADIX[field];
  }

  let value = (payload << VERSION_BITS) | VERSION;
  let data = "";
  for (let i = 0; i < DATA_LENGTH; i += 1) {
    data = ALPHABET[Number(value & 63n)]! + data;
    value >>= 6n;
  }
  // The payload is bounded by PAYLOAD_RANGE, so this is a layout guard only.
  if (value !== 0n) return null;
  return data + checksumChar(data);
}

function unpackData(data: string): bigint | null {
  let raw = 0n;
  for (const char of data) {
    const digit = ALPHABET.indexOf(char);
    if (digit < 0) return null;
    raw = (raw << 6n) | BigInt(digit);
  }
  return raw;
}

function paramsFromDigits(
  digits: Record<CodecField, bigint>,
  extra: string[] | null,
): DecodedParams | null {
  const bpm = LIMITS.bpmMin + Number(digits.bpm);
  const key = KEYS[Number(digits.key)]!;
  const mode = MODES[Number(digits.mode)]!;
  const form = FORMS[Number(digits.form)]!;
  const bars = BARS[Number(digits.bars)]!;
  const strings = STRINGS[Number(digits.strings)]!;
  const borrowed = BORROWED[Number(digits.borrowed)]!;
  const n16Digit = Number(digits.n16);
  const n16 = n16Digit === 0 ? null : n16Digit - 1;

  if (!formAllowed(form, bars)) return null;
  if (n16 !== null && n16 > bars * LIMITS.n16PerBar) return null;

  return {
    bpm,
    key,
    mode,
    form,
    bars,
    strings,
    borrowed,
    n16,
    extra_instruments: extra,
    seed: digits.seed.toString(),
  };
}

/** Unpacks a token; `null` means the string is malformed or out of domain. */
export function decodeParams(token: string): DecodedParams | null {
  if (typeof token !== "string") return null;
  if (token.length !== TOKEN_LENGTH) return null;
  const data = token.slice(0, DATA_LENGTH);
  if (token[DATA_LENGTH] !== checksumChar(data)) return null;
  const raw = unpackData(data);
  if (raw === null) return null;
  if ((raw & ((1n << VERSION_BITS) - 1n)) !== VERSION) return null;
  const payload = raw >> VERSION_BITS;
  if (payload >= PAYLOAD_RANGE) return null;
  let rest = payload;
  const digits = {} as Record<CodecField, bigint>;
  for (const field of CODEC_FIELDS) {
    digits[field] = rest % RADIX[field];
    rest /= RADIX[field];
  }
  if (rest !== 0n) return null;
  const extraDigit = Number(digits.extra_instruments);
  let extra: string[] | null = null;
  if (extraDigit > 0) {
    const mask = extraDigit - 1;
    if (mask >= 1 << INSTRUMENTS.length) return null;
    extra = INSTRUMENTS.filter((_key, index) => (mask & (1 << index)) !== 0);
  }
  return paramsFromDigits(digits, extra);
}

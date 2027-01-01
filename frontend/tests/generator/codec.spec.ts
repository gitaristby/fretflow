// Compact generator prefill codec: mixed-radix packing of all ten fields into
// one URL token, with domain, version and checksum validation on unpack.

import { describe, expect, it } from "vitest";

import {
  CODEC_FIELDS,
  TOKEN_LENGTH,
  decodeParams,
  encodeParams,
  type DecodedParams,
} from "@/generator/codec";

const DEFAULT: DecodedParams = {
  bpm: 96,
  key: "A",
  mode: "minor",
  form: "aa",
  bars: 8,
  strings: 4,
  borrowed: "off",
  n16: null,
  extra_instruments: null,
  seed: "7",
};

const MAX: DecodedParams = {
  bpm: 160,
  key: "B",
  mode: "mixolydian",
  form: "abcd",
  bars: 64,
  strings: 5,
  borrowed: "auto",
  n16: 256,
  extra_instruments: [
    "piano",
    "steel_guitar",
    "nylon_guitar",
    "clean_guitar",
    "electric_piano",
    "finger_bass",
    "violin",
    "cello",
    "pizzicato",
    "strings",
    "flute",
    "clarinet",
    "tenor_sax",
    "trumpet",
  ],
  seed: "9223372036854775807",
};

const MIN: DecodedParams = {
  bpm: 40,
  key: "C",
  mode: "major",
  form: "auto",
  bars: 8,
  strings: 2,
  borrowed: "off",
  n16: 0,
  extra_instruments: [],
  seed: "0",
};

describe("encodeParams", () => {
  it("produces a fixed 18-char base64url token", () => {
    const token = encodeParams(DEFAULT);

    expect(token).toBe("AAAAAAAAAAAFUIkSkVK59");
    expect(token).toHaveLength(TOKEN_LENGTH);
    expect(token).toMatch(/^[A-Za-z0-9_-]+$/);
  });

  it("round-trips the three instrument modes", () => {
    for (const value of [null, [], ["flute"], ["violin", "flute"]] as Array<
      string[] | null
    >) {
      const token = encodeParams({ ...DEFAULT, extra_instruments: value })!;
      expect(decodeParams(token)!.extra_instruments).toEqual(value);
    }
  });

  it("rejects unknown or repeated instruments", () => {
    expect(
      encodeParams({ ...DEFAULT, extra_instruments: ["drums"] }),
    ).toBeNull();
    expect(
      encodeParams({ ...DEFAULT, extra_instruments: ["flute", "flute"] }),
    ).toBeNull();
  });

  it("covers every generator field", () => {
    expect([...CODEC_FIELDS].sort()).toEqual(
      [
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
      ].sort(),
    );
  });

  it("rejects values outside the form domains", () => {
    const broken: Array<Partial<DecodedParams>> = [
      { bpm: 161 },
      { bpm: 39 },
      { bpm: 96.5 },
      { key: "H" },
      { mode: "polka" },
      { form: "aaba", bars: 8 },
      { bars: 12 },
      { strings: 6 },
      { borrowed: "none" },
      { n16: 33, bars: 8 },
      { n16: -1 },
      { seed: "9223372036854775808" },
      { seed: "-1" },
      { seed: "not-a-seed" },
    ];
    for (const patch of broken) {
      expect(encodeParams({ ...DEFAULT, ...patch }), JSON.stringify(patch)).toBeNull();
    }
  });
});

describe("decodeParams", () => {
  it("round-trips the default sketch", () => {
    expect(decodeParams("AAAAAAAAAAAFUIkSkVK59")).toEqual(DEFAULT);
  });

  it("round-trips boundary values", () => {
    const maxToken = encodeParams(MAX);
    const minToken = encodeParams(MIN);

    expect(maxToken).toBe("AGEuXLNf___________9v");
    expect(minToken).toBe("AAAAAAAAAAAAAAMMaiABT");
    expect(decodeParams(maxToken!)).toEqual(MAX);
    expect(decodeParams(minToken!)).toEqual(MIN);
  });

  it("keeps automatic density distinct from zero", () => {
    const auto = encodeParams(DEFAULT)!;
    const zero = encodeParams({ ...DEFAULT, n16: 0 })!;

    expect(zero).not.toBe(auto);
    expect(decodeParams(auto)!.n16).toBeNull();
    expect(decodeParams(zero)!.n16).toBe(0);
  });

  it("rejects malformed, tampered and wrong-length tokens", () => {
    const token = encodeParams(DEFAULT)!;
    const flipped = `${token.slice(0, -2)}${token.at(-2) === "A" ? "B" : "A"}${token.at(-1)}`;

    expect(decodeParams("")).toBeNull();
    expect(decodeParams(token.slice(0, -1))).toBeNull();
    expect(decodeParams(`${token}A`)).toBeNull();
    expect(decodeParams(`${token.slice(0, -1)}*`)).toBeNull();
    expect(decodeParams(tampered(token))).toBeNull();
    expect(decodeParams(flipped)).toBeNull();
  });
});

function tampered(token: string): string {
  const char = token[0] === "A" ? "B" : "A";
  return `${char}${token.slice(1)}`;
}

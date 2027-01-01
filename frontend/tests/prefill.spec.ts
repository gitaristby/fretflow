// Prefill link between a track card and the generator form.
//
// The compact `g` token is the canonical form; the legacy field-by-field query
// is still read for old bookmarks. Only the shape of the legacy values is
// checked here — the form owns the parameter domains, so a link from an older
// track cannot break a newer form.

import type { LocationQuery } from "vue-router";
import { describe, expect, it } from "vitest";

import { prefillFromQuery, prefillQueryOf } from "@/generator/prefill";

import { generated } from "./fixtures";

function query(values: Record<string, string | string[]>): LocationQuery {
  return values as unknown as LocationQuery;
}

describe("prefillQueryOf", () => {
  it("writes the compact token", () => {
    expect(prefillQueryOf(generated())).toEqual({
      g: "AAAAAAAAAAAFUIkSkVK59",
    });
  });

  it("round-trips every generator parameter", () => {
    const track = generated({ bpm: 96, n16: 16 });
    const prefill = prefillFromQuery(query(prefillQueryOf(track)));

    expect(prefill).toEqual({
      bpm: 96,
      key: "A",
      mode: "minor",
      form: "aa",
      bars: 8,
      strings: 4,
      borrowed: "off",
      seed: "7",
      n16: 16,
      extra_instruments: null,
    });
  });

  it("round-trips manual extra instruments", () => {
    const track = generated({
      extra_instruments: ["flute", "violin"],
      extra_instruments_selected: ["violin", "flute"],
    });
    const prefill = prefillFromQuery(query(prefillQueryOf(track)));
    expect(prefill.extra_instruments).toEqual(["violin", "flute"]);
  });

  it("round-trips the manual base-only selection as an empty list", () => {
    const track = generated({
      extra_instruments: [],
      extra_instruments_selected: [],
    });
    const prefill = prefillFromQuery(query(prefillQueryOf(track)));
    expect(prefill.extra_instruments).toEqual([]);
  });

  it("rounds a fractional tempo", () => {
    const token = prefillQueryOf(generated({ bpm: 96.4 })).g!;
    expect(prefillFromQuery(query({ g: token })).bpm).toBe(96);
  });

  it("round-trips an automatic density as `null`", () => {
    const token = prefillQueryOf(generated({ n16: null })).g!;
    expect(prefillFromQuery(query({ g: token })).n16).toBeNull();
  });

  it("falls back to the legacy query when a track field is out of domain", () => {
    const legacy = prefillQueryOf(generated({ borrowed: "none" }));

    expect(legacy).not.toHaveProperty("g");
    expect(legacy.borrowed).toBe("none");
    expect(legacy.bpm).toBe("96");
  });
});

describe("prefillFromQuery", () => {
  it("reads the compact token and ignores legacy fields next to it", () => {
    const token = prefillQueryOf(generated({ bpm: 100 })).g!;

    expect(
      prefillFromQuery(query({ g: token, bpm: "80", key: "B" })),
    ).toMatchObject({ bpm: 100, key: "A" });
  });

  it("drops a malformed token and falls back to the legacy fields", () => {
    const token = prefillQueryOf(generated()).g!;
    const tampered = `${token.slice(0, -1)}${token.at(-1) === "A" ? "B" : "A"}`;

    expect(prefillFromQuery(query({ g: "broken" }))).toEqual({});
    expect(
      prefillFromQuery(query({ g: tampered, bpm: "90", key: "D" })),
    ).toEqual({ bpm: 90, key: "D" });
  });

  it("reads a complete legacy link", () => {
    expect(
      prefillFromQuery(
        query({
          bpm: "120",
          key: "C#",
          mode: "major",
          form: "aaba",
          bars: "12",
          strings: "6",
          borrowed: "none",
          seed: "42",
          n16: "8",
        }),
      ),
    ).toEqual({
      bpm: 120,
      key: "C#",
      mode: "major",
      form: "aaba",
      bars: 12,
      strings: 6,
      borrowed: "none",
      seed: "42",
      n16: 8,
    });
  });

  it("drops malformed values instead of failing the whole prefill", () => {
    expect(
      prefillFromQuery(
        query({
          bpm: "fast",
          key: "",
          mode: "-",
          form: "aaba'",
          bars: "12x",
          strings: "1.5",
          seed: "12345678901234567890",
          n16: "auto",
        }),
      ),
    ).toEqual({ form: "aaba'" });
  });

  it("keeps form names with an apostrophe", () => {
    expect(prefillFromQuery(query({ form: "aa'b" })).form).toBe("aa'b");
    expect(prefillFromQuery(query({ form: "aaba'" })).form).toBe("aaba'");
  });

  it("reads manual extra instruments from a legacy link", () => {
    expect(
      prefillFromQuery(query({ extra_instruments: "flute,violin" }))
        .extra_instruments,
    ).toEqual(["flute", "violin"]);
    expect(
      prefillFromQuery(query({ extra_instruments: "" })).extra_instruments,
    ).toEqual([]);
  });

  it("keeps a 19-digit seed as a string", () => {
    expect(prefillFromQuery(query({ seed: "9223372036854775807" })).seed).toBe(
      "9223372036854775807",
    );
  });

  it("reads the first value of a repeated parameter", () => {
    expect(
      prefillFromQuery(query({ key: ["D", "E"], bpm: ["80", "90"] })),
    ).toEqual({ key: "D", bpm: 80 });
  });

  it("keeps an absent `n16` absent: the form stays on automatic density", () => {
    const prefill = prefillFromQuery(query({ bpm: "96" }));

    expect(prefill.bpm).toBe(96);
    expect(prefill).not.toHaveProperty("n16");
  });

  it("keeps an explicit `n16`, including zero", () => {
    expect(prefillFromQuery(query({ n16: "0" })).n16).toBe(0);
  });

  it("ignores keys that are not generator parameters", () => {
    expect(
      prefillFromQuery(query({ track: "abc", scope: "catalog" })),
    ).toEqual({});
  });
});

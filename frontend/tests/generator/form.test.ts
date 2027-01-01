// Pure form logic without the DOM: seed parsing, rolling, bars/mode coupling
// and the wire payload. `random` is always injected, so every case is exact.
import { describe, expect, it } from "vitest";

import { LIMITS, formAllowed, formsFor } from "@/generator/constants";
import {
  applyBars,
  applyMode,
  applyPrefill,
  createRandomForm,
  maxN16,
  parseSeed,
  payloadOf,
  resolveAuto,
  rollSeed,
  setDensityAuto,
  setDensityValue,
  setSeedText,
  setExtraInstrumentsAuto,
  toggleExtraInstrument,
  validate,
  type FormState,
} from "@/generator/form";

/** A generator that returns the given values in order, then repeats the last. */
function sequence(...values: number[]): () => number {
  let i = 0;
  return () => values[Math.min(i++, values.length - 1)]!;
}

function state(overrides: Partial<FormState["params"]> = {}): FormState {
  return {
    params: {
      bpm: 96,
      key: "C",
      mode: "major",
      form: "aa",
      bars: 16,
      strings: 4,
      borrowed: "off",
      n16: null,
      extra_instruments: [],
      seed: 1n,
      ...overrides,
    },
    densityAuto: true,
    extraInstrumentsAuto: true,
    seedText: "1",
  };
}

describe("parseSeed", () => {
  it("takes the whole signed 64-bit range", () => {
    expect(parseSeed("0")).toBe(0n);
    expect(parseSeed(String(LIMITS.seedMax))).toBe(LIMITS.seedMax);
  });

  it("rejects decimals, signs, spaces and empty text", () => {
    for (const text of ["-1", "1.5", " 1", "", "0x10", "abc"]) {
      expect(parseSeed(text)).toBeNull();
    }
  });

  it("rejects a 19-digit number past the maximum", () => {
    expect(parseSeed(String(LIMITS.seedMax + 1n))).toBeNull();
  });
});

describe("rollSeed", () => {
  it("is reproducible from the injected random", () => {
    const draw = sequence(0.1, 0.2, 0.3, 0.4);
    expect(rollSeed(draw)).toBe(rollSeed(sequence(0.1, 0.2, 0.3, 0.4)));
  });

  it("stays inside the seed domain", () => {
    const seed = rollSeed(sequence(0.999, 0.999, 0.999, 0.999));
    expect(seed).toBeGreaterThanOrEqual(LIMITS.seedMin);
    expect(seed).toBeLessThanOrEqual(LIMITS.seedMax);
  });

  it("rolls the digit count first, so every length is reachable", () => {
    const digitsMax = String(LIMITS.seedMax).length;
    for (let digits = 1; digits <= digitsMax; digits += 1) {
      // The first draw picks the length: aim at the middle of its band.
      const first = (digits - 0.5) / digitsMax;
      const seed = rollSeed(sequence(first, 0.5, 0.5, 0.5, 0.5));
      expect(seed.toString()).toHaveLength(digits);
      expect(seed).toBeGreaterThanOrEqual(LIMITS.seedMin);
      expect(seed).toBeLessThanOrEqual(LIMITS.seedMax);
    }
  });

  it("keeps short seeds as likely as long ones", () => {
    // One digit per 19 draws: a uniform 64-bit roll would need ~10^18 draws.
    expect(rollSeed(sequence(0, 0, 0, 0, 0))).toBe(0n);
    expect(rollSeed(sequence(0.06, 0.5, 0.5, 0.5, 0.5))).toBeLessThan(100n);
  });
});

describe("density", () => {
  it("caps 16ths at four per bar", () => {
    expect(maxN16({ bars: 32 })).toBe(128);
  });

  it("turns auto off with a sensible value and on with null", () => {
    const form = state();
    setDensityAuto(form, false);
    expect(form.params.n16).toBe(32);
    setDensityAuto(form, true);
    expect(form.params.n16).toBeNull();
  });

  it("clamps typed density into 0..cap", () => {
    const form = state();
    setDensityAuto(form, false);
    setDensityValue(form, 999);
    expect(form.params.n16).toBe(maxN16(form.params));
    setDensityValue(form, -5);
    expect(form.params.n16).toBe(0);
    setDensityValue(form, Number.NaN);
    expect(form.params.n16).toBe(0);
  });
});

describe("bars and form", () => {
  it("keeps the dependent density inside the new cap", () => {
    const form = state({ bars: 64, n16: 200 });
    form.densityAuto = false;
    applyBars(form, 8);
    expect(form.params.n16).toBe(maxN16(form.params));
  });

  it("picks a fitting form when the current one no longer fits", () => {
    const form = state({ bars: 32, form: "aaba" });
    applyBars(form, 8, sequence(0));
    expect(form.params.form).not.toBe("auto");
    expect(formAllowed(form.params.form, 8)).toBe(true);
    applyBars(form, 32, sequence(0));
    expect(formAllowed(form.params.form, 32)).toBe(true);
  });
});

describe("resolveAuto", () => {
  it("turns an auto form into one that fits the bars", () => {
    const form = state({ bars: 16, form: "auto" });
    resolveAuto(form, sequence(0.99));
    expect(form.params.form).not.toBe("auto");
    expect(formsFor(16)).toContain(form.params.form);
  });

  it("leaves concrete values alone", () => {
    const form = state({ form: "aaba", bars: 32 });
    resolveAuto(form, sequence(0));
    expect(form.params.form).toBe("aaba");
  });
});

describe("applyMode", () => {
  it("sets the mode", () => {
    const form = state();
    applyMode(form, "harmonic_minor");
    expect(form.params.mode).toBe("harmonic_minor");
  });
});

describe("createRandomForm", () => {
  it("returns a form the hub would accept", () => {
    for (const shot of [0, 0.25, 0.5, 0.75, 0.999]) {
      const form = createRandomForm(sequence(shot, shot, shot, shot));
      expect(validate(form)).toBeNull();
      expect(parseSeed(form.seedText)).toBe(form.params.seed);
      // The window picks concrete values: `auto` never leaves the form.
      expect(form.params.form).not.toBe("auto");
    }
  });
});

describe("extra instruments", () => {
  it("sends null on auto and the canonical list in manual mode", () => {
    const form = state();
    expect(payloadOf(form).extra_instruments).toBeNull();

    setExtraInstrumentsAuto(form, false);
    expect(payloadOf(form).extra_instruments).toEqual([]);

    toggleExtraInstrument(form, "trumpet", true);
    toggleExtraInstrument(form, "flute", true);
    expect(form.params.extra_instruments).toEqual(["flute", "trumpet"]);
    expect(payloadOf(form).extra_instruments).toEqual(["flute", "trumpet"]);

    toggleExtraInstrument(form, "trumpet", false);
    expect(payloadOf(form).extra_instruments).toEqual(["flute"]);
  });

  it("applies auto and manual selections from a prefill", () => {
    const form = state();
    applyPrefill(form, { extra_instruments: ["violin", "flute", "harp"] });
    expect(form.extraInstrumentsAuto).toBe(false);
    expect(form.params.extra_instruments).toEqual(["violin", "flute"]);

    applyPrefill(form, { extra_instruments: [] });
    expect(form.extraInstrumentsAuto).toBe(false);
    expect(form.params.extra_instruments).toEqual([]);

    applyPrefill(form, { extra_instruments: null });
    expect(form.extraInstrumentsAuto).toBe(true);
    expect(payloadOf(form).extra_instruments).toBeNull();
  });
});

describe("payloadOf", () => {
  it("sends the seed as a decimal string and drops auto density", () => {
    const form = state({ seed: LIMITS.seedMax });
    form.seedText = String(LIMITS.seedMax);
    const payload = payloadOf(form);
    expect(payload.seed).toBe(String(LIMITS.seedMax));
    expect(payload.n16).toBeNull();
    expect(typeof payload.bpm).toBe("number");
  });

  it("rounds a fractional tempo", () => {
    expect(payloadOf(state({ bpm: 96.6 })).bpm).toBe(97);
  });
});

describe("validate", () => {
  it("reports the seed range for text that is not a seed", () => {
    const form = state();
    setSeedText(form, "not-a-seed");
    expect(validate(form)?.key).toBe("validation.seedRange");
  });

  it("reports the tempo range and the borrowed domain", () => {
    expect(validate(state({ bpm: 19 }))?.key).toBe("validation.bpmRange");
    const broken = state();
    // Домен проверяется и для значения, которого нет в типе: так приходит
    // испорченный prefill из хаба.
    broken.params.borrowed = "always" as unknown as typeof broken.params.borrowed;
    expect(validate(broken)?.key).toBe(
      "validation.borrowedDomain",
    );
  });

  it("reports a form that does not fit the bars", () => {
    const form = state({ bars: 16, form: "aaba" });
    expect(validate(form)?.key).toBe("validation.formFits");
  });
});

describe("applyPrefill", () => {
  it("applies known fields and keeps the rest", () => {
    const form = state();
    applyPrefill(form, {
      bars: 32,
      form: "aaba",
      mode: "dorian",
      borrowed: "auto",
      key: "D",
      strings: 5,
      bpm: 84,
      n16: 40,
      seed: "42",
    });
    expect(form.params).toMatchObject({
      bars: 32,
      form: "aaba",
      mode: "dorian",
      borrowed: "auto",
      key: "D",
      strings: 5,
      bpm: 84,
      n16: 40,
    });
    expect(form.params.seed).toBe(42n);
    expect(form.densityAuto).toBe(false);
  });

  it("ignores unknown values instead of dropping the good ones", () => {
    const form = state({ bars: 32, form: "aaba" });
    applyPrefill(form, { form: "nope", key: "H", bpm: 400, foam: true });
    expect(form.params.form).toBe("aaba");
    expect(form.params.key).toBe("C");
    expect(form.params.bpm).toBe(96);
  });

  it("treats a missing n16 as automatic density", () => {
    const form = state({ n16: 24 });
    form.densityAuto = false;
    applyPrefill(form, { seed: "1" });
    expect(form.densityAuto).toBe(true);
    expect(form.params.n16).toBeNull();
  });
});

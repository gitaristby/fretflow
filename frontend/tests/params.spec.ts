// Localized labels of generator codes.
//
// A code is used as an i18n key, but vue-i18n reads `.`, `[` and `'` as path
// syntax: the codes are encoded before the lookup, and an unknown code stays
// visible as itself instead of turning into a broken translation key.

import { describe, expect, it } from "vitest";

import { i18n } from "@/locales";
import { paramLabel, paramPart } from "@/locales/params";

describe("paramPart", () => {
  it("encodes the characters that are special in an i18n key path", () => {
    expect(paramPart("aaba'")).toBe("aaba_prime");
    expect(paramPart("a.b[c]")).toBe(
      "a_dot_b_bracket_c_closing_bracket",
    );
  });

  it("leaves a plain code alone", () => {
    expect(paramPart("minor")).toBe("minor");
    expect(paramPart("C#")).toBe("C#");
  });
});

describe("paramLabel", () => {
  const translate = (key: string): string => `t:${key}`;
  const hasMessage = (key: string): boolean => key === "params.form.aaba_prime";

  it("looks a code up under its encoded key", () => {
    expect(paramLabel(translate, hasMessage, "form", "aaba'")).toBe(
      "t:params.form.aaba_prime",
    );
  });

  it("returns an unknown code as-is", () => {
    expect(paramLabel(translate, hasMessage, "mode", "polka")).toBe("polka");
  });

  it("resolves the encoded key in the real dictionary", () => {
    const t = (key: string): string => String(i18n.global.t(key));
    const te = (key: string): boolean => i18n.global.te(key);

    expect(paramLabel(t, te, "form", "aaba'")).toBe("AABA'");
    // A value this build does not know is not a translation key.
    expect(paramLabel(t, te, "mode", "polka")).toBe("polka");
  });
});

// The card and the catalog filter show `strings` as the span a melody may be
// laid out on: the value is the lowest string, and the hub's fret layout can
// put the same pitch one or two strings lower. The pairs must match the labels
// of the generator form (`web/src/constants.ts`), so they are pinned here.

import { describe, expect, it } from "vitest";

import { stringsLabel } from "@/constants/generator";

describe("stringsLabel", () => {
  it("starts the span at the value's own string", () => {
    expect(stringsLabel(2)).toBe("2–4");
    expect(stringsLabel(3)).toBe("3–5");
    expect(stringsLabel(4)).toBe("4–5");
    expect(stringsLabel(5)).toBe("5–6");
  });

  it("falls back to the bare number for a value it does not know", () => {
    expect(stringsLabel(6)).toBe("6");
  });
});

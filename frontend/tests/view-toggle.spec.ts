// Grid or table: one segment on the catalog and in the library. The pages own
// the choice (`utils/trackView.ts`), the segment only reports it; each page
// remembers its own key, so the catalog and the library do not overwrite each
// other.

import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import ViewToggle from "@/components/ViewToggle.vue";
import { i18n } from "@/locales";
import { readTrackView, saveTrackView } from "@/utils/trackView";

function mountToggle(view: "grid" | "table") {
  return mount(ViewToggle, {
    props: { view },
    global: { plugins: [i18n] },
  });
}

describe("trackView", () => {
  it("defaults to the grid on a device with nothing stored", () => {
    expect(readTrackView("catalog")).toBe("grid");
    expect(readTrackView("library")).toBe("grid");
  });

  it("remembers the choice per page", () => {
    saveTrackView("catalog", "table");

    expect(readTrackView("catalog")).toBe("table");
    expect(readTrackView("library")).toBe("grid");

    saveTrackView("library", "table");
    saveTrackView("catalog", "grid");

    expect(readTrackView("catalog")).toBe("grid");
    expect(readTrackView("library")).toBe("table");
  });

  // Private mode: a blocked storage must not take the page down with it.
  it("falls back to the grid when storage is blocked", () => {
    const blocked = () => {
      throw new Error("storage is blocked");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);

    expect(readTrackView("library")).toBe("grid");
    expect(() => saveTrackView("library", "table")).not.toThrow();
  });
});

describe("ViewToggle", () => {
  it("marks the active view with aria-pressed", () => {
    const buttons = mountToggle("table").findAll("button");

    expect(buttons.map((button) => button.attributes("aria-pressed"))).toEqual(
      ["false", "true"],
    );
  });

  it("emits the other view and stays quiet on the current one", async () => {
    const view = mountToggle("grid");
    const [grid, table] = view.findAll("button");

    await grid.trigger("click");
    expect(view.emitted("update:view")).toBeUndefined();

    await table.trigger("click");
    expect(view.emitted("update:view")).toEqual([["table"]]);
  });
});

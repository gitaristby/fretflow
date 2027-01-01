// Chord voicings popover and its cache store: one diagram at a time with arrows
// switching the voicings, plus loading, empty, error and dismiss states.

import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { nextTick } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { i18n } from "@/locales";

const api = vi.hoisted(() => ({ chords: vi.fn() }));
vi.mock("@/api/client", () => ({ api }));

const { useChordStore } = await import("@/stores/chords");
const PracticeChordPopover = (
  await import("@/components/practice/PracticeChordPopover.vue")
).default;

const AM = [
  { frets: [null, 0, 2, 2, 1, 0], fingers: [null, null, 2, 3, 1, null] },
  { frets: [5, 7, 7, 5, 5, 5], fingers: [1, 3, 4, 1, 1, 1] },
];

let wrapper: ReturnType<typeof mount> | null = null;

async function mountPopover(symbol = "Am") {
  const pinia = createPinia();
  setActivePinia(pinia);
  const mounted = mount(PracticeChordPopover, {
    props: { symbol, anchor: { x: 200, y: 120 } },
    attachTo: document.body,
    global: { plugins: [pinia, i18n] },
  });
  wrapper = mounted;
  for (let i = 0; i < 3; i += 1) await flushPromises();
  return mounted;
}

beforeEach(() => {
  i18n.global.locale.value = "ru";
  api.chords.mockReset();
  api.chords.mockResolvedValue({ Am: AM });
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  document.body.innerHTML = "";
});

describe("chord store", () => {
  it("fetches each symbol once and caches missing symbols as null", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    api.chords.mockResolvedValue({ Am: AM });

    const store = useChordStore();
    await store.load(["Am", "Am", "H13", "C"]);
    expect(api.chords).toHaveBeenCalledTimes(1);
    expect(api.chords).toHaveBeenCalledWith(["Am", "H13", "C"]);
    expect(store.voicingsFor("Am")).toEqual(AM);
    expect(store.voicingsFor("H13")).toBeNull();
    expect(store.voicingsFor("C")).toBeNull();

    await store.load(["Am"]);
    expect(api.chords).toHaveBeenCalledTimes(1);
  });

  it("remembers a failure and retries when asked", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    api.chords.mockRejectedValueOnce(new Error("boom"));

    const store = useChordStore();
    await store.load(["Am"]);
    expect(store.hasFailed("Am")).toBe(true);

    await store.load(["Am"]);
    expect(api.chords).toHaveBeenCalledTimes(1);

    api.chords.mockResolvedValueOnce({ Am: AM });
    await store.load(["Am"], true);
    expect(store.hasFailed("Am")).toBe(false);
    expect(store.voicingsFor("Am")).toEqual(AM);
  });
});

describe("PracticeChordPopover", () => {
  it("draws the diagram and cycles voicings with the arrows", async () => {
    const view = await mountPopover();

    expect(view.get(".chord-popover__symbol").text()).toBe("Am");
    expect(view.findAll(".chord-diagram__dot")).toHaveLength(3);
    expect(view.findAll(".chord-diagram__open")).toHaveLength(2);
    expect(view.findAll(".chord-diagram__muted")).toHaveLength(1);
    expect(view.get(".chord-popover__counter").text()).toBe("1 / 2");

    const next = view.get('button[aria-label="Следующая аппликатура"]');
    const prev = view.get('button[aria-label="Предыдущая аппликатура"]');
    await next.trigger("click");
    expect(view.get(".chord-popover__counter").text()).toBe("2 / 2");
    expect(view.get(".chord-diagram").attributes("aria-label")).toContain(
      "вариант 2 из 2",
    );

    // The carousel wraps around at the ends.
    await next.trigger("click");
    expect(view.get(".chord-popover__counter").text()).toBe("1 / 2");
    await prev.trigger("click");
    expect(view.get(".chord-popover__counter").text()).toBe("2 / 2");
  });

  it("switches voicings with the keyboard arrows", async () => {
    const view = await mountPopover();
    await view.get(".chord-popover").trigger("keydown", { code: "ArrowRight" });
    expect(view.get(".chord-popover__counter").text()).toBe("2 / 2");
    await view.get(".chord-popover").trigger("keydown", { code: "ArrowLeft" });
    expect(view.get(".chord-popover__counter").text()).toBe("1 / 2");
  });

  it("shows a placeholder for a chord without voicings", async () => {
    api.chords.mockResolvedValue({});
    const view = await mountPopover("H13");

    expect(view.find(".chord-diagram").exists()).toBe(false);
    expect(view.get(".chord-popover__state").text()).toBe(
      "Аппликатуры для этого аккорда не найдены",
    );
  });

  it("offers a retry after a failed request", async () => {
    api.chords.mockRejectedValueOnce(new Error("offline"));
    const view = await mountPopover();

    expect(view.get(".chord-popover__state").text()).toContain(
      "Не удалось загрузить аппликатуры",
    );

    api.chords.mockResolvedValueOnce({ Am: AM });
    await view.get(".chord-popover__state button").trigger("click");
    for (let i = 0; i < 3; i += 1) await flushPromises();

    expect(view.find(".chord-diagram").exists()).toBe(true);
  });

  it("closes on Escape and on the close button", async () => {
    const view = await mountPopover();

    window.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Escape", code: "Escape" }),
    );
    await nextTick();
    expect(view.emitted("close")).toHaveLength(1);

    await view.get(".chord-popover__close").trigger("click");
    expect(view.emitted("close")).toHaveLength(2);
  });

  it("closes on an outside pointerdown but keeps clicks on chord chips", async () => {
    const view = await mountPopover();

    const chip = document.createElement("button");
    chip.className = "chord-chip";
    document.body.appendChild(chip);
    chip.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
    expect(view.emitted("close")).toBeUndefined();

    document.body.dispatchEvent(
      new PointerEvent("pointerdown", { bubbles: true }),
    );
    expect(view.emitted("close")).toHaveLength(1);
  });
});

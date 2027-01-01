// Панели практики: линейка тактов, транспорт и попап разгона.
//
// Трек загружается настоящий (`fixtures/trainer-demo.mid`), поэтому у стора
// есть такты и время: клик по линейке двигает плейхед, а не только вызывается
// мок. Звук не стартует: играть в тестах нечего, `AudioContext` в happy-dom нет.

import { mount, flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia, type Pinia } from "pinia";
import { nextTick } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PracticeBarRuler from "@/components/practice/PracticeBarRuler.vue";
import PracticeRampPanel from "@/components/practice/PracticeRampPanel.vue";
import PracticeStage from "@/components/practice/PracticeStage.vue";
import PracticeTransport from "@/components/practice/PracticeTransport.vue";
import { i18n } from "@/locales";
import { generated } from "./fixtures";
import { TITLE_LABELS, demoBytes } from "./trainer-fixtures";

const api = vi.hoisted(() => ({
  midiUrl: vi.fn((id: string) => `/api/tracks/${id}/midi`),
}));

vi.mock("@/api/client", () => ({ api }));

const { usePracticeStore } = await import("@/stores/practice");

let pinia: Pinia;
let wrappers: Array<{ unmount: () => void }> = [];

function mountWith(component: Parameters<typeof mount>[0], options = {}) {
  const wrapper = mount(component, {
    ...options,
    global: { plugins: [pinia, i18n] },
  });
  wrappers.push(wrapper);
  return wrapper;
}

/** Загрузить демо-трек в стор: у линейки появляются настоящие такты. */
async function loadStore() {
  const practice = usePracticeStore();

  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/midi")) return new Response(demoBytes());
      return new Response(JSON.stringify({ tracks: [] }));
    }),
  );

  await practice.load(generated(), { titleLabels: TITLE_LABELS });
  return practice;
}

beforeEach(() => {
  pinia = createPinia();
  setActivePinia(pinia);
  i18n.global.locale.value = "ru";
});

afterEach(() => {
  for (const wrapper of wrappers) wrapper.unmount();
  wrappers = [];
  vi.useRealTimers();
});

describe("PracticeBarRuler", () => {
  it("seeks to the clicked bar", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeBarRuler);
    const cells = wrapper.findAll(".bar-cell");

    expect(cells).toHaveLength(practice.barCount);
    await cells[1].trigger("click");

    expect(practice.time).toBeCloseTo(practice.barSeconds, 5);
  });

  it("highlights the clicked bar while playback is stopped", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeBarRuler);
    const cells = wrapper.findAll(".bar-cell");

    expect(practice.playing).toBe(false);
    await cells[2].trigger("click");

    expect(practice.activeBar).toBe(2);
    expect(cells[2].classes()).toContain("is-active");
    expect(cells[0].classes()).not.toContain("is-active");
  });

  it("closes an A–B range after the start bar was armed", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeBarRuler);
    const cells = wrapper.findAll(".bar-cell");

    // Keyboard activation (`detail === 0`) arms the anchor for Shift+Enter.
    await cells[0].trigger("click");
    await cells[2].trigger("click", { shiftKey: true });

    expect(practice.loopBars).toEqual({ from: 0, to: 2 });
  });

  it("turns the same bar twice into a one-bar repeat", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeBarRuler);
    const cells = wrapper.findAll(".bar-cell");

    await cells[1].trigger("click", { shiftKey: true });
    await cells[1].trigger("click", { shiftKey: true });

    expect(practice.loopBars).toEqual({ from: 1, to: 1 });
  });

  it("drops the range on a plain click", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeBarRuler);
    const cells = wrapper.findAll(".bar-cell");

    await cells[0].trigger("click");
    await cells[3].trigger("click", { shiftKey: true });
    expect(practice.loopBars).toEqual({ from: 0, to: 3 });

    await cells[1].trigger("click");
    expect(practice.loopBars).toBeNull();
  });
});

describe("PracticeStage", () => {
  it("advances the transport on animation frames while playing", async () => {
    const practice = await loadStore();

    // The global frame loop is stubbed by `setup.ts`; this test needs to run
    // the callback itself, so it installs its own counter.
    const raf = vi.fn((_callback: FrameRequestCallback) => 1);
    vi.stubGlobal("requestAnimationFrame", raf);
    vi.stubGlobal("cancelAnimationFrame", vi.fn());

    mountWith(PracticeStage);
    const frame = vi.spyOn(practice, "frame");

    practice.playing = true;
    await nextTick();

    expect(raf).toHaveBeenCalled();
    // One frame advances the clock; without this call playback stops after the
    // first lookahead of the synth.
    (raf.mock.calls[0][0] as FrameRequestCallback)(0);
    expect(frame).toHaveBeenCalledTimes(1);
  });
});

describe("PracticeTransport", () => {
  it("drives the store and marks the pressed state", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeTransport);

    const mute = wrapper.get(".mute-btn");
    expect(mute.attributes("aria-pressed")).toBe("false");
    await mute.trigger("click");
    expect(practice.muted).toBe(true);
    expect(mute.attributes("aria-pressed")).toBe("true");

    const loop = wrapper.get(".loop-btn");
    await loop.trigger("click");
    expect(practice.loop).toBe(true);
    expect(loop.attributes("aria-pressed")).toBe("true");
  });

  it("rewords its buttons when the locale changes", async () => {
    await loadStore();
    const wrapper = mountWith(PracticeTransport);

    expect(wrapper.get(".play-btn").attributes("title")).toBe("Играть (Space)");

    i18n.global.locale.value = "en";
    await nextTick();
    expect(wrapper.get(".play-btn").attributes("title")).toBe("Play (Space)");
  });

  it("closes the ramp popover on Escape", async () => {
    await loadStore();
    const wrapper = mountWith(PracticeTransport);
    const toggle = wrapper.get('button[aria-controls="practice-ramp-panel"]');

    await toggle.trigger("click");
    expect(wrapper.get("#practice-ramp-panel").attributes("hidden")).toBeUndefined();

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape" }));
    await nextTick();

    expect(wrapper.get("#practice-ramp-panel").attributes("hidden")).toBeDefined();
  });

  it("closes the ramp popover on an outside click and swallows that click", async () => {
    await loadStore();
    const wrapper = mountWith(PracticeTransport, { attachTo: document.body });
    const toggle = wrapper.get('button[aria-controls="practice-ramp-panel"]');
    const outside = document.createElement("button");
    const onClick = vi.fn();
    outside.addEventListener("click", onClick);
    document.body.append(outside);

    await toggle.trigger("click");
    outside.dispatchEvent(new Event("pointerdown", { bubbles: true, cancelable: true }));
    outside.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    await nextTick();

    expect(wrapper.get("#practice-ramp-panel").attributes("hidden")).toBeDefined();
    expect(onClick).not.toHaveBeenCalled();
    outside.remove();
  });

  it("sets the metronome mode from the settings drawer", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeTransport);
    const select = wrapper.get(".metronome-select");

    await select.setValue("sound-pulse");
    expect(practice.metronomeMode).toBe("sound-pulse");

    await select.setValue("sound");
    expect(practice.metronomeMode).toBe("sound");

    await select.setValue("off");
    expect(practice.metronomeMode).toBe("off");
  });

  it("disables the visual pulse when reduced motion is on", async () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({
        matches: true,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );
    const practice = await loadStore();
    practice.setMetronomeMode("sound-pulse");

    const wrapper = mountWith(PracticeTransport);
    await nextTick();

    expect(
      wrapper.get('option[value="sound-pulse"]').attributes("disabled"),
    ).toBeDefined();
    expect(practice.metronomeMode).toBe("sound");
  });
});

describe("PracticeRampPanel", () => {
  it("normalizes the bounds in place", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeRampPanel, {
      props: { open: true },
      attachTo: document.body,
    });

    const [minRange] = wrapper.findAll('.ramp-field input[type="range"]');
    await minRange.setValue("140");

    expect(practice.ramp.min).toBeLessThanOrEqual(
      practice.ramp.max - practice.ramp.step,
    );
  });

  it("returns to the first pass on reset", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeRampPanel, {
      props: { open: true },
      attachTo: document.body,
    });

    practice.setRampRange({ min: 60, max: 120 });
    // Turning the ramp on starts the repeat and drops the speed to the minimum.
    practice.setRampEnabled(true);
    practice.rampPass = 3;
    await flushPromises();

    await wrapper.get(".ramp-reset").trigger("click");

    expect(practice.rampPass).toBe(0);
    expect(Math.round(practice.speed * 100)).toBe(practice.ramp.min);
  });
});

describe("PracticeStage speed flash", () => {
  it("shows the ramp speed on a new pass and hides it after 0.9 s", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeStage, { attachTo: document.body });
    vi.useFakeTimers();

    practice.setRampEnabled(true);
    await nextTick();

    const expectedBpm = Math.round((practice.song!.bpm * practice.ramp.min) / 100);
    expect(wrapper.get(".speed-flash").text()).toBe(
      `${expectedBpm} BPM (${practice.ramp.min} %)`,
    );

    vi.advanceTimersByTime(900);
    await nextTick();

    expect(wrapper.find(".speed-flash").exists()).toBe(false);
  });
});

describe("PracticeStage metronome pulse", () => {
  it("lights the right edge strip on a beat only in the visual mode", async () => {
    const practice = await loadStore();
    const wrapper = mountWith(PracticeStage);
    practice.playing = true;

    practice.setMetronomeMode("sound");
    practice.beatPulse += 1;
    await nextTick();
    expect(wrapper.find(".beat-pulse").exists()).toBe(false);

    practice.setMetronomeMode("sound-pulse");
    practice.beatPulse += 1;
    await nextTick();
    expect(wrapper.find(".beat-pulse").exists()).toBe(true);

    practice.setMetronomeMode("sound");
    await nextTick();
    expect(wrapper.find(".beat-pulse").exists()).toBe(false);
  });
});

// Страница практики: трек, сцена, транспорт.
//
// Нативного движка больше нет альтернативы (задача 04): страница не рисует
// iframe, а открывает собственные компоненты с настоящим треком.

import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PracticeView from "@/views/PracticeView.vue";
import { api } from "@/api/client";
import type { ChordVoicing } from "@/api/types";
import { i18n } from "@/locales";
import { generated } from "./fixtures";
import { demoBytes, markerBytes } from "./trainer-fixtures";

const { usePracticeStore } = await import("@/stores/practice");

const Stub = { template: "<div />" };

let wrapper: ReturnType<typeof mount> | null = null;
let requestLog: string[] = [];

async function settle(): Promise<void> {
  for (let i = 0; i < 4; i += 1) await flushPromises();
}

async function mountPage(
  options: {
    midi?: ArrayBuffer;
    chords?: Record<string, ChordVoicing[]>;
  } = {},
) {
  const pinia = createPinia();
  setActivePinia(pinia);
  requestLog = [];

  vi.spyOn(api, "getTrack").mockResolvedValue(generated());

  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      requestLog.push(url);
      if (url.endsWith("/midi")) return new Response(options.midi ?? demoBytes());
      if (url.startsWith("/api/chords")) {
        const query = new URL(url, "http://localhost").searchParams;
        const wanted = query.get("symbols")?.split(",") ?? [];
        const chords: Record<string, ChordVoicing[]> = {};
        for (const symbol of wanted) {
          const entries = options.chords?.[symbol];
          if (entries) chords[symbol] = entries;
        }
        return new Response(JSON.stringify({ chords }));
      }
      return new Response(JSON.stringify({ tracks: [] }));
    }),
  );

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/t/:id/practice", name: "practice", component: Stub },
      { path: "/library", name: "library", component: Stub },
      { path: "/catalog", name: "catalog", component: Stub },
      { path: "/u/:username", name: "profile", component: Stub },
    ],
  });
  await router.push("/t/generated-1/practice");
  await router.isReady();

  const mounted = mount(PracticeView, {
    attachTo: document.body,
    global: { plugins: [pinia, router, i18n] },
  });
  wrapper = mounted;
  await settle();
  return mounted;
}

beforeEach(() => {
  i18n.global.locale.value = "ru";
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  vi.restoreAllMocks();
});

describe("the native practice page", () => {
  it("draws the fretboard instead of an iframe", async () => {
    await mountPage();

    expect(document.querySelector(".practice iframe")).toBeNull();
    expect(document.querySelector(".practice .stage")).not.toBeNull();
    expect(document.querySelector(".practice .transport")).not.toBeNull();
    expect(document.querySelector(".practice .hintbar")).not.toBeNull();
  });

  it("builds the bar ruler from the loaded track", async () => {
    await mountPage();

    const practice = usePracticeStore();
    expect(practice.song).not.toBeNull();
    expect(document.querySelectorAll(".bar-cell").length).toBe(practice.barCount);
  });

  it("seeks when a bar is clicked", async () => {
    await mountPage();

    const practice = usePracticeStore();
    const cells = document.querySelectorAll<HTMLButtonElement>(".bar-cell");
    cells[1]?.click();

    expect(practice.time).toBeCloseTo(practice.barSeconds, 5);
  });

  it("prefetches the song chords and opens voicings from a chord chip", async () => {
    const wrapper = await mountPage({
      midi: markerBytes([
        { ticks: 0, text: "Am" },
        { ticks: 1920, text: "C" },
      ]),
      chords: {
        Am: [
          {
            frets: [null, 0, 2, 2, 1, 0],
            fingers: [null, null, 2, 3, 1, null],
          },
          { frets: [5, 7, 7, 5, 5, 5], fingers: [1, 3, 4, 1, 1, 1] },
        ],
        C: [{ frets: [null, 3, 2, 0, 1, 0], fingers: [null, 3, 2, null, 1, null] }],
      },
    });
    await settle();

    expect(requestLog.some((url) => url.startsWith("/api/chords?"))).toBe(true);
    expect(requestLog.some((url) => url.includes("symbols=Am%2CC"))).toBe(true);

    const chips = document.querySelectorAll<HTMLButtonElement>(
      ".practice .chord-chip",
    );
    expect(chips).toHaveLength(2);
    chips[0].click();
    await settle();

    expect(wrapper.find(".chord-popover").exists()).toBe(true);
    expect(wrapper.find(".chord-diagram").exists()).toBe(true);
    expect(wrapper.get(".chord-popover__counter").text()).toBe("1 / 2");
    // Clicking a chip opens the popover; the stage gesture stays out of it.
    expect(usePracticeStore().playing).toBe(false);
  });
});

// Practice store (`frontend/src/stores/practice.ts`): the session state of the
// practice screen, the snapshot from `stores/trainerSettings.ts` (localStorage)
// and the write of the user-level subset. The audio engine is real but never
// gets a context (happy-dom has no Web Audio), so the tests stop at the
// transport's state.
//
// Only the API client is mocked; the MIDI bytes come from the fixture copy of
// `demo.mid`, the same file the model tests parse.

import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { generated, imported } from "./fixtures";
import { TITLE_LABELS, demoBytes, markerBytes } from "./trainer-fixtures";

const api = vi.hoisted(() => ({
  midiUrl: vi.fn((id: string) => `/api/tracks/${id}/midi`),
}));

vi.mock("@/api/client", () => ({ api }));

const { usePracticeStore } = await import("@/stores/practice");
const { useTrainerSettingsStore, TRAINER_SETTINGS_KEY } = await import(
  "@/stores/trainerSettings"
);
const { useUiStore } = await import("@/stores/ui");

const SAVE_DEBOUNCE_MS = 500;

/** MIDI bytes for `/midi`, an empty reference layout for `/layout`. */
function stubFetch(layout: unknown = { tracks: [] }): void {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/midi")) return new Response(demoBytes());
      if (url.endsWith("/layout")) return new Response(JSON.stringify(layout));
      return new Response("{}", { status: 404 });
    }),
  );
}

/** Replace localStorage with a counting in-memory stub. */
function stubStorage() {
  const data = new Map<string, string>();
  const setItem = vi.fn((key: string, value: string) => {
    data.set(key, String(value));
  });
  vi.stubGlobal("localStorage", {
    getItem: vi.fn((key: string) => data.get(key) ?? null),
    setItem,
    removeItem: vi.fn((key: string) => {
      data.delete(key);
    }),
    clear: vi.fn(() => data.clear()),
  });
  return { setItem, data };
}

beforeEach(() => {
  setActivePinia(createPinia());
  api.midiUrl.mockClear();
  localStorage.clear();
  stubFetch();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("load", () => {
  it("parses the track and applies the stored snapshot afterwards", async () => {
    const settings = useTrainerSettingsStore();
    localStorage.setItem(
      TRAINER_SETTINGS_KEY,
      JSON.stringify({ volume: 40, labelMode: "name" }),
    );
    settings.load();

    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    expect(practice.song).not.toBeNull();
    expect(practice.trackId).toBe("generated-1");
    expect(practice.duration).toBeCloseTo(practice.song!.duration, 9);
    expect(practice.loading).toBe(false);
    expect(practice.error).toBeNull();
    // Labels, volume and the chord badge are the user's; the rest comes from
    // the defaults.
    expect(practice.labelMode).toBe("name");
    expect(practice.volume).toBeCloseTo(0.4, 9);
    expect(practice.showChords).toBe(true);
    expect(practice.speed).toBe(1);
  });

  it("keeps the applied snapshot when the track is loaded again", async () => {
    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.applySettings({
      volume: 55,
      labelMode: "name",
      speed: 80,
      ramp: { enabled: true, min: 50, max: 90, step: 10 },
    });

    await practice.load(generated({ id: "generated-2" }), {
      titleLabels: TITLE_LABELS,
    });

    expect(practice.volume).toBeCloseTo(0.55, 9);
    expect(practice.labelMode).toBe("name");
    expect(practice.speed).toBeCloseTo(0.8, 9);
    expect(practice.rampEnabled).toBe(true);
    expect(practice.ramp).toEqual({ min: 50, max: 90, step: 10 });
  });

  it("reports a failed MIDI request instead of throwing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("nope", { status: 404 })),
    );

    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    expect(practice.error).toBe("midi");
    expect(practice.song).toBeNull();
    expect(practice.loading).toBe(false);
  });

  it("uses the display voice of an imported track", async () => {
    const practice = usePracticeStore();
    await practice.load(imported({ import: { display_index: 2 } }), {
      titleLabels: TITLE_LABELS,
    });

    expect(api.midiUrl).toHaveBeenCalledWith("imported-1");
    expect(practice.song).not.toBeNull();
  });
});

describe("playhead bar", () => {
  it("shows the chord of the marker under the playhead", async () => {
    const midi = markerBytes([
      { ticks: 0, text: "C" },
      { ticks: 960, text: "Am7" },
    ]);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) =>
        String(input).endsWith("/midi")
          ? new Response(midi)
          : new Response(JSON.stringify({ tracks: [] })),
      ),
    );

    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    expect(practice.currentChord).toBe("C");
    practice.seekTo(practice.song!.chords[1].time + 0.01);
    expect(practice.currentChord).toBe("Am7");
    practice.setShowChords(false);
    expect(practice.currentChord).toBeNull();
    practice.setShowChords(true);
    expect(practice.currentChord).toBe("Am7");
  });

  it("follows seeks while playback is stopped", async () => {
    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    expect(practice.activeBar).toBe(0);

    practice.goToBar(2);
    expect(practice.time).toBeCloseTo(2 * practice.barSeconds, 5);
    expect(practice.activeBar).toBe(2);

    practice.seekByBar(-1);
    expect(practice.activeBar).toBe(1);

    practice.seekTo(0);
    expect(practice.activeBar).toBe(0);
  });
});

describe("settings", () => {
  it("writes only the user-level subset, after the debounce", async () => {
    vi.useFakeTimers();
    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.setVolume(30);
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS);

    const stored = JSON.parse(localStorage.getItem(TRAINER_SETTINGS_KEY) ?? "null");
    expect(stored).toEqual({ volume: 30, labelMode: "fret", showChords: true });
    expect(Object.keys(stored).sort()).toEqual([
      "labelMode",
      "showChords",
      "volume",
    ]);
  });

  it("stores the chord badge switch in the browser snapshot", async () => {
    vi.useFakeTimers();
    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.setShowChords(false);
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS);

    expect(JSON.parse(localStorage.getItem(TRAINER_SETTINGS_KEY) ?? "null")).toEqual({
      volume: 72,
      labelMode: "fret",
      showChords: false,
    });
  });

  it("coalesces a burst into one write", async () => {
    vi.useFakeTimers();
    const storage = stubStorage();

    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.setVolume(50);
    await vi.advanceTimersByTimeAsync(200);
    practice.setVolume(51);
    practice.setLabelMode("name");
    await vi.advanceTimersByTimeAsync(200);
    expect(storage.setItem).not.toHaveBeenCalled();
    practice.setVolume(55);
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS);

    expect(storage.setItem).toHaveBeenCalledTimes(1);
    expect(JSON.parse(localStorage.getItem(TRAINER_SETTINGS_KEY) ?? "null")).toEqual({
      volume: 55,
      labelMode: "name",
      showChords: true,
    });
  });

  it("saves a pending write when the page goes away", async () => {
    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.setLabelMode("name");
    // No clock advance: teardown saves the change itself instead of waiting for
    // a debounce that will never fire.
    await practice.flushSettings();

    expect(JSON.parse(localStorage.getItem(TRAINER_SETTINGS_KEY) ?? "null")).toEqual({
      volume: 72,
      labelMode: "name",
      showChords: true,
    });
  });

  it("does not write session-only controls", async () => {
    vi.useFakeTimers();
    const storage = stubStorage();

    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.setMuted(true);
    practice.setMelodyMuted(true);
    practice.changeSpeedFromUser(0.75);
    practice.setLoopBars(0, 1);
    practice.setRampEnabled(true);
    practice.applySettings({ volume: 40, labelMode: "name" });
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS * 2);

    expect(storage.setItem).not.toHaveBeenCalled();
  });

  it("`report` is the full clamped snapshot", () => {
    const practice = usePracticeStore();

    practice.applySettings({
      volume: 500,
      muted: true,
      melodyMuted: true,
      labelMode: "name",
      speed: 300,
      showChords: false,
      ramp: { enabled: true, min: 150, max: 40, step: 100 },
    });

    expect(practice.report()).toEqual({
      volume: 100,
      muted: true,
      melodyMuted: true,
      labelMode: "name",
      speed: 150,
      showChords: false,
      ramp: { enabled: true, min: 40, max: 150, step: 50 },
    });
  });

  it("a failed write leaves the session intact and says so", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("localStorage", {
      getItem: () => null,
      setItem: () => {
        throw new Error("quota");
      },
    });

    const practice = usePracticeStore();
    const ui = useUiStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });

    practice.setVolume(30);
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS);

    expect(practice.volume).toBeCloseTo(0.3, 9);
    expect(practice.error).toBeNull();
    expect(practice.song).not.toBeNull();
    expect(ui.toasts.map((toast) => toast.kind)).toEqual(["error"]);
  });

  it("falls back to defaults when the stored value is broken", async () => {
    localStorage.setItem(TRAINER_SETTINGS_KEY, "{not json");
    const settings = useTrainerSettingsStore();
    settings.load();
    expect(settings.settings).toBeNull();

    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });
    expect(practice.volume).toBeCloseTo(0.72, 9);
    expect(practice.labelMode).toBe("fret");
  });
});

describe("reset", () => {
  it("drops the track and the session controls", async () => {
    const practice = usePracticeStore();
    await practice.load(generated(), { titleLabels: TITLE_LABELS });
    practice.setVolume(30);
    practice.setLabelMode("name");
    practice.applySettings({ speed: 80, ramp: { enabled: true, min: 50, max: 90 } });

    practice.reset();

    expect(practice.song).toBeNull();
    expect(practice.trackId).toBeNull();
    expect(practice.loading).toBe(false);
    expect(practice.time).toBe(0);
    expect(practice.playing).toBe(false);
    expect(practice.speed).toBe(1);
    expect(practice.rampEnabled).toBe(false);
    expect(practice.ramp).toEqual({ min: 50, max: 100, step: 6 });
    expect(practice.volume).toBeCloseTo(0.72, 9);
    expect(practice.labelMode).toBe("fret");
    expect(practice.showChords).toBe(true);
    expect(practice.loop).toBe(false);
  });

  it("ignores a track that arrives after the account changed", async () => {
    let open: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      open = resolve;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        await gate;
        return String(input).endsWith("/midi")
          ? new Response(demoBytes())
          : new Response(JSON.stringify({ tracks: [] }));
      }),
    );

    const practice = usePracticeStore();
    const loading = practice.load(generated(), { titleLabels: TITLE_LABELS });
    practice.reset();
    open();
    await loading;

    expect(practice.song).toBeNull();
    expect(practice.trackId).toBeNull();
  });
});

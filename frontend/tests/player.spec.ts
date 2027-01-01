// The player store: what can be listened to, what a failed start reports and
// how a slow load of the previous card is discarded.
//
// The engine is mocked: a real one needs an AudioContext, a worklet and a bank,
// none of which a test should download. The mock keeps the surface the store
// calls and can hold a `load` open, which is how the generation race is
// reproduced.

import { flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { generated, imported } from "./fixtures";

const fake = vi.hoisted(() => {
  class PlayerError extends Error {
    readonly code: string;

    constructor(code: string) {
      super(code);
      this.name = "PlayerError";
      this.code = code;
    }
  }

  class MidiPlayerEngine {
    static instances: MidiPlayerEngine[] = [];
    static pendingLoads: Array<{
      resolve: () => void;
      reject: (error: Error) => void;
    }> = [];
    /** Resolve `load` at once; a test that holds it open turns this off. */
    static autoResolve = true;

    static reset(): void {
      MidiPlayerEngine.instances = [];
      MidiPlayerEngine.pendingLoads = [];
      MidiPlayerEngine.autoResolve = true;
    }

    currentTime = 0;
    duration = 0;
    finished = false;
    volume = 1;
    rate = 1;
    loop = false;
    loaded: string[] = [];
    played = 0;
    stopped = 0;
    disposed = 0;

    constructor() {
      MidiPlayerEngine.instances.push(this);
    }

    async load(soundfont: string, midi: string): Promise<void> {
      this.loaded.push(`${soundfont} ${midi}`);
      if (MidiPlayerEngine.autoResolve) {
        this.duration = 30;
        return;
      }
      await new Promise<void>((resolve, reject) => {
        MidiPlayerEngine.pendingLoads.push({ resolve, reject });
      });
    }

    play(): void {
      this.played += 1;
      this.finished = false;
    }

    pause(): void {
      this.finished = false;
    }

    stop(): void {
      this.stopped += 1;
    }

    seek(): void {}

    setRate(rate: number): void {
      this.rate = rate;
    }

    setLoop(loop: boolean): void {
      this.loop = loop;
    }

    setVolume(volume: number): void {
      this.volume = volume;
    }

    dispose(): void {
      this.disposed += 1;
    }
  }

  return { PlayerError, MidiPlayerEngine };
});

vi.mock("@/audio/midiPlayer", () => ({
  MidiPlayerEngine: fake.MidiPlayerEngine,
  PlayerError: fake.PlayerError,
}));

// Imported after the mock so the store's dynamic import resolves to the fake.
const { usePlayerStore } = await import("@/stores/player");
// The real registry: a track must silence the other engine of the page.
const { claimSound, registerSoundSource, unregisterSoundSource } = await import(
  "@/audio/exclusive"
);

/** Play a track to the end of the start path (the mocked load resolves at once). */
async function play(track = generated()): Promise<void> {
  const store = usePlayerStore();
  await store.toggle(track);
  await flushPromises();
}

beforeEach(() => {
  setActivePinia(createPinia());
  fake.MidiPlayerEngine.reset();
});

describe("usePlayerStore", () => {
  describe("canPlay", () => {
    it("accepts a generated track with a provisioned bank", () => {
      const store = usePlayerStore();
      expect(store.canPlay(generated({ soundfont_url: "/bank.sf2" }))).toBe(true);
    });

    it("rejects a generated track without a bank", () => {
      const store = usePlayerStore();
      expect(store.canPlay(generated({ soundfont_url: null }))).toBe(false);
    });

    it("accepts an imported track with the full bank", () => {
      const store = usePlayerStore();
      expect(store.canPlay(imported({ soundfont_url: "/full.sf2" }))).toBe(true);
    });

    it("rejects an imported track without a bank", () => {
      const store = usePlayerStore();
      expect(store.canPlay(imported({ soundfont_url: null }))).toBe(false);
    });
  });

  it("reports `bank_failed` instead of starting an unplayable track", async () => {
    const store = usePlayerStore();

    await store.toggle(generated({ soundfont_url: null }));

    expect(store.status).toBe("error");
    expect(store.error).toBe("bank_failed");
    expect(store.activeId).toBeNull();
    expect(fake.MidiPlayerEngine.instances).toHaveLength(0);
  });

  it("plays a playable track and exposes the player state", async () => {
    const store = usePlayerStore();
    const track = generated({ id: "t-1", secs: 25 });

    await play(track);

    expect(store.activeId).toBe("t-1");
    expect(store.activeTrack?.id).toBe("t-1");
    expect(store.status).toBe("playing");
    expect(store.duration).toBe(30); // the engine's duration wins over `secs`
    expect(store.error).toBeNull();
    expect(fake.MidiPlayerEngine.instances[0]?.played).toBe(1);
  });

  it("takes the page's sound from another engine", async () => {
    const other = vi.fn();
    registerSoundSource("groove-preview", other);

    await play();

    // The claim happens on the click, not when the MIDI has landed.
    expect(other).toHaveBeenCalledTimes(1);
    expect(fake.MidiPlayerEngine.instances[0]?.played).toBe(1);

    unregisterSoundSource("groove-preview");
  });

  it("takes the sound back when a paused track is resumed", async () => {
    const store = usePlayerStore();
    const track = generated({ id: "t-1" });
    await play(track);
    await store.toggle(track); // pause

    const other = vi.fn();
    registerSoundSource("groove-preview", other);
    await store.toggle(track); // resume

    expect(other).toHaveBeenCalledTimes(1);
    expect(store.status).toBe("playing");

    unregisterSoundSource("groove-preview");
  });

  it("stops when another engine claims the sound", async () => {
    const store = usePlayerStore();
    await play(generated({ id: "t-1" }));

    claimSound("groove-preview");

    // The dock reads the store: a silent stop would leave it showing a track
    // that no longer plays.
    expect(store.status).toBe("idle");
    expect(store.activeId).toBeNull();
    expect(fake.MidiPlayerEngine.instances[0]?.stopped).toBe(1);
  });

  it("keeps the newest load when an older one answers late", async () => {
    fake.MidiPlayerEngine.autoResolve = false;
    const store = usePlayerStore();
    const first = generated({ id: "first" });
    const second = generated({ id: "second" });

    const startFirst = store.toggle(first);
    await flushPromises();
    const startSecond = store.toggle(second);
    await flushPromises();

    expect(store.activeId).toBe("second");
    expect(store.status).toBe("loading");
    expect(fake.MidiPlayerEngine.pendingLoads).toHaveLength(2);

    // The second card answers first: it owns the player now.
    fake.MidiPlayerEngine.pendingLoads[1]?.resolve();
    await flushPromises();
    expect(store.activeId).toBe("second");
    expect(store.status).toBe("playing");

    // The first answer arrives afterwards and must change nothing.
    fake.MidiPlayerEngine.pendingLoads[0]?.resolve();
    await Promise.all([startFirst, startSecond]);
    await flushPromises();

    expect(store.activeId).toBe("second");
    expect(store.activeTrack?.id).toBe("second");
    expect(store.status).toBe("playing");
  });

  it("`stop` clears the active track and the listen state", async () => {
    const store = usePlayerStore();
    await play(generated({ id: "t-1" }));
    store.setLoop(true);
    store.setMuted(true);
    store.setExpanded(true);

    store.stop();

    expect(store.activeId).toBeNull();
    expect(store.activeTrack).toBeNull();
    expect(store.status).toBe("idle");
    expect(store.time).toBe(0);
    expect(store.duration).toBe(0);
    expect(store.loop).toBe(false);
    expect(store.muted).toBe(false);
    expect(store.expanded).toBe(false);
    expect(store.error).toBeNull();
    expect(fake.MidiPlayerEngine.instances[0]?.stopped).toBe(1);
  });

  it("`dispose` tears the engine down and resets the speed", async () => {
    const store = usePlayerStore();
    await play(generated({ id: "t-1" }));
    store.setRate(1.5);
    const engine = fake.MidiPlayerEngine.instances[0];

    store.dispose();

    expect(engine?.disposed).toBe(1);
    expect(store.activeId).toBeNull();
    expect(store.status).toBe("idle");
    expect(store.time).toBe(0);
    expect(store.duration).toBe(0);
    expect(store.rate).toBe(1);
  });
});

// The catalog player engine (`frontend/src/audio/midiPlayer.ts`).
//
// The synth and the AudioContext are fakes: the point of these tests is that a
// paused or stopped track releases its context (`suspend()`), while play()
// waits for the context to come back before starting the sequencer.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const shared = vi.hoisted(() => ({
  createSynth: vi.fn(),
  loadBank: vi.fn(),
}));

vi.mock("@/audio/soundfont", () => ({
  createSynth: shared.createSynth,
  loadBank: shared.loadBank,
}));

vi.mock("spessasynth_lib", () => {
  class FakeSequencer {
    static instances: FakeSequencer[] = [];

    currentTime = 0;
    duration = 30;
    isFinished = false;
    paused = true;
    loopCount = 0;
    skipToFirstNoteOn = false;
    playbackRate = 1;

    play = vi.fn(() => {
      this.paused = false;
      this.isFinished = false;
    });
    pause = vi.fn(() => {
      this.paused = true;
    });
    loadNewSongList = vi.fn();

    constructor() {
      FakeSequencer.instances.push(this);
    }
  }

  return { Sequencer: FakeSequencer, WorkletSynthesizer: class {} };
});

vi.mock("spessasynth_lib/dist/spessasynth_processor.min.js?url", () => ({
  default: "processor.js",
}));

const { MidiPlayerEngine } = await import("@/audio/midiPlayer");
const { Sequencer: FakeSequencer } = await import("spessasynth_lib");
type FakeSequencerInstance = InstanceType<typeof FakeSequencer> & {
  play: ReturnType<typeof vi.fn>;
  pause: ReturnType<typeof vi.fn>;
  loadNewSongList: ReturnType<typeof vi.fn>;
};

class FakeAudioContext {
  static instances: FakeAudioContext[] = [];

  state: AudioContextState = "running";
  currentTime = 0;
  destination = {};
  audioWorklet = {};

  resume = vi.fn(async () => {
    this.state = "running";
  });
  suspend = vi.fn(async () => {
    this.state = "suspended";
  });
  close = vi.fn(async () => {
    this.state = "closed";
  });

  createGain() {
    return {
      gain: { value: 0 },
      connect: vi.fn(),
    };
  }

  constructor() {
    FakeAudioContext.instances.push(this);
  }
}

/** Let the queued context transitions settle. */
async function settle(): Promise<void> {
  for (let index = 0; index < 5; index += 1) await Promise.resolve();
}

beforeEach(() => {
  FakeAudioContext.instances = [];
  (FakeSequencer as unknown as { instances: FakeSequencerInstance[] }).instances =
    [];
  shared.createSynth.mockReset();
  shared.loadBank.mockReset();
  shared.createSynth.mockResolvedValue({
    stopAll: vi.fn(),
    destroy: vi.fn(),
  });
  shared.loadBank.mockResolvedValue(undefined);
  vi.stubGlobal("AudioContext", FakeAudioContext);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      arrayBuffer: async () => new ArrayBuffer(8),
    })),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("MidiPlayerEngine", () => {
  it("suspends the context on pause and stop, and resumes it before play", async () => {
    const engine = new MidiPlayerEngine();
    await engine.load("/bank.sf2", "/track.mid", "Track");

    const ctx = FakeAudioContext.instances[0];
    const sequencer = (
      FakeSequencer as unknown as { instances: FakeSequencerInstance[] }
    ).instances[0];

    expect(ctx).toBeDefined();
    expect(sequencer).toBeDefined();
    expect(sequencer?.loadNewSongList).toHaveBeenCalledTimes(1);
    expect(ctx?.state).toBe("running");
    sequencer?.pause.mockClear();

    await engine.play();
    expect(sequencer?.play).toHaveBeenCalledTimes(1);

    engine.pause();
    await settle();
    expect(sequencer?.pause).toHaveBeenCalledTimes(1);
    expect(ctx?.state).toBe("suspended");

    await engine.play();
    expect(ctx?.state).toBe("running");
    expect(sequencer?.play).toHaveBeenCalledTimes(2);

    engine.stop();
    await settle();
    expect(ctx?.state).toBe("suspended");
    expect(sequencer?.currentTime).toBe(0);
  });

  it("ends running after a quick pause followed by play", async () => {
    const engine = new MidiPlayerEngine();
    await engine.load("/bank.sf2", "/track.mid", "Track");

    const ctx = FakeAudioContext.instances[0];
    const sequencer = (
      FakeSequencer as unknown as { instances: FakeSequencerInstance[] }
    ).instances[0];

    engine.pause();
    await engine.play();
    await settle();

    expect(ctx?.state).toBe("running");
    expect(sequencer?.paused).toBe(false);
  });

  it("closes the context on dispose without leaving it running", async () => {
    const engine = new MidiPlayerEngine();
    await engine.load("/bank.sf2", "/track.mid", "Track");

    const ctx = FakeAudioContext.instances[0];

    engine.dispose();
    await settle();

    expect(ctx?.close).toHaveBeenCalledTimes(1);
  });
});

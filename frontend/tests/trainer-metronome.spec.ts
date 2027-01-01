// Metronome of the practice screen (`trainer/audio/metronome.ts`): beat
// planning on the song grid, cancellation on reset, loop bound and speed.
//
// The click nodes are fake: the test only counts how many beats fire and when.
// Timers are fake too, so the lookahead schedule is deterministic.

import { afterEach, describe, expect, it, vi } from "vitest";

import { Metronome, normalizeMetronomeMode } from "@/trainer/audio/metronome";

class FakeParam {
  value = 0;
  setValueAtTime = vi.fn();
  exponentialRampToValueAtTime = vi.fn();
}

class FakeNode {
  connect = vi.fn();
}

class FakeOscillator extends FakeNode {
  type = "";
  frequency = new FakeParam();
  start = vi.fn();
  stop = vi.fn();
}

class FakeGain extends FakeNode {
  gain = new FakeParam();
}

class FakeSource extends FakeNode {
  buffer: FakeBuffer | null = null;
  start = vi.fn();
  stop = vi.fn();
}

class FakeFilter extends FakeNode {
  type = "";
  frequency = new FakeParam();
  Q = new FakeParam();
}

interface FakeBuffer {
  sampleRate: number;
  getChannelData: () => Float32Array;
}

class FakeContext {
  currentTime = 0;
  sampleRate = 48000;
  oscillators: FakeOscillator[] = [];

  createOscillator(): FakeOscillator {
    const oscillator = new FakeOscillator();
    this.oscillators.push(oscillator);
    return oscillator;
  }

  gains: FakeGain[] = [];

  createGain(): FakeGain {
    const gain = new FakeGain();
    this.gains.push(gain);
    return gain;
  }

  createBufferSource(): FakeSource {
    return new FakeSource();
  }

  createBiquadFilter(): FakeFilter {
    return new FakeFilter();
  }

  createBuffer(_channels: number, length: number, sampleRate: number): FakeBuffer {
    return {
      sampleRate,
      getChannelData: () => new Float32Array(length),
    };
  }
}

function setup(barSeconds = 2, beatsPerBar = 4) {
  const ctx = new FakeContext();
  const destination = new FakeNode();
  const beats = vi.fn();
  const metronome = new Metronome(
    ctx as unknown as AudioContext,
    destination as unknown as AudioNode,
    beats,
  );
  metronome.setMeter(barSeconds, beatsPerBar);
  return { ctx, metronome, beats };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("Metronome", () => {
  it("normalizes unknown modes to off", () => {
    expect(normalizeMetronomeMode("sound")).toBe("sound");
    expect(normalizeMetronomeMode("sound-pulse")).toBe("sound-pulse");
    expect(normalizeMetronomeMode("loud")).toBe("off");
    expect(normalizeMetronomeMode(undefined)).toBe("off");
  });

  it("clicks on every beat of the song grid", () => {
    vi.useFakeTimers();
    const { ctx, metronome, beats } = setup(2, 4);
    metronome.setMode("sound");

    // 120 BPM: a beat every 0.5 s; frame ticks of 100 ms follow the lookahead.
    for (let step = 0; step < 20; step += 1) {
      const songTime = step * 0.1;
      ctx.currentTime = songTime;
      metronome.schedule(songTime, 1, Infinity);
      vi.advanceTimersByTime(100);
    }

    expect(beats).toHaveBeenCalledTimes(5);
    expect(ctx.oscillators).toHaveLength(5);
  });

  it("scales the click level with the volume setting", () => {
    vi.useFakeTimers();
    const { ctx, metronome } = setup();
    metronome.setMode("sound");
    metronome.setVolume(100);

    ctx.currentTime = 0;
    metronome.schedule(0, 1, Infinity);
    vi.advanceTimersByTime(0);

    // 100 % is three times the original body level (0.16), so 0.48.
    expect(ctx.gains[0].gain.exponentialRampToValueAtTime).toHaveBeenCalledWith(
      0.48,
      expect.any(Number),
    );

    ctx.currentTime = 0.5;
    metronome.setVolume(50);
    metronome.schedule(0.5, 1, Infinity);
    vi.advanceTimersByTime(0);

    // One third restores the original level.
    metronome.setVolume(33.333);
    ctx.currentTime = 1;
    metronome.schedule(1, 1, Infinity);
    vi.advanceTimersByTime(0);

    const [level] =
      ctx.gains[4].gain.exponentialRampToValueAtTime.mock.calls[0];
    expect(level).toBeCloseTo(0.16, 5);
  });

  it("stays silent when switched off", () => {
    vi.useFakeTimers();
    const { ctx, metronome, beats } = setup();

    metronome.schedule(0, 1, Infinity);
    vi.advanceTimersByTime(1000);

    expect(beats).not.toHaveBeenCalled();
    expect(ctx.oscillators).toHaveLength(0);
  });

  it("drops planned clicks on reset and restarts from the new position", () => {
    vi.useFakeTimers();
    const { ctx, metronome, beats } = setup();
    metronome.setMode("sound");

    ctx.currentTime = 0;
    metronome.schedule(0, 1, Infinity);
    vi.advanceTimersByTime(0);
    expect(beats).toHaveBeenCalledTimes(1);

    // A beat at 0.5 s is planned, then the seek drops it.
    ctx.currentTime = 0.3;
    metronome.schedule(0.3, 1, Infinity);
    metronome.reset();
    vi.advanceTimersByTime(500);
    expect(beats).toHaveBeenCalledTimes(1);

    ctx.currentTime = 1;
    metronome.schedule(1, 1, Infinity);
    vi.advanceTimersByTime(0);
    expect(beats).toHaveBeenCalledTimes(2);
  });

  it("never clicks at or past the loop end", () => {
    vi.useFakeTimers();
    const { ctx, metronome, beats } = setup();
    metronome.setMode("sound");

    ctx.currentTime = 0.4;
    metronome.schedule(0.4, 1, 0.5);
    vi.advanceTimersByTime(500);
    expect(beats).not.toHaveBeenCalled();

    metronome.schedule(0.4, 1, 0.6);
    vi.advanceTimersByTime(100);
    expect(beats).toHaveBeenCalledTimes(1);
  });

  it("follows the playback speed", () => {
    vi.useFakeTimers();
    const { ctx, metronome, beats } = setup();
    metronome.setMode("sound");

    // At half speed the 0.5 s beat arrives after one real second.
    ctx.currentTime = 0.2;
    metronome.schedule(0.2, 0.5, Infinity);
    vi.advanceTimersByTime(500);
    expect(beats).not.toHaveBeenCalled();
    vi.advanceTimersByTime(100);
    expect(beats).toHaveBeenCalledTimes(1);
  });
});

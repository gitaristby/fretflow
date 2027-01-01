// Transport of the practice screen (`frontend/src/trainer/time/transport.ts`).
//
// The audio engine and the clock are fakes: a bank that either loads or fails,
// a schedule counter and a movable `now`, so every scenario of the package's
// transport runs without Web Audio. What the package showed with a toast or a
// button is an event here (`onLoop`, `onSpeed`, `onFinished`, `onError`).
//
// The bar grid: the song mocks are 4/4 at 120 bpm, so one bar is 2 s, the
// content is 8 s — four bars.

import { describe, expect, it, vi, type Mock } from "vitest";

import { PracticeAudioError } from "@/trainer/audio/errors";
import type { Song } from "@/trainer/model/score";
import type { LoopEvent, PassEvent, SpeedEvent } from "@/trainer/time/transport";
import {
  PracticeTransport,
  type TransportAudio,
  type TransportErrorCode,
} from "@/trainer/time/transport";

function song(overrides: Partial<Song> = {}): Song {
  return {
    fileName: "test.mid",
    title: "Test",
    bpm: 120,
    timeSignature: [4, 4],
    keySignature: null,
    chords: [],
    contentDuration: 8,
    duration: 8,
    tracks: [],
    melodyTrackIndex: null,
    ...overrides,
  };
}

interface FakeAudio {
  load: Mock<TransportAudio["load"]>;
  schedule: Mock<TransportAudio["schedule"]>;
  resetSchedule: Mock<TransportAudio["resetSchedule"]>;
  cancelFrom: Mock<TransportAudio["cancelFrom"]>;
  stopAll: Mock<TransportAudio["stopAll"]>;
  resume: Mock<TransportAudio["resume"]>;
  suspend: Mock<TransportAudio["suspend"]>;
  now?: () => number | null;
}

function fakeAudio(loadImpl?: () => Promise<void>): FakeAudio {
  return {
    load: vi.fn<TransportAudio["load"]>(loadImpl ?? (async () => {})),
    schedule: vi.fn<TransportAudio["schedule"]>(),
    resetSchedule: vi.fn<TransportAudio["resetSchedule"]>(),
    cancelFrom: vi.fn<TransportAudio["cancelFrom"]>(),
    stopAll: vi.fn<TransportAudio["stopAll"]>(),
    resume: vi.fn<TransportAudio["resume"]>(async () => {}),
    suspend: vi.fn<TransportAudio["suspend"]>(),
  };
}

interface Harness {
  audio: FakeAudio;
  transport: PracticeTransport;
  clock: { now: number };
  heard: {
    time: number[];
    states: number;
    loops: LoopEvent[];
    speeds: SpeedEvent[];
    passes: PassEvent[];
    finished: number;
    errors: TransportErrorCode[];
  };
}

function harness(
  options: {
    song?: Song;
    audio?: FakeAudio;
    bank?: { url: string | null; id?: string } | null;
    clock?: { now: number };
  } = {},
): Harness {
  const audio = options.audio ?? fakeAudio();
  const clock = options.clock ?? { now: 0 };
  const heard: Harness["heard"] = {
    time: [],
    states: 0,
    loops: [],
    speeds: [],
    passes: [],
    finished: 0,
    errors: [],
  };

  const transport = new PracticeTransport({
    audio,
    bank: options.bank === undefined ? { url: "/bank.sf2", id: "gm" } : options.bank,
    clock: () => clock.now,
    events: {
      onTime: (time) => heard.time.push(time),
      onState: () => {
        heard.states += 1;
      },
      onLoop: (event) => heard.loops.push(event),
      onSpeed: (event) => heard.speeds.push(event),
      onPass: (event) => heard.passes.push(event),
      onFinished: () => {
        heard.finished += 1;
      },
      onError: (code) => heard.errors.push(code),
    },
  });

  transport.setSong(options.song ?? song());

  return { audio, transport, clock, heard };
}

describe("getSongTime", () => {
  it("runs with the clock and the speed", async () => {
    const { transport, clock } = harness();

    await transport.startPlayback();
    transport.changeSpeed(0.5);

    clock.now = 10;
    expect(transport.getSongTime()).toBeCloseTo(5, 9);
  });

  it("does not move while paused", async () => {
    const { transport, clock } = harness();

    await transport.startPlayback();
    clock.now = 4;
    transport.pausePlayback();

    expect(transport.time).toBeCloseTo(4, 9);
    clock.now = 40;
    expect(transport.getSongTime()).toBeCloseTo(4, 9);
  });

  it("uses the audio clock of the engine when no clock is given", () => {
    const audio = fakeAudio();
    audio.now = () => 42.5;
    const transport = new PracticeTransport({ audio, bank: { url: "/a.sf2" } });

    expect(transport.clockNow()).toBe(42.5);
  });
});

describe("seekTo", () => {
  it("clamps to the song without a repeat", () => {
    const { transport } = harness();

    transport.seekTo(-5);
    expect(transport.time).toBe(0);

    transport.seekTo(99);
    expect(transport.time).toBe(8);

    transport.seekTo("abc");
    expect(transport.time).toBe(0);
  });

  it("clamps into the selected range", () => {
    const { transport } = harness();

    transport.setLoopBars(1, 2); // bars 1–2: [2, 6)
    transport.seekTo(0);
    expect(transport.time).toBe(2);

    transport.seekTo(100);
    expect(transport.time).toBeCloseTo(6 - 0.02, 9);
  });
});

describe("seekByBar", () => {
  it("steps from bar line to bar line and stops at the end", () => {
    const { transport } = harness();

    transport.seekTo(0);
    transport.seekByBar(1);
    expect(transport.time).toBe(2);

    transport.seekByBar(1);
    expect(transport.time).toBe(4);

    transport.seekByBar(1);
    transport.seekByBar(1);
    expect(transport.time).toBe(6); // the last line is the end of the melody
  });

  it("goes back to the start of the current bar", () => {
    const { transport } = harness();

    transport.seekTo(3);
    transport.seekByBar(-1);
    expect(transport.time).toBe(2);

    transport.seekTo(2);
    transport.seekByBar(-1);
    expect(transport.time).toBe(0);
  });

  it("never leaves an A–B range", () => {
    const { transport } = harness();

    transport.setLoopBars(1, 1); // [2, 4)
    transport.seekTo(2);
    transport.seekByBar(1);

    expect(transport.time).toBeGreaterThanOrEqual(transport.loopStart);
    expect(transport.time).toBeLessThan(transport.loopEnd);
  });
});

describe("startPlayback", () => {
  it("loads the bank once and starts at the requested position", async () => {
    const { transport, audio, heard } = harness();

    transport.seekTo(3);
    await transport.startPlayback();

    expect(audio.load).toHaveBeenCalledTimes(1);
    expect(audio.load).toHaveBeenCalledWith({ url: "/bank.sf2", id: "gm" });
    expect(transport.playing).toBe(true);
    expect(transport.time).toBe(3);
    expect(audio.schedule).toHaveBeenCalledWith(3, 1, Infinity);
    expect(heard.states).toBeGreaterThan(0);

    transport.pausePlayback();
    await transport.startPlayback();
    expect(audio.load).toHaveBeenCalledTimes(1);
  });

  it("resumes the context on play and suspends it on pause and finish", async () => {
    const { transport, audio } = harness();

    await transport.startPlayback();
    expect(audio.resume).toHaveBeenCalledTimes(1);

    transport.pausePlayback();
    expect(audio.suspend).toHaveBeenCalledTimes(1);

    await transport.startPlayback();
    expect(audio.resume).toHaveBeenCalledTimes(2);

    transport.finishPlayback();
    expect(audio.suspend).toHaveBeenCalledTimes(2);
  });

  it("shares one in-flight load between two quick presses", async () => {
    const audio = fakeAudio();
    const { transport } = harness({ audio });

    await Promise.all([transport.startPlayback(), transport.startPlayback()]);

    expect(audio.load).toHaveBeenCalledTimes(1);
    expect(transport.playing).toBe(true);
  });

  it("reports a failed bank and does not play", async () => {
    const audio = fakeAudio(async () => {
      throw new PracticeAudioError("bank_failed");
    });
    const { transport, heard } = harness({ audio });

    await transport.startPlayback();

    expect(heard.errors).toEqual(["bank"]);
    expect(transport.playing).toBe(false);
    // The failed load may have unlocked the context; it must go back to sleep.
    expect(audio.suspend).toHaveBeenCalledTimes(1);
    expect(audio.resume).not.toHaveBeenCalled();
  });

  it("reports an unsupported browser", async () => {
    const audio = fakeAudio(async () => {
      throw new PracticeAudioError("audio_unsupported");
    });
    const { transport, heard } = harness({ audio });

    await transport.startPlayback();

    expect(heard.errors).toEqual(["audio"]);
  });

  it("fails the bank when the track has none", async () => {
    const { transport, audio, heard } = harness({ bank: { url: null } });

    await transport.startPlayback();

    expect(audio.load).not.toHaveBeenCalled();
    expect(heard.errors).toEqual(["bank"]);
  });

  it("starts from the selected range and ends the lookahead there", async () => {
    const { transport, audio } = harness();

    transport.setLoopBars(1, 1); // [2, 4); a paused selection seeks to its start
    transport.seekTo(3);
    await transport.startPlayback();

    expect(transport.time).toBe(3);
    expect(audio.schedule).toHaveBeenLastCalledWith(3, 1, 4);
  });

  it("starts over at the end of the melody", async () => {
    const { transport } = harness();

    transport.toggleLoop(); // the whole song repeats
    transport.seekTo(8);
    await transport.startPlayback();

    expect(transport.time).toBe(0);
  });
});

describe("finishPlayback", () => {
  it("stops at the end and announces it", () => {
    const { transport, audio, heard } = harness();

    transport.finishPlayback();

    expect(transport.playing).toBe(false);
    expect(transport.time).toBe(8);
    expect(audio.stopAll).toHaveBeenCalled();
    expect(heard.finished).toBe(1);
  });

  it("finishes when the clock passes the end", async () => {
    const { transport, clock, heard } = harness();

    await transport.startPlayback();
    clock.now = 100;
    transport.frame();

    expect(transport.playing).toBe(false);
    expect(transport.time).toBe(8);
    expect(heard.finished).toBe(1);
  });

  it("wraps the repeat instead of finishing", async () => {
    const { transport, clock, heard } = harness();

    transport.setLoopBars(1, 2); // [2, 6)
    transport.seekTo(2);
    await transport.startPlayback();

    clock.now = 1; // 0.5 s per second of clock is not used here: speed is 1
    clock.now = 4; // song time 2 + 4 = 6 — the end of the range
    transport.frame();

    expect(transport.playing).toBe(true);
    expect(transport.time).toBe(2);
    expect(heard.finished).toBe(0);
  });
});

describe("toggleLoop", () => {
  it("repeats the whole song when no range is selected", () => {
    const { transport, heard } = harness();

    transport.toggleLoop();

    expect(transport.loop).toBe(true);
    expect(transport.loopBars).toBeNull();
    expect(transport.loopStart).toBe(0);
    expect(transport.loopEnd).toBe(8);
    expect(heard.loops.at(-1)).toMatchObject({
      enabled: true,
      reason: "toggle",
      loopBars: null,
    });
  });

  it("keeps a selected range", () => {
    const { transport, heard } = harness();

    transport.setLoopBars(1, 2);

    expect(transport.loop).toBe(true);
    expect(transport.loopBars).toEqual({ from: 1, to: 2 });
    expect(heard.loops.at(-1)).toMatchObject({ enabled: true, reason: "range" });
  });

  it("turns off on the next press", () => {
    const { transport, heard } = harness();

    transport.toggleLoop();
    transport.toggleLoop();

    expect(transport.loop).toBe(false);
    expect(heard.loops.at(-1)).toMatchObject({ enabled: false, reason: "toggle" });
  });

  it("keeps the running sound when the repeat turns on inside the range", async () => {
    const { transport, audio, clock } = harness();

    transport.setLoopBars(1, 2); // [2, 6)
    transport.toggleLoop(); // repeat off; the range stays selected
    transport.seekTo(3);
    await transport.startPlayback();

    audio.resetSchedule.mockClear();
    audio.stopAll.mockClear();
    clock.now = 0.5; // playhead 3.5, safely inside the range
    transport.toggleLoop(); // repeat on again

    expect(transport.loop).toBe(true);
    expect(transport.time).toBe(3.5);
    expect(audio.resetSchedule).not.toHaveBeenCalled();
    expect(audio.stopAll).not.toHaveBeenCalled();
    expect(audio.cancelFrom).toHaveBeenCalledWith(6);

    transport.frame();
    expect(audio.schedule).toHaveBeenLastCalledWith(3.5, 1, 6);
  });

  it("re-plans the sound when a fresh ramp pass changes the speed", async () => {
    const { transport, audio, clock } = harness();

    transport.setLoopBars(1, 2); // [2, 6)
    transport.toggleLoop(); // repeat off, range kept
    transport.seekTo(3);
    await transport.startPlayback();

    // A settings snapshot can have the ramp on while the repeat is off.
    transport.rampEnabled = true;
    transport.rampPass = 1;
    clock.now = 0.5;
    audio.resetSchedule.mockClear();
    audio.cancelFrom.mockClear();

    transport.toggleLoop();

    expect(transport.loop).toBe(true);
    expect(transport.rampPass).toBe(0);
    expect(transport.speed).toBe(0.5);
    expect(audio.resetSchedule).toHaveBeenCalled();
    expect(audio.cancelFrom).not.toHaveBeenCalled();
  });

  it("takes two presses to leave a riding ramp", () => {
    const { transport, heard } = harness();

    transport.setLoopBars(1, 2);
    transport.setRampEnabled(true);
    transport.toggleLoop();

    // First press widens the range; the training keeps going.
    expect(transport.loop).toBe(true);
    expect(transport.loopBars).toBeNull();
    expect(heard.loops.at(-1)).toMatchObject({ enabled: true, reason: "whole" });

    transport.toggleLoop();

    expect(transport.loop).toBe(false);
    expect(transport.rampEnabled).toBe(false);
    expect(transport.speed).toBe(1);
    expect(heard.loops.at(-1)).toMatchObject({ enabled: false, reason: "ramp-off" });
  });
});

describe("changeSpeed", () => {
  it("clamps the percent to 25–150 and drops float noise", () => {
    const { transport } = harness();

    transport.changeSpeed(0.25);
    expect(transport.speed).toBe(0.25);

    transport.changeSpeed(1);
    expect(transport.speed).toBe(1);

    transport.changeSpeed(1.5);
    expect(transport.speed).toBe(1.5);

    transport.changeSpeed(5);
    expect(transport.speed).toBe(1.5);

    transport.changeSpeed(0.01);
    expect(transport.speed).toBe(0.25);

    transport.changeSpeed(0.555);
    expect(transport.speed).toBe(0.56);
  });

  it("announces the speed in percents", () => {
    const { transport, heard } = harness();

    transport.changeSpeed(0.7);

    expect(heard.speeds.at(-1)).toEqual({ percent: 70, ramp: false, pass: 0 });
  });

  it("keeps the playhead in place while playing", async () => {
    const { transport, clock } = harness();

    await transport.startPlayback();
    clock.now = 4; // song time 4 at speed 1
    transport.changeSpeed(0.5);

    expect(transport.time).toBe(4);
    clock.now = 6;
    expect(transport.getSongTime()).toBeCloseTo(5, 9);
  });
});

describe("speed ramp", () => {
  it("grows from the minimum to the ceiling, pass by pass", async () => {
    const { transport, clock } = harness();

    transport.setRampRange({ min: 50, max: 70 });
    transport.setRampStep(10);
    transport.setRampEnabled(true);

    expect(transport.loop).toBe(true); // the ramp only makes sense looping
    expect(transport.speed).toBe(0.5);

    await transport.startPlayback();
    const speeds: number[] = [];

    for (let pass = 0; pass < 4; pass += 1) {
      clock.now += 100; // the whole song passes: the repeat wraps
      transport.frame();
      speeds.push(transport.speed);
    }

    expect(speeds).toEqual([0.6, 0.7, 0.7, 0.7]);
    expect(transport.rampPass).toBe(4);
  });

  it("announces every new pass, but not slider changes or a mid-pass resume", async () => {
    const { transport, clock, heard } = harness();

    transport.setRampRange({ min: 50, max: 70 });
    transport.setRampStep(10);
    expect(heard.passes).toEqual([]);

    transport.setRampEnabled(true);
    expect(heard.passes).toEqual([{ percent: 50, pass: 0 }]);

    await transport.startPlayback();
    expect(heard.passes.at(-1)).toEqual({ percent: 50, pass: 0 });

    clock.now += 100;
    transport.frame();
    expect(heard.passes.at(-1)).toEqual({ percent: 60, pass: 1 });

    const afterWrap = heard.passes.length;
    clock.now += 10;
    transport.frame();
    transport.pausePlayback();
    await transport.startPlayback();
    expect(heard.passes.length).toBe(afterWrap);

    transport.setRampRange({ min: 40, max: 70 });
    transport.setRampStep(5);
    expect(heard.passes.length).toBe(afterWrap);

    transport.resetRamp();
    expect(heard.passes.at(-1)).toEqual({ percent: 40, pass: 0 });
  });

  it("normalizes a reversed range", () => {
    const { transport } = harness();

    transport.setRampRange({ min: 120, max: 60 });

    expect(transport.ramp).toEqual({ min: 60, max: 120, step: 6 });
  });

  it("returns to the user's speed when disabled", () => {
    const { transport } = harness();

    transport.setRampRange({ min: 50, max: 100 });
    transport.setRampEnabled(true);
    transport.changeSpeedFromUser(1.2);

    // A manual pick overrides the trainer and keeps the chosen speed.
    expect(transport.rampEnabled).toBe(false);
    expect(transport.speed).toBe(1.2);

    transport.setRampEnabled(true);
    transport.setRampEnabled(false);
    expect(transport.speed).toBe(1);
  });

  it("starts the next pass at the minimum after a fresh loop", async () => {
    const { transport, clock } = harness();

    transport.setRampRange({ min: 50, max: 100 });
    transport.setRampStep(10);
    transport.setRampEnabled(true);
    await transport.startPlayback();

    clock.now += 100;
    transport.frame();
    clock.now += 100;
    transport.frame();
    expect(transport.speed).toBe(0.7);

    transport.setLoopBars(1, 2); // a fresh start, not a continuation
    expect(transport.speed).toBe(0.5);
    expect(transport.rampPass).toBe(0);
  });
});

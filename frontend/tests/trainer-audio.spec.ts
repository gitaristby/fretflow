// The practice audio engine (`frontend/src/trainer/audio/`).
//
// Two layers are covered: the scheduler of `scheduler.ts` with a fake synth and
// fake timers, and the `PracticeAudio` facade of `engine.ts` with a fake
// AudioContext. Both layers are checked without downloading a bank:
// `@/audio/soundfont` is replaced, `spessasynth_lib` is not imported.
//
// No user-facing string is expected here: a failure is a `code`, and the page
// (task 03) owns the locale key.

import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";

import { PracticeAudioError } from "@/trainer/audio/errors";
import { PracticeAudio } from "@/trainer/audio/engine";
import { buildAudioNotes, type AudioNote } from "@/trainer/audio/notes";
import {
  LOOKAHEAD_SECONDS,
  SoundfontScheduler,
} from "@/trainer/audio/scheduler";

import { prepareSong } from "@/trainer/model/score";
import {
  TITLE_LABELS,
  demoSong,
  melodyTracksBytes,
} from "./trainer-fixtures";

const shared = vi.hoisted(() => {
  class WorkletUnavailableError extends Error {}

  return {
    WorkletUnavailableError,
    createSynth: vi.fn(),
    loadBank: vi.fn(),
  };
});

vi.mock("@/audio/soundfont", () => ({
  createSynth: shared.createSynth,
  loadBank: shared.loadBank,
  WorkletUnavailableError: shared.WorkletUnavailableError,
}));

// The real class is never constructed: `createSynth` is the mock above.
vi.mock("spessasynth_lib", () => ({ WorkletSynthesizer: class {} }));
vi.mock("spessasynth_lib/dist/spessasynth_processor.min.js?url", () => ({
  default: "processor.js",
}));

const BANK = "/soundfont/gen-0123abcd.sf2";

function fakeSynth() {
  return {
    programChange: vi.fn(),
    controllerChange: vi.fn(),
    noteOn: vi.fn(),
    noteOff: vi.fn(),
    stopAll: vi.fn(),
    destroy: vi.fn(),
  };
}

type FakeSynth = ReturnType<typeof fakeSynth>;

class FakeGain {
  gain = {
    value: 0,
    cancelScheduledValues: vi.fn(),
    setTargetAtTime: vi.fn(),
  };
  connect = vi.fn();
}

class FakeContext {
  state = "running";
  currentTime = 0;
  destination = {};
  audioWorklet = { addModule: vi.fn(async () => undefined) };
  gains: FakeGain[] = [];
  resume = vi.fn(async () => {
    this.state = "running";
  });
  suspend = vi.fn(async () => {
    this.state = "suspended";
  });
  close = vi.fn(async () => undefined);

  createGain(): FakeGain {
    const gain = new FakeGain();
    this.gains.push(gain);
    return gain;
  }
}

/** A note with the defaults of the demo's guitar part. */
function note(overrides: Partial<AudioNote> = {}): AudioNote {
  return {
    time: 0,
    duration: 0.5,
    midi: 60,
    velocity: 0.8,
    isDrum: false,
    trackIndex: 0,
    family: "guitar",
    channel: 0,
    program: 0,
    ...overrides,
  };
}

/** Last CC value written to a channel, or undefined. */
function controller(synth: FakeSynth, channel: number, cc: number) {
  return synth.controllerChange.mock.calls
    .filter(([target, controller]) => target === channel && controller === cc)
    .at(-1)?.[2];
}

function noteOns(synth: FakeSynth): Array<[number, number, number]> {
  return synth.noteOn.mock.calls as Array<[number, number, number]>;
}

/** Scheduler with a loaded bank and one fake synth behind it. */
async function loaded() {
  const synth = fakeSynth();
  shared.createSynth.mockResolvedValue(synth);
  shared.loadBank.mockResolvedValue(undefined);

  const ctx = new FakeContext();
  const destination = new FakeGain();
  const scheduler = new SoundfontScheduler();
  await scheduler.load(ctx as unknown as AudioContext, destination as never, {
    url: BANK,
  });

  return { synth, scheduler };
}

beforeEach(() => {
  shared.createSynth.mockReset();
  shared.loadBank.mockReset();
});

describe("buildAudioNotes", () => {
  it("keeps every track's channel, program and index", () => {
    const song = demoSong();
    const notes = buildAudioNotes(song);

    expect(notes.length).toBeGreaterThan(0);
    expect(notes).toHaveLength(
      song.tracks.reduce((total, track) => total + track.notes.length, 0),
    );

    const byTrack = new Map<number, AudioNote[]>();
    for (const item of notes) {
      const list = byTrack.get(item.trackIndex) ?? [];
      list.push(item);
      byTrack.set(item.trackIndex, list);
    }

    for (const track of song.tracks) {
      const list = byTrack.get(track.index) ?? [];
      expect(list).toHaveLength(track.notes.length);
      for (const item of list) {
        expect(item.program).toBe(track.program ?? 0);
        expect(item.family).toBe(track.family);
        expect(item.isDrum).toBe(track.isDrums);
      }
    }
  });

  it("routes drums to channel 9 and melodic parts around it", () => {
    const notes = buildAudioNotes(demoSong());

    const drums = notes.filter((item) => item.isDrum);
    const melodic = notes.filter((item) => !item.isDrum);

    expect(drums.length).toBeGreaterThan(0);
    for (const item of drums) expect(item.channel).toBe(9);
    for (const item of melodic) expect(item.channel).not.toBe(9);

    // One channel per track, handed out in file order.
    const channels = [...new Set(melodic.map((item) => item.trackIndex))].map(
      (index) => melodic.find((item) => item.trackIndex === index)?.channel,
    );
    expect(channels).toEqual(channels.map((_, index) => index));
  });

  it("hands a larger file channels 0…8 and 10…15, never 9", () => {
    const song = demoSong();
    // 17 melodic parts: the sixteenth starts over at channel 0.
    const tracks = Array.from({ length: 17 }, (_, index) => ({
      index,
      name: `part ${index}`,
      instrument: "acoustic grand piano",
      family: "piano",
      program: 0,
      channel: 0,
      isDrums: false,
      isMelody: index === 0,
      duration: 1,
      notes: [{ ...note(), time: index / 17, midi: 60 + index } as never],
    }));

    const notes = buildAudioNotes({ ...song, tracks });
    const channelOf = (index: number) =>
      notes.find((item) => item.trackIndex === index)?.channel;

    expect(channelOf(8)).toBe(8);
    expect(channelOf(9)).toBe(10);
    expect(channelOf(14)).toBe(15);
    // Fifteen melodic channels fit 0…8 and 10…15; the sixteenth wraps to 0.
    expect(channelOf(15)).toBe(0);
  });

  it("orders notes by start and then by pitch", () => {
    const song = demoSong();
    const notes = buildAudioNotes(song);

    for (let index = 1; index < notes.length; index += 1) {
      const previous = notes[index - 1];
      const current = notes[index];
      expect(
        previous.time < current.time ||
          (previous.time === current.time && previous.midi >= current.midi),
      ).toBe(true);
    }
  });
});


  it("keeps every accompaniment track in the mix around the marked base", () => {
    const song = prepareSong({
      midi: melodyTracksBytes(),
      bpm: 120,
      titleLabels: TITLE_LABELS,
    });
    const notes = buildAudioNotes(song);

    expect(song.melodyTrackIndex).toBe(2);
    expect(notes).toHaveLength(8);
    expect(
      [...new Set(notes.map((item) => item.trackIndex))].sort((a, b) => a - b),
    ).toEqual([0, 1, 2, 3]);
    for (const track of song.tracks) {
      expect(notes.filter((item) => item.trackIndex === track.index)).toHaveLength(
        track.notes.length,
      );
    }
  });

describe("SoundfontScheduler tracking", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("plans only the notes inside the lookahead window", async () => {
    const { synth, scheduler } = await loaded();
    const first = note({ time: 0.1, midi: 60 });
    const second = note({ time: 0.31, midi: 62 });
    const far = note({ time: 0.5, midi: 64 });

    scheduler.setNotes([first, second, far]);
    scheduler.schedule(0);

    vi.advanceTimersByTime(LOOKAHEAD_SECONDS * 1000);

    expect(noteOns(synth).map(([, midi]) => midi)).toEqual([60, 62]);
    expect(far._scheduled).toBeFalsy();

    // A later tick with a smaller horizon must not resurrect the skipped note.
    vi.advanceTimersByTime(5000);
    expect(noteOns(synth)).toHaveLength(2);
  });

  it("does not start a note at or after the loop's end time", async () => {
    const { synth, scheduler } = await loaded();
    const inside = note({ time: 1.95, midi: 60 });
    const atLine = note({ time: 2.0, midi: 62 });
    const after = note({ time: 2.1, midi: 64 });

    scheduler.setNotes([inside, atLine, after]);
    scheduler.schedule(1.9, 1, 2.0);
    vi.advanceTimersByTime(1000);

    expect(noteOns(synth).map(([, midi]) => midi)).toEqual([60]);
    expect(atLine._scheduled).toBeFalsy();
    expect(after._scheduled).toBeFalsy();
  });

  it("drops only notes past a tightened loop bound, keeping sounding ones", async () => {
    const { synth, scheduler } = await loaded();
    const sounding = note({ time: 1.4, duration: 0.8, midi: 60 });
    const beforeLine = note({ time: 1.95, duration: 0.2, midi: 62 });
    const pastLine = note({ time: 2.1, duration: 0.2, midi: 64 });

    scheduler.setNotes([sounding, beforeLine, pastLine]);
    scheduler.schedule(1.4);
    vi.advanceTimersByTime(10);
    expect(noteOns(synth).map(([, midi]) => midi)).toEqual([60]);

    // Open bound: the lookahead plans a note beyond the future bar line.
    scheduler.schedule(1.9);
    scheduler.cancelFrom(2.0);

    expect(beforeLine._scheduled).toBe(true);
    expect(pastLine._scheduled).toBeFalsy();
    expect(synth.stopAll).not.toHaveBeenCalled();

    vi.advanceTimersByTime(1000);
    expect(noteOns(synth).map(([, midi]) => midi)).toEqual([60, 62]);

    // With the repeat off again the dropped note is planned and plays.
    scheduler.schedule(2.0);
    vi.advanceTimersByTime(200);
    expect(noteOns(synth).map(([, midi]) => midi)).toEqual([60, 62, 64]);
  });

  it("marks a note it lands in the middle of without retriggering it", async () => {
    const { synth, scheduler } = await loaded();
    const sustained = note({ time: 0, duration: 2, midi: 60 });

    scheduler.setNotes([sustained]);
    scheduler.schedule(1.0);

    expect(sustained._scheduled).toBe(true);
    expect(sustained._scheduledOff).toBeFalsy();

    vi.advanceTimersByTime(5000);
    scheduler.schedule(1.5);
    vi.advanceTimersByTime(5000);

    expect(noteOns(synth)).toHaveLength(0);
  });

  it("releases a note at its own end, never earlier", async () => {
    const { synth, scheduler } = await loaded();
    const held = note({ time: 0.1, duration: 0.5, midi: 60 });

    scheduler.setNotes([held]);
    scheduler.schedule(0);
    vi.advanceTimersByTime(400);

    // The note-off enters the window only now, on a later lookahead pass.
    scheduler.schedule(0.4);
    vi.advanceTimersByTime(190);
    expect(synth.noteOff).not.toHaveBeenCalled();

    vi.advanceTimersByTime(20);
    expect(synth.noteOff).toHaveBeenCalledTimes(1);
    expect(synth.noteOff).toHaveBeenCalledWith(0, 60);
  });

  it("releases overlapping equal notes once, on the last count", async () => {
    const { synth, scheduler } = await loaded();
    const first = note({ time: 0, duration: 1, midi: 60 });
    const second = note({ time: 0.5, duration: 1, midi: 60 });

    scheduler.setNotes([first, second]);
    scheduler.schedule(0);
    vi.advanceTimersByTime(500);

    // The second note starts; both pitches are now sounding.
    scheduler.schedule(0.5);
    vi.advanceTimersByTime(100);
    expect(noteOns(synth)).toHaveLength(2);

    // The first one ends while the same pitch still sounds: no note-off yet.
    scheduler.schedule(0.92);
    vi.advanceTimersByTime(200);
    expect(synth.noteOff).not.toHaveBeenCalled();

    scheduler.schedule(1.2);
    vi.advanceTimersByTime(400);
    expect(synth.noteOff).toHaveBeenCalledTimes(1);
    expect(synth.noteOff).toHaveBeenCalledWith(0, 60);
  });

  it("keeps stale timers silent after a stop", async () => {
    const { synth, scheduler } = await loaded();
    const planned = note({ time: 0.2, midi: 60 });

    scheduler.setNotes([planned]);
    scheduler.schedule(0);
    scheduler.stopAll();

    vi.advanceTimersByTime(5000);

    expect(noteOns(synth)).toHaveLength(0);
    expect(synth.stopAll).toHaveBeenCalledWith(true);

    // A reset alone does not resurrect the timer: the note stays marked until
    // the page asks for a new plan (`resetSchedule`).
    scheduler.reset();
    scheduler.schedule(0);
    vi.advanceTimersByTime(5000);
    expect(noteOns(synth)).toHaveLength(0);
  });

  it("softens only the displayed track, and resends it once per change", async () => {
    const { synth, scheduler } = await loaded();
    const melody = note({ trackIndex: 0, channel: 0, program: 0 });
    const backing = note({ trackIndex: 1, channel: 1, program: 0 });

    scheduler.setNotes([melody, backing]);
    expect(controller(synth, 0, 7)).toBe(127);
    expect(controller(synth, 1, 7)).toBe(127);

    scheduler.setMelodyTrack(1);
    scheduler.setMelodyLevel(0.5);
    expect(controller(synth, 0, 7)).toBe(127);
    expect(controller(synth, 1, 7)).toBe(64);

    // Switching the track moves the level with it.
    scheduler.setMelodyTrack(0);
    expect(controller(synth, 0, 7)).toBe(64);
    expect(controller(synth, 1, 7)).toBe(127);

    // The channel map is one entry per channel: the same list adds nothing.
    const written = synth.controllerChange.mock.calls.length;
    scheduler.setNotes([melody, backing]);
    expect(synth.controllerChange.mock.calls.length).toBe(written);
  });

  it("softens the marked base track, not the extra guitars", async () => {
    const { synth, scheduler } = await loaded();
    const song = prepareSong({
      midi: melodyTracksBytes(),
      bpm: 120,
      titleLabels: TITLE_LABELS,
    });
    const notes = buildAudioNotes(song);
    const channelOf = (trackIndex: number) =>
      notes.find((item) => item.trackIndex === trackIndex)?.channel;

    scheduler.setNotes(notes);
    scheduler.setMelodyTrack(song.melodyTrackIndex);
    scheduler.setMelodyLevel(0.5);

    expect(controller(synth, channelOf(2) as number, 7)).toBe(64);
    expect(controller(synth, channelOf(0) as number, 7)).toBe(127);
    expect(controller(synth, channelOf(1) as number, 7)).toBe(127);
    expect(controller(synth, channelOf(3) as number, 7)).toBe(127);
  });

  it("sends the program and a centred pan with the level", async () => {
    const { synth, scheduler } = await loaded();
    scheduler.setNotes([note({ channel: 3, program: 25 })]);

    expect(synth.programChange).toHaveBeenCalledWith(3, 25);
    expect(controller(synth, 3, 10)).toBe(64);
  });
});

describe("PracticeAudio", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  function makeEngine(options: { context?: FakeContext | null } = {}) {
    const ctx = options.context === undefined ? new FakeContext() : options.context;
    // A spy in front of the real dynamic import: the lazy chunk itself stays
    // under test, and the test can see that nothing imported it early.
    const loadScheduler = vi.fn(async () => import("@/trainer/audio/scheduler"));
    const engine = new PracticeAudio({
      createContext: () => (ctx as unknown as AudioContext | null) ?? null,
      loadScheduler,
    });

    return { engine, ctx, loadScheduler };
  }

  it("creates nothing before the first load and imports the synth once", async () => {
    const { engine, ctx, loadScheduler } = makeEngine();
    shared.createSynth.mockResolvedValue(fakeSynth());
    shared.loadBank.mockResolvedValue(undefined);

    expect(loadScheduler).not.toHaveBeenCalled();
    expect(ctx?.gains).toHaveLength(0);

    await engine.load({ url: BANK });
    expect(loadScheduler).toHaveBeenCalledTimes(1);
    expect(shared.createSynth).toHaveBeenCalledTimes(1);
    expect(ctx?.gains).toHaveLength(1);

    await engine.load({ url: BANK });
    expect(loadScheduler).toHaveBeenCalledTimes(1);
    expect(shared.createSynth).toHaveBeenCalledTimes(1);
    expect(shared.loadBank).toHaveBeenCalledTimes(1);
  });

  it("keeps the level and the track across a bank load", async () => {
    const { engine } = makeEngine();
    const synth = fakeSynth();
    shared.createSynth.mockResolvedValue(synth);
    shared.loadBank.mockResolvedValue(undefined);

    engine.setNotes([
      note({ time: 0, channel: 0, midi: 60 }),
      note({ channel: 1, trackIndex: 1, midi: 62 }),
    ]);
    engine.setMelodyLevel(0.5);
    engine.setMelodyTrack(0);

    await engine.load({ url: BANK });
    expect(controller(synth, 0, 7)).toBe(64);
    expect(controller(synth, 1, 7)).toBe(127);

    engine.schedule(0);
    vi.advanceTimersByTime(1);
    expect(noteOns(synth).map(([, midi]) => midi)).toEqual([60, 62]);
  });

  it("ramps the master gain instead of jumping, and mutes to zero", async () => {
    const { engine, ctx } = makeEngine();
    shared.createSynth.mockResolvedValue(fakeSynth());
    shared.loadBank.mockResolvedValue(undefined);
    await engine.load({ url: BANK });

    const gain = ctx?.gains[0];
    expect(gain?.gain.value).toBeCloseTo(0.72, 5);

    engine.setVolume(0.4);
    expect(gain?.gain.cancelScheduledValues).toHaveBeenCalled();
    expect(gain?.gain.setTargetAtTime).toHaveBeenLastCalledWith(0.4, 0, 0.02);

    engine.setMuted(true);
    expect(gain?.gain.setTargetAtTime).toHaveBeenLastCalledWith(0, 0, 0.02);

    engine.setMuted(false);
    expect(gain?.gain.setTargetAtTime).toHaveBeenLastCalledWith(0.4, 0, 0.02);

    engine.setVolume(2);
    expect(gain?.gain.setTargetAtTime).toHaveBeenLastCalledWith(1, 0, 0.02);
  });

  it("reports a missing bank as a code, without touching the browser", async () => {
    const createContext = vi.fn(() => new FakeContext() as never);
    const engine = new PracticeAudio({ createContext });

    await expect(engine.load({ url: null })).rejects.toMatchObject({
      name: "PracticeAudioError",
      code: "bank_failed",
    });
    await expect(engine.load({ url: "" })).rejects.toBeInstanceOf(
      PracticeAudioError,
    );
    expect(createContext).not.toHaveBeenCalled();
    expect(shared.createSynth).not.toHaveBeenCalled();
  });

  it("reports a missing AudioContext as `audio_unsupported`", async () => {
    const engine = new PracticeAudio({ createContext: () => null });

    await expect(engine.load({ url: BANK })).rejects.toMatchObject({
      code: "audio_unsupported",
    });
    expect(shared.createSynth).not.toHaveBeenCalled();
  });

  it("reports an unusable worklet as `audio_worklet`", async () => {
    const { engine } = makeEngine();
    shared.createSynth.mockRejectedValueOnce(new shared.WorkletUnavailableError());

    const error = await engine.load({ url: BANK }).catch((reason) => reason);
    expect(error).toBeInstanceOf(PracticeAudioError);
    expect(error.code).toBe("audio_worklet");
    // The message is the code: the engine builds no sentence and no toast.
    expect(error.message).toBe("audio_worklet");
  });

  it("reports a failed bank as `bank_failed` and can retry", async () => {
    const { engine, loadScheduler } = makeEngine();
    const synth = fakeSynth();
    shared.createSynth.mockResolvedValue(synth);
    shared.loadBank.mockRejectedValueOnce(new Error("404"));
    shared.loadBank.mockResolvedValue(undefined);

    await expect(engine.load({ url: BANK })).rejects.toMatchObject({
      code: "bank_failed",
    });
    expect(synth.destroy).toHaveBeenCalled();

    await engine.load({ url: BANK });
    expect(loadScheduler).toHaveBeenCalledTimes(1);
    expect(shared.loadBank).toHaveBeenCalledTimes(2);
  });

  it("suspends the context while stopped and resumes it before playback", async () => {
    const { engine, ctx } = makeEngine();
    shared.createSynth.mockResolvedValue(fakeSynth());
    shared.loadBank.mockResolvedValue(undefined);
    await engine.load({ url: BANK });

    await engine.suspend();
    expect(ctx?.state).toBe("suspended");
    expect(ctx?.suspend).toHaveBeenCalledTimes(1);

    // Suspending again is a no-op: the context is already asleep.
    await engine.suspend();
    expect(ctx?.suspend).toHaveBeenCalledTimes(1);

    await engine.resume();
    expect(ctx?.state).toBe("running");
    expect(ctx?.resume).toHaveBeenCalledTimes(1);

    // Resuming a running context does not touch it.
    await engine.resume();
    expect(ctx?.resume).toHaveBeenCalledTimes(1);
  });

  it("resumes a context the browser created suspended on the first load", async () => {
    const ctx = new FakeContext();
    ctx.state = "suspended";
    const { engine } = makeEngine({ context: ctx });
    shared.createSynth.mockResolvedValue(fakeSynth());
    shared.loadBank.mockResolvedValue(undefined);

    await engine.load({ url: BANK });

    expect(ctx.resume).toHaveBeenCalled();
    expect(ctx.state).toBe("running");
  });

  it("drops the synth and closes the context on dispose", async () => {
    const { engine, ctx } = makeEngine();
    const synth = fakeSynth();
    shared.createSynth.mockResolvedValue(synth);
    shared.loadBank.mockResolvedValue(undefined);
    await engine.load({ url: BANK });

    engine.dispose();

    expect(synth.destroy).toHaveBeenCalled();
    expect(ctx?.close).toHaveBeenCalled();

    // A disposed engine has no plan left: scheduling is a no-op.
    engine.schedule(0);
    vi.advanceTimersByTime(1000);
    expect(noteOns(synth)).toHaveLength(0);
  });
});

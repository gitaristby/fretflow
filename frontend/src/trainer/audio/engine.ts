// Playback engine of the practice screen: owns the AudioContext, the master
// gain and the lazily loaded SoundFont scheduler.
//
// The page talks to this class
// only; the synth and the bank live in `./scheduler.ts`, which is imported with
// a dynamic `import` on the first `load`, so neither the worklet chunk nor the
// bank is fetched before the user presses play.
//
// The engine decides nothing about the current position: `schedule` is given
// `songTime`, `speed` and the loop's `endTime` by the transport (task 02).
//
// Master gain is ramped with `setTargetAtTime`, not set in one step: a slider
// drag must not click, and a mute must fade out instead of cutting a sample.

import { PracticeAudioError } from "./errors";
import {
  DEFAULT_METRONOME_VOLUME,
  Metronome,
  normalizeMetronomeMode,
  type MetronomeMode,
} from "./metronome";
import type { AudioNote } from "./notes";
import type { SoundfontScheduler } from "./scheduler";

/** Minimal shape of the lazily imported scheduler module. */
type SchedulerModule = { SoundfontScheduler: typeof SoundfontScheduler };

/** What the page may replace; the defaults are the browser and the real module. */
export interface PracticeAudioOptions {
  /** AudioContext factory; `null` means the browser has none. */
  createContext?: () => AudioContext | null;
  /** Lazy import of `./scheduler`; replaced in tests only. */
  loadScheduler?: () => Promise<SchedulerModule>;
  /** Called on every metronome beat so the page can pulse the fretboard. */
  onBeat?: () => void;
}

/** Master volume of the practice screen, matching the trainer's default. */
const DEFAULT_VOLUME = 0.72;

/** Time constant of the gain ramp; short enough to feel instant. */
const RAMP_SECONDS = 0.02;

function browserContext(): AudioContext | null {
  const AudioContextClass =
    window.AudioContext ??
    (window as unknown as { webkitAudioContext?: typeof AudioContext })
      .webkitAudioContext;

  return AudioContextClass ? new AudioContextClass() : null;
}

/** The one import that pulls the worklet chunk and the bank into the page. */
function importScheduler(): Promise<SchedulerModule> {
  return import("./scheduler");
}

export class PracticeAudio {
  private ctx: AudioContext | null = null;
  private master: GainNode | null = null;
  private scheduler: SoundfontScheduler | null = null;
  private metronome: Metronome | null = null;

  private notes: AudioNote[] = [];
  private volume = DEFAULT_VOLUME;
  private muted = false;
  private melodyLevel = 1;
  private melodyTrack: number | null = null;

  private metronomeMode: MetronomeMode = "off";
  private metronomeVolume = DEFAULT_METRONOME_VOLUME;
  private barSeconds = 0;
  private beatsPerBar = 0;

  private readonly createContext: () => AudioContext | null;
  private readonly loadScheduler: () => Promise<SchedulerModule>;
  private readonly onBeat: (() => void) | undefined;
  // Context state changes are async and must stay ordered: a quick
  // pause/resume pair must not leave the context suspended after start.
  private contextTask: Promise<void> = Promise.resolve();

  constructor(options: PracticeAudioOptions = {}) {
    this.createContext = options.createContext ?? browserContext;
    this.loadScheduler = options.loadScheduler ?? importScheduler;
    this.onBeat = options.onBeat;
  }

  private queueContext(
    run: (ctx: AudioContext) => Promise<void>,
  ): Promise<void> {
    const ctx = this.ctx;
    if (!ctx) return Promise.resolve();
    const step = this.contextTask.then(
      () => (this.ctx === ctx ? run(ctx) : undefined),
      () => (this.ctx === ctx ? run(ctx) : undefined),
    );
    this.contextTask = step.catch(() => {});
    return this.contextTask;
  }

  /**
   * Master gain node the synth is connected to, created on the first call.
   * The context is left in whatever state the browser created it; playback
   * explicitly resumes it.
   */
  private ensure(): AudioContext | null {
    if (this.ctx) return this.ctx;

    const ctx = this.createContext();
    if (!ctx) return null;

    this.ctx = ctx;
    this.master = ctx.createGain();
    this.master.gain.value = this.muted ? 0 : this.volume;
    this.master.connect(ctx.destination);
    this.metronome = new Metronome(ctx, this.master, this.onBeat);
    this.metronome.setVolume(this.metronomeVolume);
    this.metronome.setMeter(this.barSeconds, this.beatsPerBar);
    this.metronome.setMode(this.metronomeMode);
    return ctx;
  }

  setVolume(value: number): void {
    this.volume = Math.max(0, Math.min(1, value));

    if (!this.master || !this.ctx) return;

    const target = this.muted ? 0 : this.volume;
    this.master.gain.cancelScheduledValues(this.ctx.currentTime);
    this.master.gain.setTargetAtTime(target, this.ctx.currentTime, RAMP_SECONDS);
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    this.setVolume(this.volume);
  }

  /** The displayed track plays at 0.5 while the "quieter melody" toggle is on. */
  setMelodyLevel(level: number): void {
    this.melodyLevel = Math.max(0, Math.min(1, level));
    this.scheduler?.setMelodyLevel(this.melodyLevel);
  }

  /** Index of the track on the fretboard; `null` softens nothing. */
  setMelodyTrack(index: number | null): void {
    this.melodyTrack = Number.isInteger(index) ? index : null;
    this.scheduler?.setMelodyTrack(this.melodyTrack);
  }

  /** Metronome mode chosen in the settings drawer. */
  setMetronomeMode(mode: unknown): void {
    this.metronomeMode = normalizeMetronomeMode(mode);
    this.metronome?.setMode(this.metronomeMode);
  }

  /** Metronome click volume in percent from the hub's trainer settings. */
  setMetronomeVolume(percent: number): void {
    this.metronomeVolume = Number.isFinite(percent)
      ? Math.max(0, Math.min(100, percent))
      : DEFAULT_METRONOME_VOLUME;
    this.metronome?.setVolume(this.metronomeVolume);
  }

  /** Grid of the loaded track; the metronome clicks on its beats. */
  setMetronomeMeter(barSeconds: number, beatsPerBar: number): void {
    this.barSeconds = Number.isFinite(barSeconds) ? barSeconds : 0;
    this.beatsPerBar = Number.isFinite(beatsPerBar) ? beatsPerBar : 0;
    this.metronome?.setMeter(this.barSeconds, this.beatsPerBar);
  }

  setNotes(notes: AudioNote[]): void {
    this.notes = notes.map((note) => ({
      ...note,
      _scheduled: false,
      _scheduledOff: false,
    }));
    this.stopAll();
    this.scheduler?.setNotes(this.notes);
  }

  /** Forget every planned note, e.g. after a seek or a loop restart. */
  resetSchedule(): void {
    for (const note of this.notes) {
      note._scheduled = false;
      note._scheduledOff = false;
    }

    this.scheduler?.reset();
    this.metronome?.reset();
  }

  /** Drop planned notes starting at or after `endTime`, keeping sounding ones. */
  cancelFrom(endTime: number): void {
    this.scheduler?.cancelFrom(endTime);
  }

  /**
   * Downloads and loads the track's bank; a repeated call with the same URL
   * reuses the loaded one. The URL comes from the hub (`track.soundfont_url`),
   * so an empty one is a bank failure, not a silent fallback to some built-in.
   */
  async load({ url, id }: { url: string | null; id?: string }): Promise<void> {
    if (!url) throw new PracticeAudioError("bank_failed");

    const ctx = this.ensure();
    if (!ctx) throw new PracticeAudioError("audio_unsupported");

    const destination = this.master;
    if (!destination) throw new PracticeAudioError("audio_unsupported");

    // Resuming happens inside the click that asked for playback, before the
    // bank download, so the browser unlocks the audio on the first gesture.
    await this.resume();

    if (this.scheduler?.loadedUrl === url) return;

    if (!this.scheduler) {
      const { SoundfontScheduler } = await this.loadScheduler();
      this.scheduler = new SoundfontScheduler();
    }

    await this.scheduler.load(ctx, destination, { url, id });
    // Keep the level and the target track across reloads: the bank may load
    // after the toggle was already flipped or the track already switched.
    this.scheduler.setMelodyLevel(this.melodyLevel);
    this.scheduler.setMelodyTrack(this.melodyTrack);
    this.scheduler.setNotes(this.notes);
  }

  /**
   * `endTime` is the exclusive upper bound of the loop range: notes starting at
   * or after it are left alone so the lookahead never leaks past the bar line.
   */
  schedule(songTime: number, speed = 1, endTime = Infinity): void {
    this.scheduler?.schedule(songTime, speed, endTime);
    this.metronome?.schedule(songTime, speed, endTime);
  }

  stopAll(): void {
    this.scheduler?.stopAll();
    this.metronome?.stop();
  }

  /**
   * Stop the audio output while nothing plays: a suspended context releases
   * the device stream, so the computer is free to sleep. The synth and the
   * loaded bank stay in memory for the next start.
   */
  suspend(): Promise<void> {
    return this.queueContext(async (ctx) => {
      if (ctx.state === "running") await ctx.suspend();
    });
  }

  /** Resume the context before scheduling a new pass. */
  resume(): Promise<void> {
    return this.queueContext(async (ctx) => {
      if (ctx.state === "suspended") await ctx.resume();
    });
  }

  /**
   * Monotonic seconds of the audio clock: the transport's only time source, so
   * the playhead and the scheduled notes never drift apart. `null` before the
   * context exists; the caller falls back to `performance.now()`.
   */
  now(): number | null {
    return this.ctx?.currentTime ?? null;
  }

  /** Page teardown: cancels the plan, destroys the synth and closes the context. */
  dispose(): void {
    this.scheduler?.dispose();
    this.scheduler = null;
    this.metronome?.dispose();
    this.metronome = null;

    const ctx = this.ctx;
    this.ctx = null;
    this.master = null;

    if (ctx && typeof ctx.close === "function") {
      void ctx.close().catch(() => {});
    }
  }
}

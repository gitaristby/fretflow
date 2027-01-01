// Playhead of the practice screen: the clock, play/pause/seek, the bar repeat,
// the speed and the training ramp. Nothing here touches the page: no DOM, no
// Vue, no locale. Redrawing the play button or showing a toast is an event —
// the store and the page decide what to show.
//
// The transport is the only owner of the time: `getSongTime()` and `frame()`
// both count from `clock()`, so the playhead, the lookahead of the synth and
// the frames of the stage cannot drift apart. `Date.now()` is never used.
//
// Everything is a plain field: the class is not reactive, and the store mirrors
// it into refs when an event arrives.

import { PracticeAudioError } from "../audio/errors";
import { computeBars } from "../model/bars";
import {
  normalizeRamp,
  rampSpeedAt,
  SPEED_MAX,
  SPEED_MIN,
  type Ramp,
} from "../model/ramp";
import type { Song } from "../model/score";
import {
  applyLoopBars,
  applyWholeSongLoop,
  type BarRange,
  type LoopBounds,
} from "./barloop";

/** The subset of `PracticeAudio` the transport drives. */
export interface TransportAudio {
  load(options: { url: string | null; id?: string }): Promise<void>;
  schedule(songTime: number, speed?: number, endTime?: number): void;
  resetSchedule(): void;
  /** Drop only planned notes starting at or after `endTime`. */
  cancelFrom(endTime: number): void;
  stopAll(): void;
  /** Resume the audio context before playback starts. */
  resume: () => Promise<void>;
  /** Suspend the audio context once playback stops, freeing the output stream. */
  suspend: () => void;
  /** Audio-context seconds; missing means "use `performance.now()`". */
  now?(): number | null;
}

/** The bank of the loaded track; the hub is the only source of SoundFonts. */
export interface SoundfontBank {
  url: string | null;
  id?: string;
}

/** Why the repeat was toggled, so the page can pick its locale key. */
export type LoopReason = "toggle" | "range" | "whole" | "ramp-off";

export interface LoopEvent extends LoopBounds {
  enabled: boolean;
  reason: LoopReason;
}

export interface SpeedEvent {
  /** Percent as the select shows it, 25–150. */
  percent: number;
  /** True when the ramp produced the speed rather than the user. */
  ramp: boolean;
  /** Ramp pass the speed belongs to; 0 for a user pick. */
  pass: number;
}

/** A new training pass started; the page flashes `percent` on the neck. */
export interface PassEvent {
  percent: number;
  pass: number;
}

/** Failures the page words with its locale; no sentence is built here. */
export type TransportErrorCode = "no_song" | "audio" | "bank";

export interface TransportEvents {
  /** Every frame, a seek, a loop restart or a pause. */
  onTime?(time: number): void;
  /** Playing, duration or the loop state changed. */
  onState?(transport: PracticeTransport): void;
  onLoop?(event: LoopEvent): void;
  onSpeed?(event: SpeedEvent): void;
  /** A fresh or wrapped ramp pass began with the speed it runs at. */
  onPass?(event: PassEvent): void;
  /** The song reached its end and the repeat is off. */
  onFinished?(): void;
  onError?(code: TransportErrorCode): void;
}

export interface TransportOptions {
  audio: TransportAudio;
  /** Bank of the loaded track; `null` or an empty URL fails `ensureSoundfont`. */
  bank?: SoundfontBank | null;
  /** Monotonic seconds; the engine's audio clock by default. */
  clock?: () => number;
  events?: TransportEvents;
}

/** Seconds left between a seek and the loop end, so the seek stays inside. */
const LOOP_END_MARGIN = 0.02;

/** End of the melody reached by the clock; the last frame lands on `duration`. */
const END_MARGIN = 0.01;

export class PracticeTransport {
  song: Song | null = null;
  duration = 0;
  time = 0;
  playing = false;
  /** Fraction, 0.25–1.5; the page shows percents. */
  speed = 1;

  loop = false;
  loopBars: BarRange | null = null;
  loopStart = 0;
  loopEnd = 0;

  rampEnabled = false;
  /** Trainer defaults: 50→100 in steps of 5, repeat off. */
  ramp: Ramp = normalizeRamp({ min: 50, max: 100, step: 6 });
  /** 0 is the first pass after a reset; every wrap advances one pass. */
  rampPass = 0;

  beatsPerBar = 4;
  barSeconds = 0;
  barCount = 0;

  private readonly audio: TransportAudio;
  private readonly events: TransportEvents;
  private readonly clock: () => number;

  private bank: SoundfontBank | null;
  private loadedBank: string | null = null;
  private bankTask: Promise<void> | null = null;

  // Clock of the running pass: song time = songStart + (now - ctxStart) * speed.
  private songStart = 0;
  private ctxStart = 0;

  constructor({ audio, bank = null, clock, events = {} }: TransportOptions) {
    this.audio = audio;
    this.bank = bank;
    this.events = events;
    this.clock = clock ?? (() => audio.now?.() ?? performance.now() / 1000);
  }

  /* ───────────────────────── song and grid ───────────────────────── */

  /**
   * Load a parsed song and reset what belongs to the previous one: the
   * playhead, the repeat and the ramp pass. Speed and the ramp bounds survive,
   * because `reapplySettings()` puts the user's choice back after a reload.
   */
  setSong(song: Song | null, bank?: SoundfontBank | null): void {
    this.song = song;
    this.duration = Math.max(0, song?.duration ?? 0);

    const grid = computeBars(song);
    this.beatsPerBar = grid.beatsPerBar;
    this.barSeconds = grid.barSeconds;
    this.barCount = grid.barCount;

    this.stopClock();
    this.time = 0;
    this.loop = false;
    this.applyWholeSongBound();
    this.rampPass = 0;

    if (bank !== undefined) {
      this.bank = bank;
      this.loadedBank = null;
    }

    this.notifyTime();
    this.notifyState();
  }

  /* ───────────────────────── clock ───────────────────────── */

  /** Monotonic seconds: the audio context when it exists, else the wall clock. */
  clockNow(): number {
    return this.clock();
  }

  /** Current position, moving with the clock while playing. */
  getSongTime(): number {
    if (!this.playing) return this.time;
    return this.songStart + (this.clock() - this.ctxStart) * this.speed;
  }

  /**
   * One frame: advance the playhead, wrap or finish at the end of the range and
   * hand the position to the synth's lookahead. The page owns the frame loop;
   * this method never schedules its own `requestAnimationFrame`.
   */
  frame(): void {
    if (!this.song) return;

    if (this.playing) {
      const now = this.clock();
      let time = this.songStart + (now - this.ctxStart) * this.speed;
      const loopEnd = this.loop && this.loopBars ? this.loopEnd : this.duration;

      if (time >= loopEnd) {
        if (this.loop) {
          this.startLoop(now);
          time = this.loopStart;
        } else {
          this.finishPlayback();
          time = this.duration;
        }
      }

      if (this.playing) {
        this.time = Math.min(time, this.duration);
        this.audio.schedule(this.time, this.speed, this.scheduleEndTime());
      }
    }

    this.notifyTime();
  }

  /* ───────────────────────── play / pause ───────────────────────── */

  async togglePlay(): Promise<void> {
    if (!this.song) {
      this.events.onError?.("no_song");
      return;
    }

    if (this.playing) {
      this.pausePlayback();
    } else {
      await this.startPlayback();
    }
  }

  async startPlayback(): Promise<void> {
    if (!this.song) return;

    if (!(await this.ensureSoundfont())) {
      // A failed load may have unlocked the context already; nothing is
      // playing, so the output stream must not stay open.
      this.audio.suspend();
      return;
    }

    await this.audio.resume();

    if (this.time >= this.duration - END_MARGIN) {
      this.time = this.loop ? this.loopStart : 0;
    } else if (!this.isInsideLoop(this.time)) {
      this.time = this.loopStart;
    }

    const atLoopStart = this.time <= this.loopStart + END_MARGIN;

    this.songStart = this.time;
    this.ctxStart = this.clock();
    this.playing = true;
    this.audio.resetSchedule();
    this.audio.schedule(this.time, this.speed, this.scheduleEndTime());

    if (this.rampEnabled && atLoopStart) this.notifyPass();
    this.notifyState();
    this.notifyTime();
  }

  /** True when the range loop is active and the time sits inside it. */
  isInsideLoop(time: number): boolean {
    if (!this.loop || !this.loopBars) return true;
    return time >= this.loopStart && time < this.loopEnd;
  }

  pausePlayback(): void {
    if (!this.playing) return;

    this.time = Math.max(0, Math.min(this.duration, this.getSongTime()));
    this.stopClock();
    this.audio.stopAll();
    this.audio.suspend();

    this.notifyState();
    this.notifyTime();
  }

  finishPlayback(): void {
    this.stopClock();
    this.time = this.duration;
    this.audio.stopAll();
    this.audio.suspend();

    this.notifyState();
    this.notifyTime();
    this.events.onFinished?.();
  }

  /**
   * Restart the playhead at `from` without stopping: used by the repeat when it
   * wraps or when the range changes. A fresh start drops the ramp to its
   * minimum speed; a normal wrap advances one pass.
   */
  startLoop(
    now = this.clock(),
    from = this.loopStart,
    { fresh = false }: { fresh?: boolean } = {},
  ): void {
    this.beginRampPass({ fresh });

    this.time = from;
    this.songStart = from;
    this.ctxStart = now;
    this.audio.resetSchedule();

    this.notifyTime();
  }

  seekTo(value: unknown): void {
    if (!this.song) return;

    let time = Math.max(0, Math.min(this.duration, Number(value) || 0));

    if (this.loop && this.loopBars) {
      time = Math.max(this.loopStart, Math.min(this.loopEnd - LOOP_END_MARGIN, time));
    }

    this.time = time;

    if (this.playing) {
      if (time >= this.duration - 0.005) {
        this.finishPlayback();
        return;
      }

      this.songStart = time;
      this.ctxStart = this.clock();
      this.audio.resetSchedule();
    }

    this.notifyTime();
  }

  /**
   * Plain click on a bar: move the playhead and drop an A–B range first,
   * otherwise the seek would be clamped into it. Playback keeps running.
   */
  goToBar(index: unknown): void {
    if (!this.song || !(this.barSeconds > 0)) return;

    const bar = Math.max(
      0,
      Math.min(Math.max(0, this.barCount - 1), Math.trunc(Number(index) || 0)),
    );

    if (this.loopBars) {
      this.setLoopBounds(applyWholeSongLoop(this.duration));
      this.notifyLoop("whole");
    }

    this.seekTo(bar * this.barSeconds);
  }

  /**
   * Step to the bar line in `direction` (−1 / +1): from the middle of a bar
   * forward means the next line, backwards — the start of this same bar. The
   * last line is the end of the melody, and an A–B repeat keeps its range, so
   * the step never leaves the music.
   */
  seekByBar(direction: number): void {
    if (!this.song || !(this.barSeconds > 0) || this.barCount <= 0) return;

    const bars = Math.max(0, this.time) / this.barSeconds;
    // The epsilon keeps a playhead already on a line from stepping a whole bar.
    const line =
      direction < 0
        ? Math.ceil(bars - 1e-6) - 1
        : Math.floor(bars + 1e-6) + 1;

    this.seekTo(Math.max(0, Math.min(this.barCount - 1, line)) * this.barSeconds);
  }

  /* ───────────────────────── loop range ───────────────────────── */

  /**
   * Turn the repeat on or off. Leaving a ramp session takes two presses: the
   * first widens an A–B range to the whole song (the ramp keeps training), the
   * second stops the repeat and the ramp together.
   */
  toggleLoop(): void {
    if (this.loop && this.rampEnabled) {
      if (this.loopBars) {
        this.clearLoopBars();
        return;
      }

      this.stopLoopAndRamp();
      return;
    }

    this.loop = !this.loop;

    if (!this.loop) {
      this.notifyLoop("toggle");
      this.notifyState();
      return;
    }

    this.notifyLoop("toggle");

    if (this.playing) {
      // Turning the repeat on must not rewind: keep the playhead where it is
      // and only pull it into the range when it sits outside. `fresh` still
      // restarts the ramp pass, so the speed drops to the minimum.
      const now = this.clock();
      const time = this.getSongTime();

      if (!this.isInsideLoop(time)) {
        this.startLoop(now, this.loopStart, { fresh: true });
      } else {
        const previousSpeed = Math.round(this.speed * 100);
        this.beginRampPass({ fresh: true });
        this.songStart = time;
        this.ctxStart = now;
        this.time = time;

        if (Math.round(this.speed * 100) === previousSpeed) {
          // The clock and the notes in flight stay untouched: only notes
          // already planned past the new bar line are dropped.
          this.audio.cancelFrom(this.scheduleEndTime());
        } else {
          // A new ramp speed invalidates the delays already planned.
          this.audio.resetSchedule();
        }
      }
    } else {
      this.beginRampPass({ fresh: true });
    }

    this.notifyTime();
  }

  /** Select bars `[from, to]` (0-based, inclusive) and repeat only them. */
  setLoopBars(from: unknown, to: unknown): void {
    const bounds = applyLoopBars(from, to, {
      barCount: this.barCount,
      barSeconds: this.barSeconds,
      duration: this.duration,
    });
    if (!bounds) return;

    this.loop = true;
    this.setLoopBounds(bounds);
    this.notifyLoop("range");

    if (this.playing) {
      this.startLoop(this.clock(), this.loopStart, { fresh: true });
    } else {
      this.beginRampPass({ fresh: true });
      this.seekTo(this.loopStart);
    }

    this.notifyTime();
  }

  /** Drop the range selection: the repeat covers the whole song again. */
  clearLoopBars(): void {
    this.setLoopBounds(applyWholeSongLoop(this.duration));
    this.loop = true;
    this.notifyLoop("whole");

    if (this.playing) {
      this.startLoop(this.clock(), this.loopStart, { fresh: true });
    } else {
      this.beginRampPass({ fresh: true });
    }

    this.notifyTime();
  }

  /** Stop both the repeat and the ramp training, keeping the speed at 100 %. */
  private stopLoopAndRamp(): void {
    this.loop = false;
    this.rampEnabled = false;
    this.rampPass = 0;
    this.notifyLoop("ramp-off");

    // Rebasing the clock through `changeSpeed()` keeps the playhead in place.
    if (this.playing) {
      this.changeSpeed(1);
    } else {
      this.setSpeed(1);
    }

    this.notifyTime();
  }

  /* ───────────────────────── speed ───────────────────────── */

  /**
   * Set the speed of the pass. While playing the clock is rebased and the
   * scheduler dropped, so the position does not jump and the notes in flight
   * are not retriggered.
   */
  changeSpeed(value: unknown): void {
    const raw = Number(value) || 1;
    // Clamp to the ramp range and drop float noise from percents.
    const speed = Math.max(SPEED_MIN, Math.min(SPEED_MAX, Math.round(raw * 100))) / 100;

    if (this.playing) {
      this.time = Math.max(0, Math.min(this.duration, this.getSongTime()));
      this.songStart = this.time;
      this.ctxStart = this.clock();
      this.audio.resetSchedule();
    }

    this.setSpeed(speed);
    this.notifyTime();
  }

  /**
   * Speed picked by the user. A manual pick overrides the trainer, so the ramp
   * has to stop: otherwise the next pass would rewrite it. Unlike
   * `setRampEnabled(false)` it keeps the chosen speed, the playhead and the
   * repeat.
   */
  changeSpeedFromUser(value: unknown): void {
    if (this.rampEnabled) {
      this.rampEnabled = false;
      this.rampPass = 0;
    }

    this.changeSpeed(value);
  }

  /** Speed for the current pass; also the notification of a ramp step. */
  private applyRampSpeed(): void {
    if (this.rampEnabled) {
      this.setSpeed(rampSpeedAt(this.rampPass, this.ramp));
    }
  }

  /**
   * Start a training cycle (`fresh`) or advance to the next pass. A fresh start
   * begins at the minimum speed; every normal wrap adds one step.
   */
  private beginRampPass({ fresh = false }: { fresh?: boolean } = {}): void {
    if (fresh) {
      this.rampPass = 0;
    } else if (this.rampEnabled && this.loop) {
      this.rampPass += 1;
    }

    this.applyRampSpeed();
    this.notifyPass();
  }

  setRampEnabled(enabled: boolean): void {
    this.rampEnabled = Boolean(enabled);
    this.rampPass = 0;

    if (this.rampEnabled) {
      this.applyRampSpeed();

      // The ramp only makes sense while looping.
      const hadLoop = this.loop;
      if (!this.loop) this.toggleLoop();
      if (hadLoop) this.notifyPass();
    } else {
      // Turning the trainer off returns to normal speed, not the last pass.
      this.setSpeed(1);
    }

    this.seekTo(this.loopStart); // show the start of the pass, even when paused
  }

  /**
   * Re-plan the running pass at the speed the ramp just produced.
   *
   * Re-planning rebases the clock and drops the scheduler, so sounding voices
   * are cut and the notes already in flight are not retriggered: it must happen
   * only when the speed really changed. The ramp sliders fire `input` on every
   * pixel of a drag, and with the ramp off the speed does not change at all, so
   * an unconditional call would stutter the sound on each of those events.
   */
  private replanIfSpeedChanged(previousSpeed: number): void {
    if (!this.playing) return;
    if (Math.round(previousSpeed * 100) === Math.round(this.speed * 100)) return;
    this.changeSpeed(this.speed);
  }

  setRampRange({ min, max }: { min?: unknown; max?: unknown } = {}): void {
    const ramp = normalizeRamp({
      min: min ?? this.ramp.min,
      max: max ?? this.ramp.max,
      step: this.ramp.step,
    });
    const previousSpeed = this.speed;
    this.ramp = ramp;
    this.rampPass = 0;
    this.applyRampSpeed();

    this.replanIfSpeedChanged(previousSpeed);
  }

  setRampStep(step: unknown): void {
    const ramp = normalizeRamp({ min: this.ramp.min, max: this.ramp.max, step });
    const previousSpeed = this.speed;
    this.ramp = ramp;
    this.rampPass = 0;
    this.applyRampSpeed();

    this.replanIfSpeedChanged(previousSpeed);
  }

  resetRamp(): void {
    const previousSpeed = this.speed;
    this.rampPass = 0;
    this.applyRampSpeed();

    this.replanIfSpeedChanged(previousSpeed);
    this.notifyPass();
  }

  /* ───────────────────────── soundfont ───────────────────────── */

  /** True when the bank of the loaded track is already in the worklet. */
  isSoundfontReady(): boolean {
    return this.loadedBank !== null && this.loadedBank === this.bank?.url;
  }

  /**
   * Download and load the bank of the track. Concurrent calls share one
   * in-flight request, so a quick "play" cannot start two downloads. A failed
   * load stops playback instead of showing a mute animation: the page gets
   * `onError("bank")` (or `"audio"` when the browser has no AudioContext).
   */
  async ensureSoundfont(): Promise<boolean> {
    const url = this.bank?.url ?? null;

    if (!url) {
      this.events.onError?.("bank");
      return false;
    }

    if (this.isSoundfontReady()) return true;

    if (this.bankTask) {
      try {
        await this.bankTask;
      } catch {
        // The first caller already reported the failure.
      }
      return this.isSoundfontReady();
    }

    const task = this.audio.load({ url, id: this.bank?.id });
    this.bankTask = task;

    try {
      await task;
      this.loadedBank = url;
      return true;
    } catch (error) {
      this.events.onError?.(
        error instanceof PracticeAudioError && error.code === "audio_unsupported"
          ? "audio"
          : "bank",
      );
      return false;
    } finally {
      this.bankTask = null;
    }
  }

  /* ───────────────────────── helpers ───────────────────────── */

  /** Notes must not start past the loop range, otherwise the lookahead leaks. */
  scheduleEndTime(): number {
    return this.loop && this.loopBars ? this.loopEnd : Infinity;
  }

  private setLoopBounds({ loopBars, loopStart, loopEnd }: LoopBounds): void {
    this.loopBars = loopBars;
    this.loopStart = loopStart;
    this.loopEnd = loopEnd;
  }

  private applyWholeSongBound(): void {
    this.setLoopBounds(applyWholeSongLoop(this.duration));
  }

  /** Assign the speed; the page is told only when the value really changed. */
  private setSpeed(speed: number): void {
    const previous = Math.round(this.speed * 100);
    this.speed = speed;
    const percent = Math.round(speed * 100);

    if (percent !== previous || this.rampEnabled) {
      this.notifySpeed();
    }
  }

  /** Stop the clock without touching the field: pause, finish, new song. */
  private stopClock(): void {
    this.playing = false;
  }

  private notifyTime(): void {
    this.events.onTime?.(this.time);
  }

  private notifyState(): void {
    this.events.onState?.(this);
  }

  private notifyLoop(reason: LoopReason): void {
    this.events.onLoop?.({
      enabled: this.loop,
      loopBars: this.loopBars,
      loopStart: this.loopStart,
      loopEnd: this.loopEnd,
      reason,
    });
  }

  private notifySpeed(): void {
    this.events.onSpeed?.({
      percent: Math.round(this.speed * 100),
      ramp: this.rampEnabled,
      pass: this.rampPass,
    });
  }

  private notifyPass(): void {
    if (!this.rampEnabled) return;
    this.events.onPass?.({
      percent: Math.round(this.speed * 100),
      pass: this.rampPass,
    });
  }
}

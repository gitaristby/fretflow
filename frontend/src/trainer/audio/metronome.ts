// Metronome of the practice screen: a soft wood-like click on every beat of
// the song grid.
//
// The grid is the song's own bars (`barSeconds` / `beatsPerBar`), so the click
// lines up with notes and survives speed changes, seeks and the A–B loop: the
// transport resets this schedule whenever it rebases its clock. Beats are
// planned with a short lookahead and timers, the same way `scheduler.ts` plans
// notes, and the click itself is synthesised with plain Web Audio nodes so it
// needs no SoundFont bank.

/** Mode of the metronome; the panel holds the user's choice. */
export type MetronomeMode = "off" | "sound" | "sound-pulse";

/** Metronome modes in the order the select shows them. */
export const METRONOME_MODES: readonly MetronomeMode[] = [
  "off",
  "sound",
  "sound-pulse",
];

export function normalizeMetronomeMode(value: unknown): MetronomeMode {
  return value === "sound" || value === "sound-pulse" ? value : "off";
}

/** Default click volume in percent; 100 % is three times the original level. */
export const DEFAULT_METRONOME_VOLUME = 100;

/** Original click levels at 100 % / 3 volume. */
const CLICK_BODY_GAIN = 0.16;
const CLICK_TRANSIENT_GAIN = 0.09;

/** How far ahead beats are planned, in seconds of real time. */
const LOOKAHEAD_SECONDS = 0.32;

/** A beat this close to `songTime` is still considered upcoming. */
const PAST_EPSILON = 0.05;

export class Metronome {
  private mode: MetronomeMode = "off";
  private volume = DEFAULT_METRONOME_VOLUME;
  private beatSeconds = 0;
  private nextBeat: number | null = null;
  private timers = new Set<ReturnType<typeof setTimeout>>();
  private generation = 0;
  private noiseBuffer: AudioBuffer | null = null;

  constructor(
    private readonly ctx: AudioContext,
    private readonly destination: AudioNode,
    private readonly onBeat?: () => void,
  ) {}

  setMode(mode: MetronomeMode): void {
    if (this.mode === mode) return;

    const wasOff = this.mode === "off";
    this.mode = mode;

    if (mode === "off") {
      this.clearTimers();
      this.nextBeat = null;
    } else if (wasOff) {
      // Turning the metronome on mid-song starts from the next beat.
      this.nextBeat = null;
      this.clearTimers();
    }
    // sound <-> sound-pulse keeps already planned clicks.
  }

  setVolume(volume: number): void {
    const next = Number.isFinite(volume) ? volume : DEFAULT_METRONOME_VOLUME;
    this.volume = Math.max(0, Math.min(100, next));
  }

  setMeter(barSeconds: number, beatsPerBar: number): void {
    const next = beatsPerBar > 0 ? barSeconds / beatsPerBar : 0;
    const safe = Number.isFinite(next) && next > 0 ? next : 0;
    if (safe === this.beatSeconds) return;

    this.beatSeconds = safe;
    this.nextBeat = null;
    this.clearTimers();
  }

  /**
   * Plan clicks up to the lookahead horizon. `endTime` is the exclusive upper
   * bound of the repeat range: the click never leaks past the bar line.
   */
  schedule(songTime: number, speed = 1, endTime = Infinity): void {
    if (this.mode === "off" || !(this.beatSeconds > 0)) return;

    const rate = speed > 0 ? speed : 1;
    const horizon = songTime + LOOKAHEAD_SECONDS;

    if (this.nextBeat === null) {
      const index = Math.ceil((songTime - PAST_EPSILON) / this.beatSeconds);
      this.nextBeat = Math.max(0, index);
    }

    while (this.nextBeat * this.beatSeconds <= horizon) {
      const beatTime = this.nextBeat * this.beatSeconds;
      if (beatTime >= endTime) break;
      this.nextBeat += 1;

      if (beatTime < songTime - PAST_EPSILON) continue;

      const delayMs = Math.max(0, (beatTime - songTime) / rate) * 1000;
      this.addTimer(() => this.startClick(), delayMs);
    }
  }

  /** Forget the planned clicks, e.g. after a seek, speed change or loop wrap. */
  reset(): void {
    this.clearTimers();
    this.nextBeat = null;
  }

  /** Stop the clicks without forgetting the grid (pause or finish). */
  stop(): void {
    this.clearTimers();
    this.nextBeat = null;
  }

  dispose(): void {
    this.stop();
    this.noiseBuffer = null;
  }

  private addTimer(run: () => void, delayMs: number): void {
    const generation = this.generation;
    const timer = setTimeout(() => {
      this.timers.delete(timer);
      if (generation !== this.generation || this.mode === "off") return;
      run();
    }, delayMs);
    this.timers.add(timer);
  }

  private clearTimers(): void {
    this.generation += 1;
    for (const timer of this.timers) clearTimeout(timer);
    this.timers.clear();
  }

  /**
   * One wood-like knock: a short triangle body that drops in pitch plus a
   * tiny band-passed noise transient. Kept deliberately quiet: the master gain
   * (volume and mute) sits downstream, and the click itself peaks below 0.2.
   */
  private startClick(): void {
    this.onBeat?.();

    const ctx = this.ctx;
    const now = ctx.currentTime;
    // 100 % of the setting is three times the original click level.
    const level = (this.volume / 100) * 3;

    const body = ctx.createOscillator();
    body.type = "triangle";
    body.frequency.setValueAtTime(560, now);
    body.frequency.exponentialRampToValueAtTime(240, now + 0.045);
    const bodyGain = ctx.createGain();
    bodyGain.gain.setValueAtTime(0.0001, now);
    bodyGain.gain.exponentialRampToValueAtTime(CLICK_BODY_GAIN * level, now + 0.004);
    bodyGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.085);
    body.connect(bodyGain);
    bodyGain.connect(this.destination);
    body.start(now);
    body.stop(now + 0.1);

    const transient = ctx.createBufferSource();
    transient.buffer = this.noiseBufferFor(ctx);
    const filter = ctx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = 1400;
    filter.Q.value = 1.1;
    const transientGain = ctx.createGain();
    transientGain.gain.setValueAtTime(CLICK_TRANSIENT_GAIN * level, now);
    transientGain.gain.exponentialRampToValueAtTime(0.0001, now + 0.03);
    transient.connect(filter);
    filter.connect(transientGain);
    transientGain.connect(this.destination);
    transient.start(now);
    transient.stop(now + 0.04);
  }

  private noiseBufferFor(ctx: AudioContext): AudioBuffer {
    if (this.noiseBuffer && this.noiseBuffer.sampleRate === ctx.sampleRate) {
      return this.noiseBuffer;
    }

    const length = Math.max(1, Math.floor(ctx.sampleRate * 0.03));
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let index = 0; index < length; index += 1) {
      data[index] = (Math.random() * 2 - 1) * (1 - index / length);
    }
    this.noiseBuffer = buffer;
    return buffer;
  }
}

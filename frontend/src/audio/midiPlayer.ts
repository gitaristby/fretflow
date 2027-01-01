// Minimal MIDI listening engine for the catalog cards.
//
// The browser cannot play a `.mid` file directly, so the hub parses it with the
// same SoundFont synth the trainer uses. The engine is intentionally small: a
// bank, one sequencer plus play/pause and seek. `playbackRate` changes the
// tempo live, without reloading the file or restarting the sequence.
//
// The stored MIDI carries the track's `bpm` in `set_tempo`, so a rate of 1 is
// the track's own tempo; the slider only scales from there.

import { createSynth, loadBank } from "@/audio/soundfont";
import { Sequencer, WorkletSynthesizer } from "spessasynth_lib";
import processorUrl from "spessasynth_lib/dist/spessasynth_processor.min.js?url";

import { clampRate, clampVolume } from "@/constants/player";

export type PlayerErrorCode =
  | "audio_unsupported"
  | "audio_worklet"
  | "bank_failed"
  | "midi_failed";

export class PlayerError extends Error {
  readonly code: PlayerErrorCode;

  constructor(code: PlayerErrorCode) {
    super(code);
    this.name = "PlayerError";
    this.code = code;
  }
}

export class MidiPlayerEngine {
  private ctx: AudioContext | null = null;
  private synth: WorkletSynthesizer | null = null;
  private sequencer: Sequencer | null = null;
  private master: GainNode | null = null;
  private bankUrl = "";
  private rate = 1;
  private loop = false;
  private volume = 1;
  // Context state changes are async and must stay ordered: a quick
  // pause/resume pair must not leave the context suspended after play().
  private contextTask: Promise<void> = Promise.resolve();

  get currentTime(): number {
    return this.sequencer?.currentTime ?? 0;
  }

  get duration(): number {
    return this.sequencer?.duration ?? 0;
  }

  get finished(): boolean {
    return this.sequencer?.isFinished ?? false;
  }

  get paused(): boolean {
    return this.sequencer?.paused ?? true;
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

  private async ensureContext(): Promise<AudioContext> {
    if (this.ctx) {
      await this.resume();
      return this.ctx;
    }

    const AudioContextClass =
      window.AudioContext ??
      (window as Window & { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioContextClass) throw new PlayerError("audio_unsupported");

    const ctx = new AudioContextClass();
    if (!ctx.audioWorklet) {
      await ctx.close();
      throw new PlayerError("audio_worklet");
    }

    try {
      const master = ctx.createGain();
      master.gain.value = this.volume;
      master.connect(ctx.destination);
      // The worklet and the bank are loaded by the shared module, so the hub
      // player, the trainer and the import preview share one rule for both.
      const synth = await createSynth(ctx, WorkletSynthesizer, {
        workletUrl: processorUrl,
        destination: master,
      });

      this.ctx = ctx;
      this.synth = synth;
      this.master = master;
      this.sequencer = new Sequencer(synth);
      this.sequencer.loopCount = this.loop ? Infinity : 0;
      this.sequencer.skipToFirstNoteOn = false;
      this.sequencer.playbackRate = this.rate;
      return ctx;
    } catch (error) {
      await ctx.close();
      if (error instanceof PlayerError) throw error;
      throw new PlayerError("audio_worklet");
    }
  }

  private async ensureBank(url: string): Promise<void> {
    if (!this.synth) throw new PlayerError("audio_worklet");
    if (!url) throw new PlayerError("bank_failed");
    if (this.bankUrl === url) return;

    // A different bank invalidates the loaded one; load it before the MIDI.
    try {
      await loadBank(this.synth, url);
    } catch {
      throw new PlayerError("bank_failed");
    }
    this.bankUrl = url;
  }

  async load(
    bankUrl: string,
    midiUrl: string,
    fileName: string,
  ): Promise<void> {
    await this.ensureContext();
    await this.ensureBank(bankUrl);

    if (!this.sequencer) throw new PlayerError("audio_worklet");
    this.sequencer.pause();
    this.synth?.stopAll(true);

    const response = await fetch(midiUrl, { credentials: "include" });
    if (!response.ok) throw new PlayerError("midi_failed");
    const binary = await response.arrayBuffer();

    // `skipToFirstNoteOn = false` keeps the intro/pickup silence as written.
    this.sequencer.loadNewSongList([{ binary, fileName }]);
    this.sequencer.playbackRate = this.rate;
  }

  async play(): Promise<void> {
    const sequencer = this.sequencer;
    if (!sequencer) return;
    // A paused track suspends its context so the audio output does not keep
    // the computer awake; playback must resume it first.
    await this.resume();
    if (this.sequencer !== sequencer) return;
    if (sequencer.isFinished) sequencer.currentTime = 0;
    sequencer.play();
  }

  /**
   * Resume a context the browser started suspended.
   *
   * `play()` connects to a running context, so a caller whose click happened
   * somewhere else (the generator form lives in a frame) unlocks the audio on
   * the next gesture in this document instead of staying silent.
   */
  async resume(): Promise<void> {
    await this.queueContext(async (ctx) => {
      if (ctx.state === "suspended") await ctx.resume();
    });
  }

  private suspendContext(): void {
    void this.queueContext(async (ctx) => {
      if (ctx.state === "running") await ctx.suspend();
    });
  }

  pause(): void {
    this.sequencer?.pause();
    this.suspendContext();
  }

  setRate(rate: number): void {
    this.rate = clampRate(rate);
    if (this.sequencer) this.sequencer.playbackRate = this.rate;
  }

  /** Repeat the track forever; `false` stops after the last event. */
  setLoop(enabled: boolean): void {
    this.loop = enabled;
    if (this.sequencer) this.sequencer.loopCount = enabled ? Infinity : 0;
  }

  /** Master volume as a share of full gain; `0` is silence. */
  setVolume(volume: number): void {
    this.volume = clampVolume(volume);
    if (this.master) this.master.gain.value = this.volume;
  }

  /** Jump to `seconds`; a playing sequencer continues from the new position. */
  seek(seconds: number): void {
    const sequencer = this.sequencer;
    if (!sequencer) return;
    const limit = sequencer.duration > 0 ? sequencer.duration : seconds;
    const target = Math.min(Math.max(0, seconds), limit);
    try {
      sequencer.currentTime = target;
    } catch {
      // A song that failed to load has no timeline to seek yet.
    }
  }

  stop(): void {
    const sequencer = this.sequencer;
    if (sequencer) {
      sequencer.pause();
      try {
        sequencer.currentTime = 0;
      } catch {
        // A song that failed to load has no time to seek yet.
      }
    }
    this.synth?.stopAll(true);
    this.suspendContext();
  }

  dispose(): void {
    this.stop();
    try {
      this.synth?.destroy();
    } catch {
      // The worklet may already be gone.
    }
    if (this.ctx) {
      void this.ctx.close();
    }
    this.sequencer = null;
    this.synth = null;
    this.master = null;
    this.ctx = null;
    this.bankUrl = "";
  }
}

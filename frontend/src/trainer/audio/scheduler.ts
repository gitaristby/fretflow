// Note scheduler of the practice screen: a small wrapper around
// spessasynth_lib that plays a General MIDI SoundFont bank.
//
// The bank and the worklet are created by `@/audio/soundfont`, so the hub
// player, the import preview and the trainer load audio the same way.
//
// The worklet has its own clock, so notes are planned with timers: unlike
// audio-clock events they can be cancelled reliably when the user pauses, seeks
// or changes the speed.
//
// Two rules of the port: the engine builds no user-facing text (errors carry a
// code of `./errors.ts`), and it never decides about the current position — it
// is given `songTime`, `speed` and the loop's `endTime`.

import { createSynth, loadBank, WorkletUnavailableError } from "@/audio/soundfont";
import { WorkletSynthesizer } from "spessasynth_lib";
import processorUrl from "spessasynth_lib/dist/spessasynth_processor.min.js?url";

import { PracticeAudioError } from "./errors";
import type { AudioNote } from "./notes";

/**
 * How far ahead notes are handed to the synth.
 *
 * The timer is set at the last moment before the note starts, so a scheduled
 * note costs one timer of at most `LOOKAHEAD_SECONDS` delay; a longer horizon
 * would keep stale timers alive across a pause.
 */
export const LOOKAHEAD_SECONDS = 0.32;

/** Notes that ended this long ago are already over and are never restarted. */
export const PAST_EPSILON = 0.08;

/** Where `load` puts the synth and which bank it plays. */
export interface SoundfontLoadOptions {
  /** The track's bank: `/soundfont/{bank}-{sha8}.sf2`. */
  url: string;
  /** Cache key of the bank inside the synth's bank manager. */
  id?: string;
}

/** The subset of the worklet synth the scheduler drives. */
type Synth = WorkletSynthesizer;

export class SoundfontScheduler {
  private ctx: AudioContext | null = null;
  private synth: Synth | null = null;
  private bankUrl = "";
  private notes: AudioNote[] = [];

  // Timers are planned per note, so a pause must be able to drop them all:
  // `generation` is the epoch captured by every timer it belongs to.
  private timers = new Set<ReturnType<typeof setTimeout>>();
  // Timers of each note (onset and release), so a tightened loop bound can
  // drop future notes without cutting the ones already sounding.
  private noteTimers = new Map<AudioNote, Set<ReturnType<typeof setTimeout>>>();
  private generation = 0;

  /** Signature of the programs/volumes last written to the synth. */
  private channelSignature = "";
  /** Playing voices per `channel:midi`, so overlapping notes do not cut off. */
  private activeCounts = new Map<string, number>();

  private melodyLevel = 1;
  private melodyTrack: number | null = null;

  /** URL of the bank the synth holds, so `load` can skip a repeated request. */
  get loadedUrl(): string {
    return this.bankUrl;
  }

  /**
   * Creates the synth on `ctx`, connected to `destination`, and loads the bank.
   * A repeated call with the same URL is a no-op.
   */
  async load(
    ctx: AudioContext,
    destination: AudioNode,
    { url, id }: SoundfontLoadOptions,
  ): Promise<void> {
    if (this.synth && this.bankUrl === url) return;

    this.ctx = ctx;
    this.dispose();

    try {
      // The worklet and the bank come from the shared module, so the hub, the
      // trainer and the import preview load audio the same way.
      const synth = await createSynth(ctx, WorkletSynthesizer, {
        workletUrl: processorUrl,
        destination,
      });
      this.synth = synth;

      await loadBank(synth, url, { id });

      this.bankUrl = url;
      this.channelSignature = "";
      this.setChannelPrograms(this.notes);
    } catch (error) {
      this.dispose();
      if (error instanceof WorkletUnavailableError) {
        throw new PracticeAudioError("audio_worklet");
      }
      // Missing file, 404, HTML instead of an `.sf2`: all the same to the page.
      throw new PracticeAudioError("bank_failed");
    }
  }

  setNotes(notes: AudioNote[]): void {
    this.notes = notes;
    this.setChannelPrograms(notes);
  }

  /**
   * Sends program and bank settings for every track channel. Cheap and
   * idempotent, so it is safe to call whenever the note list is rebuilt.
   */
  private setChannelPrograms(notes: AudioNote[]): void {
    if (!this.synth) return;

    const channels = new Map<
      string,
      { note: AudioNote; volume: number }
    >();
    for (const note of notes) {
      // The level is part of the key, so a changed melody level resends CC7.
      // Only the displayed track is softened; `melodyTrack` follows the track
      // chooser, so switching tracks moves the level with it.
      const level =
        this.melodyTrack !== null && note.trackIndex === this.melodyTrack
          ? this.melodyLevel
          : 1;
      // Full channel volume, not the GM default of 100: the hub's MIDI files
      // carry CC7 = 127, and the catalog player sends those controllers as
      // written. Anything below 127 made the same file quieter here.
      const volume = Math.round(127 * level);
      channels.set(`${note.channel}:${note.program}:${volume}`, { note, volume });
    }

    // The map holds one entry per channel, so the signature is not growing on
    // every call: a second `setChannelPrograms` with the same notes is a no-op.
    const signature = [...channels.keys()].join("|");
    if (signature === this.channelSignature) return;
    this.channelSignature = signature;

    for (const { note, volume } of channels.values()) {
      const channel = note.channel;
      this.synth.programChange(channel, note.program);
      this.synth.controllerChange(channel, 7, volume); // channel volume
      this.synth.controllerChange(channel, 10, 64); // centre pan
    }
  }

  /** CC7 applies to sounding voices immediately, so no note restart is needed. */
  setMelodyLevel(level: number): void {
    this.melodyLevel = Math.max(0, Math.min(1, level));
    this.channelSignature = "";
    this.setChannelPrograms(this.notes);
  }

  /** Index of the track shown on the fretboard; `null` softens nothing. */
  setMelodyTrack(index: number | null): void {
    this.melodyTrack = Number.isInteger(index) ? index : null;
    this.channelSignature = "";
    this.setChannelPrograms(this.notes);
  }

  /** `endTime` (exclusive) stops note-ons at the loop bar line. */
  schedule(songTime: number, speed = 1, endTime = Infinity): void {
    if (!this.synth || !this.ctx) return;

    const horizon = songTime + LOOKAHEAD_SECONDS;

    for (const note of this.notes) {
      if (!note._scheduled) {
        if (note.time >= endTime) continue;

        if (note.time + note.duration < songTime - PAST_EPSILON) {
          note._scheduled = true;
          note._scheduledOff = true;
          continue;
        }

        if (note.time < songTime - PAST_EPSILON) {
          // Resumed in the middle of a sustained note: never retrigger it.
          note._scheduled = true;
        } else if (note.time <= horizon) {
          note._scheduled = true;
          const delay = Math.max(0, (note.time - songTime) / speed);
          this.addTimer(() => this.startNote(note), delay, note);
        }
      }

      if (!note._scheduledOff) {
        const end = note.time + note.duration;
        if (end <= horizon) {
          note._scheduledOff = true;
          const delay = Math.max(0, (end - songTime) / speed);
          this.addTimer(() => this.stopNote(note), delay, note);
        }
      }
    }
  }

  /**
   * Drop only the notes that have not started yet and begin at or after
   * `endTime`. Sounding voices keep playing, so turning the repeat on does not
   * cut the melody; the next `schedule` skips these notes while the bound is
   * finite and plans them again once the repeat is off.
   */
  cancelFrom(endTime: number): void {
    if (!Number.isFinite(endTime)) return;

    for (const [note, timers] of this.noteTimers) {
      if (note.time < endTime) continue;

      for (const timer of timers) {
        clearTimeout(timer);
        this.timers.delete(timer);
      }
      this.noteTimers.delete(note);
      note._scheduled = false;
      note._scheduledOff = false;
    }
  }

  private startNote(note: AudioNote): void {
    if (!this.synth) return;

    const key = `${note.channel}:${note.midi}`;
    this.activeCounts.set(key, (this.activeCounts.get(key) ?? 0) + 1);

    const velocity = Math.round(
      Math.max(0, Math.min(1, note.velocity ?? 0.8)) * 127,
    );
    this.synth.noteOn(note.channel, note.midi, Math.max(1, velocity));
  }

  private stopNote(note: AudioNote): void {
    if (!this.synth) return;

    const key = `${note.channel}:${note.midi}`;
    const count = this.activeCounts.get(key) ?? 0;

    // Overlapping notes with the same pitch on one channel must not cut each
    // other off: release the sample only when the last one ends.
    if (count <= 1) {
      this.activeCounts.delete(key);
      this.synth.noteOff(note.channel, note.midi);
    } else {
      this.activeCounts.set(key, count - 1);
    }
  }

  private addTimer(
    callback: () => void,
    delaySeconds: number,
    note?: AudioNote,
  ): void {
    const generation = this.generation;
    const timer = setTimeout(() => {
      this.timers.delete(timer);
      if (note) this.forgetNoteTimer(note, timer);
      if (generation !== this.generation) return;
      callback();
    }, Math.max(0, delaySeconds * 1000));

    this.timers.add(timer);
    if (!note) return;

    const timers = this.noteTimers.get(note) ?? new Set();
    timers.add(timer);
    this.noteTimers.set(note, timers);
  }

  private forgetNoteTimer(note: AudioNote, timer: ReturnType<typeof setTimeout>): void {
    const timers = this.noteTimers.get(note);
    if (!timers) return;

    timers.delete(timer);
    if (timers.size === 0) this.noteTimers.delete(note);
  }

  private clearTimers(): void {
    for (const timer of this.timers) clearTimeout(timer);
    this.timers.clear();
    this.noteTimers.clear();
  }

  /** Silences everything now and invalidates every timer already planned. */
  stopAll(): void {
    this.generation += 1;
    this.clearTimers();
    this.activeCounts.clear();

    if (!this.synth) return;

    try {
      this.synth.stopAll(true);
    } catch {
      // The worklet may already be gone.
    }
  }

  /** Pause/seek hook: a reset is a stop plus a fresh plan on the next tick. */
  reset(): void {
    this.stopAll();
  }

  dispose(): void {
    this.stopAll();

    if (this.synth) {
      try {
        this.synth.destroy();
      } catch {
        // Already destroyed.
      }
      this.synth = null;
    }

    this.bankUrl = "";
    this.channelSignature = "";
    this.notes = [];
  }
}

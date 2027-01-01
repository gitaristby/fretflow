// Preview audio of the import page: solo a voice or play every voice of the
// file, with play/stop only.
//
// The synth and the SoundFont bank are loaded through `@/audio/soundfont`, the
// same rule the hub player and the practice page use. The playback plan is a
// pure function so the tests can check scheduling without Web Audio.

import { createSynth, loadBank } from "@/audio/soundfont";
import { WorkletSynthesizer } from "spessasynth_lib";
import processorUrl from "spessasynth_lib/dist/spessasynth_processor.min.js?url";

import type { ImporterVoice } from "./midi";

const START_DELAY_SECONDS = 0.15;
const LOOKAHEAD_SECONDS = 0.25;
const TICK_MS = 40;
const TAIL_SECONDS = 0.4;
const MELODIC_CHANNELS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15];

export interface PlaybackChannelPlan {
  voiceId: string;
  channel: number;
  program: number;
  isDrums: boolean;
}

export interface PlaybackEvent {
  type: "on" | "off";
  time: number;
  channel: number;
  midi: number;
  velocity: number;
}

export interface PlaybackPlan {
  channelPlans: PlaybackChannelPlan[];
  events: PlaybackEvent[];
  duration: number;
}

type PlayableVoice = Pick<
  ImporterVoice,
  "id" | "program" | "isDrums" | "notes"
>;

/**
 * Builds channel assignments and a time-sorted event list for the given voices.
 */
export function buildPlaybackPlan(
  voices: readonly PlayableVoice[],
): PlaybackPlan {
  const channelPlans: PlaybackChannelPlan[] = [];
  const events: PlaybackEvent[] = [];
  const channelByProgram = new Map<number, number>();
  let melodicIndex = 0;
  let duration = 0;

  for (const voice of voices) {
    if (!voice.notes?.length) {
      continue;
    }

    let channel = 9;
    if (!voice.isDrums) {
      const existing = channelByProgram.get(voice.program);
      if (existing !== undefined) {
        channel = existing;
      } else {
        channel = MELODIC_CHANNELS[melodicIndex % MELODIC_CHANNELS.length];
        melodicIndex += 1;
        channelByProgram.set(voice.program, channel);
      }
    }

    channelPlans.push({
      voiceId: voice.id,
      channel,
      program: voice.program,
      isDrums: voice.isDrums,
    });

    for (const note of voice.notes) {
      const velocity = Math.max(1, Math.min(127, note.velocity));
      const end = note.time + note.duration;
      events.push({
        type: "on",
        time: note.time,
        channel,
        midi: note.midi,
        velocity,
      });
      events.push({
        type: "off",
        time: end,
        channel,
        midi: note.midi,
        velocity: 0,
      });
      duration = Math.max(duration, end);
    }
  }

  events.sort((left, right) => {
    if (left.time !== right.time) {
      return left.time - right.time;
    }
    if (left.type !== right.type) {
      return left.type === "off" ? -1 : 1;
    }
    return left.midi - right.midi;
  });

  return { channelPlans, events, duration };
}

export interface PreviewAudioOptions {
  sfUrl: string;
  onUnavailable?: (reason?: unknown) => void;
  onEnded?: () => void;
}

export class PreviewAudio {
  private readonly sfUrl: string;
  private readonly onUnavailable: (reason?: unknown) => void;
  private readonly onEnded: () => void;

  private context: AudioContext | null = null;
  private synth: WorkletSynthesizer | null = null;
  private ready = false;
  private readyPromise: Promise<void> | null = null;
  private failed = false;
  private token = 0;

  private events: PlaybackEvent[] = [];
  private eventIndex = 0;
  private baseTime = 0;
  private endTime = 0;
  private timer: ReturnType<typeof setInterval> | null = null;
  private playing = false;

  constructor({ sfUrl, onUnavailable, onEnded }: PreviewAudioOptions) {
    this.sfUrl = sfUrl || "";
    this.onUnavailable = onUnavailable ?? (() => {});
    this.onEnded = onEnded ?? (() => {});
  }

  canAttempt(): boolean {
    return Boolean(this.sfUrl) && hasAudioContext() && !this.failed;
  }

  private async initialize(): Promise<void> {
    const AudioContextClass =
      window.AudioContext ??
      (window as Window & { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!this.sfUrl || !AudioContextClass) {
      throw new Error("audio-unavailable");
    }

    // Create the context synchronously in the click handler so autoplay rules
    // allow it. Everything after this point may await.
    const context = new AudioContextClass();
    this.context = context;

    try {
      await context.resume();

      const synth = await createSynth(context, WorkletSynthesizer, {
        workletUrl: processorUrl,
        destination: context.destination,
      });
      this.synth = synth;
      await loadBank(synth, this.sfUrl, { id: "fretflow-full" });

      this.ready = true;
    } catch (error) {
      this.ready = false;
      if (this.synth) {
        try {
          this.synth.destroy();
        } catch {
          // The synth may already be partially destroyed.
        }
        this.synth = null;
      }
      if (this.context) {
        try {
          void this.context.close();
        } catch {
          // The context may already be closed.
        }
        this.context = null;
      }
      throw error;
    }
  }

  private async ensureReady(): Promise<void> {
    if (this.failed) {
      throw new Error("audio-unavailable");
    }
    if (this.ready) {
      return;
    }
    if (!this.readyPromise) {
      this.readyPromise = this.initialize().catch((error: unknown) => {
        this.failed = true;
        this.onUnavailable(error);
        throw error;
      });
    }
    await this.readyPromise;
  }

  /**
   * Starts playback of the given voices. Returns false when the request was
   * superseded by stop() or when the audio backend is unavailable.
   */
  async play(voices: readonly PlayableVoice[]): Promise<boolean> {
    const token = ++this.token;
    if (!this.sfUrl) {
      return false;
    }

    try {
      await this.ensureReady();
    } catch {
      return false;
    }

    if (token !== this.token || !this.synth) {
      return false;
    }

    const plan = buildPlaybackPlan(voices);
    if (plan.events.length === 0) {
      return false;
    }

    this.stopScheduler();
    this.synth.stopAll(true);

    this.events = plan.events;
    this.eventIndex = 0;
    this.baseTime = this.synth.currentTime + START_DELAY_SECONDS;
    this.endTime = this.baseTime + plan.duration + TAIL_SECONDS;
    this.playing = true;

    for (const channelPlan of plan.channelPlans) {
      this.synth.programChange(channelPlan.channel, channelPlan.program, {
        time: this.baseTime,
      });
    }

    this.pump();
    this.timer = setInterval(() => this.pump(), TICK_MS);
    return true;
  }

  private pump(): void {
    if (!this.playing || !this.synth) {
      return;
    }

    const now = this.synth.currentTime;
    const horizon = now + LOOKAHEAD_SECONDS;

    while (this.eventIndex < this.events.length) {
      const event = this.events[this.eventIndex];
      const when = this.baseTime + event.time;
      if (when > horizon) {
        break;
      }
      this.eventIndex += 1;
      if (event.type === "on") {
        this.synth.noteOn(event.channel, event.midi, event.velocity, {
          time: when,
        });
      } else {
        this.synth.noteOff(event.channel, event.midi, { time: when });
      }
    }

    if (now >= this.endTime) {
      this.stopScheduler();
      this.playing = false;
      this.onEnded();
    }
  }

  private stopScheduler(): void {
    if (this.timer !== null) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  stop(): void {
    this.token += 1;
    this.stopScheduler();
    this.playing = false;
    if (this.synth) {
      try {
        this.synth.stopAll(true);
      } catch {
        // Stopping a destroyed synth is harmless.
      }
    }
  }

  destroy(): void {
    this.stop();
    if (this.synth) {
      try {
        this.synth.destroy();
      } catch {
        // Ignore a synth that is already gone.
      }
      this.synth = null;
    }
    if (this.context) {
      try {
        void this.context.close();
      } catch {
        // The context may already be closed.
      }
      this.context = null;
    }
    this.ready = false;
    this.readyPromise = null;
  }
}

function hasAudioContext(): boolean {
  return (
    typeof window !== "undefined" &&
    Boolean(
      window.AudioContext ||
        (window as Window & { webkitAudioContext?: typeof AudioContext })
          .webkitAudioContext,
    )
  );
}

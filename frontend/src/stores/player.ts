import { defineStore } from "pinia";
import { computed, ref } from "vue";

import type { Track } from "@/api/types";
import { claimSound, registerSoundSource } from "@/audio/exclusive";
import {
  clampRate,
  clampVolume,
  PLAYER_VOLUME_DEFAULT,
  PLAYER_VOLUME_KEY,
} from "@/constants/player";
import type {
  MidiPlayerEngine,
  PlayerErrorCode,
} from "@/audio/midiPlayer";

export type PlayerStatus = "idle" | "loading" | "playing" | "paused" | "error";

/** Name of this source in the page-wide sound registry (`audio/exclusive.ts`). */
const PLAYER_SOURCE = "player";

/**
 * One MIDI player per page: starting a card stops the previous one, and the
 * SoundFont bank stays loaded while the visitor moves through the catalog.
 *
 * The synth itself is imported on the first listen: a 20-card catalog should
 * not download the worklet and the bank code just to render.
 */
export const usePlayerStore = defineStore("player", () => {
  let engine: MidiPlayerEngine | null = null;

  const activeId = ref<string | null>(null);
  // The dock shows the title and duration of what is playing, so the store
  // keeps the whole track next to its id.
  const activeTrack = ref<Track | null>(null);
  const status = ref<PlayerStatus>("idle");
  const time = ref(0);
  const duration = ref(0);
  const rate = ref(1);
  const loop = ref(false);
  const volume = ref(readVolume());
  const muted = ref(false);
  const error = ref<PlayerErrorCode | null>(null);
  // Compact (landscape phone) layout: the top bar shows play/pause and a passive
  // progress bar, the full transport opens as a sheet under the header. Only
  // that layout reads the flag; the floating dock ignores it.
  const expanded = ref(false);

  function readVolume(): number {
    try {
      const stored = localStorage.getItem(PLAYER_VOLUME_KEY);
      if (stored === null) return PLAYER_VOLUME_DEFAULT;
      return clampVolume(Number(stored));
    } catch {
      return PLAYER_VOLUME_DEFAULT;
    }
  }

  // Mute is a temporary overlay on top of the remembered volume.
  const gain = computed(() => (muted.value ? 0 : volume.value));

  const isActive = computed(() => activeId.value !== null);
  const isPlaying = computed(() => status.value === "playing");

  /**
   * Whether this track can be listened to here at all.
   *
   * Both kinds carry the bank they need: generated tracks fall back from
   * `gen` to `full`, uploaded files always get the full GM bank. A missing
   * bank (`null`) is the only reason a card cannot play, so the rule lives
   * here and a card cannot disagree with the engine about a dead button.
   *
   * Typed as a predicate: after the guard the caller knows `soundfont_url` is
   * a URL, not `string | null`.
   */
  function canPlay(track: Track): track is Track & { soundfont_url: string } {
    return track.soundfont_url !== null;
  }

  // Shared by both layouts: the dock's seek slider and the compact indicator.
  const progress = computed(() =>
    duration.value > 0
      ? Math.min(100, Math.max(0, (time.value / duration.value) * 100))
      : 0,
  );

  let frame = 0;
  // A slow bank/MIDI load must not start after the visitor picked another card.
  let generation = 0;

  function stopFrame(): void {
    if (frame !== 0) {
      cancelAnimationFrame(frame);
      frame = 0;
    }
  }

  function tick(): void {
    if (status.value !== "playing" || !engine) {
      stopFrame();
      return;
    }
    time.value = Math.min(engine.currentTime, duration.value || Infinity);
    if (engine.duration > 0) duration.value = engine.duration;
    if (engine.finished) {
      engine.pause();
      status.value = "idle";
      time.value = duration.value;
      stopFrame();
      return;
    }
    frame = requestAnimationFrame(tick);
  }

  function startFrame(): void {
    stopFrame();
    frame = requestAnimationFrame(tick);
  }

  async function start(track: Track): Promise<void> {
    if (!canPlay(track)) {
      status.value = "error";
      error.value = "bank_failed";
      return;
    }

    // A new card always starts at the track's own tempo: the previous track's
    // speed is a property of that listen, not a page-wide setting.
    if (activeId.value !== track.id) setRate(1);

    // The card is the sound of the page from here on: another engine (the
    // generator's hidden groove preview) stops now, not after the MIDI lands.
    claimSound(PLAYER_SOURCE);

    const token = ++generation;
    stopFrame();
    engine?.stop();
    activeId.value = track.id;
    activeTrack.value = track;
    status.value = "loading";
    time.value = 0;
    duration.value = track.secs;
    error.value = null;

    try {
      const module = await import("@/audio/midiPlayer");
      if (token !== generation) return;
      if (!engine) engine = new module.MidiPlayerEngine();
      engine.setVolume(gain.value);
      await engine.load(
        track.soundfont_url,
        `/api/tracks/${encodeURIComponent(track.id)}/midi`,
        track.title,
      );
      if (token !== generation) return;
      if (engine.duration > 0) duration.value = engine.duration;
      engine.setRate(rate.value);
      engine.setLoop(loop.value);
      await engine.play();
      if (token !== generation) return;
      status.value = "playing";
      startFrame();
    } catch (caught) {
      if (token !== generation) return;
      status.value = "error";
      const { PlayerError } = await import("@/audio/midiPlayer");
      error.value =
        caught instanceof PlayerError ? caught.code : "audio_worklet";
    }
  }

  async function toggle(track: Track): Promise<void> {
    if (activeId.value !== track.id) {
      await start(track);
      return;
    }

    if (status.value === "loading") return;
    if (status.value === "error") {
      await start(track);
      return;
    }
    if (!engine) {
      await start(track);
      return;
    }
    if (status.value === "playing") {
      engine.pause();
      status.value = "paused";
      stopFrame();
      time.value = engine.currentTime;
      return;
    }

    // Paused, or finished and back at the beginning. Resuming takes the sound
    // back from whichever engine the visitor listened to in the meantime.
    claimSound(PLAYER_SOURCE);
    await engine.play();
    if (activeId.value !== track.id) return;
    status.value = "playing";
    startFrame();
  }

  function setRate(next: number): void {
    rate.value = clampRate(next);
    engine?.setRate(rate.value);
  }

  function setLoop(enabled: boolean): void {
    loop.value = enabled;
    engine?.setLoop(enabled);
  }

  function setVolume(next: number): void {
    volume.value = clampVolume(next);
    // Moving the slider is a request for sound, so it always unmutes.
    if (muted.value && volume.value > 0) muted.value = false;
    engine?.setVolume(gain.value);
    try {
      localStorage.setItem(PLAYER_VOLUME_KEY, String(volume.value));
    } catch {
      // A blocked storage or a private window just loses the preference.
    }
  }

  function setMuted(next: boolean): void {
    muted.value = next;
    engine?.setVolume(gain.value);
  }

  /** Jump to `next` seconds; the sequencer keeps playing or stays paused. */
  function seek(next: number): void {
    if (!engine || status.value === "loading") return;
    const limit = duration.value > 0 ? duration.value : next;
    const target = Math.min(Math.max(0, next), limit);
    engine.seek(target);
    time.value = target;

    if (engine.finished) {
      // Seeking past the last event ends the listen; play() would rewind.
      engine.pause();
      stopFrame();
      status.value = "idle";
      time.value = duration.value;
      return;
    }
    // A finished track that was dragged back becomes a paused one.
    if (status.value === "idle") status.value = "paused";
    if (status.value === "playing") startFrame();
  }

  function setExpanded(next: boolean): void {
    expanded.value = next;
  }

  function toggleExpanded(): void {
    expanded.value = !expanded.value;
  }

  function stop(): void {
    generation += 1;
    stopFrame();
    engine?.stop();
    activeId.value = null;
    activeTrack.value = null;
    status.value = "idle";
    time.value = 0;
    duration.value = 0;
    loop.value = false;
    muted.value = false;
    error.value = null;
    expanded.value = false;
  }

  function dispose(): void {
    generation += 1;
    stopFrame();
    engine?.dispose();
    engine = null;
    activeId.value = null;
    activeTrack.value = null;
    status.value = "idle";
    time.value = 0;
    duration.value = 0;
    rate.value = 1;
    loop.value = false;
    muted.value = false;
    error.value = null;
    expanded.value = false;
  }

  // Registered for the store's whole life — `dispose` closes the engine but the
  // store lives on, and `stop` is safe before the engine exists at all.
  registerSoundSource(PLAYER_SOURCE, stop);

  return {
    activeId,
    activeTrack,
    status,
    time,
    duration,
    rate,
    loop,
    volume,
    muted,
    error,
    expanded,
    isActive,
    isPlaying,
    progress,
    canPlay,
    toggle,
    setExpanded,
    toggleExpanded,
    setRate,
    setLoop,
    setVolume,
    setMuted,
    seek,
    stop,
    dispose,
  };
});

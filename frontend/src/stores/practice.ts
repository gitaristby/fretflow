// Session state of the practice screen: the parsed track, the playhead, the
// repeat, the speed with its ramp, the mix and the settings snapshot.
//
// This is the single place the practice page reads from (task 03) and writes to;
// the transport owns the clock, the audio engine plays the notes, and this store
// mirrors both into refs and turns their events into a small subscription API
// (`on("loop" | "speed" | "pass" | "finished" | "error")`), so the page never talks to
// the transport directly and keeps no arithmetic of its own.
//
// Only three fields are user-level: volume, the fretboard labels and the chord
// badge. They come
// from `stores/trainerSettings.ts` (browser `localStorage`) and go back through
// it with a 500 ms debounce; the page flushes the pending write when it goes
// away (`flushSettings`). Everything else is session-local: it resets on
// reload, but a repeat load of a track puts the applied snapshot (and the
// speed, mute and ramp it carries) back.

import { defineStore } from "pinia";
import { computed, ref } from "vue";

import { api } from "@/api/client";
import type { LayoutNote, Track, TrackLayout } from "@/api/types";
import { i18n } from "@/locales";
import { PracticeAudio } from "@/trainer/audio/engine";
import {
  DEFAULT_METRONOME_VOLUME,
  normalizeMetronomeMode,
  type MetronomeMode,
} from "@/trainer/audio/metronome";
import { buildAudioNotes } from "@/trainer/audio/notes";
import type { Ramp } from "@/trainer/model/ramp";
import type { Song, TitleLabels } from "@/trainer/model/score";
import { chordAt, prepareSong } from "@/trainer/model/score";
import {
  DEFAULT_SETTINGS,
  normalizeSettings,
  type TrainerSettingsReport,
} from "@/trainer/model/settings";
import { activeBarAt, type BarRange } from "@/trainer/time/barloop";
import {
  PracticeTransport,
  type LoopEvent,
  type PassEvent,
  type SoundfontBank,
  type SpeedEvent,
  type TransportErrorCode,
} from "@/trainer/time/transport";
import { useTrainerSettingsStore } from "@/stores/trainerSettings";
import { useUiStore } from "@/stores/ui";

/** A slider drag is one request; the same 500 ms as before the native page. */
const SAVE_DEBOUNCE_MS = 500;

/** The displayed track plays quieter while the melody toggle is on. */
const MELODY_LEVEL = 0.5;

/** Codes the page words itself; no sentence is built here. */
export type PracticeErrorCode = TransportErrorCode | "midi";

/** Events of the transport the page may subscribe to. */
export interface PracticeEvents {
  loop: LoopEvent;
  speed: SpeedEvent;
  pass: PassEvent;
  finished: undefined;
  error: TransportErrorCode;
}

export interface LoadOptions {
  /** Localized title words; the model keeps no user-facing strings. */
  titleLabels: TitleLabels;
}

/** Full report of the session; the settings store keeps the user-level subset. */
function reportOf(state: {
  volume: number;
  muted: boolean;
  melodyMuted: boolean;
  labelMode: "fret" | "name";
  speed: number;
  ramp: Ramp;
  rampEnabled: boolean;
  showChords: boolean;
}): TrainerSettingsReport {
  return normalizeSettings({
    volume: Math.round(state.volume * 100),
    muted: state.muted,
    melodyMuted: state.melodyMuted,
    labelMode: state.labelMode,
    speed: Math.round(state.speed * 100),
    showChords: state.showChords,
    ramp: {
      enabled: state.rampEnabled,
      min: state.ramp.min,
      max: state.ramp.max,
      step: state.ramp.step,
    },
  });
}

function trackIndex(track: Track): number | null {
  // Imported files hold several voices; the stored index counts the conductor
  // track, the parser of the model drops it (`constants/trainer.ts`).
  if (track.kind !== "imported") return null;
  const index = track.import.display_index - 1;
  return index >= 0 ? index : null;
}

/** Bytes of the track; a failed request is a load failure, not a silent zero. */
async function fetchMidi(url: string): Promise<ArrayBuffer> {
  const response = await fetch(url, { credentials: "include" });
  if (!response.ok) throw new Error("midi_failed");
  return response.arrayBuffer();
}

/** Reference layout of the hub; unusable or missing means "use the local one". */
async function fetchLayout(url: string | null): Promise<TrackLayout | null> {
  if (!url) return null;

  try {
    const response = await fetch(url, { credentials: "include" });
    if (!response.ok) return null;
    const layout = (await response.json()) as TrackLayout;
    const tracks = layout?.tracks;
    if (!Array.isArray(tracks) || !tracks.every(isLayoutTrack)) return null;
    return layout;
  } catch {
    return null;
  }
}

function isLayoutTrack(track: TrackLayout["tracks"][number]): boolean {
  return (
    typeof track === "object" &&
    track !== null &&
    Number.isInteger(track.index) &&
    Array.isArray(track.notes) &&
    track.notes.every(isLayoutNote)
  );
}

function isLayoutNote(note: LayoutNote): boolean {
  return (
    typeof note === "object" &&
    note !== null &&
    Number.isFinite(note.ticks) &&
    Number.isFinite(note.pitch)
  );
}

/** Value equality keeps the mirrored objects from being replaced every frame. */
function sameRamp(a: Ramp, b: Ramp): boolean {
  return a.min === b.min && a.max === b.max && a.step === b.step;
}

function sameBars(a: BarRange | null, b: BarRange | null): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return a.from === b.from && a.to === b.to;
}

export const usePracticeStore = defineStore("practice", () => {
  /* ───────────────────────── state ───────────────────────── */

  const song = ref<Song | null>(null);
  const trackId = ref<string | null>(null);
  const loading = ref(false);
  const error = ref<PracticeErrorCode | null>(null);

  const time = ref(0);
  const duration = ref(0);
  const playing = ref(false);
  const speed = ref(1);
  const rampEnabled = ref(false);
  const ramp = ref<Ramp>({ min: 50, max: 100, step: 6 });
  const rampPass = ref(0);

  const muted = ref(false);
  const melodyMuted = ref(false);
  const volume = ref(DEFAULT_SETTINGS.volume / 100);
  const labelMode = ref<"fret" | "name">(DEFAULT_SETTINGS.labelMode);
  const showChords = ref(DEFAULT_SETTINGS.showChords);
  // Session-local: the metronome mode is not stored in the browser snapshot.
  const metronomeMode = ref<MetronomeMode>("off");
  // Comes from the hub's trainer settings; the constant is the fallback.
  const metronomeVolume = ref(DEFAULT_METRONOME_VOLUME);
  // Bumped on every metronome beat by the audio engine's timer.
  const beatPulse = ref(0);

  const loop = ref(false);
  const loopBars = ref<BarRange | null>(null);
  const loopStart = ref(0);
  const loopEnd = ref(0);
  const beatsPerBar = ref(4);
  const barSeconds = ref(0);
  const barCount = ref(0);

  // The bar under the playhead is derived, not mirrored: every seek (bar
  // click, slider, drag, keyboard) moves the ruler and the stage together,
  // even while playback is stopped and no frame loop is running.
  const activeBar = computed(() =>
    activeBarAt(barSeconds.value, barCount.value, time.value),
  );

  // The chord under the playhead is derived from the same clock as the bar,
  // so it follows seeks, the A–B loop and a stopped transport.
  const currentChord = computed(() => {
    if (!song.value || !showChords.value) return null;
    return chordAt(song.value.chords, time.value)?.symbol ?? null;
  });

  const hasSong = computed(() => song.value !== null);

  /* ───────────────────────── engine and transport ───────────────────────── */

  let audio: PracticeAudio | null = null;
  let transport: PracticeTransport | null = null;
  /** Last snapshot applied from the hub; put back after every track load. */
  let prefs: TrainerSettingsReport | null = null;
  /** Bumped by `reset()` and by every `load()`: a stale answer is dropped. */
  let generation = 0;

  const listeners = new Map<
    keyof PracticeEvents,
    Set<(payload: never) => void>
  >();

  function emit<K extends keyof PracticeEvents>(
    event: K,
    payload: PracticeEvents[K],
  ): void {
    for (const handler of listeners.get(event) ?? []) {
      (handler as (value: PracticeEvents[K]) => void)(payload);
    }
  }

  /** Subscribe to a transport event; returns the unsubscribe function. */
  function on<K extends keyof PracticeEvents>(
    event: K,
    handler: (payload: PracticeEvents[K]) => void,
  ): () => void {
    const set = listeners.get(event) ?? new Set();
    listeners.set(event, set);
    set.add(handler as (payload: never) => void);
    return () => {
      set.delete(handler as (payload: never) => void);
    };
  }

  function mirror(): void {
    const source = transport;
    if (!source) return;

    // `mirror` runs on every animation frame while playing: write only what
    // actually changed, so untouched components do not re-render and objects
    // keep their identity between frames.
    if (time.value !== source.time) time.value = source.time;
    if (duration.value !== source.duration) duration.value = source.duration;
    if (playing.value !== source.playing) playing.value = source.playing;
    if (speed.value !== source.speed) speed.value = source.speed;
    if (rampEnabled.value !== source.rampEnabled) {
      rampEnabled.value = source.rampEnabled;
    }
    if (!sameRamp(ramp.value, source.ramp)) ramp.value = { ...source.ramp };
    if (rampPass.value !== source.rampPass) rampPass.value = source.rampPass;
    if (loop.value !== source.loop) loop.value = source.loop;
    if (!sameBars(loopBars.value, source.loopBars)) {
      loopBars.value = source.loopBars ? { ...source.loopBars } : null;
    }
    if (loopStart.value !== source.loopStart) loopStart.value = source.loopStart;
    if (loopEnd.value !== source.loopEnd) loopEnd.value = source.loopEnd;
    let gridChanged = false;
    if (beatsPerBar.value !== source.beatsPerBar) {
      beatsPerBar.value = source.beatsPerBar;
      gridChanged = true;
    }
    if (barSeconds.value !== source.barSeconds) {
      barSeconds.value = source.barSeconds;
      gridChanged = true;
    }
    if (gridChanged) audio?.setMetronomeMeter(barSeconds.value, beatsPerBar.value);
    if (barCount.value !== source.barCount) barCount.value = source.barCount;
  }

  function ensure(): PracticeTransport {
    if (transport) return transport;

    audio = new PracticeAudio({
      onBeat: () => {
        beatPulse.value += 1;
      },
    });
    audio.setMetronomeMode(metronomeMode.value);
    audio.setMetronomeVolume(metronomeVolume.value);
    audio.setMetronomeMeter(barSeconds.value, beatsPerBar.value);
    transport = new PracticeTransport({
      audio,
      events: {
        onTime: () => mirror(),
        onState: () => mirror(),
        onLoop: (event) => {
          mirror();
          emit("loop", event);
        },
        onSpeed: (event) => {
          mirror();
          emit("speed", event);
        },
        onPass: (event) => {
          mirror();
          emit("pass", event);
        },
        onFinished: () => {
          mirror();
          emit("finished", undefined);
        },
        onError: (code) => {
          error.value = code;
          mirror();
          emit("error", code);
        },
      },
    });

    return transport;
  }

  /* ───────────────────────── settings ───────────────────────── */

  let timer: number | undefined;
  let queued = false;

  /**
   * Apply a host snapshot quietly: no toast and no write back. Ramp values are
   * assigned directly because the snapshot says nothing about the repeat, while
   * the transport API would switch it on. `rampPass` stays as it is: the
   * progress of a training pass is not a setting.
   */
  function applySettings(raw: unknown): TrainerSettingsReport {
    const settings = normalizeSettings(raw);
    prefs = settings;

    volume.value = settings.volume / 100;
    muted.value = settings.muted;
    melodyMuted.value = settings.melodyMuted;
    labelMode.value = settings.labelMode;
    showChords.value = settings.showChords;

    const player = ensure();
    player.ramp = {
      min: settings.ramp.min,
      max: settings.ramp.max,
      step: settings.ramp.step,
    };
    player.rampEnabled = settings.ramp.enabled;
    player.changeSpeed(settings.speed / 100);

    applyMix();
    mirror();

    return settings;
  }

  /**
   * Put the last applied snapshot back; used at startup and after a track load.
   * Without one, the snapshot stored in the browser is applied; an empty
   * storage gets the trainer defaults.
   */
  function reapplySettings(): TrainerSettingsReport {
    return applySettings(
      prefs ?? useTrainerSettingsStore().settings ?? DEFAULT_SETTINGS,
    );
  }

  /** Push the mix into the engine; a missing context simply keeps the values. */
  function applyMix(): void {
    const engine = audio;
    if (!engine) return;

    engine.setVolume(volume.value);
    engine.setMuted(muted.value);
    engine.setMelodyLevel(melodyMuted.value ? MELODY_LEVEL : 1);
  }

  /** Full report of the session, clamped by `normalizeSettings`. */
  function report(): TrainerSettingsReport {
    return reportOf({
      volume: volume.value,
      muted: muted.value,
      melodyMuted: melodyMuted.value,
      labelMode: labelMode.value,
      showChords: showChords.value,
      speed: speed.value,
      ramp: { ...ramp.value },
      rampEnabled: rampEnabled.value,
    });
  }

  /* ───────────────────────── saving ───────────────────────── */

  /**
   * Queue a write of the user-level subset. Only the setters of volume, labels
   * and the chord badge call it: the snapshot is full, but speed, mute and the
   * ramp are session-local and must not be saved.
   */
  function save(): void {
    queued = true;
    window.clearTimeout(timer);
    timer = window.setTimeout(() => flush(), SAVE_DEBOUNCE_MS);
  }

  function flush(): void {
    if (!queued) return;
    queued = false;
    try {
      // The settings store narrows the report to its persisted subset and
      // skips the write when those fields did not change.
      useTrainerSettingsStore().save(report());
    } catch {
      // A failed write is not fatal: the session keeps its value, the visitor
      // hears about the loss through a toast.
      useUiStore().toast(i18n.global.t("toast.trainerSettingsFailed"), "error");
    }
  }

  /**
   * Save a pending write now: the page calls it on teardown, so the last
   * change does not wait for a debounce that will never fire.
   */
  function flushSettings(): Promise<void> {
    window.clearTimeout(timer);
    flush();
    return Promise.resolve();
  }

  /* ───────────────────────── loading ───────────────────────── */

  /** Load, parse and mix the track; the snapshot is applied afterwards. */
  async function load(track: Track, { titleLabels }: LoadOptions): Promise<void> {
    const current = ++generation;

    loading.value = true;
    error.value = null;
    trackId.value = track.id;

    try {
      const midi = await fetchMidi(api.midiUrl(track.id));
      const layout = await fetchLayout(track.layout_url);
      if (current !== generation) return;

      const parsed = prepareSong({
        midi,
        bpm: track.bpm,
        trackIndex: trackIndex(track),
        layout,
        fileName: track.title,
        titleLabels,
      });

      song.value = parsed;
      ensure().setSong(parsed, bankOf(track));
      audio?.setNotes(buildAudioNotes(parsed));
      audio?.setMelodyTrack(parsed.melodyTrackIndex);

      reapplySettings();
    } catch {
      if (current === generation) error.value = "midi";
    } finally {
      if (current === generation) loading.value = false;
    }
  }

  function bankOf(track: Track): SoundfontBank {
    return {
      url: track.soundfont_url,
      id: track.soundfont_url ?? undefined,
    };
  }

  /* ───────────────────────── user actions ───────────────────────── */

  async function togglePlay(): Promise<void> {
    await ensure().togglePlay();
    mirror();
  }

  function startPlayback(): Promise<void> {
    return ensure().startPlayback();
  }

  function pausePlayback(): void {
    ensure().pausePlayback();
  }

  /**
   * Один кадр транспорта: сдвиг часов, конец или заворот повтора, выдача
   * lookahead синтезатору и уведомление страницы новым временем.
   *
   * Цикл `requestAnimationFrame` держит страница (см. `PracticeStage.vue`):
   * транспорт его не запускает сам, иначе его нельзя было бы проверить
   * пошагово.
   */
  function frame(): void {
    transport?.frame();
  }

  function seekTo(value: number): void {
    ensure().seekTo(value);
  }

  function seekByBar(direction: number): void {
    ensure().seekByBar(direction);
  }

  function goToBar(index: number): void {
    ensure().goToBar(index);
  }

  function toggleLoop(): void {
    ensure().toggleLoop();
  }

  function setLoopBars(from: number, to: number): void {
    ensure().setLoopBars(from, to);
  }

  function clearLoopBars(): void {
    ensure().clearLoopBars();
  }

  function changeSpeedFromUser(value: number): void {
    ensure().changeSpeedFromUser(value);
  }

  function setRampEnabled(enabled: boolean): void {
    ensure().setRampEnabled(enabled);
    // Switching the ramp on also starts the repeat and drops the speed to the
    // minimum, so the page needs the new state before the next frame.
    mirror();
  }

  function setRampRange(range: { min?: number; max?: number }): void {
    ensure().setRampRange(range);
    mirror();
  }

  function setRampStep(step: number): void {
    ensure().setRampStep(step);
    mirror();
  }

  function resetRamp(): void {
    ensure().resetRamp();
    // The reset may leave the speed as it was (already at the minimum), so the
    // transport has no reason to notify: mirror by hand.
    mirror();
  }

  /** Master volume as percent 0–100; the only writable control besides labels. */
  function setVolume(percent: number): void {
    const value = Math.max(0, Math.min(100, Math.round(Number(percent) || 0)));
    volume.value = value / 100;
    applyMix();
    save();
  }

  function setMuted(value: boolean): void {
    muted.value = Boolean(value);
    applyMix();
  }

  function setMelodyMuted(value: boolean): void {
    melodyMuted.value = Boolean(value);
    applyMix();
  }

  function setLabelMode(mode: string): void {
    labelMode.value = mode === "name" ? "name" : "fret";
    save();
  }

  /** Show the chord badge; the switch is user-level and stored in the browser. */
  function setShowChords(value: boolean): void {
    showChords.value = Boolean(value);
    save();
  }

  /** "off" | "sound" | "sound-pulse"; session-local, never persisted. */
  function setMetronomeVolume(percent: number): void {
    metronomeVolume.value = Number.isFinite(percent)
      ? Math.max(0, Math.min(100, percent))
      : DEFAULT_METRONOME_VOLUME;
    audio?.setMetronomeVolume(metronomeVolume.value);
  }

  function setMetronomeMode(mode: unknown): void {
    const next = normalizeMetronomeMode(mode);
    metronomeMode.value = next;
    audio?.setMetronomeMode(next);
  }

  /* ───────────────────────── lifecycle ───────────────────────── */

  /** Drop everything (account switch, page teardown). */
  function reset(): void {
    generation += 1;

    window.clearTimeout(timer);
    queued = false;
    listeners.clear();

    transport?.pausePlayback();
    audio?.dispose();
    transport = null;
    audio = null;
    prefs = null;

    song.value = null;
    trackId.value = null;
    loading.value = false;
    error.value = null;
    time.value = 0;
    duration.value = 0;
    playing.value = false;
    speed.value = 1;
    rampEnabled.value = false;
    ramp.value = { min: 50, max: 100, step: 6 };
    rampPass.value = 0;
    muted.value = false;
    melodyMuted.value = false;
    volume.value = DEFAULT_SETTINGS.volume / 100;
    labelMode.value = DEFAULT_SETTINGS.labelMode;
    showChords.value = DEFAULT_SETTINGS.showChords;
    metronomeMode.value = "off";
    metronomeVolume.value = DEFAULT_METRONOME_VOLUME;
    beatPulse.value = 0;
    loop.value = false;
    loopBars.value = null;
    loopStart.value = 0;
    loopEnd.value = 0;
    beatsPerBar.value = 4;
    barSeconds.value = 0;
    barCount.value = 0;
  }

  return {
    song,
    trackId,
    loading,
    error,
    time,
    duration,
    playing,
    hasSong,
    speed,
    ramp,
    rampEnabled,
    rampPass,
    muted,
    melodyMuted,
    volume,
    labelMode,
    showChords,
    currentChord,
    metronomeMode,
    beatPulse,
    loop,
    loopBars,
    loopStart,
    loopEnd,
    activeBar,
    beatsPerBar,
    barSeconds,
    barCount,
    applySettings,
    reapplySettings,
    report,
    save,
    flushSettings,
    load,
    togglePlay,
    startPlayback,
    pausePlayback,
    frame,
    seekTo,
    seekByBar,
    goToBar,
    toggleLoop,
    setLoopBars,
    clearLoopBars,
    changeSpeedFromUser,
    setRampEnabled,
    setRampRange,
    setRampStep,
    resetRamp,
    setVolume,
    setMuted,
    setMelodyMuted,
    setLabelMode,
    setShowChords,
    setMetronomeMode,
    setMetronomeVolume,
    on,
    reset,
  };
});

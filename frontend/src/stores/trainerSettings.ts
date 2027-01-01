import { defineStore } from "pinia";
import { ref } from "vue";

import {
  normalizeSettings,
  type TrainerSettings,
  type TrainerSettingsReport,
} from "@/trainer/model/settings";

/** localStorage key of the trainer settings; one browser-wide pair. */
export const TRAINER_SETTINGS_KEY = "fretflow.trainerSettings";

/** Pick the user-level subset stored in the browser; the rest is session-only. */
function persisted(report: TrainerSettingsReport): TrainerSettings {
  return {
    volume: report.volume,
    labelMode: report.labelMode,
    showChords: report.showChords,
  };
}

/** Read and validate the stored subset; broken JSON or junk means "no snapshot". */
function readStored(): TrainerSettings | null {
  let raw: string | null;
  try {
    raw = localStorage.getItem(TRAINER_SETTINGS_KEY);
  } catch {
    return null;
  }
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== "object" || parsed === null) return null;
    const normalized = normalizeSettings(parsed);
    return {
      volume: normalized.volume,
      labelMode: normalized.labelMode,
      showChords: normalized.showChords,
    };
  } catch {
    return null;
  }
}

function writeStored(next: TrainerSettings): void {
  localStorage.setItem(TRAINER_SETTINGS_KEY, JSON.stringify(next));
}

/**
 * Trainer settings of the browser: labels, volume and the chord badge only.
 *
 * Speed, ramp and mute are session-local by design, so the stored snapshot is
 * a subset of the session report and a change of any other control must not
 * produce a write. `localStorage` is the source of truth and the cached
 * snapshot lives for the SPA session.
 */
export const useTrainerSettingsStore = defineStore("trainerSettings", () => {
  const settings = ref<TrainerSettings | null>(null);
  const loaded = ref(false);

  function load(): void {
    if (loaded.value) return;
    settings.value = readStored();
    loaded.value = true;
  }

  /** Save the user-level subset of a full trainer report. */
  function save(report: TrainerSettingsReport): void {
    const next = persisted(report);
    const current = settings.value;
    // A speed/ramp/mute change reports a full snapshot too, but it is not ours
    // to store: skipping it avoids a write per slider drag.
    if (
      current !== null &&
      current.volume === next.volume &&
      current.labelMode === next.labelMode &&
      current.showChords === next.showChords
    ) {
      return;
    }

    writeStored(next);
    settings.value = next;
    loaded.value = true;
  }

  /** Drop the cached snapshot (logout, account switch). */
  function reset(): void {
    settings.value = null;
    loaded.value = false;
  }

  return { settings, loaded, load, save, reset };
});

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, toRaw } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { ApiError } from "@/api/client";
import { errorMessage } from "@/api/errorMessage";
import { importsApi } from "@/api/imports";
import type { ImportDraft } from "@/api/types";
import { claimSound, registerSoundSource, unregisterSoundSource } from "@/audio/exclusive";
import { formatDuration, formatNumber } from "@/importer/format";
import { parseImportFile, type ImportFileModel, type ImporterVoice } from "@/importer/midi";
import type { PreviewAudio } from "@/importer/preview";
import {
  changeInclude,
  createDefaultSelection,
  getSelectionError,
  selectDisplay,
  type ImporterSelection,
} from "@/importer/selection";
import { useUiStore } from "@/stores/ui";

type Playback =
  | { kind: "voice"; id: string; loading: boolean }
  | { kind: "all"; loading: boolean };

type AudioReason = "noBank" | "unsupported" | "failed";

const SOUND_ID = "importer";

const { t, te } = useI18n();
const route = useRoute();
const router = useRouter();
const ui = useUiStore();

const draft = ref<ImportDraft | null>(null);
const loading = ref(true);
const error = ref<string | null>(null);
const expired = ref(false);
const fileError = ref<"loadFailed" | "noVoices" | null>(null);
const model = ref<ImportFileModel | null>(null);
const selection = ref<ImporterSelection>({ include: [], display: null });
const playback = ref<Playback | null>(null);
const submitting = ref(false);
const submitted = ref(false);
const audioUnavailable = ref(false);
const audioReason = ref<AudioReason | null>(null);

let preview: PreviewAudio | null = null;
let playbackRequest = 0;

const draftId = computed(() => String(route.params.id ?? ""));
const voices = computed<ImporterVoice[]>(() => model.value?.voices ?? []);
const displayName = computed(
  () => model.value?.fileName || draft.value?.original_name || t("import.fileFallback"),
);
const selectionError = computed(() =>
  getSelectionError(voices.value, selection.value),
);
const warnings = computed(() =>
  (model.value?.warnings ?? []).map((code) => t(`import.warnings.${code}`)),
);
const audioBanner = computed(() => {
  if (audioReason.value === "noBank") return t("import.bankMissing");
  return t(`import.audio.${audioReason.value ?? "failed"}`);
});
const selectedLabel = computed(() =>
  t("import.actions.selected", {
    included: selection.value.include.length,
    total: voices.value.length,
    noun: plural("import.plural.voices", voices.value.length),
  }),
);
const hint = computed(() =>
  selectionError.value
    ? t(`import.selectionHints.${selectionError.value}`)
    : submitted.value
      ? t("toast.imported")
      : "",
);
const importDisabled = computed(
  () => Boolean(selectionError.value) || submitting.value || submitted.value,
);
const importText = computed(() => {
  if (submitted.value) return t("import.actions.imported");
  if (submitting.value) return t("import.actions.importing");
  return t("import.actions.import");
});
const playAllText = computed(() =>
  playback.value?.kind === "all"
    ? t("import.actions.stop")
    : t("import.actions.playAll"),
);
const playAllLabel = computed(() =>
  playback.value?.kind === "all"
    ? t("import.aria.stopAll")
    : t("import.aria.playAll"),
);

function plural(key: string, count: number): string {
  return t(key, { count }, count);
}

function isIncluded(id: string): boolean {
  return selection.value.include.includes(id);
}

function voiceName(voice: ImporterVoice): string {
  const base =
    voice.trackName ||
    t("import.voice.defaultName", { number: voice.trackIndex + 1 });
  return voice.split
    ? t("import.voice.nameWithChannel", {
        name: base,
        channel: voice.channel + 1,
      })
    : base;
}

function voiceBadge(voice: ImporterVoice): string {
  const key = `import.voice.badge.${voice.isDrums ? "drums" : voice.family}`;
  return te(key) ? t(key) : t("import.voice.defaultInstrument");
}

function voiceMeta(voice: ImporterVoice): string {
  return `${voiceBadge(voice)} · ${t("import.voice.channel", {
    number: voice.channel + 1,
  })}`;
}

function notesLabel(count: number): string {
  return t("import.voice.notes", {
    count,
    noun: plural("import.plural.notes", count),
  });
}

function outOfRangeLabel(count: number): string {
  return t("import.voice.outOfRange", {
    count,
    noun: plural("import.plural.notes", count),
  });
}

function isVoicePlaying(id: string): boolean {
  return playback.value?.kind === "voice" && playback.value.id === id;
}

function playIcon(voice: ImporterVoice): string {
  if (!isVoicePlaying(voice.id)) return "▶";
  return playback.value?.loading ? "…" : "■";
}

function playLabel(voice: ImporterVoice): string {
  const name = voiceName(voice);
  return isVoicePlaying(voice.id)
    ? t("import.aria.stopVoice", { name })
    : t("import.aria.playVoice", { name });
}

function stopPlayback(): void {
  playbackRequest += 1;
  preview?.stop();
  if (playback.value) {
    playback.value = null;
  }
}

function handlePlaybackEnded(): void {
  playback.value = null;
}

function handleAudioUnavailable(): void {
  audioUnavailable.value = true;
  audioReason.value = "failed";
  ui.toast(t("import.toast.audioFailed"), "error");
  playback.value = null;
}

async function startPlayback(
  target: { kind: "voice"; id: string } | { kind: "all" },
  targetVoices: ImporterVoice[],
): Promise<void> {
  if (!preview) return;
  stopPlayback();
  const request = ++playbackRequest;
  playback.value = { ...target, loading: true };
  claimSound(SOUND_ID);
  const started = await preview.play(targetVoices);
  if (request !== playbackRequest) {
    return;
  }
  if (!started) {
    playback.value = null;
    return;
  }
  playback.value = { ...target, loading: false };
}

function onPlayVoice(id: string): void {
  if (!preview || audioUnavailable.value) {
    ui.toast(t("import.toast.audioUnavailable"));
    return;
  }
  if (isVoicePlaying(id)) {
    stopPlayback();
    return;
  }
  const voice = voices.value.find((item) => item.id === id);
  if (!voice) return;
  void startPlayback({ kind: "voice", id }, [voice]);
}

function onPlayAll(): void {
  if (!preview || audioUnavailable.value) {
    ui.toast(t("import.toast.audioUnavailable"));
    return;
  }
  if (playback.value?.kind === "all") {
    stopPlayback();
    return;
  }
  void startPlayback({ kind: "all" }, voices.value);
}

function onInclude(id: string, included: boolean): void {
  if (submitting.value || submitted.value) return;
  stopPlayback();
  selection.value = changeInclude(voices.value, selection.value, id, included);
}

function onDisplay(id: string): void {
  if (submitting.value || submitted.value) return;
  stopPlayback();
  selection.value = selectDisplay(voices.value, selection.value, id);
}

async function setupPreview(
  next: ImportDraft,
  parsed: ImportFileModel,
): Promise<void> {
  // The preview pulls the synth chunk in lazily, like the catalog player: the
  // import page is not on the critical path of every other view.
  const { PreviewAudio } = await import("@/importer/preview");
  // `model` is a deep ref, so its value is a reactive proxy of `parsed`.
  if (toRaw(model.value) !== parsed) return;
  preview = new PreviewAudio({
    sfUrl: next.sf ?? "",
    onUnavailable: handleAudioUnavailable,
    onEnded: handlePlaybackEnded,
  });
  if (!next.sf) {
    audioUnavailable.value = true;
    audioReason.value = "noBank";
  } else if (!preview.canAttempt()) {
    audioUnavailable.value = true;
    audioReason.value = "unsupported";
  } else {
    audioUnavailable.value = false;
    audioReason.value = null;
  }
}

function resetSession(): void {
  stopPlayback();
  preview?.destroy();
  preview = null;
  model.value = null;
  selection.value = { include: [], display: null };
  playback.value = null;
  fileError.value = null;
  submitting.value = false;
  submitted.value = false;
  audioUnavailable.value = false;
  audioReason.value = null;
}

async function loadFile(next: ImportDraft): Promise<void> {
  fileError.value = null;
  try {
    const response = await fetch(next.src, { credentials: "same-origin" });
    if (!response.ok) {
      throw new Error(`MIDI request failed: ${response.status}`);
    }
    const buffer = await response.arrayBuffer();
    const fileName = next.original_name || next.title || t("import.fileFallback");
    const parsed = parseImportFile(buffer, fileName);
    if (parsed.voices.length === 0) {
      fileError.value = "noVoices";
      return;
    }
    model.value = parsed;
    selection.value = createDefaultSelection(parsed.voices);
    await setupPreview(next, parsed);
  } catch (caught) {
    console.error(caught);
    fileError.value = "loadFailed";
  }
}

async function loadDraft(): Promise<void> {
  resetSession();
  loading.value = true;
  error.value = null;
  expired.value = false;
  draft.value = null;
  try {
    const next = await importsApi.getDraft(draftId.value);
    draft.value = next;
    await loadFile(next);
  } catch (caught) {
    if (
      caught instanceof ApiError &&
      (caught.status === 404 || caught.status === 410)
    ) {
      // The draft expired (3 h) or was confirmed already: start over.
      expired.value = true;
    } else {
      error.value = errorMessage(caught);
    }
  } finally {
    loading.value = false;
  }
}

async function retryFile(): Promise<void> {
  const current = draft.value;
  if (!current) return;
  loading.value = true;
  await loadFile(current);
  loading.value = false;
}

async function onImport(): Promise<void> {
  const current = draft.value;
  const display = selection.value.display;
  if (
    submitting.value ||
    submitted.value ||
    !current ||
    !display ||
    selectionError.value
  ) {
    return;
  }
  stopPlayback();
  submitting.value = true;
  try {
    const result = await importsApi.confirm(current.id, {
      include: [...selection.value.include],
      display,
    });
    submitted.value = true;
    ui.toast(
      result.created ? t("toast.imported") : t("toast.importExisting"),
    );
    await router.push({ name: "library" });
  } catch (caught) {
    submitting.value = false;
    ui.toast(errorMessage(caught), "error");
  }
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape" && playback.value) {
    stopPlayback();
  }
}

onMounted(() => {
  registerSoundSource(SOUND_ID, stopPlayback);
  window.addEventListener("keydown", onKeydown);
  void loadDraft();
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  unregisterSoundSource(SOUND_ID);
  resetSession();
});
</script>

<template>
  <div class="page import-page">
    <RouterLink class="backlink" :to="{ name: 'library' }">
      <span aria-hidden="true">←</span>
      {{ t("import.back") }}
    </RouterLink>

    <header class="page-head">
      <div class="page-head__text">
        <h1 class="page-head__title">{{ t("import.title") }}</h1>
        <p v-if="draft" class="import-head">
          <span class="import-head__file">{{ displayName }}</span>
          <span>· {{ t("import.subtitle") }}</span>
        </p>
        <p v-else class="page-head__subtitle">{{ t("import.subtitle") }}</p>
      </div>
      <div class="page-head__actions">
        <RouterLink
          class="btn btn--secondary btn--small"
          :to="{ name: 'upload' }"
        >
          {{ t("import.toUpload") }}
        </RouterLink>
      </div>
    </header>

    <p v-if="loading" class="loading-row" role="status">
      {{ t("import.loading") }}
    </p>

    <div v-else-if="expired" class="empty">
      <span class="empty__icon" aria-hidden="true">⌛</span>
      <h2 class="empty__title">{{ t("import.expiredTitle") }}</h2>
      <p class="empty__text">{{ t("import.expired") }}</p>
      <div class="empty__actions">
        <RouterLink class="btn btn--primary" :to="{ name: 'upload' }">
          {{ t("import.toUpload") }}
        </RouterLink>
        <RouterLink class="btn btn--ghost" :to="{ name: 'library' }">
          {{ t("import.back") }}
        </RouterLink>
      </div>
    </div>

    <div v-else-if="error" class="banner banner--error" role="alert">
      <span class="banner__icon" aria-hidden="true">!</span>
      <div class="banner__body">
        <span class="banner__title">{{ t("import.loadFailed") }}</span>
        <span class="banner__text">{{ error }}</span>
        <div class="banner__actions">
          <button class="btn btn--small" type="button" @click="loadDraft">
            {{ t("common.retry") }}
          </button>
          <RouterLink class="btn btn--small btn--ghost" :to="{ name: 'upload' }">
            {{ t("import.toUpload") }}
          </RouterLink>
        </div>
      </div>
    </div>

    <div v-else-if="fileError === 'noVoices'" class="empty">
      <span class="empty__icon" aria-hidden="true">♪</span>
      <h2 class="empty__title">{{ t("import.noVoicesTitle") }}</h2>
      <p class="empty__text">{{ t("import.noVoices") }}</p>
      <div class="empty__actions">
        <RouterLink class="btn btn--primary" :to="{ name: 'upload' }">
          {{ t("import.toUpload") }}
        </RouterLink>
        <RouterLink class="btn btn--ghost" :to="{ name: 'library' }">
          {{ t("import.back") }}
        </RouterLink>
      </div>
    </div>

    <div v-else-if="fileError === 'loadFailed'" class="empty">
      <span class="empty__icon" aria-hidden="true">!</span>
      <h2 class="empty__title">{{ t("import.loadFailed") }}</h2>
      <p class="empty__text">{{ t("import.loadError") }}</p>
      <div class="empty__actions">
        <button class="btn btn--primary" type="button" @click="retryFile">
          {{ t("import.retry") }}
        </button>
        <RouterLink class="btn btn--ghost" :to="{ name: 'upload' }">
          {{ t("import.toUpload") }}
        </RouterLink>
      </div>
    </div>

    <template v-else-if="model && draft">
      <div class="import-meta">
        <ul class="chips">
          <li class="chip">
            {{ t("import.chips.tempo", { bpm: formatNumber(model.bpm) }) }}
          </li>
          <li class="chip">
            {{
              t("import.chips.timeSignature", {
                signature: model.timeSignature,
              })
            }}
          </li>
          <li class="chip">
            {{
              t("import.chips.duration", {
                duration: formatDuration(model.duration),
              })
            }}
          </li>
          <li class="chip">
            {{
              t("import.chips.voices", {
                count: voices.length,
                noun: plural("import.plural.voices", voices.length),
              })
            }}
          </li>
        </ul>
        <div v-if="warnings.length" class="import-warnings" role="status">
          <p v-for="warning in warnings" :key="warning" class="import-warning">
            {{ warning }}
          </p>
        </div>
      </div>

      <!-- The hub owns the banks, so a missing one means no preview at all;
           picking voices still works. -->
      <div v-if="audioUnavailable" class="banner banner--info" role="status">
        <span class="banner__icon" aria-hidden="true">i</span>
        <span class="banner__body">
          <span class="banner__text">{{ audioBanner }}</span>
        </span>
      </div>

      <div class="import-voices">
        <table class="voice-table">
          <thead>
            <tr>
              <th class="head head--include">{{ t("import.table.include") }}</th>
              <th class="head head--display">{{ t("import.table.display") }}</th>
              <th class="head head--voice">{{ t("import.table.voice") }}</th>
              <th class="head head--notes">{{ t("import.table.notes") }}</th>
              <th class="head head--play">{{ t("import.table.listen") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="voice in voices"
              :key="voice.id"
              class="voice-row"
              :class="{
                'is-excluded': !isIncluded(voice.id),
                'is-display': selection.display === voice.id,
                'is-playing': isVoicePlaying(voice.id),
              }"
            >
              <td class="cell include-cell" :data-label="t('import.table.include')">
                <input
                  class="voice-check"
                  type="checkbox"
                  :checked="isIncluded(voice.id)"
                  :disabled="submitting || submitted"
                  :aria-label="t('import.aria.include', { name: voiceName(voice) })"
                  @change="
                    onInclude(
                      voice.id,
                      ($event.target as HTMLInputElement).checked,
                    )
                  "
                />
              </td>
              <td class="cell display-cell" :data-label="t('import.table.display')">
                <input
                  class="voice-radio"
                  type="radio"
                  name="fretboard-voice"
                  :checked="selection.display === voice.id"
                  :disabled="
                    voice.isDrums ||
                    !isIncluded(voice.id) ||
                    submitting ||
                    submitted
                  "
                  :title="voice.isDrums ? t('import.voice.drumsHint') : undefined"
                  :aria-label="t('import.aria.display', { name: voiceName(voice) })"
                  @change="onDisplay(voice.id)"
                />
              </td>
              <td class="cell voice-cell">
                <div class="voice-name">{{ voiceName(voice) }}</div>
                <div class="voice-meta">{{ voiceMeta(voice) }}</div>
                <span v-if="voice.isDrums" class="voice-hint">
                  {{ t("import.voice.drumsHint") }}
                </span>
                <span
                  v-if="voice.outOfRange > 0 && !voice.isDrums"
                  class="voice-badge"
                  :title="t('import.voice.outOfRangeTitle')"
                >
                  {{ outOfRangeLabel(voice.outOfRange) }}
                </span>
              </td>
              <td class="cell notes-cell" :data-label="t('import.table.notes')">
                <span class="notes-count">{{ notesLabel(voice.notes.length) }}</span>
                <span class="notes-duration">
                  {{ formatDuration(voice.duration) }}
                </span>
              </td>
              <td class="cell play-cell">
                <button
                  class="btn btn--icon voice-play"
                  type="button"
                  :disabled="audioUnavailable"
                  :aria-label="playLabel(voice)"
                  @click="onPlayVoice(voice.id)"
                >
                  {{ playIcon(voice) }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="import-actions">
        <div class="import-actions__summary">
          <span class="selection-count">{{ selectedLabel }}</span>
          <span v-if="hint" class="selection-hint" aria-live="polite">
            {{ hint }}
          </span>
        </div>
        <div class="import-actions__buttons">
          <button
            class="btn"
            type="button"
            :disabled="audioUnavailable || submitting || submitted"
            :aria-label="playAllLabel"
            @click="onPlayAll"
          >
            {{ playAllText }}
          </button>
          <button
            class="btn btn--primary"
            type="button"
            :disabled="importDisabled"
            :aria-busy="submitting"
            @click="onImport"
          >
            {{ importText }}
          </button>
        </div>
      </div>
    </template>
  </div>
</template>

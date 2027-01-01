<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";

import { ApiError, api } from "@/api/client";
import { errorMessage } from "@/api/errorMessage";
import type { Track } from "@/api/types";
import DownloadMenu from "@/components/DownloadMenu.vue";
import PracticeChordPopover from "@/components/practice/PracticeChordPopover.vue";
import PracticeHintBar from "@/components/practice/PracticeHintBar.vue";
import PracticeStage from "@/components/practice/PracticeStage.vue";
import PracticeTransport from "@/components/practice/PracticeTransport.vue";
import TrackInfoPopover from "@/components/TrackInfoPopover.vue";
import { formatDuration } from "@/constants/generator";
import { useChordStore } from "@/stores/chords";
import { usePracticeStore } from "@/stores/practice";
import { useTrainerSettingsStore } from "@/stores/trainerSettings";
import { useUiStore } from "@/stores/ui";
import { setupPracticeKeyboard } from "@/trainer/keys";
import { acquireWakeLock, releaseWakeLock } from "@/trainer/wakeLock";

const { t } = useI18n();
const route = useRoute();
const settings = useTrainerSettingsStore();
const ui = useUiStore();
const practice = usePracticeStore();
const chordDictionary = useChordStore();

const track = ref<Track | null>(null);
const selectedChord = ref<{ symbol: string; x: number; y: number } | null>(
  null,
);
const loading = ref(true);
const saving = ref(false);
const notFound = ref(false);
const error = ref<string | null>(null);

const trackId = computed(() => String(route.params.id ?? ""));
const duration = computed(() =>
  track.value ? formatDuration(track.value.secs) : "",
);
// The hub is the only source of SoundFonts: without a bank the page has
// nothing to play, so it says so above the fretboard instead of starting a
// silent track.
const bankMissing = computed(
  () => track.value !== null && !track.value.soundfont_url,
);
// The model builds a title from the file name; the words come from the locale.
const titleLabels = computed(() => ({
  melody: t("practice.titleLabels.melody"),
  midi: t("practice.titleLabels.midi"),
  bpm: t("practice.titleLabels.bpm"),
}));

async function loadTrack(): Promise<void> {
  loading.value = true;
  error.value = null;
  notFound.value = false;
  selectedChord.value = null;
  try {
    // A failed trainer settings read must not block the track: the store keeps
    // the built-in default metronome volume.
    const [nextTrack, trainer] = await Promise.all([
      api.getTrack(trackId.value),
      api.trainerSettings().catch(() => null),
    ]);
    track.value = nextTrack;
    if (trainer) practice.setMetronomeVolume(trainer.metronome_volume);
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 404) {
      notFound.value = true;
    } else {
      error.value = errorMessage(caught);
    }
    return;
  } finally {
    loading.value = false;
  }

  if (!track.value) return;

  // The snapshot carries volume and labels; the model needs them before the
  // first parse, otherwise the neck flashes the defaults.
  settings.load();
  await practice.load(track.value, { titleLabels: titleLabels.value });

  // One small request for every chord of the song: the popover reads from the
  // cache and never downloads the whole dictionary on a session.
  const song = practice.song;
  if (song) {
    const symbols = Array.from(
      new Set(song.chords.map((chord) => chord.symbol)),
    );
    if (symbols.length) void chordDictionary.load(symbols);
  }
}

function openChord(payload: { symbol: string; x: number; y: number }): void {
  selectedChord.value = payload;
}

function closeChord(): void {
  selectedChord.value = null;
}

// A preview opened from the generator is still unsaved: the practice page is
// where a visitor lands next, so it must be able to save it without going back.
// The hub (not the trainer) owns the button: the row it moves is hub data.
async function savePreview(): Promise<void> {
  const value = track.value;
  if (!value || value.saved || saving.value) return;
  saving.value = true;
  try {
    track.value = await api.save(value.id);
    ui.toast(t("toast.trackSaved"));
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  } finally {
    saving.value = false;
  }
}

function applyLike(id: string, count: number, liked: boolean): void {
  if (track.value?.id !== id) return;
  track.value = { ...track.value, likes_count: count, liked };
}

/* ───────────────────── keyboard and wake lock ───────────────────── */

function onVisibilityChange(): void {
  // A hidden tab has no audio clock worth trusting; the page pauses here and
  // the playhead does not jump when the visitor comes back.
  if (document.hidden && practice.playing) practice.pausePlayback();
}

let stopKeyboard: (() => void) | null = null;
let stopPlaying: (() => void) | null = null;
let stopError: (() => void) | null = null;

function setupPage(): void {
  // The page owns the keyboard: there is no second document to focus.
  stopKeyboard = setupPracticeKeyboard({
    togglePlay: () => void practice.togglePlay(),
    seekByBar: (direction) => practice.seekByBar(direction),
    restart: () => practice.seekTo(0),
    toggleMute: () => practice.setMuted(!practice.muted),
    toggleMelodyMute: () => practice.setMelodyMuted(!practice.melodyMuted),
    toggleLoop: () => practice.toggleLoop(),
    toggleRamp: () => practice.setRampEnabled(!practice.rampEnabled),
  });

  // The screen must stay on while a pass plays, and only then.
  stopPlaying = watch(
    () => practice.playing,
    (playing) => {
      if (playing) void acquireWakeLock();
      else releaseWakeLock();
    },
  );

  // A failed MIDI read is a toast here; the page itself keeps its banners for
  // the track that never opened.
  stopError = watch(
    () => practice.error,
    (code) => {
      if (!code) return;
      ui.toast(t(`practice.errors.${code}`), "error");
    },
  );

  document.addEventListener("visibilitychange", onVisibilityChange);
}

onMounted(() => {
  setupPage();
  void loadTrack();
});

onBeforeUnmount(() => {
  stopKeyboard?.();
  stopKeyboard = null;
  stopPlaying?.();
  stopPlaying = null;
  stopError?.();
  stopError = null;
  document.removeEventListener("visibilitychange", onVisibilityChange);
  releaseWakeLock();

  // Leaving the page right after a change must not drop it.
  void practice.flushSettings();
  practice.reset();
});
</script>

<template>
  <div class="page page--practice">
    <div class="practice__bar">
      <RouterLink
        class="backlink practice__bar-back"
        :to="{ name: 'library' }"
      >
        <span aria-hidden="true">←</span>
        {{ t("practice.back") }}
      </RouterLink>
      <!-- On phones the bar stays, but only this compact button and the title. -->
      <RouterLink
        class="practice__back"
        :to="{ name: 'library' }"
        :aria-label="t('practice.back')"
        :title="t('practice.back')"
      >
        <span aria-hidden="true">←</span>
      </RouterLink>

      <div class="practice__text">
        <h1 class="practice__title">
          <span>{{ track ? track.title : t("practice.title") }}</span>
          <TrackInfoPopover
            v-if="track"
            :track="track"
            :show-actions="false"
            @like="applyLike"
          />
        </h1>
        <p v-if="track" class="practice__meta">
          <RouterLink
            class="practice__owner"
            :to="{
              name: 'profile',
              params: { username: track.owner.username },
            }"
          >
            @{{ track.owner.username }}
          </RouterLink>
          <span>· {{ track.bpm }} {{ t("track.bpm") }}</span>
          <span>· {{ duration }}</span>
        </p>
        <p v-else class="practice__meta">{{ t("practice.subtitle") }}</p>
      </div>

      <div class="practice__actions">
        <!-- The same corner glyph as on the card: save the preview in place. -->
        <button
          v-if="track && !track.saved"
          class="track__corner"
          type="button"
          :disabled="saving"
          :aria-busy="saving"
          :aria-label="t('track.saveHint')"
          :data-tip="t('track.saveHint')"
          @click="savePreview"
        >
          <span aria-hidden="true">＋</span>
        </button>
        <DownloadMenu v-if="track" :track-id="track.id" small />
      </div>
    </div>

    <div v-if="loading" class="practice__state">
      <p class="loading-row" role="status">{{ t("practice.loading") }}</p>
    </div>

    <div v-else-if="notFound" class="practice__state">
      <div class="empty">
        <span class="empty__icon" aria-hidden="true">?</span>
        <h2 class="empty__title">{{ t("practice.notFoundTitle") }}</h2>
        <p class="empty__text">{{ t("errors.track_not_found") }}</p>
        <div class="empty__actions">
          <RouterLink class="btn btn--primary" :to="{ name: 'library' }">
            {{ t("practice.back") }}
          </RouterLink>
          <RouterLink class="btn btn--ghost" :to="{ name: 'catalog' }">
            {{ t("home.toCatalog") }}
          </RouterLink>
        </div>
      </div>
    </div>

    <div v-else-if="error" class="practice__state">
      <div class="banner banner--error" role="alert">
        <span class="banner__icon" aria-hidden="true">!</span>
        <div class="banner__body">
          <span class="banner__title">{{ t("practice.loadFailed") }}</span>
          <span class="banner__text">{{ error }}</span>
          <div class="banner__actions">
            <button class="btn btn--small" type="button" @click="loadTrack">
              {{ t("common.retry") }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <template v-else-if="track">
      <!-- No bank: the fretboard stays visible, the page just says why it is
           silent and offers the file for a local player. -->
      <div v-if="bankMissing" class="practice__state">
        <div class="banner banner--info" role="status">
          <span class="banner__icon" aria-hidden="true">i</span>
          <div class="banner__body">
            <span class="banner__text">{{ t("practice.bankMissing") }}</span>
            <div class="banner__actions">
              <a class="btn btn--small" :href="track.midi_url" download>
                {{ t("practice.download") }}
              </a>
            </div>
          </div>
        </div>
      </div>

      <div class="practice" :class="{ 'is-playing': practice.playing }">
        <p v-if="practice.loading" class="loading-row" role="status">
          {{ t("practice.loading") }}
        </p>
        <template v-else>
          <PracticeStage @chord="openChord" />
          <PracticeTransport />
          <PracticeHintBar />
          <PracticeChordPopover
            v-if="selectedChord"
            :symbol="selectedChord.symbol"
            :anchor="{ x: selectedChord.x, y: selectedChord.y }"
            @close="closeChord"
          />
        </template>
      </div>
    </template>
  </div>
</template>

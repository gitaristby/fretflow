<script setup lang="ts">
// Транспорт практики: play/pause, «в начало», повтор, разгон, время, перемотка,
// громкость и выдвижная панель тактов с настройками.
//
// Разметка и поведение практики, но без собственной арифметики: время,
// скорость, повтор и разгон живут в сторе задачи 02. Компонент знает только
// про свои панели (какая открыта) и про фокус — поэтому Escape обрабатывается
// здесь, а остальные клавиши — страницей (`trainer/keys.ts`).

import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import PracticeBarRuler from "@/components/practice/PracticeBarRuler.vue";
import PracticeRampPanel from "@/components/practice/PracticeRampPanel.vue";
import PracticeSettingsPanel from "@/components/practice/PracticeSettingsPanel.vue";
import { usePracticeStore } from "@/stores/practice";
import {
  blurInside,
  setupDismissableOverlay,
  setupFocusIdleCollapse,
} from "@/trainer/overlays";

const { t } = useI18n();
const store = usePracticeStore();

const transportEl = ref<HTMLElement | null>(null);
const extraOpen = ref(false);
const rampOpen = ref(false);
const seeking = ref(false);

const playTitle = computed(() =>
  store.playing ? t("practice.play.pauseTitle") : t("practice.play.playTitle"),
);
const playLabel = computed(() =>
  store.playing ? t("practice.play.pause") : t("practice.play.play"),
);

const muteTitle = computed(() =>
  store.muted ? t("practice.sound.unmuteTitle") : t("practice.sound.muteTitle"),
);
const muteLabel = computed(() =>
  store.muted ? t("practice.sound.unmute") : t("practice.sound.mute"),
);

const loopText = computed(() => {
  const bars = store.loopBars;
  if (!bars) return t("practice.loop.wholeSong");
  return bars.from === bars.to
    ? t("practice.loop.singleBar", { n: bars.from + 1 })
    : t("practice.loop.range", { from: bars.from + 1, to: bars.to + 1 });
});

const loopTitle = computed(() => {
  if (store.loopBars) {
    return t("practice.loop.buttonRange", {
      range: loopText.value,
      off: store.loop ? "" : t("practice.loop.offSuffix"),
    });
  }

  return store.loop
    ? t("practice.loop.buttonOn")
    : t("practice.loop.buttonOff");
});

const rampTitle = computed(() =>
  store.rampEnabled
    ? t("practice.ramp.buttonAria")
    : t("practice.ramp.buttonTitle"),
);

const seekPercent = computed(() =>
  store.duration > 0
    ? Math.max(0, Math.min(100, (store.time / store.duration) * 100))
    : 0,
);

/** `m:ss`, как на часах: секунды усекаются, а не округляются. */
function formatClock(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
  const total = Math.floor(safe + 0.0001);
  const minutes = Math.floor(total / 60);
  return `${minutes}:${String(total % 60).padStart(2, "0")}`;
}

const currentTime = computed(() => formatClock(store.time));
const totalTime = computed(() => formatClock(store.duration));

function setRampOpen(open: boolean): void {
  rampOpen.value = open;
  // The settings drawer opens in the same spot, so the popover takes over.
  if (open) {
    extraOpen.value = false;
    return;
  }

  // Do not leave focus on a hidden slider/switch: Space would act on it.
  blurInside(transportEl.value, ".ramp-panel");
}

function setExtraOpen(open: boolean): void {
  if (open) setRampOpen(false);
  extraOpen.value = open;
  if (!open) blurInside(transportEl.value, ".transport-extra-panel");
}

function toggleRamp(): void {
  setRampOpen(!rampOpen.value);
}

function toggleExtra(): void {
  setExtraOpen(!extraOpen.value);
}

function togglePlay(): void {
  void store.togglePlay();
}

function restart(): void {
  store.seekTo(0);
}

function toggleMute(): void {
  store.setMuted(!store.muted);
}

function onSeekInput(event: Event): void {
  // A drag reschedules the audio on every pixel; pause first like the stage
  // drag does, otherwise the sound tears while the thumb moves.
  if (store.playing) store.pausePlayback();
  seeking.value = true;
  store.seekTo(Number((event.target as HTMLInputElement).value));
}

function onSeekChange(event: Event): void {
  seeking.value = false;
  store.seekTo(Number((event.target as HTMLInputElement).value));
}

// A mouse click leaves focus on the transport button, so the next Space would
// re-activate that button instead of playing/pausing. Drop the focus only for
// pointer activation: keyboard activation (detail === 0) keeps it.
function dropFocus(event: MouseEvent): void {
  if (event.detail > 0) (event.currentTarget as HTMLElement | null)?.blur();
}

let stopOverlays: Array<() => void> = [];

onMounted(() => {
  stopOverlays = [
    setupDismissableOverlay({
      isOpen: () => rampOpen.value,
      close: () => setRampOpen(false),
      // The toggle button and the popover share the `.ramp` wrapper: clicking
      // the wrapper is part of the popover, not an outside click.
      inside: (target) => Boolean(target.closest?.(".ramp")),
    }),
    // The settings drawer is not dismissed by an outside click; Escape and its
    // toggle own it, while the idle handler below only drops a stale focus.
    setupDismissableOverlay({
      isOpen: () => extraOpen.value,
      close: () => setExtraOpen(false),
      dismissOnOutside: false,
    }),
    setupFocusIdleCollapse({
      root: () => transportEl.value,
      isPinned: () => extraOpen.value || rampOpen.value,
      isBusy: () => seeking.value,
      ignoreFocus: (element) => Boolean(element.closest?.(".ramp-panel")),
    }),
  ];
});

onBeforeUnmount(() => {
  for (const stop of stopOverlays) stop();
  stopOverlays = [];
});
</script>

<template>
  <footer
    ref="transportEl"
    class="transport"
    :class="{ 'is-extra-open': extraOpen, 'is-ramp-open': rampOpen }"
  >
    <div class="transport-main">
      <button
        class="play-btn"
        type="button"
        :title="playTitle"
        :aria-label="playLabel"
        :aria-pressed="store.playing"
        @click="togglePlay"
      >
        <svg class="icon-play" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M8 5.5v13a1 1 0 0 0 1.53.85l10-6.5a1 1 0 0 0 0-1.7l-10-6.5A1 1 0 0 0 8 5.5Z"
            fill="currentColor"
          />
        </svg>
        <svg class="icon-pause" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M7 5.5A1.5 1.5 0 0 1 8.5 4h1A1.5 1.5 0 0 1 11 5.5v13A1.5 1.5 0 0 1 9.5 20h-1A1.5 1.5 0 0 1 7 18.5v-13ZM13 5.5A1.5 1.5 0 0 1 14.5 4h1A1.5 1.5 0 0 1 17 5.5v13a1.5 1.5 0 0 1-1.5 1.5h-1a1.5 1.5 0 0 1-1.5-1.5v-13Z"
            fill="currentColor"
          />
        </svg>
      </button>

      <button
        class="icon-btn"
        type="button"
        :title="t('practice.restart.title')"
        :aria-label="t('practice.restart.aria')"
        @click="restart"
        @pointerup="dropFocus"
      >
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M5 5v14M19 6.5 9 12l10 5.5v-11Z"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      </button>

      <button
        class="icon-btn loop-btn"
        :class="{ 'has-range': store.loopBars, 'is-on': store.loop }"
        type="button"
        :title="loopTitle"
        :aria-label="loopTitle"
        :aria-pressed="store.loop"
        @click="store.toggleLoop(); dropFocus($event)"
      >
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M17 3.5 20 6l-3 2.5M4 12a6 6 0 0 1 6-6h10M7 20.5 4 18l3-2.5M20 12a6 6 0 0 1-6 6H4"
            stroke="currentColor"
            stroke-width="1.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <span class="loop-btn-label">A→B</span>
      </button>

      <div class="ramp">
        <button
          class="icon-btn"
          :class="{ 'is-on': store.rampEnabled }"
          type="button"
          :title="rampTitle"
          :aria-label="t('practice.ramp.buttonAria')"
          :aria-pressed="store.rampEnabled"
          :aria-expanded="rampOpen"
          aria-controls="practice-ramp-panel"
          @click="toggleRamp(); dropFocus($event)"
        >
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M4.5 17a8 8 0 1 1 15 0"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
            />
            <path
              d="m12 13 4-3.5"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
            />
            <circle cx="12" cy="13" r="1.4" fill="currentColor" />
          </svg>
        </button>

        <PracticeRampPanel :open="rampOpen" />
      </div>

      <div class="time-display" role="status">
        <span class="time-current">{{ currentTime }}</span>
        <span class="time-sep">/</span>
        <span class="time-total">{{ totalTime }}</span>
      </div>

      <div class="seek-wrap">
        <input
          type="range"
          min="0"
          :max="Math.max(0, store.duration)"
          step="0.01"
          :value="store.time"
          :aria-label="t('practice.seek.aria')"
          :style="{ '--p': `${seekPercent}%` }"
          @input="onSeekInput"
          @change="onSeekChange"
        />
      </div>

      <button
        class="icon-btn extra-btn"
        type="button"
        :title="t('practice.extra.buttonTitle')"
        :aria-label="t('practice.extra.buttonAria')"
        :aria-expanded="extraOpen"
        aria-controls="practice-transport-extra"
        @click="toggleExtra(); dropFocus($event)"
      >
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
          />
          <circle cx="15" cy="7" r="2" stroke="currentColor" stroke-width="1.7" />
          <circle cx="9" cy="12" r="2" stroke="currentColor" stroke-width="1.7" />
          <circle cx="17" cy="17" r="2" stroke="currentColor" stroke-width="1.7" />
        </svg>
      </button>

      <button
        class="icon-btn mute-btn"
        :class="{ 'is-muted': store.muted }"
        type="button"
        :title="muteTitle"
        :aria-label="muteLabel"
        :aria-pressed="store.muted"
        @click="toggleMute(); dropFocus($event)"
      >
        <svg class="icon-volume" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M4 9.5v5h3.2L12 18V6L7.2 9.5H4Z"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linejoin="round"
          />
          <path
            d="M15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.7 7.7 0 0 1 0 11"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
          />
        </svg>
        <svg class="icon-muted" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M4 9.5v5h3.2L12 18V6L7.2 9.5H4Z"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linejoin="round"
          />
          <path
            d="m16 9.5 5 5m0-5-5 5"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
          />
        </svg>
      </button>
    </div>

    <div id="practice-transport-extra" class="transport-extra">
      <div class="transport-extra-panel">
        <div class="bar-strip">
          <PracticeBarRuler />
        </div>
        <PracticeSettingsPanel />
      </div>
    </div>
  </footer>
</template>

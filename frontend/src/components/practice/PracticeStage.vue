<script setup lang="ts">
// Сцена практики: контейнер грифа и жизненный цикл императивного рендерера.
//
// Ноты не в шаблоне: `StageRenderer` двигает их прямым `transform` каждый кадр
// (см. `trainer/stage/renderer.ts`). Vue владеет только разметкой-обёрткой,
// размерами и подписками, поэтому на 60 fps не перерисовывается ни один узел
// ноты.

import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { usePracticeStore } from "@/stores/practice";
import { bindListeners } from "@/trainer/dom";
import { setupStageScrub } from "@/trainer/gestures";
import { createLabels, type NoteLabels } from "@/trainer/labels";
import type { LabelMode } from "@/trainer/stage/notes";
import { StageRenderer, activeTrack } from "@/trainer/stage/renderer";

const emit = defineEmits<{
  chord: [payload: { symbol: string; x: number; y: number }];
}>();

const { t, locale } = useI18n();
const store = usePracticeStore();

const stageEl = ref<HTMLElement | null>(null);
const gridEl = ref<HTMLElement | null>(null);
const laneBandsEl = ref<HTMLElement | null>(null);
const stringsEl = ref<HTMLElement | null>(null);
const loopRegionEl = ref<HTMLElement | null>(null);
const notesLayerEl = ref<HTMLElement | null>(null);
const chordsLayerEl = ref<HTMLElement | null>(null);
const playheadEl = ref<HTMLElement | null>(null);
const ballEl = ref<HTMLElement | null>(null);
const stringLabelsEl = ref<HTMLElement | null>(null);
const hitLayerEl = ref<HTMLElement | null>(null);

/** `t()` с плюралом: vue-i18n выбирает форму по числу (правила — в `locales`). */
function translate(
  key: string,
  named?: Record<string, unknown>,
  plural?: number,
): string {
  if (plural === undefined) return String(t(key, named ?? {}));
  return String(t(key, named ?? {}, plural));
}

function makeLabels(): NoteLabels {
  return createLabels(translate);
}

let labels = makeLabels();
let renderer: StageRenderer | null = null;
let stopScrub: (() => void) | null = null;
let stopChordClick: (() => void) | null = null;
let stopPass: (() => void) | null = null;
let stopResize: (() => void) | null = null;
let observer: ResizeObserver | null = null;

// The heartbeat flash of the ramp speed: 0.3 s growth, 0.7 s fall to zero.
const SPEED_FLASH_MS = 900;
const speedFlash = ref<{ bpm: number; percent: number } | null>(null);
const speedFlashKey = ref(0);
let speedFlashTimer = 0;
// The ceiling flash is shown only once: repeats at max speed are silent.
let ceilingFlashShown = false;

// Beat of the metronome: the audio engine bumps `store.beatPulse` when the
// click fires, so the strip lights up together with the sound.
const beatPulseKey = ref(0);

function hideSpeedFlash(): void {
  if (speedFlashTimer) {
    window.clearTimeout(speedFlashTimer);
    speedFlashTimer = 0;
  }
  speedFlash.value = null;
}

function showSpeedFlash(percent: number): void {
  if (!store.rampEnabled) return;

  const atCeiling = percent >= store.ramp.max;
  if (atCeiling && ceilingFlashShown && store.rampPass > 0) return;
  ceilingFlashShown = atCeiling;

  const baseBpm = store.song?.bpm ?? 120;
  speedFlash.value = {
    bpm: Math.round((baseBpm * percent) / 100),
    percent: Math.round(percent),
  };
  speedFlashKey.value += 1;
  if (speedFlashTimer) window.clearTimeout(speedFlashTimer);
  speedFlashTimer = window.setTimeout(hideSpeedFlash, SPEED_FLASH_MS);
}

/** ~20 % of the neck width, clamped in CSS. */
function syncFlashSize(): void {
  const stage = stageEl.value;
  if (!stage) return;

  const width = stage.clientWidth || stage.getBoundingClientRect().width;
  if (width > 0) {
    stage.style.setProperty("--speed-flash-size", `${Math.round(width * 0.17)}px`);
  }
}

// The transport never schedules its own frames (task 02): the page owns the
// loop that advances the clock and hands the lookahead to the synth. Without
// it playback sounds exactly one lookahead window and the neck stands still.
let rafId = 0;

function tick(): void {
  store.frame();
  rafId = store.playing ? window.requestAnimationFrame(tick) : 0;
}

// The top-left plate shows the bar under the playhead, so a language switch and
// a drag/seek redraw the same derived label.
const statusText = computed(() => {
  if (!store.song || !store.barCount) return t("practice.status.ready");
  if (store.time >= store.duration - 0.01) return t("practice.status.finished");

  const bar = store.activeBar + 1;
  return store.playing
    ? t("practice.bar.now", { n: bar })
    : t("practice.bar.nowPaused", { n: bar });
});

const loopLabel = computed(() => {
  const bars = store.loopBars;
  if (!bars) return "";

  return bars.from === bars.to
    ? t("practice.loop.singleBar", { n: bars.from + 1 })
    : t("practice.loop.range", { from: bars.from + 1, to: bars.to + 1 });
});

const loopTitle = computed(() =>
  loopLabel.value ? t("practice.loop.regionTitle", { range: loopLabel.value }) : "",
);

// The stage greets an empty file instead of an empty neck.
const emptyTitle = computed(() => {
  if (!store.song) return t("practice.empty.noTrack");
  return activeTrack(store.song)?.notes.length ? "" : t("practice.empty.noNotes");
});

function syncLoop(): void {
  renderer?.setLoop(
    store.loopBars ? { start: store.loopStart, end: store.loopEnd } : null,
  );
}

onMounted(() => {
  if (
    !stageEl.value ||
    !gridEl.value ||
    !laneBandsEl.value ||
    !stringsEl.value ||
    !loopRegionEl.value ||
    !notesLayerEl.value ||
    !chordsLayerEl.value ||
    !playheadEl.value ||
    !ballEl.value ||
    !stringLabelsEl.value ||
    !hitLayerEl.value
  ) {
    return;
  }

  renderer = new StageRenderer(
    {
      stage: stageEl.value,
      grid: gridEl.value,
      laneBands: laneBandsEl.value,
      strings: stringsEl.value,
      loopRegion: loopRegionEl.value,
      notesLayer: notesLayerEl.value,
      chordsLayer: chordsLayerEl.value,
      playhead: playheadEl.value,
      ball: ballEl.value,
      stringLabels: stringLabelsEl.value,
      hitLayer: hitLayerEl.value,
    },
    labels,
  );

  renderer.setSong(store.song, store.labelMode as LabelMode);
  renderer.setChordsVisible(store.showChords);
  syncLoop();
  syncFlashSize();
  renderer.render(store.time);
  stopPass = store.on("pass", ({ percent }) => showSpeedFlash(percent));

  if (typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(() => {
      renderer?.layout();
      syncFlashSize();
    });
    observer.observe(stageEl.value);
  } else {
    stopResize = bindListeners((on) => on(window, "resize", onResize));
  }

  if (store.playing) rafId = window.requestAnimationFrame(tick);

  stopScrub = setupStageScrub({
    stage: stageEl.value,
    time: () => store.time,
    playing: () => store.playing,
    pause: () => store.pausePlayback(),
    seek: (value) => store.seekTo(value),
    // Масштаб знает рендерер: он же считает `pxPerSec` для нот.
    scrub: (startTime, dx) => renderer?.scrubTime(startTime, dx) ?? startTime,
    togglePlay: () => void store.togglePlay(),
  });

  const layer = chordsLayerEl.value;
  stopChordClick = bindListeners((on) =>
    on(layer, "click", (event) => {
      const chip = (event.target as Element | null)?.closest?.(".chord-chip") as
        | HTMLElement
        | null;
      if (!chip) return;
      const symbol = chip.dataset.symbol ?? chip.textContent?.trim() ?? "";
      if (!symbol) return;
      const rect = chip.getBoundingClientRect();
      // Keyboard activation reports no pointer position; anchor to the chip.
      const keyboard = event.detail === 0;
      emit("chord", {
        symbol,
        x: keyboard ? rect.left + rect.width / 2 : event.clientX,
        y: keyboard ? rect.bottom : event.clientY,
      });
    }),
  );
});

function onResize(): void {
  renderer?.layout();
  syncFlashSize();
}

onBeforeUnmount(() => {
  if (rafId) window.cancelAnimationFrame(rafId);
  rafId = 0;
  stopScrub?.();
  stopScrub = null;
  stopChordClick?.();
  stopChordClick = null;
  stopPass?.();
  stopPass = null;
  hideSpeedFlash();
  observer?.disconnect();
  observer = null;
  stopResize?.();
  stopResize = null;
  renderer?.destroy();
  renderer = null;
});

watch(
  () => store.time,
  (value) => renderer?.render(value),
);
// Playback itself is advanced by `tick`; the watcher above only redraws.
watch(
  () => store.playing,
  (playing) => {
    if (playing && !rafId) rafId = window.requestAnimationFrame(tick);
  },
);
watch(
  () => store.song,
  (song) => {
    hideSpeedFlash();
    beatPulseKey.value = 0;
    renderer?.setSong(song, store.labelMode as LabelMode);
    renderer?.setChordsVisible(store.showChords);
    syncLoop();
    renderer?.render(store.time);
  },
);
watch(
  () => store.beatPulse,
  (value) => {
    if (store.metronomeMode === "sound-pulse" && store.playing) {
      beatPulseKey.value = value;
    }
  },
);
watch(
  () => store.metronomeMode,
  (mode) => {
    if (mode !== "sound-pulse") beatPulseKey.value = 0;
  },
);
watch(
  () => store.rampEnabled,
  (enabled) => {
    if (!enabled) hideSpeedFlash();
  },
);
watch(
  () => store.labelMode,
  (mode) => renderer?.setLabelMode(mode as LabelMode),
);
watch(
  () => store.showChords,
  (visible) => renderer?.setChordsVisible(visible),
);
watch(() => [store.loopBars, store.loopStart, store.loopEnd], syncLoop);
watch(locale, () => {
  labels = makeLabels();
  renderer?.setLabels(labels);
});
</script>

<template>
  <div
    ref="stageEl"
    class="stage"
    role="group"
    :aria-label="t('practice.stage.aria')"
  >
    <div ref="gridEl" class="stage-grid"></div>
    <div ref="laneBandsEl" class="lane-bands"></div>
    <div ref="stringsEl" class="strings"></div>

    <div ref="loopRegionEl" class="loop-region" :title="loopTitle" hidden>
      <span class="loop-region-label">{{ loopLabel }}</span>
    </div>

    <div ref="chordsLayerEl" class="chords-layer" hidden></div>
    <div ref="notesLayerEl" class="notes-layer"></div>

    <div ref="playheadEl" class="playhead">
      <div class="playhead-line"></div>
      <div class="playhead-glow"></div>
    </div>
    <div ref="ballEl" class="ball"></div>
    <div ref="stringLabelsEl" class="string-labels"></div>

    <div
      v-if="beatPulseKey > 0"
      :key="beatPulseKey"
      class="beat-pulse"
      aria-hidden="true"
    ></div>

    <div
      v-if="speedFlash !== null"
      :key="speedFlashKey"
      class="speed-flash"
      aria-hidden="true"
    >
      {{
        t("practice.stage.speedFlash", {
          bpm: speedFlash.bpm,
          speed: speedFlash.percent,
        })
      }}
    </div>

    <div class="stage-topline">
      <span class="now-playing">{{ statusText }}</span>
    </div>
    <div class="stage-shade"></div>
    <div ref="hitLayerEl" class="hit-layer"></div>

    <!-- An empty file says so instead of showing a silent neck. -->
    <div v-if="emptyTitle" class="empty-state" role="status">
      <span class="empty-icon" aria-hidden="true">♪</span>
      <span>
        <strong>{{ emptyTitle }}</strong>
        <span>{{ t("practice.empty.writeCheck") }}</span>
      </span>
    </div>
  </div>
</template>

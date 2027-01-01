<script setup lang="ts">
// Popover with the guitar voicings of one chord marker. It shows one diagram
// at a time; arrows (and Left/Right) cycle through the voicings. The chord
// data is already prefetched for the whole track, but a missing or failed
// symbol still has its loading, error and empty states here.

import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import ChordDiagram from "@/components/practice/ChordDiagram.vue";
import { useChordStore } from "@/stores/chords";
import { setupDismissableOverlay } from "@/trainer/overlays";

const props = defineProps<{
  symbol: string;
  anchor: { x: number; y: number };
}>();

const emit = defineEmits<{ close: [] }>();

const { t } = useI18n();
const chords = useChordStore();

const panelEl = ref<HTMLElement | null>(null);
const index = ref(0);
const style = ref<Record<string, string>>({});

const GAP = 8;
const MARGIN = 12;
const FALLBACK_WIDTH = 236;
const FALLBACK_HEIGHT = 280;

const voicings = computed(() => {
  const value = chords.voicingsFor(props.symbol);
  return Array.isArray(value) ? value : [];
});
const state = computed<"loading" | "error" | "empty" | "ready">(() => {
  const value = chords.voicingsFor(props.symbol);
  if (value === null) return "empty";
  if (Array.isArray(value)) return value.length ? "ready" : "empty";
  if (chords.hasFailed(props.symbol)) return "error";
  return "loading";
});
const currentIndex = computed(() =>
  Math.min(index.value, Math.max(0, voicings.value.length - 1)),
);
const current = computed(() => voicings.value[currentIndex.value] ?? null);
const diagramLabel = computed(() =>
  t("practice.chord.diagramAria", {
    symbol: props.symbol,
    current: currentIndex.value + 1,
    total: voicings.value.length,
  }),
);

function step(delta: number): void {
  const total = voicings.value.length;
  if (total < 2) return;
  index.value = (currentIndex.value + delta + total) % total;
}

function place(): void {
  const rect = panelEl.value?.getBoundingClientRect();
  const width = rect?.width || FALLBACK_WIDTH;
  const height = rect?.height || FALLBACK_HEIGHT;
  const vw = window.innerWidth || 1024;
  const vh = window.innerHeight || 768;

  const left = Math.min(
    Math.max(MARGIN, props.anchor.x - width / 2),
    Math.max(MARGIN, vw - width - MARGIN),
  );
  let top = props.anchor.y + GAP;
  if (top + height > vh - MARGIN) {
    const above = props.anchor.y - height - GAP;
    top =
      above >= MARGIN
        ? above
        : Math.max(MARGIN, Math.min(vh - height - MARGIN, top));
  }

  style.value = {
    "--pop-x": `${Math.round(left)}px`,
    "--pop-y": `${Math.round(top)}px`,
  };
}

function onKeydown(event: KeyboardEvent): void {
  if (event.code === "ArrowLeft") {
    event.preventDefault();
    event.stopPropagation();
    step(-1);
  } else if (event.code === "ArrowRight") {
    event.preventDefault();
    event.stopPropagation();
    step(1);
  }
}

function retry(): void {
  void chords.load([props.symbol], true);
}

let stopOverlay: (() => void) | null = null;

onMounted(() => {
  stopOverlay = setupDismissableOverlay({
    isOpen: () => true,
    close: () => emit("close"),
    inside: (target) =>
      target.closest(".chord-popover, .chord-chip") !== null,
  });
  void nextTick(() => {
    panelEl.value?.focus();
    place();
  });
});

onBeforeUnmount(() => {
  stopOverlay?.();
  stopOverlay = null;
});

watch(
  () => props.symbol,
  (symbol) => {
    index.value = 0;
    void chords.load([symbol]);
  },
  { immediate: true },
);
watch(
  () => [
    props.anchor.x,
    props.anchor.y,
    state.value,
    voicings.value.length,
    currentIndex.value,
  ],
  () => {
    void nextTick(place);
  },
);
</script>

<template>
  <div
    ref="panelEl"
    class="chord-popover"
    role="dialog"
    tabindex="-1"
    :aria-label="t('practice.chord.aria', { symbol })"
    :style="style"
    @keydown="onKeydown"
  >
    <div class="chord-popover__head">
      <span class="chord-popover__symbol">{{ symbol }}</span>
      <button
        class="chord-popover__close"
        type="button"
        :aria-label="t('practice.chord.close')"
        :title="t('practice.chord.close')"
        @click="emit('close')"
      >
        <span aria-hidden="true">×</span>
      </button>
    </div>

    <div class="chord-popover__body">
      <p
        v-if="state === 'loading'"
        class="chord-popover__state"
        role="status"
      >
        {{ t("practice.chord.loading") }}
      </p>

      <div v-else-if="state === 'error'" class="chord-popover__state" role="alert">
        <span>{{ t("practice.chord.loadFailed") }}</span>
        <button class="btn btn--small" type="button" @click="retry">
          {{ t("common.retry") }}
        </button>
      </div>

      <p v-else-if="state === 'empty'" class="chord-popover__state">
        {{ t("practice.chord.empty") }}
      </p>

      <template v-else-if="current">
        <ChordDiagram
          :frets="current.frets"
          :fingers="current.fingers"
          :label="diagramLabel"
        />

        <div v-if="voicings.length > 1" class="chord-popover__nav">
          <button
            class="chord-popover__arrow"
            type="button"
            :aria-label="t('practice.chord.prev')"
            :title="t('practice.chord.prev')"
            @click="step(-1)"
          >
            <span aria-hidden="true">←</span>
          </button>
          <span class="chord-popover__counter" aria-live="polite">
            {{
              t("practice.chord.counter", {
                current: currentIndex + 1,
                total: voicings.length,
              })
            }}
          </span>
          <button
            class="chord-popover__arrow"
            type="button"
            :aria-label="t('practice.chord.next')"
            :title="t('practice.chord.next')"
            @click="step(1)"
          >
            <span aria-hidden="true">→</span>
          </button>
        </div>
      </template>
    </div>
  </div>
</template>

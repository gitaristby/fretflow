<script setup lang="ts">
// Линейка тактов: перемотка и выбор диапазона A–B.
//
// Ячейка — кнопка: клик ведёт на такт и запоминает начало диапазона, Shift+клик
// (или Shift+Enter с клавиатуры) закрывает A–B, повторный клик по началу
// сбрасывает выбор. На тач-экране Shift нет, поэтому диапазон набирается
// долгим нажатием (`trainer/gestures.ts`).
//
// Чистая арифметика диапазона живёт в `trainer/time/barloop.ts`, состояние
// «начало выбрано, ждём пару» — здесь, потому что это состояние страницы.

import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { usePracticeStore } from "@/stores/practice";
import { bindListeners } from "@/trainer/dom";
import { setupBarTouchPress, type BarPressState } from "@/trainer/gestures";
import { barLabel } from "@/trainer/model/bars";
import { clampBar, pickBarRange } from "@/trainer/time/barloop";

const { t, locale } = useI18n();
const store = usePracticeStore();

const rulerEl = ref<HTMLElement | null>(null);

/** Начало диапазона, уже выбранное и ждущее второй такт. */
const pendingBar = ref<number | null>(null);
/** Shift зажат: якорь показывается как подсказка к клику. */
const shiftHeld = ref(false);
/** Начало диапазона набрано долгим нажатием на тач-экране. */
const touchAnchor = ref(false);
/** Такт под пальцем, пока диапазон тянется. */
const previewBar = ref<number | null>(null);

let press: { state: BarPressState; dispose: () => void } | null = null;
let stopShift = (): void => {};

const bars = computed(() => {
  const count = store.barCount;
  const seconds = store.barSeconds;
  const duration = store.song?.contentDuration ?? store.duration;

  return Array.from({ length: count }, (_, index) => {
    const description = barLabel(index, seconds, duration);
    const title = description.incomplete
      ? t("practice.bar.labelIncomplete", { n: description.number })
      : t("practice.bar.label", { n: description.number });

    return { index, title };
  });
});

const preview = computed(() => {
  if (!touchAnchor.value || pendingBar.value === null || previewBar.value === null) {
    return null;
  }

  const a = pendingBar.value;
  const b = previewBar.value;
  return { from: Math.min(a, b), to: Math.max(a, b) };
});

function isSelected(index: number): boolean {
  const range = store.loopBars;
  if (!range) return false;
  return index >= range.from && index <= range.to;
}

function cellClass(index: number): string[] {
  const classes: string[] = [];
  const range = store.loopBars;
  const selected = isSelected(index);

  if (index === store.activeBar) classes.push("is-active");
  if (selected && range) {
    classes.push("is-selected");
    if (index === range.from) classes.push("is-range-start");
    if (index === range.to) classes.push("is-range-end");
  }

  const anchorVisible = shiftHeld.value || touchAnchor.value;
  if (
    anchorVisible &&
    index === pendingBar.value &&
    (!selected || touchAnchor.value)
  ) {
    classes.push("is-anchor");
  }

  if (preview.value && index >= preview.value.from && index <= preview.value.to) {
    classes.push("is-preview");
  }

  return classes;
}

function clearPending(): void {
  if (pendingBar.value === null && !touchAnchor.value && previewBar.value === null) {
    return;
  }

  pendingBar.value = null;
  touchAnchor.value = false;
  previewBar.value = null;
}

function onClick(event: MouseEvent, index: number): void {
  // The long press already did its job; its click must not seek as well.
  if (press?.state.suppressClick) {
    press.state.suppressClick = false;
    return;
  }

  // A click is the most reliable Shift report (a keydown can be missed when the
  // page was not focused yet).
  shiftHeld.value = event.shiftKey;

  // Shift selects an A–B range, but only after two bars: the first click just
  // marks the anchor, the second one (same bar allowed) closes the range.
  if (event.shiftKey) {
    const pick = pickBarRange(index, pendingBar.value, store.barCount);
    pendingBar.value = pick.pendingBar;
    if (pick.range) store.setLoopBars(pick.range.from, pick.range.to);
    return;
  }

  // A plain click navigates and drops an old range, so "click A, then
  // Shift+click B" picks A–B on a mouse. A keyboard activation (`detail === 0`)
  // counts as a mouse click, because it can arm the start bar for Shift+Enter.
  clearPending();
  store.goToBar(index);

  if (event.detail === 0 || press?.state.lastPointerType === "mouse") {
    pendingBar.value = clampBar(index, store.barCount);
  }
}

onMounted(() => {
  const ruler = rulerEl.value;
  if (!ruler) return;

  press = setupBarTouchPress({
    ruler,
    arm: (index) => {
      const pick = pickBarRange(index, pendingBar.value, store.barCount);
      pendingBar.value = pick.pendingBar;

      if (pick.range) {
        touchAnchor.value = false;
        previewBar.value = null;
        return pick.range;
      }

      // The start bar is armed: the finger may now be dragged onto the end bar.
      touchAnchor.value = true;
      previewBar.value = null;
      return null;
    },
    extend: (index) => {
      if (!touchAnchor.value || pendingBar.value === null) return;
      const bar = clampBar(index, store.barCount);
      if (bar !== previewBar.value) previewBar.value = bar;
    },
    release: () => {
      if (!touchAnchor.value || pendingBar.value === null) {
        previewBar.value = null;
        return null;
      }

      const from = pendingBar.value;
      const to = previewBar.value;
      previewBar.value = null;

      // A release on the start bar is not a drag: the mark stays armed.
      if (to === null || to === from) return null;

      touchAnchor.value = false;
      pendingBar.value = null;
      return { from: Math.min(from, to), to: Math.max(from, to) };
    },
    cancel: () => {
      previewBar.value = null;
    },
    apply: (range) => store.setLoopBars(range.from, range.to),
  });

  function onShift(event: KeyboardEvent): void {
    const held = event.key === "Shift" || event.shiftKey;
    if (held !== shiftHeld.value) shiftHeld.value = held;
  }

  function onShiftUp(): void {
    shiftHeld.value = false;
  }

  function onBlur(): void {
    shiftHeld.value = false;
  }

  stopShift = bindListeners((on) => {
    on(window, "keydown", onShift);
    on(window, "keyup", onShiftUp);
    on(window, "blur", onBlur);
  });
});

onBeforeUnmount(() => {
  stopShift();
  press?.dispose();
  press = null;
});

// Highlight the bar under the playhead; scrolls the ruler while playing.
watch(
  () => [store.activeBar, store.playing, store.barCount] as const,
  ([active, playing]) => {
    if (!playing) return;
    const cell = rulerEl.value?.children[active] as HTMLElement | undefined;
    cell?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  },
);

// A new track resets the arithmetic of the range together with the store.
watch(
  () => [store.song, locale.value] as const,
  () => clearPending(),
);
</script>

<template>
  <div
    ref="rulerEl"
    class="bar-ruler"
    role="group"
    :aria-label="t('practice.bars.rulerAria')"
  >
    <button
      v-for="bar in bars"
      :key="bar.index"
      type="button"
      class="bar-cell"
      :class="cellClass(bar.index)"
      :data-bar="bar.index"
      :title="bar.title"
      :aria-label="bar.title"
      :aria-pressed="isSelected(bar.index)"
      @click="onClick($event, bar.index)"
    >
      {{ bar.index + 1 }}
    </button>
  </div>
</template>

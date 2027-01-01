<script setup lang="ts">
// Попап разгона: границы, шаг и статус прохода.
//
// Границы нормализует стор
// (`normalizeRamp`: `min <= max - step`), поэтому «от» не может обогнать «до»;
// компонент только передаёт введённые проценты.

import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { usePracticeStore } from "@/stores/practice";
import { SPEED_MAX, SPEED_MIN } from "@/trainer/model/ramp";

const props = defineProps<{ open: boolean }>();

const { t } = useI18n();
const store = usePracticeStore();

const panelEl = ref<HTMLElement | null>(null);

// The trigger button drops its focus on pointer activation so Space keeps
// controlling playback; focus the dialog instead of leaving it on <body>.
watch(
  () => props.open,
  async (open) => {
    if (!open) return;
    await nextTick();
    panelEl.value?.focus();
  },
);

const STEPS = [1, 3, 6, 10];

const stepOptions = computed(() => {
  const values = [...STEPS];
  if (!values.includes(store.ramp.step)) values.push(store.ramp.step);
  return values.sort((a, b) => a - b);
});

const summary = computed(() =>
  t("practice.ramp.summary", {
    min: store.ramp.min,
    max: store.ramp.max,
    step: store.ramp.step,
  }),
);

/** Строка состояния: выключен, ждёт повтор или показывает проход и скорость. */
const status = computed(() => {
  if (!store.rampEnabled) return t("practice.ramp.off");
  if (!store.loop) return t("practice.ramp.needLoop");

  const speed = Math.round(store.speed * 100);
  const params = { pass: store.rampPass + 1, speed };

  return speed >= store.ramp.max
    ? t("practice.ramp.nowCeiling", params)
    : t("practice.ramp.now", params);
});

function fill(value: number): string {
  const span = SPEED_MAX - SPEED_MIN;
  const percent = span > 0 ? ((value - SPEED_MIN) / span) * 100 : 0;
  return `${Math.max(0, Math.min(100, percent))}%`;
}

function onToggle(event: Event): void {
  store.setRampEnabled((event.target as HTMLInputElement).checked);
}

function onMin(event: Event): void {
  store.setRampRange({ min: Number((event.target as HTMLInputElement).value) });
}

function onMax(event: Event): void {
  store.setRampRange({ max: Number((event.target as HTMLInputElement).value) });
}

function onStep(event: Event): void {
  store.setRampStep(Number((event.target as HTMLSelectElement).value));
}
</script>

<template>
  <div
    id="practice-ramp-panel"
    ref="panelEl"
    class="ramp-panel"
    role="dialog"
    tabindex="-1"
    :aria-label="t('practice.ramp.head')"
    :hidden="!open"
  >
    <div class="ramp-head">
      <span>{{ t("practice.ramp.head") }}</span>
      <label class="switch-field">
        <input
          type="checkbox"
          :checked="store.rampEnabled"
          @change="onToggle"
        />
        <span class="switch"></span>
      </label>
    </div>

    <label class="ramp-field">
      <span>
        <span>{{ t("practice.ramp.from") }}</span>
        <b>{{ store.ramp.min }} %</b>
      </span>
      <input
        type="range"
        :min="SPEED_MIN"
        :max="SPEED_MAX"
        step="5"
        :value="store.ramp.min"
        :style="{ '--p': fill(store.ramp.min) }"
        @input="onMin"
      />
    </label>

    <label class="ramp-field">
      <span>
        <span>{{ t("practice.ramp.to") }}</span>
        <b>{{ store.ramp.max }} %</b>
      </span>
      <input
        type="range"
        :min="SPEED_MIN"
        :max="SPEED_MAX"
        step="5"
        :value="store.ramp.max"
        :style="{ '--p': fill(store.ramp.max) }"
        @input="onMax"
      />
    </label>

    <label class="ramp-field">
      <span><span>{{ t("practice.ramp.step") }}</span></span>
      <select :value="String(store.ramp.step)" @change="onStep">
        <option
          v-for="step in stepOptions"
          :key="step"
          :value="String(step)"
        >
          {{ step }} %
        </option>
      </select>
    </label>

    <p class="ramp-summary">{{ summary }}</p>
    <p class="ramp-now" role="status">{{ status }}</p>

    <button class="ramp-reset" type="button" @click="store.resetRamp()">
      {{ t("practice.ramp.reset") }}
    </button>
  </div>
</template>

<script setup lang="ts">
// Настройки сессии: скорость, подписи грифа, тише ли мелодия, громкость.
//
// Все значения живут в сторе задачи 02, компонент только читает их и вызывает
// действия: собственной арифметики скорости и громкости здесь нет. Дорожка не
// выбирается: страница всегда играет одну — гитарную для сгенерированного трека
// и выбранную при импорте для загруженного.

import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";

import { usePracticeStore } from "@/stores/practice";
import { SPEED_LEVELS } from "@/trainer/model/ramp";
import { useMediaQuery } from "@/utils/mediaQuery";

const { t } = useI18n();
const store = usePracticeStore();
const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");

/** Скорость показана в процентах; стор хранит доли. */
const speedPercent = computed(() => Math.round(store.speed * 100));

const speedOptions = computed(() => {
  const options = SPEED_LEVELS.map((percent) => ({
    value: String(percent / 100),
    label: `${percent} %`,
  }));

  // The select must always show the real speed, including a ramp value that is
  // not one of the fixed levels.
  if (!SPEED_LEVELS.includes(speedPercent.value)) {
    options.push({
      value: String(speedPercent.value / 100),
      label: `${speedPercent.value} %`,
    });
  }

  return options;
});

const volumePercent = computed(() => Math.round(store.volume * 100));

function onSpeed(event: Event): void {
  store.changeSpeedFromUser(Number((event.target as HTMLSelectElement).value));
}

function onLabelMode(event: Event): void {
  store.setLabelMode((event.target as HTMLSelectElement).value);
}

function onMelodyMute(event: Event): void {
  store.setMelodyMuted((event.target as HTMLInputElement).checked);
}

function onChords(event: Event): void {
  store.setShowChords((event.target as HTMLInputElement).checked);
}

function onVolume(event: Event): void {
  store.setVolume(Number((event.target as HTMLInputElement).value));
}

function onMetronome(event: Event): void {
  store.setMetronomeMode((event.target as HTMLSelectElement).value);
}

// The pulse is decoration, so a system that asks for reduced motion gets the
// sound-only choice: an already selected pulse mode falls back to "sound".
watch(
  reducedMotion,
  (reduced) => {
    if (reduced && store.metronomeMode === "sound-pulse") {
      store.setMetronomeMode("sound");
    }
  },
  { immediate: true },
);
</script>

<template>
  <div class="transport-settings">
    <label class="field">
      <span>{{ t("practice.speed.field") }}</span>
      <select :value="String(speedPercent / 100)" @change="onSpeed">
        <option
          v-for="option in speedOptions"
          :key="option.value"
          :value="option.value"
        >
          {{ option.label }}
        </option>
      </select>
    </label>

    <label class="field">
      <span>{{ t("practice.labels.field") }}</span>
      <select :value="store.labelMode" @change="onLabelMode">
        <option value="fret">{{ t("practice.labels.frets") }}</option>
        <option value="name">{{ t("practice.labels.notes") }}</option>
      </select>
    </label>

    <label
      class="field"
      :title="reducedMotion ? t('practice.metronome.reducedMotion') : undefined"
    >
      <span>{{ t("practice.metronome.field") }}</span>
      <select
        class="metronome-select"
        :value="store.metronomeMode"
        @change="onMetronome"
      >
        <option value="off">{{ t("practice.metronome.off") }}</option>
        <option value="sound">{{ t("practice.metronome.sound") }}</option>
        <option value="sound-pulse" :disabled="reducedMotion">
          {{ t("practice.metronome.soundPulse") }}
        </option>
      </select>
    </label>

    <label class="switch-field" :title="t('practice.chords.title')">
      <input type="checkbox" :checked="store.showChords" @change="onChords" />
      <span class="switch"></span>
      <span>{{ t("practice.chords.field") }}</span>
    </label>

    <label class="switch-field" :title="t('practice.melodyMute.title')">
      <input
        type="checkbox"
        :checked="store.melodyMuted"
        @change="onMelodyMute"
      />
      <span class="switch"></span>
      <span>{{ t("practice.melodyMute.label") }}</span>
    </label>

    <label class="volume-field" :title="t('practice.volume.title')">
      <span>{{ t("practice.volume.field") }}</span>
      <input
        type="range"
        min="0"
        max="100"
        step="1"
        :value="volumePercent"
        :style="{ '--p': `${volumePercent}%` }"
        @input="onVolume"
      />
    </label>
  </div>
</template>

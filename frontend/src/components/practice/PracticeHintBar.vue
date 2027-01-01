<script setup lang="ts">
// Подсказки клавиш и легенда пальцев.
//
// Скрываются на узких экранах (`.practice .hintbar` в responsive.css): на
// телефоне клавиатуры нет, а место занимает сцена. Тексты — только локали.

import { useI18n } from "vue-i18n";

const { t } = useI18n();
</script>

<template>
  <div class="hintbar">
    <div class="legend" :aria-label="t('practice.legend.aria')">
      <span class="legend-title">{{ t("practice.legend.fingers") }}</span>
      <span class="legend-item"><i class="finger-dot f0"></i>0</span>
      <span class="legend-item"><i class="finger-dot f1"></i>1</span>
      <span class="legend-item"><i class="finger-dot f2"></i>2</span>
      <span class="legend-item"><i class="finger-dot f3"></i>3</span>
      <span class="legend-item"><i class="finger-dot f4"></i>4</span>
    </div>

    <div class="shortcut-hint">
      <kbd>Space</kbd> <span>{{ t("practice.hint.play") }}</span>
      <span class="hint-sep">·</span>
      <kbd>←</kbd><kbd>→</kbd> <span>{{ t("practice.hint.bar") }}</span>
      <span class="hint-sep">·</span>
      <kbd>R</kbd> <span>{{ t("practice.hint.restart") }}</span>
      <span class="hint-sep">·</span>
      <kbd>{{ t("practice.hint.drag") }}</kbd>
      <span>{{ t("practice.hint.seek") }}</span>
      <span class="hint-sep">·</span>
      <kbd>L</kbd> <span>{{ t("practice.hint.loop") }}</span>
      <span class="hint-sep">·</span>
      <kbd>T</kbd> <span>{{ t("practice.hint.ramp") }}</span>
      <span class="hint-sep">·</span>
      <kbd>M</kbd> <span>{{ t("practice.hint.mute") }}</span>
      <span class="hint-sep">·</span>
      <kbd>G</kbd> <span>{{ t("practice.hint.melody") }}</span>
    </div>
  </div>
</template>

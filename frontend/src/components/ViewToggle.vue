<script setup lang="ts">
import { useI18n } from "vue-i18n";

import type { TrackView } from "@/utils/trackView";

// Grid or table: one segment for the catalog and the library. The choice
// belongs to the page (`utils/trackView.ts`), so the segment only reports it.
const props = defineProps<{ view: TrackView }>();

const emit = defineEmits<{ "update:view": [view: TrackView] }>();

const { t } = useI18n();

function setView(next: TrackView): void {
  if (props.view === next) return;
  emit("update:view", next);
}
</script>

<template>
  <div class="view-toggle" role="group" :aria-label="t('view.label')">
    <button
      class="view-toggle__btn"
      :class="{ 'view-toggle__btn--active': view === 'grid' }"
      type="button"
      :aria-pressed="view === 'grid'"
      :aria-label="t('view.grid')"
      :title="t('view.grid')"
      @click="setView('grid')"
    >
      <span aria-hidden="true">▦</span>
    </button>
    <button
      class="view-toggle__btn"
      :class="{ 'view-toggle__btn--active': view === 'table' }"
      type="button"
      :aria-pressed="view === 'table'"
      :aria-label="t('view.table')"
      :title="t('view.table')"
      @click="setView('table')"
    >
      <span aria-hidden="true">☰</span>
    </button>
  </div>
</template>

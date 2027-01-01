<script setup lang="ts">
import { useI18n } from "vue-i18n";

import { useUiStore } from "@/stores/ui";

const { t } = useI18n();
const ui = useUiStore();
</script>

<template>
  <div class="toast-host" role="status" aria-live="polite" aria-atomic="false">
    <button
      v-for="item in ui.toasts"
      :key="item.id"
      class="toast"
      :class="`toast--${item.kind}`"
      type="button"
      :aria-label="`${item.message} — ${t('aria.dismissToast')}`"
      @click="ui.dismiss(item.id)"
    >
      <span class="toast__icon" aria-hidden="true">
        {{ item.kind === "error" ? "!" : "✓" }}
      </span>
      <span>{{ item.message }}</span>
    </button>
  </div>
</template>

<script setup lang="ts">
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Track } from "@/api/types";
import { usePlayerStore } from "@/stores/player";
import { useUiStore } from "@/stores/ui";

// Card-level trigger only: the transport itself lives in the floating
// `PlayerDock`, which stays in the viewport corner while the page scrolls.
const props = withDefaults(
  defineProps<{
    track: Track;
    // The catalog card makes listening the main action; the library row keeps
    // it secondary next to "Practice".
    variant?: "primary" | "secondary";
    icon?: "play" | "headphones";
    size?: "default" | "small";
    // Table rows have no room for the label: the glyph and the tooltip carry
    // it, exactly like the icon buttons next to it.
    iconOnly?: boolean;
  }>(),
  { variant: "primary", icon: "play", size: "default", iconOnly: false },
);

const { t } = useI18n();
const player = usePlayerStore();
const ui = useUiStore();

const isActive = computed(() => player.activeId === props.track.id);
// The store owns the rule (kind + provisioned bank); the card only renders it.
const noBank = computed(() => !player.canPlay(props.track));
const status = computed(() => (isActive.value ? player.status : "idle"));

const label = computed(() => {
  if (status.value === "loading") return t("player.loading");
  if (status.value === "playing") return t("player.pause");
  if (status.value === "paused") return t("player.resume");
  return t("track.listen");
});

const buttonTitle = computed(() =>
  noBank.value ? t("player.noBank") : label.value,
);

const glyph = computed(() => {
  if (status.value === "playing") return "❚❚";
  return props.icon === "headphones" ? "🎧" : "▶";
});

watch(
  () => player.error,
  (error) => {
    if (error && isActive.value) {
      ui.toast(t(`player.errors.${error}`), "error");
    }
  },
);

function toggle(): void {
  if (noBank.value) return;
  void player.toggle(props.track);
}
</script>

<template>
  <div class="player">
    <button
      class="btn player__toggle"
      :class="[
        variant === 'secondary' ? 'btn--secondary' : 'btn--primary',
        size === 'small' ? 'btn--small' : '',
        iconOnly ? 'btn--icon' : '',
      ]"
      type="button"
      :disabled="noBank"
      :title="buttonTitle"
      :aria-label="buttonTitle"
      :aria-pressed="status === 'playing'"
      @click="toggle"
    >
      <span aria-hidden="true">{{ glyph }}</span>
      <span v-if="!iconOnly">{{ label }}</span>
    </button>
  </div>
</template>

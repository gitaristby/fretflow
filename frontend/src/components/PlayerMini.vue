<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { PLAYER_COMPACT_QUERY } from "@/constants/player";
import { usePlayerStore } from "@/stores/player";
import { useMediaQuery } from "@/utils/mediaQuery";

// Compact transport for landscape phones: the viewport is too short for the
// floating dock, so play/pause and a passive progress bar move into the row of
// navigation links. The bar is also the expand control — tapping it opens the
// full transport as a sheet under the header, tapping it again closes the
// sheet. Nothing is rendered in the other layouts: there the dock is enough.
const { t } = useI18n();
const player = usePlayerStore();
const compact = useMediaQuery(PLAYER_COMPACT_QUERY);

const visible = computed(() => compact.value && player.activeTrack !== null);

const toggleLabel = computed(() => {
  if (player.status === "loading") return t("player.loading");
  if (player.status === "playing") return t("player.pause");
  if (player.status === "paused") return t("player.resume");
  return t("player.play");
});

const barLabel = computed(() =>
  player.expanded ? t("player.collapse") : t("player.expand"),
);

function togglePlay(): void {
  const track = player.activeTrack;
  if (track) void player.toggle(track);
}
</script>

<template>
  <div v-if="visible" class="player-mini">
    <button
      class="btn btn--ghost btn--icon btn--small player-mini__toggle"
      type="button"
      :aria-label="toggleLabel"
      :title="toggleLabel"
      :aria-pressed="player.status === 'playing'"
      @click="togglePlay"
    >
      <span aria-hidden="true">
        {{ player.status === "playing" ? "❚❚" : "▶" }}
      </span>
    </button>

    <button
      class="player-mini__bar"
      type="button"
      :aria-label="barLabel"
      :title="barLabel"
      :aria-expanded="player.expanded"
      aria-controls="player-dock"
      @click="player.toggleExpanded()"
    >
      <span
        class="player-mini__track"
        :style="{ '--fill': `${player.progress}%` }"
        aria-hidden="true"
      ></span>
      <span class="player-mini__chevron" aria-hidden="true">
        {{ player.expanded ? "▲" : "▼" }}
      </span>
    </button>
  </div>
</template>
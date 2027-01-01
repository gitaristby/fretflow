<script setup lang="ts">
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterView, useRoute } from "vue-router";

import PlayerDock from "@/components/PlayerDock.vue";
import ToastHost from "@/components/ToastHost.vue";
import TopBar from "@/components/TopBar.vue";
import { usePlayerStore } from "@/stores/player";
import { useUiStore } from "@/stores/ui";

const { t } = useI18n();
const route = useRoute();
const player = usePlayerStore();
const ui = useUiStore();
// Pages that own the viewport (the practice trainer) opt out of the centered shell.
const fullBleed = computed(() => route.meta.fullBleed === true);

// A page asked for again (a nav link to the page already on screen) gets a
// fresh instance: the key changes and the view remounts, so its `onMounted`
// runs again. The route name keeps ordinary navigation in charge of mounting.
const viewKey = computed(() => `${String(route.name)}:${ui.refreshToken}`);

// Starting over means starting from the top, like any other navigation.
watch(
  () => ui.refreshToken,
  () => window.scrollTo({ top: 0 }),
);

// Such a page also owns the sound: the trainer plays the track itself, so the
// floating transport has to close instead of mixing two players. The dock is
// global, hence the rule lives here rather than in the leaving view.
watch(fullBleed, (ownsViewport) => {
  if (ownsViewport) player.stop();
});
</script>

<template>
  <div class="app-shell" :class="{ 'app-shell--full': fullBleed }">
    <a class="skip-link" href="#main">{{ t("aria.skipToContent") }}</a>
    <TopBar />
    <main
      id="main"
      class="app-main"
      :class="{ 'app-main--full': fullBleed }"
      tabindex="-1"
    >
      <RouterView :key="viewKey" />
    </main>
    <PlayerDock />
    <ToastHost />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import { errorMessage } from "@/api/errorMessage";
import TrackCard from "@/components/TrackCard.vue";
import GeneratorForm from "@/components/generator/GeneratorForm.vue";
import { prefillFromQuery } from "@/generator/prefill";
import { useTracksStore } from "@/stores/tracks";
import { useUiStore } from "@/stores/ui";

const { t } = useI18n();
const route = useRoute();
const tracks = useTracksStore();
const ui = useUiStore();

const current = computed(() => tracks.current);

// The "open in generator" button carries the parameters of a track as query
// parameters, so the page needs no track lookup.
const prefillParams = computed(() => prefillFromQuery(route.query));

async function renameTrack(id: string, title: string): Promise<void> {
  try {
    await tracks.rename(id, title);
    ui.toast(t("toast.trackRenamed"));
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  }
}

function applyLike(id: string, count: number, liked: boolean): void {
  tracks.applyLike(id, count, liked);
}

async function removeTrack(id: string): Promise<void> {
  try {
    await tracks.remove(id);
    ui.toast(t("toast.trackDeleted"));
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  }
}

// Each visit starts from a clean slate: the result of the previous visit must
// not pose as the answer to the freshly rolled form.
onMounted(() => {
  tracks.clearCurrent();
});
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div class="page-head__text">
        <h1 class="page-head__title">{{ t("generator.title") }}</h1>
        <p class="page-head__subtitle">{{ t("generator.subtitle") }}</p>
      </div>
    </header>

    <div class="generator-layout">
      <section class="generator__host" :aria-label="t('generator.formTitle')">
        <GeneratorForm :prefill="prefillParams" />
      </section>

      <aside class="result-panel">
        <div class="section__head">
          <h2 class="section__title">{{ t("generator.result") }}</h2>
        </div>

        <TrackCard
          v-if="current"
          :track="current"
          @rename="renameTrack"
          @remove="removeTrack"
          @like="applyLike"
        />
        <div v-else class="empty">
          <span class="empty__icon" aria-hidden="true">♪</span>
          <h3 class="empty__title">{{ t("generator.placeholderTitle") }}</h3>
          <p class="empty__text">{{ t("generator.placeholder") }}</p>
        </div>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRouter } from "vue-router";

import { errorMessage } from "@/api/errorMessage";
import { importsApi } from "@/api/imports";
import { IMPORT_MAX_BYTES, IMPORT_MAX_MB } from "@/constants/importer";

const { t } = useI18n();
const router = useRouter();

const input = ref<HTMLInputElement | null>(null);
const dragging = ref(false);
const busy = ref(false);
const error = ref<string | null>(null);

function pick(): void {
  if (!busy.value) input.value?.click();
}

async function handleFile(file: File | null | undefined): Promise<void> {
  if (!file || busy.value) return;
  error.value = null;

  // Cheap checks only; the backend re-validates structure, notes and tempo.
  if (!/\.midi?$/i.test(file.name)) {
    error.value = t("upload.errors.type");
    return;
  }
  if (file.size > IMPORT_MAX_BYTES) {
    error.value = t("upload.errors.tooLarge");
    return;
  }

  busy.value = true;
  try {
    const draft = await importsApi.upload(file);
    await router.push({ name: "import", params: { id: draft.id } });
  } catch (caught) {
    error.value = errorMessage(caught);
  } finally {
    busy.value = false;
  }
}

function onInput(event: Event): void {
  const target = event.target as HTMLInputElement;
  void handleFile(target.files?.[0]);
  // Selecting the same file twice must fire `change` again.
  target.value = "";
}

function onDrop(event: DragEvent): void {
  dragging.value = false;
  void handleFile(event.dataTransfer?.files?.[0]);
}
</script>

<template>
  <div class="page">
    <RouterLink class="backlink" :to="{ name: 'library' }">
      <span aria-hidden="true">←</span>
      {{ t("upload.back") }}
    </RouterLink>

    <header class="page-head">
      <div class="page-head__text">
        <h1 class="page-head__title">{{ t("upload.title") }}</h1>
        <p class="page-head__subtitle">{{ t("upload.subtitle") }}</p>
      </div>
    </header>

    <div v-if="error" class="banner banner--error" role="alert">
      <span class="banner__icon" aria-hidden="true">!</span>
      <div class="banner__body">
        <span class="banner__title">{{ t("upload.failedTitle") }}</span>
        <span class="banner__text">{{ error }}</span>
        <div class="banner__actions">
          <button class="btn btn--small" type="button" @click="pick">
            {{ t("upload.choose") }}
          </button>
        </div>
      </div>
    </div>

    <div
      class="dropzone"
      :class="{ 'dropzone--active': dragging, 'dropzone--busy': busy }"
      role="group"
      :aria-label="t('upload.drop')"
      :aria-busy="busy"
      @dragenter.prevent="dragging = true"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="onDrop"
    >
      <!-- Hidden input: the button and the drop zone both feed it a file. -->
      <input
        ref="input"
        class="sr-only"
        type="file"
        accept=".mid,.midi,audio/midi,audio/x-midi"
        :aria-label="t('upload.choose')"
        @change="onInput"
      />

      <span class="dropzone__icon" aria-hidden="true">⇪</span>
      <p class="dropzone__title">{{ t("upload.drop") }}</p>
      <p class="hint">{{ t("upload.hint", { mb: IMPORT_MAX_MB }) }}</p>
      <button
        class="btn btn--primary"
        type="button"
        :disabled="busy"
        :aria-busy="busy"
        @click="pick"
      >
        {{ busy ? t("upload.uploading") : t("upload.choose") }}
      </button>
    </div>

    <ul class="upload-tips">
      <li>{{ t("upload.tips.format") }}</li>
      <li>{{ t("upload.tips.tempo") }}</li>
      <li>{{ t("upload.tips.voices") }}</li>
    </ul>
  </div>
</template>

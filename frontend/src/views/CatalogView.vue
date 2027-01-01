<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";

import { api } from "@/api/client";
import { errorMessage } from "@/api/errorMessage";
import type { CatalogFacets, CatalogFilters, Track } from "@/api/types";
import TrackCard from "@/components/TrackCard.vue";
import TrackTable from "@/components/TrackTable.vue";
import ViewToggle from "@/components/ViewToggle.vue";
import {
  CATALOG_PAGE_SIZE,
  TEMPO_BANDS,
  tempoBandById,
} from "@/constants/catalog";
import { stringsLabel } from "@/constants/generator";
import { paramLabel } from "@/locales/params";
import { usePlayerStore } from "@/stores/player";
import {
  readTrackView,
  saveTrackView,
  type TrackView,
} from "@/utils/trackView";

const { t, te } = useI18n();
const route = useRoute();
const router = useRouter();
const player = usePlayerStore();

const facets = ref<CatalogFacets>({ keys: [], modes: [], strings: [] });
const filters = reactive({
  key: "",
  mode: "",
  tempo: "",
  strings: [] as number[],
});

// Grid or table: the same sample, two layouts. The choice is remembered per
// device and is not part of the filter query.
const view = ref<TrackView>(readTrackView("catalog"));

const items = ref<Track[]>([]);
const total = ref(0);
const loading = ref(false);
const error = ref<string | null>(null);
const facetsError = ref<string | null>(null);

// Route query and the applied form must not race while `apply()` navigates.
let syncing = false;

const modeOptions = computed(() =>
  facets.value.modes.map((mode) => ({
    value: mode,
    label: paramLabel(t, te, "mode", mode),
  })),
);

function readQuery(value: unknown): string {
  if (Array.isArray(value)) value = value[0];
  return typeof value === "string" ? value : "";
}

// An absent query is an empty list, not `[0]`: `Number("")` is `0`, and a
// `strings=0` filter silently emptied the whole catalog on every first visit.
function readStrings(value: unknown): number[] {
  return readQuery(value)
    .split(",")
    .map((part) => part.trim())
    .filter((part) => part !== "")
    .map(Number)
    .filter((number) => Number.isInteger(number) && number > 0);
}

function parseFromQuery(): void {
  filters.key = readQuery(route.query.key);
  filters.mode = readQuery(route.query.mode);
  const tempo = readQuery(route.query.tempo);
  filters.tempo = tempoBandById(tempo) ? tempo : "";
  filters.strings = readStrings(route.query.strings);
}

function queryOf(): Record<string, string> {
  const query: Record<string, string> = {};
  if (filters.key) query.key = filters.key;
  if (filters.mode) query.mode = filters.mode;
  if (filters.tempo) query.tempo = filters.tempo;
  if (filters.strings.length > 0) {
    query.strings = [...filters.strings].sort((a, b) => a - b).join(",");
  }
  return query;
}

function buildFilters(): CatalogFilters {
  const band = filters.tempo ? tempoBandById(filters.tempo) : null;
  return {
    key: filters.key || null,
    mode: filters.mode || null,
    bpmMin: band?.min ?? null,
    bpmMax: band?.max ?? null,
    strings: [...filters.strings].sort((a, b) => a - b),
  };
}

async function loadFacets(): Promise<void> {
  facetsError.value = null;
  try {
    facets.value = await api.catalogFacets();
  } catch (caught) {
    facetsError.value = errorMessage(caught);
  }
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  // The sample is replaced, so the old cards (and their sound) must go.
  player.stop();
  try {
    const page = await api.catalog(buildFilters(), CATALOG_PAGE_SIZE);
    items.value = page.items;
    total.value = page.total;
  } catch (caught) {
    error.value = errorMessage(caught);
  } finally {
    loading.value = false;
  }
}

async function apply(): Promise<void> {
  syncing = true;
  try {
    await router.replace({ query: queryOf() });
  } finally {
    syncing = false;
  }
  await load();
}

function reset(): void {
  filters.key = "";
  filters.mode = "";
  filters.tempo = "";
  filters.strings = [];
  void apply();
}

function toggleStrings(value: number, checked: boolean): void {
  const set = new Set(filters.strings);
  if (checked) set.add(value);
  else set.delete(value);
  filters.strings = [...set];
}

function setView(next: TrackView): void {
  view.value = next;
  saveTrackView("catalog", next);
}

function applyLike(id: string, count: number, liked: boolean): void {
  items.value = items.value.map((item) =>
    item.id === id ? { ...item, likes_count: count, liked } : item,
  );
}

watch(
  () => route.query,
  () => {
    if (syncing) return;
    parseFromQuery();
    void load();
  },
);

onMounted(() => {
  parseFromQuery();
  void loadFacets();
  void load();
});

onBeforeUnmount(() => player.dispose());
</script>

<template>
  <div class="page">
    <header class="page-head">
      <div class="page-head__text">
        <h1 class="page-head__title">{{ t("catalog.title") }}</h1>
        <p class="page-head__subtitle">{{ t("catalog.subtitle") }}</p>
      </div>
    </header>

    <section
      class="catalog-filters card"
      :aria-label="t('catalog.filtersTitle')"
    >
      <div class="catalog-filters__grid">
        <label class="field">
          <span class="field__label">{{ t("catalog.key") }}</span>
          <select v-model="filters.key" class="select">
            <option value="">{{ t("catalog.anyKey") }}</option>
            <option v-for="key in facets.keys" :key="key" :value="key">
              {{ key }}
            </option>
          </select>
        </label>

        <label class="field">
          <span class="field__label">{{ t("catalog.mode") }}</span>
          <select v-model="filters.mode" class="select">
            <option value="">{{ t("catalog.anyMode") }}</option>
            <option
              v-for="mode in modeOptions"
              :key="mode.value"
              :value="mode.value"
            >
              {{ mode.label }}
            </option>
          </select>
        </label>

        <label class="field">
          <span class="field__label">{{ t("catalog.tempo") }}</span>
          <select v-model="filters.tempo" class="select">
            <option value="">{{ t("catalog.anyTempo") }}</option>
            <option v-for="band in TEMPO_BANDS" :key="band.id" :value="band.id">
              {{ t(`catalog.bands.${band.id}`) }} · {{ band.min }}–{{ band.max }}
            </option>
          </select>
        </label>
      </div>

      <fieldset class="catalog-filters__strings">
        <legend class="field__label">{{ t("catalog.strings") }}</legend>
        <label
          v-for="value in facets.strings"
          :key="value"
          class="check-pill"
        >
          <input
            type="checkbox"
            :checked="filters.strings.includes(value)"
            @change="
              toggleStrings(
                value,
                ($event.target as HTMLInputElement).checked,
              )
            "
          />
          <span class="check-pill__box" aria-hidden="true">✓</span>
          <span>
            {{ t("catalog.stringsRange", { range: stringsLabel(value) }) }}
          </span>
        </label>
        <span v-if="facets.strings.length === 0" class="field__hint">
          {{ t("catalog.noOptions") }}
        </span>
      </fieldset>

      <p v-if="facetsError" class="banner banner--error" role="alert">
        <span class="banner__icon" aria-hidden="true">!</span>
        <span class="banner__body">
          <span class="banner__title">{{ t("catalog.filtersFailed") }}</span>
          <span class="banner__text">{{ facetsError }}</span>
        </span>
      </p>

      <div class="catalog-filters__actions">
        <button
          class="btn btn--primary"
          type="button"
          :disabled="loading"
          @click="apply"
        >
          {{ t("catalog.apply") }}
        </button>
        <button
          class="btn btn--ghost"
          type="button"
          :disabled="loading"
          @click="reset"
        >
          {{ t("catalog.reset") }}
        </button>
      </div>
    </section>

    <div class="section">
      <div class="catalog-toolbar">
        <p class="catalog-toolbar__text">
          <span>
            {{ t("catalog.found", { count: total }) }}
          </span>
          <span v-if="total > items.length">
            · {{ t("catalog.sample", { shown: items.length, total }) }}
          </span>
        </p>
        <div class="catalog-toolbar__actions">
          <ViewToggle :view="view" @update:view="setView" />
          <button
            class="btn btn--secondary btn--small"
            type="button"
            :disabled="loading"
            :aria-busy="loading"
            @click="load"
          >
            <span aria-hidden="true">⟳</span>
            {{ t("catalog.shuffle") }}
          </button>
        </div>
      </div>

      <div v-if="error" class="banner banner--error" role="alert">
        <span class="banner__icon" aria-hidden="true">!</span>
        <div class="banner__body">
          <span class="banner__title">{{ t("catalog.loadFailed") }}</span>
          <span class="banner__text">{{ error }}</span>
          <div class="banner__actions">
            <button class="btn btn--small" type="button" @click="load">
              {{ t("common.retry") }}
            </button>
          </div>
        </div>
      </div>

      <div
        v-if="loading && items.length === 0 && view === 'grid'"
        class="track-grid"
        aria-hidden="true"
      >
        <div v-for="n in 6" :key="n" class="skeleton-card">
          <div class="skeleton skeleton--title"></div>
          <div class="skeleton skeleton--line"></div>
          <div class="skeleton-card__chips">
            <div class="skeleton skeleton--chip"></div>
            <div class="skeleton skeleton--chip"></div>
            <div class="skeleton skeleton--chip"></div>
          </div>
          <div class="skeleton skeleton--stats"></div>
          <div class="skeleton skeleton--button"></div>
        </div>
      </div>

      <div
        v-else-if="loading && items.length === 0"
        class="track-table-skeleton"
        aria-hidden="true"
      >
        <div class="track-table-skeleton__head">
          <div v-for="n in 5" :key="n" class="skeleton"></div>
          <div></div>
        </div>
        <div
          v-for="n in 6"
          :key="n"
          class="track-table-skeleton__row"
        >
          <div v-for="c in 5" :key="c" class="skeleton skeleton--line"></div>
          <div class="skeleton skeleton--button"></div>
        </div>
      </div>

      <p
        v-if="loading && items.length === 0"
        class="sr-only"
        role="status"
      >
        {{ t("catalog.loading") }}
      </p>

      <ul
        v-else-if="items.length > 0 && view === 'grid'"
        class="track-grid"
      >
        <li v-for="track in items" :key="track.id">
          <TrackCard
            :track="track"
            show-owner
            :show-owner-actions="false"
            @like="applyLike"
          />
        </li>
      </ul>

      <TrackTable
        v-else-if="items.length > 0"
        :items="items"
        @like="applyLike"
      />

      <div v-else-if="!loading" class="empty">
        <span class="empty__icon" aria-hidden="true">⌕</span>
        <h2 class="empty__title">{{ t("catalog.emptyTitle") }}</h2>
        <p class="empty__text">{{ t("catalog.empty") }}</p>
        <div class="empty__actions">
          <button class="btn btn--primary" type="button" @click="reset">
            {{ t("catalog.reset") }}
          </button>
          <button class="btn btn--secondary" type="button" @click="load">
            {{ t("catalog.shuffle") }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

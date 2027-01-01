<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { errorMessage } from "@/api/errorMessage";
import TrackCard from "@/components/TrackCard.vue";
import TrackTable from "@/components/TrackTable.vue";
import ViewToggle from "@/components/ViewToggle.vue";
import { useTracksStore, type LibraryScope } from "@/stores/tracks";
import { useUiStore } from "@/stores/ui";
import {
  readTrackView,
  saveTrackView,
  type TrackView,
} from "@/utils/trackView";

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const tracks = useTracksStore();
const ui = useUiStore();
const error = ref<string | null>(null);

// Grid or table: the library keeps its own choice, so it may stay a table while
// the catalog browses tiles. Like the catalog, the choice stays out of the URL.
const view = ref<TrackView>(readTrackView("library"));

const TABS: { id: LibraryScope; label: string }[] = [
  { id: "mine", label: "library.tabs.mine" },
  { id: "liked", label: "library.tabs.liked" },
];

// The tab lives in the query, so a reload, a shared link and the back button
// all land on the same list.
const activeTab = computed<LibraryScope>(() =>
  route.query.tab === "liked" ? "liked" : "mine",
);

const pageState = computed(() => tracks.pages[activeTab.value]);
const page = computed(
  () => Math.floor(pageState.value.offset / tracks.limit) + 1,
);
const pages = computed(() =>
  Math.max(1, Math.ceil(pageState.value.total / tracks.limit)),
);
const hasPrev = computed(() => pageState.value.offset > 0);
const hasNext = computed(
  () => pageState.value.offset + tracks.limit < pageState.value.total,
);

async function load(offset: number): Promise<void> {
  error.value = null;
  try {
    await tracks.load(activeTab.value, offset);
  } catch (caught) {
    error.value = errorMessage(caught);
  }
}

onMounted(() => {
  // Entering the page starts both tabs fresh; the query still picks which one
  // to fetch first.
  tracks.clearPages();
  void load(0);
});

watch(activeTab, (scope) => {
  error.value = null;
  // Within one visit a tab keeps its page and like toggles; the first visit
  // fetches it.
  if (!tracks.pages[scope].loaded) void load(0);
});

function selectTab(scope: LibraryScope): void {
  if (scope === activeTab.value) return;
  const query = { ...route.query };
  if (scope === "liked") query.tab = "liked";
  else delete query.tab;
  void router.replace({ query });
}

function onTabKeydown(event: KeyboardEvent, scope: LibraryScope): void {
  const index = TABS.findIndex((tab) => tab.id === scope);
  let next = -1;
  if (event.key === "ArrowLeft") next = (index + TABS.length - 1) % TABS.length;
  else if (event.key === "ArrowRight") next = (index + 1) % TABS.length;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = TABS.length - 1;
  if (next === -1) return;
  event.preventDefault();
  const target = TABS[next].id;
  selectTab(target);
  void nextTick(() => {
    document.getElementById(`library-tab-${target}`)?.focus();
  });
}

async function previous(): Promise<void> {
  if (hasPrev.value) await load(Math.max(0, pageState.value.offset - tracks.limit));
}

async function next(): Promise<void> {
  if (hasNext.value) await load(pageState.value.offset + tracks.limit);
}

async function renameTrack(id: string, title: string): Promise<void> {
  try {
    await tracks.rename(id, title);
    ui.toast(t("toast.trackRenamed"));
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  }
}

function setView(next: TrackView): void {
  view.value = next;
  saveTrackView("library", next);
}

function applyLike(id: string, count: number, liked: boolean): void {
  tracks.applyLike(id, count, liked);
}

async function removeTrack(id: string): Promise<void> {
  try {
    await tracks.remove(id);
    ui.toast(t("toast.trackDeleted"));
    if (pageState.value.items.length === 0 && pageState.value.offset > 0) {
      await load(Math.max(0, pageState.value.offset - tracks.limit));
    }
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  }
}
</script>
<template>
  <div class="page">
    <header class="page-head">
      <div class="page-head__text">
        <h1 class="page-head__title">{{ t("library.title") }}</h1>
        <p class="page-head__subtitle">
          {{
            t(
              activeTab === "liked"
                ? "library.likedSubtitle"
                : "library.subtitle",
            )
          }}
        </p>
        <p v-if="pageState.total > 0" class="library-summary">
          {{ t("library.total", { count: pageState.total }) }}
        </p>
      </div>
      <div class="page-head__actions">
        <RouterLink class="btn btn--primary" :to="{ name: 'upload' }">
          <span aria-hidden="true">⇪</span>
          {{ t("library.import") }}
        </RouterLink>
      </div>
    </header>

    <div class="library-bar">
      <div
        class="tabs"
        role="tablist"
        :aria-label="t('library.tabsLabel')"
      >
        <button
          v-for="tab in TABS"
          :id="`library-tab-${tab.id}`"
          :key="tab.id"
          class="tabs__tab"
          :class="{ 'tabs__tab--active': activeTab === tab.id }"
          type="button"
          role="tab"
          :aria-selected="activeTab === tab.id"
          :tabindex="activeTab === tab.id ? 0 : -1"
          aria-controls="library-panel"
          @click="selectTab(tab.id)"
          @keydown="onTabKeydown($event, tab.id)"
        >
          {{ t(tab.label) }}
        </button>
      </div>
      <ViewToggle :view="view" @update:view="setView" />
    </div>

    <div
      id="library-panel"
      role="tabpanel"
      :aria-labelledby="`library-tab-${activeTab}`"
      :aria-busy="pageState.loading"
    >
      <div v-if="error" class="banner banner--error" role="alert">
        <span class="banner__icon" aria-hidden="true">!</span>
        <div class="banner__body">
          <span class="banner__title">{{ t("library.loadFailed") }}</span>
          <span class="banner__text">{{ error }}</span>
          <div class="banner__actions">
            <button
              class="btn btn--small"
              type="button"
              @click="load(pageState.offset)"
            >
              {{ t("common.retry") }}
            </button>
          </div>
        </div>
      </div>

      <p
        v-if="pageState.loading && pageState.items.length === 0"
        class="loading-row"
        role="status"
      >
        {{ t("library.loading") }}
      </p>

      <ul
        v-else-if="pageState.items.length > 0 && view === 'grid'"
        class="track-grid"
      >
        <li v-for="track in pageState.items" :key="track.id">
          <TrackCard
            :track="track"
            show-owner
            @rename="renameTrack"
            @remove="removeTrack"
            @like="applyLike"
          />
        </li>
      </ul>

      <TrackTable
        v-else-if="pageState.items.length > 0"
        :items="pageState.items"
        owner-actions
        link-title
        @rename="renameTrack"
        @remove="removeTrack"
        @like="applyLike"
      />

      <div v-else-if="!pageState.loading" class="empty">
        <template v-if="activeTab === 'mine'">
          <span class="empty__icon" aria-hidden="true">♪</span>
          <h2 class="empty__title">{{ t("library.emptyTitle") }}</h2>
          <p class="empty__text">{{ t("library.empty") }}</p>
          <div class="empty__actions">
            <RouterLink class="btn btn--primary" :to="{ name: 'generator' }">
              {{ t("library.toGenerator") }}
            </RouterLink>
            <RouterLink class="btn btn--secondary" :to="{ name: 'upload' }">
              {{ t("library.import") }}
            </RouterLink>
          </div>
        </template>
        <template v-else>
          <span class="empty__icon" aria-hidden="true">♡</span>
          <h2 class="empty__title">{{ t("library.likedEmptyTitle") }}</h2>
          <p class="empty__text">{{ t("library.likedEmpty") }}</p>
          <div class="empty__actions">
            <RouterLink class="btn btn--primary" :to="{ name: 'catalog' }">
              {{ t("library.toCatalog") }}
            </RouterLink>
          </div>
        </template>
      </div>

      <nav
        v-if="pages > 1"
        class="pagination"
        :aria-label="t('library.pagination')"
      >
        <button
          class="btn btn--secondary btn--small"
          type="button"
          :disabled="!hasPrev || pageState.loading"
          @click="previous"
        >
          {{ t("library.prev") }}
        </button>
        <span class="pagination__info">
          {{ t("library.page", { page, pages }) }}
        </span>
        <button
          class="btn btn--secondary btn--small"
          type="button"
          :disabled="!hasNext || pageState.loading"
          @click="next"
        >
          {{ t("library.next") }}
        </button>
      </nav>
    </div>
  </div>
</template>

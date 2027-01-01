<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";

import type { Track } from "@/api/types";
import DownloadMenu from "@/components/DownloadMenu.vue";
import MidiPlayer from "@/components/MidiPlayer.vue";
import TrackInfoPopover from "@/components/TrackInfoPopover.vue";
import { stringsLabel } from "@/constants/generator";
import { paramLabel } from "@/locales/params";
import { useAuthStore } from "@/stores/auth";

// One line per track, used by the catalog (second view of the card grid) and by
// the library (its only view). The card itself — owner, like count, generator
// link, download list — lives in the "i" panel (`TrackInfoPopover`).
const props = withDefaults(
  defineProps<{
    items: Track[];
    // Rename and delete are the owner's business and only in owner contexts:
    // the library shows them, the catalog does not. The card still gates them
    // by `isOwner`, so foreign tracks on the "liked" tab get nothing.
    ownerActions?: boolean;
    // The library has no card grid behind the table, so the title itself opens
    // the practice page there; the catalog keeps the guitar button instead.
    linkTitle?: boolean;
  }>(),
  { ownerActions: false, linkTitle: false },
);

const emit = defineEmits<{
  like: [id: string, count: number, liked: boolean];
  rename: [id: string, title: string];
  remove: [id: string];
}>();

const { t, te } = useI18n();
const route = useRoute();
const auth = useAuthStore();

type SortKey = "key" | "mode" | "bpm" | "strings";

// The title and the actions are not sortable: the first is truncated, the
// second has no single value. Sorting is client side: the catalog hands out a
// random sample of at most `CATALOG_PAGE_SIZE` tracks and the library sorts
// only the page it has fetched.
const COLUMNS: { id: SortKey; labelKey: string }[] = [
  { id: "key", labelKey: "track.key" },
  { id: "mode", labelKey: "track.mode" },
  { id: "bpm", labelKey: "track.bpm" },
  { id: "strings", labelKey: "track.strings" },
];

const sortKey = ref<SortKey | null>(null);
const sortDir = ref<1 | -1>(1);

function toggleSort(key: SortKey): void {
  if (sortKey.value === key) {
    sortDir.value = sortDir.value === 1 ? -1 : 1;
    return;
  }
  sortKey.value = key;
  sortDir.value = 1;
}

function ariaSort(key: SortKey): "ascending" | "descending" | "none" {
  if (sortKey.value !== key) return "none";
  return sortDir.value === 1 ? "ascending" : "descending";
}

function modeLabel(track: Track): string {
  return track.kind === "generated"
    ? paramLabel(t, te, "mode", track.mode)
    : "";
}

function stringsCell(track: Track): string {
  return track.kind === "generated" ? stringsLabel(track.strings) : "";
}

/** Sort value of one row; `null` means the track has no such parameter. */
function sortValue(track: Track, key: SortKey): string | number | null {
  // Tempo belongs to every track, imported or generated.
  if (key === "bpm") return track.bpm;
  if (track.kind !== "generated") return null;
  if (key === "key") return track.key;
  if (key === "mode") return modeLabel(track);
  return track.strings;
}

const rows = computed(() => {
  const key = sortKey.value;
  if (key === null) return props.items;
  return [...props.items].sort((left, right) => {
    const a = sortValue(left, key);
    const b = sortValue(right, key);
    // Imported tracks carry no generator parameters: they sink to the bottom
    // of those columns and keep their relative order in both directions.
    if (a === null || b === null) {
      return Number(a === null) - Number(b === null);
    }
    const delta =
      typeof a === "number" && typeof b === "number"
        ? a - b
        : String(a).localeCompare(String(b));
    return delta * sortDir.value;
  });
});

// A guest pressing the practice button is sent to sign in and comes straight
// back to the catalog filters, exactly like the card footer does.
const guestSignIn = computed(() => ({
  name: "login",
  query: { redirect: route.fullPath },
}));
</script>

<template>
  <div class="track-table-wrap">
    <table class="track-table">
      <caption class="sr-only">
        {{ t("table.caption") }}
      </caption>
      <thead>
        <tr>
          <th scope="col" class="track-table__th">
            {{ t("table.title") }}
          </th>
          <th
            v-for="column in COLUMNS"
            :key="column.id"
            scope="col"
            class="track-table__th"
            :class="`track-table__col--${column.id}`"
            :aria-sort="ariaSort(column.id)"
          >
            <button
              class="track-table__sort"
              type="button"
              :aria-label="t('table.sortBy', { column: t(column.labelKey) })"
              @click="toggleSort(column.id)"
            >
              {{ t(column.labelKey) }}
              <span
                v-if="sortKey === column.id"
                aria-hidden="true"
              >
                {{ sortDir === 1 ? "▲" : "▼" }}
              </span>
            </button>
          </th>
          <th scope="col" class="track-table__th track-table__th--actions">
            <span class="sr-only">{{ t("table.actions") }}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="track in rows" :key="track.id" class="track-table__row">
          <td class="track-table__cell track-table__cell--title">
            <div class="track-table__title-row">
              <RouterLink
                v-if="linkTitle"
                class="track-table__title track-table__title--link"
                :to="{ name: 'practice', params: { id: track.id } }"
                :title="track.title"
              >
                {{ track.title }}
              </RouterLink>
              <span v-else class="track-table__title" :title="track.title">
                {{ track.title }}
              </span>
              <TrackInfoPopover
                :track="track"
                show-owner
                :show-owner-actions="ownerActions"
                @rename="(id, title) => emit('rename', id, title)"
                @remove="(id) => emit('remove', id)"
                @like="(id, count, liked) => emit('like', id, count, liked)"
              />
            </div>
          </td>
          <td
            class="track-table__cell track-table__col--key"
            :title="track.kind === 'generated' ? track.key : undefined"
          >
            <template v-if="track.kind === 'generated'">
              {{ track.key }}
            </template>
            <span v-else class="track-table__dash">—</span>
          </td>
          <td
            class="track-table__cell track-table__col--mode"
            :title="modeLabel(track) || undefined"
          >
            <template v-if="track.kind === 'generated'">
              {{ modeLabel(track) }}
            </template>
            <span v-else class="track-table__dash">—</span>
          </td>
          <td class="track-table__cell track-table__col--bpm">
            {{ track.bpm }}
          </td>
          <td
            class="track-table__cell track-table__col--strings"
            :title="stringsCell(track) || undefined"
          >
            <template v-if="track.kind === 'generated'">
              {{ stringsCell(track) }}
            </template>
            <span v-else class="track-table__dash">—</span>
          </td>
          <td class="track-table__cell track-table__cell--actions">
            <div class="track-table__actions">
              <MidiPlayer
                :track="track"
                variant="secondary"
                size="small"
                icon="headphones"
                icon-only
              />
              <RouterLink
                v-if="auth.isAuth"
                class="btn btn--secondary btn--small btn--icon"
                :to="{ name: 'practice', params: { id: track.id } }"
                :aria-label="t('track.practice')"
                :title="t('track.practice')"
              >
                <span aria-hidden="true">🎸</span>
              </RouterLink>
              <RouterLink
                v-else
                class="btn btn--secondary btn--small btn--icon"
                :to="guestSignIn"
                :aria-label="t('track.practice')"
                :title="t('track.practiceGuest')"
              >
                <span aria-hidden="true">🎸</span>
              </RouterLink>
              <DownloadMenu :track-id="track.id" icon-only />
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

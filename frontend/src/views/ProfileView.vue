<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { errorCode, errorMessage } from "@/api/errorMessage";
import type { FeedEvent, Profile, Track } from "@/api/types";
import TrackCard from "@/components/TrackCard.vue";
import {
  PROFILE_FEED_PAGE_SIZE,
  PROFILE_TRACKS_PAGE_SIZE,
} from "@/constants/profile";
import { useAuthStore } from "@/stores/auth";
import { useUiStore } from "@/stores/ui";

const { t, locale } = useI18n();
const route = useRoute();
const auth = useAuthStore();
const ui = useUiStore();

const username = computed(() => String(route.params.username ?? ""));
const profile = ref<Profile | null>(null);
const tracks = ref<Track[]>([]);
const tracksTotal = ref(0);
const feed = ref<FeedEvent[]>([]);
const feedTotal = ref(0);
const loading = ref(true);
const loadingTracks = ref(false);
const loadingFeed = ref(false);
const error = ref<string | null>(null);
const notFound = ref(false);

// Navigations can land on another profile before the previous fetch resolves;
// the token keeps the slower response from overwriting the current page.
let requests = 0;

const isOwn = computed(() => auth.user?.id === profile.value?.id);
const joined = computed(() =>
  profile.value ? formatDate(profile.value.created_at) : "",
);

function formatDate(value: string, withTime = false): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(
    locale.value,
    withTime
      ? { dateStyle: "medium", timeStyle: "short" }
      : { year: "numeric", month: "long", day: "numeric" },
  ).format(date);
}

/** Feed wording: the track kind decides between "generated" and "imported". */
function actionLabel(event: FeedEvent): string {
  if (event.action === "liked") return t("feed.liked");
  return t(
    event.track.kind === "imported"
      ? "feed.createdImported"
      : "feed.createdGenerated",
  );
}

function kindLabel(track: Track): string {
  return t(track.kind === "imported" ? "track.imported" : "profile.generated");
}

/** Share of a budget used, clamped to the bar: `0…100`. */
function percent(used: number, limit: number): number {
  if (limit <= 0) return 0;
  return Math.min(100, Math.round((used / limit) * 100));
}

/** Bytes as megabytes in the current language: `1,2` for RU, `1.2` for EN. */
function megabytes(bytes: number): string {
  const value = bytes / (1024 * 1024);
  const digits = value < 10 ? 1 : 0;
  return new Intl.NumberFormat(locale.value, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

/** Bytes as kilobytes under 1 MiB, otherwise megabytes, with the unit. */
function diskSize(bytes: number): string {
  if (bytes < 1024 * 1024) {
    const value = bytes > 0 ? Math.max(1, Math.round(bytes / 1024)) : 0;
    const formatted = new Intl.NumberFormat(locale.value).format(value);
    return `${formatted} ${t("profile.sizeKb")}`;
  }
  return `${megabytes(bytes)} ${t("profile.sizeMb")}`;
}

const diskUsed = computed(() =>
  profile.value?.usage ? diskSize(profile.value.usage.disk_bytes) : "",
);
const diskLimit = computed(() =>
  profile.value?.usage ? diskSize(profile.value.usage.disk_limit_bytes) : "",
);

// A track has no separate detail page; signed-in users can open it in the
// trainer (both kinds are supported), guests only listen through the cards.
const canOpenTrack = computed(() => auth.isAuth);

async function loadAll(): Promise<void> {
  const token = ++requests;
  loading.value = true;
  error.value = null;
  notFound.value = false;
  profile.value = null;
  tracks.value = [];
  tracksTotal.value = 0;
  feed.value = [];
  feedTotal.value = 0;
  try {
    const [head, tracksPage, feedPage] = await Promise.all([
      api.profile(username.value),
      api.userTracks(username.value, PROFILE_TRACKS_PAGE_SIZE, 0),
      api.userFeed(username.value, PROFILE_FEED_PAGE_SIZE, 0),
    ]);
    if (token !== requests) return;
    profile.value = head;
    tracks.value = tracksPage.items;
    tracksTotal.value = tracksPage.total;
    feed.value = feedPage.items;
    feedTotal.value = feedPage.total;
  } catch (caught) {
    if (token !== requests) return;
    notFound.value = errorCode(caught) === "user_not_found";
    error.value = errorMessage(caught);
  } finally {
    if (token === requests) loading.value = false;
  }
}

async function loadMoreTracks(): Promise<void> {
  if (loadingTracks.value) return;
  loadingTracks.value = true;
  try {
    const page = await api.userTracks(
      username.value,
      PROFILE_TRACKS_PAGE_SIZE,
      tracks.value.length,
    );
    tracks.value = [...tracks.value, ...page.items];
    tracksTotal.value = page.total;
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  } finally {
    loadingTracks.value = false;
  }
}

async function loadMoreFeed(): Promise<void> {
  if (loadingFeed.value) return;
  loadingFeed.value = true;
  try {
    const page = await api.userFeed(
      username.value,
      PROFILE_FEED_PAGE_SIZE,
      feed.value.length,
    );
    feed.value = [...feed.value, ...page.items];
    feedTotal.value = page.total;
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  } finally {
    loadingFeed.value = false;
  }
}

function applyLike(id: string, count: number, liked: boolean): void {
  tracks.value = tracks.value.map((track) =>
    track.id === id ? { ...track, likes_count: count, liked } : track,
  );
}

watch(username, () => void loadAll(), { immediate: true });
</script>

<template>
  <div class="page">
    <RouterLink class="backlink" :to="{ name: 'catalog' }">
      <span aria-hidden="true">←</span>
      {{ t("profile.backToCatalog") }}
    </RouterLink>

    <div v-if="loading" class="page">
      <div class="skeleton-card">
        <div class="skeleton skeleton--title"></div>
        <div class="skeleton skeleton--line"></div>
        <div class="skeleton skeleton--line"></div>
      </div>
      <p class="loading-row" role="status">{{ t("profile.loading") }}</p>
    </div>

    <div v-else-if="notFound" class="empty">
      <span class="empty__icon" aria-hidden="true">?</span>
      <h1 class="empty__title">{{ t("profile.notFoundTitle") }}</h1>
      <p class="empty__text">{{ t("profile.notFound") }}</p>
      <div class="empty__actions">
        <RouterLink class="btn btn--primary" :to="{ name: 'catalog' }">
          {{ t("profile.backToCatalog") }}
        </RouterLink>
        <RouterLink class="btn btn--ghost" :to="{ name: 'home' }">
          {{ t("notFound.back") }}
        </RouterLink>
      </div>
    </div>

    <div v-else-if="error" class="banner banner--error" role="alert">
      <span class="banner__icon" aria-hidden="true">!</span>
      <div class="banner__body">
        <span class="banner__title">{{ t("profile.loadFailed") }}</span>
        <span class="banner__text">{{ error }}</span>
        <div class="banner__actions">
          <button class="btn btn--small" type="button" @click="loadAll">
            {{ t("common.retry") }}
          </button>
        </div>
      </div>
    </div>

    <template v-else-if="profile">
      <section class="profile-head card">
        <span class="avatar avatar--lg" aria-hidden="true">
          {{ profile.username.slice(0, 1).toUpperCase() }}
        </span>
        <div class="profile-head__text">
          <h1 class="profile-head__name">@{{ profile.username }}</h1>
          <p class="page-head__subtitle">
            {{ t("profile.joined", { date: joined }) }}
          </p>
          <p class="chips">
            <span class="chip">
              {{ t("profile.tracksCount", { count: profile.tracks_count }) }}
            </span>
          </p>
        </div>
        <div v-if="isOwn" class="profile-head__actions">
          <RouterLink class="btn btn--secondary" :to="{ name: 'library' }">
            {{ t("profile.library") }}
          </RouterLink>
        </div>
      </section>

      <section
        v-if="profile.usage"
        class="usage card"
        :aria-label="t('profile.limitsTitle')"
      >
        <div class="section__head">
          <div class="page-head__text">
            <h2 class="section__title">{{ t("profile.limitsTitle") }}</h2>
            <p class="section__hint">
              {{
                profile.usage.exempt
                  ? t("profile.limitsExempt")
                  : t("profile.limitsHint")
              }}
            </p>
          </div>
        </div>
        <dl class="usage__list">
          <div class="usage__item">
            <dt class="usage__label">{{ t("profile.generationsHour") }}</dt>
            <dd class="usage__value">
              {{
                t("profile.usageCount", {
                  used: profile.usage.generations_hour,
                  limit: profile.usage.generations_hour_limit,
                })
              }}
            </dd>
            <div class="usage__bar" aria-hidden="true">
              <span
                class="usage__fill"
                :class="{
                  'usage__fill--full':
                    profile.usage.generations_hour >=
                    profile.usage.generations_hour_limit,
                }"
                :style="{
                  width: `${percent(
                    profile.usage.generations_hour,
                    profile.usage.generations_hour_limit,
                  )}%`,
                }"
              ></span>
            </div>
          </div>
          <div class="usage__item">
            <dt class="usage__label">{{ t("profile.generationsDay") }}</dt>
            <dd class="usage__value">
              {{
                t("profile.usageCount", {
                  used: profile.usage.generations_day,
                  limit: profile.usage.generations_day_limit,
                })
              }}
            </dd>
            <div class="usage__bar" aria-hidden="true">
              <span
                class="usage__fill"
                :class="{
                  'usage__fill--full':
                    profile.usage.generations_day >=
                    profile.usage.generations_day_limit,
                }"
                :style="{
                  width: `${percent(
                    profile.usage.generations_day,
                    profile.usage.generations_day_limit,
                  )}%`,
                }"
              ></span>
            </div>
          </div>
          <div class="usage__item">
            <dt class="usage__label">{{ t("profile.diskUsage") }}</dt>
            <dd class="usage__value">
              {{ t("profile.diskUsageValue", { used: diskUsed, limit: diskLimit }) }}
            </dd>
            <div class="usage__bar" aria-hidden="true">
              <span
                class="usage__fill"
                :class="{
                  'usage__fill--full':
                    profile.usage.disk_bytes >= profile.usage.disk_limit_bytes,
                }"
                :style="{
                  width: `${percent(
                    profile.usage.disk_bytes,
                    profile.usage.disk_limit_bytes,
                  )}%`,
                }"
              ></span>
            </div>
          </div>
        </dl>
      </section>

      <section class="section" :aria-label="t('profile.feedTitle')">
        <div class="section__head">
          <div class="page-head__text">
            <h2 class="section__title">{{ t("profile.feedTitle") }}</h2>
            <p class="section__hint">{{ t("profile.feedHint") }}</p>
          </div>
        </div>

        <ol v-if="feed.length > 0" class="feed">
          <li v-for="event in feed" :key="event.id" class="feed__item">
            <span
              class="feed__icon"
              :class="`feed__icon--${event.action}`"
              aria-hidden="true"
            >
              {{ event.action === "liked" ? "♥" : "♪" }}
            </span>
            <div class="feed__body">
              <p class="feed__text">
                <span class="feed__user">@{{ profile.username }}</span>
                {{ actionLabel(event) }}
                <RouterLink
                  v-if="canOpenTrack"
                  class="feed__track"
                  :to="{ name: 'practice', params: { id: event.track.id } }"
                >
                  «{{ event.track.title }}»
                </RouterLink>
                <span v-else class="feed__track">
                  «{{ event.track.title }}»
                </span>
                <template v-if="event.action === 'liked'">
                  {{ t("feed.by") }}
                  <RouterLink
                    class="feed__user"
                    :to="{
                      name: 'profile',
                      params: { username: event.track.owner.username },
                    }"
                  >
                    @{{ event.track.owner.username }}
                  </RouterLink>
                </template>
              </p>
              <p class="feed__meta">
                <span>{{ kindLabel(event.track) }}</span>
                <span>{{ Math.round(event.track.bpm) }} {{ t("track.bpm") }}</span>
                <time :datetime="event.created_at">
                  {{ formatDate(event.created_at, true) }}
                </time>
              </p>
            </div>
          </li>
        </ol>

        <div v-else class="empty empty--quiet">
          <p class="empty__text">{{ t("profile.feedEmpty") }}</p>
        </div>

        <button
          v-if="feed.length < feedTotal"
          class="btn btn--secondary"
          type="button"
          :disabled="loadingFeed"
          :aria-busy="loadingFeed"
          @click="loadMoreFeed"
        >
          {{ t("profile.showMore") }}
        </button>
      </section>

      <section class="section" :aria-label="t('profile.tracksTitle')">
        <div class="section__head">
          <div class="page-head__text">
            <h2 class="section__title">{{ t("profile.tracksTitle") }}</h2>
            <p class="section__hint">
              {{ t("profile.tracksCount", { count: tracksTotal }) }}
            </p>
          </div>
        </div>

        <ul v-if="tracks.length > 0" class="track-grid">
          <li v-for="track in tracks" :key="track.id">
            <TrackCard
              :track="track"
              show-owner
              :show-owner-actions="false"
              @like="applyLike"
            />
          </li>
        </ul>
        <div v-else class="empty empty--quiet">
          <p class="empty__text">{{ t("profile.tracksEmpty") }}</p>
        </div>

        <button
          v-if="tracks.length < tracksTotal"
          class="btn btn--secondary"
          type="button"
          :disabled="loadingTracks"
          :aria-busy="loadingTracks"
          @click="loadMoreTracks"
        >
          {{ t("profile.showMore") }}
        </button>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { useI18n } from "vue-i18n";

import { formatDuration } from "@/constants/generator";
import {
  PLAYER_COMPACT_QUERY,
  PLAYER_RATE_MAX,
  PLAYER_RATE_MIN,
  PLAYER_RATE_STEP,
  PLAYER_VOLUME_STEP,
} from "@/constants/player";
import { usePlayerStore } from "@/stores/player";
import { useMediaQuery } from "@/utils/mediaQuery";

// The full transport. Floating by default: pinned to the top-right corner, so
// the catalog can scroll while the currently playing track stays reachable.
// In the compact (landscape phone) layout it becomes a sheet under the header,
// opened from the progress bar in the top bar.
const { t } = useI18n();
const player = usePlayerStore();
const dock = ref<HTMLElement | null>(null);
const track = computed(() => player.activeTrack);
const compact = useMediaQuery(PLAYER_COMPACT_QUERY);
// The sheet is closed by default; the bar in the header carries play/pause.
const shown = computed(
  () => track.value !== null && (!compact.value || player.expanded),
);

// Toasts share the top-right corner, so the dock publishes its height and
// `ToastHost` slides below it instead of covering the transport.
let observer: ResizeObserver | null = null;

function publishHeight(): void {
  const height = dock.value?.offsetHeight ?? 0;
  document.documentElement.style.setProperty(
    "--player-dock-space",
    height > 0 ? `${height + 16}px` : "0px",
  );
}

watch([track, compact], async ([value, isCompact]) => {
  observer?.disconnect();
  observer = null;
  // The sheet is anchored to the header, not floating over the content, so it
  // never pushes the toasts down.
  if (!value || isCompact) {
    // The leave transition keeps the element in the DOM for a moment, so a
    // measured height would leave a stale gap under the top bar.
    document.documentElement.style.setProperty("--player-dock-space", "0px");
    return;
  }
  await nextTick();
  if (!dock.value) return;
  observer = new ResizeObserver(publishHeight);
  observer.observe(dock.value);
  publishHeight();
});

// A failed load only reports via the sheet, which the compact layout keeps
// closed: open it instead of leaving the visitor with a silent player.
watch(
  () => player.error,
  (code) => {
    if (code && compact.value) player.setExpanded(true);
  },
);

// Leaving the compact layout is not a state of the sheet: the floating dock is
// always open, so the flag would only reopen the sheet on the next rotation.
watch(compact, (isCompact) => {
  if (!isCompact) player.setExpanded(false);
});

const sheetOpen = computed(() => compact.value && player.expanded);

// The sheet floats over the content without dimming it (and without a
// backdrop), so "tap outside" and "scroll the page" both mean the visitor moved
// on: the sheet gets out of the way. `pointerdown` is not prevented, so the
// tapped control still does its job. The player's own UI (the bar in the header,
// the sheet) and the toasts are left alone.
function onPointerDown(event: PointerEvent): void {
  const target = event.target;
  if (!(target instanceof Element)) return;
  if (target.closest("#player-dock, .player-mini, .toast-host")) return;
  player.setExpanded(false);
}

// Page scroll only: a scroll of the sheet's own body does not reach the window.
function onScroll(): void {
  player.setExpanded(false);
}

watch(sheetOpen, (open) => {
  if (open) {
    document.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("scroll", onScroll, { passive: true });
    return;
  }
  document.removeEventListener("pointerdown", onPointerDown, true);
  window.removeEventListener("scroll", onScroll);
});

// The seek slider works in tenths of a second: integer bounds keep the thumb
// from drifting because of float rounding at the end of the track.
const seekMax = computed(() =>
  Math.max(1, Math.round((player.duration || track.value?.secs || 0) * 10)),
);
const seekValue = computed(() =>
  Math.min(seekMax.value, Math.round(player.time * 10)),
);
const ratePercent = computed(() => Math.round(player.rate * 100));
const volumePercent = computed(() => Math.round(player.volume * 100));
const effectiveBpm = computed(() =>
  track.value ? Math.round(track.value.bpm * player.rate) : 0,
);

const playLabel = computed(() => {
  if (player.status === "loading") return t("player.loading");
  if (player.status === "playing") return t("player.pause");
  if (player.status === "paused") return t("player.resume");
  return t("player.play");
});

// Escape closes the transport from anywhere on the page, like the info card.
// The compact sheet is the nearer layer, so it collapses first.
function onKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape") return;
  if (compact.value && player.expanded) {
    player.setExpanded(false);
    return;
  }
  if (track.value) player.stop();
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  document.removeEventListener("pointerdown", onPointerDown, true);
  window.removeEventListener("scroll", onScroll);
  observer?.disconnect();
  document.documentElement.style.removeProperty("--player-dock-space");
});

function toggle(): void {
  if (track.value) void player.toggle(track.value);
}

function close(): void {
  player.stop();
}

function onRate(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value);
  player.setRate(value / 100);
}

function onSeek(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value);
  player.seek(value / 10);
}

function onVolume(event: Event): void {
  const value = Number((event.target as HTMLInputElement).value);
  player.setVolume(value / 100);
}

function toggleLoop(): void {
  player.setLoop(!player.loop);
}

function toggleMute(): void {
  player.setMuted(!player.muted);
}
</script>

<template>
  <Transition name="player-dock">
    <section
      v-if="shown"
      id="player-dock"
      ref="dock"
      class="player-dock"
      :class="{ 'player-dock--sheet': compact }"
      role="group"
      :aria-label="t('player.label')"
    >
      <div class="player-dock__head">
        <button
          v-if="!compact"
          class="btn btn--ghost btn--icon btn--small"
          type="button"
          :aria-label="playLabel"
          :title="playLabel"
          :aria-pressed="player.status === 'playing'"
          @click="toggle"
        >
          <span aria-hidden="true">
            {{ player.status === "playing" ? "❚❚" : "▶" }}
          </span>
        </button>

        <span class="player-dock__title" :title="track?.title">
          {{ track?.title }}
        </span>

        <button
          class="btn btn--ghost btn--small player__repeat player-dock__repeat"
          :class="{ 'is-active': player.loop }"
          type="button"
          :aria-pressed="player.loop"
          :aria-label="t('player.repeat')"
          :title="t('player.repeat')"
          @click="toggleLoop"
        >
          <span aria-hidden="true">🔁</span>
        </button>

        <button
          class="btn btn--ghost btn--icon btn--small"
          type="button"
          :aria-label="t('player.close')"
          :title="t('player.close')"
          @click="close"
        >
          <span aria-hidden="true">✕</span>
        </button>
      </div>

      <div class="player-dock__row player-dock__row--seek">
        <input
          class="player__seek"
          type="range"
          min="0"
          :max="seekMax"
          step="1"
          :value="seekValue"
          :style="{ '--fill': `${player.progress}%` }"
          :aria-label="t('player.seek')"
          :aria-valuetext="formatDuration(player.time)"
          :title="t('player.seek')"
          @input="onSeek"
        />
        <span class="player__time">
          {{ formatDuration(player.time) }} /
          {{ formatDuration(player.duration || track?.secs || 0) }}
        </span>
      </div>

      <div class="player-dock__volume">
        <button
          class="btn btn--ghost btn--icon btn--small player-dock__mute"
          :class="{ 'is-active': player.muted }"
          type="button"
          :aria-pressed="player.muted"
          :aria-label="player.muted ? t('player.unmute') : t('player.mute')"
          :title="player.muted ? t('player.unmute') : t('player.mute')"
          @click="toggleMute"
        >
          <span aria-hidden="true">{{ player.muted ? "🔇" : "🔊" }}</span>
        </button>
        <input
          class="player__range"
          type="range"
          min="0"
          max="100"
          :step="PLAYER_VOLUME_STEP * 100"
          :value="volumePercent"
          :aria-label="t('player.volume')"
          :aria-valuetext="`${volumePercent}%`"
          :title="t('player.volume')"
          @input="onVolume"
        />
        <span class="player-dock__pct">{{ volumePercent }}%</span>
      </div>

      <label class="player__tempo">
        <span>{{ t("player.tempo") }}</span>
        <input
          class="player__range"
          type="range"
          :min="PLAYER_RATE_MIN * 100"
          :max="PLAYER_RATE_MAX * 100"
          :step="PLAYER_RATE_STEP * 100"
          :value="ratePercent"
          :aria-label="t('player.tempo')"
          @input="onRate"
        />
        <span class="player__bpm">{{ effectiveBpm }} {{ t("track.bpm") }}</span>
      </label>

      <p v-if="player.error" class="player__error" role="alert">
        {{ t(`player.errors.${player.error}`) }}
      </p>
    </section>
  </Transition>
</template>

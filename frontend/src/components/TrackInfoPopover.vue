<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Track } from "@/api/types";
import TrackCard from "@/components/TrackCard.vue";
import { claimInfoCard, releaseInfoCard } from "@/utils/infoCard";

// Explicit defaults: bare Boolean props would cast absent values to `false`.
withDefaults(
  defineProps<{
    track: Track;
    showOwner?: boolean;
    showActions?: boolean;
    // The catalog hides rename/delete on its cards; the panel must agree.
    showOwnerActions?: boolean;
  }>(),
  { showActions: true, showOwnerActions: true },
);

const emit = defineEmits<{
  rename: [id: string, title: string];
  remove: [id: string];
  like: [id: string, count: number, liked: boolean];
}>();

const { t } = useI18n();
const panelId = useId();

const trigger = ref<HTMLButtonElement | null>(null);
const panel = ref<HTMLElement | null>(null);
const hovered = ref(false);
const pinned = ref(false);
// Focus inside the card (rename field, buttons) keeps it open even when the
// pointer travels away.
const panelFocused = ref(false);
const panelStyle = ref<Record<string, string>>({});

const open = computed(
  () => hovered.value || pinned.value || panelFocused.value,
);

const GAP = 8;
const MARGIN = 12;
// Long enough to cross the gap between the button and the panel (and to keep
// the card open while the pointer travels over the row).
const CLOSE_DELAY = 180;

let closeTimer: number | null = null;
// Restoring focus to the button after Escape must not open the card again.
let suppressFocusShow = false;

function clearCloseTimer(): void {
  if (closeTimer === null) return;
  window.clearTimeout(closeTimer);
  closeTimer = null;
}

function show(): void {
  if (suppressFocusShow) return;
  clearCloseTimer();
  claimInfoCard(close);
  hovered.value = true;
}

function hideSoon(): void {
  clearCloseTimer();
  closeTimer = window.setTimeout(() => {
    closeTimer = null;
    hovered.value = false;
  }, CLOSE_DELAY);
}

function close(): void {
  clearCloseTimer();
  hovered.value = false;
  pinned.value = false;
  pinnedByConfirm = false;
  panelFocused.value = false;
}

// A tap has no hover, so the button also pins the card; a second tap closes it.
function toggle(): void {
  if (pinned.value) {
    close();
    return;
  }
  clearCloseTimer();
  claimInfoCard(close);
  hovered.value = true;
  pinned.value = true;
}

// Touch has no hover, and some browsers do not synthesise a `click` for a
// button whose panel just appeared under the finger: pin straight from the
// pointerdown instead and ignore the click that may still follow.
let tapPinnedAt = 0;

function onTriggerPointerDown(event: PointerEvent): void {
  if (event.pointerType === "mouse") return;
  tapPinnedAt = Date.now();
  toggle();
}

function onTriggerClick(): void {
  if (Date.now() - tapPinnedAt < 600) return;
  toggle();
}

// The panel floats above the page: fixed coordinates keep it out of the table's
// clipping, and clamping keeps it inside the viewport on small screens.
function place(): void {
  const anchor = trigger.value;
  const card = panel.value;
  if (!anchor || !card) return;

  const rect = anchor.getBoundingClientRect();
  const width = card.offsetWidth;
  const height = card.offsetHeight;

  let left = rect.right + GAP;
  if (left + width > window.innerWidth - MARGIN) {
    left = Math.max(MARGIN, rect.left - width - GAP);
  }
  const maxTop = Math.max(MARGIN, window.innerHeight - MARGIN - height);
  const top = Math.min(Math.max(MARGIN, rect.top - MARGIN), maxTop);

  panelStyle.value = {
    left: `${Math.round(left)}px`,
    top: `${Math.round(top)}px`,
  };
}

// The card grows in place: renaming swaps the head for a form, and the delete
// confirmation adds a banner below the footer. The panel was placed by its old
// height, so it slid past the bottom of the viewport (and the banner with it).
// Re-place on every size change and pull the banner into the panel's own
// scroll box when the card is taller than the clamped panel.
let resizeObserver: ResizeObserver | null = null;
// Set when the panel is pinned only because a confirmation is showing.
let pinnedByConfirm = false;

function followSize(): void {
  const card = panel.value;
  if (!card) return;
  place();

  const banner = card.querySelector<HTMLElement>(".banner");
  // Re-placing slides the panel out from under the pointer, and some browsers
  // do not focus a clicked button: pin it so the confirmation stays open.
  if (banner) {
    pinnedByConfirm = true;
    pinned.value = true;
  } else if (pinnedByConfirm) {
    pinnedByConfirm = false;
    pinned.value = false;
  }
  if (!banner) return;

  const overflow =
    banner.getBoundingClientRect().bottom - card.getBoundingClientRect().bottom;
  if (overflow > 0) {
    card.scrollTop += overflow;
  }
}

function observeSize(): void {
  const card = panel.value;
  if (!card || resizeObserver) return;
  // `place()` only moves the panel, so the observer cannot loop on itself.
  resizeObserver = new ResizeObserver(followSize);
  resizeObserver.observe(card);
}

function releaseSize(): void {
  resizeObserver?.disconnect();
  resizeObserver = null;
}

function onWindowScroll(event: Event): void {
  // Scrolling the card itself is not a reason to drop it.
  const target = event.target as Node | null;
  if (target && panel.value?.contains(target)) return;
  close();
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape" || !open.value) return;
  const hadFocus = panel.value?.contains(document.activeElement) ?? false;
  close();
  if (!hadFocus) return;
  suppressFocusShow = true;
  trigger.value?.focus();
  suppressFocusShow = false;
}

function onPointerDown(event: PointerEvent): void {
  const target = event.target as Node | null;
  if (!target) return;
  if (trigger.value?.contains(target)) return;
  if (panel.value?.contains(target)) return;
  close();
}

function attach(): void {
  // Capture phase: the page may scroll in a nested container.
  window.addEventListener("scroll", onWindowScroll, true);
  window.addEventListener("resize", onWindowScroll);
  window.addEventListener("keydown", onKeydown);
  window.addEventListener("pointerdown", onPointerDown);
}

function detach(): void {
  window.removeEventListener("scroll", onWindowScroll, true);
  window.removeEventListener("resize", onWindowScroll);
  window.removeEventListener("keydown", onKeydown);
  window.removeEventListener("pointerdown", onPointerDown);
}

watch(open, async (isOpen) => {
  if (!isOpen) {
    releaseInfoCard(close);
    detach();
    releaseSize();
    return;
  }
  attach();
  await nextTick();
  place();
  observeSize();
});

function onPanelFocusIn(): void {
  show();
  panelFocused.value = true;
}

function onPanelFocusOut(event: FocusEvent): void {
  const next = event.relatedTarget as Node | null;
  if (next && panel.value?.contains(next)) return;
  panelFocused.value = false;
  hideSoon();
}

onBeforeUnmount(() => {
  clearCloseTimer();
  releaseInfoCard(close);
  detach();
  releaseSize();
});
</script>

<template>
  <span class="info">
    <button
      ref="trigger"
      class="info__btn"
      type="button"
      :aria-label="t('track.info')"
      :title="t('track.info')"
      :aria-expanded="open"
      :aria-controls="open ? panelId : undefined"
      @mouseenter="show"
      @mouseleave="hideSoon"
      @focus="show"
      @blur="hideSoon"
      @pointerdown="onTriggerPointerDown"
      @click="onTriggerClick"
    >
      <span aria-hidden="true">i</span>
    </button>

    <!-- Rendered in place so Tab reaches the card right after the button; the
         fixed coordinates keep it out of the table's box and clipping. -->
    <span
      v-if="open"
      :id="panelId"
      ref="panel"
      class="info-panel"
      role="dialog"
      :aria-label="t('track.info')"
      :style="panelStyle"
      @mouseenter="show"
      @mouseleave="hideSoon"
      @focusin="onPanelFocusIn"
      @focusout="onPanelFocusOut"
    >
      <TrackCard
        :track="track"
        :show-owner="showOwner"
        :show-actions="showActions"
        :show-owner-actions="showOwnerActions"
        @rename="(id, title) => emit('rename', id, title)"
        @remove="(id) => emit('remove', id)"
        @like="(id, count, liked) => emit('like', id, count, liked)"
      />
    </span>
  </span>
</template>

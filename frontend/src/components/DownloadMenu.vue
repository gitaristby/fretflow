<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import { api } from "@/api/client";

const props = defineProps<{
  trackId: string;
  small?: boolean;
  // Table rows keep the trigger to its arrow: the menu itself is unchanged.
  iconOnly?: boolean;
}>();

const { t } = useI18n();
const route = useRoute();

const root = ref<HTMLElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);
const menu = ref<HTMLElement | null>(null);
const open = ref(false);
const listStyle = ref<Record<string, string>>({});

const GAP = 6;
const MARGIN = 12;

// The list is fixed so that a scrolling host (the library card's info-panel)
// neither clips it nor grows a scrollbar; the trigger rect gives the position.
function place(): void {
  const anchor = trigger.value;
  const list = menu.value;
  if (!anchor || !list) return;

  const rect = anchor.getBoundingClientRect();
  const minWidth = `${Math.round(rect.width)}px`;
  // The list is at least as wide as its trigger, and the browser applies the
  // inline style only on the next render: set it here, otherwise the first open
  // measures a text-wide list and hangs it off the button's centre. Later opens
  // looked right only because the previous measurement was still in the style.
  list.style.minWidth = minWidth;
  const width = list.offsetWidth;
  const height = list.offsetHeight;

  // Right-aligned to the trigger, like the old `right: 0`.
  let left = rect.right - width;
  left = Math.min(left, window.innerWidth - MARGIN - width);
  left = Math.max(MARGIN, left);

  let top = rect.bottom + GAP;
  if (top + height > window.innerHeight - MARGIN) {
    const above = rect.top - GAP - height;
    // Flip up when it fits; otherwise pin to the bottom margin.
    top = above >= MARGIN ? above : window.innerHeight - MARGIN - height;
  }

  listStyle.value = {
    left: `${Math.round(left)}px`,
    top: `${Math.round(Math.max(MARGIN, top))}px`,
    minWidth,
  };
}

function show(): void {
  open.value = true;
}

/** Close the menu; `restoreFocus` is for Escape, where focus must come back. */
function close(restoreFocus = false): void {
  if (!open.value) return;
  open.value = false;
  if (restoreFocus) trigger.value?.focus();
}

function toggle(): void {
  if (open.value) close();
  else show();
}

async function showFromKeyboard(): Promise<void> {
  show();
  await nextTick();
  // Placed before the focus, otherwise the browser scrolls the list into view
  // at its unpositioned spot.
  place();
  menu.value?.querySelector<HTMLAnchorElement>("[role='menuitem']")?.focus();
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape" || !open.value) return;
  // The hub also listens for Escape (popover, dock): closing the menu must not
  // close everything around it in the same keystroke.
  event.stopPropagation();
  close(true);
}

function onPointerDown(event: PointerEvent): void {
  if (!open.value) return;
  const target = event.target;
  if (target instanceof Node && root.value?.contains(target)) return;
  close();
}

// The card can outlive a route (the generator result stays mounted), so a
// navigation closes the menu too.
watch(
  () => route.fullPath,
  () => close(),
);

function detach(): void {
  document.removeEventListener("keydown", onKeydown);
  document.removeEventListener("pointerdown", onPointerDown, true);
  document.removeEventListener("scroll", place, true);
  window.removeEventListener("resize", place);
}

watch(open, (value) => {
  if (value) {
    document.addEventListener("keydown", onKeydown);
    document.addEventListener("pointerdown", onPointerDown, true);
    // Capture phase: the page and the info-panel scroll in nested boxes, and
    // the fixed list must follow its trigger in both.
    document.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    void nextTick(place);
  } else {
    detach();
  }
});

onBeforeUnmount(detach);
</script>

<template>
  <div ref="root" class="download-menu">
    <button
      ref="trigger"
      :class="[
        'btn btn--secondary download-menu__trigger',
        {
          'btn--small': small || iconOnly,
          'btn--icon': iconOnly,
        },
      ]"
      type="button"
      aria-haspopup="menu"
      :aria-expanded="open"
      :title="t('track.download')"
      :aria-label="t('track.download')"
      @click="toggle"
      @keydown.down.prevent="showFromKeyboard"
    >
      <span aria-hidden="true">↓</span>
      <span v-if="!iconOnly">{{ t("track.download") }}</span>
    </button>
    <ul
      v-if="open"
      ref="menu"
      class="download-menu__list"
      role="menu"
      :aria-label="t('track.download')"
      :style="listStyle"
    >
      <li role="none">
        <a
          class="download-menu__item"
          role="menuitem"
          :href="api.midiDownloadUrl(props.trackId)"
          download
          @click="close()"
        >
          {{ t("track.downloadMidi") }}
        </a>
      </li>
      <li role="none">
        <a
          class="download-menu__item"
          role="menuitem"
          :href="api.gpUrl(props.trackId)"
          download
          @click="close()"
        >
          {{ t("track.downloadGp") }}
        </a>
      </li>
      <li role="none">
        <a
          class="download-menu__item"
          role="menuitem"
          :href="api.musicxmlUrl(props.trackId)"
          download
          @click="close()"
        >
          {{ t("track.downloadMusicxml") }}
        </a>
      </li>
    </ul>
  </div>
</template>

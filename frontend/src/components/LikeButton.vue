<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { api } from "@/api/client";
import { errorMessage } from "@/api/errorMessage";
import { useAuthStore } from "@/stores/auth";
import { useUiStore } from "@/stores/ui";

const props = defineProps<{
  trackId: string;
  count: number;
  liked: boolean;
}>();

const emit = defineEmits<{
  change: [count: number, liked: boolean];
}>();

const { t } = useI18n();
const auth = useAuthStore();
const ui = useUiStore();

const disabled = computed(() => !auth.isAuth);
const count = ref(props.count);
const liked = ref(props.liked);
const busy = ref(false);

// A card can be reused for another track (generator result), and a parent
// refresh carries the authoritative server snapshot; mirror both.
watch(
  () => [props.trackId, props.count, props.liked] as const,
  ([, nextCount, nextLiked]) => {
    count.value = nextCount;
    liked.value = nextLiked;
  },
);

async function toggle(): Promise<void> {
  if (busy.value) return;
  // A disabled button cannot explain itself: guests get a toast and a visible
  // pressed state is kept off, while the control still answers the tap.
  if (disabled.value) {
    ui.toast(t("track.likeGuest"));
    return;
  }
  busy.value = true;

  const wasLiked = liked.value;
  const previous = count.value;
  const next = Math.max(0, previous + (wasLiked ? -1 : 1));

  // Optimistic: the heart answers a click immediately; a failure rolls back.
  liked.value = !wasLiked;
  count.value = next;

  try {
    if (wasLiked) {
      await api.unlike(props.trackId);
      // 205 has no body, so the optimistic count is the best local answer.
      emit("change", next, false);
    } else {
      const state = await api.like(props.trackId);
      liked.value = state.liked;
      count.value = state.likes_count;
      emit("change", state.likes_count, state.liked);
    }
  } catch (error) {
    liked.value = wasLiked;
    count.value = previous;
    ui.toast(errorMessage(error), "error");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <button
    class="like"
    :class="{ 'like--active': liked }"
    type="button"
    :aria-pressed="liked"
    :aria-busy="busy"
    :aria-disabled="disabled"
    :aria-label="
      disabled ? t('track.likeGuest') : t(liked ? 'track.unlike' : 'track.like')
    "
    :title="
      disabled ? t('track.likeGuest') : t(liked ? 'track.unlike' : 'track.like')
    "
    @pointerdown.stop
    @click.stop="toggle"
  >
    <span class="like__heart" aria-hidden="true">{{ liked ? "♥" : "♡" }}</span>
    <span v-if="count > 0" class="like__count">{{ count }}</span>
  </button>
</template>

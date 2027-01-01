<script setup lang="ts">
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import { RouterLink, useRoute } from "vue-router";

import { api } from "@/api/client";
import { errorMessage } from "@/api/errorMessage";
import type { Track } from "@/api/types";
import DownloadMenu from "@/components/DownloadMenu.vue";
import LikeButton from "@/components/LikeButton.vue";
import MidiPlayer from "@/components/MidiPlayer.vue";
import { formatDuration, stringsLabel } from "@/constants/generator";
import { prefillQueryOf } from "@/generator/prefill";
import { paramLabel } from "@/locales/params";
import { useAuthStore } from "@/stores/auth";
import { useTracksStore } from "@/stores/tracks";
import { useUiStore } from "@/stores/ui";
import { isTaken, markTaken } from "@/utils/takenTracks";
import { TITLE_MAX } from "@/utils/validation";

const props = withDefaults(
  defineProps<{
    track: Track;
    showOwner?: boolean;
    // Read-only card: the info panel on the practice page must not offer rename
    // or delete. Explicit default: a bare Boolean prop would cast to `false`.
    showActions?: boolean;
    // Rename and delete are the owner's business, and only in owner contexts
    // (generator result, library popover): the catalog and the profile hide them.
    showOwnerActions?: boolean;
  }>(),
  { showActions: true, showOwnerActions: true },
);

const emit = defineEmits<{
  rename: [id: string, title: string];
  remove: [id: string];
  like: [id: string, count: number, liked: boolean];
}>();

const { t, te } = useI18n();
const route = useRoute();
const auth = useAuthStore();
const tracks = useTracksStore();
const ui = useUiStore();
const titleFieldId = useId();
const paramsId = useId();
const takeHintId = useId();

const renaming = ref(false);
const confirming = ref(false);
// Cards are the same height, so the long parameter list starts collapsed.
const showParams = ref(false);
// The extra instruments chip starts as a counter and lists one instrument per
// line once expanded.
const showExtraInstruments = ref(false);
const taking = ref(false);
const draft = ref("");
const renameError = ref<string | null>(null);

// Narrow once: generator-only fields are read only when `kind` allows it.
const generated = computed(() =>
  props.track.kind === "generated" ? props.track : null,
);
const imported = computed(() =>
  props.track.kind === "imported" ? props.track : null,
);
function param(group: string, value: string): string {
  return paramLabel(t, te, group, value);
}
const modeLabel = computed(() =>
  generated.value ? param("mode", generated.value.mode) : "",
);
const formLabel = computed(() =>
  generated.value ? param("form", generated.value.form) : "",
);
const borrowedLabel = computed(() =>
  generated.value ? param("borrowed", generated.value.borrowed) : "",
);
// Total extra accompaniment tracks, copies included: the counter reports how
// many tracks the MIDI holds, not how many grouped lines the list has.
const extraInstrumentsTotal = computed(
  () => generated.value?.extra_instruments?.length ?? 0,
);
// Extra accompaniment instruments in MIDI order; a repeated instrument is
// listed once with its copy count (e.g. "Гитара ×2").
const extraInstruments = computed(() => {
  const keys = generated.value?.extra_instruments ?? [];
  const counts = new Map<string, number>();
  for (const key of keys) counts.set(key, (counts.get(key) ?? 0) + 1);
  const seen = new Set<string>();
  const labels: string[] = [];
  for (const key of keys) {
    if (seen.has(key)) continue;
    seen.add(key);
    const localeKey = `instruments.${key}`;
    const name = te(localeKey) ? t(localeKey) : key;
    const total = counts.get(key) ?? 1;
    labels.push(total > 1 ? t("track.instrumentCopies", { name, total }) : name);
  }
  return labels;
});
const duration = computed(() => formatDuration(props.track.secs));
// Switching the track in the shared info panel must collapse the list again.
watch(
  () => props.track.id,
  () => {
    showExtraInstruments.value = false;
  },
);
// Every generated track can be reopened in the form with its own parameters —
// the owner and `showActions` do not matter, imported tracks have none.
const generatorLink = computed(() =>
  generated.value
    ? { name: "generator", query: prefillQueryOf(generated.value) }
    : null,
);
const isOwner = computed(() => props.track.owner.id === auth.user?.id);
const ownerActions = computed(
  () => props.showOwnerActions && isOwner.value,
);
// "Take" copies a foreign generated track into the caller's library. The owner
// already has it, imported tracks have no generator params, and the copy hides
// the button for the rest of the session (`utils/takenTracks.ts`). A guest sees
// the same corner disabled: it explains the sign-in instead of dead-ending.
const takeState = computed<"none" | "guest" | "active">(() => {
  if (!generated.value || isOwner.value || isTaken(props.track.id)) {
    return "none";
  }
  return auth.isAuth ? "active" : "guest";
});
const showTake = computed(() => takeState.value !== "none");
// The owner's own preview gets the same corner glyph as "take", but it moves
// the row into the library instead of copying it (`POST /save`). The practice
// page hides its card footer (`show-actions=false`) and offers the button in
// its own header instead, so the corner is not duplicated there.
const showSave = computed(
  () =>
    props.showActions &&
    generated.value !== null &&
    !props.track.saved &&
    isOwner.value,
);
const saving = ref(false);
// Two corners need the header inset twice as wide.
const twoCorners = computed(
  () => (showTake.value || showSave.value) && generatorLink.value !== null,
);
// Guests who press a gated action are sent to sign in and come straight back
// to the page (filters included) instead of meeting a dead button.
const guestSignIn = computed(() => ({
  name: "login",
  query: { redirect: route.fullPath },
}));

function startRename(): void {
  draft.value = props.track.title;
  renameError.value = null;
  renaming.value = true;
}

function cancelRename(): void {
  renaming.value = false;
  renameError.value = null;
}

function saveRename(): void {
  const title = draft.value.trim();
  if (title.length < 1 || title.length > TITLE_MAX) {
    renameError.value = t("validation.titleLength");
    return;
  }
  renaming.value = false;
  emit("rename", props.track.id, title);
}

function confirmRemove(): void {
  confirming.value = false;
  emit("remove", props.track.id);
}

function onLikeChange(count: number, liked: boolean): void {
  emit("like", props.track.id, count, liked);
}

async function savePreview(): Promise<void> {
  if (saving.value) return;
  saving.value = true;
  try {
    // The store keeps the same id: the card becomes a library track in place.
    await tracks.save(props.track.id);
    ui.toast(t("toast.trackSaved"));
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  } finally {
    saving.value = false;
  }
}

async function takeTrack(): Promise<void> {
  if (taking.value || takeState.value !== "active") return;
  taking.value = true;
  try {
    const { created } = await api.take(props.track.id);
    markTaken(props.track.id);
    ui.toast(t(created ? "toast.trackTaken" : "toast.trackTakeExisting"));
  } catch (caught) {
    ui.toast(errorMessage(caught), "error");
  } finally {
    taking.value = false;
  }
}
</script>

<template>
  <article class="track card" :class="{ 'track--two-corners': twoCorners }">
    <div v-if="showSave || showTake || generatorLink" class="track__corners">
      <button
        v-if="showSave"
        class="track__corner"
        type="button"
        :disabled="saving"
        :aria-busy="saving"
        :aria-label="t('track.saveHint')"
        :data-tip="t('track.saveHint')"
        @click="savePreview"
      >
        <span aria-hidden="true">＋</span>
      </button>
      <button
        v-if="showTake"
        class="track__corner"
        :class="{ 'track__corner--locked': takeState === 'guest' }"
        type="button"
        :disabled="takeState === 'guest' || taking"
        :aria-busy="takeState === 'active' && taking"
        :aria-label="t('track.take')"
        :aria-describedby="takeState === 'guest' ? takeHintId : undefined"
        :data-tip="t(takeState === 'guest' ? 'track.takeGuest' : 'track.takeHint')"
        @click="takeTrack"
      >
        <span aria-hidden="true">＋</span>
      </button>
      <!-- The disabled button cannot take focus; the hint stays readable. -->
      <span v-if="takeState === 'guest'" :id="takeHintId" class="sr-only">
        {{ t("track.takeGuest") }}
      </span>
      <RouterLink
        v-if="generatorLink"
        class="track__corner"
        :to="generatorLink"
        :aria-label="t('track.openInGenerator')"
        :data-tip="t('track.openInGenerator')"
      >
        <span aria-hidden="true">🎲</span>
      </RouterLink>
    </div>

    <header class="track__head">
      <template v-if="!renaming">
        <div class="track__title-row">
          <h3 class="track__title">{{ track.title }}</h3>
          <!-- A preview is not social: the backend refuses likes until the
               track is saved into a library. -->
          <LikeButton
            v-if="track.saved"
            :track-id="track.id"
            :count="track.likes_count"
            :liked="track.liked"
            @change="onLikeChange"
          />
        </div>
        <p class="track__sub">
          <RouterLink
            v-if="showOwner"
            class="track__owner"
            :to="{
              name: 'profile',
              params: { username: track.owner.username },
            }"
          >
            @{{ track.owner.username }}
          </RouterLink>
          <span class="badge" :class="{ 'badge--accent': generated }">
            {{ t(generated ? "track.generated" : "track.imported") }}
          </span>
        </p>
      </template>

      <form v-else class="track__rename" @submit.prevent="saveRename">
        <label class="sr-only" :for="titleFieldId">{{ t("track.renameLabel") }}</label>
        <input
          :id="titleFieldId"
          v-model="draft"
          class="input"
          type="text"
          :maxlength="TITLE_MAX"
          :aria-label="t('track.renameLabel')"
        />
        <p v-if="renameError" class="field__error">{{ renameError }}</p>
        <div class="row row--tight">
          <button class="btn btn--small btn--primary" type="submit">
            {{ t("track.save") }}
          </button>
          <button class="btn btn--small btn--ghost" type="button" @click="cancelRename">
            {{ t("track.cancel") }}
          </button>
        </div>
      </form>
    </header>

    <ul class="chips">
      <li class="chip">{{ track.bpm }} {{ t("track.bpm") }}</li>
      <template v-if="generated">
        <li class="chip">{{ generated.key }} · {{ modeLabel }}</li>
        <li class="chip">{{ formLabel }}</li>
        <li class="chip">{{ t("track.borrowed") }}: {{ borrowedLabel }}</li>
      </template>
      <template v-else-if="imported">
        <li class="chip">{{ imported.import.original_name }}</li>
        <li class="chip">
          {{
            t("track.voices", {
              included: imported.import.included_voices,
              source: imported.import.source_voices,
            })
          }}
        </li>
        <li class="chip">{{ imported.import.time_signature }}</li>
      </template>
    </ul>

    <template v-if="generated">
      <button
        class="track__params-toggle"
        type="button"
        :aria-expanded="showParams"
        :aria-controls="paramsId"
        @click="showParams = !showParams"
      >
        <span aria-hidden="true">{{ showParams ? "▾" : "▸" }}</span>
        {{ t(showParams ? "track.hideSettings" : "track.showSettings") }}
      </button>

      <ul v-if="showParams" :id="paramsId" class="chips">
        <li class="chip">{{ generated.bars }} {{ t("track.bars") }}</li>
        <li class="chip">
          {{ t("track.stringsRange", { range: stringsLabel(generated.strings) }) }}
        </li>
        <li class="chip">{{ t("track.seed") }} {{ generated.seed }}</li>
        <li v-if="generated.n16 !== null" class="chip">
          {{ t("track.n16") }} {{ generated.n16 }}
        </li>
        <li v-if="extraInstrumentsTotal">
          <button
            type="button"
            class="chip chip--extra"
            :class="{ 'chip--extra-open': showExtraInstruments }"
            :aria-expanded="showExtraInstruments"
            @click="showExtraInstruments = !showExtraInstruments"
          >
            <span v-if="!showExtraInstruments">
              {{ t("track.extraInstrumentsCount", { count: extraInstrumentsTotal }) }}
            </span>
            <template v-else>
              <span class="extra-instruments__title">
                {{ t("track.extraInstruments") }}
              </span>
              <span
                v-for="label in extraInstruments"
                :key="label"
                class="extra-instruments__line"
              >
                {{ label }}
              </span>
            </template>
          </button>
        </li>
      </ul>
    </template>

    <dl class="stats">
      <div v-if="generated" class="stat">
        <dt>{{ t("track.range") }}</dt>
        <dd>{{ generated.lo }}–{{ generated.hi }}</dd>
      </div>
      <div class="stat">
        <dt>{{ t("track.notes") }}</dt>
        <dd>{{ track.notes_count }}</dd>
      </div>
      <div v-if="generated" class="stat">
        <dt>{{ t("track.totalBars") }}</dt>
        <dd>{{ generated.total_bars }}</dd>
      </div>
      <div class="stat">
        <dt>{{ t("track.secs") }}</dt>
        <dd>{{ duration }}</dd>
      </div>
    </dl>

    <footer v-if="showActions" class="track__actions">
      <MidiPlayer :track="track" />
      <RouterLink
        v-if="auth.isAuth"
        class="btn btn--secondary"
        :to="{ name: 'practice', params: { id: track.id } }"
      >
        <span aria-hidden="true">▶</span>
        {{ t("track.practice") }}
      </RouterLink>
      <RouterLink
        v-else
        class="btn btn--secondary"
        :to="guestSignIn"
        :title="t('track.practiceGuest')"
      >
        <span aria-hidden="true">▶</span>
        {{ t("track.practice") }}
      </RouterLink>
      <DownloadMenu :track-id="track.id" />
      <div v-if="ownerActions" class="track__actions-row">
        <button class="btn btn--ghost" type="button" @click="startRename">
          {{ t("track.rename") }}
        </button>
        <button
          class="btn btn--ghost"
          type="button"
          @click="confirming = true"
        >
          {{ t("track.delete") }}
        </button>
      </div>
    </footer>

    <div
      v-if="showActions && confirming"
      class="banner banner--error"
      role="alert"
    >
      <span class="banner__icon" aria-hidden="true">!</span>
      <div class="banner__body">
        <span class="banner__title">{{ t("track.confirmDelete") }}</span>
        <div class="banner__actions">
          <button
            class="btn btn--small btn--danger"
            type="button"
            @click="confirmRemove"
          >
            {{ t("track.delete") }}
          </button>
          <button
            class="btn btn--small btn--ghost"
            type="button"
            @click="confirming = false"
          >
            {{ t("track.cancel") }}
          </button>
        </div>
      </div>
    </div>
  </article>
</template>

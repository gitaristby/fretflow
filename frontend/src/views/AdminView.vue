<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import { api } from "@/api/client";
import { errorMessage } from "@/api/errorMessage";
import type {
  AdminField,
  AdminGroup,
  AdminSettings,
  AdminSettingsPatch,
} from "@/api/types";
import NumberSlider from "@/components/NumberSlider.vue";
import { useUiStore } from "@/stores/ui";

const { t, locale } = useI18n();
const route = useRoute();
const ui = useUiStore();

/** The panel token from the route; the API uses the same segment. */
const adminPath = computed(() => "/" + String(route.params.adminPath ?? ""));

const sections = computed(() => [
  { id: "general", label: t("admin.sections.general") },
  { id: "generator", label: t("admin.sections.generator") },
  { id: "trainer", label: t("admin.sections.trainer") },
]);
const activeSection = ref("general");

const data = ref<AdminSettings | null>(null);
const draft = reactive<Record<string, number | boolean | string>>({});
const loading = ref(true);
const busy = ref(false);
const error = ref<string | null>(null);

/** Editor units: the API stores bytes, a `mib` row is edited in MiB. */
const SCALES: Record<string, number> = { kib: 1024, mib: 1024 * 1024 };

/** Fallback slider ceiling for a percent field the API gave no bound for. */
const PERCENT_SLIDER_MAX = 120;

const numberFormat = computed(
  () => new Intl.NumberFormat(locale.value, { maximumFractionDigits: 0 }),
);

function apply(next: AdminSettings): void {
  data.value = next;
  for (const key of Object.keys(draft)) delete draft[key];
  Object.assign(draft, next.values);
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    apply(await api.adminSettings(adminPath.value));
  } catch (caught) {
    error.value = errorMessage(caught);
  } finally {
    loading.value = false;
  }
}

onMounted(load);

function scaleOf(field: AdminField): number {
  return SCALES[field.unit] ?? 1;
}

function shown(field: AdminField): number {
  return Math.round(Number(draft[field.key]) / scaleOf(field));
}

function bound(field: AdminField, which: "min" | "max"): number | undefined {
  const value = which === "min" ? field.min : field.max;
  return value === null ? undefined : Math.round(value / scaleOf(field));
}

function sliderMax(field: AdminField): number | undefined {
  const max = bound(field, "max");
  if (max !== undefined) return max;
  return field.unit === "percent" ? PERCENT_SLIDER_MAX : undefined;
}

function setNumber(field: AdminField, input: string | Event): void {
  const raw =
    typeof input === "string"
      ? input
      : (input.target as HTMLInputElement).value;
  const value = Number(raw);
  if (!Number.isFinite(value)) return;
  draft[field.key] = Math.round(value * scaleOf(field));
}

function setFlag(field: AdminField, event: Event): void {
  draft[field.key] = (event.target as HTMLInputElement).checked;
}

function setBank(field: AdminField, event: Event): void {
  draft[field.key] = (event.target as HTMLSelectElement).value;
}

function asNumber(value: number | boolean | string): number {
  return typeof value === "number" ? value : Number(value);
}

/** A value in the units the panel shows: used for defaults and "changed". */
function pretty(field: AdminField, value: number | boolean | string): string {
  if (field.kind === "bool") return t(value ? "admin.on" : "admin.off");
  if (field.kind === "bank") return String(value);
  const unit = t(`admin.units.${field.unit}`);
  const amount = numberFormat.value.format(asNumber(value) / scaleOf(field));
  return unit ? `${amount} ${unit}` : amount;
}

function isOverridden(key: string): boolean {
  return data.value?.overridden.includes(key) ?? false;
}

function isDirty(field: AdminField): boolean {
  return data.value !== null && draft[field.key] !== data.value.values[field.key];
}

function changed(key: string): string {
  const change = data.value?.changes[key];
  if (!change) return "";
  const when = new Date(change.at).toLocaleString(locale.value);
  return t("admin.changed", {
    by: change.by ?? t("admin.changedGone"),
    at: when,
  });
}

/** Volume multipliers live in one compact block inside the generator card. */
const VOLUME_PREFIX = "generator_volume_";

function isVolumeField(field: AdminField): boolean {
  return field.key.startsWith(VOLUME_PREFIX);
}

function instrumentOf(field: AdminField): string {
  return field.key.slice(VOLUME_PREFIX.length);
}

function regularFields(group: AdminGroup): AdminField[] {
  return group.fields.filter((field) => !isVolumeField(field));
}

function volumeFields(group: AdminGroup): AdminField[] {
  return group.fields.filter(isVolumeField);
}

/** Tooltip of a volume row: the env default and, if any, who changed it. */
function volumeMeta(field: AdminField): string {
  const loaded = data.value;
  if (loaded === null) return "";
  const parts = [
    t("admin.default", {
      value: pretty(field, loaded.defaults[field.key]),
    }),
  ];
  const change = changed(field.key);
  if (change) parts.push(change);
  return parts.join(" · ");
}

/** Generator and trainer fields live in their own sections; the rest are general. */
function sectionOf(groupId: string): string {
  if (groupId === "generator" || groupId === "trainer") return groupId;
  return "general";
}

const sectionGroups = computed(
  () => data.value?.groups.filter((g) => sectionOf(g.id) === activeSection.value) ?? [],
);

const sectionKeys = computed(() =>
  sectionGroups.value.flatMap((group) => group.fields.map((f) => f.key)),
);

const sectionOverridden = computed(() =>
  (data.value?.overridden ?? []).filter((key) => sectionKeys.value.includes(key)),
);

const hasOverrides = computed(() => sectionOverridden.value.length > 0);

/** The keys of the active section the admin edited; a save sends nothing else. */
function editedPatch(): AdminSettingsPatch {
  const loaded = data.value;
  const patch: Record<string, number | boolean | string> = {};
  if (loaded !== null) {
    for (const key of sectionKeys.value) {
      if (draft[key] !== loaded.values[key]) patch[key] = draft[key];
    }
  }
  return patch as AdminSettingsPatch;
}

const hasEdits = computed(() => Object.keys(editedPatch()).length > 0);

async function save(): Promise<void> {
  const patch = editedPatch();
  if (Object.keys(patch).length === 0) return;
  busy.value = true;
  error.value = null;
  try {
    apply(await api.saveAdminSettings(adminPath.value, patch));
    ui.toast(t("admin.saved"));
  } catch (caught) {
    error.value = errorMessage(caught);
  } finally {
    busy.value = false;
  }
}

/** Drop unsaved edits, keeping the values the server returned. */
function cancel(): void {
  if (data.value === null) return;
  for (const key of Object.keys(draft)) delete draft[key];
  Object.assign(draft, data.value.values);
  error.value = null;
}

/** The in-place action row; the floating copy shows while it is off screen. */
const actionsRef = ref<HTMLElement | null>(null);
const actionsVisible = ref(true);
let actionsObserver: IntersectionObserver | null = null;

function watchActions(): void {
  actionsObserver?.disconnect();
  actionsObserver = null;
  actionsVisible.value = true;
  if (actionsRef.value === null) return;
  actionsObserver = new IntersectionObserver(([entry]) => {
    actionsVisible.value = entry?.isIntersecting ?? true;
  });
  actionsObserver.observe(actionsRef.value);
}

watch(data, async () => {
  await nextTick();
  watchActions();
});

onBeforeUnmount(() => {
  actionsObserver?.disconnect();
  actionsObserver = null;
});

async function resetKeys(keys: string[]): Promise<void> {
  busy.value = true;
  error.value = null;
  try {
    apply(await api.saveAdminSettings(adminPath.value, { reset: keys }));
    ui.toast(t("admin.resetDone"));
  } catch (caught) {
    error.value = errorMessage(caught);
  } finally {
    busy.value = false;
  }
}

</script>

<template>
  <div class="page">
    <header class="page-head">
      <div class="page-head__text">
        <h1 class="page-head__title">{{ t("admin.title") }}</h1>
        <p class="page-head__subtitle">{{ t("admin.subtitle") }}</p>
      </div>
    </header>

    <div class="admin">
      <nav class="admin__nav" :aria-label="t('admin.sectionsLabel')">
        <p class="admin__nav-title">{{ t("admin.sectionsLabel") }}</p>
        <button
          v-for="section in sections"
          :key="section.id"
          type="button"
          class="admin__section"
          :aria-current="activeSection === section.id ? 'true' : undefined"
          @click="activeSection = section.id"
        >
          {{ section.label }}
        </button>
      </nav>

      <section class="admin__panel" aria-live="polite">
        <p v-if="loading" class="admin__status">{{ t("admin.loading") }}</p>

        <template v-else-if="error && !data">
          <p class="admin__status admin__status--error">{{ error }}</p>
          <button type="button" class="btn btn--secondary" @click="load">
            {{ t("common.retry") }}
          </button>
        </template>

        <template v-else-if="data">
          <p v-if="error" class="admin__status admin__status--error">
            {{ error }}
          </p>

          <form @submit.prevent="save">
            <section
              v-for="group in sectionGroups"
              :key="group.id"
              class="card admin__group"
            >
              <h2 class="card__title">{{ t(`admin.groups.${group.id}`) }}</h2>

              <div class="admin__rows">
                <div
                  v-for="field in regularFields(group)"
                  :key="field.key"
                  class="admin__row"
                  :class="{ 'admin__row--dirty': isDirty(field) }"
                >
                  <div class="admin__row-head">
                    <label class="field__label" :for="`admin-${field.key}`">
                      {{ t(`admin.fields.${field.key}`) }}
                      <span v-if="isOverridden(field.key)" class="admin__badge">
                        {{ t("admin.overridden") }}
                      </span>
                    </label>
                    <button
                      v-if="isOverridden(field.key)"
                      type="button"
                      class="admin__reset"
                      :disabled="busy"
                      @click="resetKeys([field.key])"
                    >
                      {{ t("admin.reset") }}
                    </button>
                  </div>

                  <div class="admin__control">
                    <template v-if="field.kind === 'bool'">
                      <label class="checkbox">
                        <input
                          :id="`admin-${field.key}`"
                          type="checkbox"
                          :checked="Boolean(draft[field.key])"
                          @change="setFlag(field, $event)"
                        />
                        <span>{{
                          draft[field.key] ? t("admin.on") : t("admin.off")
                        }}</span>
                      </label>
                    </template>

                    <template v-else-if="field.kind === 'bank'">
                      <select
                        :id="`admin-${field.key}`"
                        class="select admin__bank"
                        :value="String(draft[field.key])"
                        @change="setBank(field, $event)"
                      >
                        <option
                          v-for="name in data.bank_options"
                          :key="name"
                          :value="name"
                        >
                          {{ name }}
                        </option>
                      </select>
                    </template>

                    <template v-else>
                      <NumberSlider
                        v-if="field.group === 'generator' || field.group === 'trainer'"
                        :id="`admin-${field.key}`"
                        class="admin__number"
                        inputmode="numeric"
                        :model-value="shown(field)"
                        :min="bound(field, 'min')"
                        :max="bound(field, 'max')"
                        :slider-max="sliderMax(field)"
                        :slider-label="t(`admin.fields.${field.key}`)"
                        @update:model-value="setNumber(field, $event)"
                      />
                      <input
                        v-else
                        :id="`admin-${field.key}`"
                        class="input input--number admin__number"
                        type="number"
                        inputmode="numeric"
                        :min="bound(field, 'min')"
                        :max="bound(field, 'max')"
                        :value="shown(field)"
                        @input="setNumber(field, $event)"
                      />
                      <span class="admin__unit">
                        {{ t(`admin.units.${field.unit}`) }}
                      </span>
                    </template>
                  </div>

                  <p class="field__hint">
                    {{ t(`admin.hints.${field.key}`) }}
                  </p>
                  <p class="admin__meta">
                    {{
                      t("admin.default", {
                        value: pretty(field, data.defaults[field.key]),
                      })
                    }}
                    <template v-if="isOverridden(field.key)">
                      · {{ changed(field.key) }}
                    </template>
                  </p>
                </div>
              </div>

              <div v-if="volumeFields(group).length" class="admin__volumes-block">
                <h3 class="admin__subtitle">{{ t("admin.volumes.title") }}</h3>
                <p class="field__hint">{{ t("admin.volumes.hint") }}</p>

                <div class="admin__volumes">
                  <div
                    v-for="field in volumeFields(group)"
                    :key="field.key"
                    class="admin__volume-row"
                    :class="{ 'admin__volume-row--dirty': isDirty(field) }"
                    :title="volumeMeta(field)"
                  >
                    <div class="admin__volume-label">
                      <label class="field__label" :for="`admin-${field.key}`">
                        {{ t(`instruments.${instrumentOf(field)}`) }}
                      </label>
                      <span v-if="isOverridden(field.key)" class="admin__badge">
                        {{ t("admin.overridden") }}
                      </span>
                      <button
                        v-if="isOverridden(field.key)"
                        type="button"
                        class="admin__reset"
                        :disabled="busy"
                        @click="resetKeys([field.key])"
                      >
                        {{ t("admin.reset") }}
                      </button>
                    </div>

                    <div class="admin__volume-control">
                      <NumberSlider
                        :id="`admin-${field.key}`"
                        class="admin__number"
                        inputmode="numeric"
                        :model-value="shown(field)"
                        :min="bound(field, 'min')"
                        :max="bound(field, 'max')"
                        :slider-max="sliderMax(field)"
                        :slider-label="t(`admin.fields.${field.key}`)"
                        @update:model-value="setNumber(field, $event)"
                      />
                      <span class="admin__unit">
                        {{ t(`admin.units.${field.unit}`) }}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            <div ref="actionsRef" class="admin__actions">
              <button
                type="submit"
                class="btn btn--primary"
                :disabled="busy || !hasEdits"
              >
                {{ busy ? t("admin.saving") : t("admin.save") }}
              </button>
              <button
                type="button"
                class="btn btn--secondary"
                :disabled="busy || !hasEdits"
                @click="cancel"
              >
                {{ t("admin.cancel") }}
              </button>
              <button
                type="button"
                class="btn btn--secondary admin__reset-all"
                :disabled="busy || !hasOverrides"
                @click="resetKeys(sectionOverridden)"
              >
                {{ t("admin.resetAll") }}
              </button>
            </div>
          </form>

          <div
            v-if="hasEdits && !actionsVisible"
            class="admin__actions admin__actions--floating"
            role="group"
            :aria-label="t('admin.actionsLabel')"
          >
            <button
              type="button"
              class="btn btn--primary"
              :disabled="busy"
              @click="save"
            >
              {{ busy ? t("admin.saving") : t("admin.save") }}
            </button>
            <button
              type="button"
              class="btn btn--secondary"
              :disabled="busy"
              @click="cancel"
            >
              {{ t("admin.cancel") }}
            </button>
          </div>

          <section v-if="activeSection === 'general'" class="card admin__group">
            <h2 class="card__title">{{ t("admin.readonly.title") }}</h2>
            <p class="field__hint">{{ t("admin.readonly.hint") }}</p>
            <dl class="admin__readonly">
              <template v-for="(value, key) in data.readonly" :key="key">
                <dt>{{ t(`admin.readonly.${key}`) }}</dt>
                <dd>{{ value }}</dd>
              </template>
            </dl>
          </section>
        </template>
      </section>
    </div>
  </div>
</template>
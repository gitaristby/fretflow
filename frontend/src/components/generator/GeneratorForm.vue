<script setup lang="ts">
import { watch } from "vue";
import { useI18n } from "vue-i18n";

import NumberSlider from "@/components/NumberSlider.vue";
import {
  BARS,
  FORMS,
  INSTRUMENTS,
  KEYS,
  LIMITS,
  MODES,
  STRINGS,
  formAllowed,
  stringsLabel,
  type Form,
} from "@/generator/constants";
import type { GeneratorPrefill } from "@/generator/prefill";
import { useGeneratorForm } from "@/generator/useGeneratorForm";
import { paramLabel } from "@/locales/params";

const props = defineProps<{ prefill?: GeneratorPrefill }>();

const { t, te } = useI18n();
const {
  state,
  bpmText,
  densityText,
  locked,
  durationText,
  totalBars,
  densityMaxTip,
  noticeText,
  errorMessageText,
  onSeedInput,
  onSeedRandom,
  onBpmInput,
  onKeyChange,
  onModeChange,
  onBarsChange,
  onFormChange,
  onStringsChange,
  onBorrowedChange,
  onDensityAutoChange,
  onExtraInstrumentsAutoChange,
  onExtraInstrumentChange,
  onDensityValueInput,
  onDensityValueBlur,
  applyPrefillParams,
  onSubmit,
} = useGeneratorForm();

function label(group: string, value: string | number): string {
  return paramLabel(t, te, group, String(value));
}

// Clicking the button of a track card that is already on screen changes only
// the query: the page stays mounted, so the form is refilled from the prop.
watch(
  () => props.prefill,
  (params) => {
    if (params) applyPrefillParams(params);
  },
  { immediate: true, deep: true },
);
</script>

<template>
  <form class="card generator-form" novalidate @submit.prevent="onSubmit">
    <fieldset class="group">
      <legend class="group__title">{{ t("generator.groups.seed") }}</legend>
      <div class="form__grid form__grid--single">
        <div class="field">
          <label class="field__label sr-only" for="gen-seed">
            {{ t("generator.seed") }}
          </label>
          <div class="seed-row">
            <input
              id="gen-seed"
              class="input"
              type="text"
              inputmode="numeric"
              pattern="[0-9]*"
              maxlength="19"
              autocomplete="off"
              :value="state.seedText"
              :disabled="locked"
              @input="onSeedInput"
            />
            <button
              class="btn btn--icon"
              type="button"
              :title="t('generator.randomSeed')"
              :aria-label="t('generator.randomSeed')"
              :disabled="locked"
              @click="onSeedRandom"
            >
              🎲
            </button>
          </div>
        </div>
      </div>
    </fieldset>

    <fieldset class="group">
      <legend class="group__title">{{ t("generator.groups.key") }}</legend>
      <div class="form__grid">
        <div class="field">
          <label class="field__label" for="gen-key">
            {{ t("generator.key") }}
          </label>
          <select
            id="gen-key"
            class="select"
            :value="state.params.key"
            :disabled="locked"
            @change="onKeyChange"
          >
            <option v-for="key in KEYS" :key="key" :value="key">
              {{ key }}
            </option>
          </select>
        </div>

        <div class="field">
          <label class="field__label" for="gen-mode">
            {{ t("generator.mode") }}
          </label>
          <select
            id="gen-mode"
            class="select"
            :value="state.params.mode"
            :disabled="locked"
            @change="onModeChange"
          >
            <option v-for="mode in MODES" :key="mode" :value="mode">
              {{ label("mode", mode) }}
            </option>
          </select>
        </div>

        <div class="field">
          <label class="checkbox" for="gen-borrowed">
            <input
              id="gen-borrowed"
              type="checkbox"
              :checked="state.params.borrowed === 'auto'"
              :disabled="locked"
              @change="onBorrowedChange"
            />
            <span>{{ t("generator.borrowed") }}</span>
          </label>
        </div>
      </div>
    </fieldset>

    <fieldset class="group">
      <legend class="group__title">{{ t("generator.groups.tempo") }}</legend>
      <div class="form__grid">
        <div class="field">
          <label class="field__label" for="gen-bpm">
            {{ t("generator.bpm") }}
          </label>
          <NumberSlider
            id="gen-bpm"
            inputmode="numeric"
            :model-value="bpmText"
            :min="LIMITS.bpmMin"
            :max="LIMITS.bpmMax"
            :step="1"
            :slider-label="t('generator.bpm')"
            :disabled="locked"
            @update:model-value="onBpmInput"
          />
        </div>

        <div class="field">
          <label class="field__label" for="gen-bars">
            {{ t("generator.bars") }}
          </label>
          <select
            id="gen-bars"
            class="select"
            :value="String(state.params.bars)"
            :disabled="locked"
            @change="onBarsChange"
          >
            <option v-for="bars in BARS" :key="bars" :value="String(bars)">
              {{ bars }}
            </option>
          </select>
        </div>
      </div>
    </fieldset>

    <fieldset class="group">
      <legend class="group__title">{{ t("generator.groups.form") }}</legend>
      <div class="form__grid">
        <div class="field">
          <label class="field__label" for="gen-form">
            {{ t("generator.form") }}
          </label>
          <select
            id="gen-form"
            class="select"
            :value="state.params.form"
            :disabled="locked"
            @change="onFormChange"
          >
            <option
              v-for="form in FORMS"
              :key="form"
              :value="form"
              :disabled="!formAllowed(form as Form, state.params.bars)"
            >
              {{ label("form", form) }}
            </option>
          </select>
        </div>

        <div class="field">
          <label class="field__label" for="gen-strings">
            {{ t("generator.strings") }}
          </label>
          <select
            id="gen-strings"
            class="select"
            :value="String(state.params.strings)"
            :disabled="locked"
            @change="onStringsChange"
          >
            <option
              v-for="strings in STRINGS"
              :key="strings"
              :value="String(strings)"
            >
              {{ stringsLabel(strings) }}
            </option>
          </select>
        </div>

        <div class="field field--wide">
          <span class="field__label">
            <span>{{ t("generator.density") }}</span>
            <span
              class="tip tip--info"
              role="img"
              tabindex="0"
              :aria-label="densityMaxTip"
              >i</span
            >
            <span class="tip-pop" role="tooltip" aria-hidden="true">
              {{ densityMaxTip }}
            </span>
          </span>
          <div class="density-row">
            <label class="checkbox">
              <input
                type="checkbox"
                :checked="state.densityAuto"
                :disabled="locked"
                @change="onDensityAutoChange"
              />
              <span>{{ t("generator.densityAuto") }}</span>
            </label>
            <input
              class="input"
              type="text"
              inputmode="numeric"
              pattern="[0-9]*"
              autocomplete="off"
              :aria-label="t('generator.densityValue')"
              :aria-describedby="'gen-density-max'"
              :value="densityText"
              :hidden="state.densityAuto"
              :disabled="locked"
              @input="onDensityValueInput"
              @blur="onDensityValueBlur"
            />
          </div>
          <p id="gen-density-max" class="sr-only">{{ densityMaxTip }}</p>
        </div>
      </div>
    </fieldset>

    <fieldset class="group">
      <legend class="group__title">{{ t("generator.groups.extras") }}</legend>
      <div class="form__grid">
        <div class="field field--wide">
          <label class="checkbox" for="gen-extras-auto">
            <input
              id="gen-extras-auto"
              type="checkbox"
              :checked="state.extraInstrumentsAuto"
              :disabled="locked"
              @change="onExtraInstrumentsAutoChange"
            />
            <span>{{ t("generator.extraInstrumentsAuto") }}</span>
          </label>
        </div>
        <div v-if="!state.extraInstrumentsAuto" class="extras-list field--wide">
          <label
            v-for="inst in INSTRUMENTS"
            :key="inst"
            class="checkbox"
            :for="`gen-extra-${inst}`"
          >
            <input
              :id="`gen-extra-${inst}`"
              type="checkbox"
              :checked="state.params.extra_instruments.includes(inst)"
              :disabled="locked"
              @change="onExtraInstrumentChange(inst, $event)"
            />
            <span>{{ t(`instruments.${inst}`) }}</span>
          </label>
        </div>
      </div>
    </fieldset>

    <div class="preview">
      <div>
        <div class="preview__value">{{ durationText }}</div>
        <div class="preview__meta">
          {{ t("generator.totalBars", { count: totalBars }) }}
        </div>
      </div>
      <div class="preview__meta">{{ t("generator.duration") }}</div>
    </div>

    <div v-if="errorMessageText" class="banner banner--error" role="alert">
      <span class="banner__icon" aria-hidden="true">!</span>
      <span class="banner__body">{{ errorMessageText }}</span>
    </div>
    <div v-if="noticeText" class="banner banner--info" role="status">
      <span class="banner__icon" aria-hidden="true">i</span>
      <span class="banner__body">{{ noticeText }}</span>
    </div>

    <div class="actions">
      <button class="btn btn--primary" type="submit" :disabled="locked">
        {{
          locked ? t("generator.generating") : t("generator.submit")
        }}
      </button>
    </div>
  </form>
</template>

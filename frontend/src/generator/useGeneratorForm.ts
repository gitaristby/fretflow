// State and behaviour of the native generator form. Pure rules live in
// `form.ts`; this composable wires them to the hub stores and validation
// messages for `GeneratorForm.vue`.

import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { errorMessage } from "@/api/errorMessage";
import {
  BARS,
  FORMS,
  KEYS,
  LIMITS,
  MODES,
  STRINGS,
  asOption,
  formatDuration,
  totalBarsFor,
  trackSeconds,
  type Form,
} from "@/generator/constants";
import {
  applyBars,
  applyMode,
  applyPrefill,
  createRandomForm,
  maxN16,
  payloadOf,
  resolveAuto,
  rollSeed,
  setDensityAuto,
  setDensityValue,
  setExtraInstrumentsAuto,
  setSeedText,
  toggleExtraInstrument,
  validate,
  type FormState,
  type Message,
} from "@/generator/form";
import type { InstrumentKey } from "@/generator/constants";
import type { GeneratorPrefill } from "@/generator/prefill";
import { useTracksStore } from "@/stores/tracks";
import { useUiStore } from "@/stores/ui";

export function useGeneratorForm() {
  const { t } = useI18n();
  const tracks = useTracksStore();
  const ui = useUiStore();

  const state = ref<FormState>(createRandomForm());
  // The tempo and density fields keep their raw text: a partially cleared
  // field must stay empty while the user types instead of snapping back.
  const bpmText = ref(String(state.value.params.bpm));
  const densityText = ref(
    String(state.value.params.n16 ?? maxN16(state.value.params)),
  );

  const busy = ref(false);
  const locked = computed(() => busy.value);

  const noticeKey = ref<string | null>(null);
  // A form validation error is stored as a key so a language switch redraws
  // it; an API error arrives already localized and stays verbatim.
  const errorKey = ref<Message | null>(null);
  const errorText = ref<string | null>(null);

  // A prefill requested while a track is being written waits for the answer,
  // matching the old async prefill queue.
  let pendingPrefill: GeneratorPrefill | null = null;

  const durationText = computed(() =>
    formatDuration(
      trackSeconds(state.value.params.bars, state.value.params.bpm),
    ),
  );
  const totalBars = computed(() => totalBarsFor(state.value.params.bars));
  const densityMaxTip = computed(() =>
    t("generator.densityMaxTip", {
      max: maxN16(state.value.params),
      perBar: LIMITS.n16PerBar,
    }),
  );

  const noticeText = computed(() =>
    noticeKey.value ? t(noticeKey.value) : "",
  );
  const errorMessageText = computed(() => {
    if (errorText.value !== null) return errorText.value;
    const message = errorKey.value;
    if (!message) return "";
    const vars: Record<string, string> = {};
    for (const [name, value] of Object.entries(message.vars ?? {})) {
      vars[name] = String(value);
    }
    return t(message.key, vars);
  });

  function clearError(): void {
    errorKey.value = null;
    errorText.value = null;
  }

  function showErrorKey(key: Message): void {
    errorText.value = null;
    errorKey.value = key;
  }

  function showErrorText(text: string): void {
    errorKey.value = null;
    errorText.value = text;
  }

  function setNotice(key: string | null): void {
    noticeKey.value = key;
  }

  function syncDependentFields(): void {
    bpmText.value = String(state.value.params.bpm);
    densityText.value = String(
      state.value.params.n16 ?? maxN16(state.value.params),
    );
  }

  function onSeedInput(event: Event): void {
    setSeedText(state.value, (event.target as HTMLInputElement).value);
  }

  function onSeedRandom(): void {
    const seed = rollSeed();
    state.value.params.seed = seed;
    state.value.seedText = seed.toString();
  }

  function onBpmInput(raw: string): void {
    bpmText.value = raw;
    state.value.params.bpm = Number(raw);
  }

  function onKeyChange(event: Event): void {
    const key = asOption(KEYS, (event.target as HTMLSelectElement).value);
    if (key) state.value.params.key = key;
  }

  function onModeChange(event: Event): void {
    const mode = asOption(MODES, (event.target as HTMLSelectElement).value);
    if (!mode) return;
    applyMode(state.value, mode);
  }

  function onBarsChange(event: Event): void {
    const raw = (event.target as HTMLSelectElement).value;
    const bars = asOption(BARS, raw);
    if (bars === null) return;
    applyBars(state.value, bars);
    syncDependentFields();
  }

  function onFormChange(event: Event): void {
    const form = asOption(
      FORMS,
      (event.target as HTMLSelectElement).value,
    ) as Form | null;
    if (!form) return;
    state.value.params.form = form;
    // `auto` is a dice, not a value: the select shows the form that was rolled.
    resolveAuto(state.value);
  }

  function onStringsChange(event: Event): void {
    const strings = asOption(
      STRINGS,
      (event.target as HTMLSelectElement).value,
    );
    if (strings !== null) state.value.params.strings = strings;
  }

  // The checkbox carries the whole setting: on is `auto` (sometimes), off is
  // `off`. `always` is no longer a choice, so there is nothing to pick from.
  function onBorrowedChange(event: Event): void {
    state.value.params.borrowed = (event.target as HTMLInputElement).checked
      ? "auto"
      : "off";
  }

  function onDensityAutoChange(event: Event): void {
    setDensityAuto(
      state.value,
      (event.target as HTMLInputElement).checked,
    );
    syncDependentFields();
  }

  function onExtraInstrumentsAutoChange(event: Event): void {
    setExtraInstrumentsAuto(
      state.value,
      (event.target as HTMLInputElement).checked,
    );
  }

  function onExtraInstrumentChange(key: InstrumentKey, event: Event): void {
    toggleExtraInstrument(
      state.value,
      key,
      (event.target as HTMLInputElement).checked,
    );
  }

  // The field takes digits only: anything else is dropped, and a value above
  // the current limit is forced down to the limit (never kept as invalid).
  function processDensityText(): void {
    const digits = densityText.value.replace(/\D+/g, "");
    densityText.value = digits;
    if (digits === "") return; // empty while typing; blur restores the value

    const max = maxN16(state.value.params);
    const value = Math.min(Number(digits), max);
    densityText.value = String(value);
    setDensityValue(state.value, value);
  }

  function onDensityValueInput(event: Event): void {
    densityText.value = (event.target as HTMLInputElement).value;
    processDensityText();
  }

  function onDensityValueBlur(): void {
    if (densityText.value === "") {
      densityText.value = String(state.value.params.n16 ?? 0);
    }
    processDensityText();
  }

  function applyPrefillParams(params: GeneratorPrefill): void {
    if (Object.keys(params).length === 0) return;
    if (busy.value) {
      pendingPrefill = { ...params };
      return;
    }
    applyPrefillNow(params);
  }

  function applyPrefillNow(params: GeneratorPrefill): void {
    applyPrefill(state.value, params);
    clearError();
    setNotice(null);
    syncDependentFields();
  }

  function flushPrefill(): void {
    const params = pendingPrefill;
    if (!params) return;
    pendingPrefill = null;
    applyPrefillNow(params);
  }

  async function onSubmit(): Promise<void> {
    clearError();
    setNotice(null);
    if (locked.value) return;

    // Safety net: a prefill or an older state may still hold `auto`, and the
    // hub has to receive the concrete form.
    resolveAuto(state.value);
    syncDependentFields();

    const problem = validate(state.value);
    if (problem) {
      showErrorKey(problem);
      return;
    }

    busy.value = true;
    try {
      const { created } = await tracks.generate(payloadOf(state.value));
      clearError();
      setNotice("generator.saved");
      ui.toast(created ? t("toast.trackCreated") : t("toast.trackExisting"));
    } catch (caught) {
      setNotice(null);
      showErrorText(errorMessage(caught));
      ui.toast(errorMessage(caught), "error");
    } finally {
      busy.value = false;
      flushPrefill();
    }
  }

  return {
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
  };
}

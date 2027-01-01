<script setup lang="ts">
import { computed, ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    modelValue: string | number;
    min?: number;
    max?: number;
    /** Separate upper bound of the slider; `max` applies to the input too. */
    sliderMax?: number;
    step?: number;
    disabled?: boolean;
    /** Accessible name of the range control. */
    sliderLabel?: string;
  }>(),
  {
    min: 0,
    max: undefined,
    sliderMax: undefined,
    step: 1,
    disabled: false,
    sliderLabel: undefined,
  },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: string): void;
}>();

defineOptions({ inheritAttrs: false });

const open = ref(false);
const root = ref<HTMLElement | null>(null);

const rangeMax = computed(() => {
  const limit = props.sliderMax ?? props.max ?? 100;
  return props.max === undefined ? limit : Math.min(limit, props.max);
});

const rangeValue = computed(() => {
  const current = Number(props.modelValue);
  if (!Number.isFinite(current)) return props.min;
  return Math.min(Math.max(current, props.min), rangeMax.value);
});

function onFocusIn(): void {
  open.value = true;
}

function onFocusOut(event: FocusEvent): void {
  const next = event.relatedTarget as Node | null;
  if (next && root.value?.contains(next)) return;
  open.value = false;
}

function onInput(event: Event): void {
  emit("update:modelValue", (event.target as HTMLInputElement).value);
}

function onRangeInput(event: Event): void {
  emit("update:modelValue", (event.target as HTMLInputElement).value);
}

// The wheel edits the control under the cursor only while that control is
// focused, so scrolling the page over a blurred field keeps working as usual.
function onWheel(event: WheelEvent): void {
  const target = event.currentTarget as HTMLInputElement;
  if (document.activeElement !== target) return;
  if (event.deltaY === 0) return;
  event.preventDefault();
  const raw = target.value.trim();
  const current = raw === "" ? Number.NaN : Number(raw);
  const base = Number.isFinite(current) ? current : props.min;
  const direction = event.deltaY < 0 ? 1 : -1;
  const step = Math.abs(props.step) || 1;
  const upper = target.type === "range" ? rangeMax.value : (props.max ?? rangeMax.value);
  let next = base + direction * step;
  next = Math.max(next, props.min);
  next = Math.min(next, upper);
  emit("update:modelValue", String(next));
}

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) open.value = false;
  },
);
</script>

<template>
  <div
    ref="root"
    class="number-slider"
    @focusin="onFocusIn"
    @focusout="onFocusOut"
  >
    <input
      v-bind="$attrs"
      class="input input--number number-slider__input"
      type="number"
      :min="min"
      :max="max"
      :step="step"
      :value="modelValue"
      :disabled="disabled"
      @input="onInput"
      @wheel="onWheel"
    />
    <input
      class="number-slider__range"
      type="range"
      :min="min"
      :max="rangeMax"
      :step="step"
      :value="rangeValue"
      :disabled="disabled"
      :aria-label="sliderLabel"
      :hidden="!open"
      @input="onRangeInput"
      @wheel="onWheel"
    />
  </div>
</template>

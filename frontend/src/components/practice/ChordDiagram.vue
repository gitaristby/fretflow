<script setup lang="ts">
// SVG chord diagram: six strings left to right (low E to high E), frets top to
// bottom. A chord with a fretted note above the fourth fret starts at its
// lowest fret and prints the position on the left instead of the nut.

import { computed } from "vue";

import type { ChordFret } from "@/api/types";

const props = defineProps<{
  frets: ChordFret[];
  fingers: ChordFret[];
  label: string;
}>();

const STRINGS = 6;
const SIDE = 22;
const WIDTH = 132;
const TOP = 30;
const ROW = 26;
const MARKER_Y = TOP - 13;

const frets = computed<ChordFret[]>(() =>
  Array.from({ length: STRINGS }, (_, index) => props.frets[index] ?? null),
);
const fingers = computed<ChordFret[]>(() =>
  Array.from({ length: STRINGS }, (_, index) => props.fingers[index] ?? null),
);

const fretted = computed(() =>
  frets.value.filter((fret): fret is number => fret !== null && fret > 0),
);
const maxFret = computed(() =>
  fretted.value.length ? Math.max(...fretted.value) : 0,
);
const nutMode = computed(() => maxFret.value <= 4);
const startFret = computed(() =>
  nutMode.value ? 1 : Math.max(1, Math.min(...fretted.value)),
);
const rows = computed(() =>
  Math.max(nutMode.value ? 4 : 3, maxFret.value - startFret.value + 1),
);
const height = computed(() => TOP + rows.value * ROW + 14);

const xs = computed(() =>
  Array.from(
    { length: STRINGS },
    (_, index) => SIDE + (index * (WIDTH - SIDE * 2)) / (STRINGS - 1),
  ),
);
const fretLines = computed(() =>
  Array.from({ length: rows.value + 1 }, (_, index) => TOP + index * ROW),
);

interface Marker {
  kind: "open" | "muted" | "fretted";
  x: number;
  y: number;
  finger: number | null;
  color: string;
}

const markers = computed<Marker[]>(() =>
  xs.value.map((x, index) => {
    const fret = frets.value[index];
    if (fret === null) {
      return {
        kind: "muted",
        x,
        y: MARKER_Y,
        finger: null,
        color: "var(--f0)",
      };
    }
    if (fret === 0) {
      return {
        kind: "open",
        x,
        y: MARKER_Y,
        finger: null,
        color: "var(--f0)",
      };
    }
    const raw = fingers.value[index];
    const finger =
      raw === 1 || raw === 2 || raw === 3 || raw === 4 ? raw : null;
    return {
      kind: "fretted",
      x,
      y: TOP + (fret - startFret.value + 0.5) * ROW,
      finger,
      color: finger === null ? "var(--f0)" : `var(--f${finger})`,
    };
  }),
);
</script>

<template>
  <svg
    class="chord-diagram"
    :viewBox="`0 0 ${WIDTH} ${height}`"
    role="img"
    :aria-label="label"
    preserveAspectRatio="xMidYMid meet"
  >
    <title>{{ label }}</title>

    <line
      v-for="(y, index) in fretLines"
      :key="`fret-${index}`"
      :x1="SIDE - 6"
      :x2="WIDTH - SIDE + 6"
      :y1="y"
      :y2="y"
      class="chord-diagram__fret"
      :class="{ 'is-nut': nutMode && index === 0 }"
    />

    <line
      v-for="(x, index) in xs"
      :key="`string-${index}`"
      :x1="x"
      :x2="x"
      :y1="TOP"
      :y2="TOP + rows * ROW"
      class="chord-diagram__string"
    />

    <text
      v-if="!nutMode"
      :x="11"
      :y="TOP + ROW / 2 + 4"
      class="chord-diagram__position"
    >
      {{ startFret }}
    </text>

    <template v-for="(marker, index) in markers" :key="`marker-${index}`">
      <circle
        v-if="marker.kind === 'open'"
        :cx="marker.x"
        :cy="marker.y"
        r="4.5"
        class="chord-diagram__open"
      />
      <g v-else-if="marker.kind === 'muted'" class="chord-diagram__muted">
        <line
          :x1="marker.x - 4"
          :x2="marker.x + 4"
          :y1="marker.y - 4"
          :y2="marker.y + 4"
        />
        <line
          :x1="marker.x + 4"
          :x2="marker.x - 4"
          :y1="marker.y - 4"
          :y2="marker.y + 4"
        />
      </g>
      <g v-else>
        <circle
          :cx="marker.x"
          :cy="marker.y"
          r="9"
          class="chord-diagram__dot"
          :style="{ fill: marker.color }"
        />
        <text
          v-if="marker.finger !== null"
          :x="marker.x"
          :y="marker.y + 4"
          class="chord-diagram__finger"
        >
          {{ marker.finger }}
        </text>
      </g>
    </template>
  </svg>
</template>

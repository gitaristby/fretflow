// Public generated-track catalog: the random sample size and the tempo bands
// offered by the filter. The backend accepts arbitrary inclusive bounds; these
// presets only keep the UI to a few readable choices.

export const CATALOG_PAGE_SIZE = 20;

export interface TempoBand {
  /** Locale key suffix under `catalog.tempo`. */
  id: "slow" | "moderate" | "brisk" | "fast";
  min: number;
  max: number;
}

export const TEMPO_BANDS: readonly TempoBand[] = [
  { id: "slow", min: 20, max: 79 },
  { id: "moderate", min: 80, max: 99 },
  { id: "brisk", min: 100, max: 119 },
  { id: "fast", min: 120, max: 300 },
];

export function tempoBandById(id: string | null | undefined): TempoBand | null {
  return TEMPO_BANDS.find((band) => band.id === id) ?? null;
}

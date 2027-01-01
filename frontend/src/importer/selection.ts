// Voice selection of the import page: what goes into the library file and
// which single voice the practice page shows on the fretboard.
//
// Pure functions only: the view owns the reactive state and the backend
// re-validates the submitted snapshot against the real voices of the file.

export interface SelectableVoice {
  id: string;
  isDrums: boolean;
  notes?: readonly unknown[];
}

export type ImporterSelection = {
  include: string[];
  display: string | null;
};

export type SelectionError =
  | "empty"
  | "noMelodic"
  | "displayMissing"
  | "displayNotIncluded"
  | "displayDrums";

function knownVoices<T extends SelectableVoice>(voices: readonly T[]): T[] {
  return Array.isArray(voices) ? voices.filter((voice) => voice && voice.id) : [];
}

export function createDefaultSelection<T extends SelectableVoice>(
  voices: readonly T[],
): ImporterSelection {
  const all = knownVoices(voices);
  return {
    include: all.map((voice) => voice.id),
    display: all.find((voice) => !voice.isDrums)?.id ?? null,
  };
}

/**
 * User checked or unchecked one voice. The fretboard voice is kept valid when
 * possible, but an intentionally empty or drum-only selection is preserved so
 * the view can explain why importing is blocked.
 */
export function changeInclude<T extends SelectableVoice>(
  voices: readonly T[],
  selection: ImporterSelection | null | undefined,
  id: string,
  included: boolean,
): ImporterSelection {
  const all = knownVoices(voices);
  const includedIds = new Set(selection?.include ?? []);

  if (included) {
    includedIds.add(id);
  } else {
    includedIds.delete(id);
  }

  const include = all
    .filter((voice) => includedIds.has(voice.id))
    .map((voice) => voice.id);
  let display = selection?.display ?? null;

  const displayVoice = all.find((voice) => voice.id === display);
  const displayIsUsable = Boolean(
    displayVoice && !displayVoice.isDrums && display !== null && includedIds.has(display),
  );
  if (!displayIsUsable) {
    const fallback = all.find(
      (voice) => includedIds.has(voice.id) && !voice.isDrums,
    );
    if (fallback) {
      display = fallback.id;
    }
  }

  return { include, display };
}

export function selectDisplay<T extends SelectableVoice>(
  voices: readonly T[],
  selection: ImporterSelection | null | undefined,
  id: string,
): ImporterSelection {
  const voice = knownVoices(voices).find((item) => item.id === id);
  if (!voice || voice.isDrums || !(selection?.include ?? []).includes(id)) {
    return {
      include: [...(selection?.include ?? [])],
      display: selection?.display ?? null,
    };
  }
  return { include: [...(selection?.include ?? [])], display: id };
}

export function getSelectionError<T extends SelectableVoice>(
  voices: readonly T[],
  selection: ImporterSelection | null | undefined,
): SelectionError | null {
  const all = knownVoices(voices);
  const include = new Set(selection?.include ?? []);

  if (include.size === 0) {
    return "empty";
  }

  const includedVoices = all.filter((voice) => include.has(voice.id));
  if (includedVoices.length === 0) {
    return "empty";
  }
  if (!includedVoices.some((voice) => !voice.isDrums)) {
    return "noMelodic";
  }

  if (!selection?.display) {
    return "displayMissing";
  }
  if (!include.has(selection.display)) {
    return "displayNotIncluded";
  }

  const displayVoice = all.find((voice) => voice.id === selection.display);
  if (!displayVoice) {
    return "displayMissing";
  }
  if (displayVoice.isDrums) {
    return "displayDrums";
  }
  if (!displayVoice.notes?.length) {
    return "displayMissing";
  }

  return null;
}

/**
 * Normalizes a snapshot: unknown ids are dropped, an empty include falls back
 * to every voice, and an unusable display falls back to the first included
 * melodic voice.
 */
export function normalizeSelection<T extends SelectableVoice>(
  voices: readonly T[],
  snapshot: Partial<ImporterSelection> | null | undefined,
): ImporterSelection {
  const all = knownVoices(voices);
  const knownIds = new Set(all.map((voice) => voice.id));
  const requested = Array.isArray(snapshot?.include) ? snapshot.include : [];
  const requestedIds = new Set(requested.filter((id) => knownIds.has(id)));

  let include = all
    .filter((voice) => requestedIds.has(voice.id))
    .map((voice) => voice.id);
  if (include.length === 0) {
    include = createDefaultSelection(all).include;
  }

  const includedIds = new Set(include);
  let display =
    typeof snapshot?.display === "string" ? snapshot.display : null;
  const displayVoice = all.find((voice) => voice.id === display);
  const displayIsUsable = Boolean(
    displayVoice &&
      !displayVoice.isDrums &&
      display !== null &&
      includedIds.has(display),
  );

  if (!displayIsUsable) {
    display =
      all.find((voice) => includedIds.has(voice.id) && !voice.isDrums)?.id ??
      all.find((voice) => !voice.isDrums)?.id ??
      null;
  }

  return { include, display };
}

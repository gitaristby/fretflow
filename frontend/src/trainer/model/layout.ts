// Guitar model: tuning, string/fret assignment and note names.
//
// The tuning, the frets and the costs of the local layout are fixed numbers,
// kept one to one with what the practice page sounded and read before. The hand
// positions and the fingers live in `fingers.ts`.

import { applyFingerings, fingerForFret } from "./fingers";
import type { Note } from "./score";

// The hand positions and the fingers live in `fingers.ts`; both layouts here
// only decide string and fret.
export { applyFingerings, fingerForFret };

/**
 * Standard tuning, from the thickest (low E) to the thinnest (high E) string.
 * The index is the physical string (0 = 6th, low E). The screen order is
 * flipped by the page: the 1st string (high E) is drawn on top.
 */
export const TUNING = [
  { label: "E2", midi: 40, number: 6 },
  { label: "A2", midi: 45, number: 5 },
  { label: "D3", midi: 50, number: 4 },
  { label: "G3", midi: 55, number: 3 },
  { label: "B3", midi: 59, number: 2 },
  { label: "E4", midi: 64, number: 1 },
] as const;

/** Strings of the neck; the stage draws exactly this many. */
export const STRINGS = TUNING.length;

export const MAX_FRET = 22;

const ONSET_GROUP_EPSILON = 0.035;

// Cost of one note of the local layout: the distance from the hand position is
// what keeps a melody on one part of the neck, the fret number only breaks
// ties, and an open string costs the left hand nothing.
const MOVE_COST = 1.0;
const FRET_COST = 0.05;
const OPEN_BONUS = 0.8;

const NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];

/** Where a note is played: physical string (0 = low E) and fret. */
export interface NeckPosition {
  string: number;
  fret: number;
}

/** A note of the displayed part: the parsed note plus its place on the neck. */
export interface PositionedNote extends Note {
  lane: number;
  fret: number | null;
  finger: number;
  handBase?: number;
  fallback: boolean;
}

/**
 * Local string/fret layout, one onset at a time.
 *
 * This is deliberately *not* the reference layout. The hub computes that one
 * over the whole line (`GET /api/tracks/{id}/layout`) and this module only
 * draws it. `assignGuitar` is the fallback for the cases where there is no
 * answer to draw: an older hub, a failed or unusable response. It places each
 * note on the cheapest string near the hand position of the previous onset,
 * which is playable but approximate — nothing here has to be kept in step with
 * the server heuristic.
 */
export function assignGuitar(rawNotes: Note[], maxFret: number): PositionedNote[] {
  if (!rawNotes.length) return [];

  // Notes with the same start time belong to the same chord and must use
  // different strings.
  const sorted = [...rawNotes].sort((a, b) => a.time - b.time || b.midi - a.midi);
  const result: PositionedNote[] = [];
  let hand: number | null = null;
  let index = 0;

  while (index < sorted.length) {
    const onset = sorted[index].time;
    const group: Note[] = [];

    while (index < sorted.length && sorted[index].time - onset <= ONSET_GROUP_EPSILON) {
      group.push(sorted[index]);
      index += 1;
    }

    const used = new Set<number>();
    const frets: number[] = [];
    for (const note of group) {
      const position = nearestPosition(note, maxFret, used, hand);
      if (position) {
        used.add(position.string);
        if (position.fret > 0) frets.push(position.fret);
      }
      result.push(makeGuitarNote(note, position));
    }

    // The hand sits in the middle of the chord it just played.
    if (frets.length) hand = median(frets);
  }

  applyFingerings(result);
  return result;
}

/**
 * Cheapest place for one note: the string closest to the hand position, never
 * a string that is already taken by the chord. A pitch that only fits a taken
 * string keeps its note (the stage shows it, as the old fallback did).
 */
function nearestPosition(
  note: Note,
  maxFret: number,
  used: Set<number>,
  hand: number | null,
): NeckPosition | null {
  return (
    cheapestPosition(note, maxFret, used, hand) ??
    cheapestPosition(note, maxFret, new Set<number>(), hand)
  );
}

function cheapestPosition(
  note: Note,
  maxFret: number,
  used: Set<number>,
  hand: number | null,
): NeckPosition | null {
  let best: NeckPosition | null = null;
  let bestCost = Infinity;

  for (let string = 0; string < TUNING.length; string += 1) {
    const fret = note.midi - TUNING[string].midi;
    if (fret < 0 || fret > maxFret || used.has(string)) continue;

    const move = hand === null || fret === 0 ? 0 : Math.abs(fret - hand);
    const cost = move * MOVE_COST + noteCost(fret);
    if (cost < bestCost) {
      bestCost = cost;
      best = { string, fret };
    }
  }

  return best;
}

function noteCost(fret: number): number {
  return fret * FRET_COST - (fret === 0 ? OPEN_BONUS : 0);
}

/** A note of the model: `lane` is the physical string, `fret` null when unplayable. */
export function makeGuitarNote(note: Note, position: NeckPosition | null): PositionedNote {
  if (!position) {
    return {
      ...note,
      lane: ((note.midi % TUNING.length) + TUNING.length) % TUNING.length,
      fret: null,
      finger: 0,
      fallback: true,
    };
  }

  return {
    ...note,
    lane: position.string,
    fret: position.fret,
    finger: fingerForFret(position.fret),
    handBase: 1,
    fallback: false,
  };
}

/** Scientific pitch name of a MIDI number, e.g. 60 → "C4". */
export function midiNoteName(midi: number): string {
  const octave = Math.floor(midi / 12) - 1;
  return `${NOTE_NAMES[((midi % 12) + 12) % 12]}${octave}`;
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  if (sorted.length % 2 === 1) return sorted[middle];
  return (sorted[middle - 1] + sorted[middle]) / 2;
}

/** Rounded number, used where the model stores seconds. */
export function round(value: number, decimals: number): number {
  const factor = 10 ** decimals;
  return Math.round(value * factor) / factor;
}

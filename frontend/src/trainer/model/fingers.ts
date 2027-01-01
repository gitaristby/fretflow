// Left-hand fingers on the fretboard: the hand position and the finger inside
// it; the numbers and the order of the computation are fixed.
//
// The string and the fret of a note come from the hub (`GET
// /api/tracks/{id}/layout`) or from the local fallback layout in `layout.ts`;
// both hand the notes over here. A finger cannot be read off the fret alone:
// fret 7 is the index in one position and the pinky in another, so the position
// has to be chosen first.
//
// A position is a block of consecutive onsets played without moving the whole
// hand — the fret under the index finger, stored as `handBase`. The blocks are a
// shortest path over the whole line: a block pays for every fret it cannot
// reach without moving and for leaving the previous position. A phrase that
// roams over four frets therefore keeps one hand placement, and a line that
// really walks up the neck is followed instead of being pinned to the first
// position of the song. Inside a block the finger follows from the fret number,
// so an ascending run climbs 1-2-3-4 instead of hanging on the pinky.

/** Fingers of the left hand; 0 means "no finger" (open string). */
export const FINGER_COUNT = 4;
/** Frets between the index and the pinky of one hand position. */
export const POSITION_SPAN = 3;

// Costs of the shortest path, relative to each other: reaching a fret outside
// the position is a mild discomfort, moving the whole hand is a real event, and
// every placement costs something of its own.
const MOVE_COST = 0.5; // per fret of hand movement between two blocks
const REACH_COST = 1.5; // per fret a note is played outside the position
const BLOCK_COST = 1.0; // per hand placement
// Tie-break: when two positions cost the same, the one that puts the middle of
// the phrase under the middle fingers wins. A five-fret phrase then reads
// 1-2-3-4 instead of 1-3-4-4.
const ANCHOR_BIAS = 0.1;
// A block never has to be longer than this: past it the path may place the same
// hand again for free, so the limit only bounds the search.
const MAX_BLOCK_ONSETS = 16;

// Notes closer than this start together: one chord, one attack.
const ONSET_EPSILON = 0.035;

/**
 * The fields `applyFingerings` reads and writes.
 *
 * A note without a neck position (the parts the fretboard does not show) is
 * never passed here: `lane` is what makes the finger meaningful.
 */
export interface FingerableNote {
  time: number;
  midi?: number;
  /** Physical string, 0 = low E. */
  lane: number;
  /** `null` for a pitch the neck cannot hold. */
  fret?: number | null;
  finger?: number;
  handBase?: number;
}

/** One attack of the part: the notes that sound together and its fretted ones. */
interface Onset {
  time: number;
  notes: FingerableNote[];
  fretted: FingerableNote[];
}

/** The last fretted note of a single-note onset, for the roll of a repeated fret. */
interface LastFinger {
  lane: number;
  fret: number;
  finger: number;
}

/**
 * Write `handBase` and `finger` into every note of the displayed part.
 *
 * Mutates and returns the given notes, so the caller may pass a server layout,
 * a local one or a raw chord. Open strings and notes the neck cannot hold get
 * finger 0: they need no left hand.
 */
export function applyFingerings<T extends FingerableNote>(notes: T[]): T[] {
  const onsets = groupOnsets(notes);
  if (!onsets.length) return notes;

  const anchors = anchorsOf(onsets);
  let previous: LastFinger | null = null;

  for (let index = 0; index < onsets.length; index += 1) {
    const onset = onsets[index];
    const handBase = anchors[index];
    // A same-fret pair of strings can be rolled with two fingers, but only a
    // single melodic note can: a chord keeps one finger per fret (barre).
    const single = onset.fretted.length === 1 ? onset.fretted[0] : null;
    let last: LastFinger | null = null;

    for (const note of onset.notes) {
      note.handBase = handBase;
      if (!isFretted(note.fret)) {
        note.finger = 0;
        continue;
      }

      note.finger = rolledFinger(note, handBase, single ? previous : null);
      last = { lane: note.lane, fret: note.fret, finger: note.finger };
    }

    previous = single ? last : null;
  }

  return notes;
}

/** Finger of one fret, `handBase` is the fret under the index finger. */
export function fingerForFret(fret: number | null | undefined, handBase = 1): number {
  if (!isFretted(fret)) return 0;
  return Math.max(1, Math.min(FINGER_COUNT, fret - handBase + 1));
}

/** A fret a finger can press: a positive number. */
function isFretted(fret: number | null | undefined): fret is number {
  return typeof fret === "number" && Number.isFinite(fret) && fret > 0;
}

/**
 * Finger of one note. Repeating a fret on the same string keeps the finger (the
 * note is simply played again), but the same fret on the next string is rolled
 * to the neighbouring finger instead of holding a barre for one note.
 */
function rolledFinger(
  note: FingerableNote,
  handBase: number,
  previous: LastFinger | null,
): number {
  const finger = fingerForFret(note.fret, handBase);
  if (!previous || previous.fret !== note.fret) return finger;
  if (previous.lane === note.lane) return previous.finger;

  // Rolling towards the thinner string climbs the hand, towards the thicker one
  // it descends; past the last finger the position itself decides.
  const rolled = previous.finger + (note.lane > previous.lane ? 1 : -1);
  return rolled >= 1 && rolled <= FINGER_COUNT ? rolled : finger;
}

/** Onsets of the part in time order; `fretted` is the notes a finger presses. */
function groupOnsets(notes: FingerableNote[]): Onset[] {
  const sorted = [...notes].sort(
    (a, b) => a.time - b.time || (b.midi || 0) - (a.midi || 0),
  );
  const onsets: Onset[] = [];
  let current: Onset | null = null;

  for (const note of sorted) {
    if (!current || note.time - current.time > ONSET_EPSILON) {
      current = { time: note.time, notes: [], fretted: [] };
      onsets.push(current);
    }
    current.notes.push(note);
    if (isFretted(note.fret)) current.fretted.push(note);
  }

  return onsets;
}

/**
 * Frets the hand may sit on, sorted. Every fret the part touches plus the ones
 * just below and above it: a position is a place under the hand, not a fret the
 * line happens to play — index on the eighth fret while the phrase is 7-9-10-11
 * is a normal way to play it.
 */
function fretCandidates(onsets: Onset[]): number[] {
  let lowest = Infinity;
  let highest = 0;
  for (const onset of onsets) {
    for (const note of onset.fretted) {
      lowest = Math.min(lowest, note.fret ?? 0);
      highest = Math.max(highest, note.fret ?? 0);
    }
  }
  if (!Number.isFinite(lowest)) return [];

  const frets: number[] = [];
  for (let fret = Math.max(1, lowest - 1); fret <= highest; fret += 1) {
    frets.push(fret);
  }
  return frets;
}

/** The hand position of every onset: the shortest path over the whole line. */
function anchorsOf(onsets: Onset[]): number[] {
  const frets = fretCandidates(onsets);
  const count = frets.length;
  if (!count) return onsets.map(() => 1);

  const rows = onsets.length + 1;
  const dp = new Float64Array(rows * count).fill(Infinity);
  const blockStart = new Int32Array(rows * count).fill(-1);
  const movedFrom = new Int32Array(rows * count).fill(-1);
  // dp[0] is the line before the first block: no hand yet, so any position is
  // free and the cheapest previous anchor is the chosen one.
  for (let a = 0; a < count; a += 1) dp[a] = 0;

  const best = new Float64Array(count);
  const arg = new Int32Array(count);
  const reach = new Float64Array(count);
  const histogram = new Float64Array(count);
  const slots = new Map(frets.map((fret, index) => [fret, index]));

  for (let from = 0; from < onsets.length; from += 1) {
    const row = from * count;
    cheapestPrevious(dp.subarray(row, row + count), frets, best, arg);
    reach.fill(0);
    histogram.fill(0);
    let lowest = Infinity;
    let highest = 0;
    const end = Math.min(from + MAX_BLOCK_ONSETS, onsets.length);

    for (let to = from + 1; to <= end; to += 1) {
      for (const note of onsets[to - 1].fretted) {
        const fret = note.fret ?? 0;
        const slot = slots.get(fret) ?? 0;
        histogram[slot] += 1;
        lowest = Math.min(lowest, fret);
        highest = Math.max(highest, fret);
        for (let a = 0; a < count; a += 1) {
          reach[a] += reachCost(fret, frets[a]);
        }
      }

      // Where the hand would rather sit. A phrase that fits the four fingers
      // keeps the index on its lowest fret, the usual reading of a position;
      // a wider one is centred, so that it reads 1-2-3-4 instead of 1-3-4-4.
      const centre =
        highest - lowest <= POSITION_SPAN
          ? lowest
          : medianFret(histogram, frets) - POSITION_SPAN / 2;
      const target = to * count;
      for (let a = 0; a < count; a += 1) {
        const cost =
          best[a] +
          BLOCK_COST +
          reach[a] * REACH_COST +
          Math.abs(frets[a] - centre) * ANCHOR_BIAS;
        if (cost < dp[target + a]) {
          dp[target + a] = cost;
          blockStart[target + a] = from;
          movedFrom[target + a] = arg[a];
        }
      }
    }
  }

  const anchors = new Array<number>(onsets.length).fill(1);
  let to = onsets.length;
  let a = 0;
  for (let index = 1; index < count; index += 1) {
    if (dp[to * count + index] < dp[to * count + a]) a = index;
  }

  while (to > 0) {
    const from = blockStart[to * count + a];
    if (from < 0) break;
    for (let index = from; index < to; index += 1) anchors[index] = frets[a];
    const previous = movedFrom[to * count + a];
    to = from;
    if (previous >= 0) a = previous;
  }

  return anchors;
}

/**
 * Cheapest way to enter every anchor from the ones of the previous row:
 * `best[a] = min(b, row[b] + |frets[a] - frets[b]| * MOVE_COST)`. Two sweeps
 * over the sorted frets answer the whole row in linear time; `arg` keeps the
 * anchor the cost came from, which the backtracking needs.
 */
function cheapestPrevious(
  row: Float64Array,
  frets: number[],
  best: Float64Array,
  arg: Int32Array,
): void {
  const count = row.length;
  for (let a = 0; a < count; a += 1) {
    best[a] = row[a];
    arg[a] = a;
  }
  for (let a = 1; a < count; a += 1) {
    const step = (frets[a] - frets[a - 1]) * MOVE_COST;
    if (best[a - 1] + step < best[a]) {
      best[a] = best[a - 1] + step;
      arg[a] = arg[a - 1];
    }
  }
  for (let a = count - 2; a >= 0; a -= 1) {
    const step = (frets[a + 1] - frets[a]) * MOVE_COST;
    if (best[a + 1] + step < best[a]) {
      best[a] = best[a + 1] + step;
      arg[a] = arg[a + 1];
    }
  }
}

/** Fret in the middle of a block, read off its histogram of frets. */
function medianFret(histogram: Float64Array, frets: number[]): number {
  let total = 0;
  for (let index = 0; index < histogram.length; index += 1) total += histogram[index];

  const middle = total / 2;
  let seen = 0;
  for (let index = 0; index < histogram.length; index += 1) {
    seen += histogram[index];
    if (seen >= middle) return frets[index];
  }
  return frets[0];
}

/** Frets a note lies outside the four-fret window of a position. */
function reachCost(fret: number, anchor: number): number {
  if (fret < anchor) return anchor - fret;
  if (fret > anchor + POSITION_SPAN) return fret - anchor - POSITION_SPAN;
  return 0;
}

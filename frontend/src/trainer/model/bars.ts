// Bar arithmetic for the bar ruler and the bar-range loop: no DOM, no shared
// state and no localized text either — `barLabel` returns the numbers the page
// formats with its locale (`practice.bars…`).

/**
 * The song duration carries a short release tail after the last note. The grid
 * counts only the musical content (`contentDuration`), so a tail that crosses
 * a bar line does not add a trailing empty bar; this epsilon only absorbs
 * rounding when a note ends exactly on a bar line.
 */
export const END_EPSILON = 1e-3; // seconds

/** Bars of the piece: a 4/4 bar is 4 beats, a 3/4 bar is 3. */
export interface BarGrid {
  beatsPerBar: number;
  barSeconds: number;
  barCount: number;
}

/** What a bar cell says: its number and whether the piece ends inside it. */
export interface BarDescription {
  /** 1-based bar number, as the ruler shows it. */
  number: number;
  incomplete: boolean;
}

/** The song fields the grid reads; `Song` satisfies this. */
export interface BarSong {
  timeSignature?: number[];
  bpm?: number;
  contentDuration?: number;
  duration?: number;
}

export function computeBars(song: BarSong | null | undefined): BarGrid {
  const [numerator = 4, denominator = 4] = song?.timeSignature || [];
  const beatsPerBar = (numerator * 4) / denominator;
  const barSeconds = (60 / (song?.bpm || 120)) * beatsPerBar;
  const contentEnd = song?.contentDuration ?? song?.duration ?? 0;
  const barCount = Math.max(1, Math.ceil((contentEnd - END_EPSILON) / barSeconds));

  return { beatsPerBar, barSeconds, barCount };
}

/** 0-based bar index for a song time, clamped to the bar grid. */
export function barAtTime(barSeconds: number, barCount: number, time: number): number {
  if (!Number.isFinite(time) || barSeconds <= 0 || barCount <= 0) return 0;
  return Math.max(0, Math.min(barCount - 1, Math.floor(time / barSeconds)));
}

/**
 * The bar a cell stands for, e.g. 18 / incomplete for a last bar the piece does
 * not fill. The page turns it into "Такт 18 (неполный)" / "Bar 18 (incomplete)".
 */
export function barLabel(
  index: number,
  barSeconds: number,
  duration: number,
): BarDescription {
  const barEnd = (index + 1) * barSeconds;
  const incomplete = barEnd > duration + 1e-6;

  return { number: index + 1, incomplete };
}

// Bar arithmetic of the repeat: the A–B range, its time bounds and the bar
// under the playhead. The DOM, the ruler cells and the localized text are
// removed: the page keeps the
// cells and formats the range with its own locale (`practice.loop…`).
//
// The module is pure: the start bar of a range being picked is state of the
// page (task 03) and comes in and out as `pendingBar`, exactly like the
// transport's clock comes in as a number.

import { barAtTime } from "../model/bars";

/** Bars of a repeat, 0-based and inclusive, like the ruler. */
export interface BarRange {
  from: number;
  to: number;
}

/** Everything a repeat covers: the bars, if any, and their times. */
export interface LoopBounds {
  /** Selected bars; `null` means the whole song. */
  loopBars: BarRange | null;
  /** Inclusive start of the range, in seconds. */
  loopStart: number;
  /** Exclusive end of the range, in seconds. */
  loopEnd: number;
}

/** The bar grid fields a range needs; `computeBars` returns them. */
export interface BarGrid {
  barCount: number;
  barSeconds: number;
  /** Song duration, the upper bound of the last bar. */
  duration: number;
}

/** Result of a bar pick: the closed range, or the anchor still waiting. */
export interface BarPick {
  range: BarRange | null;
  /** Start bar to remember for the next pick, or `null` once it closed. */
  pendingBar: number | null;
}

/**
 * 0-based bar index clamped to the grid. Junk (a missing cell, `NaN`, a string)
 * becomes bar 0 instead of `NaN`, so a broken attribute can never reach the
 * arithmetic of the repeat.
 */
export function clampBar(index: unknown, barCount: number): number {
  const max = Math.max(0, Math.trunc(Number(barCount) || 0) - 1);
  const bar = Math.trunc(Number(index) || 0);
  return Math.max(0, Math.min(max, bar));
}

/**
 * Pick a bar for the A–B range. The first pick only remembers the anchor (a
 * range needs two bars); the second one closes it, in either direction, and the
 * same bar twice is a one-bar repeat. Plain click and shift-click both go
 * through here: the page decides which one to call.
 */
export function pickBarRange(
  index: unknown,
  pendingBar: number | null,
  barCount: number,
): BarPick {
  if (!barCount) return { range: null, pendingBar: null };

  const bar = clampBar(index, barCount);

  if (pendingBar === null) return { range: null, pendingBar: bar };

  // The anchor is clamped again: it may come from a stale grid after a reload.
  const anchor = clampBar(pendingBar, barCount);
  if (anchor === bar) return { range: { from: bar, to: bar }, pendingBar: null };

  return {
    range: {
      from: Math.min(anchor, bar),
      to: Math.max(anchor, bar),
    },
    pendingBar: null,
  };
}

/**
 * Select bars `[from, to]` (0-based, inclusive) and return their time bounds.
 * The order of the pair does not matter, both ends are clamped to the grid and
 * the end of the last bar never passes the song duration.
 */
export function applyLoopBars(
  from: unknown,
  to: unknown,
  grid: BarGrid,
): LoopBounds | null {
  if (!grid.barCount || !(grid.barSeconds > 0)) return null;

  const a = clampBar(from, grid.barCount);
  const b = clampBar(to, grid.barCount);
  const start = Math.min(a, b);
  const end = Math.max(a, b);

  return {
    loopBars: { from: start, to: end },
    loopStart: start * grid.barSeconds,
    loopEnd: Math.min(grid.duration, (end + 1) * grid.barSeconds),
  };
}

/** Drop the selection: the repeat covers the whole song. */
export function applyWholeSongLoop(duration: number): LoopBounds {
  return {
    loopBars: null,
    loopStart: 0,
    loopEnd: Math.max(0, Number(duration) || 0),
  };
}

/**
 * Numbers of the selected bars, 1-based as the ruler shows them.
 *
 * `null` means "the whole song": the page turns it into
 * `practice.loop.wholeSong`, a single bar into `practice.loop.singleBar` and
 * anything else into `practice.loop.range`.
 */
export function loopRangeLabel(
  bars: BarRange | null,
): { first: number; last: number } | null {
  if (!bars) return null;
  return { first: bars.from + 1, last: bars.to + 1 };
}

/** Bar under the playhead; the ruler highlights it and scrolls to it. */
export function activeBarAt(
  barSeconds: number,
  barCount: number,
  time: number,
): number {
  return barAtTime(barSeconds, barCount, time);
}

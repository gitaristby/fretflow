// Environment of every test: the browser APIs the hub assumes but that must not
// run behind the assertions.
//
// `happy-dom` provides the DOM, `localStorage` and `requestAnimationFrame`. The
// player schedules a frame on start and re-schedules it on every tick, so the
// tests replace both frame functions with a counter: the loop never runs, and a
// test observes the state the store set instead of a moving playhead.

import { afterEach, beforeEach, vi } from "vitest";

let nextFrame = 0;

function stubAnimationFrames(): void {
  nextFrame = 0;
  vi.stubGlobal("requestAnimationFrame", () => ++nextFrame);
  vi.stubGlobal("cancelAnimationFrame", () => undefined);
}

beforeEach(() => {
  stubAnimationFrames();
});

afterEach(() => {
  // A stub left behind by one test (fetch, storage) must not reach the next one.
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  localStorage.clear();
});

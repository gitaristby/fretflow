// The page-wide sound registry: whoever claims the sound silences the rest.
//
// The registry is plain module state with no engine behind it, so the tests use
// counters: the only thing worth asserting is *which* handlers ran.

import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  claimSound,
  registerSoundSource,
  unregisterSoundSource,
} from "@/audio/exclusive";

// Module state outlives a test: every registration is dropped by `unregister`,
// which doubles as the check that forgetting a source really removes it.
function source(id: string): ReturnType<typeof vi.fn> {
  const stop = vi.fn();
  registerSoundSource(id, stop);
  return stop;
}

beforeEach(() => {
  unregisterSoundSource("one");
  unregisterSoundSource("two");
});

describe("claimSound", () => {
  it("stops every other source and leaves the claimant playing", () => {
    const one = source("one");
    const two = source("two");

    claimSound("two");

    expect(one).toHaveBeenCalledTimes(1);
    expect(two).not.toHaveBeenCalled();
  });

  it("is safe with nothing to stop", () => {
    expect(() => claimSound("one")).not.toThrow();
  });

  it("does not claim a forgotten source", () => {
    const one = source("one");
    unregisterSoundSource("one");

    claimSound("two");

    expect(one).not.toHaveBeenCalled();
  });

  it("survives a handler that drops another source while we walk", () => {
    source("two");
    const one = vi.fn(() => unregisterSoundSource("two"));
    // A stop handler may dispose an engine, and a dispose unregisters: the walk
    // must not break on a map that shrank under it.
    registerSoundSource("one", one);

    expect(() => claimSound("three")).not.toThrow();
    expect(one).toHaveBeenCalledTimes(1);
  });
});

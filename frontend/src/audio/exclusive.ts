// One sound per page.
//
// A page can own more than one listening engine: the catalog player
// (`stores/player.ts`) and a track view share the page. Each has its own
// `AudioContext`, so nothing in the synth stops the other one — two engines
// play at once unless the page says who owns the sound. This registry is that sentence: a source registers how
// to stop itself and claims the sound before it starts, and every other
// registered source is silenced right then.
//
// The rule is deliberately not a mixer: the last claim wins and there is no
// queue to restore. Pages that own their viewport entirely (the practice
// trainer in `App.vue`) stop the player by hand instead — there is no engine
// here to register.

/** How a source silences itself; it must also update its own state. */
export type SoundStop = () => void;

const sources = new Map<string, SoundStop>();

/** Registers (or replaces) the stop handler of `id`. */
export function registerSoundSource(id: string, stop: SoundStop): void {
  sources.set(id, stop);
}

/**
 * Forgets `id`.
 *
 * A disposed engine must not be claimed: its handler would touch an
 * `AudioContext` that is already closed.
 */
export function unregisterSoundSource(id: string): void {
  sources.delete(id);
}

/** Takes the sound: every source except `id` stops right now. */
export function claimSound(id: string): void {
  // A copy, because a stop handler may unregister itself while we walk.
  for (const [owner, stop] of [...sources]) {
    if (owner !== id) stop();
  }
}

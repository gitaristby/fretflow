import { reactive } from "vue";

// Tracks taken into the library during this page session. The card owns the
// "take" button, and the practice info card is destroyed on close, so the fact
// has to outlive a single card instance. Reset on reload: the API answers a
// repeated take with the existing track (`200`), so a stale button is harmless.
const taken = reactive(new Set<string>());

export function isTaken(id: string): boolean {
  return taken.has(id);
}

export function markTaken(id: string): void {
  taken.add(id);
}

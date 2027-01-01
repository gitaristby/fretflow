// Session cache of guitar chord voicings (`GET /api/chords`).
//
// The practice page asks for every chord of the loaded song in one request and
// the popover later reads from this cache; a symbol the dictionary does not
// know is stored as `null`, while a failed request is remembered so the popover
// can offer a retry instead of showing "no voicings".

import { defineStore } from "pinia";
import { ref } from "vue";

import { api } from "@/api/client";
import type { ChordVoicing } from "@/api/types";

function isFret(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value));
}

/** Accept only a well-formed six-string voicing list from the wire. */
export function isChordVoicing(value: unknown): value is ChordVoicing {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    Array.isArray(record.frets) &&
    record.frets.length === 6 &&
    record.frets.every(isFret) &&
    Array.isArray(record.fingers) &&
    record.fingers.length === 6 &&
    record.fingers.every(isFret)
  );
}

function parseVoicings(raw: unknown): ChordVoicing[] | null {
  if (raw === undefined) return null;
  if (!Array.isArray(raw) || !raw.every(isChordVoicing)) {
    throw new Error("bad_chords");
  }
  return raw.length ? (raw as ChordVoicing[]) : null;
}

export const useChordStore = defineStore("chords", () => {
  /** Known symbols (`ChordVoicing[]`) or known-absent ones (`null`). */
  const entries = ref<Record<string, ChordVoicing[] | null>>({});
  const failed = ref<Record<string, boolean>>({});
  const pending = new Map<string, Promise<void>>();

  function voicingsFor(symbol: string): ChordVoicing[] | null | undefined {
    return entries.value[symbol];
  }

  function hasFailed(symbol: string): boolean {
    return failed.value[symbol] === true;
  }

  /**
   * Request the given symbols, skipping cached and already pending ones.
   * `retry` clears a previous failure for the symbols before asking again.
   */
  function load(symbols: string[], retry = false): Promise<void> {
    const unique = Array.from(
      new Set(
        symbols.filter(
          (symbol): symbol is string =>
            typeof symbol === "string" && symbol.length > 0,
        ),
      ),
    );
    const waits: Promise<void>[] = [];
    const missing: string[] = [];

    for (const symbol of unique) {
      if (symbol in entries.value) continue;
      const active = pending.get(symbol);
      if (active) {
        waits.push(active);
        continue;
      }
      if (failed.value[symbol] && !retry) continue;
      missing.push(symbol);
    }

    if (!missing.length) return Promise.all(waits).then(() => undefined);

    if (retry) {
      const nextFailed = { ...failed.value };
      for (const symbol of missing) delete nextFailed[symbol];
      failed.value = nextFailed;
    }

    const request = api
      .chords(missing)
      .then((data) => {
        const nextEntries = { ...entries.value };
        for (const symbol of missing) {
          const raw = Object.prototype.hasOwnProperty.call(data, symbol)
            ? data[symbol]
            : undefined;
          nextEntries[symbol] = parseVoicings(raw);
        }
        entries.value = nextEntries;
        const nextFailed = { ...failed.value };
        for (const symbol of missing) delete nextFailed[symbol];
        failed.value = nextFailed;
      })
      .catch(() => {
        const nextFailed = { ...failed.value };
        for (const symbol of missing) nextFailed[symbol] = true;
        failed.value = nextFailed;
      })
      .finally(() => {
        for (const symbol of missing) pending.delete(symbol);
      });

    for (const symbol of missing) pending.set(symbol, request);
    waits.push(request);
    return Promise.all(waits).then(() => undefined);
  }

  return { entries, failed, voicingsFor, hasFailed, load };
});

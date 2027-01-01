import { defineStore } from "pinia";
import { reactive, ref } from "vue";

import { api } from "@/api/client";
import type { GeneratedTrack, GeneratorParams, Track } from "@/api/types";
import { LIBRARY_PAGE_SIZE } from "@/constants/generator";

/** The two library tabs; each keeps its own page, so switching is cheap. */
export type LibraryScope = "mine" | "liked";

const SCOPES: LibraryScope[] = ["mine", "liked"];

export interface LibraryPage {
  items: Track[];
  total: number;
  offset: number;
  loading: boolean;
  /** A scope is fetched on its first visit and then kept for the session. */
  loaded: boolean;
}

function emptyPage(): LibraryPage {
  return { items: [], total: 0, offset: 0, loading: false, loaded: false };
}

export const useTracksStore = defineStore("tracks", () => {
  const current = ref<GeneratedTrack | null>(null);
  // A separate page per scope: a tab remembers where it was, and the mine
  // pagination cannot leak into the liked one.
  const pages = reactive<Record<LibraryScope, LibraryPage>>({
    mine: emptyPage(),
    liked: emptyPage(),
  });
  const limit = ref(LIBRARY_PAGE_SIZE);
  const generating = ref(false);

  async function generate(
    params: GeneratorParams,
  ): Promise<{ track: GeneratedTrack; created: boolean }> {
    generating.value = true;
    try {
      const result = await api.generate(params);
      current.value = result.track;
      return result;
    } finally {
      generating.value = false;
    }
  }

  async function load(
    scope: LibraryScope,
    nextOffset = 0,
  ): Promise<void> {
    const page = pages[scope];
    page.loading = true;
    try {
      const result =
        scope === "liked"
          ? await api.liked(limit.value, Math.max(0, nextOffset))
          : await api.mine(limit.value, Math.max(0, nextOffset));
      page.items = result.items;
      page.total = result.total;
      page.offset = result.offset;
      page.loaded = true;
    } finally {
      page.loading = false;
    }
  }

  // A track can be visible in both tabs (own and liked), so both lists follow
  // a rename.
  async function rename(id: string, title: string): Promise<Track> {
    const updated = await api.rename(id, title);
    for (const scope of SCOPES) {
      pages[scope].items = pages[scope].items.map((item) =>
        item.id === id ? updated : item,
      );
    }
    if (current.value?.id === id && updated.kind === "generated") {
      current.value = updated;
    }
    return updated;
  }

  /**
   * Move the preview result into the library. The backend keeps the same row,
   * so `current` is replaced by its saved form and the cached library pages are
   * dropped: the list they hold does not contain it yet.
   */
  async function save(id: string): Promise<GeneratedTrack> {
    const updated = await api.save(id);
    if (current.value?.id === id) current.value = updated;
    clearPages();
    return updated;
  }

  async function remove(id: string): Promise<void> {
    await api.remove(id);
    for (const scope of SCOPES) {
      const page = pages[scope];
      if (!page.items.some((item) => item.id === id)) continue;
      page.items = page.items.filter((item) => item.id !== id);
      page.total = Math.max(0, page.total - 1);
    }
    if (current.value?.id === id) current.value = null;
  }

  /**
   * Apply a like toggle to whichever lists hold the track. An unliked track
   * stays on the liked page: pulling the row away would hide the melody the
   * user might want to like back, and the server drops it on the next load.
   */
  function applyLike(id: string, count: number, liked: boolean): void {
    if (current.value?.id === id) {
      current.value = { ...current.value, likes_count: count, liked };
    }
    for (const scope of SCOPES) {
      const page = pages[scope];
      if (!page.items.some((item) => item.id === id)) continue;
      page.items = page.items.map((item) =>
        item.id === id ? { ...item, likes_count: count, liked } : item,
      );
    }
  }

  // The generator shows `current` as its result; dropping it on every visit keeps
  // a previous generation from posing as the answer to the fresh random form.
  function clearCurrent(): void {
    current.value = null;
  }

  /** Drop both library pages; `current` and the generator stay untouched. */
  function clearPages(): void {
    for (const scope of SCOPES) {
      Object.assign(pages[scope], emptyPage());
    }
  }

  function reset(): void {
    current.value = null;
    clearPages();
  }

  return {
    current,
    pages,
    limit,
    generating,
    generate,
    load,
    clearPages,
    clearCurrent,
    rename,
    save,
    remove,
    applyLike,
    reset,
  };
});

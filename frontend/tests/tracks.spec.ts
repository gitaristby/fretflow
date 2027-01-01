// The track store: a like, a rename and a delete must reach both the library
// pages (mine and liked) and the `current` track the generator shows as its
// result.
//
// Only the API client is mocked: the store is the thing under test, not the
// HTTP layer (that one is covered by the backend tests).

import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { generated, imported } from "./fixtures";

const api = vi.hoisted(() => ({
  rename: vi.fn(),
  save: vi.fn(),
  remove: vi.fn(),
  mine: vi.fn(),
  liked: vi.fn(),
}));

vi.mock("@/api/client", () => ({ api }));

const { useTracksStore } = await import("@/stores/tracks");

beforeEach(() => {
  setActivePinia(createPinia());
  api.rename.mockReset();
  api.save.mockReset();
  api.remove.mockReset();
  api.mine.mockReset();
  api.liked.mockReset();
});

describe("useTracksStore", () => {
  it("`load` fills the page of the requested scope only", async () => {
    const store = useTracksStore();
    api.mine.mockResolvedValue({
      items: [generated({ id: "t-1" })],
      total: 1,
      limit: 12,
      offset: 0,
    });

    await store.load("mine");

    expect(api.mine).toHaveBeenCalledWith(12, 0);
    expect(api.liked).not.toHaveBeenCalled();
    expect(store.pages.mine.items.map((item) => item.id)).toEqual(["t-1"]);
    expect(store.pages.mine.total).toBe(1);
    expect(store.pages.mine.loaded).toBe(true);
    expect(store.pages.liked.items).toEqual([]);
  });

  it("`load` reads the liked scope through `api.liked`", async () => {
    const store = useTracksStore();
    api.liked.mockResolvedValue({
      items: [imported({ id: "t-2" })],
      total: 3,
      limit: 12,
      offset: 20,
    });

    await store.load("liked", 20);

    expect(api.liked).toHaveBeenCalledWith(12, 20);
    expect(api.mine).not.toHaveBeenCalled();
    expect(store.pages.liked.offset).toBe(20);
    expect(store.pages.liked.total).toBe(3);
  });

  it("`applyLike` updates both pages and the current track", () => {
    const store = useTracksStore();
    store.current = generated({ id: "t-1", likes_count: 1, liked: false });
    store.pages.mine.items = [
      generated({ id: "t-1", likes_count: 1, liked: false }),
      imported({ id: "t-2" }),
    ];
    store.pages.liked.items = [
      generated({ id: "t-1", likes_count: 1, liked: false }),
    ];

    store.applyLike("t-1", 2, true);

    expect(store.current?.likes_count).toBe(2);
    expect(store.current?.liked).toBe(true);
    expect(store.pages.mine.items[0]?.likes_count).toBe(2);
    expect(store.pages.mine.items[0]?.liked).toBe(true);
    expect(store.pages.liked.items[0]?.liked).toBe(true);
    // The other track keeps its own counters.
    expect(store.pages.mine.items[1]?.likes_count).toBe(0);
    expect(store.pages.mine.items[1]?.liked).toBe(false);
  });

  it("`applyLike` keeps an unliked row on the liked page", () => {
    const store = useTracksStore();
    store.pages.liked.items = [
      generated({ id: "t-1", likes_count: 1, liked: true }),
    ];
    store.pages.liked.total = 1;

    store.applyLike("t-1", 0, false);

    // The melody must stay findable, so the row survives until the next load.
    expect(store.pages.liked.items.map((item) => item.id)).toEqual(["t-1"]);
    expect(store.pages.liked.items[0]?.liked).toBe(false);
    expect(store.pages.liked.total).toBe(1);
  });

  it("`rename` replaces the row in both pages and in `current`", async () => {
    const store = useTracksStore();
    store.current = generated({ id: "t-1", title: "old" });
    store.pages.mine.items = [
      generated({ id: "t-1", title: "old" }),
      generated({ id: "t-2" }),
    ];
    store.pages.liked.items = [generated({ id: "t-1", title: "old" })];
    const renamed = generated({ id: "t-1", title: "new" });
    api.rename.mockResolvedValue(renamed);

    await expect(store.rename("t-1", "new")).resolves.toBe(renamed);

    expect(api.rename).toHaveBeenCalledWith("t-1", "new");
    expect(store.current?.title).toBe("new");
    expect(store.pages.mine.items[0]?.title).toBe("new");
    expect(store.pages.mine.items[1]?.title).toBe("A minor");
    expect(store.pages.liked.items[0]?.title).toBe("new");
  });

  it("`rename` of an imported track leaves `current` alone", async () => {
    const store = useTracksStore();
    store.current = generated({ id: "g-1", title: "kept" });
    const renamed = imported({ id: "t-2", title: "new" });
    store.pages.mine.items = [imported({ id: "t-2", title: "old" })];
    api.rename.mockResolvedValue(renamed);

    await store.rename("t-2", "new");

    // `current` is a generated track: an imported row cannot replace it.
    expect(store.current?.id).toBe("g-1");
    expect(store.current?.title).toBe("kept");
    expect(store.pages.mine.items[0]?.title).toBe("new");
  });

  it("`save` replaces `current` and forgets the cached pages", async () => {
    const store = useTracksStore();
    store.current = generated({ id: "t-1", saved: false });
    store.pages.mine.items = [generated({ id: "t-2" })];
    store.pages.mine.loaded = true;
    const saved = generated({ id: "t-1", saved: true });
    api.save.mockResolvedValue(saved);

    await expect(store.save("t-1")).resolves.toBe(saved);

    expect(api.save).toHaveBeenCalledWith("t-1");
    expect(store.current?.saved).toBe(true);
    // The library must re-read: a preview was never on the cached pages.
    expect(store.pages.mine.items).toEqual([]);
    expect(store.pages.mine.loaded).toBe(false);
  });

  it("`save` of another track keeps `current`", async () => {
    const store = useTracksStore();
    store.current = generated({ id: "t-1", saved: false });
    api.save.mockResolvedValue(generated({ id: "t-2", saved: true }));

    await store.save("t-2");

    expect(store.current?.id).toBe("t-1");
    expect(store.current?.saved).toBe(false);
  });

  it("`remove` drops the row from both pages and clears `current`", async () => {
    const store = useTracksStore();
    store.pages.mine.items = [
      generated({ id: "t-1" }),
      imported({ id: "t-2" }),
    ];
    store.pages.mine.total = 2;
    store.pages.liked.items = [generated({ id: "t-1" })];
    store.pages.liked.total = 1;
    store.current = generated({ id: "t-1" });
    api.remove.mockResolvedValue(undefined);

    await store.remove("t-1");

    expect(api.remove).toHaveBeenCalledWith("t-1");
    expect(store.pages.mine.items.map((item) => item.id)).toEqual(["t-2"]);
    expect(store.pages.mine.total).toBe(1);
    expect(store.pages.liked.items).toEqual([]);
    expect(store.pages.liked.total).toBe(0);
    expect(store.current).toBeNull();
  });

  it("`remove` of another track keeps `current`", async () => {
    const store = useTracksStore();
    store.current = generated({ id: "t-1" });
    store.pages.mine.items = [
      generated({ id: "t-1" }),
      imported({ id: "t-2" }),
    ];
    store.pages.mine.total = 2;
    api.remove.mockResolvedValue(undefined);

    await store.remove("t-2");

    expect(store.current?.id).toBe("t-1");
    expect(store.pages.mine.total).toBe(1);
  });

  it("`clearPages` forgets both lists but keeps `current`", () => {
    const store = useTracksStore();
    store.current = generated({ id: "t-1" });
    store.pages.mine.items = [generated({ id: "t-1" })];
    store.pages.liked.items = [generated({ id: "t-2" })];
    store.pages.liked.loaded = true;

    store.clearPages();

    expect(store.pages.mine.items).toEqual([]);
    expect(store.pages.liked.items).toEqual([]);
    expect(store.pages.liked.loaded).toBe(false);
    expect(store.current?.id).toBe("t-1");
  });
});

// The catalog table: client-side sorting of a random sample.
//
// The backend hands out at most `CATALOG_PAGE_SIZE` tracks in no particular
// order, so the header buttons sort what is already on the page. Imported
// tracks carry no generator parameters and must stay findable: they sink to the
// bottom of every sorted column.

import { mount, type VueWrapper } from "@vue/test-utils";
import { createPinia } from "pinia";
import { createMemoryHistory, createRouter } from "vue-router";
import { beforeEach, describe, expect, it } from "vitest";

import type { Track } from "@/api/types";
import TrackInfoPopover from "@/components/TrackInfoPopover.vue";
import TrackTable from "@/components/TrackTable.vue";
import { i18n } from "@/locales";

import { generated, imported } from "./fixtures";

const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: "/", name: "home", component: { template: "<div />" } },
    { path: "/login", name: "login", component: { template: "<div />" } },
    {
      path: "/practice/:id",
      name: "practice",
      component: { template: "<div />" },
    },
  ],
});

const items: Track[] = [
  generated({ id: "slow", title: "Slow one", bpm: 72, strings: 5 }),
  generated({ id: "fast", title: "Fast one", bpm: 140, strings: 2 }),
  imported({ id: "upload", title: "Uploaded" }),
  generated({ id: "mid", title: "Middle one", bpm: 96, strings: 3 }),
];

let wrapper: VueWrapper | null = null;

beforeEach(async () => {
  await router.push("/");
  await router.isReady();
  i18n.global.locale.value = "ru";
});

function mountTable(
  rows: Track[] = items,
  props: Record<string, unknown> = {},
): VueWrapper {
  wrapper = mount(TrackTable, {
    props: { items: rows, ...props },
    global: { plugins: [i18n, router, createPinia()] },
  });
  return wrapper;
}

function titles(view: VueWrapper): string[] {
  return view
    .findAll("tbody .track-table__title")
    .map((cell) => cell.text());
}

/** Header buttons in column order: key, mode, bpm, strings. */
function sortButton(view: VueWrapper, index: number) {
  return view.findAll("thead button")[index];
}

describe("TrackTable", () => {
  it("keeps the sample order until a column is clicked", () => {
    expect(titles(mountTable())).toEqual([
      "Slow one",
      "Fast one",
      "Uploaded",
      "Middle one",
    ]);
  });

  it("sorts by tempo and flips the direction on the second click", async () => {
    const view = mountTable();
    const bpm = sortButton(view, 2);

    await bpm.trigger("click");
    expect(titles(view)).toEqual([
      "Slow one",
      "Uploaded",
      "Middle one",
      "Fast one",
    ]);
    expect(bpm.element.closest("th")?.getAttribute("aria-sort")).toBe(
      "ascending",
    );

    await bpm.trigger("click");
    expect(titles(view)).toEqual([
      "Fast one",
      "Middle one",
      "Uploaded",
      "Slow one",
    ]);
    expect(bpm.element.closest("th")?.getAttribute("aria-sort")).toBe(
      "descending",
    );
  });

  it("keeps imported tracks at the bottom of a parameter sort", async () => {
    const view = mountTable();
    const strings = sortButton(view, 3);

    await strings.trigger("click");
    expect(titles(view)).toEqual([
      "Fast one",
      "Middle one",
      "Slow one",
      "Uploaded",
    ]);

    await strings.trigger("click");
    expect(titles(view)).toEqual([
      "Slow one",
      "Middle one",
      "Fast one",
      "Uploaded",
    ]);
  });

  it("forwards the like from the info panel to the page", () => {
    const view = mountTable();
    const row = view.findAll("tbody tr")[0];

    row.findComponent(TrackInfoPopover).vm.$emit("like", "slow", 4, true);

    expect(view.emitted("like")).toEqual([["slow", 4, true]]);
  });

  // The catalog hides rename/delete; the library is an owner context and must
  // get them in the info panel, exactly like the old row list had them.
  it("hands the owner actions to the info panel and forwards them", () => {
    const panel = (view: VueWrapper) =>
      view.findAll("tbody tr")[0].findComponent(TrackInfoPopover);

    expect(panel(mountTable()).props("showOwnerActions")).toBe(false);

    const view = mountTable(items, { ownerActions: true });
    expect(panel(view).props("showOwnerActions")).toBe(true);

    panel(view).vm.$emit("rename", "slow", "Renamed");
    panel(view).vm.$emit("remove", "slow");

    expect(view.emitted("rename")).toEqual([["slow", "Renamed"]]);
    expect(view.emitted("remove")).toEqual([["slow"]]);
  });

  it("links the title to the practice page when asked", () => {
    expect(mountTable().find("tbody .track-table__title--link").exists()).toBe(
      false,
    );

    const view = mountTable(items, { linkTitle: true });
    const link = view.findAll("tbody .track-table__title--link");

    expect(link).toHaveLength(items.length);
    expect(link[0].attributes("href")).toBe("/practice/slow");
    expect(link[0].text()).toBe("Slow one");
  });
});

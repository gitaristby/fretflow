// The hidden parameters of a generated track card: the extra instruments chip
// is last, starts as a counter, expands into one instrument per line, is
// localized, absent when the list is empty, and collapses a duplicate into one
// label with its copy count.

import { mount, type VueWrapper } from "@vue/test-utils";
import { createPinia } from "pinia";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import TrackCard from "@/components/TrackCard.vue";
import { i18n } from "@/locales";

import { generated } from "./fixtures";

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
    {
      path: "/generator",
      name: "generator",
      component: { template: "<div />" },
    },
    {
      path: "/u/:username",
      name: "profile",
      component: { template: "<div />" },
    },
  ],
});

let wrapper: VueWrapper | null = null;

beforeEach(async () => {
  await router.push("/");
  await router.isReady();
  i18n.global.locale.value = "ru";
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
});

function mountCard(track = generated()): VueWrapper {
  wrapper = mount(TrackCard, {
    props: { track },
    global: {
      plugins: [i18n, router, createPinia()],
      stubs: {
        LikeButton: true,
        MidiPlayer: true,
        DownloadMenu: true,
      },
    },
  });
  return wrapper;
}

async function openParams(view: VueWrapper): Promise<string[]> {
  await view.get(".track__params-toggle").trigger("click");
  return view.findAll(".chips")[1]!.findAll(".chip").map((chip) => chip.text());
}

describe("TrackCard extra instruments chip", () => {
  it("shows a counter first and expands into one instrument per line", async () => {
    const view = mountCard(
      generated({
        extra_instruments: ["nylon_guitar", "nylon_guitar", "flute"],
      }),
    );

    const chips = await openParams(view);
    expect(chips.at(-1)).toBe("Доп. инструменты: 3");

    const button = view.get(".chip--extra");
    expect(button.attributes("aria-expanded")).toBe("false");
    await button.trigger("click");
    expect(button.attributes("aria-expanded")).toBe("true");
    expect(button.text()).toContain("Доп. инструменты");
    expect(
      button.findAll(".extra-instruments__line").map((line) => line.text()),
    ).toEqual(["Гитара нейлон ×2", "Флейта"]);

    await button.trigger("click");
    expect(button.attributes("aria-expanded")).toBe("false");
    expect(button.text()).toBe("Доп. инструменты: 3");
  });

  it("is localized in English", async () => {
    i18n.global.locale.value = "en";
    const view = mountCard(
      generated({ extra_instruments: ["clean_guitar", "trumpet"] }),
    );

    const chips = await openParams(view);
    expect(chips.at(-1)).toBe("Extra instruments: 2");

    await view.get(".chip--extra").trigger("click");
    expect(
      view
        .get(".chip--extra")
        .findAll(".extra-instruments__line")
        .map((line) => line.text()),
    ).toEqual(["Clean Guitar", "Trumpet"]);
  });

  it("is omitted when the track has no extra instruments", async () => {
    const view = mountCard(generated({ extra_instruments: [] }));

    const chips = await openParams(view);
    expect(view.find(".chip--extra").exists()).toBe(false);
    expect(chips).toHaveLength(3);
  });
});

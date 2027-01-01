// The download menu of a track card: both formats are one click away, and the
// menu never outlives the card state it belongs to (Escape, outside click,
// navigation).

import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createMemoryHistory, createRouter, type Router } from "vue-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import DownloadMenu from "@/components/DownloadMenu.vue";
import { i18n } from "@/locales";

const routes = [
  { path: "/", name: "home", component: { template: "<div />" } },
  { path: "/other", name: "other", component: { template: "<div />" } },
];

let router: Router;
let wrapper: VueWrapper | null = null;

beforeEach(async () => {
  router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/");
  await router.isReady();
  i18n.global.locale.value = "ru";
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
});

function mountMenu(): VueWrapper {
  wrapper = mount(DownloadMenu, {
    props: { trackId: "track-1" },
    attachTo: document.body,
    global: { plugins: [i18n, router] },
  });
  return wrapper;
}

async function openMenu(menu: VueWrapper): Promise<void> {
  await menu.get("button").trigger("click");
  await flushPromises();
}

/** A trigger sitting at `top`, `width` wide and 40px tall, at x = 100. */
function stubRect(trigger: HTMLElement, top: number, width = 120): void {
  trigger.getBoundingClientRect = () =>
    ({
      x: 100,
      y: top,
      left: 100,
      right: 100 + width,
      top,
      bottom: top + 40,
      width,
      height: 40,
      toJSON: () => ({}),
    }) as DOMRect;
}

describe("DownloadMenu", () => {
  it("starts closed and opens a menu with three download links", async () => {
    const menu = mountMenu();
    const trigger = menu.get("button");
    expect(trigger.attributes("aria-haspopup")).toBe("menu");
    expect(trigger.attributes("aria-expanded")).toBe("false");
    expect(menu.find("[role='menu']").exists()).toBe(false);

    await openMenu(menu);

    expect(trigger.attributes("aria-expanded")).toBe("true");
    const items = menu.findAll("[role='menuitem']");
    expect(items).toHaveLength(3);
    expect(items[0]?.attributes("href")).toBe("/api/tracks/track-1/midi/download");
    expect(items[1]?.attributes("href")).toBe("/api/tracks/track-1/gp");
    expect(items[2]?.attributes("href")).toBe("/api/tracks/track-1/musicxml");
    for (const item of items) {
      expect(item.attributes("download")).toBeDefined();
    }
  });

  it("closes on Escape and returns focus to the trigger", async () => {
    const menu = mountMenu();
    const trigger = menu.get("button");
    trigger.element.focus();
    await openMenu(menu);

    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await flushPromises();

    expect(menu.find("[role='menu']").exists()).toBe(false);
    expect(trigger.attributes("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(trigger.element);
  });

  it("closes on a click outside the menu", async () => {
    const menu = mountMenu();
    await openMenu(menu);

    document.dispatchEvent(new Event("pointerdown"));
    await flushPromises();

    expect(menu.find("[role='menu']").exists()).toBe(false);
  });

  // The list is `position: fixed`, so it needs viewport coordinates: an
  // absolute list was clipped by the scrolling info-panel of the library.
  it("places the fixed list against the trigger and follows the scroll", async () => {
    const menu = mountMenu();
    const trigger = menu.get("button").element as HTMLElement;
    stubRect(trigger, 300);
    await openMenu(menu);

    const style = () => (menu.get("[role='menu']").element as HTMLElement).style;
    expect(style().left).toBe("220px");
    expect(style().top).toBe("346px");
    expect(style().minWidth).toBe("120px");

    stubRect(trigger, 200);
    document.dispatchEvent(new Event("scroll"));
    await flushPromises();
    expect(style().top).toBe("246px");
  });

  it("measures the list at its final width on the first open", async () => {
    // Happy DOM has no layout: fake an `offsetWidth` that follows the inline
    // `min-width`, the way a browser sizes the list.
    const descriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "offsetWidth",
    );
    Object.defineProperty(HTMLElement.prototype, "offsetWidth", {
      configurable: true,
      get(this: HTMLElement) {
        return parseFloat(this.style.minWidth) || 120;
      },
    });
    try {
      const menu = mountMenu();
      stubRect(menu.get("button").element as HTMLElement, 300, 240);
      await openMenu(menu);

      const style = (menu.get("[role='menu']").element as HTMLElement).style;
      // A 240px list under a trigger whose right edge is at 340px starts at
      // 100px — flush with the button, not at its centre.
      expect(style.minWidth).toBe("240px");
      expect(style.left).toBe("100px");
    } finally {
      if (descriptor) {
        Object.defineProperty(
          HTMLElement.prototype,
          "offsetWidth",
          descriptor,
        );
      } else {
        delete (HTMLElement.prototype as unknown as Record<string, unknown>)
          .offsetWidth;
      }
    }
  });

  it("opens upwards when there is no room below", async () => {
    const menu = mountMenu();
    const trigger = menu.get("button").element as HTMLElement;
    const top = window.innerHeight - 20;
    stubRect(trigger, top);
    await openMenu(menu);

    const style = (menu.get("[role='menu']").element as HTMLElement).style;
    expect(style.top).toBe(`${top - 6}px`);
  });

  it("closes when the route changes", async () => {
    const menu = mountMenu();
    await openMenu(menu);

    await router.push("/other");
    await flushPromises();

    expect(menu.find("[role='menu']").exists()).toBe(false);
  });
});

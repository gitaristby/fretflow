// A nav link that points at the page already on screen would be a no-op
// navigation. The bar asks the page to start over instead (`ui.refreshToken`),
// which is what re-rolls the generator form and the catalog sample. Links that
// would actually navigate keep the default behaviour.

import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import TopBar from "@/components/TopBar.vue";
import { i18n } from "@/locales";
import { useUiStore } from "@/stores/ui";

const Stub = { template: "<div />" };

async function mountBar(path: string) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", name: "home", component: Stub },
      { path: "/catalog", name: "catalog", component: Stub },
      { path: "/library", name: "library", component: Stub },
      { path: "/login", name: "login", component: Stub },
      { path: "/register", name: "register", component: Stub },
    ],
  });
  await router.push(path);
  await router.isReady();

  const wrapper = mount(TopBar, {
    global: { plugins: [pinia, router, i18n] },
  });
  const ui = useUiStore();

  return { wrapper, router, ui };
}

describe("TopBar navigation", () => {
  // A guest sees the catalog link only, which is enough for the rule.
  it("restarts the page when the link leads to the page on screen", async () => {
    const { wrapper, router, ui } = await mountBar("/catalog");

    await wrapper.find(".nav__link").trigger("click");

    expect(ui.refreshToken).toBe(1);
    expect(router.currentRoute.value.fullPath).toBe("/catalog");
  });

  it("navigates when the click would change the page", async () => {
    const { wrapper, router, ui } = await mountBar("/catalog?key=C");

    await wrapper.find(".nav__link").trigger("click");
    await flushPromises();

    expect(ui.refreshToken).toBe(0);
    expect(router.currentRoute.value.fullPath).toBe("/catalog");
  });
});

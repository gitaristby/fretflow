// The admin panel: a random root path, not an `/admin` segment. The route is
// guarded by the address itself, so a stranger and a regular user see the
// ordinary not-found page — the path must not become a probe signal. The header
// link is built from the same address, never from a literal in the bundle.

import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import type { User } from "@/api/types";
import TopBar from "@/components/TopBar.vue";
import { i18n } from "@/locales";
import router from "@/router";
import { useAuthStore } from "@/stores/auth";

const TOKEN = "q3Zz9kKp0aB1cD2eF4gH6u";
const ADMIN_PATH = `/${TOKEN}`;

function account(overrides: Partial<User> = {}): User {
  return {
    id: 1,
    username: "wheel",
    email: "wheel@example.com",
    created_at: "2026-12-09T00:00:00Z",
    role: "user",
    admin_path: null,
    ...overrides,
  };
}

const admin = account({ role: "admin", admin_path: ADMIN_PATH });

/** Navigate the real router with the store holding `user`. */
async function goTo(path: string, user: User | null) {
  setActivePinia(createPinia());
  useAuthStore().user = user;
  await router.push(path);
  return router.currentRoute.value;
}

describe("admin route", () => {
  it("opens for the admin at this process's address", async () => {
    const route = await goTo(ADMIN_PATH, admin);

    expect(route.name).toBe("admin");
  });

  it("treats a wrong address as an ordinary unknown path", async () => {
    const route = await goTo("/q3Zz9kKp0aB1cD2eF4gH6X", admin);

    expect(route.name).toBe("not-found");
    expect(route.fullPath).toBe("/q3Zz9kKp0aB1cD2eF4gH6X");
  });

  it("hides the address from a regular user", async () => {
    const route = await goTo(ADMIN_PATH, account());

    expect(route.name).toBe("not-found");
  });

  it("does not send a guest to the login form", async () => {
    const route = await goTo(ADMIN_PATH, null);

    expect(route.name).toBe("not-found");
  });

  it("ignores an address without the admin role", async () => {
    // A stale or forged address must not open anything by itself.
    const route = await goTo(ADMIN_PATH, account({ admin_path: ADMIN_PATH }));

    expect(route.name).toBe("not-found");
  });

  it("keeps the ordinary routes ahead of the random segment", async () => {
    expect((await goTo("/login", null)).name).toBe("login");
    expect((await goTo("/catalog", null)).name).toBe("catalog");
  });
});

const Stub = { template: "<div />" };

async function mountBar(user: User | null) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().user = user;
  const local = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", name: "home", component: Stub },
      { path: "/catalog", name: "catalog", component: Stub },
      { path: "/generator", name: "generator", component: Stub },
      { path: "/library", name: "library", component: Stub },
      { path: "/upload", name: "upload", component: Stub },
      { path: "/login", name: "login", component: Stub },
      { path: "/register", name: "register", component: Stub },
      { path: "/u/:username", name: "profile", component: Stub },
    ],
  });
  await local.push("/");
  await local.isReady();
  return mount(TopBar, {
    global: { plugins: [pinia, local, i18n] },
  });
}

describe("admin link in the header", () => {
  it("links the admin to the live address next to the username", async () => {
    const wrapper = await mountBar(admin);
    const link = wrapper.find(`a[href="${ADMIN_PATH}"]`);

    expect(link.exists()).toBe(true);
    expect(link.text()).toBe(i18n.global.t("admin.link"));
  });

  it("is not rendered for a regular user", async () => {
    const wrapper = await mountBar(account());
    await flushPromises();

    expect(wrapper.find(`a[href="${ADMIN_PATH}"]`).exists()).toBe(false);
  });
});

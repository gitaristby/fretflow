// The admin panel form: it renders itself from the backend spec (kinds, units,
// bounds) and sends the env-style keys back, so the SPA never keeps a second
// list of settings. Only the API client is mocked.

import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import type { AdminSettings } from "@/api/types";
import { i18n } from "@/locales";
import AdminView from "@/views/AdminView.vue";

const api = vi.hoisted(() => ({
  adminSettings: vi.fn(),
  saveAdminSettings: vi.fn(),
}));

vi.mock("@/api/client", () => ({ api }));

const MIB = 1024 * 1024;

function settings(overrides: Partial<AdminSettings> = {}): AdminSettings {
  return {
    groups: [
      {
        id: "limits",
        fields: [
          {
            key: "generation_max_per_hour",
            group: "limits",
            kind: "int",
            unit: "count",
            min: 1,
            max: 100_000,
          },
          {
            key: "disk_max_bytes_per_user",
            group: "limits",
            kind: "int",
            unit: "mib",
            min: 1,
            max: 100 * 1024 * MIB,
          },
          {
            key: "limits_exempt_bots",
            group: "limits",
            kind: "bool",
            unit: "count",
            min: null,
            max: null,
          },
        ],
      },
      {
        id: "sound",
        fields: [
          {
            key: "soundfont_bank",
            group: "sound",
            kind: "bank",
            unit: "bank",
            min: null,
            max: null,
          },
        ],
      },
    ],
    values: {
      generation_max_per_hour: 100,
      disk_max_bytes_per_user: 20 * MIB,
      limits_exempt_bots: true,
      soundfont_bank: "ChaosBank.sf2",
    },
    defaults: {
      generation_max_per_hour: 100,
      disk_max_bytes_per_user: 20 * MIB,
      limits_exempt_bots: true,
      soundfont_bank: "ChaosBank.sf2",
    },
    overridden: [],
    bank_options: ["ChaosBank.sf2", "MagicSFver2.sf2"],
    readonly: { data_dir: "./data" },
    changes: {},
    ...overrides,
  };
}

async function mountPanel() {
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:adminPath", name: "admin", component: { template: "<div />" } }],
  });
  await router.push("/token");
  await router.isReady();

  const wrapper = mount(AdminView, {
    global: { plugins: [pinia, router, i18n] },
  });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  api.adminSettings.mockReset();
  api.saveAdminSettings.mockReset();
});

describe("admin panel", () => {
  it("reads the form from the API, in the units it declares", async () => {
    api.adminSettings.mockResolvedValue(settings());
    const wrapper = await mountPanel();

    expect(api.adminSettings).toHaveBeenCalledWith("/token");
    expect(
      (wrapper.find("#admin-generation_max_per_hour").element as HTMLInputElement)
        .value,
    ).toBe("100");
    // Bytes are edited in MiB: 20 MiB is `20`, not `20971520`.
    expect(
      (
        wrapper.find("#admin-disk_max_bytes_per_user")
          .element as HTMLInputElement
      ).value,
    ).toBe("20");
    expect(
      (wrapper.find("#admin-limits_exempt_bots").element as HTMLInputElement)
        .checked,
    ).toBe(true);
    expect(wrapper.find(".admin__readonly").text()).toContain("./data");
    const options = wrapper.findAll("#admin-soundfont_bank option");
    expect(options.map((option) => option.text())).toEqual([
      "ChaosBank.sf2",
      "MagicSFver2.sf2",
    ]);
  });

  it("saves only the edited keys, converting MiB back to bytes", async () => {
    api.adminSettings.mockResolvedValue(settings());
    api.saveAdminSettings.mockImplementation((_path, patch) =>
      Promise.resolve(settings({ values: { ...settings().values, ...patch } })),
    );
    const wrapper = await mountPanel();

    await wrapper.find("#admin-disk_max_bytes_per_user").setValue("32");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    // Untouched keys are not sent: a row would mark them as changed by the
    // editor of some other setting.
    expect(api.saveAdminSettings).toHaveBeenCalledWith("/token", {
      disk_max_bytes_per_user: 32 * MIB,
    });
  });

  it("keeps save disabled until a field is edited", async () => {
    api.adminSettings.mockResolvedValue(settings());
    const wrapper = await mountPanel();

    const save = wrapper.find("button[type=submit]");
    expect(save.attributes("disabled")).toBeDefined();

    await wrapper.find("#admin-generation_max_per_hour").setValue("5");
    expect(save.attributes("disabled")).toBeUndefined();
  });

  it("resets all overridden keys, not every key of the form", async () => {
    api.adminSettings.mockResolvedValue(
      settings({
        overridden: ["generation_max_per_hour", "limits_exempt_bots"],
        changes: {
          generation_max_per_hour: { at: "2026-12-10T00:00:00Z", by: "wheel" },
          limits_exempt_bots: { at: "2026-12-10T00:00:00Z", by: "wheel" },
        },
      }),
    );
    api.saveAdminSettings.mockResolvedValue(settings());
    const wrapper = await mountPanel();

    await wrapper.find(".admin__actions .admin__reset-all").trigger("click");
    await flushPromises();

    expect(api.saveAdminSettings).toHaveBeenCalledWith("/token", {
      reset: ["generation_max_per_hour", "limits_exempt_bots"],
    });
  });

  it("gives generator numbers a slider using the API bounds", async () => {
    const base = settings();
    api.adminSettings.mockResolvedValue(
      settings({
        groups: [
          ...base.groups,
          {
            id: "generator",
            fields: [
              {
                key: "generator_piano_vel_scale",
                group: "generator",
                kind: "int",
                unit: "percent",
                min: 10,
                max: 300,
              },
              {
                key: "generator_half_chance",
                group: "generator",
                kind: "int",
                unit: "percent",
                min: 0,
                max: 100,
              },
            ],
          },
        ],
        values: {
          ...base.values,
          generator_piano_vel_scale: 100,
          generator_half_chance: 50,
        },
        defaults: {
          ...base.defaults,
          generator_piano_vel_scale: 100,
          generator_half_chance: 50,
        },
      }),
    );
    const wrapper = await mountPanel();

    await wrapper.findAll(".admin__section")[1].trigger("click");

    const scale = wrapper.find("#admin-generator_piano_vel_scale");
    const scaleRange = scale.element.parentElement!.querySelector(
      'input[type="range"]',
    ) as HTMLInputElement;
    expect(scaleRange.max).toBe("300");

    const chance = wrapper.find("#admin-generator_half_chance");
    const chanceRange = chance.element.parentElement!.querySelector(
      'input[type="range"]',
    ) as HTMLInputElement;
    expect(chanceRange.max).toBe("100");
  });

  it("groups instrument volumes into one row per instrument", async () => {
    const base = settings();
    api.adminSettings.mockResolvedValue(
      settings({
        groups: [
          ...base.groups,
          {
            id: "generator",
            fields: [
              {
                key: "generator_piano_vel_scale",
                group: "generator",
                kind: "int",
                unit: "percent",
                min: 10,
                max: 300,
              },
              {
                key: "generator_volume_piano",
                group: "generator",
                kind: "int",
                unit: "percent",
                min: 1,
                max: 100,
              },
              {
                key: "generator_volume_trumpet",
                group: "generator",
                kind: "int",
                unit: "percent",
                min: 1,
                max: 100,
              },
            ],
          },
        ],
        values: {
          ...base.values,
          generator_piano_vel_scale: 100,
          generator_volume_piano: 68,
          generator_volume_trumpet: 62,
        },
        defaults: {
          ...base.defaults,
          generator_piano_vel_scale: 100,
          generator_volume_piano: 68,
          generator_volume_trumpet: 62,
        },
      }),
    );
    api.saveAdminSettings.mockImplementation((_path, patch) =>
      Promise.resolve(settings({ values: { ...base.values, ...patch } })),
    );
    const wrapper = await mountPanel();

    await wrapper.findAll(".admin__section")[1].trigger("click");

    expect(wrapper.findAll(".admin__rows .admin__row")).toHaveLength(1);
    const rows = wrapper.findAll(".admin__volume-row");
    expect(rows).toHaveLength(2);
    expect(rows.map((row) => row.find("label").text())).toEqual([
      "Пианино",
      "Труба",
    ]);
    expect(
      (
        wrapper.find("#admin-generator_volume_piano")
          .element as HTMLInputElement
      ).value,
    ).toBe("68");

    await wrapper.find("#admin-generator_volume_piano").setValue("80");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(api.saveAdminSettings).toHaveBeenCalledWith("/token", {
      generator_volume_piano: 80,
    });
  });

  it("resets one key to the env value", async () => {
    api.adminSettings.mockResolvedValue(
      settings({
        overridden: ["generation_max_per_hour"],
        changes: {
          generation_max_per_hour: { at: "2026-12-10T00:00:00Z", by: "wheel" },
        },
      }),
    );
    api.saveAdminSettings.mockResolvedValue(settings());
    const wrapper = await mountPanel();

    await wrapper.find(".admin__reset").trigger("click");
    await flushPromises();

    expect(api.saveAdminSettings).toHaveBeenCalledWith("/token", {
      reset: ["generation_max_per_hour"],
    });
  });
});
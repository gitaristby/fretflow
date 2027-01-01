import { expect, test } from "@playwright/test";

import { expectNoProblems, message, signIn, watchProblems } from "./helpers";

// The practice page is the hub's own fretboard (task 04): no iframe, no
// `/trainer/` request, no postMessage. The suite runs on a fresh `data/`, so
// there is no SoundFont bank and `soundfont_url` is null: the page must still
// open the track — either the real stage or, next to it, the "no bank" banner.
const PARAMS = {
  bpm: 100,
  key: "C",
  mode: "major",
  form: "auto",
  bars: 8,
  strings: 4,
  borrowed: "off",
  seed: "7",
};

// Every mutating request needs the header the CSRF guard checks (see
// `backend/app/core/middleware.py`).
const CSRF = { "X-Requested-With": "fetch" } as const;

test("the practice page opens a track natively and saves its labels", async ({
  page,
}) => {
  const problems = watchProblems(page);

  // The removed bundle lived under `/trainer/`; `/api/trainer/settings` is the
  // current metronome-volume endpoint and must not be mistaken for it.
  const trainerRequests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith("/trainer/")) {
      trainerRequests.push(request.url());
    }
  });

  await signIn(page);

  // The generator form is a package of its own; the API below is what the
  // practice page needs, so the track is created through JSON.
  const created = await page.request.post("/api/tracks", {
    data: PARAMS,
    headers: CSRF,
  });
  expect(created.status(), await created.text()).toBe(201);
  const { id } = (await created.json()) as { id: string };

  const fetched = await page.request.get(`/api/tracks/${id}`);
  expect(fetched.status()).toBe(200);
  const track = (await fetched.json()) as { title: string; soundfont_url: string | null };

  await page.goto(`/t/${id}/practice`);

  await expect(page.locator(".practice__title")).toContainText(track.title);

  const stage = page.locator(".practice .stage");
  const bankBanner = page.locator(".practice__state .banner--info");
  await expect(stage.or(bankBanner).first()).toBeVisible({ timeout: 30_000 });
  test.info().annotations.push({
    type: "soundfont bank",
    description:
      track.soundfont_url === null ? "missing, the page explains it" : "installed",
  });
  // The fretboard is drawn in both states: a missing bank only silences it.
  await expect(stage).toBeVisible();

  // Chord chips open the voicings popover; the request is one batch per song.
  const chordChip = page.locator(".practice .chord-chip").first();
  await expect(chordChip).toBeVisible();
  await chordChip.click();
  const popover = page.locator(".practice .chord-popover");
  await expect(popover).toBeVisible();
  await expect(popover.locator(".chord-diagram")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(popover).toHaveCount(0);

  // Labels are browser-level now: changing them is one debounced write to
  // `localStorage`, with no request to the hub (see docs/ui.md, "Настройки
  // практики на странице"). On a hover-capable desktop the drawer opens on
  // hover and the toggle button is hidden (`.extra-btn`, see
  // practice/responsive.css), so the test hovers.
  const drawer = page.locator(".transport-settings");
  await page.locator(".transport").hover();
  await expect(drawer).toBeVisible();

  const legacyRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/trainer-settings")) {
      legacyRequests.push(`${request.method()} ${request.url()}`);
    }
  });

  const labels = drawer.getByRole("combobox", {
    name: message("ru", "practice.labels.field"),
  });
  await labels.selectOption("name");

  const stored = () =>
    page.evaluate(() =>
      JSON.parse(localStorage.getItem("fretflow.trainerSettings") ?? "null"),
    );
  await expect.poll(stored, { timeout: 3_000 }).toMatchObject({
    labelMode: "name",
  });

  // The removed server API is gone: the snapshot never touches the hub.
  expect(legacyRequests).toEqual([]);

  // The old path is gone: nothing asks the hub for the removed bundle.
  expect(trainerRequests).toEqual([]);

  expectNoProblems(problems);
});

test("the practice page says so when the track does not exist", async ({
  page,
}) => {
  const problems = watchProblems(page);
  await signIn(page);
  await page.goto("/t/00000000-0000-0000-0000-000000000000/practice");

  await expect(page.locator(".practice__state .empty__title")).toHaveText(
    message("ru", "practice.notFoundTitle"),
  );
  expectNoProblems(problems);
});

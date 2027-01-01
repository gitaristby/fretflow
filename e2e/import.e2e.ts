import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { expectNoProblems, message, signIn, watchProblems } from "./helpers";

const CSRF = { "X-Requested-With": "fetch" } as const;
const MIDI = new URL(
  "../frontend/tests/fixtures/importer-demo.mid",
  import.meta.url,
);

// The import page is native: the voices come from the hub SPA, the selection
// is confirmed directly with the JSON API, no iframe or `/importer/` request.
test("the native import page confirms a voice selection", async ({ page }) => {
  const problems = watchProblems(page);
  const importerRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/importer")) {
      importerRequests.push(request.url());
    }
  });

  await signIn(page);
  const upload = await page.request.post("/api/imports", {
    headers: CSRF,
    multipart: {
      file: {
        name: "importer-demo.mid",
        mimeType: "audio/midi",
        buffer: readFileSync(MIDI),
      },
    },
  });
  expect(upload.status(), await upload.text()).toBe(201);
  const { id } = (await upload.json()) as { id: string };

  await page.goto(`/import/${id}`);

  await expect(page.locator("h1.page-head__title")).toHaveText(
    message("ru", "import.title"),
  );
  await expect(page.locator("iframe")).toHaveCount(0);

  const rows = page.locator(".voice-row");
  await expect(rows).toHaveCount(5);
  await expect(rows.first()).toContainText("Lead Guitar");

  // Uncheck the last voice and pick the second one for the fretboard.
  await rows.nth(4).locator(".voice-check").uncheck();
  await expect(rows.nth(4)).toHaveClass(/is-excluded/);
  await rows.nth(1).locator(".voice-radio").check();
  await expect(rows.nth(1)).toHaveClass(/is-display/);

  const imported = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith(`/api/imports/${id}/confirm`),
  );
  await page.locator(".import-actions .btn--primary").click();
  const response = await imported;
  expect(response.status(), await response.text()).toBe(201);
  expect(response.request().postDataJSON()).toEqual({
    include: ["1:0", "2:1", "3:9", "4:2"],
    display: "2:1",
  });

  await expect(page).toHaveURL(/\/library$/);
  await expect(page.locator(".toast")).toContainText(
    message("ru", "toast.imported"),
  );

  expect(importerRequests).toEqual([]);
  expectNoProblems(problems);
});

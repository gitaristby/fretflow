import { expect, test } from "@playwright/test";

import { expectNoProblems, message, signIn, watchProblems } from "./helpers";

// The generator page is native (task 00): no iframe, no `/generator/form`
// request, no postMessage.
test("the native generator creates a preview", async ({ page }) => {
  const problems = watchProblems(page);
  const bundleRequests: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/generator/form")) {
      bundleRequests.push(request.url());
    }
  });

  await signIn(page);
  await page.goto("/generator");

  await expect(page.locator("h1.page-head__title")).toHaveText(
    message("ru", "generator.title"),
  );
  // Native form, not an embedded document.
  await expect(page.locator("iframe")).toHaveCount(0);
  const form = page.locator("form.generator-form");
  await expect(form).toBeVisible();
  await expect(page.locator(".result-panel .empty")).toBeVisible();

  // Generate: the response becomes the result card as an unsaved preview with
  // the save corner, and the form reports success.
  const submitted = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      response.url().endsWith("/api/tracks"),
  );
  await form.locator('button[type="submit"]').click();
  const response = await submitted;
  expect([200, 201]).toContain(response.status());

  const card = page.locator(".result-panel .track");
  await expect(card).toBeVisible();
  await expect(card.locator(".track__corner").first()).toHaveAttribute(
    "aria-label",
    message("ru", "track.saveHint"),
  );
  await expect(form.locator(".banner--info")).toContainText(
    message("ru", "generator.saved"),
  );

  // The card's generator link carries the parameters into the query; the form
  // stays on the page and keeps showing the result.
  await card.locator('a[href*="/generator?"]').click();
  await expect(page).toHaveURL(/\/generator\?/);
  await expect(form).toBeVisible();

  // Nothing asked the hub for the removed embedded form.
  expect(bundleRequests).toEqual([]);
  expectNoProblems(problems);
});

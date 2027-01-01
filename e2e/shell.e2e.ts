import { expect, test } from "@playwright/test";

import { expectNoProblems, message, watchProblems } from "./helpers";

test("a guest lands on the public shell", async ({ page }) => {
  const problems = watchProblems(page);
  await page.goto("/");

  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
  await expect(page.locator(".brand")).toBeVisible();
  await expect(page.locator(".brand")).toContainText(message("ru", "app.name"));
  await expect(page.locator("h1.home-hero__title")).toHaveText(
    message("ru", "home.title"),
  );

  // Catalog is the only public section: the other links need an account.
  const nav = page.locator(".nav__link");
  await expect(nav).toHaveCount(1);
  await expect(nav.first()).toHaveText(message("ru", "nav.catalog"));
  await expect(page.locator('.topbar__actions a[href="/login"]')).toBeVisible();

  expectNoProblems(problems);
});

test("a protected page sends a guest to the login form", async ({ page }) => {
  const problems = watchProblems(page);
  await page.goto("/library");

  await expect(page).toHaveURL(/\/login\?redirect=/);
  await expect(page.locator(".auth__title")).toHaveText(
    message("ru", "auth.login.title"),
  );

  expectNoProblems(problems);
});

// The catalog is a random sample, so asking for the page that is already open
// is meaningful: the nav link re-runs the page instead of being a no-op.
test("the nav link of the open page re-fetches it", async ({ page }) => {
  const problems = watchProblems(page);
  const samples: string[] = [];
  page.on("request", (request) => {
    const url = request.url();
    if (url.includes("/api/tracks?") && url.includes("scope=catalog")) {
      samples.push(url);
    }
  });

  await page.goto("/catalog");
  await expect(page.locator(".page-head__title")).toHaveText(
    message("ru", "catalog.title"),
  );
  await expect.poll(() => samples.length).toBeGreaterThan(0);

  const before = samples.length;
  await page.locator(".nav__link").first().click();

  await expect.poll(() => samples.length).toBeGreaterThan(before);
  await expect(page).toHaveURL(/\/catalog$/);

  expectNoProblems(problems);
});

test("the catalog is public and unknown routes explain themselves", async ({
  page,
}) => {
  const problems = watchProblems(page);
  await page.goto("/catalog");
  await expect(page.locator(".page-head__title")).toHaveText(
    message("ru", "catalog.title"),
  );

  await page.goto("/nope");
  await expect(page.locator(".page-head__title")).toHaveText(
    message("ru", "notFound.title"),
  );

  expectNoProblems(problems);
});

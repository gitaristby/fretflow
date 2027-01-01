import { expect, test } from "@playwright/test";

import { expectNoProblems, message, watchProblems } from "./helpers";

// The switch writes `fretflow.locale` into localStorage (see locales/index.ts),
// so the choice has to survive a reload, not just relabel the current page.
test("the language switch relabels the shell and outlives a reload", async ({
  page,
}) => {
  const problems = watchProblems(page);
  const switchButton = page.locator(".topbar__actions .icon-btn--bordered");
  const catalogLink = page.locator(".nav__link").first();

  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
  await expect(catalogLink).toHaveText(message("ru", "nav.catalog"));

  await switchButton.click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(catalogLink).toHaveText(message("en", "nav.catalog"));
  await expect(page.locator("h1.home-hero__title")).toHaveText(
    message("en", "home.title"),
  );

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(catalogLink).toHaveText(message("en", "nav.catalog"));

  await switchButton.click();
  await expect(catalogLink).toHaveText(message("ru", "nav.catalog"));

  expectNoProblems(problems);
});

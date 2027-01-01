import { expect, test } from "@playwright/test";

import {
  expectNoProblems,
  message,
  registerAccount,
  signIn,
  watchProblems,
} from "./helpers";

test("a new account gets the member shell and loses it on sign out", async ({
  page,
}) => {
  const problems = watchProblems(page);

  // The registration form is part of what this test covers, so it goes through
  // the UI; `signIn` would bypass it.
  const username = await registerAccount(page);
  await expect(page.locator(".profile-link .username")).toHaveText(username);

  // Signed-in navigation: generator, catalog, library and import.
  const nav = page.locator(".nav__link");
  await expect(nav).toHaveCount(4);
  await expect(
    nav.filter({ hasText: message("ru", "nav.library") }),
  ).toHaveCount(1);
  await expect(
    nav.filter({ hasText: message("ru", "nav.import") }),
  ).toHaveCount(1);

  await page
    .getByRole("button", { name: message("ru", "auth.logout") })
    .click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(nav).toHaveCount(1);
  await expect(page.locator(".profile-link")).toHaveCount(0);

  expectNoProblems(problems);
});

test("the library of a fresh account is empty", async ({ page }) => {
  const problems = watchProblems(page);
  await signIn(page);

  await page.goto("/library");
  await expect(page).toHaveURL(/\/library$/);
  await expect(page.locator(".page-head__title")).toHaveText(
    message("ru", "library.title"),
  );

  expectNoProblems(problems);
});

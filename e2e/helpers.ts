import { readFileSync } from "node:fs";

import { expect, type Page } from "@playwright/test";

export type Locale = "ru" | "en";

type MessageTree = { [key: string]: string | MessageTree };

const dictionaries = new Map<Locale, MessageTree>();

function dictionary(locale: Locale): MessageTree {
  let tree = dictionaries.get(locale);
  if (tree === undefined) {
    const url = new URL(`../frontend/src/locales/${locale}.json`, import.meta.url);
    tree = JSON.parse(readFileSync(url, "utf8")) as MessageTree;
    dictionaries.set(locale, tree);
  }
  return tree;
}

/**
 * A UI string taken from the SPA dictionaries: the tests do not keep their own
 * copy of the labels, so a renamed string fails here instead of drifting.
 */
export function message(locale: Locale, path: string): string {
  let node: string | MessageTree = dictionary(locale);
  for (const key of path.split(".")) {
    if (typeof node === "string" || node[key] === undefined) {
      throw new Error(`no message "${path}" in ${locale}.json`);
    }
    node = node[key];
  }
  if (typeof node === "string") return node;
  throw new Error(`"${path}" in ${locale}.json is a group, not a string`);
}

// The app answers 401 for a guest and 404 for a missing track; Chromium logs
// every such response as a console error, which is expected traffic.
const RESOURCE_ERROR = /^Failed to load resource:/;

/**
 * Collects the errors a page produces, so a test can assert the SPA did not
 * break quietly. Returns the live array: assert on it at the end of the test.
 */
export function watchProblems(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("console", (entry) => {
    if (entry.type() !== "error") return;
    if (RESOURCE_ERROR.test(entry.text())) return;
    problems.push(`console: ${entry.text()}`);
  });
  return problems;
}

export function expectNoProblems(problems: string[]): void {
  expect(problems, "the page reported errors").toEqual([]);
}

/**
 * Credentials of a throwaway account. The database is empty at the start of a
 * run, so a unique name is enough to keep the tests independent.
 */
function newAccount(): { username: string; email: string; password: string } {
  const username = `e2e${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  return {
    username,
    email: `${username}@example.com`,
    password: `e2e-Passw0rd-${username}`,
  };
}

// Every mutating request needs the header the CSRF guard checks (see
// `backend/app/core/middleware.py`), including registration from a test.
const CSRF = { "X-Requested-With": "fetch" } as const;

/**
 * Registers an account through the JSON API instead of the form. `page.request`
 * shares the cookie jar with the page, so the browser context holds the
 * `ff_session` cookie as soon as this resolves and `page.goto` opens the app as
 * a member. Use it wherever the sign-in itself is not under test.
 */
export async function signIn(page: Page): Promise<string> {
  const account = newAccount();
  const response = await page.request.post("/api/auth/register", {
    data: account,
    headers: CSRF,
  });
  expect(
    response.status(),
    `registration failed: ${await response.text()}`,
  ).toBe(201);
  return account.username;
}

/**
 * Registers a fresh account through the UI and returns its username. The test
 * that covers the registration form calls it; tests that merely need a
 * signed-in user call `signIn`.
 */
export async function registerAccount(page: Page): Promise<string> {
  const { username, email, password } = newAccount();
  await page.goto("/register");
  await page.locator("#register-username").fill(username);
  await page.locator("#register-email").fill(email);
  await page.locator("#register-password").fill(password);
  await page.locator("form button[type='submit']").click();
  // The form signs the user in and opens the generator (see RegisterView).
  await expect(page).toHaveURL(/\/generator$/);
  return username;
}

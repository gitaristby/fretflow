import { existsSync, mkdirSync, readdirSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { defineConfig, devices } from "@playwright/test";

const ROOT = fileURLToPath(new URL(".", import.meta.url));

// E2E talks to the real hub: FastAPI serves the built SPA from
// `backend/app/static` and the JSON API on one origin, so the tests see the
// production shape (history routing, built static assets) instead of a dev server.
const PORT = 8007;
const BASE_URL = `http://127.0.0.1:${PORT}`;

// A fresh database and data directory per run: the suite registers users, and
// leftovers from a previous run would make it depend on the run order. The
// config is evaluated in the runner and once per worker, so the stamp of the
// run travels through the environment: every process of a run resolves the
// same directory, and a later run gets its own.
const TMP = join(ROOT, ".e2e_tmp");
process.env.PW_E2E_RUN_STAMP ??= new Date()
  .toISOString()
  .replace(/[^0-9]/g, "")
  .slice(0, 14);
const RUN_DIR = join(TMP, `run-${process.env.PW_E2E_RUN_STAMP}`);
const DB_PATH = join(RUN_DIR, "e2e.db");
const DATA_DIR = join(RUN_DIR, "data");
mkdirSync(DATA_DIR, { recursive: true });

// Pruning replaces the wipe: a directory younger than an hour may belong to a
// run in flight (SQLite holds its database open), so it stays.
const EXPIRED = Date.now() - 60 * 60 * 1000;
for (const entry of readdirSync(TMP, { withFileTypes: true })) {
  if (!entry.isDirectory() || !entry.name.startsWith("run-")) continue;
  const path = join(TMP, entry.name);
  if (path === RUN_DIR) continue;
  try {
    if (statSync(path).mtimeMs < EXPIRED) rmSync(path, { recursive: true });
  } catch {
    // Locked by a parallel run; a later one prunes it.
  }
}

/** SQLAlchemy wants a posix-flavoured absolute path on both platforms. */
function posixPath(path: string): string {
  return path.replace(/\\/g, "/");
}

/**
 * The backend lives in the project venv and nowhere else; `scripts/run.py`
 * reports the missing dependencies when the fallback interpreter has none.
 */
function pythonCommand(): string {
  for (const relative of [".venv/Scripts/python.exe", ".venv/bin/python"]) {
    const candidate = join(ROOT, relative);
    if (existsSync(candidate)) return `"${candidate}"`;
  }
  return process.platform === "win32" ? "python" : "python3";
}

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.e2e.ts",
  outputDir: ".e2e_tmp/results",
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    // `scripts/run.py` is the launcher: it applies the migrations the empty
    // database below needs, builds the SPA and then serves API + SPA on one
    // port. `--build` is not optional: without it the launcher reuses whatever
    // sits in `backend/app/static`, so the suite would drive the bundle of an
    // earlier run and pass on code that no longer exists. The hub has no
    // embedded builds left to wait for.
    command: `${pythonCommand()} scripts/run.py --port ${PORT} --no-reload --no-install --build`,
    url: `${BASE_URL}/api/health`,
    cwd: ROOT,
    // Never attach to a server that already runs: it would hold another
    // database than the one prepared above.
    reuseExistingServer: false,
    timeout: 180_000,
    // Without this Playwright `SIGKILL`s the process group the moment the last
    // test ends, `run.py` never runs its stop path, and the uvicorn child
    // (spawned in its own session) keeps the inherited pipes open, so the run
    // hangs after the tests pass. Ignored on Windows, where the option is
    // unsupported and the default teardown stays in place.
    gracefulShutdown: { signal: "SIGTERM", timeout: 5_000 },
    stdout: "pipe",
    stderr: "pipe",
    env: {
      FRETFLOW_DB_URL: `sqlite:///${posixPath(DB_PATH)}`,
      FRETFLOW_DATA_DIR: posixPath(DATA_DIR),
    },
  },
});

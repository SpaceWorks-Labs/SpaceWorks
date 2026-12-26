import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { defineConfig, devices } from "@playwright/test";

// End-to-end suite. It drives a REAL stack (Django + Postgres + MinIO + the frontend), never
// mocks: the point is to pin the Hard Rules where they are enforced. Point it at a running
// stack with E2E_BASE_URL / E2E_API_URL; `manage.py seed_e2e` must have run first.
// Locally and in CI: scripts/dev.sh up --build, then scripts/dev.sh e2e.
declare const process: { env: Record<string, string | undefined> };

// The platform specs read E2E_SUPERADMIN_*. Without them the account of `seed_e2e --overlap` is used, so they run.
if (!process.env.E2E_SUPERADMIN_USERNAME) {
  try {
    const seed = process.env.E2E_SEED_FILE ?? fileURLToPath(new URL("./e2e/.seed.json", import.meta.url));
    const platform = JSON.parse(readFileSync(seed, "utf8")).overlap?.platform;
    if (platform) {
      process.env.E2E_SUPERADMIN_USERNAME = platform.username;
      process.env.E2E_SUPERADMIN_PASSWORD = platform.password;
    }
  } catch {
    // No seed file (`playwright test --list`, the fresh-deployment check): the specs that need it say so.
  }
}

const utility = process.env.E2E_OVERLAP_UTILITY === "1";
const managed = process.env.E2E_OVERLAP_MANAGED === "1";
// Layout and focus differ per engine: E2E_ALL_BROWSERS=1 also runs shared-components.spec.ts in Firefox and WebKit.
const allBrowsers = process.env.E2E_ALL_BROWSERS === "1";
const chartsOrigin = "http://localhost:5175";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["html", { open: "never" }], ["list"]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5100",
    trace: "retain-on-failure",
    video: "off",
  },
  webServer: utility ? {
    command: "node ./node_modules/vite/bin/vite.js --mode chart-test --host localhost --port 5175 --strictPort",
    url: chartsOrigin,
    reuseExistingServer: false,
  } : undefined,
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] }, testIgnore: "**/utility.spec.ts", grepInvert: /@managed-overlap/ },
    ...(managed ? [{ name: "managed-overlap", testMatch: "**/ui-overlap/overlap.spec.ts",
      grep: /@managed-overlap/, use: { ...devices["Desktop Chrome"] } }] : []),
    ...(allBrowsers ? [
      { name: "firefox", testMatch: "**/shared-components.spec.ts", use: { ...devices["Desktop Firefox"] } },
      { name: "webkit", testMatch: "**/shared-components.spec.ts", use: { ...devices["Desktop Safari"] } },
    ] : []),
    ...(utility ? [{ name: "utility-overlap", testMatch: "**/ui-overlap/utility.spec.ts",
      use: { ...devices["Desktop Chrome"], baseURL: chartsOrigin, trace: "off" as const } }] : []),
  ],
});

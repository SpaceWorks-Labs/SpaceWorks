import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";

declare const process: { env: Record<string, string | undefined> };

// The seed command (backend/apps/operations/management/commands/seed_e2e.py) creates a FRESH
// makerspace per run; scripts/dev.sh e2e passes --write-json in the backend container and
// copies its identifiers to e2e/.seed.json. The constants below are the seed's fallbacks; passwords come
// only from the seed file or E2E_PASSWORD (seed_e2e --password), never from a constant in this file.
export const API_URL = process.env.E2E_API_URL ?? "http://localhost:8100";

type SeedFile = {
  event_title?: string;
  bookable_space?: string;
  kiosk: KioskSeed;
  slug: string;
  makerspace_id: number;
  makerspace_name: string;
  manager: { username: string; password: string };
  member: { username: string; password: string };
  overlap?: {
    platform: { username: string; password: string };
    control: { username: string; password: string; recovery_codes: string[] };
    enrollment: { email: string; refresh: string[] };
    unsubscribe?: { mail: string; landing_status: number };
  };
  box_code: string;
  box_label: string;
  product: string;
  secret_location: string;
  pending_request_for: string;
  probe_request_for: string;
};

type KioskSeed = {
  station_token: string; station_pin: string; station_id: number;
  success: { request_id: number; box_code: string; qr_id: null; qr_payload: null };
  revoked: { request_id: number; box_code: string; qr_id: number; qr_payload: string };
};

function loadSeed(): SeedFile | null {
  const candidate = process.env.E2E_SEED_FILE ?? fileURLToPath(new URL("./.seed.json", import.meta.url));
  try {
    return JSON.parse(readFileSync(candidate, "utf8")) as SeedFile;
  } catch {
    return null;
  }
}

const seedFile = loadSeed();

export const SEED = {
  eventTitle: seedFile?.event_title ?? "E2E Public Workshop",
  bookableSpace: seedFile?.bookable_space ?? "E2E Public Bench",
  kiosk: seedFile?.kiosk,
  overlap: seedFile?.overlap,
  slug: seedFile?.slug ?? "e2e-space",
  makerspaceId: seedFile?.makerspace_id ?? 0,
  makerspaceName: seedFile?.makerspace_name ?? "E2E Makerspace",
  manager: seedFile?.manager ?? { username: "e2e_manager", password: process.env.E2E_PASSWORD ?? "" },
  member: seedFile?.member ?? { username: "e2e_member", password: process.env.E2E_PASSWORD ?? "" },
  boxCode: seedFile?.box_code ?? "e2e-box-0001",
  boxLabel: seedFile?.box_label ?? "E2E Shelf A",
  product: seedFile?.product ?? "E2E Cordless Drill",
  secretLocation: seedFile?.secret_location ?? "E2E SECRET SHELF 42",
  pendingRequestFor: seedFile?.pending_request_for ?? "E2E robotics workshop",
  probeRequestFor: seedFile?.probe_request_for ?? "E2E hard-rules probe",
};

export async function apiLogin(request: APIRequestContext, username: string, password: string): Promise<string> {
  // The unusual-sign-in check may ask for an emailed code; r2.ts completes that step.
  const { apiSignIn } = await import("./r2");
  return apiSignIn(request, { username, password, email: `${username}@e2e.local` });
}

export async function apiGet<T>(request: APIRequestContext, token: string, path: string): Promise<T> {
  const response = await request.get(`${API_URL}/api/v1${path}`, { headers: { Authorization: `Bearer ${token}` } });
  expect(response.ok(), `${path} -> ${response.status()} ${await response.text()}`).toBeTruthy();
  return (await response.json()) as T;
}

export async function apiPost(request: APIRequestContext, token: string, path: string, data: unknown) {
  return request.post(`${API_URL}/api/v1${path}`, { headers: { Authorization: `Bearer ${token}` }, data });
}

export async function makerspaceId(request: APIRequestContext, token: string): Promise<number> {
  if (SEED.makerspaceId) return SEED.makerspaceId;
  const spaces = await apiGet<Array<{ id: number; slug: string }> | { results: Array<{ id: number; slug: string }> }>(
    request, token, "/admin/makerspaces",
  );
  const rows = Array.isArray(spaces) ? spaces : spaces.results;
  const space = rows.find((row) => row.slug === SEED.slug);
  expect(space, "seeded makerspace missing; run `manage.py seed_e2e --reset`").toBeTruthy();
  return space!.id;
}

export async function staffLogin(page: Page, username = SEED.manager.username, password = SEED.manager.password) {
  const { staffConsole } = await import("./r2");
  // staffConsole waits for the signed-in shell; sign-out now lives in the account menu, not as a visible button.
  await staffConsole(page, "", { username, password, email: `${username}@e2e.local` });
}

export async function openRequestsTab(page: Page) {
  await page.goto(`/m/${SEED.slug}/admin/requests`);
  await expect(page.getByText("Pending review")).toBeVisible({ timeout: 15_000 });
}

// The Requests page shows one queue at a time: pending | accepted | active | history.
export async function openQueue(page: Page, queue: "pending" | "accepted" | "active" | "history") {
  await page.goto(`/m/${SEED.slug}/admin/requests?queue=${queue}`);
  await expect(page.getByRole("heading", { name: "Requests", level: 1 })).toBeVisible({ timeout: 15_000 });
}

export const EVIDENCE_FIXTURE = fileURLToPath(new URL("./fixtures/evidence.jpg", import.meta.url));

// The handover is a five-step wizard (scan container, borrower, items, photo, receipt). The
// "Compact view" toggle shows steps 1-4 on one screen, so specs drive it there.
export async function compactWizard(dialog: Locator) {
  await dialog.getByRole("button", { name: "Compact view" }).click();
}

export async function scanBox(dialog: Locator, code: string) {
  await dialog.getByLabel("Box QR payload").fill(code);
  await dialog.getByRole("button", { name: "Check box QR" }).click();
  await expect(dialog.getByRole("status").filter({ hasText: `Verified box: ${code}` }).and(dialog.locator(OWN))).toBeVisible({ timeout: 15_000 });
}

// The announcer repeats each status for screen readers in an sr-only region (decision 2178), so a status text is on the
// page twice. Read the screen's own copy; `.first()` would hide a real duplicate (aud-a11y-r2 F6).
// A toast has such a copy too (ToastHost).
const OWN = ":not([data-live-announcer], [data-live-announcer] *, [data-toast-host] > [role])";

/** A status text as the screen shows it, without the announcer's copy. */
export function ownText(scope: Page | Locator, text: string | RegExp, options?: { exact?: boolean }) {
  return scope.getByText(text, options).and(scope.locator(OWN));
}

/** The statuses on a page that say something, without the announcer's copies. */
export function statuses(scope: Page | Locator) {
  return scope.getByRole("status").filter({ hasText: /\S/ }).and(scope.locator(OWN));
}

/**
 * The errors on a page. Every page carries one empty alert region for toasts, so a bare `getByRole("alert")` is never
 * absent and always "visible": it passes where nothing is wrong and fails where nothing should be.
 */
export function alerts(scope: Page | Locator) {
  return scope.getByRole("alert").filter({ hasText: /\S/ });
}

export async function uploadPhoto(dialog: Locator) {
  await dialog.locator('input[type="file"]').setInputFiles(EVIDENCE_FIXTURE);
  await expect(ownText(dialog, /Uploaded photo #\d+/)).toBeVisible({ timeout: 20_000 });
}

import { expect, type Page } from "@playwright/test";

import { API_URL, SEED } from "./helpers";
import { BASE_URL } from "./r2";

// Shared plumbing for lane UX-A's journey specs (UIUX-AUDIT-1.0.0, decision 1089). Every journey runs its
// core path on a phone (375x812) and on a desktop, plus one refusal or gate-off and one failure recovery.

export const VIEWPORTS = [
  ["phone", { width: 375, height: 812 }],
  ["desktop", { width: 1280, height: 800 }],
] as const;

/** The page never scrolls sideways: the 375px rule from the accessibility floor. */
export async function expectNoSideScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "horizontal page scroll").toBeLessThanOrEqual(1);
}

/** Answer the next matching API call with `status` (a 5xx outage, a 409 conflict...), then let calls through. */
export async function failOnce(page: Page, path: string | RegExp, status: number, body: Record<string, unknown> = {}, method?: string) {
  let spent = false;
  const matcher = typeof path === "string" ? (url: URL) => url.pathname.endsWith(path) : (url: URL) => path.test(url.pathname);
  const apiOrigins = new Set([new URL(API_URL).origin, new URL(BASE_URL).origin, new URL(page.url()).origin]);
  await page.route((url) => apiOrigins.has(url.origin) && url.pathname.startsWith("/api/v1/") && matcher(url), async (route) => {
    if (spent || (method && route.request().method() !== method)) return route.fallback();
    spent = true;
    await route.fulfill({ status, contentType: "application/json", body: JSON.stringify({ detail: `UX-A injected ${status}`, ...body }) });
  });
}

/** Public pages leak nothing: no storage location, box id, QR payload or evidence (CLAUDE.md hard rules). */
export async function expectNoPublicLeak(page: Page) {
  const html = await page.content();
  for (const secret of [SEED.secretLocation, SEED.boxCode, SEED.boxLabel]) expect(html).not.toContain(secret);
  expect(html).not.toMatch(/evidence\/[0-9a-f-]{8,}/i);
}

export const space = (path = "") => `/m/${SEED.slug}${path ? `/${path}` : ""}`;

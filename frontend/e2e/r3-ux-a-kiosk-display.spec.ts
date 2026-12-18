import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { blockThirdParty } from "./r2";
import { VIEWPORTS, expectNoPublicLeak, expectNoSideScroll } from "./r3-ux-a";

// UX-A journey: the shared public desk and the space display. The desk shows the catalogue and leaks
// nothing, the display starts pairing, and the display explains a lost connection instead of going blank.
// Station (staff) kiosks and their offline queue are covered by offline-handover.spec.ts.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`public desk on ${label}`, () => {
    test.use({ viewport });

    test("the desk shows the catalogue and the request panel, and leaks nothing", async ({ page }) => {
      await page.goto(`/kiosk/${SEED.slug}`);
      await expect(page.getByText(SEED.product).first()).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("heading", { name: "Need a hand?" })).toBeVisible();
      await expectNoPublicLeak(page);
      await expectNoSideScroll(page);
    });
  });
}

test("the space display asks to be paired", async ({ page }) => {
  await page.goto("/display");
  await expect(page.getByRole("main", { name: "Space display" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pair this screen" }).or(page.getByRole("status")).first()).toBeVisible({ timeout: 15_000 });
});

test("the space display says when it cannot reach the server", async ({ page, context }) => {
  await page.goto("/display");
  const display = page.getByRole("main", { name: "Space display", exact: true });
  const pairing = display.getByRole("heading", { name: "Pair this screen", exact: true });
  const reconnecting = display.getByRole("status").filter({ hasText: /^Reconnecting…$/ });
  await expect(display).toBeVisible();
  await expect(pairing).toBeVisible();
  try {
    await context.setOffline(true);
    await expect(reconnecting).toBeVisible();
    await expect(pairing).toBeVisible();
  } finally {
    await context.setOffline(false);
  }
  await expect(reconnecting).toBeHidden();
  await expect(pairing).toBeVisible();
});

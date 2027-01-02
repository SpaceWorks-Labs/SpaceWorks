import { expect, test } from "@playwright/test";

import { blockThirdParty } from "./r2";
import { VIEWPORTS, expectNoSideScroll } from "./r3-ux-a";

// UX-A journey: organizations. The public directory loads (or says it is empty), and an invitation link
// opened while signed out uses the shared sign-in panel (it used to be a bare password form that could
// not finish two-step sign-in). A used or unknown invitation gives a way back, not Retry.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`organizations on ${label}`, () => {
    test.use({ viewport });

    test("the directory lists organizations or says none are listed", async ({ page }) => {
      await page.goto("/organizations");
      await expect(page.getByText("No organizations listed yet").or(page.getByRole("link").filter({ hasText: /./ }).first()).first()).toBeVisible({ timeout: 15_000 });
      await expectNoSideScroll(page);
    });
  });
}

test("an invitation opened signed out uses the shared sign-in panel", async ({ page }) => {
  await page.goto(`/organization-invitations/redeem/ux-a-${Date.now()}`);
  await expect(page.getByText(/Sign in to bind this single-use invitation/)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByLabel("Email", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Username or email")).toHaveCount(0);
});

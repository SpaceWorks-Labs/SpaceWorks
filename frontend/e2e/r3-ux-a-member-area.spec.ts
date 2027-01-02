import { expect, test } from "@playwright/test";

import { blockThirdParty, memberArea } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce, space } from "./r3-ux-a";

// UX-A journey: the member area and joining. A signed-out visitor gets a way in and no 401 text (the
// payments and archived-payments reads used to print "Authentication credentials were not provided."),
// an active member sees their membership, and a failed membership read recovers with Retry.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`member area on ${label}`, () => {
    test.use({ viewport });

    test("a signed-out visitor is offered sign-in, never a raw refusal", async ({ page }) => {
      await page.goto(space("member"));
      await expect(page.getByRole("button", { name: "Sign in to your account" }).first()).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText("Authentication credentials were not provided.")).toHaveCount(0);
      await expectNoSideScroll(page);
    });

    test("an active member sees their membership on Home", async ({ page }) => {
      await memberArea(page);
      const membership = page.getByRole("main").getByRole("region", { name: "Your membership", exact: true });
      const heading = membership.getByRole("heading", { name: "Membership", exact: true, level: 2 });
      await expect(heading).toBeVisible();
      await expect(heading.locator("..").getByText("Active", { exact: true })).toBeVisible();
      await expectNoSideScroll(page);
    });
  });
}

test("a failed membership read offers Retry and recovers", async ({ page }) => {
  await memberArea(page);
  await failOnce(page, "/api/v1/memberships/me", 503, {}, "GET");
  await page.reload();
  const retry = page.getByRole("button", { name: "Retry" }).first();
  await expect(retry).toBeVisible({ timeout: 15_000 });
  await retry.click();
  await expect(page.getByRole("main").getByRole("heading", { name: "Membership", exact: true, level: 2 })).toBeVisible();
});

test("the payments tab says when nothing is owed, or lists the charges", async ({ page }) => {
  await memberArea(page, "payments");
  await expect(page.getByText("Nothing to pay. You are all settled.").or(page.getByRole("main").getByRole("heading", { name: "Payments", exact: true, level: 1 })).first()).toBeVisible({ timeout: 15_000 });
});

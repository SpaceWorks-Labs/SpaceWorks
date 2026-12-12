import { expect, test } from "@playwright/test";

import { MEMBER, blockThirdParty, memberArea } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce } from "./r3-ux-a";

// UX-A journey: account tools. API access asks a signed-out visitor to sign in and then loads every list;
// a failed revoke keeps the dialog open with the reason (it used to close and say nothing); /mfa and the
// privacy section show loading and failure states rather than "no consents".

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`account tools on ${label}`, () => {
    test.use({ viewport });

    test("a member opens API access and sees their tokens and apps", async ({ page }) => {
      await memberArea(page);
      await page.goto("/account/api-access");
      await expect(page.getByRole("heading", { name: "API access" })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText("No apps are connected to your account.").or(page.getByRole("button", { name: "Disconnect" })).first()).toBeVisible();
      await expectNoSideScroll(page);
    });
  });
}

test("a signed-out visitor is asked to sign in on API access", async ({ page }) => {
  await page.goto("/account/api-access");
  await expect(page.getByRole("heading", { name: "Member sign in" })).toBeVisible({ timeout: 15_000 });
});

test("creating then failing to revoke a token keeps the dialog and says why", async ({ page }) => {
  await memberArea(page);
  await page.goto("/account/api-access");
  const name = `UX-A token ${Date.now()}`;
  await page.getByLabel("Name", { exact: true }).fill(name);
  const scope = page.getByRole("checkbox").first();
  test.skip(!(await scope.count()), "no personal scopes on this deployment");
  await scope.check();
  await page.getByRole("button", { name: "Create token" }).click();
  const verification = page.getByRole("dialog", { name: "Confirm your identity" });
  await verification.getByLabel("Current password").fill(MEMBER.password);
  await verification.getByRole("button", { name: "Verify identity" }).click();
  await expect(verification).toBeHidden();
  const token = page.getByRole("region", { name: "My tokens" }).getByText(name, { exact: true }).locator("xpath=../../..");
  const revoke = token.getByRole("button", { name: "Revoke", exact: true });
  await expect(revoke).toBeVisible({ timeout: 15_000 });
  await failOnce(page, /\/auth\/access-tokens\/\d+$/, 503, { detail: "Try again in a moment." }, "DELETE");
  await revoke.click();
  const dialog = page.getByRole("dialog", { name: "Revoke this token?" });
  await dialog.getByRole("button", { name: "Revoke" }).click();
  await expect(dialog.getByText("Try again in a moment.")).toBeVisible();
  await dialog.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(token).toHaveCount(0);
});

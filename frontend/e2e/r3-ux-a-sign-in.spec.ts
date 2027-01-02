import { expect, test } from "@playwright/test";

import { MEMBER, blockThirdParty, memberArea } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce, space } from "./r3-ux-a";

// UX-A journey: sign-in, sign-up entry and recovery (UIUX-AUDIT-1.0.0). Covers the shared member sign-in
// panel, the unusual-sign-in code step (through uiSignIn), the new "Forgot password?" entry, a refused
// password and an outage on /auth/login.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`sign-in on ${label}`, () => {
    test.use({ viewport });

    test("a member signs in and lands in the member area", async ({ page }) => {
      await memberArea(page);
      await expect(page.getByRole("navigation", { name: label === "phone" ? "Member quick navigation" : "Member portal" })).toBeVisible();
      await expectNoSideScroll(page);
    });
  });
}

test("a wrong password is refused in words and the email is kept", async ({ page }) => {
  await page.goto(space("member"));
  await page.getByRole("button", { name: "Sign in to your account" }).click();
  await page.getByLabel("Email", { exact: true }).fill(MEMBER.email);
  await page.getByLabel("Password", { exact: true }).fill("not-the-password-1");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(page.getByLabel("Email", { exact: true })).toHaveValue(MEMBER.email);
  await expect(page.getByText(/^[a-z_]+$/)).toHaveCount(0); // no raw error code
});

test("Forgot password? leads to recovery, which accepts any address without saying if it exists", async ({ page }) => {
  await page.goto(space("member"));
  await page.getByRole("button", { name: "Sign in to your account" }).click();
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/reset-password$/);
  await page.getByLabel("Email").fill(`nobody-${Date.now()}@e2e.local`);
  await page.getByRole("button", { name: "Request recovery code" }).click();
  await expect(page.getByRole("heading", { name: "Enter your recovery code" })).toBeVisible();
});

test("an outage on sign-in explains itself and the next attempt works", async ({ page }) => {
  await page.goto(space("member"));
  await page.getByRole("button", { name: "Sign in to your account" }).click();
  await failOnce(page, "/api/v1/auth/login", 503, { detail: "The service is briefly unavailable." }, "POST");
  await page.getByLabel("Email", { exact: true }).fill(MEMBER.email);
  await page.getByLabel("Password", { exact: true }).fill(MEMBER.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "briefly unavailable" })).toBeVisible();
  await memberArea(page);
  await expect(page.getByRole("navigation", { name: "Member portal" })).toBeVisible();
});

import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, memberArea, pendingEventCharge } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce, space } from "./r3-ux-a";

// UX-A journey: money owed versus the online rail. With charges on and no rail, a priced registration is
// recorded as owed and the member is told how to pay at the space (never a dead "Pay online"); the
// checkout return page has a real way on; a failed payments read shows once, with Retry.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`money on ${label}`, () => {
    test.use({ viewport });

    test("an owed charge says how to pay, with no online button when there is no rail", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      const { charge } = await pendingEventCharge(staff, await memberApi(request), "UX-A owed");
      expect(charge.online_payment_available ?? false).toBe(false);
      await memberArea(page, "payments");
      await expect(page.getByRole("heading", { name: "Payments" })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText(/Pay at the space|pay at the space/).first()).toBeVisible();
      await expect(page.getByRole("button", { name: "Pay now" })).toHaveCount(0);
      await expectNoSideScroll(page);
    });
  });
}

test("the checkout return page offers a real way on", async ({ page }) => {
  for (const outcome of ["cancelled", "success"]) {
    await page.goto(`/pay/complete?checkout=${outcome}`);
    await expect(page.getByRole("link", { name: "Go home" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Close" })).toHaveCount(0);
  }
});

test("a failed payments read is shown once, with Retry, and recovers", async ({ page }) => {
  await memberArea(page);
  await failOnce(page, /\/member\/makerspaces\/\d+\/payments$/, 503, {}, "GET");
  await page.goto(space("member/payments"));
  const retry = page.getByRole("button", { name: "Retry" });
  await expect(retry.first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("UX-A injected 503")).toHaveCount(1);
  await retry.first().click();
  await expect(page.getByRole("heading", { name: "Payments" }).or(page.getByText("Nothing to pay. You are all settled.")).first()).toBeVisible();
});

test("an expired pay link explains itself", async ({ page }) => {
  await page.goto("/pay/not-a-real-token");
  await expect(page.getByRole("heading", { name: "This payment link has expired" }).or(page.getByText("Couldn't open this link.")).first()).toBeVisible();
});

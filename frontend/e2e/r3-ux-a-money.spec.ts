import { expect, test, type Route } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, memberArea, pendingEventCharge } from "./r2";
import { SEED } from "./helpers";
import { VIEWPORTS, expectNoSideScroll, space } from "./r3-ux-a";

// UX-A journey: money owed versus the online rail. With charges on and no rail, a priced registration is
// recorded as owed and the member is told how to pay at the space (never a dead "Pay online"); the
// checkout return page has a real way on; a failed payments read shows once, with Retry.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`money on ${label}`, () => {
    test.use({ viewport });

    test("an owed charge says how to pay, with no online button when there is no rail", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      const { event, charge } = await pendingEventCharge(staff, await memberApi(request), "UX-A owed");
      expect(charge.online_payment_available ?? false).toBe(false);
      await memberArea(page, "payments");
      const main = page.getByRole("main");
      await expect(main.getByRole("heading", { name: "Payments", exact: true, level: 1 })).toBeVisible({ timeout: 15_000 });
      const owed = main.getByRole("listitem").filter({ has: page.getByText(event.title, { exact: true }) });
      await expect(owed.getByText(/pay at the space/i)).toBeVisible();
      await expect(main.getByRole("button", { name: "Pay now", exact: true })).toHaveCount(0);
      await expect(main.getByRole("link", { name: "Pay now", exact: true })).toHaveCount(0);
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
  const paymentsPath = `/api/v1/member/makerspaces/${SEED.makerspaceId}/payments`;
  const paymentsUrl = (url: URL) => url.pathname === paymentsPath;
  const outage = (route: Route) => route.request().method() === "GET"
    ? route.fulfill({ status: 503, json: { detail: "UX-A injected 503" } })
    : route.fallback();
  await page.route(paymentsUrl, outage);
  await page.goto(space("member/payments"));
  const main = page.getByRole("main");
  const retry = main.getByRole("button", { name: "Retry", exact: true });
  await expect(retry).toBeVisible({ timeout: 15_000 });
  await expect(main.getByText("UX-A injected 503", { exact: true })).toHaveCount(1);
  await page.unroute(paymentsUrl, outage);
  await retry.click();
  await expect(main.getByText("UX-A injected 503", { exact: true })).toHaveCount(0);
  await expect(main.getByRole("heading", { name: "Payments", exact: true, level: 2 })
    .or(main.getByText("Nothing to pay. You are all settled.", { exact: true }))).toBeVisible();
});

test("an expired pay link explains itself", async ({ page }) => {
  await page.goto("/pay/not-a-real-token");
  await expect(page.getByRole("heading", { name: "This payment link has expired" }).or(page.getByText("Couldn't open this link.")).first()).toBeVisible();
});

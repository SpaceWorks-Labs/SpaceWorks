import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, publishedEvent, staffConsole, unique } from "./r2";

// Lane UX-C (decisions 1089/1090), journey "reimbursements and payouts". Happy path: the event's reimbursements
// section opens for the Space Manager with its claims and requests queues, and never shows the raw
// `full_session_required` code of the session-only payout refusal (224c). Gate-off: with travel support off the
// section is not offered. Desktop and 375x812. (The API-token refusal itself is backend census coverage.)

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function eventWithSupport(staff: StaffApi, on: boolean) {
  await staff.installModules("events");
  const keys = (await staff.features()).filter(key => key.startsWith("events.") && /reimburs|travel/.test(key));
  if (on) await staff.setFeatures(keys); else await staff.setFeatures([], keys);
  return { event: await publishedEvent(staff, unique("UXC Travel")), keys };
}

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`reimbursements open with their queues (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const { event, keys } = await eventWithSupport(staff, true);
    test.skip(!keys.length, "travel support is not available in this seed");
    await staffConsole(page, `events?event=${event.id}&eventTab=reimbursements`);
    await expect(page.getByText(/Expense claims|Support request screening/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/full_session_required/)).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("travel support switched off: the section is not offered (gate)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const { event, keys } = await eventWithSupport(staff, false);
  test.skip(!keys.length, "travel support is not available in this seed");
  await staffConsole(page, `events?event=${event.id}&eventTab=reimbursements`);
  await expect(page.getByText("Expense claims")).toHaveCount(0);
  await staff.setFeatures(keys);
});

import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, pendingEventCharge, publishedEvent, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), condition B across the money screens: `charges.enabled`/`charges.<domain>` (is a debt
// recorded at all?) versus `payments` (the online rail). Rail off: debts are recorded and settled offline, and no
// pay link or checkout is offered. Charges off: the domain is free, so no price field and no "record a gift".

type StaffPayment = { id: number; ledger_flags?: { pay_link_available?: boolean } };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("rail off, charges on: the debt is listed with Mark paid and no pay link", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const member = await memberApi(request);
  const { charge } = await pendingEventCharge(staff, member, "UXC Rail Off");
  const row = await staff.get<StaffPayment>(`/admin/makerspace/${staff.makerspaceId}/payments/${charge.id}`).catch(() => null);
  if (row?.ledger_flags) expect(row.ledger_flags.pay_link_available).toBeFalsy();
  for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
    await page.setViewportSize(viewport);
    await staffConsole(page, "payments");
    const line = page.getByRole("row").filter({ has: page.getByLabel(new RegExp(`, charge ${charge.id}$`)) });
    await expect(line.getByRole("button", { name: "Mark paid" })).toBeVisible();
    await line.getByRole("button", { name: /Actions for/ }).click();
    await expect(page.getByRole("menuitem", { name: "Pay link" })).toHaveCount(0);
    await page.keyboard.press("Escape");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBeTruthy();
  }
});

test("event charges off: ticket types take no price and the panel says events are free", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events");
  await staff.setFeatures(["events.ticket_types"], ["charges.events"]);
  const event = await publishedEvent(staff, unique("UXC Free Event"));
  await staffConsole(page, `events?event=${event.id}&eventTab=tickets`);
  const tickets = page.getByRole("region", { name: "Event ticket types" });
  await expect(tickets.getByText("Event charges are off in this space, so events are free.")).toBeVisible({ timeout: 15_000 });
  await expect(tickets.getByLabel("Price")).toHaveCount(0);
  await staff.setFeatures(["charges.events"]);
});

test("donation charges off: Record a gift is withdrawn with the reason (refusal), and comes back when on", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["finance.donations"], ["charges.donations"]);
  await staffConsole(page, "donations/gifts");
  await expect(page.getByText(/not recording donation money right now/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Record a gift" })).toHaveCount(0);
  await staff.setFeatures(["charges.enabled", "charges.donations"]);
  await page.reload();
  await expect(page.getByRole("button", { name: "Record a gift" })).toBeVisible({ timeout: 15_000 });
});

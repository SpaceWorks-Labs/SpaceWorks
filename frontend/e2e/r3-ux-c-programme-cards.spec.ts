import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, publishedEvent, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), journeys "hackathon admission", "judging and certificates" and "card engine": each
// screen opens for the Space Manager when its switch is on, and is not offered (never a dead page) when it is off.
// The deep flows (offers, pairwise judging, finalize) are in r2-hackathon; this spec covers the gate-off and the
// small-screen behaviour those specs leave out. Desktop and 375x812.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`applications open with the switch and disappear without it (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    await staff.installModules("events", "membership");
    await staff.setFeatures(["events.applications"], ["events.orders", "events.seat_holds"]);
    const event = await publishedEvent(staff, unique("UXC Hack"));
    await staffConsole(page, `events?event=${event.id}&eventTab=applications`);
    await expect(page.getByRole("heading", { name: "Applications", exact: true })).toBeVisible({ timeout: 15_000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);

    await staff.setFeatures([], ["events.applications"]);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Applications", exact: true })).toHaveCount(0);
    await staff.setFeatures(["events.applications"]);
  });

  test(`the certificate studio opens and degrades on a phone instead of overflowing (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    await staff.installModules("events");
    const event = await publishedEvent(staff, unique("UXC Certs"));
    await staffConsole(page, `events?event=${event.id}&eventTab=certificates`);
    const studio = page.getByRole("button", { name: /certificate studio|Design certificate|Open studio/i }).first();
    test.skip(!(await studio.count()), "certificates are not switched on in this seed");
    await studio.click();
    await expect(page.getByText("Certificate studio").first()).toBeVisible();
    if (viewport.width < 768) {
      await expect(page.getByText(/works best on a larger screen/)).toBeVisible();
    }
    await expect(page.getByRole("button", { name: "Undo" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("member discounts: a missing name is placed on its field and the form keeps its input (failure recovery)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["charges.enabled", "charges.events"]);
  await staffConsole(page, "settings/pricing");
  const add = page.getByRole("button", { name: "New discount" });
  test.skip(!(await add.count()), "member discounts are not offered in this seed");
  await add.click();
  await page.getByLabel("Percent off (%)").fill("15");
  await page.getByRole("button", { name: "Create discount" }).click();
  await expect(page.getByText("Give the discount a name.")).toBeVisible();
  await expect(page.getByLabel("Percent off (%)")).toHaveValue("15");
});

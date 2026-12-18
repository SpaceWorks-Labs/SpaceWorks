import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, publishedEvent, registerByApi, staffConsole, unique } from "./r2";

// Lane UX-C (decisions 1089/1090), journey "registration queue and staged forms". Happy path: a registration that
// needs approval waits in the event's Registrations, staff approve it and it reads Registered. Refusal/gate-off:
// with stage forms switched off the section is not offered. Failure recovery: a cancelled registration offers Undo
// and comes back. Desktop and 375x812.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`approve a waiting registration, then cancel and undo (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    await staff.installModules("events", "membership");
    await staff.setFeatures([], ["events.orders", "events.applications"]);
    const event = await publishedEvent(staff, unique("UXC Approve"), { registration_requires_approval: true });
    await registerByApi(await memberApi(request), event);

    await staffConsole(page, `events?event=${event.id}&eventTab=registrations`);
    const approve = page.getByRole("button", { name: "Approve", exact: true }).first();
    await expect(approve).toBeVisible({ timeout: 15_000 });
    await approve.click();
    await expect(page.getByText(/Registered/).first()).toBeVisible();

    const cancel = page.getByRole("button", { name: "Cancel registration" }).first();
    await cancel.click();
    const undo = page.getByRole("button", { name: /Undo/ }).first();
    await expect(undo).toBeVisible();
    await undo.click();
    await expect(page.getByRole("button", { name: "Cancel registration" }).first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("stage forms switched off: the section is not offered (gate)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events");
  const features = await staff.features();
  const stageKeys = features.filter(key => key.startsWith("events.") && key.includes("stage"));
  await staff.setFeatures([], stageKeys);
  const event = await publishedEvent(staff, unique("UXC No Stages"));
  await staffConsole(page, `events?event=${event.id}&eventTab=stage-forms`);
  await expect(page.getByRole("heading", { name: /Stage forms|Staged forms/ })).toHaveCount(0);
  if (stageKeys.length) await staff.setFeatures(stageKeys);
});

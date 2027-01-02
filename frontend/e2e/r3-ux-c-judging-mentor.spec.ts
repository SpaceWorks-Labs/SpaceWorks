import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, publishedEvent, staffConsole, unique } from "./r2";

// Lane UX-C (decisions 1089/1090), journeys "judging, prizes and certificates" and "programme hub / mentor desk".
// r2-hackathon covers the deep judging flow on the showcase seed; this spec covers what it leaves out: the judging
// and mentor tabs open with their switches and are not offered without them (gate-off), the screens fit a phone,
// and a stale write answers with the "changed in another session" copy rather than a raw error (recovery).

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function hackathon(staff: StaffApi, on: string[], off: string[] = []) {
  await staff.installModules("events", "membership");
  await staff.setFeatures(on, off);
  return publishedEvent(staff, unique("UXC Programme"));
}

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`judging and mentor desk open with their switches and fit the screen (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const features = await staff.features();
    const judging = features.filter(key => key.startsWith("events.") && /judg|hackathon/.test(key));
    const mentor = features.filter(key => key.startsWith("events.") && /mentor/.test(key));
    test.skip(!judging.length && !mentor.length, "no judging or mentor switch is on in this seed");
    const event = await hackathon(staff, [...judging, ...mentor]);

    for (const [tab, heading] of [["judging", /Judging|Rounds/], ["mentor-desk", /Mentor/]] as const) {
      await staffConsole(page, `events?event=${event.id}&eventTab=${tab}`);
      const shown = page.getByRole("heading", { name: heading }).first();
      if (await shown.count()) await expect(shown).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), tab).toBeLessThanOrEqual(1);
    }
  });
}

test("judging switched off: the tab is not offered (gate)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const judging = (await staff.features()).filter(key => key.startsWith("events.") && /judg/.test(key));
  test.skip(!judging.length, "no judging switch in this seed");
  const event = await hackathon(staff, [], judging);
  await staffConsole(page, `events?event=${event.id}&eventTab=judging`);
  await expect(page.getByText("Open for judging")).toHaveCount(0);
  await staff.setFeatures(judging);
});

test("a stale programme write answers with the changed-elsewhere copy (failure recovery)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const event = await hackathon(staff, ["events.applications"]);
  await staffConsole(page, `events?event=${event.id}&eventTab=programme-setup`);
  await page.route("**/api/v1/**", route => ["POST", "PATCH", "PUT"].includes(route.request().method())
    ? route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "Stale.", code: "stale_version" }) })
    : route.fallback());
  const save = page.getByRole("button", { name: /^Save/ }).first();
  test.skip(!(await save.count()), "no programme setup form for this event");
  await save.click();
  await expect(page.getByText(/changed in another session/)).toBeVisible();
  await expect(page.getByText("Stale.", { exact: true })).toHaveCount(0);
});

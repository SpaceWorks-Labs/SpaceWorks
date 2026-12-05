import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, staffConsole, unique } from "./r2";

// UI-EDIT-B (decision 1121), membership: the waiver edit journey. Publishing a version needs a new label; deactivating
// confirms first and says new members join without one (cancel keeps it). Refusal and recovery: a failed publish
// keeps the typed text, and a retry publishes. 375px and desktop.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function waiverTab(page: import("@playwright/test").Page) {
  await staffConsole(page, "members#waivers");
  const tab = page.getByRole("tab", { name: "Waivers" });
  if (await tab.count()) await tab.click();
  await expect(page.getByLabel("Waiver text")).toBeVisible({ timeout: 15_000 });
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test(`publish a waiver, then deactivate it only after a confirm (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const version = unique("v").slice(0, 60);
    await waiverTab(page);
    await page.getByLabel("Waiver version").fill(version);
    await page.getByLabel("Waiver text").fill("Wear eye protection near the laser.");
    await page.getByRole("button", { name: "Publish waiver" }).click();
    await expect(page.getByRole("button", { name: "Deactivate waiver" })).toBeEnabled();

    await page.getByRole("button", { name: "Deactivate waiver" }).click();
    const dialog = page.getByRole("dialog", { name: "Deactivate the waiver?" });
    await expect(dialog.getByText(/New members join without accepting a waiver/)).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    expect((await staff.get<{ has_waiver: boolean }>(`/admin/makerspaces/${staff.makerspaceId}/waiver`)).has_waiver).toBe(true);

    await page.getByRole("button", { name: "Deactivate waiver" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Deactivate waiver" }).click();
    await expect.poll(async () => (await staff.get<{ has_waiver: boolean }>(`/admin/makerspaces/${staff.makerspaceId}/waiver`)).has_waiver).toBe(false);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("a failed publish keeps the typed waiver and a retry publishes it", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  let failed = false;
  await page.route("**/api/v1/admin/makerspaces/*/waiver", route => {
    if (!failed && route.request().method() === "PUT") { failed = true; return route.fulfill({ status: 503, contentType: "application/json", body: "{}" }); }
    return route.fallback();
  });
  await waiverTab(page);
  const version = unique("r").slice(0, 60);
  await page.getByLabel("Waiver version").fill(version);
  await page.getByLabel("Waiver text").fill("Tie back long hair.");
  await page.getByRole("button", { name: "Publish waiver" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByLabel("Waiver text")).toHaveValue("Tie back long hair.");
  await page.getByRole("button", { name: "Publish waiver" }).click();
  await expect.poll(async () => (await staff.get<{ version: string }>(`/admin/makerspaces/${staff.makerspaceId}/waiver`)).version).toBe(version);
});

import { expect, test, type Page } from "@playwright/test";

import { StaffApi, blockThirdParty, staffConsole, unique } from "./r2";

// UI-EDIT-B (decision 1121), membership: the waiver edit journey. Publishing a version needs a new label; deactivating
// confirms first and says new members join without one (cancel keeps it). Refusal and recovery: a failed publish
// keeps the typed text, and a retry publishes. 375px and desktop.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

type Waiver = { has_waiver: boolean; version?: string };

async function waiverTab(page: Page) {
  await staffConsole(page, "members");
  const tab = page.getByRole("tablist", { name: "Page sections", exact: true })
    .getByRole("tab", { name: "Waivers", exact: true });
  await tab.click();
  const panel = page.getByRole("tabpanel", { name: "Waivers", exact: true });
  await expect(panel.getByRole("textbox", { name: "Waiver text", exact: true })).toBeVisible({ timeout: 15_000 });
  return panel;
}

async function clearTestWaiver(staff: StaffApi, path: string, version: string) {
  const current = await staff.get<Waiver>(path);
  if (current.has_waiver && current.version === version) {
    const cleared = await staff.put<Waiver>(path, { clear: true });
    expect(cleared.has_waiver).toBe(false);
  }
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test(`publish a waiver, then deactivate it only after a confirm (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const path = `/admin/makerspaces/${staff.makerspaceId}/waiver`;
    const version = unique("v").slice(0, 60);
    // seed_e2e publishes "e2e-machine-v1" for the machine journey; publishing a new label supersedes whatever is in force.
    try {
      const panel = await waiverTab(page);
      await panel.getByRole("textbox", { name: "Waiver version", exact: true }).fill(version);
      await panel.getByRole("textbox", { name: "Waiver text", exact: true }).fill("Wear eye protection near the laser.");
      await panel.getByRole("button", { name: "Publish waiver", exact: true }).click();
      await expect.poll(() => staff.get<Waiver>(path)).toMatchObject({ has_waiver: true, version });
      const deactivate = panel.getByRole("button", { name: "Deactivate waiver", exact: true });
      await expect(deactivate).toBeEnabled();

      await deactivate.click();
      const dialog = page.getByRole("dialog", { name: "Deactivate the waiver?", exact: true });
      await expect(dialog.getByText(/New members join without accepting a waiver/)).toBeVisible();
      await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
      expect(await staff.get<Waiver>(path)).toMatchObject({ has_waiver: true, version });

      await deactivate.click();
      await dialog.getByRole("button", { name: "Deactivate waiver", exact: true }).click();
      await expect.poll(async () => (await staff.get<Waiver>(path)).has_waiver).toBe(false);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    } finally {
      await clearTestWaiver(staff, path, version);
    }
  });
}

test("a failed publish keeps the typed waiver and a retry publishes it", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const path = `/admin/makerspaces/${staff.makerspaceId}/waiver`;
  const version = unique("r").slice(0, 60);
  // As above: any waiver already in force (the seed's) is superseded by the new label.
  try {
    let failed = false;
    await page.route(`**/api/v1${path}`, route => {
      if (!failed && route.request().method() === "PUT") {
        failed = true;
        return route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
      }
      return route.fallback();
    });
    const panel = await waiverTab(page);
    const body = panel.getByRole("textbox", { name: "Waiver text", exact: true });
    const publish = panel.getByRole("button", { name: "Publish waiver", exact: true });
    await panel.getByRole("textbox", { name: "Waiver version", exact: true }).fill(version);
    await body.fill("Tie back long hair.");
    await publish.click();
    await expect(panel.getByRole("alert")).toBeVisible();
    await expect(body).toHaveValue("Tie back long hair.");
    await publish.click();
    await expect.poll(() => staff.get<Waiver>(path)).toMatchObject({ has_waiver: true, version });
  } finally {
    await clearTestWaiver(staff, path, version);
  }
});

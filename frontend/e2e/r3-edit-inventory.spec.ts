import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, staffConsole, unique } from "./r2";

// UI-EDIT-A 1.0.0 (decisions 1121, 1123): inventory edits per state. The Start count dialog can be cancelled without
// creating a session; applying an approved count says it can't be undone here; an individual item offers no count
// adjustment (its stock follows its units; INV-FLOWS `individual_stock_is_unit_owned`). Item conversion itself is
// covered by r3-ux-b-inventory-conversion.spec.ts. Runs at 375px and desktop.
// Needs the seeded dev stack: `./scripts/dev.sh e2e r3-edit-inventory`.

type Product = { id: number; name: string };
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`inventory edits at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("Start count can be cancelled, and applying an approved count warns it can't be undone", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      await staff.installModules("stocktake");
      const before = await staff.get<{ count: number }>(`/admin/makerspace/${staff.makerspaceId}/stocktakes?status=`);
      await staffConsole(page, "stocktake");
      await page.getByRole("button", { name: "Start count" }).first().click();
      const start = page.getByRole("dialog", { name: "Start count" });
      await start.getByRole("button", { name: "Cancel" }).click();
      await expect(start).toBeHidden();
      expect((await staff.get<{ count: number }>(`/admin/makerspace/${staff.makerspaceId}/stocktakes?status=`)).count).toBe(before.count);

      // An approved count of its own (superadmin-free path: approval not required by this session).
      const session = await staff.post<{ id: number }>(`/admin/makerspace/${staff.makerspaceId}/stocktakes`, { notes: unique("UIEA count") });
      await staff.post(`/admin/stocktakes/${session.id}/complete`);
      const approve = await staff.call("POST", `/admin/stocktakes/${session.id}/approve`, {}, false);
      test.skip(approve.status >= 400, "this space's count policy does not let the seeded manager approve; apply is covered by vitest");
      await staffConsole(page, `stocktake?session=${session.id}`);
      await page.getByRole("button", { name: "Apply adjustments" }).first().click();
      const confirm = page.getByRole("dialog", { name: /Apply/ });
      await expect(confirm.getByText(/can't be undone here; a later count corrects any mistake/)).toBeVisible();
      await confirm.getByRole("button", { name: "Cancel" }).click();
      if (viewport.width === 375) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
      }
    });
  });
}

test("an individual item offers no count adjustment and the server refuses one with a typed 409", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("asset_units");
  const product = await staff.post<Product>(`/admin/makerspace/${staff.makerspaceId}/inventory`, {
    name: unique("UIEA unit item"), tracking_mode: "individual", total_quantity: 2, available_quantity: 2, is_public: false,
    public_availability_mode: "status_only", show_public_count: false,
  });
  const refused = await staff.call<{ code: string }>("POST", `/admin/inventory/${product.id}/adjust-quantity`, { delta_available: 1, delta_damaged: 0, delta_lost: 0, reason: "UIEA" }, false);
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe("individual_stock_is_unit_owned");
  await staffConsole(page, `inventory?item=${product.id}`);
  await expect(page.getByRole("button", { name: "Adjust quantities" })).toHaveCount(0);
});

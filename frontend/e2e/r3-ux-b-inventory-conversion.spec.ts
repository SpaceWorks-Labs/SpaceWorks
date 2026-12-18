import { expect, test, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { MEMBER, StaffApi, blockThirdParty, memberArea, rowsOf, staffConsole, unique } from "./r2";

// UX-B 1.0.0 (decisions 1091, 1092): converting an item between a count and individual units is an explicit,
// audited action. The edit drawer never PATCHes tracking_mode; it previews what the conversion does (units
// created, blockers, that it cannot be undone) and converts through POST /admin/inventory/<id>/convert-tracking.
// Covered: the happy path at phone and desktop width, a blocked conversion, the refused direct PATCH, a failed
// conversion recovered by retrying, and the role variants (member deep link, view-only custom role).

type Product = { id: number; name: string; tracking_mode: string; total_quantity: number };
type Preview = { current: string; target: string; units_to_create: number; blockers: Array<{ code: string; detail: string }>; allowed: boolean };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function countItem(staff: StaffApi, total = 3): Promise<Product> {
  await staff.installModules("asset_units");
  return staff.post<Product>(`/admin/makerspace/${staff.makerspaceId}/inventory`, {
    name: unique("UXB convert"), tracking_mode: "quantity", total_quantity: total, available_quantity: total, is_public: false,
    public_availability_mode: "status_only", show_public_count: false,
  });
}

async function openItem(page: Page, product: Product) {
  await staffConsole(page, `inventory?item=${product.id}`);
  await expect(page.getByRole("dialog", { name: product.name }).or(page.getByRole("heading", { name: product.name })).first()).toBeVisible({ timeout: 15_000 });
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`conversion at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("a count item becomes individual units after a preview that names the units and says it cannot be undone", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      const product = await countItem(staff);
      await openItem(page, product);
      await expect(page.getByRole("combobox", { name: "Tracking mode" }), "no editable mode select on an existing item").toHaveCount(0);
      await page.getByRole("button", { name: "Change to individual units…" }).click();
      const dialog = page.getByRole("dialog", { name: `Change how ${product.name} is tracked` });
      await expect(dialog.getByText("3 units will be created, each ready for its own QR label.")).toBeVisible();
      await expect(dialog.getByText(/This can't be undone/)).toBeVisible();
      await dialog.getByRole("button", { name: "Convert to individual units" }).click();
      await expect(page.getByRole("complementary", { name: "Notifications" }).getByText(`${product.name} is now tracked as individual units.`, { exact: true })).toBeVisible();
      const units = await staff.get<{ count: number }>(`/admin/inventory/${product.id}/assets`);
      expect(units.count).toBe(3);
      const after = await staff.get<Preview>(`/admin/inventory/${product.id}/convert-tracking`);
      expect(after.current).toBe("individual");
      if (viewport.width === 375) {
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        expect(overflow, "no horizontal page scroll at 375px").toBeLessThanOrEqual(1);
      }
    });
  });
}

test("a direct tracking_mode PATCH is refused with a typed 409 and leaves the item unchanged", async ({ request }) => {
  const staff = await StaffApi.open(request);
  const product = await countItem(staff);
  const refused = await staff.call<{ code: string }>("PATCH", `/admin/inventory/${product.id}`, { tracking_mode: "individual" }, false);
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe("use_conversion_action");
  expect((await staff.get<Preview>(`/admin/inventory/${product.id}/convert-tracking`)).current).toBe("quantity");
});

test("a conversion blocked by an open stocktake names the blocker and offers no live confirm", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("stocktake");
  const product = await countItem(staff);
  const session = await staff.post<{ id: number }>(`/admin/makerspace/${staff.makerspaceId}/stocktakes`, { blind: false, notes: "UXB blocker" });
  await staff.post(`/admin/stocktakes/${session.id}/count-lines`, { product_id: product.id, counted_quantity: 3, condition: "available" });
  await openItem(page, product);
  await page.getByRole("button", { name: "Change to individual units…" }).click();
  const dialog = page.getByRole("dialog", { name: `Change how ${product.name} is tracked` });
  await expect(dialog.getByRole("alert")).toContainText("Resolve these first");
  await expect(dialog.getByRole("alert")).toContainText(/stocktake/i);
  await expect(dialog.getByRole("button", { name: "Convert to individual units" })).toBeDisabled();
});

test("a failed conversion keeps the dialog open with the reason, and a second try succeeds", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const product = await countItem(staff, 2);
  let failOnce = true;
  await page.route(`**/api/v1/admin/inventory/${product.id}/convert-tracking`, async route => {
    if (route.request().method() === "POST" && failOnce) { failOnce = false; await route.fulfill({ status: 503, body: "{}" }); return; }
    await route.continue();
  });
  await openItem(page, product);
  await page.getByRole("button", { name: "Change to individual units…" }).click();
  const dialog = page.getByRole("dialog", { name: `Change how ${product.name} is tracked` });
  await dialog.getByRole("button", { name: "Convert to individual units" }).click();
  await expect(dialog.getByRole("alert")).toBeVisible();
  await dialog.getByRole("button", { name: "Convert to individual units" }).click();
  await expect(page.getByRole("complementary", { name: "Notifications" }).getByText(`${product.name} is now tracked as individual units.`, { exact: true })).toBeVisible();
});

test("a member who deep-links into the inventory console gets no editing controls", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const product = await countItem(staff);
  await memberArea(page, "", MEMBER);
  await page.goto(`/m/${SEED.slug}/admin/inventory?item=${product.id}`);
  await expect(page.getByRole("button", { name: /Change to individual units/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add item" })).toHaveCount(0);
});

test("a view-only custom role sees the item read-only, with no convert, archive or adjust control", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const product = await countItem(staff);
  const role = await staff.call<{ id: number }>("POST", `/admin/makerspaces/${staff.makerspaceId}/roles`,
    { name: unique("UXB viewer"), granted_actions: ["view_inventory"] }, false);
  test.skip(role.status >= 400, `custom roles cannot be created here (${role.status})`);
  const username = unique("uxbviewer").toLowerCase().replace(/[^a-z0-9]/g, "");
  const password = "e2e-pass-12345-UXB";
  const created = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/memberships`,
    { username, email: `${username}@e2e.local`, password, role_ids: [role.body.id] }, false);
  test.skip(created.status >= 400, `a staff account cannot be created here (${created.status})`);
  await staffConsole(page, `inventory?item=${product.id}`, { username, password, email: `${username}@e2e.local` });
  await expect(page.getByText(/Changing it needs the Edit inventory permission/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Change to individual units/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Archive" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add item" })).toHaveCount(0);
  expect(rowsOf(await staff.get<{ results: unknown[] }>(`/admin/inventory/${product.id}/assets`))).toHaveLength(0);
});

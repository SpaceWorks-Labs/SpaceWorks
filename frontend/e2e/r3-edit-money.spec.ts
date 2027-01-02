import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, staffConsole, unique } from "./r2";

// UI-EDIT-B (decision 1121), money: the shop product edit journey. Happy path: rename a product and save. Refusal:
// FLOW-MONEY's `link_held` / `bundle_in_use` 409s read as plain copy naming the blocker, and the typed edit is kept so
// a retry succeeds (failure recovery). Version conflict: a `stale_version` 409 reloads and says so. 375px and desktop.

type Product = { id: number; name: string; variants: { id: number }[] };
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function product(staff: StaffApi): Promise<Product> {
  await staff.installModules("shop");
  await staff.setFeatures(["charges.enabled", "charges.shop"]);
  return staff.post<Product>(`/admin/makerspaces/${staff.makerspaceId}/shop/products/`, {
    name: unique("UIEB Kit"), kind: "merch", is_public: false, is_active: true, variants: [{ name: "Standard", sku: `UIEB-${Date.now().toString(36)}`, price: "50.00" }],
  });
}

function productName(page: import("@playwright/test").Page) {
  return page.getByRole("textbox", { name: "Name", exact: true }).and(page.locator("input:not(fieldset input)"));
}

async function openProduct(page: import("@playwright/test").Page, name: string) {
  await staffConsole(page, "shop/catalogue");
  await page.getByRole("searchbox", { name: "Search products" }).or(page.getByLabel("Search products")).first().fill(name);
  await page.getByText(name, { exact: true }).first().click();
  await expect(productName(page)).toHaveValue(name);
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test(`a held link is refused in plain words, the edit is kept, and a retry saves (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const row = await product(staff);
    let refused = false;
    await page.route(`**/api/v1/admin/shop/products/${row.id}/`, route => {
      if (!refused && route.request().method() === "PATCH") {
        refused = true;
        return route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ code: "link_held", detail: "raw", held: 2 }) });
      }
      return route.fallback();
    });
    await openProduct(page, row.name);
    const renamed = `${row.name} v2`;
    await productName(page).fill(renamed);
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("2 units are held by checkouts in progress. Wait for them to finish, or cancel them, before changing what this item draws on.")).toBeVisible();
    await expect(page.getByText("raw", { exact: true })).toHaveCount(0);
    await expect(productName(page)).toHaveValue(renamed);
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Saved.")).toBeVisible();
    await expect(page.getByRole("heading", { name: renamed, exact: true, level: 1 })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("a version conflict on save says the latest is loaded and keeps the typed name", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const row = await product(staff);
  await page.route(`**/api/v1/admin/shop/products/${row.id}/`, route => route.request().method() === "PATCH"
    ? route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ code: "stale_version", detail: "This item changed." }) })
    : route.fallback());
  await openProduct(page, row.name);
  await productName(page).fill(`${row.name} edited`);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText(/Someone changed this while you were editing/)).toBeVisible();
  await expect(productName(page)).toHaveValue(`${row.name} edited`);
});

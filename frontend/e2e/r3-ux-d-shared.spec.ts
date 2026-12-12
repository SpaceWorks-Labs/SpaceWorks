import { expect, test, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole } from "./r2";

// UX-D (1.0.0 UI/UX audit, scope 2): conditions that cross every lane, checked on real pages.
// 1. A request with no answer shows the app's words (never "Failed to fetch") and recovers with Retry.
// 2. An expired session sends the person to sign-in and back to the page they were on.
// 3. A module switched off removes its navigation entry and its page explains itself.
// 4. Global layout: no horizontal scroll at 375px; a visible focus ring for keyboard users.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

const noHorizontalScroll = async (page: Page) => {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "no horizontal page scroll").toBeLessThanOrEqual(1);
};

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`shared conditions at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("a network failure reads in plain words and Retry recovers", async ({ page }) => {
      await staffConsole(page, "dashboard");
      const roster = /\/api\/v1\/admin\/memberships\?makerspace_id=/;
      await page.route(roster, route => route.abort("internetdisconnected"));
      await page.goto(`/m/${SEED.slug}/admin/members`);
      await expect(page.getByText(/couldn't reach the server|Couldn't load/i).first()).toBeVisible();
      await expect(page.getByText("Failed to fetch")).toHaveCount(0);
      await page.unroute(roster);
      await page.getByRole("button", { name: /Retry|Try again/ }).first().click();
      await expect(page.getByText(/couldn't reach the server/i)).toHaveCount(0);
      await noHorizontalScroll(page);
    });

    test("an expired session goes to sign-in and comes back to the same page", async ({ page }) => {
      await staffConsole(page, "inventory");
      await page.context().clearCookies();
      await page.evaluate(() => { try { sessionStorage.clear(); localStorage.clear(); } catch { /* storage may be blocked */ } });
      await page.goto(`/m/${SEED.slug}/admin/inventory`);
      await expect(page.getByLabel("Email", { exact: true })).toBeVisible({ timeout: 15_000 });
      // Signing in again lands on Inventory, not on the dashboard.
      await staffConsole(page, "inventory");
      await expect(page).toHaveURL(new RegExp(`/m/${SEED.slug}/admin/inventory`));
    });

    test("keyboard focus is visible on the console's first controls", async ({ page }) => {
      await staffConsole(page, "dashboard");
      await page.keyboard.press("Tab");
      const outline = await page.evaluate(() => {
        const active = document.activeElement as HTMLElement | null;
        if (!active || active === document.body) return "none";
        const style = getComputedStyle(active);
        return `${style.outlineStyle} ${style.outlineWidth} ${style.boxShadow}`;
      });
      expect(outline).not.toMatch(/^none 0px none$/);
    });
  });
}

test("a module that is off has no navigation entry, and its deep link explains instead of breaking", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const before = await staff.get<{ enabled_modules: string[]; enabled_features: string[] }>(`/admin/makerspaces/${staff.makerspaceId}`);
  const wasInstalled = before.enabled_modules.includes("shop");
  const shopLink = page.getByRole("navigation", { name: "Staff sections", exact: true })
    .getByRole("link", { name: "Shop", exact: true });
  const uninstall = () => staff.post(`/admin/makerspace/${staff.makerspaceId}/modules/uninstall`, { key: "shop" });
  try {
    await staff.installModules("shop");
    await staffConsole(page, "dashboard");
    await expect(shopLink).toBeVisible();

    await uninstall();
    const refused = await staff.call<{ code: string; module: string }>("GET", `/admin/makerspaces/${staff.makerspaceId}/shop/products/`, undefined, false);
    expect(refused.status).toBe(404);
    expect(refused.body).toMatchObject({ code: "module_disabled", module: "shop" });
    await page.reload();
    await expect(page.getByRole("navigation", { name: "Staff sections", exact: true })).toBeVisible();
    await expect(shopLink).toHaveCount(0);
    await page.goto(`/m/${SEED.slug}/admin/shop`);
    const main = page.getByRole("main");
    await expect(main.getByRole("heading", { name: "Page unavailable", exact: true })).toBeVisible();
    await expect(main.getByText("You don't have permission to view this page, or it isn't enabled for this makerspace.", { exact: true })).toBeVisible();
  } finally {
    if (wasInstalled) await staff.installModules("shop");
    else await uninstall();
    const current = await staff.features();
    await staff.setFeatures(before.enabled_features, current.filter(key => !before.enabled_features.includes(key)));
  }
});

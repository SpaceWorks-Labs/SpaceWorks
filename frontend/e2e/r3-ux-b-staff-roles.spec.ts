import { expect, test, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole, unique, type Account } from "./r2";

// UX-B 1.0.0 condition A for the daily-operations console: the Inventory Manager, the handover desk and a
// view-only custom role each see their own area and nothing that would end in a refusal. Accounts are made per
// run through the memberships API with the space's fixed or custom roles; a deployment that does not allow that
// skips the variant with the reason instead of failing on setup.

type Role = { id: number; slug?: string; name: string };
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function staffWith(staff: StaffApi, pick: (roles: Role[]) => Role | undefined, label: string): Promise<Account | null> {
  const roles = await staff.get<Role[] | { results: Role[] }>(`/admin/makerspaces/${staff.makerspaceId}/roles`);
  const role = pick(Array.isArray(roles) ? roles : roles.results);
  if (!role) return null;
  const username = unique(label).toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, password: "e2e-pass-12345-UXB", email: `${username}@e2e.local` };
  const created = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/memberships`, { ...account, role_ids: [role.id] }, false);
  return created.status < 400 ? account : null;
}

const navLink = (page: Page, name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`roles at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("the Inventory Manager runs inventory but is offered no settings, staff or printing", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      const account = await staffWith(staff, roles => roles.find(role => role.slug === "inventory_manager"), "uxbim");
      test.skip(!account, "the Inventory Manager role cannot be granted here");
      await staffConsole(page, "inventory", account!);
      await expect(page.getByRole("heading", { name: "Inventory", level: 1 })).toBeVisible();
      await expect(page.getByRole("button", { name: "Add item" })).toBeVisible();
      if (viewport.width >= 1024) {
        for (const name of ["Settings", "Staff & roles", "Machines"]) await expect(navLink(page, name)).toHaveCount(0);
      }
      await page.goto(`/m/${SEED.slug}/admin/settings`);
      await expect(page.getByRole("heading", { name: /Space settings|All settings/ })).toHaveCount(0);
    });

    test("the handover desk gets the narrow counter console and no catalogue editing", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      const account = await staffWith(staff, roles => roles.find(role => role.slug === "handover"), "uxbdesk");
      test.skip(!account, "the Handover role cannot be granted here");
      await staffConsole(page, "requests", account!);
      await expect(page.getByRole("heading", { name: "Requests", level: 1 })).toBeVisible();
      await page.goto(`/m/${SEED.slug}/admin/inventory`);
      await expect(page.getByRole("button", { name: "Add item" })).toHaveCount(0);
      await page.goto(`/m/${SEED.slug}/admin/categories`);
      await expect(page.getByRole("heading", { name: "Categories", level: 1 })).toHaveCount(0);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, "no horizontal page scroll").toBeLessThanOrEqual(1);
    });
  });
}

test("a bookings-only custom role gets nothing in inventory, even by deep link", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const role = await staff.call<Role>("POST", `/admin/makerspaces/${staff.makerspaceId}/roles`, { name: unique("UXB bookings"), granted_actions: ["manage_bookings"] }, false);
  test.skip(role.status >= 400, `custom roles cannot be created here (${role.status})`);
  const account = await staffWith(staff, () => role.body, "uxbbook");
  test.skip(!account, "a staff account cannot be created here");
  await staffConsole(page, "", account!);
  await page.goto(`/m/${SEED.slug}/admin/inventory?item=1`);
  await expect(page.getByRole("heading", { name: "Inventory", level: 1 })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Change to individual units|Add item/ })).toHaveCount(0);
});

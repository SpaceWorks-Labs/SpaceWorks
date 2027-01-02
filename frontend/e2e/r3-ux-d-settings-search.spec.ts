import { expect, test, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole, unique, type Account } from "./r2";

// Decision 1093/1094 (UX-D): settings are searchable from the staff-wide Ctrl/Cmd-K search, from the one
// catalog, and each role finds exactly the settings it can open. Accounts are made per run through the
// memberships API with the space's fixed or custom roles; a deployment that refuses that setup skips the
// variant with the reason instead of failing.

type Role = { id: number; slug?: string; name: string };
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function staffWith(staff: StaffApi, pick: (roles: Role[]) => Role | undefined, label: string): Promise<Account | null> {
  const roles = await staff.get<Role[] | { results: Role[] }>(`/admin/makerspaces/${staff.makerspaceId}/roles`);
  const role = pick(Array.isArray(roles) ? roles : roles.results);
  if (!role) return null;
  const username = unique(label).toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, password: "e2e-pass-12345-UXD", email: `${username}@e2e.local` };
  const created = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/memberships`, { ...account, role_ids: [role.id] }, false);
  return created.status < 400 ? account : null;
}

async function openSearch(page: Page) {
  await page.keyboard.press("Control+k");
  const input = page.getByRole("combobox");
  await expect(input).toBeFocused();
  return input;
}
const settingOptions = (page: Page) => page.getByRole("option").filter({ hasText: /^Settings: / });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`settings search at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("the Space Manager finds a field by a synonym and lands focused on it", async ({ page }) => {
      await staffConsole(page, "dashboard");
      const input = await openSearch(page);
      await input.fill("time zone");
      await expect(settingOptions(page).filter({ hasText: "Settings: Time zone" })).toBeVisible();
      // Keyboard only: walk to the field result and press Enter.
      for (let step = 0; step < 12; step += 1) {
        if (await page.getByRole("option", { selected: true }).filter({ hasText: "Settings: Time zone" }).count()) break;
        await page.keyboard.press("ArrowDown");
      }
      await page.keyboard.press("Enter");
      await expect(page).toHaveURL(new RegExp(`/m/${SEED.slug}/admin/settings/general#profile-timezone$`));
      await expect(page.locator("#profile-timezone")).toBeFocused({ timeout: 5_000 });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, "no horizontal page scroll").toBeLessThanOrEqual(1);
    });

    test("an empty search says so instead of showing nothing", async ({ page }) => {
      await staffConsole(page, "dashboard");
      const input = await openSearch(page);
      await input.fill("zzqqxx nothing");
      await expect(page.getByText("No matching commands or results.")).toBeVisible();
    });
  });
}

test("the Inventory Manager finds inventory settings and never printing, staff or space settings", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const account = await staffWith(staff, roles => roles.find(role => role.slug === "inventory_manager"), "uxdim");
  test.skip(!account, "the Inventory Manager role cannot be granted here");
  await staffConsole(page, "inventory", account!);
  const input = await openSearch(page);
  await input.fill("loan");
  await expect(settingOptions(page)).toHaveCount(1);
  await expect(settingOptions(page).first()).toContainText("Inventory settings");
  for (const term of ["staff", "printing", "logo", "currency", "whatsapp"]) {
    await input.fill(term);
    await expect(settingOptions(page), term).toHaveCount(0);
  }
  await input.fill("loan");
  await settingOptions(page).first().click();
  await expect(page).toHaveURL(/\/admin\/inventory\?settings=open/);
  await expect(page.getByRole("dialog", { name: "Inventory settings" })).toBeVisible();
});

test("a custom events-only role finds exactly its area, and a handover-only role finds no settings", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const role = await staff.call<Role>("POST", `/admin/makerspaces/${staff.makerspaceId}/roles`, { name: unique("UXD events"), granted_actions: ["manage_events"] }, false);
  test.skip(role.status >= 400, `custom roles cannot be created here (${role.status})`);
  const account = await staffWith(staff, () => role.body, "uxdevents");
  test.skip(!account, "a staff account cannot be created here");
  await staffConsole(page, "", account!);
  const input = await openSearch(page);
  await input.fill("event");
  await expect(settingOptions(page)).toHaveCount(1);
  await expect(settingOptions(page).first()).toContainText("Event settings");
  for (const term of ["booking", "inventory", "staff", "pricing", "logo"]) {
    await input.fill(term);
    await expect(settingOptions(page), term).toHaveCount(0);
  }

  const desk = await staffWith(staff, roles => roles.find(candidate => candidate.slug === "handover"), "uxddesk");
  test.skip(!desk, "the Handover role cannot be granted here");
  await page.context().clearCookies();
  await staffConsole(page, "requests", desk!);
  const deskInput = await openSearch(page);
  for (const term of ["settings", "loan", "staff", "email"]) {
    await deskInput.fill(term);
    await expect(settingOptions(page), term).toHaveCount(0);
  }
});

import { expect, test, type Page } from "@playwright/test";

import { StaffApi, blockThirdParty, unique } from "./r2";

declare const process: { env: Record<string, string | undefined> };

// UI-EDIT-B (decisions 1121, 1122), platform: superadmin account management. A person with no staff role is looked
// up by exact user name, restricted with a reason (the dialog says what changes), and restored. An account holding a
// staff role offers no access control and says to revoke the roles first (refusal path). Runs only when the stack
// provides a superadmin (E2E_SUPERADMIN_USERNAME / E2E_SUPERADMIN_PASSWORD), like r3-ux-d-platform.

const SUPERADMIN = { username: process.env.E2E_SUPERADMIN_USERNAME ?? "", password: process.env.E2E_SUPERADMIN_PASSWORD ?? "" };
type Role = { id: number; slug?: string };

async function platformSignIn(page: Page, path: string) {
  await page.goto(`${path}${path.includes("?") ? "&" : "?"}context=platform`);
  await page.getByLabel("Username or email").fill(SUPERADMIN.username);
  await page.getByLabel("Password", { exact: true }).fill(SUPERADMIN.password);
  await page.getByRole("button", { name: /Sign in/ }).click();
  await expect(page.locator("[data-app-shell]")).toBeVisible({ timeout: 20_000 });
}

async function person(staff: StaffApi, slug: string, label: string) {
  const roles = await staff.get<Role[] | { results: Role[] }>(`/admin/makerspaces/${staff.makerspaceId}/roles`);
  const role = (Array.isArray(roles) ? roles : roles.results).find(row => row.slug === slug);
  if (!role) return null;
  const username = unique(label).toLowerCase().replace(/[^a-z0-9]/g, "");
  const created = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/memberships`,
    { username, password: "e2e-pass-12345-UIEB", email: `${username}@e2e.local`, role_ids: [role.id] }, false);
  return created.status < 400 ? username : null;
}

async function lookUp(page: Page, username: string) {
  await page.getByRole("tab", { name: "Accounts" }).click();
  await page.getByRole("textbox", { name: "User name" }).fill(username);
  await page.getByRole("button", { name: "Find account" }).click();
  await expect(page.getByText(username, { exact: true }).first()).toBeVisible();
}

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });
test.skip(!SUPERADMIN.username || !SUPERADMIN.password, "set E2E_SUPERADMIN_USERNAME and E2E_SUPERADMIN_PASSWORD to run the platform journeys");

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test(`restrict a person with a reason, then restore access (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const username = await person(await StaffApi.open(request), "member", "uiebacct");
    test.skip(!username, "a member account cannot be created here");
    await platformSignIn(page, "/admin/platform-access");
    await lookUp(page, username!);
    await page.getByRole("button", { name: "Restrict…" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText(/cannot borrow or make new requests/)).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Restrict account" })).toBeDisabled();
    await dialog.getByRole("textbox", { name: "Reason" }).fill("E2E restriction");
    await dialog.getByRole("button", { name: "Restrict account" }).click();
    await expect(page.getByText("Access: restricted")).toBeVisible();
    await page.getByRole("button", { name: "Restore access…" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Restore access" }).click();
    await expect(page.getByText("Access: active")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("an account with a staff role offers no access control and names the next step", async ({ page, request }) => {
  const username = await person(await StaffApi.open(request), "inventory_manager", "uiebstaff");
  test.skip(!username, "a staff account cannot be created here");
  await platformSignIn(page, "/admin/platform-access");
  await lookUp(page, username!);
  await expect(page.getByText(/Revoke them under Staff & roles before restricting or suspending it/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Restrict…" })).toHaveCount(0);
});

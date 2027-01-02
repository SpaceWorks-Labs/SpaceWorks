import { createHmac } from "node:crypto";
import { expect, test, type Page, type APIRequestContext } from "@playwright/test";

import { API_URL, SEED } from "./helpers";
import { StaffApi, apiSignIn, blockThirdParty, staffConsole, unique, type Account } from "./r2";

// UI-EDIT-B (decisions 1121, 1122): the staff editing journey. A Space Manager grants a role to a fresh member, changes
// it (the removal consequence shows before save), revokes it with a reason, sees the last-Space-Manager refusal in
// plain words, and restores. Runs at 375px and desktop. Accounts are made per run through the memberships API; a
// deployment that refuses that skips with the reason instead of failing on setup.

type Role = { id: number; slug?: string; name: string };
type StaffRow = { id: number; user_id: number; username: string; roles: string[]; status: string };
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function memberWith(staff: StaffApi, roleSlug: string, label: string): Promise<(Account & { userId: number }) | null> {
  const roles = await staff.get<Role[] | { results: Role[] }>(`/admin/makerspaces/${staff.makerspaceId}/roles`);
  const role = (Array.isArray(roles) ? roles : roles.results).find(row => row.slug === roleSlug);
  if (!role) return null;
  const username = unique(label).toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, password: "e2e-pass-12345-UIEB", email: `${username}@e2e.local` };
  const created = await staff.call<{ user?: { id: number } }>("POST", `/admin/makerspaces/${staff.makerspaceId}/memberships`, { ...account, role_ids: [role.id] }, false);
  return created.status < 400 && created.body.user ? { ...account, userId: created.body.user.id } : null;
}

const noSideScroll = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
const rowFor = (page: Page, username: string) => page.locator("[data-list-row], li, article").filter({ hasText: username }).first();

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`staff editing at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("grant, change with the consequence shown, revoke with a reason, and restore", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      const person = await memberWith(staff, "member", "uiebgrant");
      test.skip(!person, "a member account cannot be created here");
      const granted = await staff.call<{ staff_role: StaffRow | null }>("POST", `/admin/makerspaces/${staff.makerspaceId}/staff-roles/`,
        { user_id: person!.userId, roles: ["inventory_manager", "handover"], machine_type_ids: [], machine_ids: [] }, false);
      test.skip(granted.status >= 400, `staff roles cannot be granted here (${granted.status})`);

      await staffConsole(page, "users");
      await expect(page.getByRole("heading", { name: "Staff & roles", level: 1 })).toBeVisible();
      const row = rowFor(page, person!.username);
      await row.getByRole("button", { name: "Change roles" }).click();
      const editor = page.getByRole("dialog");
      await editor.getByRole("checkbox", { name: "Handover" }).uncheck();
      await expect(editor.getByText(/loses Handover as soon as you save/)).toBeVisible();
      await editor.getByRole("button", { name: "Save roles" }).click();
      await expect(page.getByText(/Roles updated for/)).toBeVisible();

      await rowFor(page, person!.username).getByRole("button", { name: "Revoke" }).click();
      const revoke = page.getByRole("dialog");
      await revoke.getByLabel("Reason (optional)").fill("Moved to another space");
      await revoke.getByRole("button", { name: "Revoke" }).click();
      await expect(page.getByText(/staff roles were revoked/)).toBeVisible();

      await page.getByRole("checkbox", { name: "Show revoked" }).check();
      await rowFor(page, person!.username).getByRole("button", { name: "Restore" }).click();
      await expect(page.getByText(/staff roles were restored/)).toBeVisible();
      await noSideScroll(page);
    });
  });
}

function authenticatorCode(secret: string, step: number) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = Array.from(secret.replace(/=+$/, ""), character => alphabet.indexOf(character).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map(byte => Number.parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const digest = createHmac("sha1", key).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function enrolledBrowser(request: APIRequestContext, account: Account) {
  const passwordSession = new StaffApi(request, await apiSignIn(request, account), SEED.makerspaceId);
  const { challenge } = await passwordSession.post<{ challenge: string }>("/auth/mfa", { password: account.password });
  const enrollment = await request.post(`${API_URL}/api/v1/auth/mfa/enroll`, { data: { challenge } });
  expect(enrollment.status()).toBe(200);
  const { secret } = await enrollment.json() as { secret: string };

  // Confirm with the previous accepted window so reauthentication can use a fresh code.
  const step = Math.floor(Date.now() / 30_000);
  const confirmed = await request.post(`${API_URL}/api/v1/auth/mfa/confirm`, {
    data: { challenge, code: authenticatorCode(secret, step - 1), factor: "totp" },
  });
  expect(confirmed.status()).toBe(200);
  const { access } = await confirmed.json() as { access: string };
  const browser = new StaffApi(request, access, SEED.makerspaceId);
  await browser.post("/auth/reauth", { password: account.password, code: authenticatorCode(secret, Math.floor(Date.now() / 30_000)) });
  return browser;
}

test("a Space Manager sees their own row read-only, with the reason, and cannot escalate by deep link", async ({ page, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  const path = `/admin/makerspaces/${staff.makerspaceId}/staff-roles/`;
  const refusal = await staff.call<{ code: string }>("GET", path, undefined, false);
  expect(refusal.status).toBe(403);
  expect(refusal.body.code).toBe("mfa_enrollment_required");

  // Use a new manager so enrollment does not end the shared seed actor's MFA grace.
  const username = process.env.E2E_SUPERADMIN_USERNAME;
  const password = process.env.E2E_SUPERADMIN_PASSWORD;
  if (!username || !password) throw new Error("Set E2E_SUPERADMIN_USERNAME and E2E_SUPERADMIN_PASSWORD for the dedicated MFA manager fixture.");
  const platformAccount = { username, password, email: username };
  const platform = await StaffApi.open(request, platformAccount);
  await platform.reauth(platformAccount);
  await staff.reauth();
  const person = await memberWith(staff, "member", "uiea-own-manager");
  expect(person, "create a fresh community person for the staff role").not.toBeNull();
  const granted = await platform.post<{ staff_role: StaffRow }>(path, {
    user_id: person!.userId, roles: ["space_manager"], machine_type_ids: [], machine_ids: [],
  });
  const ownPath = `${path}${granted.staff_role.id}/`;
  try {
    const browser = await enrolledBrowser(page.request, person!);
    const refused = await browser.call<{ code: string }>("PATCH", ownPath, { roles: ["inventory_manager"] }, false);
    expect(refused.status).toBe(403);
    expect(refused.body.code).toBe("self_change");

    await staffConsole(page, "users", person!);
    const own = page.getByRole("main").getByText(person!.username, { exact: true }).locator("xpath=../../..");
    await expect(own.getByText(/This is you|Only the platform administrator/)).toBeVisible();
    await expect(own.getByRole("button", { name: "Change roles", exact: true })).toHaveCount(0);
  } finally {
    await platform.post(`${ownPath}revoke/`, { reason: "E2E fixture cleanup" });
  }
});

test("a refused change keeps the dialog and its input, and explains the refusal in plain words", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const person = await memberWith(staff, "member", "uiebrefuse");
  test.skip(!person, "a member account cannot be created here");
  const granted = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/staff-roles/`,
    { user_id: person!.userId, roles: ["inventory_manager"], machine_type_ids: [], machine_ids: [] }, false);
  test.skip(granted.status >= 400, "staff roles cannot be granted here");
  await staffConsole(page, "users");
  // Recovery path: the first save is refused by the network layer, the dialog keeps the choice, a retry succeeds.
  let failed = false;
  await page.route("**/staff-roles/*/", async route => {
    if (route.request().method() === "PATCH" && !failed) { failed = true; await route.fulfill({ status: 409, contentType: "application/json",
      body: JSON.stringify({ code: "last_manager", detail: "raw server text" }) }); return; }
    await route.continue();
  });
  await rowFor(page, person!.username).getByRole("button", { name: "Change roles" }).click();
  const editor = page.getByRole("dialog");
  await editor.getByRole("checkbox", { name: "Handover" }).check();
  await editor.getByRole("button", { name: "Save roles" }).click();
  await expect(editor.getByText(/Make someone else Space Manager first/)).toBeVisible();
  await expect(editor.getByText("raw server text")).toHaveCount(0);
  await expect(editor.getByRole("checkbox", { name: "Handover" })).toBeChecked();
  await editor.getByRole("button", { name: "Save roles" }).click();
  await expect(page.getByText(/Roles updated for/)).toBeVisible();
});


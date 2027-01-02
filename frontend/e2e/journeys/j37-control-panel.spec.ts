import { expect, test } from "@playwright/test";

import { API_URL, SEED } from "../helpers";
import { StaffApi, blockThirdParty } from "../r2";
import { DESK, expectAudit, newMachine } from "./support-a";

// J37: the Django control panel at /control/ (not the React console): a platform administrator signs in with two
// steps, searches, retires one machine made for this test, and reads the audit entry of it.

test("the platform administrator signs in to /control/, searches, retires a machine and sees it in the audit log", async ({ page, request }, info) => {
  test.setTimeout(180_000);
  const account = SEED.overlap?.control;
  expect(account, "No control-panel account. Seed with `manage.py seed_e2e --overlap` (scripts/dev.sh e2e does).").toBeDefined();
  const staff = await StaffApi.open(request);
  const machine = await newMachine(staff, "Control lathe");
  const origin = new URL(API_URL).origin;
  await page.setViewportSize(DESK);
  await blockThirdParty(page);

  await test.step("a password alone does not open the panel", async () => {
    await page.goto(`${origin}/control/`);
    await expect(page).toHaveURL(/\/control\/login\//);
    await page.locator('input[name="username"]').fill(account!.username);
    await page.locator('input[name="password"]').fill(account!.password);
    await page.locator('form button[type="submit"], form input[type="submit"]').first().click();
    await expect(page).toHaveURL(/\/mfa\/control\//);
    await page.goto(`${origin}/control/machines/machine/`);
    await expect(page, "the list sends an unfinished sign-in back to the second step").toHaveURL(/\/mfa\/control\//);
  });

  await test.step("the second step signs in", async () => {
    // A recovery code works once. The overlap utility sweep uses the first eight; the last two are for this journey.
    await page.getByLabel("Authenticator or recovery code").fill(account!.recovery_codes[8 + info.retry]);
    await page.getByRole("button", { name: "Verify", exact: true }).click();
    await expect(page).toHaveURL(`${origin}/control/`);
    await expect(page.getByTestId("control-home")).toBeVisible();
  });

  await test.step("search finds the machine, and retiring it asks first", async () => {
    await page.goto(`${origin}/control/machines/machine/`);
    const search = page.locator('input[name="q"]');
    await search.fill(machine.name);
    await search.press("Enter");
    await expect(page).toHaveURL(/[?&]q=/);
    const rows = page.locator('input[name="_selected_action"]');
    await expect(rows).toHaveCount(1);
    await rows.check();
    await page.locator('select[name="action"]').selectOption("retire_selected");
    await page.getByRole("button", { name: "Run", exact: true }).click();
    const confirm = page.getByTestId("control-confirm-action");
    await expect(confirm).toContainText(machine.name);
    await confirm.getByRole("button", { name: "Yes, go ahead" }).click();
    await expect(page.getByText("Retired 1 machine(s).")).toBeVisible();
  });

  await test.step("the audit log has the entry", async () => {
    await expectAudit(staff, "machine.retired", machine.id);
    await page.goto(`${origin}/control/audit/auditlog/?${new URLSearchParams({ q: "machine.retired" })}`);
    const entry = page.getByRole("row").filter({ hasText: "machine.retired" })
      .filter({ has: page.getByRole("cell", { name: String(machine.id), exact: true }) });
    await expect(entry.first()).toBeVisible();
  });
});

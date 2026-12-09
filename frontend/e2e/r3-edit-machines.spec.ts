import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole } from "./r2";

// UI-EDIT-A 1.0.0 (decisions 1121, 1123): machine edits per machine status. An idle machine offers Mark running and a
// running one Mark idle; a machine in maintenance offers no quick toggle (it leaves maintenance through its own flow);
// removing an operator asks first and names the access they lose. Runs at 375px and desktop.
// Needs the seeded dev stack: `./scripts/dev.sh e2e r3-edit-machines`.

type Machine = { id: number; name: string; status: string };
/** The machine seed_e2e provisions for the machine journey (same source as machine-journey.spec.ts). */
function machineSeed(): { machine_id: number } {
  const seeded = JSON.parse(readFileSync(process.env.E2E_SEED_FILE ?? fileURLToPath(new URL("./.seed.json", import.meta.url)), "utf8")) as { slug: string; machine_journey?: { machine_id: number } };
  expect(seeded.slug).toBe(SEED.slug);
  expect(seeded.machine_journey, "run the standard seed_e2e command to provision the machine journey").toBeDefined();
  return seeded.machine_journey!;
}
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`machine edits at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("the quick status toggle follows the machine's status", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      await staff.installModules("machines");
      const { machine_id: id } = machineSeed();
      await staff.post(`/admin/machines/${id}/set-status`, { status: "idle" });
      const machine = await staff.get<Machine>(`/admin/machines/${id}`);
      await staffConsole(page, `machines?machine=${id}`);
      const drawer = page.getByRole("dialog", { name: machine.name });
      await drawer.getByRole("button", { name: "Mark running" }).click();
      await expect(drawer.getByRole("button", { name: "Mark idle" })).toBeVisible();
      expect((await staff.get<Machine>(`/admin/machines/${id}`)).status).toBe("running");

      await staff.post(`/admin/machines/${id}/set-status`, { status: "maintenance", reason: "UIEA check" });
      await page.reload();
      await expect(page.getByRole("dialog", { name: machine.name })).toBeVisible();
      await expect(page.getByRole("button", { name: /^Mark (running|idle)$/ })).toHaveCount(0);
      await staff.post(`/admin/machines/${id}/set-status`, { status: "idle" });
      if (viewport.width === 375) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
      }
    });
  });
}

test("removing an operator asks first, and Cancel sends nothing", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("machines", "membership");
  const { machine_id: id } = machineSeed();
  const machine = await staff.get<Machine>(`/admin/machines/${id}`);
  const membership = await staff.membershipOf();
  await staff.reauth();
  await staff.post(`/admin/machines/${id}/operators`, { user_id: membership.user.id, access_level: "operate" });
  await staffConsole(page, `machines?machine=${id}`);
  const drawer = page.getByRole("dialog", { name: machine.name });
  await drawer.getByRole("tab", { name: "Operators" }).click();
  const operators = drawer.getByRole("tabpanel", { name: "Operators" });
  const row = operators.getByText(membership.user.username, { exact: true }).locator("xpath=../../..");
  await row.getByRole("button", { name: /More actions/ }).click();
  await page.getByRole("menuitem", { name: "Remove" }).click();
  const confirm = page.getByRole("dialog", { name: new RegExp(`Remove ${membership.user.username}`) });
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "Cancel" }).click();
  await expect(row.getByText(membership.user.username, { exact: true })).toBeVisible();
  const after = await staff.get<Array<{ user: number; access_level: string }>>(`/admin/machines/${id}/operators`);
  expect(after).toEqual(expect.arrayContaining([expect.objectContaining({ user: membership.user.id, access_level: "operate" })]));
});

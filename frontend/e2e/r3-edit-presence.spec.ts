import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, staffConsole } from "./r2";

// UI-EDIT-A 1.0.0 (decisions 1121, 1123): the presence roster's edit (staff check-out) per state. A checked-in member
// can be checked out only after a confirm that says the visit ends; Cancel leaves them present. Runs at 375px and
// desktop. Needs the seeded dev stack: `./scripts/dev.sh e2e r3-edit-presence`.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`presence edits at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("checking someone out asks first; Cancel keeps them present, Confirm ends the visit", async ({ page, request }) => {
      const staff = await StaffApi.open(request);
      await staff.installModules("presence", "membership");
      const membership = await staff.membershipOf();
      const base = `/admin/makerspace/${staff.makerspaceId}/presence-sessions`;
      await staff.call("POST", `${base}/check-out`, { account_id: membership.user.id }, false);
      await staff.post(`${base}/check-in`, { account_id: membership.user.id, duration_minutes: 60, status: "visiting" });

      await staffConsole(page, "members?section=presence");
      const name = membership.user.display_name || membership.user.username;
      const roster = page.getByRole("region", { name: "Present now", exact: true });
      const checkOut = roster.getByRole("button", { name: `Check out ${name}`, exact: true });
      await checkOut.click();
      const confirm = page.getByRole("dialog", { name: `Check out ${name}?`, exact: true });
      await expect(confirm).toBeVisible();
      await confirm.getByRole("button", { name: "Cancel" }).click();
      await expect(checkOut).toBeVisible();

      await checkOut.click();
      await confirm.getByRole("button", { name: "Check out", exact: true }).click();
      await expect(checkOut).toHaveCount(0);
      const current = await staff.get<{ results: { account_id: number }[] }>(`${base}/current?page=1`);
      expect(current.results.map(row => row.account_id)).not.toContain(membership.user.id);
      if (viewport.width === 375) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
      }
    });
  });
}

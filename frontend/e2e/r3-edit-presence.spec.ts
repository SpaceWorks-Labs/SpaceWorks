import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, staffConsole } from "./r2";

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
      await staff.setFeatures([], ["presence.geofence"]);
      const membership = await staff.membershipOf();
      const base = `/admin/makerspace/${staff.makerspaceId}/presence-sessions`;
      await staff.call("POST", `${base}/check-out`, { account_id: membership.user.id }, false);
      const member = await memberApi(request);
      await member.post(`/public/${SEED.slug}/presence-sessions`, { duration_minutes: 60, status: "visiting", hide_on_display: false });

      await staffConsole(page, "members?section=presence");
      const name = membership.user.display_name || membership.user.username;
      const checkOut = page.getByRole("button", { name: `Check out ${name}` }).first();
      await checkOut.click();
      const confirm = page.getByRole("dialog");
      await expect(confirm).toBeVisible();
      await confirm.getByRole("button", { name: "Cancel" }).click();
      await expect(checkOut).toBeVisible();

      await checkOut.click();
      await page.getByRole("dialog").getByRole("button", { name: /^Check out/ }).click();
      await expect(page.getByRole("button", { name: `Check out ${name}` })).toHaveCount(0);
      if (viewport.width === 375) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
      }
    });
  });
}

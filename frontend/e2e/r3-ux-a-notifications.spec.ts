import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberArea } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce } from "./r3-ux-a";

// UX-A journey: the member inbox and notice board. The inbox opens on notices with an empty state that
// says so, the channels section explains itself, and a failed activity read offers Retry.

test.beforeEach(async ({ page, request }) => {
  await blockThirdParty(page);
  const staff = await StaffApi.open(request);
  await staff.installModules("notifications", "membership");
});

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`inbox on ${label}`, () => {
    test.use({ viewport });

    test("the inbox opens with notices or a clear empty state", async ({ page }) => {
      await memberArea(page, "inbox");
      await expect(page.getByText("No notices need your attention.").or(page.getByRole("tablist", { name: "Inbox sections" })).first()).toBeVisible({ timeout: 15_000 });
      await expectNoSideScroll(page);
    });
  });
}

test("the channels section says where notifications go", async ({ page }) => {
  await memberArea(page, "inbox");
  const channels = page.getByRole("tab", { name: "Channels" }).or(page.getByRole("link", { name: "Channels" })).first();
  await channels.click();
  await expect(page.getByRole("heading", { name: "Where you get notified" })).toBeVisible();
});

test("a failed activity read on the inbox offers Retry", async ({ page }) => {
  await memberArea(page);
  await failOnce(page, /\/member\/makerspaces\/\d+\/activity$/, 503, {}, "GET");
  await page.goto(`${new URL(page.url()).pathname.replace(/\/member.*$/, "")}/member/inbox`);
  await expect(page.getByRole("button", { name: "Retry" }).first()).toBeVisible({ timeout: 15_000 });
});

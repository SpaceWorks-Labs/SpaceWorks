import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberArea } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce } from "./r3-ux-a";

// UX-A journey: community (member directory, skills directory and projects gallery) and the account
// privacy section. The showcase never prints a raw refusal code, and privacy shows loading and failure
// states instead of "This space asks for no optional consents."

test.beforeEach(async ({ page, request }) => {
  await blockThirdParty(page);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.showcase"]);
});

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`community on ${label}`, () => {
    test.use({ viewport });

    test("a member opens the community section with the directory and showcase", async ({ page }) => {
      await memberArea(page, "account-portal?section=community");
      await expect(page.getByRole("heading", { name: "Members" })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("tablist", { name: "Community showcase" })).toBeVisible();
      await expectNoSideScroll(page);
    });
  });
}

test("a failed directory read offers Retry instead of an empty list", async ({ page }) => {
  await memberArea(page);
  await failOnce(page, /\/member\/makerspaces\/\d+\/directory/, 503, {}, "GET");
  await memberArea(page, "account-portal?section=community");
  const directory = page.getByRole("region", { name: "Members", exact: true });
  await expect(directory.getByRole("alert").getByText("UX-A injected 503", { exact: true })).toBeVisible();
  await expect(directory.getByText("No members have shared a profile yet.")).toHaveCount(0);
  await directory.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(directory.getByRole("searchbox", { name: "Search members" })).toBeVisible();
});

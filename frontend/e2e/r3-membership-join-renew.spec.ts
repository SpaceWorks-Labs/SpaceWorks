import { expect, test } from "@playwright/test";

import { API_URL, SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberArea, rowsOf, unique } from "./r2";

// Membership join and renew (membership, L4). A Space Manager publishes a free plan; a visitor
// sees it on the public join page and in the public plans list; the active member then stops
// their renewal from Account > Membership, and it survives a reload. A second sign-up needs a
// fresh email-verified account, which the seed does not create, so the joining half is the
// public side of the funnel (the plan and the join page), not a new account.

type Plan = { id: number; name: string; is_active: boolean };
type PublicPlan = { name: string };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a published plan is offered to visitors and a member can stop their renewal", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.self_service"]);
  const name = unique("E2E Free Plan");
  const plan = await staff.post<Plan>(`/admin/makerspaces/${staff.makerspaceId}/membership-plans`, {
    name, interval: "monthly", amount: "0", currency: "usd", is_active: true,
  });
  expect(plan.is_active).toBe(true);

  await test.step("an anonymous visitor sees the plan in the public list and on the join page", async () => {
    const listed = await request.get(`${API_URL}/api/v1/public/${SEED.slug}/membership-plans`);
    expect(listed.ok()).toBeTruthy();
    const body = await listed.json() as PublicPlan[] | { results: PublicPlan[] };
    expect(rowsOf(body).map((row) => row.name)).toContain(name);
    await page.goto(`/m/${SEED.slug}/join`);
    await expect(page.getByText(name).first()).toBeVisible({ timeout: 15_000 });
  });

  await test.step("the member stops their renewal and sees the confirmation", async () => {
    await memberArea(page, "account?section=membership");
    await page.getByRole("button", { name: "Cancel renewal" }).first().click();
    await page.getByLabel("Reason").fill("E2E: stopping the renewal.");
    await page.getByRole("button", { name: "Confirm cancellation" }).click();
    await expect(page.getByText("Renewal is cancelled. Your current term remains available until it ends.")).toBeVisible({ timeout: 15_000 });
  });

  await test.step("the cancellation is stored, not only shown: it survives a reload", async () => {
    await page.reload();
    await expect(page.getByText("Renewal is cancelled. Your current term remains available until it ends.")).toBeVisible({ timeout: 15_000 });
  });

  await staff.post(`/admin/membership-plans/${plan.id}/archive`, {});
});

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
  await staff.setFeatures(["membership.self_service", "membership.public_plans"]);
  const name = unique("E2E Free Plan");
  const plan = await staff.post<Plan>(`/admin/makerspaces/${staff.makerspaceId}/membership-plans`, {
    name, interval: "monthly", amount: "0", currency: "usd", is_active: true, is_public: true,
  });
  expect(plan.is_active).toBe(true);

  await test.step("an anonymous visitor sees the plan in the public list and on the join page", async () => {
    const listed = await request.get(`${API_URL}/api/v1/public/${SEED.slug}/membership-plans`);
    expect(listed.status(), await listed.text()).toBe(200);
    const body = await listed.json() as PublicPlan[] | { results: PublicPlan[] };
    expect(rowsOf(body).map((row) => row.name)).toContain(name);
    await page.goto(`/m/${SEED.slug}/member`);
    await expect(page.getByText(name).first()).toBeVisible({ timeout: 15_000 });
  });

  await staff.reauth();
  const roles = rowsOf(await staff.get<{ id: number; slug: string }[] | { results: { id: number; slug: string }[] }>(
    `/admin/makerspaces/${staff.makerspaceId}/roles`));
  const role = roles.find(row => row.slug === "member");
  expect(role).toBeDefined();
  const username = unique("e2erenew").replace(/\s/g, "");
  const account = { username, email: `${username}@e2e.local`, password: `E2E-renew-${crypto.randomUUID()}` };
  const membership = await staff.post<{ id: number }>(`/admin/makerspaces/${staff.makerspaceId}/memberships`, {
    ...account, role_ids: [role!.id],
  });
  await staff.post(`/admin/memberships/${membership.id}/terms`, { plan_id: plan.id });
  const membershipSettings = page.getByRole("region", { name: "Membership", exact: true });
  const cancelled = membershipSettings.getByText(
    "Renewal is cancelled. Your current term remains available until it ends.", { exact: true },
  );

  await test.step("the member stops their renewal and sees the confirmation", async () => {
    await memberArea(page, "", account);
    const usernameGate = page.getByRole("dialog", { name: "Choose your username", exact: true });
    await usernameGate.getByRole("textbox", { name: "Username", exact: true }).fill(username);
    await usernameGate.getByRole("button", { name: `Use @${username}`, exact: true }).click();
    await expect(usernameGate).toHaveCount(0);
    await page.goto(`/m/${SEED.slug}/member/account?section=membership`);
    await membershipSettings.getByRole("region", { name: "Cancel renewal", exact: true })
      .getByRole("button", { name: "Cancel renewal…", exact: true }).click();
    await membershipSettings.getByRole("textbox", { name: "Reason", exact: true }).fill("E2E: stopping the renewal.");
    await membershipSettings.getByRole("button", { name: "Confirm cancellation", exact: true }).click();
    await expect(cancelled).toBeVisible({ timeout: 15_000 });
  });

  await test.step("the cancellation is stored, not only shown: it survives a reload", async () => {
    await page.reload();
    await expect(cancelled).toBeVisible({ timeout: 15_000 });
  });

  await staff.post(`/admin/membership-plans/${plan.id}/archive`, {});
});

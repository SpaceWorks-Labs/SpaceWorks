import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, memberArea, rowsOf, unique } from "./r2";

// Donations (finance.donations, charges.donations). A signed-in member gives a gift with no online
// rail on, so it is recorded as money owed; a Space Manager marks it paid offline with a receipt;
// the member sees it Received under My gifts. The donation page itself loads for a visitor and
// offers amount and frequency controls. No provider is involved.

type GiftStatus = { id: number; status: string; amount: string; status_token: string; offline: { instructions: string } | null };
type StaffPayment = { id: number; status: string; amount: string };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member gives a gift, staff settle it offline, and My gifts shows it received", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["finance.donations", "finance.recurring_donations", "charges.enabled", "charges.donations", "billing.documents"], ["payments.donations", "billing.maker_checker"]);
  const member = await memberApi(request);
  const amount = `${40 + Math.floor(Math.random() * 50)}.00`;

  await test.step("the donation page loads for a visitor with its controls", async () => {
    await page.goto(`/m/${SEED.slug}/donate`);
    await expect(page.getByRole("heading", { name: "Support this space" }).or(page.getByRole("heading", { name: "Give to this space" })).first())
      .toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("How much").first()).toBeVisible();
    await expect(page.getByText("How often", { exact: true })).toBeVisible();
    await expect(page.getByText("Online payment is off here: you'll see how to pay the space directly.")).toBeVisible();
  });

  const gift = await member.post<GiftStatus>(`/public/${SEED.slug}/donations/give`, { amount, note: unique("E2E gift") });
  expect(gift.status).toBe("pending");
  expect(gift.offline, "with no online rail the gift says how to pay the space").toBeTruthy();

  await test.step("staff mark the gift paid offline with a receipt", async () => {
    const payments = rowsOf(await staff.get<StaffPayment[] | { results: StaffPayment[] }>(
      `/admin/makerspace/${staff.makerspaceId}/payments?status=pending`));
    const charge = payments.find((row) => Number(row.amount) === Number(amount));
    expect(charge, `a pending charge of ${amount} exists`).toBeTruthy();
    await staff.post(`/admin/makerspace/${staff.makerspaceId}/payments/${charge!.id}/mark-offline`, {
      settlement: { method: "cash", reference: unique("E2E-GIFT").replace(/\s+/g, "-"), received_at: new Date(Date.now() - 60_000).toISOString() },
    });
  });

  await test.step("the member sees the gift Received", async () => {
    const mine = await member.get<GiftStatus[]>(`/member/makerspaces/${member.makerspaceId}/donations`);
    expect(mine.find((row) => row.id === gift.id)?.status).toBe("paid");
    await memberArea(page);
    await expect(page.getByRole("heading", { name: "My gifts" })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Received").first()).toBeVisible();
  });
});

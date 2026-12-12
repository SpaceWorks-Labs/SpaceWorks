import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, memberArea, unique } from "./r2";

// Donations (finance.donations, charges.donations). A signed-in member gives a gift with no online
// rail on, so it is recorded as money owed; a Space Manager marks it paid offline with a receipt;
// the member sees it Received under My gifts. The donation page itself loads for a visitor and
// offers amount and frequency controls. No provider is involved.

type GiftStatus = { id: number; status: string; receipt_number: string; offline: { instructions: string } | null };
type StaffGift = { id: number; payment_id: number | null; payment_status: string; amount: string };
type StaffPayment = { id: number; status: string; subject_type: string; subject_id: number; settlement: { reference: string } };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member gives a gift, staff settle it offline, and My gifts shows it received", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const before = await staff.get<{ enabled_modules: string[]; enabled_features: string[] }>(`/admin/makerspaces/${staff.makerspaceId}`);
  expect(before.enabled_modules, "the seed enables the member area").toContain("membership");
  const on = ["finance.donations", "finance.recurring_donations", "charges.enabled", "charges.donations", "billing.documents"];
  const off = ["payments.donations", "billing.maker_checker"];
  const giftsPath = `/admin/makerspace/${staff.makerspaceId}/donations`;
  const pendingGifts = () => staff.get<StaffGift[]>(`${giftsPath}?status=pending`);
  let giftId: number | undefined;
  try {
    await staff.setFeatures(on, off);
    const member = await memberApi(request);
    const amount = `${40 + Math.floor(Math.random() * 50)}.00`;

    await test.step("the donation page loads for a visitor with its controls", async () => {
      await page.goto(`/m/${SEED.slug}/donate`);
      await expect(page.getByRole("heading", { name: "Support this space", exact: true })
        .or(page.getByRole("heading", { name: "Give to this space", exact: true }))).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText("How much").first()).toBeVisible();
      await expect(page.getByText("How often", { exact: true })).toBeVisible();
      await expect(page.getByText("Online payment is off here: you'll see how to pay the space directly.", { exact: true })).toBeVisible();
    });

    const gift = await member.post<GiftStatus>(`/public/${SEED.slug}/donations/give`, { amount, note: unique("E2E gift") });
    giftId = gift.id;
    expect(gift.status).toBe("pending");
    expect(gift.offline, "with no online rail the gift says how to pay the space").toBeTruthy();

    await test.step("staff mark the gift paid offline with a receipt", async () => {
      const waiting = (await pendingGifts()).find(row => row.id === gift.id);
      expect(waiting, "the new gift has a pending payment").toMatchObject({ payment_id: expect.any(Number), payment_status: "pending" });
      expect(Number(waiting!.amount)).toBe(Number(amount));

      const paymentId = waiting!.payment_id;
      const reference = unique("E2E-GIFT").replace(/\s+/g, "-");
      const settled = await staff.call<StaffPayment>("POST", `/admin/makerspace/${staff.makerspaceId}/payments/${paymentId}/mark-offline`, {
        settlement: { method: "cash", reference, received_at: new Date(Date.now() - 60_000).toISOString() },
      });
      expect(settled.status).toBe(200);
      expect(settled.body).toMatchObject({
        id: paymentId, status: "paid_offline", subject_type: "donation", subject_id: gift.id, settlement: { reference },
      });
    });

    await test.step("the member sees the gift Received", async () => {
      const mine = await member.get<GiftStatus[]>(`/member/makerspaces/${member.makerspaceId}/donations`);
      const received = mine.find(row => row.id === gift.id);
      expect(received?.status).toBe("paid");
      expect(received?.receipt_number).toBeTruthy();
      await memberArea(page);
      const gifts = page.getByRole("region", { name: "My gifts", exact: true });
      await expect(gifts.getByRole("heading", { name: "My gifts", exact: true })).toBeVisible({ timeout: 15_000 });
      const row = gifts.getByText(`Receipt ${received!.receipt_number}`, { exact: true }).locator("xpath=../../..");
      await expect(row.getByText("Received", { exact: true })).toBeVisible();
    });
  } finally {
    try {
      if (giftId !== undefined && (await pendingGifts()).some(row => row.id === giftId)) {
        await staff.post(`${giftsPath}/${giftId}/cancel`);
      }
    } finally {
      await staff.setFeatures(
        off.filter(key => before.enabled_features.includes(key)),
        on.filter(key => !before.enabled_features.includes(key)),
      );
    }
  }
});

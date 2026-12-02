import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), journey "donations, tax receipts and the donor wall" from the staff side. Happy path:
// a gift handed over in person is recorded with its receipt, and a member's waiting gift is marked received with
// the date the money actually arrived (not "now"). Refusal: a gift with no giver name is refused on the field and
// the typed amount is kept. Desktop and 375x812. r3-donations covers the member and visitor pages.

type Gift = { id: number; status: string; amount: string };
type StaffPayment = { id: number; status: string; amount: string; settlement: { received_at: string } | null };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`desk gift and a waiting gift marked received on its real date (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    await staff.installModules("membership");
    await staff.setFeatures(["finance.donations", "charges.enabled", "charges.donations"], ["payments.donations", "billing.maker_checker"]);
    const donor = unique("UXC Giver");

    await staffConsole(page, "donations/gifts");
    await page.getByRole("button", { name: "Record a gift" }).click();
    const form = page.getByRole("dialog", { name: "Record a gift received in person" });
    await form.getByLabel("Amount").fill("75");
    await form.getByRole("button", { name: "Record gift" }).click();
    await expect(form.getByLabel("Amount")).toHaveValue("75");
    await form.getByLabel("Giver's name").fill(donor);
    await form.getByRole("button", { name: "Record gift" }).click();
    await expect(form).toBeHidden();
    await expect(page.getByText(new RegExp(`75\\.00 · ${donor}`))).toBeVisible();

    const member = await memberApi(request);
    const amount = `${60 + Math.floor(Math.random() * 30)}.00`;
    const gift = await member.post<Gift>(`/public/${SEED.slug}/donations/give`, { amount, note: unique("UXC waiting") });
    expect(gift.status).toBe("pending");
    await page.reload();
    const row = page.getByRole("listitem").filter({ hasText: new RegExp(amount.replace(".", "\\.")) }).first();
    await row.getByRole("button", { name: "Mark received" }).click();
    await row.getByLabel("Received").fill("2026-11-20T09:15");
    await row.getByRole("button", { name: "Record as received" }).click();
    await expect(row.getByText("Received")).toBeVisible();
    const payments = await staff.get<StaffPayment[] | { results: StaffPayment[] }>(`/admin/makerspace/${staff.makerspaceId}/payments?status=paid_offline`);
    const paid = (Array.isArray(payments) ? payments : payments.results).find(p => Number(p.amount) === Number(amount));
    expect(paid?.settlement?.received_at.slice(0, 10)).toBe("2026-11-20");
  });
}

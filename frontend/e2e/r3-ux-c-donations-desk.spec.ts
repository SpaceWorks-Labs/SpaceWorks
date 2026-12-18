import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, rowsOf, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), journey "donations, tax receipts and the donor wall" from the staff side. Happy path:
// a gift handed over in person is recorded with its receipt, and a member's waiting gift is marked received with
// the date the money actually arrived (not "now"). Refusal: a gift with no giver name is refused on the field and
// the typed amount is kept. Desktop and 375x812. r3-donations covers the member and visitor pages.

type Gift = { id: number; status: string; amount: string };
type StaffGift = { id: number; payment_id: number; donor_name: string; currency: string };
type StaffPayment = { id: number; status: string; settlement: { received_at: string; reference: string } | null };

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
    const gifts = await staff.get<StaffGift[]>(`/admin/makerspace/${staff.makerspaceId}/donations?status=pending`);
    const waiting = gifts.find(row => row.id === gift.id);
    expect(waiting, "the new gift is in the waiting list").toBeDefined();
    const label = new Intl.NumberFormat("en-US", { style: "currency", currency: waiting!.currency }).format(Number(amount));
    const row = page.getByText(`${label} · ${waiting!.donor_name}`, { exact: true }).locator("xpath=../../..").first();
    await row.getByRole("button", { name: "Mark received", exact: true }).click();
    const receipt = row.getByRole("form", { name: "Mark this gift received", exact: true });
    const received = await receipt.getByLabel("Received").inputValue();
    const earlier = new Date(new Date(received).getTime() - 86_400_000);
    const local = new Date(earlier.getTime() - earlier.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
    const reference = unique("UXC receipt");
    await receipt.getByLabel("Received").fill(local);
    await receipt.getByLabel("Reference (optional)", { exact: true }).fill(reference);
    await receipt.getByRole("button", { name: "Record as received", exact: true }).click();
    await expect(receipt).toBeHidden();
    await expect(row.getByText("Received", { exact: true })).toBeVisible();
    const payments = rowsOf(await staff.get<StaffPayment[] | { results: StaffPayment[] }>(
      `/admin/makerspace/${staff.makerspaceId}/payments?status=paid_offline`));
    const paid = payments.find(payment => payment.id === waiting!.payment_id);
    expect(paid?.status).toBe("paid_offline");
    expect(paid?.settlement?.reference).toBe(reference);
    expect(new Date(paid!.settlement!.received_at).toISOString()).toBe(earlier.toISOString());
  });
}

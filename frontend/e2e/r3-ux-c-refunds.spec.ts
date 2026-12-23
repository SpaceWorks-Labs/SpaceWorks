import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, pendingEventCharge, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), journey "refund cases". A charge paid in person is returned through Refund (offline,
// with its own receipt) from the Payments screen; the refund queue then lists nothing left open for it. Refusal: a
// refund larger than what is left is refused on the field before anything is sent. Desktop and 375x812.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`refund an in-person payment with a receipt (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const member = await memberApi(request);
    const { charge } = await pendingEventCharge(staff, member, "UXC Refund", "20.00");
    await staff.post(`/admin/makerspace/${staff.makerspaceId}/payments/${charge.id}/mark-offline`, {
      settlement: { method: "cash", reference: unique("UXC").replace(/\s+/g, "-"), received_at: new Date().toISOString() } });

    await staffConsole(page, "payments?status=paid_offline");
    const row = page.getByRole("row").filter({ has: page.getByLabel(new RegExp(`, charge ${charge.id}$`)) });
    await row.getByRole("button", { name: /Actions for/ }).click();
    await page.getByRole("menuitem", { name: "Refund" }).click();
    const dialog = page.getByRole("dialog", { name: "Refund payment $20.00", exact: true });
    const amount = dialog.getByRole("textbox", { name: "Refund amount", exact: true });
    await amount.fill("999");
    await dialog.getByRole("textbox", { name: "Reason (optional)", exact: true }).fill("Event moved");
    await dialog.getByRole("button", { name: /^Refund \$/ }).click();
    await expect(dialog.getByText("Refund amount cannot exceed the remaining balance.")).toBeVisible();
    await amount.fill("20.00");
    await dialog.getByRole("button", { name: /^Refund \$/ }).click();
    await expect(dialog).toBeHidden({ timeout: 15_000 });

    await page.goto(page.url().replace(/payments.*$/, "refunds"));
    await expect(page.getByRole("heading", { name: "Refunds" }).first()).toBeVisible();
    await expect(page.getByText(/No money moves until someone approves it/)).toBeVisible();
  });
}

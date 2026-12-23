import { expect, test, type Page } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, pendingEventCharge, rowsOf, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), journey "manual settlement": a pending charge is settled with a receipt (method,
// reference, received date), the receipt is corrected as an appended `amends` row, and a second charge is waived
// only after the confirmation that says it cannot be undone. Failure recovery: a charge settled behind the screen's
// back answers 409 and the list refreshes. Runs at desktop and at 375x812. No provider is contacted.

type StaffPayment = { id: number; status: string; settlement: { method: string; reference: string; corrected?: boolean } | null };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

const rowFor = (page: Page, id: number) => page.getByRole("row").filter({ has: page.getByLabel(new RegExp(`, charge ${id}$`)) });

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`settle with a receipt, correct it, and waive only after confirming (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const member = await memberApi(request);
    const { charge } = await pendingEventCharge(staff, member, "UXC Settle");
    const reference = unique("UXC-RCPT").replace(/\s+/g, "-");

    await test.step("Mark paid opens the receipt; the date is required", async () => {
      await staffConsole(page, "payments");
      const row = rowFor(page, charge.id);
      await expect(row).toBeVisible();
      await row.getByRole("button", { name: "Mark paid" }).click();
      const dialog = page.getByRole("dialog", { name: "Record payment" });
      await expect(dialog.getByText(/kept as a permanent receipt/)).toBeVisible();
      await dialog.getByLabel("Received").fill("");
      await expect(dialog.getByRole("alert")).toHaveText(/Enter the date and time the money was received/);
      await expect(dialog.getByRole("button", { name: "Save receipt" })).toBeDisabled();
      await dialog.getByLabel("Received").fill("2026-11-20T10:30");
      await dialog.getByLabel("Reference").fill(reference);
      await dialog.getByRole("button", { name: "Save receipt" }).click();
      await expect(dialog).toBeHidden();
    });

    await test.step("the correction is appended, never an edit in place", async () => {
      await page.getByRole("link", { name: /^Paid in person/ }).click();
      const row = rowFor(page, charge.id);
      await row.getByRole("button", { name: /Actions for/ }).click();
      await page.getByRole("menuitem", { name: "Correct receipt" }).click();
      const dialog = page.getByRole("dialog", { name: "Correct the receipt" });
      await expect(dialog.getByText(/original receipt is kept and this correction is added after it/)).toBeVisible();
      await dialog.getByLabel("Reference").fill(`${reference}-FIX`);
      await dialog.getByRole("button", { name: "Save correction" }).click();
      await expect(dialog).toBeHidden();
      await expect(row.getByText("Corrected")).toBeVisible();
    });

    const settled = rowsOf(await staff.get<StaffPayment[] | { results: StaffPayment[] }>(
      `/admin/makerspace/${staff.makerspaceId}/payments?status=paid_offline`)).find(row => row.id === charge.id);
    expect(settled?.settlement?.reference).toBe(`${reference}-FIX`);

    await test.step("waiving asks first, and Keep it owed sends nothing", async () => {
      const second = await pendingEventCharge(staff, member, "UXC Waive");
      await page.getByRole("link", { name: /^To collect/ }).click();
      const row = rowFor(page, second.charge.id);
      await row.getByRole("button", { name: /Actions for/ }).click();
      await page.getByRole("menuitem", { name: "Waive" }).click();
      const confirm = page.getByRole("dialog", { name: "Waive this charge?" });
      await expect(confirm.getByText(/This cannot be undone/)).toBeVisible();
      await confirm.getByRole("button", { name: "Keep it owed" }).click();
      await expect(row).toBeVisible();
      await row.getByRole("button", { name: /Actions for/ }).click();
      await page.getByRole("menuitem", { name: "Waive" }).click();
      await page.getByRole("dialog", { name: "Waive this charge?" }).getByRole("button", { name: "Waive" }).click();
      await expect(row).toHaveCount(0);
    });
  });
}

test("a charge settled elsewhere answers 409 and the list refreshes (failure recovery)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const member = await memberApi(request);
  const { charge } = await pendingEventCharge(staff, member, "UXC Conflict");
  await staffConsole(page, "payments");
  const row = rowFor(page, charge.id);
  await expect(row).toBeVisible();
  await staff.post(`/admin/makerspace/${staff.makerspaceId}/payments/${charge.id}/waive`, {});
  await row.getByRole("button", { name: /Actions for/ }).click();
  await page.getByRole("menuitem", { name: "Waive" }).click();
  await page.getByRole("dialog", { name: "Waive this charge?" }).getByRole("button", { name: "Waive" }).click();
  await expect(page.getByText("Someone else updated this charge. Refreshed.")).toBeVisible();
  await expect(row).toHaveCount(0);
});

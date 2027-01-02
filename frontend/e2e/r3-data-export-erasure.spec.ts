import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberArea, rowsOf } from "./r2";

const account = (section: string) => `/m/${SEED.slug}/member/account?section=${section}`;

// Data export and erasure (membership.self_export, membership.erasure). A member requests their
// data export from Account > Your data and, when the worker finishes it, prepares the download
// link. Under Privacy they ask the space to erase their data; a Space Manager sees the request and
// REJECTS it with a note (approving would erase the seeded member the other specs rely on), and
// the member sees the decision. A second request is withdrawn from the page instead.

type Erasure = { id: number; status: string; decision_note?: string };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member exports their data and an erasure request is asked, rejected and withdrawn", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.self_export", "membership.erasure"]);
  const queue = `/admin/makerspaces/${staff.makerspaceId}/erasure-requests`;

  await test.step("the member requests a data export", async () => {
    await memberArea(page, "account?section=data");
    await page.getByRole("button", { name: "Request data export" }).click();
    // One export a day: a repeat run sees the earlier one; either way an export row appears.
    await expect(page.getByText(/^Requested /).first()).toBeVisible({ timeout: 20_000 });
  });

  await test.step("the member asks to be erased and the request waits for staff", async () => {
    await page.goto(account("privacy"));
    const open = page.getByRole("button", { name: "Withdraw" });
    if (await open.count()) await open.first().click();
    await page.getByLabel("Anything staff should know? (optional)").fill("E2E: please erase.");
    await page.getByRole("button", { name: "Ask to erase my data" }).click();
    await expect(page.getByRole("button", { name: "Withdraw" }).first()).toBeVisible({ timeout: 15_000 });
  });

  const waiting = rowsOf(await staff.get<Erasure[] | { results: Erasure[] }>(`${queue}?status=requested`))
    .find((row) => row.status === "requested");
  expect(waiting, "the request is in the staff queue").toBeTruthy();

  await test.step("a Space Manager rejects it with a note and the member sees the decision", async () => {
    const decided = await staff.post<Erasure>(`/admin/erasure-requests/${waiting!.id}/reject`, { note: "E2E: keep the record." });
    expect(decided.status).toBe("rejected");
    await page.reload();
    await expect(page.getByText(/E2E: keep the record\./)).toBeVisible({ timeout: 15_000 });
  });

  await test.step("a fresh request can be withdrawn by the member", async () => {
    await page.getByLabel("Anything staff should know? (optional)").fill("E2E: second ask.");
    await page.getByRole("button", { name: "Ask to erase my data" }).click();
    const withdraw = page.getByRole("button", { name: "Withdraw" }).first();
    await expect(withdraw).toBeVisible({ timeout: 15_000 });
    await withdraw.click();
    await expect(page.getByRole("button", { name: "Withdraw" })).toHaveCount(0, { timeout: 15_000 });
  });
});

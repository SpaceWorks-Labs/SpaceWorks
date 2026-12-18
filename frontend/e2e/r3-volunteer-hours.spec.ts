import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, memberArea, rowsOf, unique } from "./r2";

// Volunteer hours (membership.volunteer_credit). A member logs time from Home, it waits for
// approval, a Space Manager approves it, and the member sees it approved. A second entry is
// rejected, so the refusal path is walked too.

type Entry = { id: number; status: string; minutes: number; description: string };
type Page<T> = { results: T[] };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member logs volunteer hours and staff approve one and reject another", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.volunteer_credit"]);
  const label = unique("E2E bench tidy");
  const today = new Date().toISOString().slice(0, 10);

  await test.step("the member logs 90 minutes and the entry waits for approval", async () => {
    await memberArea(page);
    await page.getByRole("heading", { name: "Volunteering" }).scrollIntoViewIfNeeded();
    await page.getByLabel("Minutes").fill("90");
    await page.getByLabel("Day").fill(today);
    await page.getByLabel("What you did (optional)").fill(label);
    await page.getByRole("button", { name: "Send for approval" }).click();
    await expect(page.getByText(label)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Waiting for approval").first()).toBeVisible();
  });

  const pending = async () => rowsOf(await staff.get<Page<Entry>>(
    `/admin/makerspaces/${staff.makerspaceId}/volunteer-hours?status=pending&page=1`)).find((row) => row.description === label);
  const entry = await pending();
  expect(entry, "the entry reaches the staff queue").toBeTruthy();
  expect(entry!.minutes).toBe(90);

  await test.step("a Space Manager approves it and the member sees Approved", async () => {
    const decided = await staff.post<Entry>(`/admin/makerspaces/${staff.makerspaceId}/volunteer-hours/${entry!.id}/decide`, { approve: true, note: "E2E: thanks." });
    expect(decided.status).toBe("approved");
    await page.reload();
    await expect(page.getByText("Approved").first()).toBeVisible({ timeout: 15_000 });
  });

  await test.step("a second entry can be rejected", async () => {
    const member = await memberApi(request);
    const second = await member.post<Entry>(`/member/makerspaces/${member.makerspaceId}/volunteer-hours`, {
      minutes: 30, worked_on: today, description: `${label} (second)`,
    });
    expect(second.status).toBe("pending");
    const rejected = await staff.post<Entry>(`/admin/makerspaces/${staff.makerspaceId}/volunteer-hours/${second.id}/decide`, { approve: false, note: "E2E: not on the rota." });
    expect(rejected.status).toBe("rejected");
  });
});

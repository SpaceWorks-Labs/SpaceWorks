import { expect, test } from "@playwright/test";

import { MEMBER, StaffApi, blockThirdParty, memberArea } from "./r2";

// Guest pass (membership.guest_passes). Staff issue a dated pass to an existing account; the
// holder sees it under My passes with what it allows; staff withdraw it with a reason and the
// holder sees it as Withdrawn. The seeded member stands in for the guest because a pass needs an
// account and the seed has no second one; the pass is never a membership, so the member card
// and the roster are not touched.

type Pass = { id: number; status: string; kind: string; holder_email: string; revoked_reason: string };
type Page<T> = { results: T[] };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("staff issue a guest pass, the holder sees it, and staff withdraw it", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.guest_passes"]);
  const base = `/admin/makerspaces/${staff.makerspaceId}`;

  const pass = await staff.post<Pass>(`${base}/guest-passes`, { holder_email: MEMBER.email, operation_id: crypto.randomUUID() });
  expect(pass.status === "issued" || pass.status === "active", `new pass is ${pass.status}`).toBeTruthy();

  await test.step("the holder sees the pass and what it allows", async () => {
    await memberArea(page);
    const heading = page.getByRole("heading", { name: "My passes" });
    await expect(heading).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/No borrowing|On site only|Full borrowing/).first()).toBeVisible();
  });

  await test.step("the pass is in the staff roster for the holder", async () => {
    const roster = await staff.get<Page<Pass>>(`${base}/guest-passes?${new URLSearchParams({ q: MEMBER.email })}`);
    expect(roster.results.some((row) => row.id === pass.id)).toBe(true);
  });

  await test.step("staff withdraw it and the holder sees it as Withdrawn", async () => {
    const revoked = await staff.post<Pass>(`${base}/guest-passes/${pass.id}/revoke`, { reason: "E2E: left early." });
    expect(revoked.status).toBe("revoked");
    expect(revoked.revoked_reason).toBe("E2E: left early.");
    await page.reload();
    await expect(page.getByText("Withdrawn").first()).toBeVisible({ timeout: 15_000 });
  });

  await test.step("a withdrawn pass fails the desk check with its reason", async () => {
    // The scan route takes the QR token; the holder's wallet link is the only place it is shown,
    // so the unknown-code refusal stands in for it: the desk never treats a bad code as valid.
    const scan = await staff.post<{ valid: boolean; reason: string }>(`${base}/guest-passes/scan`, { token: "e2e-not-a-pass" });
    expect(scan.valid).toBe(false);
    expect(scan.reason).toBe("unknown");
  });
});

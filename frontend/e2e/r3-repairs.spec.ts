import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, rowsOf, staffConsole, unique } from "./r2";

// Repairs (inventory.repairs). A Space Manager opens a repair job on the seeded drill, assigns it
// to themselves, starts it, logs a visit, marks it fixed with what was done, and closes it. The
// Repairs queue in the console lists it along the way. A second job is rejected with a reason.

type Product = { id: number; name: string };
type Issue = { id: number; title: string; state: string };
type Page<T> = { results: T[] };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a repair job runs from open to closed, and another is rejected", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["inventory.maintenance", "inventory.repairs"]);
  const id = staff.makerspaceId;
  const drill = rowsOf(await staff.get<Page<Product>>(`/admin/makerspace/${id}/inventory?archived=false&q=${encodeURIComponent(SEED.product)}`))
    .find((row) => row.name === SEED.product);
  expect(drill, "the seeded product exists").toBeTruthy();
  const title = unique("E2E drill chuck slips");

  const open = (name: string) => staff.post<Issue>(`/admin/makerspaces/${id}/issues`, {
    subject_type: "inventory_product", subject_id: drill!.id, title: name, description: "E2E: found at the bench.", priority: "normal",
  });
  const issue = await open(title);
  expect(issue.state).toBe("reported");

  await test.step("the console's Repairs queue lists the job", async () => {
    await staffConsole(page, "repairs");
    await expect(page.getByText(title).first()).toBeVisible({ timeout: 15_000 });
  });

  await test.step("triaged, assigned to the manager and started", async () => {
    expect((await staff.post<Issue>(`/admin/issues/${issue.id}/triage`, { priority: "high", note: "E2E: urgent." })).state).toBe("triaged");
    expect((await staff.post<Issue>(`/admin/issues/${issue.id}/assign`, { myself: true })).state).toBe("assigned");
    expect((await staff.post<Issue>(`/admin/issues/${issue.id}/start`, {})).state).toBe("in_progress");
    await staff.post(`/admin/issues/${issue.id}/work-log`, { kind: "visit", note: "E2E: replaced the chuck." });
  });

  await test.step("fixing needs a resolution, then it closes", async () => {
    const blank = await staff.call("POST", `/admin/issues/${issue.id}/fix`, { resolution: "" }, false);
    expect(blank.status).toBe(400);
    expect((await staff.post<Issue>(`/admin/issues/${issue.id}/fix`, { resolution: "E2E: new chuck fitted." })).state).toBe("fixed");
    expect((await staff.post<Issue>(`/admin/issues/${issue.id}/close`, { note: "E2E: closed." })).state).toBe("closed");
  });

  await test.step("a second job can be rejected with a reason", async () => {
    const second = await open(unique("E2E duplicate report"));
    const refused = await staff.post<Issue>(`/admin/issues/${second.id}/reject`, { reason: "E2E: already being repaired." });
    expect(refused.state).toBe("rejected");
  });
});

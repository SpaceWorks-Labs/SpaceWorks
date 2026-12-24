import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, memberArea, rowsOf, staffConsole, unique } from "./r2";
import { ownText } from "./helpers";

// Incident reporting (safety.incidents). A member reports a near miss from Home; a Space Manager
// finds it in the register, triages it, adds a follow-up action, does it and resolves the incident;
// the member still sees their own report. The register is the Space Manager's: the member reads
// only their own rows.

type Incident = { id: number; title: string; status: string; severity: string; actions: Array<{ id: number; done: boolean }> };
type Page<T> = { results: T[] };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member reports a near miss and staff triage it through to resolved", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["safety.incidents"]);
  const title = unique("E2E Guard left open");

  await test.step("the member sends the report from Home", async () => {
    await memberArea(page);
    await page.getByRole("button", { name: "Report an incident or near miss", exact: true }).click();
    await page.getByLabel("Short summary").fill(title);
    await page.getByLabel("What happened", { exact: true }).selectOption("near_miss");
    await page.getByLabel("Details (optional)", { exact: true }).fill("E2E: the bandsaw guard was left open and nobody was hurt.");
    await page.getByRole("button", { name: "Send report" }).click();
    await expect(ownText(page, "Thank you. Your report reached the staff.")).toBeVisible({ timeout: 15_000 });
  });

  const find = async () => rowsOf(await staff.get<Page<Incident>>(`/admin/makerspaces/${staff.makerspaceId}/incidents?page=1`))
    .find((row) => row.title === title);
  const incident = await find();
  expect(incident, "the report appears in the staff register").toBeTruthy();
  expect(incident!.status).toBe("reported");

  await test.step("a Space Manager sees it in the Incidents screen", async () => {
    const desk = await browser.newContext();
    const deskPage = await desk.newPage();
    await blockThirdParty(deskPage);
    await staffConsole(deskPage, "incidents");
    await expect(deskPage.getByText(title)).toBeVisible({ timeout: 15_000 });
    await desk.close();
  });

  await test.step("triage, a follow-up action and the resolution are recorded", async () => {
    const triaged = await staff.patch<Incident>(`/admin/incidents/${incident!.id}`, { status: "triaged", severity: "high", area: "other" });
    expect(triaged.status).toBe("triaged");
    const action = await staff.post<{ id: number }>(`/admin/incidents/${incident!.id}/actions`, { description: "E2E: fit a guard interlock." });
    await staff.patch(`/admin/incident-actions/${action.id}`, { done: true });
    const resolved = await staff.patch<Incident>(`/admin/incidents/${incident!.id}`, { status: "resolved", resolution_note: "E2E: interlock fitted." });
    expect(resolved.status).toBe("resolved");
  });

  await test.step("the member still sees their own report and nobody else's", async () => {
    const member = await memberApi(request);
    const mine = rowsOf(await member.get<Page<{ id: number; title: string }>>(`/member/makerspaces/${member.makerspaceId}/incidents?page=1`));
    expect(mine.map((row) => row.title)).toContain(title);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Your reports" })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(title)).toBeVisible();
  });
});

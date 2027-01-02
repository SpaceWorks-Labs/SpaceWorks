import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";
import { strFromU8, unzipSync } from "fflate";

import { SEED, ownText } from "../helpers";
import { MANAGER, StaffApi, rowsOf, staffConsole } from "../r2";
import { ensureRecentAuthentication } from "../ui-overlap/seedResources";
import { DESK, PHONE, expectNoSideScroll, expectOff, expectStaffPageGone, newProduct, newStaff, withModuleOff } from "./support-a";
import { confirmIdentity, mailCount, moreAction, requireLocalStack } from "./support-b";

// J31, reports: read, take away as a file, have them sent. No existing spec opens a report or saves a schedule.

test.setTimeout(600_000);
type Report = { key: string; title: string; available?: boolean | null; exportable: boolean; export_estimate?: boolean; allowed_formats: string[]; schedulable?: boolean };
type Schedule = { id: number; report_key: string; cadence: string; recipient_emails: string[]; makerspace: number };
const catalog = async (staff: StaffApi) =>
  (await staff.get<{ results: Report[] }>(`/admin/makerspace/${staff.makerspaceId}/reports/catalog`)).results.filter((report) => report.available !== false);
const schedules = async (staff: StaffApi) => rowsOf(await staff.get<{ results: Schedule[] }>(`/admin/makerspaces/${staff.makerspaceId}/report-schedules`));

/** Records of a CSV file, without its header; a quoted cell may hold a line break. */
function csvRows(text: string): number {
  let quoted = false, rows = 0, filled = false;
  for (const letter of text) {
    if (letter === '"') quoted = !quoted;
    if (letter === "\n" && !quoted) { if (filled) rows += 1; filled = false; } else if (letter !== "\r") filled = true;
  }
  return rows + (filled ? 1 : 0) - 1;
}

async function save(page: Page, report: Report, format: "CSV" | "XLSX"): Promise<{ promised: number; file: Buffer }> {
  await moreAction(page, `Export ${format}`);
  const dialog = page.getByRole("dialog", { name: `Export ${report.title}` });
  const promise = await ownText(dialog, /estimated rows?\.$/).innerText({ timeout: 20_000 });
  const prepare = dialog.getByRole("button", { name: `Prepare ${format} in background` });
  const take = dialog.getByRole("button", { name: `Download ${format}` });
  await expect(prepare.or(take).first()).toBeVisible({ timeout: 20_000 });
  // A file prepared earlier for the same filters is still offered; it does not hold what was added since.
  const again = dialog.getByRole("button", { name: "Prepare a fresh file" });
  const start = await prepare.isVisible() ? prepare : await again.isVisible() ? again : null;
  if (start) {
    const asked = page.waitForResponse((answer) => answer.request().method() === "POST" && /\/jobs$/.test(new URL(answer.url()).pathname));
    await start.click();
    expect((await asked).ok()).toBe(true);
  }
  await expect(take).toBeVisible({ timeout: 120_000 });
  const saving = page.waitForEvent("download");
  await take.click();
  const file = readFileSync((await (await saving).path())!);
  await dialog.getByRole("button", { name: "Close" }).first().click();
  return { promised: Number(promise.replace(/\D/g, "")), file };
}

test("every report opens, and one is taken away as CSV and as XLSX with every row in it", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("reports");
  const item = await newProduct(staff, "Report vice", 3);
  const reports = await catalog(staff);
  expect(reports.length).toBeGreaterThan(5);
  await page.setViewportSize(DESK);
  await staffConsole(page, "reports");
  const list = page.getByRole("navigation", { name: "Reports", exact: true });
  await expect(list).toBeVisible({ timeout: 20_000 });

  const broken: string[] = [];
  page.on("response", (answer) => { if (answer.status() >= 500 && answer.url().includes("/analytics/")) broken.push(`${answer.status()} ${answer.url()}`); });
  for (const report of reports) {
    await list.getByRole("button", { name: report.title, exact: true }).first().click();
    const section = page.getByRole("main").getByRole("button", { name: new RegExp(`^${report.title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(\\s*Contains personal data)?$`), expanded: true });
    await expect(section, report.title).toBeVisible();
    const panel = page.getByRole("main").locator("section").filter({ has: section }).last();
    await expect(panel.getByText(/^Loading /), report.title).toHaveCount(0, { timeout: 30_000 });
    await expect(panel.getByRole("alert"), `${report.title} opens without an error`).toHaveCount(0);
    expect((await panel.innerText()).replace(report.title, "").trim(), `${report.title} is not blank`).not.toBe("");
  }
  expect(broken).toEqual([]);

  const report = reports.find((entry) => entry.key === "recently-added")!;
  expect(report, "the recently added report is part of the product").toBeTruthy();
  await list.getByRole("button", { name: report.title, exact: true }).first().click();
  await expect(page.getByRole("main").getByText(item.name).first()).toBeVisible({ timeout: 20_000 });
  const csv = await save(page, report, "CSV");
  expect(csvRows(csv.file.toString("utf8"))).toBe(csv.promised);
  expect(csv.file.toString("utf8")).toContain(item.name);
  const sheet = await save(page, report, "XLSX");
  const inside = unzipSync(sheet.file);
  const rows = strFromU8(inside["xl/worksheets/sheet1.xml"]).match(/<row[ >]/g)!.length - 1;
  expect(rows).toBe(sheet.promised);
  expect(rows, "both files hold the same").toBe(csv.promised);
});

test("a weekly report: refused with a bad address, made, sent now, changed and deleted", async ({ page, request }) => {
  requireLocalStack();
  const staff = await StaffApi.open(request);
  await staff.installModules("reports", "email");
  const report = (await catalog(staff)).find((entry) => entry.key === "recently-added")!;
  const to = `reports-${Date.now()}@e2e.local`;
  const since = new Date();
  await page.setViewportSize(DESK);
  await staffConsole(page, "reports");
  await page.getByRole("button", { name: "Schedule…" }).click();
  const drawer = page.getByRole("dialog", { name: "Scheduled reports" });
  await drawer.getByRole("button", { name: "New schedule" }).click();
  const form = drawer.getByRole("form", { name: "New report schedule" });
  await form.getByRole("combobox", { name: "Report", exact: true }).selectOption({ label: report.title });
  await form.getByLabel("Cadence").selectOption({ label: "Weekly" });
  const address = form.getByLabel("Recipient emails");
  const create = form.getByRole("button", { name: "Create schedule" });
  await create.click();
  await expect(form.getByRole("alert")).toHaveText("Choose a chat destination or add at least one email address.");
  await address.fill("not an address");
  await create.click();
  await expect(form.getByRole("alert")).toHaveText("One of the recipient emails is not valid.");
  await address.fill(to);
  await create.click();
  const entry = drawer.locator("div").filter({ hasText: to }).filter({ has: page.getByRole("button", { name: "Run now" }) }).last();
  await confirmIdentity(page, MANAGER, async () => {
    if (await create.isVisible() && await create.isEnabled()) await create.click().catch(() => undefined);
    await expect(entry).toBeVisible({ timeout: 20_000 });
  });
  const made = (await schedules(staff)).filter((row) => row.recipient_emails.includes(to));
  expect(made, "one schedule, not two").toHaveLength(1);
  expect(made[0]).toMatchObject({ cadence: "weekly", makerspace: staff.makerspaceId, report_key: report.key });

  await entry.getByRole("button", { name: "Run now" }).click();
  await expect(drawer.getByRole("link", { name: "Download the file" })).toBeVisible({ timeout: 60_000 });
  const space = await staff.get<{ name: string }>(`/admin/makerspaces/${staff.makerspaceId}`);
  await expect.poll(() => mailCount(to, `[${space.name}] Scheduled report: ${report.title}`, since), { timeout: 30_000 }).toBe(1);

  await entry.getByRole("button", { name: `Actions for ${report.title}` }).click();
  await page.getByRole("menuitem", { name: /^Edit/ }).click();
  const edit = drawer.getByRole("form", { name: "Edit report schedule" });
  await edit.getByLabel("Cadence").selectOption({ label: "Monthly" });
  await edit.getByRole("button", { name: "Save schedule" }).click();
  await confirmIdentity(page, MANAGER, () => expect.poll(async () => (await schedules(staff)).find((row) => row.id === made[0].id)?.cadence, { timeout: 15_000 }).toBe("monthly"));

  await withModuleOff(staff, "reports", async () => {
    await expectOff(staff, `/admin/makerspaces/${staff.makerspaceId}/report-schedules`);
    const forced = await staff.call("POST", `/admin/report-schedules/${made[0].id}/run-now`, {}, false);
    expect(forced.status, "nothing is sent while reports are off").toBeGreaterThanOrEqual(400);
    await expectStaffPageGone(page, "reports");
    await expect(page.getByRole("navigation").getByRole("link", { name: "Reports", exact: true })).toHaveCount(0);
  });

  await staffConsole(page, "reports");
  await page.getByRole("button", { name: "Schedule…" }).click();
  await entry.getByRole("button", { name: `Actions for ${report.title}` }).click();
  await page.getByRole("menuitem", { name: /^Delete/ }).click();
  const sure = page.getByRole("dialog", { name: "Delete schedule" });
  await sure.getByRole("button", { name: "Delete schedule" }).click();
  await confirmIdentity(page, MANAGER, () => expect(sure).toBeHidden({ timeout: 15_000 }));
  await expect(drawer).toBeVisible();
  await expect(ownText(drawer, to)).toHaveCount(0, { timeout: 15_000 });
  expect((await schedules(staff)).some((row) => row.id === made[0].id)).toBe(false);
  expect(mailCount(to, `[${space.name}] Scheduled report: ${report.title}`, since)).toBe(1);
});

test("a schedule stops when the person who made it no longer works here", async ({ request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("reports");
  const colleague = await newStaff(request, staff, "Ruth", "space_manager");
  const theirs = await StaffApi.openFor(request, colleague.account, SEED.slug);
  await ensureRecentAuthentication(theirs, colleague.account);
  const made = await theirs.post<Schedule>(`/admin/makerspaces/${staff.makerspaceId}/report-schedules`, {
    report_key: "recently-added", cadence: "weekly", format: "csv", grain: "day", recipient_emails: [`ruth-${Date.now()}@e2e.local`],
  });
  await ensureRecentAuthentication(staff, MANAGER);
  try {
    expect((await staff.call("POST", `/admin/report-schedules/${made.id}/run-now`, {}, false)).status).toBe(200);
    await staff.post(`/admin/memberships/${colleague.membershipId}/revoke`, { reason: "Left the space" });
    const after = await staff.call<{ code: string }>("POST", `/admin/report-schedules/${made.id}/run-now`, {}, false);
    expect(after.status).toBe(409);
    expect(after.body.code).toBe("report_schedule_skipped");
  } finally { await staff.call("DELETE", `/admin/report-schedules/${made.id}`, undefined, false); }
});

test("a phone can read a report", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("reports");
  await page.setViewportSize(PHONE);
  await staffConsole(page, "reports");
  await expect(page.getByLabel("Report", { exact: true })).toBeVisible({ timeout: 20_000 });
  await expectNoSideScroll(page);
});

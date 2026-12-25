import { expect, test, type Locator, type Page } from "@playwright/test";

import { ownText } from "../helpers";
import { StaffApi, escapeRegExp, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, expectStaffPageGone, expectStock, issuedRequest,
  makeReadyToBorrow, newContainer, newMember, newPerson, newProduct, newStaff, withModuleOff, type Product,
} from "./support-a";

// J11: an inventory manager counts one container on a phone and finds one item short; a Space Manager approves and
// applies the difference. r3-stocktake.spec does the same through the API, and r3-edit-inventory.spec stops at the
// warning, so neither shows the numbers changing after a person's own count.

type Session = { id: number; status: string; notes: string; approval_required: boolean };
type Policy = { blind_default: boolean; variance_threshold: number | null };

const session = (staff: StaffApi, id: number) => staff.get<Session>(`/admin/stocktakes/${id}`);
const applyDialog = (page: Page): Locator => page.getByRole("dialog", { name: /^Apply \d+ adjustments?\?$/ })
  .or(page.getByRole("alertdialog", { name: /^Apply \d+ adjustments?\?$/ }));

async function count(page: Page, item: Product, amount: number, container: string) {
  await page.getByRole("combobox", { name: "Product" }).fill(item.name);
  await page.getByRole("option", { name: new RegExp(escapeRegExp(item.name)) }).first().click();
  await page.getByLabel("Line container").selectOption(container);
  await page.getByRole("spinbutton", { name: "Counted" }).fill(String(amount));
  await page.getByRole("button", { name: "Record count" }).click();
  await expect(line(page, item)).toBeVisible({ timeout: 15_000 });
}

/** A counted line, as a table row or as the card a phone shows instead. */
const line = (page: Page, item: Product) => page.getByRole("button", { name: `Remove ${item.name}` });

test("a container is counted on a phone, one item is short, and only that item changes after approval", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("stocktake", "containers");
  await staff.enableFeatures("loans.enabled");
  const box = await newContainer(staff, "Count shelf");
  const make = (label: string, total: number) => newProduct(staff, label, total, { box: box.id });
  const [short, whole, lent] = [await make("Journey clamps", 4), await make("Journey files", 3), await make("Journey saws", 5)];
  const borrower = await makeReadyToBorrow(staff, await newMember(staff, "Borrower"));
  await issuedRequest(staff, borrower, unique("Out while counting"), lent.id, 2, await newContainer(staff, "Loan crate"));
  const keeper = await newStaff(request, staff, "Counter", "inventory_manager");
  const notes = unique("Shelf count");
  const phone = await newPerson(browser, PHONE);
  const desk = await newPerson(browser, DESK);
  try {
    await staffConsole(phone, "stocktake", keeper.account);
    await phone.getByRole("button", { name: "Start count" }).first().click();
    const start = phone.getByRole("dialog", { name: "Start count" });
    await start.getByLabel("Session notes").fill(notes);
    await start.getByLabel("Container").selectOption(String(box.id));
    await start.getByRole("button", { name: "Start count" }).click();
    await expect(phone.getByRole("heading", { name: notes })).toBeVisible({ timeout: 15_000 });
    const id = Number(new URL(phone.url()).searchParams.get("session"));
    expect(id, "the open count is in the address").toBeGreaterThan(0);

    await count(phone, short, 4, String(box.id));
    // Miscounted: take the line out and count again.
    await line(phone, short).click();
    await expect(line(phone, short)).toHaveCount(0, { timeout: 15_000 });
    await count(phone, short, 3, String(box.id));
    await count(phone, whole, 3, String(box.id));
    // Two of the five are on loan: three on the shelf is right, not two missing.
    await count(phone, lent, 3, String(box.id));
    await expectNoSideScroll(phone);
    await phone.getByRole("button", { name: "Complete count" }).first().click();
    await expect.poll(async () => (await session(staff, id)).status).toBe("completed");
    await expect(phone.getByRole("button", { name: "Approve" }), "counting does not include approving").toHaveCount(0);
    const keeperApi = await StaffApi.open(request, keeper.account);
    expect((await keeperApi.call("POST", `/admin/stocktakes/${id}/approve`, {}, false)).status).toBe(403);
    await expectStock(staff, short.id, { total_quantity: 4, available_quantity: 4 });

    await staffConsole(desk, `stocktake?session=${id}`);
    const difference = desk.getByRole("row").filter({ hasText: short.name });
    await expect(difference.getByText("-1", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(desk.getByRole("row").filter({ hasText: lent.name }).getByText("0", { exact: true })).toBeVisible();
    await desk.getByRole("button", { name: "Approve", exact: true }).click();
    await desk.getByRole("button", { name: /^Apply adjustments/ }).first().click();
    const confirm = applyDialog(desk);
    await expect(ownText(confirm, /This can't be undone here/)).toBeVisible({ timeout: 15_000 });
    await expectStock(staff, short.id, { available_quantity: 4 });
    await confirm.getByRole("button", { name: "Apply adjustments" }).click();
    await expect.poll(async () => (await session(staff, id)).status).toBe("applied");

    await expectStock(staff, short.id, { available_quantity: 3 });
    await expectStock(staff, whole.id, { total_quantity: 3, available_quantity: 3, lost_quantity: 0 });
    await expectStock(staff, lent.id, { total_quantity: 5, available_quantity: 3, issued_quantity: 2, lost_quantity: 0 });
    await expectAudit(staff, "stocktake.adjustments_applied", id, undefined, 1);
    const again = await staff.call("POST", `/admin/stocktakes/${id}/apply-adjustments`, {}, false);
    expect(again.status, "a count is applied once").toBeGreaterThanOrEqual(400);
    expect(again.status).toBeLessThan(500);
    await expectStock(staff, short.id, { available_quantity: 3 });
  } finally {
    await phone.context().close();
    await desk.context().close();
  }
});

test("when the space asks for two people, the one who counted cannot approve", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("stocktake");
  await staff.enableFeatures("stocktake.discipline");
  const item = await newProduct(staff, "Journey rulers", 4);
  const path = `/admin/makerspace/${staff.makerspaceId}/stocktake-policy`;
  const before = await staff.get<Policy>(path);
  const page = await newPerson(browser, DESK);
  try {
    await staff.put(path, { blind_default: false, variance_threshold: 0 });
    const own = await staff.post<Session>(`/admin/makerspace/${staff.makerspaceId}/stocktakes`, { notes: unique("Own count") });
    await staff.post(`/admin/stocktakes/${own.id}/count-lines`, { product_id: item.id, counted_quantity: 2 });
    await staff.post(`/admin/stocktakes/${own.id}/complete`);
    expect((await session(staff, own.id)).status).toBe("completed");
    await staffConsole(page, `stocktake?session=${own.id}`);
    await page.getByRole("button", { name: "Approve", exact: true }).click();
    const refusal = page.getByText("A different approver must review a variance above the threshold.").first();
    await expect(refusal).toBeVisible({ timeout: 15_000 });
    await expectPlainWords(refusal);
    expect((await session(staff, own.id)).status).toBe("completed");
    await expectStock(staff, item.id, { available_quantity: 4 });
    await staff.post(`/admin/stocktakes/${own.id}/cancel`);
  } finally {
    await staff.put(path, { blind_default: before.blind_default, variance_threshold: before.variance_threshold });
    await page.context().close();
  }
});

test("without the stocktake module there is no count to start", async ({ page, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("stocktake");
  await staffConsole(page, "inventory");
  await withModuleOff(staff, "stocktake", async () => {
    await expectOff(staff, `/admin/makerspace/${staff.makerspaceId}/stocktakes`);
    await expectStaffPageGone(page, "stocktake");
  });
});

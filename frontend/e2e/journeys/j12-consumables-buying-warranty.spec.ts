import { expect, test, type Page } from "@playwright/test";

import { API_URL, EVIDENCE_FIXTURE, alerts, ownText } from "../helpers";
import { StaffApi, isoIn, rowsOf, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, expectStaffPageGone, expectStock, fromMenu, newContainer, newMachine, newMachineManager, newPerson,
  newProduct, newStaff, newUnits, space, withFeaturesOff,
} from "./support-a";

// J12: a consumable runs low, more is bought and put on the shelf, and a tool gets its warranty papers.

type Consumable = { id: number; name: string };
type ToBuy = { id: number; name: string; status: string; moved_to_inventory_at: string | null; resulting_product: number | null };
type Warranty = { id: number; vendor_name: string; warranty_expires_on: string | null; documents: { id: number; original_filename: string }[] };

const day = (hours: number) => isoIn(hours).slice(0, 10);

async function fillWarranty(page: Page, vendor: string) {
  const section = page.getByRole("dialog").last();
  await expect(section.getByRole("heading", { name: "Warranty", exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(section.getByRole("group", { name: "Purchased" }).getByRole("textbox").or(section.getByRole("group", { name: "Purchased" }).locator("input"))).toBeEnabled({ timeout: 15_000 });
  await expect(alerts(section), "a tool without a warranty is not an error").toHaveCount(0);
  const field = (name: string) => section.getByRole("group", { name, exact: true }).locator("input");
  await field("Purchased").fill(day(-24 * 30));
  await field("Expires").fill(day(24 * 400));
  await field("Vendor").fill(vendor);
  await section.getByRole("button", { name: "Save changes" }).click();
  await expect(section.getByRole("button", { name: "Save changes" })).toHaveCount(0, { timeout: 15_000 });
  await section.getByLabel("Add warranty documents").setInputFiles(EVIDENCE_FIXTURE);
  await expect(ownText(section, "evidence.jpg")).toBeVisible({ timeout: 20_000 });
}

test("a consumable is logged as used until it is low, and never below nothing", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("inventory.consumables", "inventory.tobuy");
  const keeper = await newStaff(request, staff, "Stock", "inventory_manager");
  const item = await newProduct(staff, "Journey sandpaper", 10, { is_consumable: true, reorder_point: 4, reorder_quantity: 20 });
  const base = `/admin/makerspace/${staff.makerspaceId}`;
  const position = async () => {
    for (const status of ["low", "ok"]) {
      for (let page = 1; ; page += 1) {
        const body = await staff.get<{ results: Consumable[]; next: string | null }>(`${base}/consumables?status=${status}&page=${page}`);
        if (body.results.some((entry) => entry.name === item.name)) return { status, page };
        if (!body.next) break;
      }
    }
    return undefined;
  };
  const page = await newPerson(browser, DESK);
  const logUse = async (amount: number) => {
    await staffConsole(page, "consumables", keeper.account);
    // The list is paged and sorted; the row is on the page where the server puts it.
    const place = (await position())!;
    await page.goto(space(`admin/consumables?status=${place.status}&page=${place.page}`));
    const button = page.locator("div").filter({ hasText: item.name }).filter({ has: page.getByRole("button", { name: "Log use" }) }).last().getByRole("button", { name: "Log use" });
    await button.click();
    const dialog = page.getByRole("dialog", { name: `Log use of ${item.name}` });
    await dialog.getByLabel("How many were used").fill(String(amount));
    await dialog.getByLabel("Note (optional)").fill("Journey");
    await dialog.getByRole("button", { name: "Log use" }).click();
    return dialog;
  };
  try {
    expect((await position())?.status, "a new consumable is listed as stocked").toBe("ok");
    await expect(await logUse(7)).toBeHidden({ timeout: 15_000 });
    await expectStock(staff, item.id, { available_quantity: 3 });
    expect((await position())?.status).toBe("low");

    const refused = await logUse(4);
    await expect(refused).toBeVisible();
    await expectPlainWords(refused.getByRole("alert").first());
    await expectStock(staff, item.id, { available_quantity: 3 });
    await expect(page.getByText("Low", { exact: true }).first()).toBeVisible();
    await page.setViewportSize(PHONE);
    await expectNoSideScroll(page);

    const suggestions = rowsOf(await staff.get<{ results: { id: number }[] }>(`${base}/inventory/reorder-suggestions`));
    expect(suggestions.length, "low stock is suggested for reordering").toBeGreaterThan(0);
  } finally { await page.context().close(); }
});

test("a purchase goes from the list to the shelf, once", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("inventory.tobuy", "inventory.vendors");
  const keeper = await newStaff(request, staff, "Buyer", "inventory_manager");
  const item = await newProduct(staff, "Journey glue sticks", 2);
  const name = unique("Journey glue refill");
  const list = `/procurement/makerspace/${staff.makerspaceId}/to-buy`;
  const saved = async () => rowsOf(await staff.get<{ results: ToBuy[] }>(`${list}?q=${encodeURIComponent(name)}`)).find((row) => row.name === name);
  const page = await newPerson(browser, DESK);
  const search = async () => {
    await page.goto(space("admin/tobuy?status=all"));
    await page.getByLabel("Search items or vendors").fill(name);
    await expect(page.getByRole("button", { name: new RegExp(`^${name} ×12`) })).toBeVisible({ timeout: 15_000 });
  };
  try {
    await staffConsole(page, "tobuy", keeper.account);
    await page.getByRole("button", { name: "Add item", exact: true }).first().click();
    const add = page.getByRole("dialog", { name: "Add item" });
    await add.getByLabel("Item name").fill(name);
    await add.getByLabel("Quantity").fill("12");
    await add.getByLabel("Estimated unit cost").fill("4.50");
    await add.getByLabel("Vendor").fill("Journey Supplies");
    await add.getByRole("button", { name: /^Add/ }).click();
    await expect(add).toBeHidden({ timeout: 15_000 });
    await expect.poll(async () => (await saved())?.status).toBe("requested");

    await search();
    // The search leaves one row, so its menu is the only one for this name.
    await fromMenu(page, page.getByRole("main"), "Mark bought", `Actions for ${name}`);
    const bought = page.getByRole("dialog", { name: `Mark ${name} bought` });
    await bought.getByLabel("Amount paid").fill("54.00");
    await bought.getByLabel("Receipt photo or PDF (optional)").setInputFiles(EVIDENCE_FIXTURE);
    await bought.getByRole("button", { name: "Mark bought" }).click();
    await expect(bought).toBeHidden({ timeout: 20_000 });
    await expect.poll(async () => (await saved())?.status).toBe("received");
    await expectStock(staff, item.id, { available_quantity: 2 });

    await search();
    await expect(page.getByText(/1 receipt/).first()).toBeVisible();
    await page.getByRole("button", { name: "Move to inventory", exact: true }).click();
    const move = page.getByRole("dialog", { name: "Move to inventory" });
    await ownText(move, "Top up", { exact: true }).click();
    await move.getByRole("combobox", { name: "Existing product" }).fill(item.name);
    await page.getByRole("option", { name: new RegExp(item.name) }).first().click();
    await move.getByRole("button", { name: "Move", exact: true }).click();
    await expect(move).toBeHidden({ timeout: 20_000 });
    await expectStock(staff, item.id, { total_quantity: 14, available_quantity: 14 });

    const row = (await saved())!;
    expect(row.resulting_product).toBe(item.id);
    await expectAudit(staff, "procurement.moved_to_inventory", row.id, keeper.userId);
    await search();
    await expect(page.getByRole("button", { name: "Move to inventory", exact: true })).toHaveCount(0);
    const again = await staff.call("POST", `/procurement/to-buy/${row.id}/move-to-inventory`, { mode: "topup", product_id: item.id, quantity: 12 }, false);
    expect(again.status, "one purchase reaches the shelf once").toBe(400);
    await expectStock(staff, item.id, { total_quantity: 14, available_quantity: 14 });
  } finally { await page.context().close(); }
});

test("a tool and a machine without a warranty get one, with a private document", async ({ browser, request, playwright }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("containers", "asset_units", "machines");
  await staff.enableFeatures("inventory.warranty", "machines.warranty");
  const keeper = await newStaff(request, staff, "Papers", "inventory_manager");
  const box = await newContainer(staff, "Warranty box");
  const { units: [unit] } = await newUnits(staff, "Journey scope", 1, { box: box.id });
  const machine = await newMachine(staff, "Journey lathe");
  const mechanic = await newMachineManager(request, staff, "Mechanic", machine.typeId);
  const page = await newPerson(browser, DESK);
  const workshop = await newPerson(browser, DESK);
  try {
    await staffConsole(page, `containers?container=${box.id}`, keeper.account);
    const drawer = page.getByRole("dialog", { name: box.label });
    await drawer.getByRole("tab", { name: "Contents" }).or(drawer.getByRole("button", { name: "Contents" })).first().click();
    const openPapers = () => fromMenu(page, drawer, "Warranty", `Actions for ${unit.asset_tag}`);
    await openPapers();
    await fillWarranty(page, "Journey Optics");
    await page.reload();
    await drawer.getByRole("tab", { name: "Contents" }).or(drawer.getByRole("button", { name: "Contents" })).first().click();
    await openPapers();
    await expect(drawer.getByRole("group", { name: "Vendor", exact: true }).locator("input")).toHaveValue("Journey Optics", { timeout: 15_000 });
    await expect(ownText(drawer, "evidence.jpg")).toBeVisible();
    await expect(drawer.getByText("Active", { exact: true }).first()).toBeVisible();
    const kept = await staff.get<Warranty>(`/admin/assets/${unit.id}/warranty`);
    expect(kept).toMatchObject({ vendor_name: "Journey Optics", warranty_expires_on: day(24 * 400) });
    expect(kept.documents).toHaveLength(1);

    const stranger = await playwright.request.newContext();
    const seen = await stranger.get(`${API_URL}/api/v1/admin/assets/${unit.id}/warranty`);
    expect([401, 403], "the papers are staff only").toContain(seen.status());
    await stranger.dispose();

    await staffConsole(workshop, `machines?machine=${machine.id}`, mechanic.account);
    const details = workshop.getByRole("dialog", { name: machine.name });
    await expect(details).toBeVisible({ timeout: 15_000 });
    await details.getByRole("tab", { name: "Warranty" }).or(details.getByRole("link", { name: "Warranty" })).first().click();
    await fillWarranty(workshop, "Journey Lathes");
    expect(await staff.get<Warranty>(`/admin/machines/${machine.id}/warranty`)).toMatchObject({ vendor_name: "Journey Lathes" });
  } finally {
    await page.context().close();
    await workshop.context().close();
  }
});

test("consumables, buying and warranty each switch off on their own", async ({ page, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("inventory.consumables", "inventory.tobuy", "inventory.warranty");
  const { units: [unit] } = await newUnits(staff, "Journey probe");
  await staffConsole(page, "inventory");
  await withFeaturesOff(staff, ["inventory.consumables"], async () => {
    await expectOff(staff, `/admin/makerspace/${staff.makerspaceId}/consumables`, "capability_disabled");
    await expectStaffPageGone(page, "consumables");
  });
  await withFeaturesOff(staff, ["inventory.tobuy", "machines.tobuy"], async () => {
    await expectOff(staff, `/procurement/makerspace/${staff.makerspaceId}/to-buy`, "capability_disabled");
    await expectStaffPageGone(page, "tobuy");
  });
  await withFeaturesOff(staff, ["inventory.warranty"], async () => {
    await expectOff(staff, `/admin/assets/${unit.id}/warranty`, "capability_disabled");
  });
});

import { expect, test, type Page } from "@playwright/test";

import { API_URL, EVIDENCE_FIXTURE, SEED, ownText } from "../helpers";
import { StaffApi, escapeRegExp, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, allRows, auditRows, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, expectStaffPageGone, expectStock, newContainer,
  newPerson, newProduct, newStaff, newUnits, platformConsole, product, secondSpace, space, withModuleOff, type Container, type Product,
} from "./support-a";

// J10: an inventory manager fills the catalogue: one item by hand, many from a file, containers and labels, and stock
// moved between places. r3-ux-b-inventory-conversion.spec covers changing how an item is tracked.

type PublicItem = { name: string; image_url?: string | null; availability: { mode: string; count?: number; label?: string } | null };

const inventory = (staff: StaffApi, name: string, archived = "false") =>
  allRows<Product>(staff, `/admin/makerspace/${staff.makerspaceId}/inventory?archived=${archived}&q=${encodeURIComponent(name)}`)
    .then((rows) => rows.filter((row) => row.name === name));

const publicItem = async (page: Page, id: number) => page.request.get(`${API_URL}/api/v1/public/${SEED.slug}/inventory/${id}/`);

async function find(page: Page, payload: string) {
  await page.getByRole("region", { name: "Scan workbench" }).getByLabel("QR payload").fill(payload);
  await page.getByRole("button", { name: "Find", exact: true }).click();
}

async function moveStock(page: Page, from: { source?: string; destinationSpace?: string; destination?: string }, item: Product, quantity: number, reason: string) {
  await page.getByRole("button", { name: "New transfer" }).first().click();
  const dialog = page.getByRole("dialog", { name: "New transfer" });
  if (from.destinationSpace) await dialog.getByLabel("Destination makerspace").selectOption({ label: from.destinationSpace });
  if (from.source) await dialog.getByLabel("Source container").selectOption(from.source);
  if (from.destination) await dialog.getByLabel("Destination container").selectOption(from.destination);
  await dialog.getByRole("button", { name: "Next", exact: true }).click();
  await dialog.getByLabel("Product for transfer line 1").selectOption(String(item.id));
  await dialog.getByLabel("Quantity for transfer line 1").fill(String(quantity));
  await dialog.getByLabel("Reason", { exact: true }).fill(reason);
  await dialog.getByRole("button", { name: "Move stock" }).click();
  return dialog;
}

test("an item goes public with a photo and a count, the count is hidden again, and archiving takes it off the shelf", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  const keeper = await newStaff(request, staff, "Keeper", "inventory_manager");
  const name = unique("Journey bench vice");
  const page = await newPerson(browser, DESK);
  const visitor = await newPerson(browser, PHONE);
  try {
    await staffConsole(page, "inventory", keeper.account);
    await page.getByRole("button", { name: "Add item", exact: true }).first().click();
    const add = page.getByRole("button", { name: "Add item", exact: true });
    await expect(add, "an item needs a name").toBeDisabled();
    await page.getByLabel("Name", { exact: true }).fill(name);
    await page.getByLabel("Total quantity").fill("5");
    await page.getByLabel("Available quantity").fill("5");
    await page.getByLabel("Public", { exact: true }).check();
    await page.getByRole("radio", { name: "Exact count" }).click();
    await page.getByLabel("Show count").check();
    await add.click();
    const drawer = page.getByRole("dialog", { name });
    await expect(drawer).toBeVisible({ timeout: 20_000 });
    const [item] = await inventory(staff, name);
    await expectStock(staff, item.id, { total_quantity: 5, available_quantity: 5 });
    await expectAudit(staff, "inventory.created", item.id, keeper.userId);
    await drawer.getByLabel("Item photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
    await expect(drawer.getByRole("img", { name: "Item photo" })).toBeVisible({ timeout: 20_000 });

    await visitor.goto(space(`items/${item.id}`));
    await expect(visitor.getByRole("heading", { name }).first()).toBeVisible({ timeout: 15_000 });
    await expect(visitor.getByText("5 available").first()).toBeVisible();
    await expectNoSideScroll(visitor);
    expect(((await (await publicItem(visitor, item.id)).json()) as PublicItem).image_url, "the photo is public").toBeTruthy();

    await drawer.getByRole("radio", { name: "Hidden" }).click();
    await drawer.getByRole("button", { name: "Save changes" }).click();
    await expect(drawer.getByRole("button", { name: "Save changes" })).toHaveCount(0, { timeout: 15_000 });
    await visitor.reload();
    await expect(visitor.getByRole("heading", { name }).first()).toBeVisible({ timeout: 15_000 });
    await expect(ownText(visitor, "5 available")).toHaveCount(0);
    const hidden = await (await publicItem(visitor, item.id)).json() as PublicItem;
    expect(hidden.availability, "the count does not leave the server").toBeNull();
    expect(Object.keys(hidden)).not.toContain("available_quantity");

    await page.setViewportSize(PHONE);
    await expectNoSideScroll(page);
    await page.setViewportSize(DESK);

    await drawer.getByRole("button", { name: /^Archive/ }).click();
    await page.getByRole("alertdialog", { name: `Archive ${name}?` }).or(page.getByRole("dialog", { name: `Archive ${name}?` }))
      .getByRole("button", { name: /Archive|Confirm/ }).click();
    await expect.poll(async () => (await publicItem(visitor, item.id)).status(), { message: "archived items leave the public list" }).toBe(404);
    expect(await inventory(staff, name)).toHaveLength(0);
    expect(await inventory(staff, name, "true"), "the record is kept").toHaveLength(1);
    await expectAudit(staff, "inventory.created", item.id);
    expect((await auditRows(staff, "inventory.updated", item.id)).length, "hiding the count and archiving are both recorded").toBeGreaterThanOrEqual(2);
  } finally {
    await page.context().close();
    await visitor.context().close();
  }
});

test("a file of five rows with one mistake imports four items, once", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("bulk_import");
  const keeper = await newStaff(request, staff, "Importer", "inventory_manager");
  const names = [1, 2, 3, 4, 5].map((number) => unique(`Journey import ${number}`));
  const csv = ["name,total_quantity,available_quantity,is_public",
    ...names.map((name, index) => `${name},${index === 2 ? "a few,a few" : "3,3"},yes`)].join("\n");
  const file = { name: "journey.csv", mimeType: "text/csv", buffer: Buffer.from(csv) };
  const page = await newPerson(browser, DESK);
  const importOnce = async () => {
    await staffConsole(page, "bulk", keeper.account);
    await page.getByLabel("Upload CSV or XLSX").setInputFiles(file);
    await page.getByRole("button", { name: "Preview", exact: true }).click();
    const rows = page.getByRole("table");
    await expect(rows.getByRole("row").filter({ hasText: names[2] }).getByText("Error").first()).toBeVisible({ timeout: 45_000 });
    await expect(rows.getByRole("row").filter({ hasText: names[0] }).getByText("Error")).toHaveCount(0);
    await page.getByRole("button", { name: "Import 4 valid rows, skip 1" }).click();
    await expect(page.getByRole("heading", { name: "Import complete" })).toBeVisible({ timeout: 45_000 });
  };
  try {
    await staffConsole(page, "bulk", keeper.account);
    await page.getByLabel("Upload CSV or XLSX").setInputFiles({ name: "journey.xlsx", mimeType: "application/octet-stream", buffer: Buffer.from("not a workbook") });
    await expectPlainWords(page.getByRole("main").getByRole("alert").first());
    await importOnce();
    for (const [index, name] of names.entries()) expect(await inventory(staff, name), name).toHaveLength(index === 2 ? 0 : 1);
    await importOnce();
    for (const [index, name] of names.entries()) expect(await inventory(staff, name), `${name} after a second import`).toHaveLength(index === 2 ? 0 : 1);
    await expectStock(staff, (await inventory(staff, names[0]))[0].id, { total_quantity: 3, available_quantity: 3 });
  } finally { await page.context().close(); }
});

test("containers, printed labels, and a label that stops working once it is revoked", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("containers", "qr_management", "qr_print_batches", "asset_units", "scanner");
  const keeper = await newStaff(request, staff, "Labels", "inventory_manager");
  const item = await newProduct(staff, "Journey caliper", 2, { tracking_mode: "individual" });
  const page = await newPerson(browser, DESK);
  try {
    await staffConsole(page, "containers", keeper.account);
    const label = unique("Journey drawer");
    await page.getByRole("button", { name: "New container" }).first().click();
    const create = page.getByRole("dialog", { name: "New container" });
    await create.getByLabel("Label").fill(label);
    await create.getByRole("button", { name: "Create container" }).click();
    await expect(create).toBeHidden({ timeout: 15_000 });
    const [box] = await allRows<Container>(staff, `/admin/makerspace/${staff.makerspaceId}/containers?q=${encodeURIComponent(label)}`).then((rows) => rows.filter((row) => row.label === label));
    expect(box, "the container exists").toBeTruthy();
    await page.goto(space(`admin/containers?container=${box.id}`));
    const drawer = page.getByRole("dialog", { name: label });
    await drawer.getByRole("button", { name: "Show label" }).click();
    await expect(drawer.getByRole("button", { name: "Print label" })).toBeVisible();
    await expect(drawer.getByRole("img").first()).toBeVisible({ timeout: 15_000 });

    await page.goto(space("admin/qr"));
    const title = unique("Journey batch");
    await page.getByRole("button", { name: "New batch" }).first().click();
    const batchDialog = page.getByRole("dialog", { name: "Create QR print batch" });
    await batchDialog.getByLabel("Batch title").fill(title);
    await batchDialog.getByRole("button", { name: /^(Create|Create batch)$/ }).click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 15_000 });
    await page.getByRole("radio", { name: "Units", exact: true }).click();
    await page.getByRole("combobox", { name: "Inventory item" }).fill(item.name);
    await page.getByRole("option", { name: new RegExp(escapeRegExp(item.name)) }).first().click();
    // The box says 50 for a new batch: labels for units that do not exist would add 48 units to the stock.
    await page.getByLabel("Unit count", { exact: true }).fill("2");
    await page.getByRole("button", { name: "Generate missing/new unit QRs" }).click();
    await expect(ownText(page, "2 QR labels in this batch")).toBeVisible({ timeout: 20_000 });
    const batchPage = page.url();
    await expectStock(staff, item.id, { total_quantity: 2, available_quantity: 2 });
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Download all (ZIP)" }).click();
    expect((await download).suggestedFilename()).toMatch(/\.zip$/i);

    const { results: units } = await staff.get<{ results: { id: number; asset_tag: string; qr_payload: string }[] }>(`/admin/inventory/${item.id}/assets`);
    expect(units).toHaveLength(2);
    await page.goto(space("admin/scanner"));
    await find(page, units[0].qr_payload);
    await expect(page.getByRole("heading", { name: new RegExp(`^Asset: ${escapeRegExp(units[0].asset_tag)} - ${escapeRegExp(item.name)}`) })).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "Revoke QR" }).click();
    await page.getByRole("dialog", { name: "Revoke this QR code?" }).or(page.getByRole("alertdialog", { name: "Revoke this QR code?" }))
      .getByRole("button", { name: "Revoke QR" }).click();
    await expect(page.getByRole("button", { name: "Revoke QR" })).toHaveCount(0, { timeout: 15_000 });
    await find(page, units[0].qr_payload);
    await expectPlainWords(page.getByRole("main").getByRole("alert").first());

    // The batch that held the revoked label still opens and still prints the other one.
    await page.goto(batchPage);
    await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(units[1].asset_tag).first()).toBeVisible();
    await page.setViewportSize(PHONE);
    await expectNoSideScroll(page);
  } finally { await page.context().close(); }
});

test("stock moves between containers and to another space without changing the total", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("containers", "stock_transfers");
  const annex = await secondSpace(request);
  const { name: annexName } = await annex.get<{ name: string }>(`/admin/makerspaces/${annex.makerspaceId}`);
  const keeper = await newStaff(request, staff, "Mover", "inventory_manager");
  const item = await newProduct(staff, "Journey bolts", 10);
  const shelf = await newContainer(staff, "Shelf");
  const trolley = await newContainer(staff, "Trolley");
  const total = async (api: StaffApi) => (await inventory(api, item.name)).reduce((sum, row) => sum + row.total_quantity, 0);
  const inside = async (box: Container) =>
    (await staff.get<{ products: { name: string; available_quantity: number }[] }>(`/admin/containers/${box.id}/contents`))
      .products.find((row) => row.name === item.name)?.available_quantity ?? 0;
  const page = await newPerson(browser, DESK);
  const owner = await newPerson(browser, DESK);
  try {
    await staffConsole(page, "transfers", keeper.account);
    await expect(await moveStock(page, { destination: String(shelf.id) }, item, 10, "To the shelf")).toBeHidden({ timeout: 20_000 });
    expect(await inside(shelf)).toBe(10);
    await expect(await moveStock(page, { source: String(shelf.id), destination: String(trolley.id) }, item, 4, "Two carts")).toBeHidden({ timeout: 20_000 });
    expect([await inside(shelf), await inside(trolley), await total(staff)]).toEqual([6, 4, 10]);
    await expect(page.getByText("4 units transferred").first()).toBeVisible();

    const tooMany = await moveStock(page, { source: String(shelf.id), destination: String(trolley.id) }, item, 7, "More than there is");
    await expect(tooMany.getByText("Cannot transfer more than the available stock.").first()).toBeVisible({ timeout: 15_000 });
    expect([await inside(shelf), await inside(trolley)]).toEqual([6, 4]);

    // An inventory manager of one space has no say in another: the form does not offer it and the server refuses it.
    await tooMany.getByRole("button", { name: "Back", exact: true }).click();
    await expect(tooMany.getByLabel("Destination container")).toBeVisible();
    await expect(tooMany.getByLabel("Destination makerspace")).toHaveCount(0);
    const keeperApi = await StaffApi.open(request, keeper.account);
    const [source] = await inventory(staff, item.name).then((rows) => rows.filter((row) => row.id === item.id));
    const abroad = await keeperApi.call("POST", `/admin/makerspace/${staff.makerspaceId}/stock-transfers`, {
      idempotency_key: crypto.randomUUID(), destination_makerspace_id: annex.makerspaceId, reason: "Not mine", lines: [{ product_id: source.id, quantity: 1 }],
    }, false);
    expect(abroad.status, "a transfer into a space without rights").toBeGreaterThanOrEqual(400);
    expect(abroad.status).toBeLessThan(500);
    expect(await total(annex)).toBe(0);

    await platformConsole(owner, "transfers");
    await expect(await moveStock(owner, { destinationSpace: annexName }, item, 2, "Lent to the annex")).toBeHidden({ timeout: 20_000 });
    expect([await total(staff), await total(annex)], "what left one space arrived in the other").toEqual([8, 2]);
    await expectStock(staff, item.id, { available_quantity: 4 });
  } finally {
    await page.context().close();
    await owner.context().close();
  }
});

test("import, containers, label batches and transfers go away one by one, and scanning keeps working", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("bulk_import", "containers", "qr_print_batches", "stock_transfers", "qr_management", "scanner");
  const { item, units: [unit] } = await newUnits(staff, "Journey gauge");
  const base = `/admin/makerspace/${staff.makerspaceId}`;
  const page = await newPerson(browser, DESK);
  try {
    await staffConsole(page, "inventory");
    for (const [module, tab, path] of [
      ["bulk_import", "bulk", `${base}/inventory/import/jobs`], ["containers", "containers", `${base}/containers`],
      ["qr_print_batches", "qr", `${base}/qr-print-batches`], ["stock_transfers", "transfers", `${base}/stock-transfers`],
    ] as const) {
      await withModuleOff(staff, module, async () => {
        await expectOff(staff, path);
        await expectStaffPageGone(page, tab);
        await page.goto(space("admin/scanner"));
        await find(page, unit.qr.payload);
        await expect(page.getByRole("heading", { name: new RegExp(`^Asset: ${escapeRegExp(unit.asset_tag)}`) }), `scanning without ${module}`).toBeVisible({ timeout: 15_000 });
      });
    }
    expect((await product(staff, item.id)).total_quantity).toBe(1);
  } finally { await page.context().close(); }
});

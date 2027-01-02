import { expect, test, type Locator, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole, unique } from "./r2";

// screens-06-r2 F5, F8, F11: what a class-name test cannot see about the shared components. Where a bulk bar really is
// after scrolling, whether a long title runs into the close button, whether a row menu is cut off by its table, where
// the focus goes, and whether the page behind a dialog moves.
// screens-06-r3 F1 to F4, F6: also focus under the bulk bar, paging, a refused camera and a short page.
// Needs the seeded stack. All three engines: `E2E_ALL_BROWSERS=1 ./scripts/dev.sh e2e shared-components`.

type Product = { id: number; name: string };
type Box = { x: number; y: number; width: number; height: number };
const HEIGHT = 700;
test.use({ permissions: [] }); // The camera is refused.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

const boxOf = async (target: Locator): Promise<Box> => {
  const box = await target.boundingBox();
  expect(box, "the element is on the page").not.toBeNull();
  return box!;
};
/** The element drawn at the middle of `target` is `target` itself or a part of it. */
const isOnTop = (target: Locator) => target.evaluate(node => {
  const box = node.getBoundingClientRect();
  const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  return Boolean(hit && (node === hit || node.contains(hit)));
});

async function item(staff: StaffApi, name = unique("Shared part")): Promise<Product> {
  return staff.post<Product>(`/admin/makerspace/${staff.makerspaceId}/inventory`, {
    name, tracking_mode: "quantity", total_quantity: 3, available_quantity: 3, is_public: false,
    public_availability_mode: "status_only", show_public_count: false,
  });
}

/** The inventory list with exactly `count` rows, all copies of one real row, so the seed's size does not matter. */
async function inventoryOf(page: Page, product: Product, count: number) {
  await page.route(url => url.pathname.endsWith(`/admin/makerspace/${SEED.makerspaceId}/inventory`), async route => {
    if (route.request().method() !== "GET") return route.fallback();
    const response = await route.fetch();
    const body = await response.json() as { results: Product[] };
    const row = body.results.find(entry => entry.id === product.id) ?? body.results[0];
    await route.fulfill({ response, json: { ...body, count, next: null, previous: null,
      results: Array.from({ length: count }, (_, index) => ({ ...row, id: index ? 900_000 + index : row.id, name: index ? `${row.name} ${index}` : row.name })) } });
  });
  await staffConsole(page, `inventory?q=${encodeURIComponent(product.name)}`);
  await expect(page.getByText(product.name, { exact: true }).first()).toBeVisible({ timeout: 15_000 });
}

/** Forty members in the register, whatever the seed holds. */
async function registerOf(page: Page, staff: StaffApi) {
  await staff.installModules("membership");
  await staff.enableFeatures("membership.register_tools", "membership.register_bulk", "membership.renewal_desk");
  await page.route(url => url.pathname.endsWith(`/admin/makerspaces/${SEED.makerspaceId}/member-register`), route => route.fulfill({
    json: Array.from({ length: 40 }, (_, index) => ({
      membership_id: index + 1, unit: null, member_number: `TNK-${index + 1}`, name: `Member ${index + 1}`, email: `m${index + 1}@example.org`,
      plan: "Annual", standing: "active", term_ends_at: "2030-03-31T00:00:00Z", source: "join", joined_at: "2026-01-04T00:00:00Z" })),
  }));
  await staffConsole(page, "members?section=register");
  await expect(page.getByText("Member 1", { exact: true }).first()).toBeVisible({ timeout: 15_000 });
}

/** Bar visible, not behind the phone top bar, clickable, and not over the focused control of the last row. */
async function barStaysUsable(page: Page) {
  const ticks = page.getByRole("main").getByRole("checkbox", { name: /^Select (?!all)/ });
  await ticks.first().check();
  const clear = page.getByRole("button", { name: "Clear selection" });
  await expect(clear).toBeVisible();
  await ticks.last().scrollIntoViewIfNeeded();
  await page.mouse.move(200, HEIGHT / 2);
  await page.mouse.wheel(0, 5_000);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(200);

  const button = await boxOf(clear);
  expect(button.y).toBeGreaterThanOrEqual(0);
  expect(button.y + button.height).toBeLessThanOrEqual(HEIGHT);
  const topBar = page.locator("[data-app-shell] header").filter({ has: page.getByRole("button", { name: /^Open navigation/ }) });
  if (page.viewportSize()!.width < 1024) {
    await expect(topBar, "the phone and tablet top bar").toBeVisible();
    const header = await boxOf(topBar);
    expect(button.y, "below the phone top bar").toBeGreaterThanOrEqual(header.y + header.height);
  }
  expect(await isOnTop(clear), "nothing covers Clear selection").toBe(true);

  const last = ticks.last();
  await last.focus();
  expect(await isOnTop(last), "the bar does not cover the focused control of the last row").toBe(true);
}

for (const width of [375, 768, 1280]) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: HEIGHT } });

    test("the inventory bulk bar stays on screen while the list scrolls", async ({ page, request }) => {
      await inventoryOf(page, await item(await StaffApi.open(request)), 24);
      await barStaysUsable(page);
    });

    test("the member register's bulk bar stays on screen while the list scrolls", async ({ page, request }) => {
      await registerOf(page, await StaffApi.open(request));
      await barStaysUsable(page);
    });

    test("a row menu in a one-row table is not cut off", async ({ page, request }) => {
      const product = await item(await StaffApi.open(request));
      await inventoryOf(page, product, 1);
      await page.getByRole("button", { name: `Actions for ${product.name}` }).click();
      const last = page.getByRole("menuitem").last();
      await expect(last).toHaveText(/Archive/);
      const box = await boxOf(last);
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.y + box.height).toBeLessThanOrEqual(HEIGHT);
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(width);
      expect(await isOnTop(last)).toBe(true);
      await last.click();
      await expect(page.getByRole("dialog", { name: `Archive ${product.name}?` })).toBeVisible();
    });
  });
}

async function archiveDialog(page: Page, product: Product) {
  await page.getByRole("button", { name: `Actions for ${product.name}` }).click();
  await page.getByRole("menuitem", { name: /Archive/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  return dialog;
}

for (const width of [375, 640, 768]) for (const dir of ["ltr", "rtl"] as const) {
  test(`a long dialog title keeps clear of the close button at ${width}px (${dir})`, async ({ page, request }) => {
    await page.setViewportSize({ width, height: HEIGHT });
    const product = await item(await StaffApi.open(request));
    await inventoryOf(page, product, 1);
    const dialog = await archiveDialog(page, product);
    await page.evaluate(value => { document.documentElement.dir = value; }, dir);
    const title = dialog.getByRole("heading").first();
    // 80 letters, one word of 60: what a German label or an item name can really do.
    await title.evaluate(node => { node.textContent = `${"Genehmigungsverfahrensbeschleunigung".padEnd(60, "s")} der Werkstattnutzung`; });
    const close = dialog.getByRole("button", { name: "Close dialog" });
    const button = await boxOf(close);
    expect(Math.min(button.width, button.height)).toBeGreaterThanOrEqual(44);
    const { lines, fits } = await title.evaluate(node => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return { fits: node.scrollWidth <= node.clientWidth,
        lines: [...range.getClientRects()].map(line => ({ x: line.x, y: line.y, width: line.width, height: line.height })) };
    });
    expect(fits, "the title is not wider than its box").toBe(true);
    expect(lines.length).toBeGreaterThan(0);
    const meets = (line: Box) => line.x < button.x + button.width && line.x + line.width > button.x
      && line.y < button.y + button.height && line.y + line.height > button.y;
    expect(lines.filter(meets), "no line of the title runs under the close button").toEqual([]);
  });
}

test("a dialog opened from the keyboard takes the focus, keeps it and gives it back", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("stocktake");
  await staffConsole(page, "stocktake");
  const opener = page.getByRole("button", { name: "Start count" }).first();
  await opener.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Start count" });
  await expect(dialog).toBeVisible();
  // This dialog is mounted closed and opened later, the case that used to leave the focus on the page behind it.
  const inside = () => page.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"], [data-toast-host]')));
  await expect.poll(inside).toBe(true);
  // WebKit follows the macOS setting and may skip buttons on Tab; leaving the dialog is wrong in every engine.
  for (let press = 0; press < 10; press += 1) {
    await page.keyboard.press("Tab");
    expect(await inside(), `after Tab ${press + 1}`).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(opener).toBeFocused();
});

test("the page behind a dialog does not scroll", async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: HEIGHT });
  const product = await item(await StaffApi.open(request));
  await inventoryOf(page, product, 24);
  await page.mouse.move(700, HEIGHT / 2);
  await page.mouse.wheel(0, 150);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const opener = page.getByRole("button", { name: /^Actions for / }).nth(4);
  await opener.click();
  await page.getByRole("menuitem", { name: /Archive/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  const before = await page.evaluate(() => window.scrollY);
  expect(before).toBeGreaterThan(0);
  const box = await boxOf(dialog);
  for (const [x, y] of [[8, HEIGHT / 2], [box.x + box.width / 2, box.y + box.height / 2]]) {
    await page.mouse.move(x, y);
    await page.mouse.wheel(0, 400);
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => window.scrollY)).toBe(before);
  }
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  expect(await page.evaluate(() => window.scrollY)).toBe(before);
});

// leave-guard-r3 F6: two moves in the same tick, which only a browser joins into one.
for (const [answer, stays] of [["Keep editing", true], ["Leave page", false]] as const) {
  test(`after two quick Backs "${answer}" leaves address and page together`, async ({ page, request }) => {
    await StaffApi.open(request);
    await staffConsole(page, "requests");
    await page.getByRole("link", { name: "Inventory", exact: true }).first().click();
    await expect(page).toHaveURL(/inventory/);
    await page.getByRole("link", { name: "Settings", exact: true }).first().click();
    await expect(page).toHaveURL(/settings/);
    const name = page.getByRole("main").getByRole("textbox").first();
    await name.fill("Typed and not saved");
    const form = page.url();
    await page.evaluate(() => { history.back(); history.back(); });
    await page.getByRole("dialog", { name: "Leave without saving?" }).getByRole("button", { name: answer }).click();
    await page.waitForTimeout(500);
    if (stays) {
      expect(page.url()).toBe(form);
      await expect(name).toHaveValue("Typed and not saved");
    } else await expect(page).toHaveURL(/inventory|requests/);
    const heading = await page.getByRole("heading", { level: 1 }).first().textContent();
    await page.reload();
    await expect(page.getByRole("heading", { level: 1 }).first()).toHaveText(heading ?? "");
  });
}

/** With a row ticked, no control that gets the focus lies under the bar, forwards or backwards. */
async function focusStaysInView(page: Page) {
  const ticks = page.getByRole("main").getByRole("checkbox", { name: /^Select (?!all)/ });
  await ticks.first().check();
  await expect(page.getByRole("button", { name: "Clear selection" })).toBeVisible();
  const covered = () => page.evaluate(() => {
    const active = document.activeElement as HTMLElement;
    if (!active.closest("main") || active.id === "main-content") return "";
    const box = active.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    const label = (active as HTMLInputElement).labels?.[0];
    return hit && (active.contains(hit) || hit.contains(active) && !hit.closest(".sw-selection-bar") || label?.contains(hit)) ? "" : `${active.tagName} ${active.getAttribute("aria-label") ?? active.textContent}`;
  });
  const hidden: string[] = [];
  for (const [key, from] of [["Tab", ticks.first()], ["Shift+Tab", ticks.last()]] as const) {
    await from.focus();
    for (let press = 0; press < 20; press += 1) {
      await page.keyboard.press(key);
      const name = await covered();
      if (name) hidden.push(`${key} ${press + 1}: ${name}`);
    }
  }
  expect(hidden, "controls under the bar").toEqual([]);
  await ticks.last().focus();
  expect(await isOnTop(ticks.last()), "the last row").toBe(true);
}

for (const [width, height] of [[375, 667], [640, 360], [375, 360], [1280, 800]]) {
  test(`the focus is never under the bulk bar at ${width}x${height}`, async ({ page, request }) => {
    await page.setViewportSize({ width, height });
    const staff = await StaffApi.open(request);
    await inventoryOf(page, await item(staff), 24);
    await focusStaysInView(page);
    await registerOf(page, staff);
    await page.getByRole("main").getByRole("checkbox", { name: /^Select (?!all)/ }).first().check();
    await page.getByLabel("Bulk action", { exact: true }).selectOption({ label: "Give a title" });
    await focusStaysInView(page);
  });
}

/** 60 rows over three pages; page 3 is gone as soon as `gone()` says so. */
async function pagesOf(page: Page, product: Product, gone: () => boolean) {
  await page.route(url => url.pathname.endsWith(`/admin/makerspace/${SEED.makerspaceId}/inventory`), async route => {
    if (route.request().method() !== "GET") return route.fallback();
    const url = new URL(route.request().url());
    const at = Number(url.searchParams.get("page") ?? 1);
    if (at === 3 && gone()) return route.fulfill({ status: 404, json: { detail: "Invalid page.", code: "not_found" } });
    url.searchParams.delete("page");
    const response = await route.fetch({ url: url.toString() });
    const body = await response.json() as { results: Product[] };
    await new Promise(resolve => setTimeout(resolve, 300)); // Long enough to see the loader.
    await route.fulfill({ response, json: { ...body, count: 60, next: null, previous: null,
      results: Array.from({ length: at === 3 ? 12 : 24 }, (_, index) => ({ ...body.results[0], id: at * 100_000 + index, name: `Page ${at} row ${index + 1}` })) } });
  });
  await staffConsole(page, `inventory?q=${encodeURIComponent(product.name)}`);
  await expect(page.getByText("Page 1 row 1", { exact: true }).first()).toBeVisible({ timeout: 15_000 });
}

test("paging keeps the focus on the pager, and a last page that is gone steps back", async ({ page, request }) => {
  let gone = false;
  await pagesOf(page, await item(await StaffApi.open(request)), () => gone);
  const pager = page.getByRole("navigation", { name: "Pagination" });
  await pager.getByRole("button", { name: "Next" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Page 2 row 1", { exact: true }).first()).toBeVisible();
  await expect(pager.getByRole("button", { name: "Next" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Page 3 row 1", { exact: true }).first()).toBeVisible();
  await expect(pager.getByRole("button", { name: "Previous" })).toBeFocused();
  gone = true;
  await page.reload();
  await expect(page.getByText("Page 2 row 1", { exact: true }).first()).toBeVisible({ timeout: 15_000 });
  await expect(page).toHaveURL(/page=2/);
});

const focusPlace = (page: Page) => page.evaluate(() => document.activeElement?.closest('[role="dialog"]') ? "dialog"
  : document.activeElement?.id || document.activeElement?.tagName);

test("the focus stays in a dialog after a press on its text, while it saves, and has a place when the row is gone", async ({ page, request }) => {
  const product = await item(await StaffApi.open(request));
  let archived = false;
  await inventoryOf(page, product, 1);
  await page.route(url => url.pathname.includes("/inventory"), async route => {
    if (route.request().method() === "GET") return archived ? route.fulfill({ json: { count: 0, next: null, previous: null, results: [] } }) : route.fallback();
    await new Promise(resolve => setTimeout(resolve, 800));
    archived = true;
    return route.continue();
  });
  const dialog = await archiveDialog(page, product);
  for (const key of ["Shift+Tab", "Tab"]) {
    await dialog.locator("p").first().click();
    await page.keyboard.press(key);
    expect(await focusPlace(page), key).toBe("dialog");
  }
  await dialog.getByRole("button", { name: /Archive/ }).last().click();
  await page.waitForTimeout(300);
  expect(await focusPlace(page), "while it saves").toBe("dialog");
  await expect(dialog).toBeHidden();
  await expect.poll(() => focusPlace(page), "after the row went").not.toBe("BODY");
});

test("a refused camera leaves the focus on Close", async ({ page, request }) => {
  await StaffApi.open(request);
  await staffConsole(page, "scan");
  await page.getByRole("button", { name: /scan/i }).first().click();
  const dialog = page.getByRole("dialog", { name: "QR scanner" });
  await expect(dialog.getByRole("button", { name: "Try again" })).toBeVisible({ timeout: 15_000 });
  await expect(dialog.getByRole("button", { name: "Close" })).toBeFocused();
});

test("a dialog on a short page does not move the page", async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 2400 });
  const product = await item(await StaffApi.open(request));
  await inventoryOf(page, product, 1);
  expect(await page.evaluate(() => document.documentElement.scrollHeight <= document.documentElement.clientHeight), "the page is short").toBe(true);
  const main = page.locator("#main-content");
  const before = await boxOf(main);
  await archiveDialog(page, product);
  expect((await boxOf(main)).width).toBe(before.width);
});

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { watchConsoleMail } from "../consoleMail";
import { API_URL, SEED, ownText } from "../helpers";
import { MANAGER, StaffApi, publishedEvent, rowsOf, staffConsole, unique } from "../r2";
import { DESK, PHONE, expectNoSideScroll, expectOff, expectPlainWords, newPerson, newStaff, withFeaturesOff, withModuleOff } from "./support-a";
import { confirmIdentity, moreAction, space } from "./support-b";

// J27, a stranger buys, gives, and brings something back. r2-shop.spec.ts covers a signed-in member's order, a till sale
// and a drawer closed by one person; r3-ux-c-donations-desk.spec.ts covers gifts written down at the desk.

test.setTimeout(300_000);
type Variant = { id: number; sku: string; price: string; on_hand: number; available: number };
type Product = { id: number; name: string; category: string; variants: Variant[] };
type Order = { id: number; status: string; total: string; pickup_code: string; lines: { id: number }[] };
type CashSession = { id: number; status: string; expected_now?: string; opening_float: string };
const ON = ["shop.online", "shop.guest_checkout", "shop.holds", "shop.public_stock", "shop.receipts", "shop.returns", "shop.bundles", "shop.order_limits",
  "shop.event_pickup", "shop.cash_up", "charges.enabled", "charges.shop"];

async function shopFor(request: APIRequestContext) {
  const staff = await StaffApi.open(request);
  await staff.installModules("shop", "events");
  await staff.setFeatures(ON, ["payments.shop"]);
  return staff;
}

async function stocked(staff: StaffApi, label: string, price: string, stock: number, extra: Record<string, unknown> = {}): Promise<Product> {
  const product = await staff.post<Product>(`/admin/makerspaces/${staff.makerspaceId}/shop/products/`, {
    name: unique(label), category: unique("Shelf"), kind: "merch", is_public: true, is_active: true, variants: [{ name: "Standard", sku: unique("SKU").replace(/\W/g, "").slice(0, 24), price }], ...extra,
  });
  if (stock) await staff.post(`/admin/shop/variants/${product.variants[0].id}/stock/`, { kind: "restock", quantity: stock, reason: "Journey stock" });
  return product;
}
const shelf = async (staff: StaffApi, product: Product) => (await staff.get<Product>(`/admin/shop/products/${product.id}/`)).variants[0].on_hand;

const cashSessions = (staff: StaffApi) => `/admin/makerspaces/${staff.makerspaceId}/shop/cash-sessions/`;

/** With the cash-up on, cash can only be taken while a drawer is open. */
async function openDrawer(staff: StaffApi) {
  const drawers = rowsOf(await staff.get<{ results: CashSession[] }>(cashSessions(staff)));
  if (!drawers.some((row) => row.status === "open")) await staff.post(cashSessions(staff), { opening_float: "50.00" });
}

/** The list is by name, 24 to a page, and keeps what earlier runs sold: the item's own category finds it on any page. */
async function openShelf(page: Page, product: Product) {
  await page.goto(space("shop"));
  await page.getByRole("group", { name: "Filter by category" }).getByRole("button", { name: product.category, exact: true }).click();
  await expect(page.getByText(product.name).first()).toBeVisible({ timeout: 15_000 });
}

async function fillBasket(page: Page, product: Product, quantity = 1) {
  await openShelf(page, product);
  await page.getByRole("button", { name: `Add to basket ${product.name}` }).click();
  const basket = page.getByRole("dialog", { name: "Your basket" });
  await expect(basket.getByRole("list", { name: "Basket" })).toContainText(product.name, { timeout: 15_000 });
  for (let more = 1; more < quantity; more += 1) await basket.getByRole("button", { name: new RegExp(`^One more ${product.name}`) }).click();
  return basket;
}

const address = () => `${unique("guest").toLowerCase().replace(/[^a-z0-9]/g, "")}@e2e.local`;

/** Name, address and the code from the mail, typed the way a stranger does. */
async function sayWho(page: Page, email: string) {
  const mail = watchConsoleMail(email, "Verify your email");
  await page.getByLabel("Your name").fill("Gita Guest");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByRole("button", { name: "Email me a code" }).click();
  await expect(ownText(page, `Code sent to ${email}. It may take a minute.`)).toBeVisible({ timeout: 15_000 });
  return mail.code();
}

const placed = (page: Page) => page.waitForResponse((answer) => answer.request().method() === "POST" && /\/shop\/orders\/$/.test(new URL(answer.url()).pathname));

test("a stranger buys the last two with an emailed code, collects them, and one comes back", async ({ page, request, browser }) => {
  const staff = await shopFor(request);
  const product = await stocked(staff, "Tote bag", "80.00", 2);
  const guest = await newPerson(browser, PHONE);
  const email = address();
  let order!: Order;
  let token = "";
  await test.step("the basket, a wrong code, then the right one", async () => {
    const basket = await fillBasket(guest, product, 2);
    const code = await sayWho(guest, email);
    const pay = basket.getByRole("button", { name: "Place order, pay at the desk" });
    await basket.getByLabel("Code from the email").fill(code.replace(/\d/g, (digit) => String((Number(digit) + 5) % 10)));
    await pay.click();
    await expectPlainWords(basket.getByRole("alert").first());
    expect(await shelf(staff, product)).toBe(2);
    await basket.getByLabel("Code from the email").fill(code);
    await expectNoSideScroll(guest);
    const answer = placed(guest);
    await pay.click();
    const body = await (await answer).json() as { order: Order; status_token: string };
    [order, token] = [body.order, body.status_token];
    await expect(guest.getByText("Order placed").first()).toBeVisible({ timeout: 15_000 });
    await expect(ownText(guest, order.pickup_code, { exact: true })).toBeVisible();
    await expect(ownText(guest, "We emailed you this code and a link to follow your order.")).toBeVisible();
  });

  await test.step("the order is readable only with its own link", async () => {
    await guest.getByRole("link", { name: "Follow this order" }).click();
    await expect(guest.getByRole("heading", { name: "Your order" }).first()).toBeVisible({ timeout: 15_000 });
    const read = (value: string) => request.get(`${API_URL}/api/v1/public/m/${SEED.slug}/shop/orders/${value}/`);
    expect((await read(token)).status()).toBe(200);
    expect((await read(`${token.slice(0, -4)}aaaa`)).status()).toBe(404);
    expect((await read(String(order.id))).status()).toBe(404);
  });

  await test.step("a second stranger is too late for the last ones", async () => {
    const late = await newPerson(browser, PHONE);
    await openShelf(late, product);
    await expect(late.getByRole("button", { name: `Add to basket ${product.name}` })).toHaveCount(0);
    await late.close();
  });

  await page.setViewportSize(DESK);
  await test.step("nothing leaves before it is paid; then it is paid and handed over for the code", async () => {
    const early = await staff.call("POST", `/admin/shop/orders/${order.id}/collect/`, { pickup_code: order.pickup_code }, false);
    expect(early.status).toBeGreaterThanOrEqual(400);
    await openDrawer(staff);
    await staffConsole(page, "shop");
    await page.getByRole("button", { name: new RegExp(`^#${order.id} ·`) }).click();
    await page.getByRole("button", { name: "Take payment" }).click();
    const pay = page.getByRole("dialog", { name: /^Take / });
    await pay.getByRole("radio", { name: "Cash" }).check();
    await pay.getByLabel("Hand the items over now").uncheck();
    await pay.getByRole("button", { name: "Record payment" }).click();
    await expect(pay).toBeHidden({ timeout: 15_000 });
    await page.getByRole("button", { name: "Mark ready" }).click();
    await page.getByRole("button", { name: "Hand over" }).click();
    const over = page.getByRole("dialog", { name: "Hand over the order" });
    await over.getByLabel("Pickup code").fill("WRONG1");
    await over.getByRole("button", { name: "Hand over" }).click();
    await expectPlainWords(over.getByRole("alert").first());
    await over.getByLabel("Pickup code").fill(order.pickup_code);
    await over.getByRole("button", { name: "Hand over" }).click();
    await expect(over).toBeHidden({ timeout: 15_000 });
    expect(await shelf(staff, product)).toBe(0);
  });

  await test.step("both come back: one to the shelf, one written off", async () => {
    for (const goesTo of ["Back to stock", "Write off"]) {
      await moreAction(page, "Return items");
      const back = page.getByRole("dialog", { name: "Return items" });
      await back.getByLabel("Quantity").fill("1");
      await back.getByLabel("Goes to").selectOption({ label: goesTo });
      await back.getByLabel("Reason").fill(goesTo === "Write off" ? "Torn seam" : "Wrong colour");
      await back.getByRole("button", { name: "Record return" }).click();
      await confirmIdentity(page, MANAGER, () => expect(back).toBeHidden({ timeout: 15_000 }));
    }
    expect(await shelf(staff, product), "one is back on the shelf").toBe(1);
    const cases = page.getByRole("region", { name: "Returns" }).getByText(/Refund case #\d+: approve it in the Refunds tab\./);
    await expect(cases).toHaveCount(2, { timeout: 15_000 });
    const numbers = (await cases.allInnerTexts()).map((text) => text.match(/#(\d+)/)![1]);
    expect(new Set(numbers).size, "both returns grow the order's one refund case").toBe(1);
    const owed = await staff.get<{ due_amount: string }>(`/admin/makerspace/${staff.makerspaceId}/refund-cases/${numbers[0]}`);
    expect(Number(owed.due_amount), "each return owes its money once").toBe(160);
    const again = await staff.call<{ code?: string }>("POST", `/admin/shop/orders/${order.id}/returns/`,
      { rows: [{ line_id: order.lines[0].id, quantity: 1, disposition: "restock" }], reason: "Again" }, false);
    expect(again.status, "a third one cannot come back").toBeGreaterThanOrEqual(400);
    expect(again.status).toBeLessThan(500);
    expect(await shelf(staff, product)).toBe(1);
    await page.getByRole("main").getByRole("button", { name: "More actions", exact: true }).first().click();
    await expect(page.getByRole("menuitem", { name: "Receipt" })).toBeVisible();
    await expect(page.getByRole("menuitem", { name: /^Return items/ })).toHaveCount(0);
  });
  await guest.close();
});

test("a price that changed in the basket, a limit per order, a kit, and pickup at an event", async ({ request, browser }) => {
  const staff = await shopFor(request);
  const cap = await stocked(staff, "Cap", "50.00", 10, { max_per_order: 2 });
  const screw = await stocked(staff, "Screw pack", "5.00", 6);
  const kit = await staff.post<Product>(`/admin/makerspaces/${staff.makerspaceId}/shop/products/`, {
    name: unique("Starter kit"), kind: "kit", bundle_mode: true, is_public: true, is_active: true, variants: [{ name: "Kit", sku: unique("KIT").replace(/\W/g, "").slice(0, 24), price: "12.00" }],
    component_input: [{ variant_id: screw.variants[0].id, quantity: 2 }],
  });
  const event = await publishedEvent(staff, unique("Maker market"));
  await staff.put(`/admin/makerspaces/${staff.makerspaceId}/shop/event-offers/${event.id}/`, { variant_ids: [cap.variants[0].id] });
  const guest = await newPerson(browser, DESK);
  await test.step("at most two, collected at the event, at the price now shown", async () => {
    const basket = await fillBasket(guest, cap, 2);
    await expect(basket.getByRole("button", { name: new RegExp(`^One more ${cap.name}`) })).toBeDisabled();
    await basket.getByLabel("Where will you collect it?").selectOption({ value: String(event.id) });
    const code = await sayWho(guest, address());
    await basket.getByLabel("Code from the email").fill(code);
    await staff.patch(`/admin/shop/products/${cap.id}/`, { variants: [{ ...cap.variants[0], name: "Standard", price: "60.00" }] });
    await basket.getByRole("button", { name: /^Place order/ }).click();
    await expect(basket.getByText("Prices changed since you looked. This is the new total; confirm to place the order at this price.")).toBeVisible({ timeout: 15_000 });
    const answer = placed(guest);
    await basket.getByRole("button", { name: "Confirm the new total" }).click();
    const { order } = await (await answer).json() as { order: Order };
    expect(Number(order.total)).toBe(120);
    await guest.getByRole("link", { name: "Follow this order" }).click();
    await expect(guest.getByText(`Pick up at ${event.title}`, { exact: false }).first()).toBeVisible({ timeout: 15_000 });
  });
  await test.step("a kit takes its parts from the shelf when it is sold", async () => {
    await openDrawer(staff);
    const sale = await staff.post<{ quote_digest?: string; digest?: string }>(`/admin/makerspaces/${staff.makerspaceId}/shop/pos/quote/`, { lines: [{ variant_id: kit.variants[0].id, quantity: 1 }] });
    await staff.post(`/admin/makerspaces/${staff.makerspaceId}/shop/pos/sale/`, {
      lines: [{ variant_id: kit.variants[0].id, quantity: 1 }], method: "cash", hand_over: true, quote_digest: sale.quote_digest ?? sale.digest,
    });
    expect(await shelf(staff, screw)).toBe(4);
  });
  await guest.close();
});

test("the drawer is counted by one person and confirmed by another", async ({ page, request, browser }) => {
  const staff = await shopFor(request);
  await staff.setFeatures(["billing.maker_checker"]);
  try {
    const sessions = cashSessions(staff);
    const colleague = await newStaff(request, staff, "Carla", "space_manager");
    const second = await StaffApi.openFor(request, colleague.account, SEED.slug);
    for (const open of rowsOf(await staff.get<{ results: CashSession[] }>(sessions)).filter((row) => row.status !== "closed")) {
      if (open.status === "open") await staff.post(`/admin/shop/cash-sessions/${open.id}/close/`, { counted_cash: open.expected_now ?? open.opening_float, note: "Left open by an earlier run" });
      await second.call("POST", `/admin/shop/cash-sessions/${open.id}/confirm/`, {}, false);
    }
    await page.setViewportSize(DESK);
    await staffConsole(page, "shop");
    await page.getByRole("tab", { name: "Cash-up" }).click();
    await page.getByLabel("Opening float").fill("100.00");
    await page.getByRole("button", { name: "Open the drawer" }).click();
    await page.getByLabel("Counted cash").fill("90.00");
    await page.getByLabel("Note (optional)").fill("Ten short after the market");
    await page.getByRole("button", { name: "Close and record the count" }).click();
    await expect(page.getByText(/You cannot confirm your own count\.|A different staff member checks the count and confirms it\./).first()).toBeVisible({ timeout: 15_000 });
    const mine = rowsOf(await staff.get<{ results: CashSession[] }>(sessions)).sort((a, b) => b.id - a.id)[0];
    expect((await staff.call("POST", `/admin/shop/cash-sessions/${mine.id}/confirm/`, {}, false)).status, "not your own count").toBeGreaterThanOrEqual(400);
    const desk = await newPerson(browser, DESK);
    await staffConsole(desk, "shop", colleague.account);
    await desk.getByRole("tab", { name: "Cash-up" }).click();
    await desk.getByRole("button", { name: "Confirm the count" }).click();
    await expect(desk.getByRole("heading", { name: "Drawer closed" })).toBeVisible({ timeout: 15_000 });
    await expect(ownText(desk, /10\.00 short/)).toBeVisible();
    expect(rowsOf(await staff.get<{ results: CashSession[] }>(sessions)).find((row) => row.id === mine.id)!.status).toBe("closed");
    await desk.close();
  } finally { await staff.setFeatures([], ["billing.maker_checker"]); }
});

test("a stranger gives with an emailed code and can follow the gift", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["finance.donations", "charges.enabled", "charges.donations"], ["payments.donations"]);
  const guest = await newPerson(browser, PHONE);
  const email = address();
  await guest.goto(space("donate"));
  const form = guest.getByRole("form", { name: "Give to this space" });
  await form.getByLabel(/^Amount \(/).fill("35.00");
  await form.getByLabel("Your name").fill("Gita Giver");
  await form.getByLabel("Email", { exact: true }).fill(email);
  const mail = watchConsoleMail(email, "Verify your email");
  await form.getByRole("button", { name: "Email me a code" }).click();
  await expect(form.getByText(`If ${email} can receive mail, a code is on its way.`)).toBeVisible({ timeout: 15_000 });
  await form.getByLabel("Code from the email").fill(await mail.code());
  await expectNoSideScroll(guest);
  await form.getByRole("button", { name: /^(Give|Continue to payment)$/ }).click();
  await expect(guest.getByText("Waiting for payment").first()).toBeVisible({ timeout: 15_000 });
  const gifts = rowsOf(await staff.get<{ results: { amount: string }[] }>(`/admin/makerspace/${staff.makerspaceId}/donations`));
  expect(JSON.stringify(gifts)).toContain(email);
  await withFeaturesOff(staff, ["finance.donations"], async () => {
    await guest.goto(space("donate"));
    await expect(guest.getByText(/taking donations|isn't available/).first()).toBeVisible({ timeout: 15_000 });
    await expect(guest.getByRole("button", { name: "Email me a code" })).toHaveCount(0);
  });
  await guest.close();
});

test("guest checkout off asks for an account; the shop off takes the page and the console section away", async ({ page, request, browser }) => {
  const staff = await shopFor(request);
  const product = await stocked(staff, "Switch mug", "10.00", 3);
  const guest = await newPerson(browser, PHONE);
  await withFeaturesOff(staff, ["shop.guest_checkout"], async () => {
    const basket = await fillBasket(guest, product);
    await expect(basket.getByText("Sign in to order from this shop.")).toBeVisible({ timeout: 15_000 });
    await expect(basket.getByRole("button", { name: "Email me a code" })).toHaveCount(0);
    const code = await request.post(`${API_URL}/api/v1/public/m/${SEED.slug}/shop/email-code/`, { data: { email: address() } });
    expect(code.status()).toBeGreaterThanOrEqual(400);
  });
  await withModuleOff(staff, "shop", async () => {
    await expectOff(staff, `/admin/makerspaces/${staff.makerspaceId}/shop/orders/`);
    await guest.goto(space("shop"));
    await expect(guest.getByText("This shop is not available.").first()).toBeVisible({ timeout: 15_000 });
    await page.setViewportSize(DESK);
    await staffConsole(page);
    await expect(page.getByRole("navigation").getByRole("link", { name: "Shop", exact: true })).toHaveCount(0);
  });
  expect(await shelf(staff, product), "the stock is untouched").toBe(3);
  await guest.close();
});

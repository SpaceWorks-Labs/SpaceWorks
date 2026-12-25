import { expect, test, type Page } from "@playwright/test";

import {
  MANAGER, StaffApi, memberApi, memberArea, pendingEventCharge, rowsOf, staffConsole, unique, type MemberPayment,
} from "../r2";
import { ownText, alerts } from "../helpers";
import { DESK, PHONE, apiUrl, expectAudit, expectNoSideScroll, newPerson, withModuleOff } from "./support-a";
import { PaymentStandIn, STANDIN_KEYS, chargeRow, confirmIdentity, memberChargeRow, pressSwitch, requireLocalStack, space } from "./support-b";

// J19, money online and by link. The provider is the local stand-in of support-b.ts, never a real one: the server asks it
// for a checkout, the person pays on its page, and it tells the real webhook endpoint with a signature made from the
// space's own test secret. Cash receipts and in-person refunds are r2-payment, r2-refund and r3-ux-c-refunds.

type StaffPayment = { id: number; status: string; amount: string; refunded_amount: string; settlement: unknown };
type Summary = { rows: { domain: string; currency: string; income: string; refunds: string }[] };

test.setTimeout(240_000);

let standIn: PaymentStandIn;
test.beforeEach(async ({ request }) => {
  requireLocalStack();
  standIn = new PaymentStandIn(request);
  await standIn.start();
});
test.afterEach(async ({ request }) => {
  await standIn.stop();
  // Other specs raise event charges with the rail off; leave it off for them.
  await (await StaffApi.open(request)).setFeatures([], ["payments.events", "payments.donations"]);
});

const staffPayment = async (staff: StaffApi, id: number) => {
  for (const status of ["paid_online", "paid_offline", "pending"]) {
    const row = rowsOf(await staff.get<{ results: StaffPayment[] }>(
      `/admin/makerspace/${staff.makerspaceId}/payments?status=${status}&ordering=-created_at`)).find((item) => item.id === id);
    if (row) return row;
  }
  throw new Error(`charge ${id} is in none of the staff payment lists`);
};

const memberPayment = async (member: StaffApi, id: number) => rowsOf(await member.get<MemberPayment[] | { results: MemberPayment[] }>(
  `/member/makerspaces/${member.makerspaceId}/payments`)).find((row) => row.id === id)!;

/** What the finance summary says came in and went back this month, in minor units, per currency and area. */
async function books(staff: StaffApi, domain: string) {
  const day = (offset: number) => new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10);
  const { rows } = await staff.get<Summary>(`/admin/makerspace/${staff.makerspaceId}/finance/summary?start=${day(-1)}&end=${day(1)}`);
  const minor = (field: "income" | "refunds") => rows.filter((row) => row.domain === domain && row.currency.toLowerCase() === "usd")
    .reduce((sum, row) => sum + Math.round(Number(row[field]) * 100), 0);
  return { income: minor("income"), refunds: minor("refunds") };
}

/** Saves the test keys on the settings page and proves they are not shown again. */
async function connectProvider(staff: StaffApi, page: Page) {
  await staffConsole(page, "settings/money");
  await page.getByLabel("Payment provider").selectOption({ label: "Razorpay" });
  await page.getByLabel("Razorpay key ID", { exact: true }).fill(STANDIN_KEYS.id);
  await page.getByLabel("Razorpay API key secret", { exact: true }).fill(STANDIN_KEYS.secret);
  await page.getByLabel("Razorpay webhook secret", { exact: true }).fill(STANDIN_KEYS.webhook);
  // Keys of an earlier run show the same words before the save, so the server's answer is what says that it is done.
  const saved = page.waitForResponse((response) => response.url().endsWith("/payment-settings") && response.request().method() === "PATCH" && response.ok(),
    { timeout: 45_000 });
  await page.getByRole("button", { name: "Save changes" }).first().click();
  await confirmIdentity(page, MANAGER, async () => {
    await saved;
    await expect(ownText(page, "Saved value set")).toHaveCount(3, { timeout: 15_000 });
  });
  await page.reload();
  await expect(ownText(page, "Saved value set")).toHaveCount(3, { timeout: 15_000 });
  for (const field of ["Razorpay key ID", "Razorpay API key secret"]) await expect(page.getByLabel(field, { exact: true })).toHaveValue("");
  const html = await page.content();
  expect(html).not.toContain(STANDIN_KEYS.secret);
  expect(html).not.toContain(STANDIN_KEYS.webhook);
  const settings = await staff.get<{ razorpay_webhook_url: string }>(`/admin/makerspace/${staff.makerspaceId}/payment-settings`);
  expect(JSON.stringify(settings)).not.toContain(STANDIN_KEYS.secret);
  standIn.useWebhook(settings.razorpay_webhook_url);
}

async function openCheckout(page: Page, label: string) {
  await page.goto(space("member/payments"));
  const row = memberChargeRow(page, label);
  await row.getByRole("button", { name: "Pay online" }).or(row.getByRole("link", { name: "Pay now" })).click();
  await expect(page.getByRole("heading", { name: "Test checkout" })).toBeVisible();
}

test("a member pays online, a declined card and a forged notice change nothing, and staff refund it in two parts", async ({ browser, request }) => {
  const staff = await StaffApi.open(request);
  const member = await memberApi(request);
  const { charge } = await pendingEventCharge(staff, member, "J19 paid workshop", "20.00");
  const { charge: cash } = await pendingEventCharge(staff, member, "J19 paid twice", "7.00");
  await staff.setFeatures(["finance.ledger"], ["billing.maker_checker"]);
  const desk = await newPerson(browser, DESK);
  await staffConsole(desk);
  const installed = (await staff.get<{ enabled_modules: string[] }>(`/admin/makerspaces/${staff.makerspaceId}`)).enabled_modules;
  if (!installed.includes("payments")) await pressSwitch(desk, { key: "payments", label: "Payments" }, true);
  await staff.setFeatures(["payments.enabled", "payments.events"]);
  await connectProvider(staff, desk);
  const before = await books(staff, "events");

  const phone = await newPerson(browser, PHONE);
  await standIn.attach(phone.context());
  await memberArea(phone, "payments");

  await test.step("coming back without paying leaves the debt", async () => {
    await openCheckout(phone, charge.subject_label);
    await phone.goto(space("member/payments?checkout=cancelled"));
    await expect(ownText(phone, /Checkout was cancelled and nothing was charged/)).toBeVisible();
    await expect(memberChargeRow(phone, charge.subject_label).getByText("Pending", { exact: true })).toBeVisible();
    await expectNoSideScroll(phone);
  });

  await test.step("a declined card leaves the debt", async () => {
    await openCheckout(phone, charge.subject_label);
    await phone.getByRole("link", { name: "Pay with a card that is declined" }).click();
    await expect(alerts(phone)).toHaveText("The card was declined.");
    expect((await memberPayment(member, charge.id)).status).toBe("pending");
  });

  await test.step("a notice with a wrong signature is refused and changes nothing", async () => {
    const forged = await standIn.forge(standIn.linkFor(charge.id));
    expect(forged.status()).toBe(400);
    expect((await memberPayment(member, charge.id)).status).toBe("pending");
  });

  await test.step("the member pays, comes back, and the row turns paid by itself", async () => {
    await phone.getByRole("link", { name: "Pay with the test card" }).click();
    await expect(phone.getByRole("heading", { name: "Payment received" })).toBeVisible();
    await phone.getByRole("link", { name: "Return to the space" }).click();
    await expect(ownText(phone, /Your payment is being confirmed by the provider/)).toBeVisible({ timeout: 15_000 });
    const row = memberChargeRow(phone, charge.subject_label);
    await expect(row.getByText("Paid online", { exact: true })).toBeVisible({ timeout: 35_000 });
    await expect(row.getByText("Paid with Visa ••1111")).toBeVisible();
    await expect(row.getByRole("button", { name: "Pay online" })).toHaveCount(0);
  });

  await test.step("the provider telling us twice settles it once", async () => {
    expect((await standIn.payAgain(standIn.linkFor(charge.id))).status()).toBe(200);
    await expectAudit(staff, "payment.paid_online", charge.id);
    expect((await books(staff, "events")).income - before.income).toBe(2000);
  });

  await test.step("staff take cash while the member is at the provider: the later card payment is flagged, not lost", async () => {
    await openCheckout(phone, cash.subject_label);
    await staffConsole(desk, `payments?q=${encodeURIComponent(cash.subject_label)}`);
    await chargeRow(desk, cash.id).getByRole("button", { name: "Mark paid" }).click();
    const receipt = desk.getByRole("dialog", { name: "Record payment" });
    await receipt.getByLabel("Method").selectOption({ label: "Cash" });
    await receipt.getByLabel("Reference").fill(unique("J19-CASH").replace(/\s+/g, "-"));
    await receipt.getByRole("button", { name: "Save receipt" }).click();
    // Rows behind an open dialog are hidden from the page's roles, so the dialog has to go before the list says anything.
    await expect(receipt).toBeHidden({ timeout: 15_000 });
    await expect(chargeRow(desk, cash.id)).toHaveCount(0);
    // The stand-in was told to close the link, but a payment already under way can still arrive.
    expect(standIn.linkFor(cash.id).status).toBe("cancelled");
    await phone.getByRole("link", { name: "Pay with the test card" }).click();
    await expect(phone.getByRole("heading", { name: "Payment received" })).toBeVisible();
    const row = await staffPayment(staff, cash.id);
    expect(row.status).toBe("paid_offline");
    expect(row.settlement).toBeTruthy();
    await expectAudit(staff, "payment.double_paid_refund_required", cash.id);
  });

  await test.step("staff refund a part online, cannot refund more than is left, then refund the rest", async () => {
    await staffConsole(desk, `payments?payment=${charge.id}`);
    const refund = async (amount: string) => {
      await chargeRow(desk, charge.id).getByRole("button", { name: /^Actions for/ }).click();
      await desk.getByRole("menuitem", { name: "Refund", exact: true }).click();
      const dialog = desk.getByRole("dialog", { name: "Refund payment $20.00" });
      await dialog.getByLabel("Refund amount").fill(amount);
      await dialog.getByRole("button", { name: /^Refund \$/ }).click();
      return dialog;
    };
    await expect(await refund("5.00")).toBeHidden({ timeout: 15_000 });
    await expect(chargeRow(desk, charge.id).getByText("$5.00", { exact: true })).toBeVisible();
    const tooMuch = await refund("15.01");
    await expect(tooMuch.getByText("Refund amount cannot exceed the remaining balance.")).toBeVisible();
    await tooMuch.getByLabel("Refund amount").fill("15.00");
    await tooMuch.getByRole("button", { name: /^Refund \$/ }).click();
    await expect(tooMuch).toBeHidden({ timeout: 15_000 });
    await expect.poll(async () => Number((await staffPayment(staff, charge.id)).refunded_amount)).toBe(20);
    const sent = standIn.refunds.filter((row) => row.payment_id === standIn.linkFor(charge.id).paymentId);
    expect(sent.map((row) => row.amount)).toEqual([500, 1500]);
  });

  await test.step("the finance screen adds up to the same money", async () => {
    const after = await books(staff, "events");
    expect(after.income - before.income).toBe(2000 + 700);
    expect(after.refunds - before.refunds).toBe(2000);
    await staffConsole(desk, "finance");
    const table = desk.getByRole("region", { name: "Income and spending by month and area" });
    await expect(table.getByRole("row").filter({ hasText: "Events" }).first()).toBeVisible();
    await expect(desk.getByRole("heading", { name: "USD in this range" })).toBeVisible();
  });

  await phone.context().close();
  await desk.context().close();
});

test("staff make a payment link, someone without an account pays it once, and it cannot be paid again", async ({ browser, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("payments");
  await staff.setFeatures(["billing.pay_links", "finance.donations", "finance.sponsors", "charges.enabled", "charges.donations",
    "payments.enabled", "payments.donations"], ["billing.maker_checker"]);
  const desk = await newPerson(browser, DESK);
  await connectProvider(staff, desk);
  const sponsor = await staff.post<{ id: number }>(`/admin/makerspace/${staff.makerspaceId}/sponsors`, { name: unique("J19 Sponsor"), show_on_wall: false });
  const owed = await staff.post<{ payment_id: number }>(`/admin/makerspace/${staff.makerspaceId}/sponsors/${sponsor.id}/charges`,
    { amount: "40.00", description: "Prize money" });

  let address = "";
  await test.step("staff create the link from the charge", async () => {
    await staffConsole(desk, `payments?payment=${owed.payment_id}`);
    await chargeRow(desk, owed.payment_id).getByRole("button", { name: /^Actions for/ }).click();
    await desk.getByRole("menuitem", { name: "Pay link" }).click();
    const dialog = desk.getByRole("dialog", { name: "Pay link" });
    await dialog.getByRole("button", { name: "Create link" }).click();
    await expect(ownText(dialog, /It shows the amount, never who owes it/)).toBeVisible();
    address = new URL((await ownText(dialog, /^https?:\/\/.*\/pay\//).innerText()).trim()).pathname;
  });

  const visitor = await newPerson(browser, PHONE);
  await standIn.attach(visitor.context());
  await test.step("a signed-out visitor pays on a phone", async () => {
    await visitor.goto(address);
    await expect(visitor.getByRole("heading", { name: "Pay $40.00" })).toBeVisible();
    await expectNoSideScroll(visitor);
    await visitor.getByRole("button", { name: "Pay online" }).click();
    await visitor.getByRole("link", { name: "Pay with the test card" }).click();
    await visitor.getByRole("link", { name: "Return to the space" }).click();
    // The provider's notice came before the visitor did, so the page they return to is already the receipt.
    await expect(visitor.getByRole("heading", { name: "Paid $40.00" })).toBeVisible({ timeout: 15_000 });
    expect((await staffPayment(staff, owed.payment_id)).status).toBe("paid_online");
    await expectAudit(staff, "payment.paid_online", owed.payment_id);
  });

  await test.step("the used link says so and offers no second payment", async () => {
    await visitor.goto(address);
    await expect(ownText(visitor, /Nothing more to pay\./)).toBeVisible();
    await expect(visitor.getByRole("button", { name: "Pay online" })).toHaveCount(0);
    const again = await request.post(apiUrl(`/public${address}/checkout`));
    expect(again.status()).toBeGreaterThanOrEqual(400);
    expect(standIn.links.size).toBe(1);
  });
  // An unknown or expired link is r3-ux-a-money "an expired pay link explains itself".
  await visitor.context().close();
  await desk.context().close();
});

test("a member discount made in the browser lowers the next charge and names itself", async ({ page, request }) => {
  await page.setViewportSize(DESK);
  const staff = await StaffApi.open(request);
  const member = await memberApi(request);
  await staff.installModules("membership", "events");
  await staff.setFeatures(["charges.enabled", "charges.pricing", "charges.discounts", "charges.events"], ["payments.events"]);
  const name = unique("J19 member rate");
  await staffConsole(page, "settings/pricing");
  await page.getByRole("button", { name: "New discount" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Percent off (%)").fill("50");
  await page.getByRole("button", { name: "Create discount" }).click();
  await expect(ownText(page, name)).toBeVisible();
  type Discount = { id: number; name: string; percent_bps: number };
  const saved = (await staff.get<Discount[]>(`/admin/makerspace/${staff.makerspaceId}/pricing/discounts`)).find((row) => row.name === name);
  expect(saved?.percent_bps).toBe(5000);
  try {
    const { charge } = await pendingEventCharge(staff, member, "J19 discounted", "18.00");
    expect(Number(charge.amount)).toBe(9);
  } finally {
    await staff.post(`/admin/makerspace/${staff.makerspaceId}/pricing/discounts/${saved!.id}/archive`);
  }
});

test("payments off: nothing is offered online, the debt stays, and staff can still take cash", async ({ browser, request }) => {
  const staff = await StaffApi.open(request);
  const member = await memberApi(request);
  const { charge } = await pendingEventCharge(staff, member, "J19 rail off", "11.00");
  await staff.installModules("payments");
  await staff.setFeatures(["payments.enabled", "payments.events"]);
  const desk = await newPerson(browser, DESK);
  await connectProvider(staff, desk);
  await expect.poll(async () => (await memberPayment(member, charge.id)).online_payment_available).toBe(true);

  await withModuleOff(staff, "payments", async () => {
    const phone = await newPerson(browser, PHONE);
    await memberArea(phone, "payments");
    const row = memberChargeRow(phone, charge.subject_label);
    await expect(row.getByText("Pay at the space")).toBeVisible();
    await expect(row.getByRole("button", { name: "Pay online" })).toHaveCount(0);
    const refused = await member.call("POST", `/member/makerspaces/${staff.makerspaceId}/payments/${charge.id}/checkout`, {}, false);
    expect(refused.status).toBeGreaterThanOrEqual(400);
    expect(standIn.links.size).toBe(0);
    await staffConsole(desk, `payments?q=${encodeURIComponent(charge.subject_label)}`);
    await chargeRow(desk, charge.id).getByRole("button", { name: "Mark paid" }).click();
    const receipt = desk.getByRole("dialog", { name: "Record payment" });
    await receipt.getByLabel("Method").selectOption({ label: "Cash" });
    await receipt.getByRole("button", { name: "Save receipt" }).click();
    await expect(receipt).toBeHidden({ timeout: 15_000 });
    await expect(chargeRow(desk, charge.id)).toHaveCount(0);
    expect((await staffPayment(staff, charge.id)).status).toBe("paid_offline");
    await phone.context().close();
  });
  await desk.context().close();
});

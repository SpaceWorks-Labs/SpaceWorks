import { expect, test, type Page } from "@playwright/test";

import { API_URL, SEED, alerts, ownText } from "../helpers";
import { StaffApi, isoIn, localInput, memberArea, rowsOf, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, acceptedRequest, evidence, expectAudit, expectNoSideScroll, expectStock, findRequest,
  issuedRequest, makeReadyToBorrow, newContainer, newMember, newPerson, newProduct, space, withFeaturesOff,
} from "./support-a";

// J09: a member keeps a loan longer, waits in line for an item that is out, and asks to hear when another is back.
// No other browser spec renews a loan, joins a waitlist or waives a fee.

type Policy = Record<string, unknown>;
type Entry = { id: number; product: number; status: string; position: number | null };

/** Opens an item with its borrowing card: beside the text on a desk, behind the "Request" bar on a phone. */
async function openItem(page: Page, id: number) {
  await page.goto(space(`items/${id}`));
  const phone = (page.viewportSize()?.width ?? 1440) < 768;
  if (phone) await page.getByRole("button", { name: "Request", exact: true }).click();
  const card = phone ? page.getByRole("dialog", { name: "Borrow this item" }) : page.getByRole("complementary", { name: "Borrow this item" });
  await expect(card).toBeVisible({ timeout: 15_000 });
}
const policyPath = (staff: StaffApi) => `/admin/makerspace/${staff.makerspaceId}/return-policy`;
const timingPath = (staff: StaffApi) => `/admin/makerspace/${staff.makerspaceId}/loan-reservation-policy`;
const line = async (member: StaffApi) => rowsOf(await member.get<Entry[]>(`/member/makerspaces/${SEED.makerspaceId}/waitlist`));

/** Runs with the lending rules changed and puts the space's own back. */
async function withLendingRules(staff: StaffApi, policy: Policy, run: () => Promise<void>) {
  const rules = await staff.get<Policy>(policyPath(staff));
  const timing = await staff.get<Policy>(timingPath(staff));
  try {
    await staff.patch(policyPath(staff), policy);
    await run();
  } finally {
    await staff.patch(policyPath(staff), rules);
    await staff.put(timingPath(staff), timing);
  }
}

async function giveBack(staff: StaffApi, requestId: number, purpose: string, boxCode: string) {
  const row = (await findRequest(staff, "active-loans", purpose))!;
  await staff.post(`/admin/requests/${requestId}/return`, {
    evidence_id: await evidence(staff, "return"), box_code: boxCode, remark: "Back in good order.",
    resolutions: row.items.map((item) => ({ item_id: item.id, returned: item.issued_quantity, damaged: 0, missing: 0 })),
  });
}

const RULES = { loan_renewal_mode: "auto", loan_max_renewals: 1, loan_renewal_days: 5, loan_max_active: 0, loan_max_items: 0 };

for (const [size, viewport] of [["phone", PHONE], ["desktop", DESK]] as const) {
  test(`renew once, wait in line, and be offered the item when it comes back (${size})`, async ({ browser, request }) => {
    test.setTimeout(300_000);
    const staff = await StaffApi.open(request);
    await staff.enableFeatures("loans.enabled", "loans.renewals", "loans.limits", "loans.waitlist");
    const item = await newProduct(staff, "Journey telescope", 1);
    const box = await newContainer(staff, "Telescope case");
    const holder = await newMember(staff, "Hanna");
    const holderApi = await makeReadyToBorrow(staff, holder);
    const first = await newMember(staff, "Fatima");
    const firstApi = await makeReadyToBorrow(staff, first);
    const second = await newMember(staff, "Sven");
    const secondApi = await makeReadyToBorrow(staff, second);
    const purpose = unique("Star party");
    await withLendingRules(staff, RULES, async () => {
      const loan = await issuedRequest(staff, holderApi, purpose, item.id, 1, box);
      const due = isoIn(24);
      await staff.post(`/admin/requests/${loan.id}/return-due`, { return_due_at: due });
      const pages: Page[] = [];
      const open = async (path: string, account: typeof holder.account) => {
        const page = await newPerson(browser, viewport);
        pages.push(page);
        await memberArea(page, path, account);
        return page;
      };
      try {
        // One renewal is allowed, and the page says when it is used up.
        const mine = await open("loans/history", holder.account);
        const row = mine.getByRole("article", { name: `Request #${loan.id}` });
        await expect(row.getByText("1 renewal left")).toBeVisible({ timeout: 15_000 });
        await row.getByRole("button", { name: "Renew loan" }).click();
        await expect(row.getByText("No renewals left")).toBeVisible({ timeout: 15_000 });
        await expect(row.getByRole("button", { name: "Renew loan" })).toHaveCount(0);
        await expectNoSideScroll(mine);
        const renewed = (await findRequest(staff, "active-loans", purpose))!;
        const days = (Date.parse(renewed.return_due_at!) - Date.parse(due)) / 86_400_000;
        expect(days, "five more days, give or take closing days").toBeGreaterThan(4);
        await expectAudit(staff, "request.renewed", loan.id, holder.userId);
        const again = await holderApi.call<{ code: string | string[] }>("POST", `/member/makerspaces/${staff.makerspaceId}/loans/${loan.id}/renew`, {}, false);
        expect(again.status).toBe(400);
        expect(String(again.body.code)).toBe("renewal_limit");

        // The first in line joins from the item page.
        const waiting = await open("", first.account);
        await openItem(waiting, item.id);
        await waiting.getByRole("button", { name: "Join the waitlist" }).click();
        await expect(ownText(waiting, `You're number 1 in line for ${item.name}.`)).toBeVisible({ timeout: 15_000 });
        await expectNoSideScroll(waiting);
        const twice = await firstApi.call("POST", `/member/makerspaces/${staff.makerspaceId}/waitlist`, { product_id: item.id, quantity: 1 }, false);
        expect(twice.status, "one place per person").toBe(400);
        const behind = await open("", second.account);
        await openItem(behind, item.id);
        await behind.getByRole("button", { name: "Join the waitlist" }).click();
        await expect(ownText(behind, `You're number 2 in line for ${item.name}.`)).toBeVisible({ timeout: 15_000 });

        // Even with renewals to spare, a loan somebody is waiting for goes back.
        await staff.patch(policyPath(staff), { loan_max_renewals: 5 });
        const blocked = await holderApi.call<{ code: string | string[] }>("POST", `/member/makerspaces/${staff.makerspaceId}/loans/${loan.id}/renew`, {}, false);
        expect(blocked.status).toBe(400);
        expect(String(blocked.body.code)).toBe("request_waiting");

        await giveBack(staff, loan.id, purpose, box.code);
        await expect.poll(async () => (await line(firstApi)).find((entry) => entry.product === item.id)?.status).toBe("offered");
        expect((await line(secondApi)).find((entry) => entry.product === item.id)?.status, "one offer at a time").toBe("waiting");
        const seen = await (await request.get(`${API_URL}/api/v1/public/${SEED.slug}/inventory/${item.id}/`)).json() as { availability: { label: string } };
        expect(seen.availability.label, "the held item is not on offer to everybody").toBe("Unavailable");

        await waiting.goto(space("member/loans/history"));
        const place = waiting.getByRole("region", { name: "Waitlist" });
        await expect(place.getByText("Ready for you")).toBeVisible({ timeout: 15_000 });
        await expect(place.getByText(/^Held for you until /)).toBeVisible();
        await place.getByRole("button", { name: "Leave", exact: true }).click();
        const sure = waiting.getByRole("alertdialog").or(waiting.getByRole("dialog")).filter({ hasText: "The items held for you go to the next person in line." });
        await sure.getByRole("button", { name: "Leave waitlist" }).click();
        await expect(place.getByText("Ready for you")).toHaveCount(0);

        await expect.poll(async () => (await line(secondApi)).find((entry) => entry.product === item.id)?.status).toBe("offered");
        await behind.goto(space("member/loans/history"));
        const next = behind.getByRole("region", { name: "Waitlist" });
        await next.getByRole("button", { name: "Request it" }).click();
        const claimed = unique("My turn");
        await next.getByLabel("What do you need it for?").fill(claimed);
        await next.getByRole("button", { name: "Send request" }).click();
        await expect.poll(async () => (await findRequest(staff, "pending-requests", claimed))?.status).toBe("pending_approval");
        await expectNoSideScroll(behind);
        await expectStock(staff, item.id, { issued_quantity: 0 });
      } finally { for (const page of pages) await page.context().close(); }
    });
  });
}

test("asking to hear when an item is back, and changing one's mind", async ({ browser, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled", "inventory.notify_when_back");
  const item = await newProduct(staff, "Journey projector", 1);
  const box = await newContainer(staff, "Projector case");
  const holderApi = await makeReadyToBorrow(staff, await newMember(staff, "Holder"));
  await issuedRequest(staff, holderApi, unique("Film night"), item.id, 1, box);
  const person = await newMember(staff, "Nora");
  const watcher = await makeReadyToBorrow(staff, person);
  const watching = async () => (await watcher.get<{ subscribed: boolean }>(`/public/${SEED.slug}/inventory/${item.id}/watch/`)).subscribed;
  const page = await newPerson(browser, PHONE);
  try {
    await memberArea(page, "", person.account);
    await openItem(page, item.id);
    await page.getByRole("button", { name: "Notify me when back" }).click();
    await expect(ownText(page, "We’ll notify your member account when stock rises.")).toBeVisible({ timeout: 15_000 });
    expect(await watching()).toBe(true);
    await page.getByRole("button", { name: "Cancel notification" }).click();
    await expect.poll(watching, { message: "the server forgets the request" }).toBe(false);
    await expect(page.getByRole("button", { name: "Notify me when back" })).toBeVisible({ timeout: 15_000 });
    await expect(alerts(page)).toHaveCount(0);
  } finally { await page.context().close(); }
});

test("a manager limits pickups and loan size, and both limits hold", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled", "loans.limits", "loans.reservations", "loans.pickup_windows");
  const item = await newProduct(staff, "Journey chairs", 6);
  const box = await newContainer(staff, "Chair trolley");
  const person = await newMember(staff, "Paul");
  const member = await makeReadyToBorrow(staff, person);
  await withLendingRules(staff, { ...RULES }, async () => {
    const desk = await newPerson(browser, DESK);
    const page = await newPerson(browser, PHONE);
    try {
      await staffConsole(desk, "inventory?settings=open");
      const settings = desk.getByRole("dialog", { name: "Inventory settings" });
      await settings.getByLabel("Maximum outstanding items (0 = unlimited)").fill("2");
      await settings.getByRole("button", { name: "Save changes" }).click();
      await expect(ownText(settings, "Loan policy saved.")).toBeVisible({ timeout: 15_000 });
      await settings.getByLabel("How far ahead members may book a collection (days)").fill("3");
      await settings.getByRole("button", { name: "Save changes" }).click();
      await expect(ownText(settings, "Pickup and waitlist timing saved.")).toBeVisible({ timeout: 15_000 });
      expect(await staff.get<Policy>(policyPath(staff))).toMatchObject({ loan_max_items: 2 });
      expect(await staff.get<Policy>(timingPath(staff))).toMatchObject({ reservation_max_days_ahead: 3 });

      await memberArea(page, "", person.account);
      await openItem(page, item.id);
      const purpose = unique("Too far ahead");
      await page.getByLabel("Request purpose").fill(purpose);
      await page.getByLabel("From", { exact: true }).fill(localInput(isoIn(24 * 10)));
      await page.getByLabel("Until", { exact: true }).fill(localInput(isoIn(24 * 10 + 2)));
      await page.getByRole("button", { name: "Submit request" }).click();
      await expect(ownText(page, "Pickups can be booked at most 3 days ahead.")).toBeVisible({ timeout: 15_000 });
      expect(await findRequest(staff, "pending-requests", purpose)).toBeUndefined();
      await page.getByLabel("From", { exact: true }).fill(localInput(isoIn(24)));
      await page.getByLabel("Until", { exact: true }).fill(localInput(isoIn(26)));
      await page.getByRole("button", { name: "Submit request" }).click();
      await expect(page.getByRole("heading", { name: "Request submitted" })).toBeVisible({ timeout: 15_000 });
      await expect.poll(async () => (await findRequest(staff, "pending-requests", purpose))?.status).toBe("pending_approval");

      // The loan limit is applied where things leave the building: at the handover.
      const three = await acceptedRequest(staff, member, unique("Three chairs"), item.id, 3);
      await staff.post(`/admin/requests/${three.id}/assign-box`, { box_code: box.code });
      const refused = await staff.call<{ code: string | string[] }>("POST", `/admin/requests/${three.id}/issue`, { evidence_id: await evidence(staff, "issue") }, false);
      expect(refused.status).toBe(400);
      expect(String(refused.body.code)).toBe("item_limit");
      await expectStock(staff, item.id, { issued_quantity: 0 });
    } finally {
      await desk.context().close();
      await page.context().close();
    }
  });
});

test("staff waive the late fee of a loan and take the waiver back", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled", "charges.enabled", "charges.loans", "loans.fee_waivers");
  const item = await newProduct(staff, "Journey generator", 1);
  const box = await newContainer(staff, "Generator crate");
  const member = await makeReadyToBorrow(staff, await newMember(staff, "Lara"));
  const purpose = unique("Late by a week");
  const loan = await issuedRequest(staff, member, purpose, item.id, 1, box);
  type Charges = { waivers: { id: number; revoked: boolean; revokes: number | null; covered: string[] }[] };
  const charges = () => staff.get<Charges>(`/admin/makerspace/${staff.makerspaceId}/requests/${loan.id}/charges`);
  const page = await newPerson(browser, DESK);
  try {
    await staffConsole(page, `requests?queue=active&request=${loan.id}`);
    const panel = page.getByRole("region", { name: "Charges", exact: true });
    await panel.getByRole("button", { name: "Waive fees" }).click();
    const waive = page.getByRole("dialog", { name: "Waive loan fees" });
    for (const other of ["Rental", "Damage", "Lost item"]) await waive.getByLabel(other, { exact: true }).uncheck();
    await waive.getByLabel("Late fee", { exact: true }).check();
    await waive.getByRole("button", { name: "Waive fees" }).click();
    await expect(ownText(waive, "Give a reason. It is kept with the waiver for the audit trail.")).toBeVisible();
    await waive.getByLabel("Reason (required)").fill("The space was closed on the return day.");
    await waive.getByRole("button", { name: "Waive fees" }).click();
    await page.getByRole("dialog", { name: "Fees waived" }).getByRole("button", { name: "Done" }).click();
    const [waiver] = (await charges()).waivers;
    expect(waiver).toMatchObject({ covered: ["late"], revoked: false });
    await expectAudit(staff, "loan.fee_waived", loan.id);

    await panel.getByRole("button", { name: `Revoke waiver #${waiver.id}` }).click();
    const revoke = page.getByRole("dialog", { name: "Revoke fee waiver" });
    await revoke.getByLabel("Reason (required)").fill("Entered on the wrong loan.");
    await revoke.getByRole("button", { name: "Revoke waiver" }).click();
    await expect(revoke).toBeHidden({ timeout: 15_000 });
    await expect(panel.getByText(`Revoked waiver #${waiver.id}`)).toBeVisible();
    const after = (await charges()).waivers;
    expect(after.find((row) => row.id === waiver.id)?.revoked).toBe(true);
    expect(after, "the revocation is a row of its own").toHaveLength(2);
    await expectAudit(staff, "loan.fee_waiver_revoked", loan.id);
  } finally { await page.context().close(); }
});

test("each lending switch takes its own control away", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  const keys = ["loans.renewals", "loans.waitlist", "loans.reservations", "inventory.notify_when_back"];
  await staff.enableFeatures("loans.enabled", ...keys);
  const item = await newProduct(staff, "Journey kiln", 1);
  const box = await newContainer(staff, "Kiln crate");
  const holder = await newMember(staff, "Hugo");
  const holderApi = await makeReadyToBorrow(staff, holder);
  const spare = await newProduct(staff, "Journey spare kiln", 1);
  const page = await newPerson(browser, PHONE);
  try {
    await withLendingRules(staff, RULES, async () => {
      const loan = await issuedRequest(staff, holderApi, unique("Firing"), item.id, 1, box);
      await staff.post(`/admin/requests/${loan.id}/return-due`, { return_due_at: isoIn(24) });
      await memberArea(page, "loans/history", holder.account);
      const renew = page.getByRole("article", { name: `Request #${loan.id}` }).getByRole("button", { name: "Renew loan" });
      const join = page.getByRole("button", { name: "Join the waitlist" });
      const notify = page.getByRole("button", { name: "Notify me when back" });
      const from = page.getByLabel("From", { exact: true });
      const openForm = async () => {
        await openItem(page, spare.id);
        await expect(page.getByLabel("Request purpose")).toBeVisible({ timeout: 15_000 });
      };
      await expect(renew).toBeVisible({ timeout: 15_000 });
      await openItem(page, item.id);
      await expect(join).toBeVisible({ timeout: 15_000 });
      await expect(notify).toBeVisible();
      await openForm();
      await expect(from).toBeVisible();
      await withFeaturesOff(staff, keys, async () => {
        await page.goto(space("member/loans/history"));
        await expect(page.getByRole("article", { name: `Request #${loan.id}` })).toBeVisible({ timeout: 15_000 });
        await expect(renew).toHaveCount(0);
        await expect(page.getByRole("region", { name: "Waitlist" })).toHaveCount(0);
        await openItem(page, item.id);
        await expect(ownText(page, "Not available to borrow right now")).toBeVisible({ timeout: 15_000 });
        await expect(join).toHaveCount(0);
        await expect(notify).toHaveCount(0);
        await openForm();
        await expect(from).toHaveCount(0);
        const joining = await holderApi.call("POST", `/member/makerspaces/${staff.makerspaceId}/waitlist`, { product_id: item.id, quantity: 1 }, false);
        expect(joining.status, "the server refuses what the page no longer offers").toBeGreaterThanOrEqual(400);
      });
    });
  } finally { await page.context().close(); }
});

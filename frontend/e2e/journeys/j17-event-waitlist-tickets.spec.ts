import { expect, test, type Locator, type Page } from "@playwright/test";

import { SEED, ownText } from "../helpers";
import {
  E2E_PHONE, StaffApi, blockThirdParty, isoIn, localInput, memberApi, publishedEvent, registerByApi, rowsOf, staffConsole, unique,
  type EventRow, type MemberPayment,
} from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, expectStaffPageGone, newMember, newPerson, space,
  openActionCard, withFeaturesOff, withModuleOff, type Person,
} from "./support-a";
import { mailCount, mailTexts, memberPage, verifiedMember } from "./support-b";

// J17: an event more people want than fit: made and published on the screen, approval, waitlist, a place that frees up,
// two people pressing for the last place at once, a priced order with an add-on and a promo code, and a ticket passed on.
// Not repeated: a closed registration (r3-ux-a-events), an expired hold and free orders (r2-event-registration).

type Registration = { id: number; status: string };
type Order = { id: number; status: string; total: string; event: number };

const eventPath = (event: EventRow) => space(`events/${event.public_token}`);

const registrations = async (staff: StaffApi, event: EventRow) =>
  rowsOf(await staff.get<Registration[] | { results: Registration[] }>(`/admin/events/${event.id}/registrations/`));

const statusOf = async (staff: StaffApi, event: EventRow, id: number) => (await registrations(staff, event)).find((row) => row.id === id)?.status;

/** However the queue is worked, the event never holds more confirmed people than places. */
async function expectConfirmed(staff: StaffApi, event: EventRow, count: number) {
  await expect.poll(async () => (await registrations(staff, event)).filter((row) => row.status === "registered").length,
    { message: `confirmed places of "${event.title}"` }).toBe(count);
}

/** Opens the event's page and its registration card, which on a phone waits behind the button of the bottom bar. */
async function openEntry(page: Page, event: EventRow, button: "Apply" | "Register") {
  await page.goto(eventPath(event));
  return openActionCard(page, button === "Apply" ? "Apply to join" : "Join this event", button);
}

type Mine = { registration_id: number; checkin_token: string | null; event_title: string };
async function mine(member: StaffApi, event: EventRow): Promise<Mine> {
  const { event_registrations } = await member.get<{ event_registrations: Mine[] }>(`/member/makerspaces/${SEED.makerspaceId}/activity`);
  const row = event_registrations.find((item) => item.event_title === event.title);
  expect(row, `the member has a registration for ${event.title}`).toBeTruthy();
  return row!;
}

/** Fills and sends the registration form on the event page; a new account is asked for a phone number once. */
async function signUp(page: Page, event: EventRow, button: "Apply" | "Register", result: RegExp) {
  const press = (await openEntry(page, event, button)).getByRole("button", { name: button, exact: true });
  await press.click();
  const done = page.getByRole("heading", { name: result }).first();
  const phone = page.getByLabel("Contact phone");
  await expect(phone.or(done).first()).toBeVisible({ timeout: 15_000 });
  if (await phone.isVisible()) {
    await phone.fill(E2E_PHONE);
    await press.click();
  }
  await expect(done).toBeVisible({ timeout: 15_000 });
}

/** Saves a phone number on the account, as the person's own account page does. */
const givePhone = (member: StaffApi) => member.patch(`/member/makerspaces/${SEED.makerspaceId}/account/profile`, { phone: E2E_PHONE });

/** Staff record that an order was paid in cash (paying in the browser: r2-payment). */
async function paidAtDesk(staff: StaffApi, member: StaffApi, event: EventRow) {
  const charges = rowsOf(await member.get<{ results: MemberPayment[] }>(`/member/makerspaces/${SEED.makerspaceId}/payments`))
    .filter((row) => row.subject_label.includes(event.title));
  expect(charges, "one charge for the order").toHaveLength(1);
  await staff.post(`/admin/makerspace/${staff.makerspaceId}/payments/${charges[0].id}/mark-offline`, {
    settlement: { method: "cash", reference: unique("J17-PAID").replace(/\s+/g, "-"), received_at: new Date(Date.now() - 60_000).toISOString() },
  });
}

const ordersOf = async (member: StaffApi, event: EventRow) =>
  rowsOf(await member.get<{ results: Order[] }>(`/member/makerspaces/${SEED.makerspaceId}/orders/`)).filter((row) => row.event === event.id);

/** Staff look a code up at the desk. */
async function findAtDesk(page: Page, event: EventRow, code: string) {
  await page.goto(space(`admin/events?event=${event.id}&eventTab=checkin`));
  await page.getByRole("button", { name: "Scan online" }).click();
  await page.getByLabel("Find a guest by check-in code").fill(code);
  await page.getByRole("button", { name: "Find", exact: true }).click();
}

test("one place, three applicants: approve, waitlist, turn down, and a freed place goes to the next in line", async ({ page, browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await blockThirdParty(page);
  await page.setViewportSize(DESK);
  const title = unique("J17 Loom");
  const [ada, ben, cleo] = [
    await newMember(staff, unique("Ada")), await newMember(staff, unique("Ben")), await newMember(staff, unique("Cleo")),
  ];
  let event!: EventRow;

  await test.step("staff make and publish the event on the screen", async () => {
    await staffConsole(page, "events");
    await page.getByRole("button", { name: "New event", exact: true }).first().click();
    await page.getByLabel("Title", { exact: true }).fill(title);
    await page.getByLabel("Starts", { exact: true }).fill(localInput(isoIn(5 * 24)));
    await page.getByLabel("Ends", { exact: true }).fill(localInput(isoIn(5 * 24 + 2)));
    await page.getByLabel("Location", { exact: true }).fill("E2E floor");
    await page.getByLabel("Capacity", { exact: true }).fill("1");
    await page.getByLabel("Registration audience").selectOption("members");
    await page.getByRole("checkbox", { name: "Anyone with the link can open this event" }).check();
    await ownText(page, "More options", { exact: true }).click();
    await page.getByRole("checkbox", { name: "Organizer approves each registration" }).check();
    await page.getByRole("button", { name: "Create event", exact: true }).click();
    // The preview beside the form shows the title already, so only the new event's own address says that it was made.
    await expect(page).toHaveURL(/[?&]event=\d+/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: title }).first()).toBeVisible({ timeout: 15_000 });

    const made = rowsOf(await staff.get<{ results: EventRow[] }>(`/admin/makerspaces/${staff.makerspaceId}/events/?q=${encodeURIComponent(title)}`));
    expect(made.map((row) => row.status), "created once, as a draft").toEqual(["draft"]);
    await page.goto(space(`admin/events?event=${made[0].id}`));
    await page.getByRole("button", { name: "Publish…", exact: true }).click();
    const confirm = page.getByRole("dialog", { name: "Publish event" });
    await confirm.getByRole("button", { name: "Publish", exact: true }).click();
    await expect(confirm).toBeHidden();
    await expect.poll(async () => (await staff.get<EventRow>(`/admin/events/${made[0].id}/`)).status).toBe("published");
    const listed = rowsOf(await staff.get<{ results: EventRow[] }>(`/public/${SEED.slug}/events/`)).find((row) => row.title === title);
    expect(listed, "the published event is on the public list").toBeTruthy();
    event = { ...made[0], public_token: listed!.public_token, status: "published" };
  });

  const pages = new Map<Person, Page>();
  const ids = new Map<Person, number>();
  await test.step("three members apply, on a phone", async () => {
    for (const person of [ada, ben, cleo]) {
      const own = await memberPage(browser, person, "", PHONE);
      pages.set(person, own);
      await signUp(own, event, "Apply", /^Application awaiting approval$/);
      await expectNoSideScroll(own);
      ids.set(person, (await mine(await memberApi(request, person.account), event)).registration_id);
    }
    await expectConfirmed(staff, event, 0);
  });

  const queue = async () => {
    await page.goto(space("admin/events?eventsView=queue"));
    await expect(page.getByRole("heading", { name: /^Waiting on you/ })).toBeVisible({ timeout: 15_000 });
  };
  await test.step("the first is approved, the second waits, the third is turned down", async () => {
    await queue();
    await page.getByRole("button", { name: `Approve ${ada.name}`, exact: true }).click();
    await expect.poll(() => statusOf(staff, event, ids.get(ada)!)).toBe("registered");
    // The event is now full, so approving the next person gives them a place in line, not a place.
    await page.getByRole("button", { name: `Approve ${ben.name}`, exact: true }).click();
    await expect.poll(() => statusOf(staff, event, ids.get(ben)!)).toBe("waitlisted");
    await page.getByRole("button", { name: `Turn down ${cleo.name}`, exact: true }).click();
    const confirm = page.getByRole("dialog", { name: "Turn down registration" });
    await expect(confirm).toContainText(cleo.name);
    await confirm.getByRole("button", { name: "Turn down", exact: true }).click();
    await expect.poll(() => statusOf(staff, event, ids.get(cleo)!)).toBe("rejected");
    await expectConfirmed(staff, event, 1);
    await expectAudit(staff, "event.registration_approved", ids.get(ada)!);
    await expectAudit(staff, "event.registration_rejected", ids.get(cleo)!);
  });

  await test.step("a full event has no place to give", async () => {
    await queue();
    await page.getByRole("button", { name: `Give a place to ${ben.name}`, exact: true }).click();
    const refusal = page.getByRole("alert").filter({ hasText: /./ }).first();
    await expect(refusal).toBeVisible();
    await expectPlainWords(refusal);
    expect(await statusOf(staff, event, ids.get(ben)!)).toBe("waitlisted");
    await expectConfirmed(staff, event, 1);
  });

  await test.step("each person reads their own answer", async () => {
    for (const [person, words] of [[ben, "Waitlisted"], [cleo, "Not approved"]] as const) {
      const own = pages.get(person)!;
      await own.goto(space(`member/events/${ids.get(person)}/ticket`));
      await expect(own.getByRole("main").getByText(words, { exact: true }).first()).toBeVisible({ timeout: 15_000 });
      await expect(own.getByRole("button", { name: "Download ticket PNG" })).toHaveCount(0);
    }
  });

  const since = new Date(Date.now() - 60_000);
  await test.step("the first person cancels, and the freed place is given to the one waiting", async () => {
    const own = pages.get(ada)!;
    await own.goto(space(`member/events/${ids.get(ada)}/ticket`));
    await own.getByRole("button", { name: "Cancel registration", exact: true }).click();
    const confirm = own.getByRole("dialog", { name: "Cancel this registration?" });
    await expect(confirm).toContainText("Your place is released for someone else.");
    await confirm.getByRole("button", { name: "Yes, cancel it" }).click();
    await expect.poll(() => statusOf(staff, event, ids.get(ada)!)).toBe("cancelled");
    await expectConfirmed(staff, event, 0);

    await queue();
    await page.getByRole("button", { name: `Give a place to ${ben.name}`, exact: true }).click();
    await expect.poll(() => statusOf(staff, event, ids.get(ben)!)).toBe("registered");
    await expectConfirmed(staff, event, 1);
    await expectAudit(staff, "event.registration_promoted", ids.get(ben)!);
  });

  await test.step("they are told, and have a ticket", async () => {
    await expect.poll(() => mailCount(ben.account.email!, `A place has opened up for ${title}`, since),
      { message: "one email about the freed place", timeout: 30_000 }).toBe(1);
    const own = pages.get(ben)!;
    await own.reload();
    await expect(own.getByRole("heading", { name: "Your event ticket" })).toBeVisible({ timeout: 15_000 });
    await expect(own.getByRole("main").getByText("Confirmed", { exact: true }).first()).toBeVisible();
    await expect(own.getByRole("button", { name: "Download ticket PNG" })).toBeVisible();
    await expectNoSideScroll(own);
  });
});

test("two people press for the last place at the same moment and only one gets it", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  // With ticket orders on, an event without approval shows the shop instead of the registration form.
  await withFeaturesOff(staff, ["events.orders"], async () => {
    const event = await publishedEvent(staff, unique("J17 Last place"), { capacity: 1 });
    const people = [await newMember(staff, unique("Dina")), await newMember(staff, unique("Eli"))];
    const pages: Page[] = [];
    const buttons: Locator[] = [];
    for (const person of people) {
      // The form asks for a phone number the account lacks; saving it first lets both press once, together.
      await givePhone(await memberApi(request, person.account));
      const own = await memberPage(browser, person, "", PHONE);
      const button = (await openEntry(own, event, "Register")).getByRole("button", { name: "Register", exact: true });
      await expect(button).toBeEnabled({ timeout: 15_000 });
      pages.push(own);
      buttons.push(button);
    }
    await Promise.all(buttons.map((button) => button.click()));
    const placed = pages.map((own) => own.getByRole("heading", { name: "Registration received" }));
    const waiting = pages.map((own) => own.getByRole("heading", { name: "You’re on the waitlist" }));
    for (const index of [0, 1]) await expect(placed[index].or(waiting[index]).first()).toBeVisible({ timeout: 15_000 });
    const winners = await Promise.all(placed.map((heading) => heading.isVisible()));
    expect(winners.filter(Boolean), "one confirmation on the two screens").toHaveLength(1);
    expect((await registrations(staff, event)).map((row) => row.status).sort()).toEqual(["registered", "waitlisted"]);
  });
});

test("a ticket with an add-on and a promo code adds up, the code counts once, and cancelling frees the place", async ({ page, browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  // Member discounts and price lists of other journeys must not change this total.
  await staff.setFeatures(
    ["events.ticket_types", "events.orders", "events.seat_holds", "events.addons", "events.promo_codes", "charges.enabled", "charges.events"],
    ["payments.events", "billing.maker_checker", "charges.discounts", "charges.pricing"],
  );
  const event = await publishedEvent(staff, unique("J17 Forge"), { capacity: 3 });
  const [fay, gus] = [await newMember(staff, unique("Fay")), await newMember(staff, unique("Gus"))];
  const code = unique("FORGE").toUpperCase().replace(/[^A-Z0-9]/g, "");
  await blockThirdParty(page);
  await page.setViewportSize(DESK);
  const tickets = page.getByRole("region", { name: "Event ticket types" });
  const promos = page.getByRole("region", { name: "Event promo codes" });

  await test.step("staff add the ticket, the add-on and the code", async () => {
    await staffConsole(page, `events?event=${event.id}&eventTab=tickets`);
    await tickets.getByLabel("Ticket name").fill("Bench");
    await tickets.getByLabel("Price").fill("20");
    await tickets.getByLabel("Ticket capacity (0 = unlimited)").fill("2");
    await tickets.getByRole("button", { name: "Add ticket type" }).click();
    await expect(tickets.getByRole("listitem").filter({ hasText: "Bench" })).toContainText("0 of 2 taken");

    await page.locator("summary").filter({ hasText: /^Add-ons$/ }).click();
    const addons = page.getByRole("region", { name: "Ticket add-ons" });
    await addons.getByLabel("Name", { exact: true }).fill("Apron");
    await addons.getByLabel("Price").fill("5");
    await addons.getByLabel("Stock (0 = unlimited)").fill("4");
    await addons.getByRole("button", { name: "Add add-on" }).click();
    await expect(addons.getByRole("listitem").filter({ hasText: "Apron" })).toContainText("4 left");

    await promos.getByLabel("Discount type").selectOption("percent");
    await promos.getByLabel("Percent discount").fill("50");
    await promos.getByLabel("Code (optional)").fill(code);
    await promos.getByLabel("Maximum redemptions").fill("1");
    await promos.getByRole("button", { name: "Create promo code" }).click();
    await expect(promos.getByText("Copy this code now. It is shown once.")).toBeVisible();
    await expect(promos.getByText("50% discount · 0/1 uses")).toBeVisible();
  });

  /** Fills the basket and asks for the price. */
  const review = async (own: Page) => {
    await openEntry(own, event, "Register");
    await own.getByRole("list", { name: "Tickets" }).getByRole("button", { name: "More Bench" }).click();
    await own.getByRole("button", { name: "More Apron" }).click();
    await ownText(own, "Have a code?", { exact: true }).click();
    await own.getByLabel("Promo code").fill(code);
    await own.getByRole("button", { name: "Review order" }).click();
  };
  const buyer = await memberPage(browser, fay, "", PHONE);
  const member = await memberApi(request, fay.account);
  await givePhone(member);

  await test.step("the member sees and orders the right total", async () => {
    await review(buyer);
    const summary = buyer.getByRole("region", { name: "Order summary" });
    // Half off the 20.00 ticket; the 5.00 apron keeps its price.
    await expect(summary).toContainText(/10\.00/);
    await expect(summary).toContainText(/5\.00/);
    await expect(summary).toContainText(/Total\D*15\.00/);
    await expectNoSideScroll(buyer);
    await buyer.getByRole("button", { name: "Continue to payment" }).click();
    await expect(buyer).toHaveURL(/\/member\/orders\/\d+$/, { timeout: 15_000 });
    await expect(buyer.getByRole("main").getByText(/15\.00/).first()).toBeVisible({ timeout: 15_000 });
    expect((await ordersOf(member, event)).map((row) => [row.status, Number(row.total)]), "one order, waiting for its money").toEqual([["pending", 15]]);
  });

  await test.step("the code counted once and is now used up", async () => {
    await page.reload();
    await expect(promos.getByText("50% discount · 1/1 uses")).toBeVisible({ timeout: 15_000 });
    const late = await memberPage(browser, gus, "", PHONE);
    await review(late);
    await expect(late.getByRole("alert").filter({ hasText: "Promo code not found." })).toBeVisible({ timeout: 15_000 });
    await expect(late.getByRole("button", { name: "Continue to payment" })).toHaveCount(0);
    await expect(late.getByLabel("Promo code"), "what they typed is still there").toHaveValue(code);
  });

  await test.step("once paid the buyer has the place, and cancelling gives it back", async () => {
    await paidAtDesk(staff, member, event);
    await expect.poll(async () => (await ordersOf(member, event))[0].status).toBe("paid");
    const seat = await mine(member, event);
    await page.reload();
    await expect(tickets.getByRole("listitem").filter({ hasText: "Bench" })).toContainText("1 of 2 taken", { timeout: 15_000 });
    await expect(promos.getByText("50% discount · 1/1 uses"), "paying does not count the code again").toBeVisible();

    await buyer.goto(space(`member/events/${seat.registration_id}/ticket`));
    await buyer.getByRole("button", { name: "Cancel registration", exact: true }).click();
    await buyer.getByRole("dialog", { name: "Cancel this registration?" }).getByRole("button", { name: "Yes, cancel it" }).click();
    await expect.poll(() => statusOf(staff, event, seat.registration_id)).toBe("cancelled");
    await page.reload();
    await expect(tickets.getByRole("listitem").filter({ hasText: "Bench" })).toContainText("0 of 2 taken", { timeout: 15_000 });
  });

  await test.step("OFF: events.promo_codes takes the code away from staff and buyers", async () => {
    await withFeaturesOff(staff, ["events.promo_codes"], async () => {
      await page.reload();
      await expect(tickets).toBeVisible({ timeout: 15_000 });
      await expect(promos).toHaveCount(0);
      await openEntry(buyer, event, "Register");
      await ownText(buyer, "Have a code?", { exact: true }).click();
      await expect(buyer.getByLabel("Access code")).toBeVisible();
      await expect(buyer.getByLabel("Promo code")).toHaveCount(0);
    });
  });
});

test("a buyer whose account has no phone number gets the place they paid for", async ({ browser, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.ticket_types", "events.orders", "events.seat_holds", "charges.enabled", "charges.events"],
    ["payments.events", "billing.maker_checker"]);
  const event = await publishedEvent(staff, unique("J17 No phone"), { capacity: 3 });
  await staff.post(`/admin/events/${event.id}/ticket-types/`, { name: "Stool", amount: "8.00", capacity: 2 });
  const person = await newMember(staff, unique("Kai"));
  const member = await memberApi(request, person.account);
  const own = await memberPage(browser, person, "", PHONE);
  await openEntry(own, event, "Register");
  await own.getByRole("list", { name: "Tickets" }).getByRole("button", { name: "More Stool" }).click();
  await own.getByRole("button", { name: "Review order" }).click();
  // The space may need a number for a registration: then the shop has to ask here, as the registration form does.
  const phone = own.getByLabel("Contact phone");
  const pay = own.getByRole("button", { name: "Continue to payment" });
  await expect(phone.or(pay).first()).toBeVisible({ timeout: 15_000 });
  if (await phone.isVisible()) {
    await phone.fill(E2E_PHONE);
    if (!await pay.isVisible()) await own.getByRole("button", { name: "Review order" }).click();
  }
  await pay.click();
  await expect(own).toHaveURL(/\/member\/orders\/\d+$/, { timeout: 15_000 });
  await paidAtDesk(staff, member, event);
  await expect.poll(async () => (await ordersOf(member, event))[0].status).toBe("paid");
  await expectConfirmed(staff, event, 1);
  await own.reload();
  await expect(ownText(own, "Claimed", { exact: true })).toBeVisible({ timeout: 15_000 });
});

test("a ticket is passed on by link: the old code stops, the new one opens the door, and the link works once", async ({ page, browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.ticket_types", "events.orders", "events.seat_holds", "events.transfers"], ["payments.events"]);
  const event = await publishedEvent(staff, unique("J17 Handover"), { capacity: 2 });
  const giver = await newMember(staff, unique("Hana"));
  const taker = await verifiedMember(request, staff, unique("Ivo"));
  const giverApi = await memberApi(request, giver.account);
  await registerByApi(giverApi, event);
  const before = await mine(giverApi, event);
  expect(before.checkin_token, "the confirmed ticket has a code").toBeTruthy();
  const holder = await memberPage(browser, giver, "", PHONE);
  const ticket = space(`member/events/${before.registration_id}/ticket`);
  const offer = async () => {
    await holder.goto(ticket);
    await holder.getByLabel("Their email address").fill(taker.account.email!);
    await holder.getByRole("button", { name: "Send the transfer offer" }).click();
  };

  await test.step("until staff allow it, the ticket stays with its owner", async () => {
    // The ticket does not offer what would be refused, and the server refuses it all the same.
    await holder.goto(ticket);
    await expect(holder.getByRole("button", { name: "Cancel registration", exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(holder.getByRole("heading", { name: "Transfer this ticket" })).toHaveCount(0);
    const refused = await giverApi.call<{ code?: string; detail?: string }>("POST",
      `/member/makerspaces/${SEED.makerspaceId}/event-registrations/${before.registration_id}/transfer/`, { email: taker.account.email }, false);
    expect(refused.status).toBe(409);
    expect(refused.body.code).toBe("transfer_not_allowed");
    expect(refused.body.detail).toBe("This ticket cannot be transferred or changed now.");
  });

  await test.step("staff allow passing tickets on", async () => {
    await blockThirdParty(page);
    await page.setViewportSize(DESK);
    await staffConsole(page, `events?event=${event.id}&eventTab=tickets`);
    await page.locator("summary").filter({ hasText: /^Sales rules$/ }).click();
    await page.getByRole("checkbox", { name: "Attendees may pass their ticket to someone else" }).check();
    await page.getByRole("button", { name: "Save sales rules" }).click();
    await expect.poll(async () => (await staff.get<{ transfers_allowed: boolean }>(`/admin/events/${event.id}/sales-settings/`)).transfers_allowed).toBe(true);
  });

  let link = "";
  await test.step("the owner offers it, and still holds it until it is accepted", async () => {
    const subject = `A ticket to ${event.title} for you`;
    const since = new Date(Date.now() - 60_000);
    await offer();
    await expect(ownText(holder, /^Offer sent\. It expires /)).toBeVisible({ timeout: 15_000 });
    await expect.poll(() => {
      link = mailTexts(taker.account.email!, subject, since).at(-1)?.match(/https?:\/\/[^\s/]+(\/\S*member\/ticket-transfers\/\S+)/)?.[1] ?? "";
      return link;
    }, { message: "the mailed transfer link", timeout: 30_000 }).not.toBe("");
    expect((await mine(giverApi, event)).checkin_token).toBe(before.checkin_token);
    await expectAudit(staff, "event.ticket_transfer_offered", before.registration_id, giver.userId);
  });

  const own = await memberPage(browser, taker, "", PHONE);
  await test.step("the owner cannot accept it for them", async () => {
    await holder.goto(link);
    await expect(ownText(holder, "You are signed in with a different email address than the one this ticket was sent to.")).toBeVisible({ timeout: 15_000 });
    await expect(holder.getByRole("button", { name: "Accept the ticket" })).toBeDisabled();
  });
  await test.step("the other person accepts it once", async () => {
    await own.goto(link);
    await expect(own.getByRole("main")).toContainText(event.title, { timeout: 15_000 });
    await own.getByRole("button", { name: "Accept the ticket" }).click();
    await expect(ownText(own, "The ticket is now yours.")).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(own);
    await own.getByRole("link", { name: "View my ticket" }).click();
    // Soft: a dead link here must not hide whether the ticket itself moved.
    await expect.soft(own.getByRole("heading", { name: "Your event ticket" }), "the link after accepting opens the ticket").toBeVisible({ timeout: 15_000 });
    // Opened again, the link shows its taker the ticket they have and gives nothing twice; for anybody else it is dead.
    await own.goto(link);
    await expect(ownText(own, "The ticket is now yours.")).toBeVisible({ timeout: 15_000 });
    await expect(own.getByRole("button", { name: "Accept the ticket" })).toHaveCount(0);
    await holder.goto(link);
    await expect(ownText(holder, "This link is not valid any more. Ask the sender for a new one.")).toBeVisible({ timeout: 15_000 });
    await expectConfirmed(staff, event, 1);
    await expectAudit(staff, "event.ticket_transferred", before.registration_id, taker.userId);
  });

  await test.step("at the door only the new code works", async () => {
    const after = await mine(taker.api, event);
    expect(after.checkin_token, "the new owner has a code of their own").toBeTruthy();
    expect(after.checkin_token).not.toBe(before.checkin_token);
    await findAtDesk(page, event, before.checkin_token!);
    await expect(page.getByText("That is not a check-in code or a card for this event.").first()).toBeVisible({ timeout: 15_000 });
    await findAtDesk(page, event, after.checkin_token!);
    await expect(page.getByText(taker.name).first()).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "Confirm attendance" }).click();
    await expect(page.getByText(`${taker.name} checked in.`).first()).toBeVisible({ timeout: 15_000 });
    expect((await registrations(staff, event)).map((row) => row.status)).toEqual(["attended"]);
  });
});

test("ticket passing and events each switch off", async ({ page, browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.ticket_types", "events.orders", "events.seat_holds", "events.transfers"], ["payments.events"]);
  const event = await publishedEvent(staff, unique("J17 Off"), { capacity: 5 });
  const person = await newMember(staff, unique("Juno"));
  const member = await memberApi(request, person.account);
  await registerByApi(member, event);
  const { registration_id } = await mine(member, event);
  const own = await memberPage(browser, person, "", PHONE);
  const rules = `/admin/events/${event.id}/sales-settings/`;
  await staff.put(rules, { ...await staff.get<Record<string, unknown>>(rules), transfers_allowed: true });
  await own.goto(space(`member/events/${registration_id}/ticket`));
  await expect(own.getByRole("heading", { name: "Transfer this ticket" }), "offered while the switch is on").toBeVisible({ timeout: 15_000 });

  await withFeaturesOff(staff, ["events.transfers"], async () => {
    const refused = await member.call<{ code?: string }>("POST",
      `/member/makerspaces/${SEED.makerspaceId}/event-registrations/${registration_id}/transfer/`, { email: "somebody@e2e.local" }, false);
    expect(refused.status).toBe(404);
    expect(refused.body.code).toBe("feature_disabled");
    await own.goto(space(`member/events/${registration_id}/ticket`));
    await expect(own.getByRole("button", { name: "Cancel registration", exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(own.getByRole("heading", { name: "Transfer this ticket" }), "nothing is offered that the server refuses").toHaveCount(0);
  });

  await blockThirdParty(page);
  await page.setViewportSize(DESK);
  await staffConsole(page, "events");
  await withModuleOff(staff, "events", async () => {
    await expectOff(staff, `/public/${SEED.slug}/events/`);
    await expectStaffPageGone(page, "events");
    const visitor = await newPerson(browser, PHONE);
    await visitor.goto(eventPath(event));
    await expect(visitor.getByRole("heading", { name: "Event not found" })).toBeVisible({ timeout: 15_000 });
    await expect(visitor.getByRole("heading", { name: event.title })).toHaveCount(0);
    await expect(visitor.getByRole("button", { name: "Register", exact: true })).toHaveCount(0);
  });
  expect(await statusOf(staff, event, registration_id), "switched back on, the registration is still there").toBe("registered");
});

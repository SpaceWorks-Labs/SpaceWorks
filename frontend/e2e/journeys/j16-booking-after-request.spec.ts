import { expect, test, type Page } from "@playwright/test";

import { alerts, ownText, SEED } from "../helpers";
import { StaffApi, blockThirdParty, isoIn, memberApi, memberArea, rowsOf, spaceClock, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, expectStaffPageGone, fromMenu, makeReadyToBorrow, newMember,
  newPerson, space, withFeaturesOff, withModuleOff, type Person,
} from "./support-a";
import { verifiedMember, waitUntilOver } from "./support-b";

// J16: what happens to a booking after it was made: moved, cancelled, arrived, reversed, checked out with a problem,
// marked no-show, repeated weekly, shown on its own page, and run by somebody with rights on one room only.
// r2-booking.spec covers the request, the approval and a room out of service; they are not repeated.

type Room = { id: number; name: string; public_token: string };
type Booking = { id: number; status: string; starts_at: string; ends_at: string; arrived_at?: string | null; open_issue_id?: number | null };
type OwnBooking = { public_token: string; space_name: string; status: string; starts_at: string; ends_at: string };

/** Rooms of this journey confirm at once and take short bookings that start in a moment, so an arrival is possible now. */
async function newRoom(staff: StaffApi, label: string): Promise<Room> {
  await staff.installModules("bookings", "membership");
  const room = await staff.post<Room>(`/admin/makerspaces/${staff.makerspaceId}/spaces/`, {
    name: unique(label), kind: "meeting", is_public: true, capacity: 6, location: "E2E floor",
  });
  await staff.patch(`/admin/spaces/${room.id}/booking-rules/`, {
    approval_mode: "instant", booking_lead_time_minutes: 0, min_booking_duration_minutes: 1, cancellation_cutoff_hours: 0,
  });
  return room;
}

const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

const book = (member: StaffApi, room: Room, starts_at: string, ends_at: string, ok = true) =>
  member.call<OwnBooking & { code?: string }>("POST", `/public/${SEED.slug}/spaces/${room.public_token}/book/`, { starts_at, ends_at, website: "" }, ok);

const bookingsOf = async (staff: StaffApi, room: Room) =>
  rowsOf(await staff.get<{ results: Booking[] }>(`/admin/spaces/${room.id}/bookings/`));

const ownBooking = async (member: StaffApi, room: Room) => {
  const row = rowsOf(await member.get<{ results: OwnBooking[] }>(`/public/${SEED.slug}/my-bookings/?period=upcoming&page=1`))
    .find((item) => item.space_name === room.name);
  expect(row, `the member has a booking of ${room.name}`).toBeTruthy();
  return row!;
};

const qrOf = async (member: StaffApi, room: Room) =>
  (await member.get<{ qr_value: string }>(`/public/${SEED.slug}/my-bookings/${(await ownBooking(member, room)).public_token}/confirmation/`)).qr_value;

const rowOf = (page: Page, room: Room) => page.getByRole("main").getByRole("listitem").filter({ hasText: room.name });

/** Rooms, members and a member page, signed in on "My bookings". */
async function myBookings(page: Page, person: Person) {
  await memberArea(page, "bookings", person.account);
  await expect(page.getByRole("heading", { name: "My bookings" }).first()).toBeVisible({ timeout: 15_000 });
}

for (const [size, viewport] of [["phone", PHONE], ["desktop", DESK]] as const) {
  test(`a member moves a booking and cancels it, on a ${size}`, async ({ browser, request }) => {
    test.setTimeout(180_000);
    const staff = await StaffApi.open(request);
    const room = await newRoom(staff, "Journey corner");
    const person = await newMember(staff, "Booker");
    const member = await makeReadyToBorrow(staff, person);
    const other = await makeReadyToBorrow(staff, await newMember(staff, "Rival"));
    const [first, last, taken, takenEnd] = [isoIn(26, 0), isoIn(27, 0), isoIn(30, 0), isoIn(31, 0)];
    const [moved, movedEnd] = [isoIn(33, 0), isoIn(34, 0)];
    await book(member, room, first, last);
    await book(other, room, taken, takenEnd);
    const clock = await spaceClock(staff);
    const page = await newPerson(browser, viewport);
    try {
      await myBookings(page, person);
      await rowOf(page, room).getByRole("button", { name: "Reschedule booking" }).click();
      const move = page.getByRole("dialog", { name: "Reschedule booking" });
      const save = async (start: string, end: string) => {
        await move.getByLabel(/^New start/).fill(clock(start));
        await move.getByLabel(/^New end/).fill(clock(end));
        await move.getByRole("button", { name: "Save new time" }).click();
      };
      await save(taken, takenEnd);
      await expect(alerts(move)).toHaveText("That time overlaps another booking. Choose a different time.", { timeout: 15_000 });
      await save(isoIn(-3, 0), isoIn(-2, 0));
      await expect(alerts(move), "a new answer, not the one about the overlap").not.toHaveText(/overlaps another booking/, { timeout: 15_000 });
      await expectPlainWords(alerts(move));
      expect((await ownBooking(member, room)).starts_at, "a refused move changes nothing").toBe((await bookingsOf(staff, room))
        .find((row) => Date.parse(row.starts_at) === Date.parse(first))?.starts_at);
      await expectNoSideScroll(page);
      await save(moved, movedEnd);
      await expect(move).toBeHidden({ timeout: 15_000 });
      await expect.poll(async () => Date.parse((await ownBooking(member, room)).starts_at)).toBe(Date.parse(moved));
      expect((await book(other, room, first, last)).status, "the old time is free for somebody else").toBe(201);

      await rowOf(page, room).getByRole("button", { name: "Booking actions" }).click();
      await page.getByRole("menuitem", { name: /^Cancel booking/ }).click();
      const cancel = page.getByRole("dialog", { name: "Cancel booking" });
      await cancel.getByRole("button", { name: "Confirm cancellation" }).click();
      await expect(cancel).toBeHidden({ timeout: 15_000 });
      expect((await book(other, room, moved, movedEnd)).status, "the cancelled time is free again").toBe(201);
      const rows = await bookingsOf(staff, room);
      const live = rows.filter((row) => row.status === "confirmed").map((row) => [Date.parse(row.starts_at), Date.parse(row.ends_at)]).sort((a, b) => a[0] - b[0]);
      expect(live).toHaveLength(3);
      live.slice(1).forEach(([start], index) => expect(start, "no two bookings overlap").toBeGreaterThanOrEqual(live[index][1]));
      expect(rows.filter((row) => row.status === "cancelled")).toHaveLength(1);
    } finally { await page.context().close(); }
  });
}

test("staff scan an arrival, take it back, and hear about a problem at check-out", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  const room = await newRoom(staff, "Journey studio");
  const next = await newRoom(staff, "Journey next door");
  await staff.enableFeatures("bookings.checkin", "bookings.confirmations");
  const person = await newMember(staff, "Arriver");
  const member = await makeReadyToBorrow(staff, person);
  await book(member, room, inMinutes(10), inMinutes(70));
  await book(member, next, inMinutes(10), inMinutes(70));
  const code = await qrOf(member, room);
  const wrongRoom = await qrOf(member, next);
  const bookingId = (await bookingsOf(staff, room))[0].id;
  const phone = await newPerson(browser, PHONE);
  const page = await newPerson(browser, PHONE);
  try {
    await staffConsole(phone, `bookings?space=${room.id}&bookingTab=check-in`);
    await expect(phone.getByRole("heading", { name: "QR arrival" })).toBeVisible({ timeout: 15_000 });
    const find = async (value: string) => {
      await phone.getByLabel("Booking QR").fill(value);
      await phone.getByRole("button", { name: "Find", exact: true }).click();
    };
    await find(wrongRoom);
    await expect(ownText(phone, "Couldn’t record arrival")).toBeVisible({ timeout: 15_000 });
    await expect(phone.getByRole("button", { name: "Confirm arrival" })).toHaveCount(0);
    await phone.getByRole("button", { name: "Scan another" }).first().click();
    await find(code);
    await expect(ownText(phone, /No active arrival/)).toBeVisible({ timeout: 15_000 });
    await phone.getByRole("button", { name: "Confirm arrival" }).click();
    await expect(phone.getByText(/Arrival recorded/).first()).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(phone);
    await phone.getByRole("button", { name: /^Reverse recorded arrival/ }).click();
    await phone.getByRole("dialog", { name: `Reverse the arrival of ${person.name}?` }).getByRole("button", { name: "Reverse arrival" }).click();
    await expect.poll(async () => (await bookingsOf(staff, room)).find((row) => row.id === bookingId)?.arrived_at ?? null).toBeNull();

    await find(await qrOf(member, room));
    await phone.getByRole("button", { name: "Confirm arrival" }).click();
    await expect.poll(async () => (await bookingsOf(staff, room)).find((row) => row.id === bookingId)?.arrived_at ?? null).not.toBeNull();

    await myBookings(page, person);
    await rowOf(page, room).getByRole("button", { name: "Check out" }).click();
    const out = page.getByRole("dialog", { name: `Check out of ${room.name}` });
    await out.getByRole("radio", { name: "Something was wrong" }).check();
    await out.getByRole("button", { name: "Check out", exact: true }).click();
    await expect(ownText(out, "Describe what was wrong so staff can follow up.")).toBeVisible();
    await out.getByLabel("Remark (required)").fill("The projector lamp is broken.");
    await out.getByRole("button", { name: "Check out", exact: true }).click();
    await expect(out).toBeHidden({ timeout: 15_000 });
    await expect(rowOf(page, room).getByText("Checked out: Something was wrong")).toBeVisible({ timeout: 15_000 });

    await staffConsole(phone, "bookings?status=confirmed");
    const row = phone.getByRole("main").getByRole("listitem").filter({ hasText: room.name });
    await expect(row.getByText("Issue reported at check-out")).toBeVisible({ timeout: 15_000 });
    await phone.goto(space(`admin/bookings?space=${room.id}&bookingTab=issues`));
    await expect(ownText(phone, "The projector lamp is broken.")).toBeVisible({ timeout: 15_000 });
  } finally {
    await phone.context().close();
    await page.context().close();
  }
});

test("a booker who never came is marked no-show, and only once the time is over", async ({ page, request }) => {
  test.setTimeout(300_000);
  await blockThirdParty(page);
  const staff = await StaffApi.open(request);
  const room = await newRoom(staff, "Journey empty room");
  const member = await makeReadyToBorrow(staff, await newMember(staff, "Absent"));
  const endsAt = inMinutes(1.5);
  await book(member, room, inMinutes(0.4), endsAt);
  const booking = (await bookingsOf(staff, room))[0];
  const early = await staff.call<{ code: string }>("POST", `/admin/bookings/${booking.id}/no-show/`, {}, false);
  expect(early.status, "not before the end").toBe(409);
  expect(early.body.code).toBe("booking_not_ended");
  await waitUntilOver(endsAt);
  await staffConsole(page, `bookings?space=${room.id}&bookingTab=requests`);
  await expect(page.getByRole("button", { name: "Complete", exact: true })).toBeVisible({ timeout: 15_000 });
  await fromMenu(page, page.getByRole("main"), "No-show", /^Actions for /);
  await page.getByRole("dialog", { name: "Mark no-show" }).getByRole("button", { name: "Mark no-show" }).click();
  await expect.poll(async () => (await bookingsOf(staff, room))[0].status).toBe("no_show");
  await expectAudit(staff, "booking.no_show_marked", booking.id);
});

test("a weekly booking skips the week that is taken and says which one", async ({ page, request }) => {
  test.setTimeout(180_000);
  await blockThirdParty(page);
  const staff = await StaffApi.open(request);
  const room = await newRoom(staff, "Journey weekly room");
  await staff.patch(`/admin/spaces/${room.id}/booking-rules/`, { max_booking_advance_days: 60 });
  await staff.enableFeatures("bookings.recurring");
  const person = await newMember(staff, unique("Weekly"));
  await makeReadyToBorrow(staff, person);
  const rival = await makeReadyToBorrow(staff, await newMember(staff, "Early bird"));
  const start = new Date(isoIn(48, 0));
  // The third week, at the same hour (the seeded space keeps UTC, so no clock change lies between).
  const clash = new Date(start.getTime() + 14 * 86_400_000);
  await book(rival, room, clash.toISOString(), new Date(clash.getTime() + 3_600_000).toISOString());
  const clock = await spaceClock(staff);
  await staffConsole(page, `bookings?space=${room.id}`);
  await page.getByRole("button", { name: "New booking" }).first().click();
  const form = page.getByRole("dialog", { name: "New booking" });
  await expect(form.getByRole("button", { name: "Review price" })).toBeDisabled();
  await form.getByRole("combobox", { name: "Member" }).fill(person.name);
  await form.getByRole("option", { name: new RegExp(person.name) }).click();
  await form.getByLabel(/^Starts \(space time/).fill(clock(start.toISOString()));
  await form.getByLabel(/^Ends \(space time/).fill(clock(new Date(start.getTime() + 3_600_000).toISOString()));
  await form.getByLabel("Repeat weekly in makerspace local time").check();
  await form.getByLabel("Occurrences").fill("4");
  await form.getByRole("button", { name: "Create booking" }).click();
  const results = form.getByRole("list", { name: "Recurring booking results" }).getByRole("listitem");
  await expect(results).toHaveCount(4, { timeout: 20_000 });
  await expect(results.nth(2)).toContainText("Conflict:");
  for (const week of [0, 1, 3]) await expect(results.nth(week)).toContainText("Confirmed");
  const rows = (await bookingsOf(staff, room)).filter((row) => row.status === "confirmed");
  expect(rows, "three weeks and the booking that was there").toHaveLength(4);
  expect(new Set(rows.map((row) => row.starts_at)).size, "each at its own time").toBe(4);
});

test("a room gets its own page, and a helper with rights on it runs that room only", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  const room = await newRoom(staff, "Journey showroom");
  const closed = await newRoom(staff, "Journey back office");
  await staff.enableFeatures("bookings.website", "bookings.embed", "bookings.staff_grants", "bookings.checkin");
  const helper = await verifiedMember(request, staff, "Room helper");
  const desk = await newPerson(browser, DESK);
  const visitor = await newPerson(browser, PHONE);
  const helping = await newPerson(browser, PHONE);
  try {
    await staffConsole(desk, `bookings?space=${room.id}&bookingTab=website`);
    const editor = desk.getByRole("region", { name: "Resource website editor" });
    await editor.getByRole("button", { name: "Add section" }).click();
    await editor.getByLabel("Section title").fill("What is inside");
    await editor.getByLabel("Text (restricted Markdown)").fill("Two sofas and a **large** screen.");
    await editor.getByLabel("Section visibility").selectOption("published");
    await expect(editor.getByRole("button", { name: "Release website" }), "unsaved content cannot be released").toBeDisabled();
    await editor.getByRole("button", { name: "Save content" }).click();
    await expect(ownText(editor, "Website updated.")).toBeVisible({ timeout: 15_000 });
    await visitor.goto(space(`bookings/${room.public_token}`));
    await expect(visitor.getByRole("heading", { name: room.name }).first()).toBeVisible({ timeout: 15_000 });
    await expect(ownText(visitor, "Two sofas and a")).toHaveCount(0);
    await editor.getByRole("button", { name: "Release website" }).click();
    await expect(editor.getByText("Released", { exact: true })).toBeVisible({ timeout: 15_000 });
    await visitor.reload();
    await expect(visitor.getByRole("region", { name: "What is inside" })).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(visitor);

    // The card for other websites answers only once an outside address is allowed.
    const card = (await editor.getByLabel("Embed card").inputValue()).match(/src="([^"]+)"/)![1];
    const origins = `/admin/makerspaces/${staff.makerspaceId}/website-embed-origins/`;
    const before = await staff.get<{ origins: string[] }>(origins);
    await staff.put(origins, { origins: ["https://partner.example.org"] });
    try {
      const answer = await visitor.goto(card);
      expect(answer!.status()).toBe(200);
      expect(answer!.headers()["content-security-policy"]).toContain("frame-ancestors https://partner.example.org");
      await expect(visitor.getByRole("heading", { name: room.name })).toBeVisible();
    } finally {
      await staff.put(origins, before);
    }

    await desk.goto(space(`admin/bookings?space=${room.id}&bookingTab=settings`));
    const invite = desk.getByRole("form", { name: "Invite resource staff" });
    await expect(invite.getByRole("button", { name: "Invite staff" }), "at least one right").toBeDisabled();
    await invite.getByLabel("Invite email").fill(helper.account.email);
    await invite.getByLabel("Manage reservations").check();
    await invite.getByRole("button", { name: "Invite staff" }).click();
    const link = await desk.getByLabel("Invitation link (shown once)").inputValue({ timeout: 15_000 });

    await memberArea(helping, "", helper.account);
    await helping.goto(new URL(link).pathname + new URL(link).hash);
    await helping.getByRole("button", { name: "Accept staff invitation" }).click();
    await expect(ownText(helping, "Your resource staff access is active. Open your helper workspace to use it.")).toBeVisible({ timeout: 15_000 });
    await helping.getByRole("button", { name: "Open helper workspace" }).click();
    await expect(helping.getByRole("heading", { name: "Assigned booking resources" })).toBeVisible({ timeout: 20_000 });
    await expect(ownText(helping, closed.name)).toHaveCount(0);
    await helping.getByRole("button", { name: new RegExp(`^${room.name}`) }).click();
    await expect(helping.getByRole("button", { name: "New booking" })).toBeVisible({ timeout: 15_000 });
    await expect(helping.getByRole("tab", { name: "Arrivals" }), "check-in was not given").toHaveCount(0);

    const side = await memberApi(request, helper.account);
    expect((await side.call("GET", `/admin/spaces/${room.id}/bookings/`, undefined, false)).status).toBe(200);
    expect([403, 404]).toContain((await side.call("GET", `/admin/spaces/${closed.id}/bookings/`, undefined, false)).status);
    expect([403, 404]).toContain((await side.call("POST", `/admin/spaces/${room.id}/arrival/resolve/`, { credential: "x" }, false)).status);
  } finally {
    await desk.context().close();
    await visitor.context().close();
    await helping.context().close();
  }
});

test("bookings, arrivals and room pages each switch off", async ({ page, browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  const room = await newRoom(staff, "Journey switch room");
  await staff.enableFeatures("bookings.checkin", "bookings.website");
  const visitor = await newPerson(browser, PHONE);
  try {
    await visitor.goto(space(`bookings/${room.public_token}`));
    await expect(visitor.getByRole("heading", { name: room.name }).first(), "the page is there while bookings are on").toBeVisible({ timeout: 15_000 });
    await staffConsole(page, "bookings");
    await withFeaturesOff(staff, ["bookings.checkin", "bookings.website"], async () => {
      const off = await staff.call<{ code: string }>("POST", `/admin/spaces/${room.id}/arrival/resolve/`, { credential: "x" }, false);
      expect(off.status).toBe(404);
      await expectOff(staff, `/admin/spaces/${room.id}/website/`, "capability_disabled");
      await page.goto(space(`admin/bookings?space=${room.id}`));
      await expect(page.getByRole("button", { name: "New booking" }).first()).toBeVisible({ timeout: 15_000 });
      for (const gone of ["Arrivals", "Website"]) await expect(ownText(page, gone, { exact: true })).toHaveCount(0);
    });
    await withModuleOff(staff, "bookings", async () => {
      await expectOff(staff, `/public/${SEED.slug}/spaces/`);
      await expectStaffPageGone(page, "bookings");
      await visitor.goto(space(`bookings/${room.public_token}`));
      await expect(visitor.getByText(/Resource unavailable/).first()).toBeVisible({ timeout: 15_000 });
      await expect(ownText(visitor, room.name)).toHaveCount(0);
    });
  } finally { await visitor.context().close(); }
});

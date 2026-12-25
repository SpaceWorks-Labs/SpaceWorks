import { expect, test, type Browser, type Page } from "@playwright/test";

import { SEED, alerts, ownText } from "../helpers";
import { StaffApi, blockThirdParty, isoIn, memberApi, publishedEvent, registerByApi, staffConsole, unique, type EventRow } from "../r2";
import {
  TABLET, expectAudit, expectNoSideScroll, expectOff, expectStaffPageGone, newMember, newPerson, space, withFeaturesOff, withModuleOff,
  type Person,
} from "./support-a";

// J18: the door of an event: staff make a PIN station, an unsigned tablet unlocks it, guests are checked in with and
// without a connection, and rotating or disabling the PIN locks the tablet out.
// Checking one guest in from the staff console with a signed-in session is r2-event-registration; it is only used here
// to show that it keeps working while the station is switched off.
//
// Settings: each run enters a PIN about 20 times from one address. The default THROTTLE_EVENT_STATION_PIN_IP (30/hour)
// refuses the second run inside an hour, so the dev stack needs a higher value for repeated runs. The per-station limit
// (THROTTLE_EVENT_STATION_PIN_TOKEN, 10/hour) must keep its default: the "too many attempts" test depends on it.

const WIDE_TABLET = { width: 1280, height: 800 };
const TOO_MANY = "Too many attempts. Wait a minute and try again.";

type Guest = Person & { registrationId: number; code: string };
type CheckIn = { registration_id: number; attended_at: string; source: string };

/** A member registered for the event, with the code their ticket shows. */
async function guest(staff: StaffApi, event: EventRow, member: StaffApi, person: Person): Promise<Guest> {
  await registerByApi(member, event);
  const { event_registrations } = await member.get<{ event_registrations: { registration_id: number; checkin_token: string; event_title: string }[] }>(
    `/member/makerspaces/${SEED.makerspaceId}/activity`);
  const row = event_registrations.find((item) => item.event_title === event.title);
  expect(row?.checkin_token, `${person.name} has a check-in code`).toBeTruthy();
  return { ...person, registrationId: row!.registration_id, code: row!.checkin_token };
}

const newGuest = async (request: Parameters<typeof memberApi>[0], staff: StaffApi, event: EventRow, label: string) => {
  const person = await newMember(staff, unique(label));
  return guest(staff, event, await memberApi(request, person.account), person);
};

const today = (staff: StaffApi, label: string) => publishedEvent(staff, unique(label), { starts_at: isoIn(1), ends_at: isoIn(4) });

const checkIns = async (staff: StaffApi, event: EventRow) =>
  (await staff.get<{ results: CheckIn[] }>(`/admin/events/${event.id}/check-ins/`)).results;

async function prepare(staff: StaffApi) {
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.offline_checkin"], ["events.badge_desk_print"]);
}

/** Makes a station for tests that are not about making it. */
const station = (staff: StaffApi, event: EventRow) =>
  staff.post<{ public_token: string; pin: string }>(`/admin/events/${event.id}/check-in/station/rotate/`, {});

const wrong = (pin: string) => pin.replace(/\d/g, (digit) => String((Number(digit) + 3) % 10));

/** The station's settings are folded away on the event's check-in tab, also after a reload. */
const openStationSettings = (page: Page) => page.locator("summary").filter({ hasText: /^Check-in stations$/ }).click();

/** Presses the digits on the keypad, as a thumb would, and sends them. */
async function enterPin(tablet: Page, pin: string) {
  const keypad = tablet.getByRole("group", { name: "PIN keypad" });
  await expect(keypad.getByRole("button", { name: "1", exact: true })).toBeEnabled({ timeout: 15_000 });
  await keypad.getByRole("button", { name: "Clear", exact: true }).click();
  for (const digit of pin) await keypad.getByRole("button", { name: digit, exact: true }).click();
  await tablet.getByRole("button", { name: "Unlock station" }).click();
}

const lockScreen = (tablet: Page) => tablet.getByRole("group", { name: "PIN keypad" });
const workScreen = (tablet: Page) => tablet.getByRole("region", { name: "Offline-ready check-in" });

/** Sends a PIN and returns the status of the server's answer, so that nothing is read from the screen before it came. */
async function sendPin(tablet: Page, pin: string): Promise<number> {
  const answered = tablet.waitForResponse((response) => /\/event-checkin-stations\/[^/]+\/session\/$/.test(new URL(response.url()).pathname)
    && response.request().method() === "POST");
  await enterPin(tablet, pin);
  return (await answered).status();
}

/** The PIN is refused and the tablet stays locked. */
async function expectRefused(tablet: Page, pin: string) {
  expect(await sendPin(tablet, pin), "the server refuses the PIN").toBeGreaterThanOrEqual(400);
  const alert = alerts(tablet).first();
  await expect(alert).toBeVisible({ timeout: 15_000 });
  await expect(alert, "the hourly PIN limit of this address is used up: raise THROTTLE_EVENT_STATION_PIN_IP").not.toContainText(TOO_MANY);
  await expect(lockScreen(tablet)).toBeVisible();
  await expect(workScreen(tablet)).toHaveCount(0);
}

async function unlock(tablet: Page, pin: string) {
  await enterPin(tablet, pin);
  await expect(workScreen(tablet).getByRole("button", { name: "Scan offline" }),
    `the station unlocks (a "${TOO_MANY}" here means THROTTLE_EVENT_STATION_PIN_IP is used up)`).toBeVisible({ timeout: 20_000 });
}

async function openStation(browser: Browser, publicToken: string, viewport = TABLET): Promise<Page> {
  const tablet = await newPerson(browser, viewport);
  await tablet.goto(space(`event-check-in/${publicToken}`));
  await expect(tablet.getByRole("heading", { name: "Enter the station PIN" }).first()).toBeVisible({ timeout: 15_000 });
  return tablet;
}

/** Looks a ticket code up on the tablet; the camera is the only part a browser test cannot do. */
async function scan(tablet: Page, code: string) {
  await tablet.getByRole("button", { name: "Scan offline" }).click();
  await tablet.getByLabel("Find an offline check-in code").fill(code);
  await tablet.getByRole("button", { name: "Find", exact: true }).click();
}

async function admit(tablet: Page, person: Guest) {
  await scan(tablet, person.code);
  await expect(workScreen(tablet).getByText(person.name, { exact: true })).toBeVisible({ timeout: 15_000 });
  await tablet.getByRole("button", { name: "Confirm attendance" }).click();
  await expect(tablet.getByRole("button", { name: "Confirm attendance" })).toHaveCount(0);
}

async function synchronize(tablet: Page) {
  await tablet.getByRole("button", { name: "Synchronize", exact: true }).click();
  await expect(ownText(tablet, /^0 queued check-ins\./)).toBeVisible({ timeout: 15_000 });
}

test("the door runs from an unsigned tablet, also without a connection, until staff take the PIN away", async ({ page, browser, request }) => {
  test.setTimeout(360_000);
  const staff = await StaffApi.open(request);
  await prepare(staff);
  const event = await today(staff, "J18 Door");
  const elsewhere = await today(staff, "J18 Other door");
  const [ann, bo, cat, dev, eve] = [
    await newGuest(request, staff, event, "Ann"), await newGuest(request, staff, event, "Bo"), await newGuest(request, staff, event, "Cat"),
    await newGuest(request, staff, event, "Dev"), await newGuest(request, staff, event, "Eve"),
  ];
  const stranger = await newGuest(request, staff, elsewhere, "Stranger");
  await (await memberApi(request, eve.account)).post(`/member/makerspaces/${SEED.makerspaceId}/event-registrations/${eve.registrationId}/cancel/`, {});

  await blockThirdParty(page);
  await page.setViewportSize(WIDE_TABLET);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  const settings = page.getByRole("region", { name: "PIN check-in station" });
  const shownPin = async (old = "") => {
    const shown = settings.getByText(/^PIN: \d{8}$/);
    await expect(shown).toBeVisible({ timeout: 15_000 });
    await expect(shown).not.toHaveText(`PIN: ${old}`);
    return (await shown.innerText()).replace(/\D/g, "");
  };
  let pin = "";
  let tablet!: Page;

  await test.step("staff create the PIN and copy the address", async () => {
    await staffConsole(page, `events?event=${event.id}&eventTab=checkin`);
    await openStationSettings(page);
    await expect(settings.getByText("No station PIN has been created.")).toBeVisible({ timeout: 15_000 });
    await settings.getByRole("button", { name: "Create PIN" }).click();
    pin = await shownPin();
    await settings.getByRole("button", { name: "Copy URL" }).click();
    await expect(settings.getByRole("button", { name: "Copied" })).toBeVisible();
    const copied = new URL(await page.evaluate(() => navigator.clipboard.readText()));
    expect(copied.pathname).toMatch(new RegExp(`^/m/${SEED.slug}/event-check-in/[0-9a-f-]{36}$`));
    expect(copied.href, "the address does not carry the PIN").not.toContain(pin);
    tablet = await openStation(browser, copied.pathname.split("/").at(-1)!);
    await expectAudit(staff, "event.station_pin_rotated", event.id);
  });

  await test.step("a wrong PIN is refused, the right one opens the station", async () => {
    await expectNoSideScroll(tablet);
    await expectRefused(tablet, wrong(pin));
    await unlock(tablet, pin);
    await expectNoSideScroll(tablet);
  });

  await test.step("a guest is let in once", async () => {
    await admit(tablet, ann);
    await synchronize(tablet);
    expect((await checkIns(staff, event)).map((row) => [row.registration_id, row.source])).toEqual([[ann.registrationId, "station"]]);

    await admit(tablet, ann);
    await synchronize(tablet);
    const conflict = tablet.getByRole("alert").filter({ hasText: "1 synchronization conflict" });
    await expect(conflict).toContainText("Already checked in");
    expect(await checkIns(staff, event), "the second scan recorded nothing").toHaveLength(1);
    await expectAudit(staff, "event.registration_attended", ann.registrationId);
  });

  await test.step("a cancelled ticket and a ticket for another event are refused", async () => {
    for (const refused of [eve, stranger]) {
      await scan(tablet, refused.code);
      await expect(tablet.getByRole("alert").filter({ hasText: "That is not a check-in code for this event." })).toBeVisible({ timeout: 15_000 });
      await expect(tablet.getByRole("button", { name: "Confirm attendance" })).toHaveCount(0);
    }
    expect(await checkIns(staff, event)).toHaveLength(1);
    expect(await checkIns(staff, elsewhere)).toHaveLength(0);
  });

  await test.step("without a connection two guests are let in, and both arrive with the time of the scan", async () => {
    await tablet.context().setOffline(true);
    await expect(ownText(tablet, "Offline · attendee names are encrypted on this device.")).toBeVisible();
    const scannedFrom = Date.now();
    await admit(tablet, bo);
    await admit(tablet, cat);
    const scannedUntil = Date.now();
    await expect(ownText(tablet, /^2 queued check-ins\./)).toBeVisible();
    await expect(tablet.getByRole("button", { name: "Synchronize", exact: true })).toBeDisabled();
    expect(await checkIns(staff, event), "nothing has reached the server yet").toHaveLength(1);
    // The sync has to be clearly later than the scans, or the two times could not be told apart.
    await expect.poll(() => Date.now() - scannedUntil, { intervals: [500], timeout: 15_000 }).toBeGreaterThan(4_000);
    await tablet.context().setOffline(false);
    await expect(ownText(tablet, "Online · attendee names are encrypted on this device.")).toBeVisible();
    await synchronize(tablet);

    const rows = await checkIns(staff, event);
    expect(rows.map((row) => row.registration_id).sort()).toEqual([ann, bo, cat].map((person) => person.registrationId).sort());
    for (const person of [bo, cat]) {
      const at = Date.parse(rows.find((row) => row.registration_id === person.registrationId)!.attended_at);
      expect(at, `${person.name}: not before the scan`).toBeGreaterThanOrEqual(scannedFrom - 1);
      expect(at, `${person.name}: the scan, not the sync`).toBeLessThanOrEqual(scannedUntil);
      await expectAudit(staff, "event.registration_attended", person.registrationId);
    }
    await page.reload();
    const list = page.getByRole("list", { name: "Checked-in attendees" });
    for (const person of [ann, bo, cat]) await expect(list.getByRole("listitem").filter({ hasText: person.name })).toContainText("Venue station");
    await expect(list.getByRole("listitem")).toHaveCount(3);
  });

  await test.step("rotating the PIN locks the tablet out", async () => {
    const old = pin;
    await openStationSettings(page);
    await settings.getByRole("button", { name: "Rotate PIN" }).click();
    const confirm = page.getByRole("dialog", { name: "Rotate the station PIN?" });
    await expect(confirm).toContainText("The old PIN stops working at once");
    await confirm.getByRole("button", { name: "Rotate PIN" }).click();
    pin = await shownPin(old);
    // Dev was still on the downloaded list; the check-in must not get through with the old session.
    await admit(tablet, dev);
    await tablet.getByRole("button", { name: "Synchronize", exact: true }).click();
    await expect(alerts(tablet).filter({ hasText: "This station was signed out." })).toBeVisible({ timeout: 15_000 });
    await expect(lockScreen(tablet)).toBeVisible();
    expect(await checkIns(staff, event)).toHaveLength(3);
    await tablet.reload();
    await expect(lockScreen(tablet)).toBeVisible({ timeout: 15_000 });
    await expectRefused(tablet, old);
    await unlock(tablet, pin);
    // Dev was let in on an ended session: the door is told to check them in again.
    await expect(workScreen(tablet).getByRole("listitem").filter({ hasText: dev.name })).toBeVisible({ timeout: 15_000 });
  });

  await test.step("disabling the station ends the link", async () => {
    await settings.getByRole("button", { name: "Disable", exact: true }).click();
    const confirm = page.getByRole("dialog", { name: "Disable the check-in station?" });
    await confirm.getByRole("button", { name: "Disable", exact: true }).click();
    await expect(settings.getByText("disabled", { exact: true })).toBeVisible({ timeout: 15_000 });
    await tablet.reload();
    await expect(lockScreen(tablet)).toBeVisible({ timeout: 15_000 });
    await expectRefused(tablet, pin);
  });
});

test("guessing the PIN is stopped, and the tablet says why, on a wide tablet", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await prepare(staff);
  const event = await today(staff, "J18 Guess");
  const { public_token, pin } = await station(staff, event);
  const tablet = await openStation(browser, public_token, WIDE_TABLET);
  await expectNoSideScroll(tablet);
  const alert = alerts(tablet).first();
  let tries = 0;
  for (; tries < 11; tries += 1) {
    const status = await sendPin(tablet, wrong(pin));
    await expect(alert).toBeVisible({ timeout: 15_000 });
    if (status === 429) break;
    expect(status).toBe(403);
    // Soft: the wording must not hide whether guessing is stopped.
    if (tries === 0) await expect.soft(alert).toContainText("That PIN did not unlock this station.");
  }
  expect(tries, "guessing is stopped after at most ten tries").toBeLessThan(11);
  await expect(alert).toContainText(TOO_MANY);
  expect(await sendPin(tablet, pin), "the right PIN has to wait too").toBe(429);
  await expect(alert).toContainText(TOO_MANY, { timeout: 15_000 });
  await expect(workScreen(tablet)).toHaveCount(0);
});

test("a station does not open days before its event", async ({ browser, request }) => {
  const staff = await StaffApi.open(request);
  await prepare(staff);
  const event = await publishedEvent(staff, unique("J18 Next week"), {}, 6);
  const { public_token, pin } = await station(staff, event);
  await expectRefused(await openStation(browser, public_token), pin);
});

test("without door stations staff still check people in, and without events both are gone", async ({ page, browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await prepare(staff);
  const event = await today(staff, "J18 Off");
  const fred = await newGuest(request, staff, event, "Fred");
  const { public_token, pin } = await station(staff, event);
  await blockThirdParty(page);
  await page.setViewportSize(WIDE_TABLET);
  await staffConsole(page, `events?event=${event.id}&eventTab=checkin`);
  await openStationSettings(page);
  await expect(page.getByRole("region", { name: "PIN check-in station" })).toBeVisible({ timeout: 15_000 });

  await withFeaturesOff(staff, ["events.offline_checkin"], async () => {
    await expectOff(staff, `/admin/events/${event.id}/check-in/station/`, "capability_disabled");
    await expectRefused(await openStation(browser, public_token), pin);
    await page.reload();
    await page.getByRole("button", { name: "Scan online" }).click();
    await expect(page.locator("summary").filter({ hasText: /^Check-in stations$/ })).toHaveCount(0);
    await page.getByLabel("Find a guest by check-in code").fill(fred.code);
    await page.getByRole("button", { name: "Find", exact: true }).click();
    await page.getByRole("button", { name: "Confirm attendance" }).click();
    await expect(page.getByText(`${fred.name} checked in.`).first()).toBeVisible({ timeout: 15_000 });
    expect((await checkIns(staff, event)).map((row) => row.registration_id)).toEqual([fred.registrationId]);
  });
  await withModuleOff(staff, "events", async () => {
    await expectOff(staff, `/admin/events/${event.id}/check-in/station/`);
    await expectRefused(await openStation(browser, public_token), pin);
    await expectStaffPageGone(page, "events");
  });
  const back = await openStation(browser, public_token);
  await unlock(back, pin);
  expect(await checkIns(staff, event), "the check-in is still there").toHaveLength(1);
});

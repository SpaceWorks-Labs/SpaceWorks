import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, isoIn, rowsOf, staffConsole, unique, type EventRow } from "./r2";

// Lane UX-C (decision 1089), journeys "event creation and publishing" and "ticketing". Happy path: a draft event is
// published through the confirm dialog (which says registration opens), then a priced ticket type is added and its
// price reads through the shared money formatter. Gate: with ticket types switched off the tab is not offered.
// Failure recovery: publishing a members-only event while membership is off is refused with the reason, and the
// event stays a draft. Desktop and 375x812.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function draftEvent(staff: StaffApi, title: string, extra: Record<string, unknown> = {}) {
  const startsAt = isoIn(6 * 24, 0);
  return staff.post<EventRow>(`/admin/makerspaces/${staff.makerspaceId}/events/`, {
    title, description: "UX-C lane e2e.", starts_at: startsAt, ends_at: new Date(new Date(startsAt).getTime() + 7_200_000).toISOString(),
    is_public: true, capacity: 30, ...extra,
  });
}

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`publish a draft through the confirm dialog, then add a priced ticket type (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    await staff.installModules("events", "membership");
    await staff.setFeatures(["events.ticket_types", "charges.enabled", "charges.events"], ["payments.events"]);
    const title = unique("UXC Publish");
    const event = await draftEvent(staff, title);

    await staffConsole(page, `events?event=${event.id}`);
    await page.getByRole("button", { name: "Publish", exact: true }).first().click();
    const confirm = page.getByRole("dialog", { name: "Publish event" });
    await expect(confirm.getByText(/Publishing opens registration/)).toBeVisible();
    await confirm.getByRole("button", { name: "Publish", exact: true }).click();
    await expect(confirm).toBeHidden();
    await expect.poll(async () => (await staff.get<EventRow>(`/admin/events/${event.id}/`)).status).toBe("published");
    const listed = rowsOf(await staff.get<EventRow[] | { results: EventRow[] }>(`/public/${SEED.slug}/events/`));
    expect(listed.some(row => row.title === title)).toBeTruthy();

    await page.goto(`/m/${SEED.slug}/admin/events?event=${event.id}&eventTab=tickets`);
    const tickets = page.getByRole("region", { name: "Event ticket types" });
    await tickets.getByLabel("Ticket name").fill("Early bird");
    await tickets.getByLabel("Price").fill("12.5");
    await tickets.getByRole("button", { name: "Add ticket type" }).click();
    const row = tickets.getByRole("listitem").filter({ hasText: "Early bird" });
    await expect(row).toBeVisible();
    await expect(row.getByText(/12\.50/)).toBeVisible();
    await expect(row.getByText(/All accounts/)).toBeVisible();
    await expect(row.getByText(/\b12\.5 ·/)).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("ticket types switched off: the tickets section is not offered (gate)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events");
  await staff.setFeatures([], ["events.ticket_types"]);
  const event = await draftEvent(staff, unique("UXC No Tickets"));
  await staffConsole(page, `events?event=${event.id}&eventTab=tickets`);
  await expect(page.getByRole("region", { name: "Event ticket types" })).toHaveCount(0);
  await staff.setFeatures(["events.ticket_types"]);
});

test("a members-only event cannot publish while membership is off; the reason is shown and it stays a draft", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events");
  const event = await draftEvent(staff, unique("UXC Members Only"), { registration_audience: "members" });
  const modules = await staff.get<{ enabled_modules: string[] }>(`/admin/makerspaces/${staff.makerspaceId}`);
  test.skip(modules.enabled_modules.includes("membership"), "membership is on in this seed; the refusal needs it off");
  await staffConsole(page, `events?event=${event.id}`);
  await page.getByRole("button", { name: "Publish", exact: true }).first().click();
  const confirm = page.getByRole("dialog", { name: "Publish event" });
  await expect(confirm.getByText(/Membership is off, so nobody can register for a members-only event/)).toBeVisible();
  expect((await staff.get<EventRow>(`/admin/events/${event.id}/`)).status).toBe("draft");
});

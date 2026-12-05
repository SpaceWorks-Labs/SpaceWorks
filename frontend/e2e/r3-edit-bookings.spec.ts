import { expect, test, type APIRequestContext } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, isoIn, localInput, memberApi, rowsOf, staffConsole, unique } from "./r2";

// UI-EDIT-A 1.0.0 (decisions 1121, 1123): the staff reservation editor per booking state. A confirmed future booking
// offers note and time edits; a time that overlaps another booking is refused (409 booking_conflict) with plain copy
// and the typed times kept; a cancelled booking is read-only and says why. Runs at 375px and desktop.
// Needs the seeded dev stack: `./scripts/dev.sh e2e r3-edit-bookings`.

type Space = { id: number; name: string; public_token: string };
type BookingRow = { id: number; status: string; starts_at: string };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function roomWithTwoBookings(request: APIRequestContext) {
  const staff = await StaffApi.open(request);
  await staff.installModules("bookings", "membership");
  await staff.setFeatures(["bookings.staff_tools"]);
  const room = await staff.post<Space>(`/admin/makerspaces/${staff.makerspaceId}/spaces/`, {
    name: unique("UIEA room"), kind: "meeting", is_public: true, capacity: 4, location: "E2E floor",
  });
  const member = await memberApi(request);
  const book = (from: number, to: number) => member.post(`/public/${SEED.slug}/spaces/${room.public_token}/book/`, { starts_at: isoIn(from), ends_at: isoIn(to) });
  await book(26, 27);
  await book(28, 29);
  const rows = rowsOf(await staff.get<BookingRow[] | { results: BookingRow[] }>(`/admin/spaces/${room.id}/bookings/?ordering=starts_at`));
  expect(rows.length, "both bookings were created").toBe(2);
  return { staff, room, first: rows[0], second: rows[1] };
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`reservation edits at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("an overlapping move is refused in plain words and keeps the typed times", async ({ page, request }) => {
      const { room, first } = await roomWithTwoBookings(request);
      await staffConsole(page, `bookings?space=${room.id}&booking=${first.id}`);
      await page.getByRole("button", { name: "Edit booking time" }).first().click();
      const form = page.getByRole("form", { name: "Edit reservation time" });
      const start = localInput(isoIn(28)); const end = localInput(isoIn(29));
      await form.getByLabel(/^New start/).fill(start);
      await form.getByLabel(/^New end/).fill(end);
      await form.getByRole("button", { name: "Save booking time" }).click();
      await expect(form.getByText("That time overlaps another booking. Choose a different time.")).toBeVisible();
      await expect(form.getByLabel(/^New start/)).toHaveValue(start);
      if (viewport.width === 375) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
      }
    });
  });
}

test("a cancelled booking is read-only and says why", async ({ page, request }) => {
  const { staff, room, first } = await roomWithTwoBookings(request);
  await staff.post(`/admin/bookings/${first.id}/cancel/`, {});
  await staffConsole(page, `bookings?space=${room.id}&booking=${first.id}`);
  await expect(page.getByText("This booking is cancelled, so it can't be edited.").first()).toBeVisible();
});

test("the server refuses a move onto a taken slot with a typed 409", async ({ request }) => {
  const { staff, first } = await roomWithTwoBookings(request);
  const refused = await staff.call<{ code: string }>("POST", `/admin/bookings/${first.id}/time/`, { starts_at: isoIn(28), ends_at: isoIn(29) }, false);
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe("booking_conflict");
});

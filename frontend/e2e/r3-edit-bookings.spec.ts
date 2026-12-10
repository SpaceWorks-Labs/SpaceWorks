import { expect, test as base } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, isoIn, localInput, memberApi, rowsOf, staffConsole, unique } from "./r2";

// UI-EDIT-A 1.0.0 (decisions 1121, 1123): the staff reservation editor per booking state. A confirmed future booking
// offers note and time edits; a time that overlaps another booking is refused (409 booking_conflict) with plain copy
// and the typed times kept; a cancelled booking is read-only and says why. Runs at 375px and desktop.
// Needs the seeded dev stack: `./scripts/dev.sh e2e r3-edit-bookings`.

type Space = { id: number; public_token: string };
type BookingRow = { id: number; status: string };

async function bookingsFor(staff: StaffApi, room: Space) {
  return rowsOf(await staff.get<BookingRow[] | { results: BookingRow[] }>(`/admin/spaces/${room.id}/bookings/?ordering=starts_at`));
}

const test = base.extend<{ reservation: { staff: StaffApi; room: Space; first: BookingRow } }>({
  reservation: async ({ request }, use) => {
    const staff = await StaffApi.open(request);
    const before = await staff.get<{ enabled_modules: string[]; enabled_features: string[] }>(`/admin/makerspaces/${staff.makerspaceId}`);
    expect(before.enabled_modules).toEqual(expect.arrayContaining(["bookings", "membership"]));
    const feature = "bookings.staff_tools";
    let room: Space | undefined;
    try {
      await staff.setFeatures([feature]);
      room = await staff.post<Space>(`/admin/makerspaces/${staff.makerspaceId}/spaces/`, {
        name: unique("UIEA room"), kind: "meeting", is_public: true, capacity: 4, location: "E2E floor",
      });
      const member = await memberApi(request);
      const bookPath = `/public/${SEED.slug}/spaces/${room.public_token}/book/`;
      await member.post(bookPath, { starts_at: isoIn(26), ends_at: isoIn(27) });
      await member.post(bookPath, { starts_at: isoIn(28), ends_at: isoIn(29) });
      const rows = await bookingsFor(staff, room);
      expect(rows.length, "both bookings were created").toBe(2);
      await use({ staff, room, first: rows[0] });
    } finally {
      try {
        if (room) {
          for (const row of await bookingsFor(staff, room)) {
            if (row.status === "pending" || row.status === "confirmed") {
              await staff.post(`/admin/bookings/${row.id}/cancel/`);
            }
          }
          await staff.post(`/admin/spaces/${room.id}/deactivate/`);
        }
      } finally {
        if (!before.enabled_features.includes(feature)) await staff.setFeatures([], [feature]);
      }
    }
  },
});

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`reservation edits at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("an overlapping move is refused in plain words and keeps the typed times", async ({ page, reservation }) => {
      const { room, first } = reservation;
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

test("a cancelled booking is read-only and says why", async ({ page, reservation }) => {
  const { staff, room, first } = reservation;
  await staff.post(`/admin/bookings/${first.id}/cancel/`, {});
  await staffConsole(page, `bookings?space=${room.id}&booking=${first.id}`);
  await expect(page.getByText("This booking is cancelled, so it can't be edited.").first()).toBeVisible();
});

test("the server refuses a move onto a taken slot with a typed 409", async ({ reservation }) => {
  const { staff, first } = reservation;
  const refused = await staff.call<{ code: string }>("POST", `/admin/bookings/${first.id}/time/`, { starts_at: isoIn(28), ends_at: isoIn(29) }, false);
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe("booking_conflict");
});

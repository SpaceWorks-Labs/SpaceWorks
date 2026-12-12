import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberArea } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce, space } from "./r3-ux-a";

// UX-A journey: bookings. The public list and a resource page on phone and desktop; the time inputs are
// read on the space's clock and say so (decision 627); a signed-out visitor signs in in place; a slot
// conflict (409) is explained and the chosen times are kept.

test.beforeEach(async ({ page, request }) => {
  await blockThirdParty(page);
  const staff = await StaffApi.open(request);
  await staff.installModules("bookings");
});

async function openResource(page: import("@playwright/test").Page) {
  await page.goto(space("bookings"));
  const card = page.locator("article").filter({ has: page.getByText(SEED.bookableSpace, { exact: true }) });
  await card.getByRole("link", { name: "Resource details", exact: true }).click();
  await expect(page.getByRole("heading", { name: SEED.bookableSpace, exact: true, level: 1 })).toBeVisible({ timeout: 15_000 });
  const choose = page.getByRole("button", { name: "Choose a time", exact: true });
  if (await choose.isVisible()) await choose.click();
}

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`bookings on ${label}`, () => {
    test.use({ viewport });

    test("a member opens a resource and sees times on the space's clock", async ({ page }) => {
      await memberArea(page);
      await openResource(page);
      await expect(page.getByText(/Times are in the space's time zone \(/)).toBeVisible();
      await expectNoSideScroll(page);
    });
  });
}

test("a signed-out visitor is asked to sign in where the booking form would be", async ({ page }) => {
  await openResource(page);
  await expect(page.getByText("Sign in to submit a booking.")).toBeVisible();
});

test("a slot conflict is explained and the chosen times stay", async ({ page }) => {
  await memberArea(page);
  await openResource(page);
  const start = new Date(Date.now() + 3 * 86_400_000); start.setHours(10, 0, 0, 0);
  const end = new Date(start.getTime() + 3_600_000);
  const local = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}T${String(date.getHours()).padStart(2, "0")}:00`;
  await page.getByLabel("Starts").fill(local(start));
  await page.getByLabel("Ends").fill(local(end));
  await failOnce(page, /\/spaces\/[^/]+\/book\/$/, 409, { code: "booking_conflict", detail: "Taken." }, "POST");
  await page.getByRole("button", { name: /^(Submit booking request|Book this slot)$/ }).click();
  await expect(page.getByText("That time now overlaps a confirmed booking.", { exact: false })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByLabel("Starts")).toHaveValue(local(start));
  await expect(page.getByLabel("Ends")).toHaveValue(local(end));
});

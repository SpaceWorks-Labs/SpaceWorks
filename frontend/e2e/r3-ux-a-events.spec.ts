import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, memberApi, memberArea, publishedEvent, registerByApi, unique } from "./r2";
import { VIEWPORTS, expectNoSideScroll, failOnce, space } from "./r3-ux-a";

// UX-A journey: events. Discovery and the event page on phone and desktop; a signed-out visitor who
// presses Register gets the sign-in panel in place (not a dead sentence); a closed event (409) is
// explained; cancelling a registration asks first and says what happens to the place.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function freeEvent(request: Parameters<typeof StaffApi.open>[0], label: string) {
  const staff = await StaffApi.open(request);
  await staff.installModules("events");
  await staff.setFeatures([], ["events.orders"]);
  return publishedEvent(staff, unique(label));
}

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`events on ${label}`, () => {
    test.use({ viewport });

    test("a member finds an event and registers", async ({ page, request }) => {
      const event = await freeEvent(request, "UX-A events");
      await memberArea(page);
      await page.goto(space("events"));
      await page.getByRole("link", { name: new RegExp(event.title) }).first().click();
      await expect(page.getByRole("heading", { name: event.title }).first()).toBeVisible();
      await page.getByRole("button", { name: "Register" }).first().click();
      const submit = page.getByRole("button", { name: "Register" }).last();
      if (await submit.isVisible()) await submit.click();
      await expect(page.getByText("Registration received")).toBeVisible({ timeout: 15_000 });
      await expectNoSideScroll(page);
    });
  });
}

test("a signed-out visitor who presses Register is offered sign-in in place", async ({ page, request }) => {
  const event = await freeEvent(request, "UX-A signed-out");
  await page.goto(space(`events/${event.public_token}`));
  await page.getByRole("button", { name: "Register" }).first().click();
  const submit = page.getByRole("button", { name: "Register" }).last();
  if (await submit.isVisible()) await submit.click();
  await expect(page.getByText("Sign in to register for this event. Your answers stay on this page.")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByLabel("Email", { exact: true }).last()).toBeVisible();
});

test("a registration refused as closed is explained without a raw code", async ({ page, request }) => {
  const event = await freeEvent(request, "UX-A closed");
  await memberArea(page);
  await page.goto(space(`events/${event.public_token}`));
  await failOnce(page, /\/register\/$/, 409, { code: "registration_closed", detail: "closed" }, "POST");
  await page.getByRole("button", { name: "Register" }).first().click();
  const submit = page.getByRole("button", { name: "Register" }).last();
  if (await submit.isVisible()) await submit.click();
  await expect(page.getByText("Registration for this event is closed.")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("registration_closed")).toHaveCount(0);
});

test("cancelling a registration asks first and can be kept", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  const event = await publishedEvent(staff, unique("UX-A cancel"));
  await registerByApi(await memberApi(request), event);
  await memberArea(page, "events");
  await page.getByRole("button", { name: "Cancel registration" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Cancel this registration?" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Keep my place" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("button", { name: "Cancel registration" }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Yes, cancel it" }).click();
  await expect(page.getByRole("button", { name: "Registration cancelled" }).first()).toBeVisible({ timeout: 15_000 });
});

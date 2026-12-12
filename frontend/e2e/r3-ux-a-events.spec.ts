import { expect, test } from "@playwright/test";

import { E2E_PHONE, StaffApi, blockThirdParty, memberApi, memberArea, publishedEvent, registerByApi, unique } from "./r2";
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
      await expect(page.getByRole("heading", { name: event.title, exact: true, level: 1 })).toBeVisible();
      const registrationForm = page.locator("form").filter({ has: page.getByRole("heading", { name: "Register", exact: true, level: 3 }) });
      if (!(await registrationForm.isVisible())) {
        await page.getByRole("button", { name: "Register", exact: true }).click();
      }
      const submit = registrationForm.getByRole("button", { name: "Register", exact: true });
      await submit.click();
      const phone = registrationForm.getByRole("textbox", { name: /^Contact phone/ });
      await expect(phone).toBeVisible();
      await phone.fill(E2E_PHONE);
      const registered = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(`/events/${event.public_token}/register/`)
        && response.request().method() === "POST" && response.status() !== 401);
      await submit.click();
      const response = await registered;
      expect(response.status()).toBe(201);
      expect(await response.json()).toMatchObject({ status: "registered" });
      await expect(page.getByRole("heading", { name: "Registration received", exact: true })).toBeVisible({ timeout: 15_000 });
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
  // The inline form's Register button submits directly; press it once so the only POST is the refused one
  // (a second press would post again for real and replace the notice with the phone fallback).
  const posted = page.waitForRequest(r => r.method() === "POST" && /\/register\/$/.test(r.url()));
  await page.getByRole("button", { name: "Register" }).first().click();
  await posted;
  await expect(page.getByText("Registration for this event is closed.")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("registration_closed")).toHaveCount(0);
});

test("cancelling a registration asks first and can be kept", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  const event = await publishedEvent(staff, unique("UX-A cancel"));
  const registration = await registerByApi(await memberApi(request), event) as { status: string; registration_id: number };
  expect(registration).toMatchObject({ status: "registered", registration_id: expect.any(Number) });
  await memberArea(page, "events");
  const ticket = page.getByRole("link", { name: "Open ticket", exact: true })
    .and(page.locator(`a[href$="/${registration.registration_id}/ticket"]`));
  const card = page.getByRole("region", { name: "Event registrations", exact: true })
    .locator("div.relative").filter({ has: ticket }).filter({ has: page.getByText(event.title, { exact: true }) });
  await expect(card.getByText(event.title, { exact: true })).toBeVisible();
  const cancel = card.getByRole("button", { name: "Cancel registration", exact: true });
  await cancel.click();
  const dialog = page.getByRole("dialog", { name: "Cancel this registration?", exact: true });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Keep my place", exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(card.getByText("Confirmed", { exact: true })).toBeVisible();
  await cancel.click();
  await dialog.getByRole("button", { name: "Yes, cancel it", exact: true }).click();
  await expect(card.getByText("Cancelled", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(cancel).toHaveCount(0);
});

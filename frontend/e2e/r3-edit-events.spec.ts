import { expect, test, type Page } from "@playwright/test";

import { StaffApi, blockThirdParty, isoIn, staffConsole, unique, type EventRow } from "./r2";

// UI-EDIT-B (decision 1121), events: the draft-event edit journey. Destructive edit: deleting a draft confirms first
// and says it cannot be undone; Keep draft leaves it. Refusal and recovery: when sign-ups arrive between opening and
// confirming, the 409 is explained in plain words ("Cancel it instead") and the event is still there. 375px and desktop.

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function draft(staff: StaffApi) {
  await staff.installModules("events");
  const startsAt = isoIn(6 * 24, 0);
  return staff.post<EventRow>(`/admin/makerspaces/${staff.makerspaceId}/events/`, {
    title: unique("UIEB Draft"), description: "UI-EDIT-B e2e.", starts_at: startsAt,
    ends_at: new Date(new Date(startsAt).getTime() + 7_200_000).toISOString(), is_public: true, capacity: 20,
  });
}

async function openSettings(page: Page, id: number) {
  await staffConsole(page, `events?event=${id}&eventTab=settings`);
  const button = page.getByRole("button", { name: "Delete draft…" });
  await expect(button).toBeVisible({ timeout: 15_000 });
  return button;
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test(`deleting a draft confirms, Keep draft keeps it, and Delete removes it (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    const event = await draft(staff);
    await (await openSettings(page, event.id)).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("The draft, its settings and its cover are removed. This cannot be undone.")).toBeVisible();
    await dialog.getByRole("button", { name: "Keep draft" }).click();
    expect((await staff.call("GET", `/admin/events/${event.id}/`, undefined, false)).status).toBe(200);
    await page.getByRole("button", { name: "Delete draft…" }).click();
    const deletion = page.waitForResponse(response => new URL(response.url()).pathname.endsWith(`/admin/events/${event.id}/`)
      && response.request().method() === "DELETE");
    await page.getByRole("dialog").getByRole("button", { name: "Delete draft" }).click();
    expect((await deletion).status()).toBe(204);
    // Event IDs conceal missing and foreign objects with the same response (decision 614).
    await expect.poll(async () => staff.call<{ code: string }>("GET", `/admin/events/${event.id}/`, undefined, false))
      .toMatchObject({ status: 403, body: { code: "permission_denied" } });
    await expect(page.getByRole("dialog")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test("a draft that gained sign-ups is refused in plain words and stays", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const event = await draft(staff);
  await page.route(`**/api/v1/admin/events/${event.id}/`, route => route.request().method() === "DELETE"
    ? route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "Only an empty draft can be deleted.", code: "invalid_transition" }) })
    : route.fallback());
  await (await openSettings(page, event.id)).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete draft" }).click();
  await expect(page.getByText(/can't be deleted\. Cancel it instead\./)).toBeVisible();
  expect((await staff.call("GET", `/admin/events/${event.id}/`, undefined, false)).status).toBe(200);
});

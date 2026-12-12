import { expect, test } from "@playwright/test";

import { StaffApi, blockThirdParty, staffConsole, unique } from "./r2";

// Lane UX-C (decision 1089), journey "sponsors, perks and sponsor money". Happy path: add a sponsor, tick a perk,
// record what it agreed to pay and settle it with a receipt. Refusal: a foreign/vanished tier id answers the one
// canonical 404 and the form shows a clean sentence, never "Not found.". Gate: with charges for donations off, no
// new sponsor money is offered and the reason is given. Desktop and 375x812.

type Sponsor = { id: number; name: string };
type Charge = { id: number; payment_id: number; payment_status: string };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 1280, height: 900 }, { width: 375, height: 812 }]) {
  test(`a sponsor's perk and money, settled with a receipt (${viewport.width}px)`, async ({ page, request }) => {
    await page.setViewportSize(viewport);
    const staff = await StaffApi.open(request);
    await staff.setFeatures(
      ["finance.donations", "finance.sponsors", "charges.enabled", "charges.donations"],
      ["billing.maker_checker", "payments.donations"],
    );
    const name = unique("UXC Sponsor");
    const sponsor = await staff.post<Sponsor>(`/admin/makerspace/${staff.makerspaceId}/sponsors`, { name, show_on_wall: false });
    await staff.post(`/admin/makerspace/${staff.makerspaceId}/sponsors/perks`, { sponsor: sponsor.id, description: "Logo on the banner", due_on: null });

    await staffConsole(page, "donations/sponsors");
    await page.getByText(name).click();
    const drawer = page.getByRole("dialog", { name });
    const perk = drawer.getByRole("checkbox", { name: "Logo on the banner", exact: true });
    await expect(perk).not.toBeChecked();
    await perk.click();
    await expect(perk).toBeChecked();
    await expect(drawer.getByText(/^Done /)).toBeVisible();

    await drawer.getByLabel("Amount").fill("250");
    await drawer.getByRole("region", { name: "Sponsorship money", exact: true }).getByRole("textbox", { name: "For", exact: true }).fill("Prize money");
    const money = drawer.getByRole("region", { name: "Sponsorship money", exact: true });
    await drawer.getByRole("button", { name: "Record as owed" }).click();
    await expect(money.getByText("Owed", { exact: true })).toBeVisible({ timeout: 15_000 });
    await drawer.getByRole("button", { name: "Record payment" }).click();
    const receipt = page.getByRole("dialog", { name: "Record payment" });
    await receipt.getByLabel("Reference").fill(unique("SPN").replace(/\s+/g, "-"));
    await receipt.getByRole("button", { name: "Save receipt" }).click();
    await expect(money.getByText("Paid offline", { exact: true })).toBeVisible({ timeout: 15_000 });
    const charges = await staff.get<Charge[]>(`/admin/makerspace/${staff.makerspaceId}/sponsors/${sponsor.id}/charges`);
    expect(charges[0]?.payment_status).toBe("paid_offline");
  });
}

test("a foreign tier id answers the canonical 404 and the form explains it cleanly", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["finance.donations", "finance.sponsors"]);
  const refused = await staff.call<{ code: string }>("POST", `/admin/makerspace/${staff.makerspaceId}/sponsors`, { name: unique("UXC Foreign"), tier: 2_147_000_000 }, false);
  expect(refused.status).toBe(404);
  expect(refused.body.code).toBe("not_found");

  // The UI path: a tier deleted after the form loaded. Intercept the create to answer exactly what the server does.
  await staffConsole(page, "donations/sponsors");
  await page.route("**/sponsors", route => route.request().method() === "POST"
    ? route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "Not found.", code: "not_found" }) })
    : route.fallback());
  await page.getByRole("button", { name: "Add a sponsor" }).click();
  const form = page.getByRole("dialog", { name: "Add a sponsor" });
  await form.getByRole("textbox", { name: "Name", exact: true }).fill(unique("UXC Gone"));
  await form.getByRole("button", { name: "Add sponsor" }).click();
  await expect(form.getByRole("alert")).toHaveText(/no longer available in this space\. Refresh the page/);
  await expect(form.getByText("Not found.", { exact: true })).toHaveCount(0);
  await expect(form.getByRole("textbox", { name: "Name", exact: true })).not.toHaveValue("");
});

test("with charges for donations off, no new sponsor money is offered and the reason is shown", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["finance.donations", "finance.sponsors"], ["charges.donations"]);
  const name = unique("UXC Free Sponsor");
  await staff.post<Sponsor>(`/admin/makerspace/${staff.makerspaceId}/sponsors`, { name, show_on_wall: false });
  await staffConsole(page, "donations/sponsors");
  await page.getByText(name).click();
  const drawer = page.getByRole("dialog", { name });
  await expect(drawer.getByText(/not recording donation or sponsor money right now/)).toBeVisible();
  await expect(drawer.getByRole("button", { name: "Record as owed" })).toHaveCount(0);
  await staff.setFeatures(["charges.donations"]);
});

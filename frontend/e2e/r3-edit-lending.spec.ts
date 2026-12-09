import { expect, test, type Page } from "@playwright/test";

import { API_URL, SEED, openQueue, openRequestsTab, staffLogin } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, rowsOf, unique } from "./r2";

// UI-EDIT-A 1.0.0 (decisions 1121, 1123): request edits in each state. A pending request offers no due date (the
// workflow refuses it before acceptance); an accepted one offers Set due and Cancel; a request cancelled at another
// desk while the dialog is open answers 409 invalid_transition, which the dialog explains in plain words and turns
// into Close. Runs at 375px and desktop. Needs the seeded dev stack: `./scripts/dev.sh e2e r3-edit-lending`.

type PublicProduct = { id: number; name: string };
type Submitted = { id?: number; public_token: string; status: string };
type Pending = { id: number; requested_for: string };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function submitRequest(request: Parameters<typeof memberApi>[0], label: string): Promise<{ id: number; token: string }> {
  const member = await memberApi(request);
  const staff = await StaffApi.open(request);
  await staff.installModules("presence");
  const catalogue = await request.get(`${API_URL}/api/v1/public/${SEED.slug}/inventory/`);
  const product = rowsOf<PublicProduct>(await catalogue.json()).find(row => row.name === SEED.product);
  expect(product, "seeded product missing from the public catalogue").toBeTruthy();
  const membership = await staff.membershipOf();
  const presence = `/admin/makerspace/${staff.makerspaceId}/presence-sessions`;
  const { active } = await member.get<{ active: boolean }>(`/public/${SEED.slug}/presence-sessions/current`);
  if (!active) {
    await staff.post(`${presence}/check-in`, { account_id: membership.user.id, status: "visiting", duration_minutes: 60 });
  }
  let submitted: Submitted;
  try {
    submitted = await member.post<Submitted>(`/public/${SEED.slug}/requests`, {
      requested_for: label, items: [{ product_id: product!.id, quantity: 1 }],
    });
  } finally {
    if (!active) await staff.post(`${presence}/check-out`, { account_id: membership.user.id });
  }
  const pending = rowsOf(await staff.get<Pending[] | { results: Pending[] }>(`/admin/makerspace/${staff.makerspaceId}/pending-requests?search=${encodeURIComponent(label)}`));
  const row = pending.find(item => item.requested_for === label);
  expect(row, "submitted request is not in the pending queue").toBeTruthy();
  return { id: row!.id, token: submitted.public_token };
}

async function menuOf(page: Page, id: number) {
  const row = page.getByRole("article", { name: `Request #${id}`, exact: true });
  await expect(row).toBeVisible();
  const name = `More actions for request #${id}`;
  await row.getByRole("button", { name, exact: true }).click();
  return row.getByRole("menu", { name, exact: true });
}

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`request edits at ${viewport.width}px`, () => {
    test.use({ viewport });

    test("pending offers no due date; accepted offers Set due and Cancel; a stale cancel says so and offers Close", async ({ page, request }) => {
      test.setTimeout(180_000);
      const label = unique("UIEA lending");
      const { id } = await submitRequest(request, label);
      const staff = await StaffApi.open(request);

      await staffLogin(page);
      await openRequestsTab(page);
      const pendingMenu = await menuOf(page, id);
      await expect(pendingMenu.getByRole("menuitem", { name: "Set due" })).toHaveCount(0);
      await page.keyboard.press("Escape");

      await staff.post(`/admin/requests/${id}/accept`, {});
      await openQueue(page, "accepted");
      const acceptedMenu = await menuOf(page, id);
      await expect(acceptedMenu.getByRole("menuitem", { name: "Set due" })).toBeVisible();
      await acceptedMenu.getByRole("menuitem", { name: "Cancel request" }).click();
      const dialog = page.getByRole("dialog", { name: `Cancel request #${id}?` });
      await expect(dialog).toBeVisible();

      // Another desk cancels it first.
      await staff.post(`/admin/makerspace/${staff.makerspaceId}/requests/${id}/cancel`, { reason: "Other desk" });
      await dialog.getByRole("button", { name: "Cancel request" }).click();
      await expect(dialog.getByText(/already moved on/)).toBeVisible();
      await expect(dialog.getByRole("button", { name: "Cancel request" })).toBeDisabled();
      await dialog.getByRole("button", { name: "Close", exact: true }).click();
      await expect(page.locator("article").filter({ hasText: label })).toHaveCount(0);
      if (viewport.width === 375) {
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
      }
    });
  });
}

test("the workflow refuses a due date on a pending request with a typed 409", async ({ request }) => {
  const { id } = await submitRequest(request, unique("UIEA due"));
  const staff = await StaffApi.open(request);
  const refused = await staff.call<{ code: string }>("POST", `/admin/requests/${id}/return-due`, { return_due_at: new Date(Date.now() + 86_400_000).toISOString() }, false);
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe("invalid_transition");
});

test("a request cancelled while accept is open explains itself instead of a raw transition error", async ({ page, request }) => {
  const label = unique("UIEA stale accept");
  const { id } = await submitRequest(request, label);
  const staff = await StaffApi.open(request);
  await staffLogin(page);
  await openRequestsTab(page);
  const row = page.getByRole("article", { name: `Request #${id}`, exact: true });
  await row.getByRole("button", { name: "Accept", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await staff.post(`/admin/makerspace/${staff.makerspaceId}/requests/${id}/cancel`, { reason: "Withdrawn" });
  await dialog.getByRole("button", { name: /^Accept/ }).click();
  await expect(dialog.getByText(/already moved on/)).toBeVisible();
  await expect(page.getByText("Invalid request transition.")).toHaveCount(0);
});

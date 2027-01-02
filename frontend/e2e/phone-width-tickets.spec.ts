import { expect, test, type Page } from "@playwright/test";

import { blockThirdParty } from "./r2";

// Long texts and file boxes must not push a phone page sideways (screens-05-r2 F9, F12). Only layout is checked here,
// so the API is answered by the test: it needs the frontend alone, no seeded space.
const space = { id: 7, name: "Makers Lab", slug: "lab", public_code: "LAB", location: "", geofence_enabled: false, membership_policy: "open" };
const bootstrap = { makerspace: space, frontend: { type: "central", hostname: "localhost", allowed_origins: [] },
  modules: ["events", "membership", "event_reimbursements", "payments"], features: ["events.orders", "events.paid_registration"], workflows: [], theme: {}, branding: {},
  email_enabled: true, charges_tracked: { loans: true, machines: true, bookings: true, events: true, membership: true, shop: true, donations: true },
  public_api: { publishable_key: "pk_test" } };
const longAddress = "maximiliana.wolfeschlegelsteinhausen@makerspace.example";
const longOption = "Extra large, organic cotton, dark blue";
const event = { public_token: "tok", title: "Workshop", description: "Details", location: "Lab", starts_at: "2030-10-20T10:00:00Z", ends_at: "2030-10-20T12:00:00Z",
  timezone_name: "UTC", capacity: 10, payment_amount: "12.00", currency: "USD", image_url: null, status: "published", series: null,
  effective_registration_cutoff_at: "2030-10-19T10:00:00Z", registration_audience: "accounts", registration_open: true, registration_requires_approval: false,
  availability: "Available", ticket_selection_required: true, ticket_types: [{ id: 1, name: "Standard", amount: "12.00", audience: "public" }], promo_codes_enabled: false, custom_form: null };
const shop = { event_id: 9, orders_enabled: true, currency: "USD", booking_fee_fixed: "0.00", booking_fee_bps: 0, max_tickets_per_order: 10, promo_codes_enabled: false,
  policy: { text: "", overridden: false, terms: null },
  ticket_types: [{ id: 1, name: "Standard", amount: "12.00", audience: "public", pricing_mode: "fixed", min_amount: "0.00", seats_per_ticket: 1, min_quantity: 1,
    per_order_limit: 10, spots_left: 9, sold_out: false, next_tier: null }],
  addons: [{ id: 2, name: "T-shirt", description: "", kind: "merch", amount: "20.00", per_order_limit: 5, sold_out: false,
    variants: [{ id: 3, label: longOption, sold_out: false }] }] };
const order = { id: 5, kind: "tickets", status: "paid", event: 9, series: null, event_title: "Workshop", currency: "USD", subtotal: "12.00", discount_total: "0.00",
  fee_total: "0.00", total: "12.00", created_at: "2026-12-01T10:00:00Z", paid_at: "2026-12-01T10:01:00Z", checkout_url: "", payment_status: "paid_online",
  payment_disputed: false, hold_expires_at: null, lines: [{ id: 1, kind: "ticket", label: "Standard", quantity: 1, unit_amount: "12.00", line_total: "12.00" }],
  seats: [{ id: 1, event_id: 9, ticket_type_id: 1, status: "unclaimed", attendee_email: longAddress, registration_id: null, invited_at: null, claimed_at: null }] };
const line = { line_uuid: "a", category: "rail", vendor: "State bus", description: "Trip", traveller: "Asha", expense_date: "2026-11-20", original_amount_minor: 45000,
  original_currency: "INR", fx_rate: "1", rate_date: "", rate_source: "receipt", source_note: "", route: {}, receipt: null };
const reimbursement = { available: true, timezone_name: "Asia/Kolkata", allowed_actions: [], request_context: null, request: null,
  programme: { initialized: true, enabled: true, currency: "INR", allowed_categories: ["rail", "air"] },
  award: { id: 1, uuid: "w", version: 1, state: "accepted", amount_minor: 90000, currency: "INR", award_revision: 1 },
  claim: { id: 9, uuid: "c", version: 4, state: "draft", display_state: "draft", current_revision: 1, effective_due_at: "2030-12-20T00:00:00Z", info_due_at: null,
    appeal_due_at: null, appeal_used: false, payout: null, allowed_actions: ["edit", "submit"], decisions: [], draft: { lines: [line] } } };
const person = { id: 19, username: "asha", kind: "person", email: "asha@example.com", role: "requester", makerspaces: [], staff_roles: [], is_superuser: false };
const token = `x.${Buffer.from(JSON.stringify({ user_id: 19 })).toString("base64")}.y`;

const answers: [RegExp, unknown][] = [
  [/\/bootstrap$/, bootstrap], [/\/auth\/refresh$/, { access: token }], [/\/auth\/me$/, person], [/\/memberships\/me$/, { memberships: [] }],
  [/\/public\/lab\/events\/tok\/tickets\/$/, shop], [/\/public\/lab\/events\/tok\/$/, event],
  [/\/orders\/5\/$/, order], [/\/events\/9\/reimbursement\/$/, reimbursement],
];

async function open(page: Page, path: string) {
  await blockThirdParty(page);
  await page.route(url => url.pathname.startsWith("/api/"), route => {
    const found = answers.find(([pattern]) => pattern.test(new URL(route.request().url()).pathname));
    const headers = { "access-control-allow-origin": route.request().headers().origin ?? "http://localhost",
      "access-control-allow-credentials": "true", "access-control-allow-headers": route.request().headers()["access-control-request-headers"] ?? "*",
      "access-control-allow-methods": "GET,POST,OPTIONS" };
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    return route.fulfill({ status: found ? 200 : 404, headers, json: found ? found[1] : { detail: "Not found." } });
  });
  await page.goto(path);
}
const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

for (const width of [375, 320]) {
  test.describe(`${width} px`, () => {
    test.use({ viewport: { width, height: 812 } });

    test("the expense form stays inside the page", async ({ page }) => {
      await open(page, "/m/lab/member/events/9/reimbursement/claim");
      await expect(page.getByLabel("Vendor")).toBeVisible({ timeout: 30_000 });
      expect(await sideways(page)).toBeLessThanOrEqual(0);
    });

    test("a long add-on option stays inside the shop", async ({ page }) => {
      await open(page, "/m/lab/events/tok");
      const book = page.getByRole("button", { name: /Tickets|Get tickets|Register|Buy/ }).first();
      const option = page.getByRole("combobox", { name: /^Option/ });
      await expect(option.or(book).first()).toBeVisible({ timeout: 30_000 });
      if (!await option.isVisible()) await book.click();
      await option.selectOption({ label: longOption });
      await option.scrollIntoViewIfNeeded();
      expect(await sideways(page)).toBeLessThanOrEqual(0);
      const box = await option.boundingBox();
      expect(box!.x + box!.width).toBeLessThanOrEqual(width);
    });

    test("a long address stays inside the order", async ({ page }) => {
      await open(page, "/m/lab/member/orders/5");
      await expect(page.getByText(longAddress).first()).toBeVisible({ timeout: 30_000 });
      expect(await sideways(page)).toBeLessThanOrEqual(0);
    });
  });
}

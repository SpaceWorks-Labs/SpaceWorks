import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TenantProvider } from "../../lib/tenant";
import { MemberEventTicketPage } from "./MemberEventTicketPage";

// DEFECTS-UXA B3: the member ticket carries `ticket_type_id`, so "Change ticket type" never offers the type already
// held (the server refuses that with `type_change_not_allowed`).
const mocks = vi.hoisted(() => ({ request: vi.fn(), tenant: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  memberRequest: mocks.request, tenantPublicRequest: mocks.tenant, getAccessToken: () => "session" }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: { makerspace: { id: 7 } } }) }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => null }));

const future = new Date(Date.now() + 7 * 86400000).toISOString();
const ticket = { registration_id: 4, status: "registered", ticket_png_available: false, ticket_type_id: 1, transfer: "allowed",
  event: { status: "published", title: "Workshop", description: "", starts_at: future, ends_at: future, location: "Lab",
    public_token: "public-token", timezone_name: "UTC" } };
const type = (id: number, name: string) => ({ id, name, amount: "10.00", audience: "public", pricing_mode: "fixed", min_amount: "0",
  seats_per_ticket: 1, min_quantity: 1, per_order_limit: 4, spots_left: 5, sold_out: false, next_tier: null });
const shop = { event_id: 5, orders_enabled: true, currency: "inr", addons: [], booking_fee_fixed: "0", booking_fee_bps: 0,
  max_tickets_per_order: 4, promo_codes_enabled: false, policy: { text: "", overridden: false, terms: null },
  ticket_types: [type(1, "General"), type(3, "Supporter")] };

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/events/4/ticket"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/events/:registrationId/ticket" element={<MemberEventTicketPage />} />
  </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.tenant.mockResolvedValue(shop);
});

describe("member ticket: change ticket type (B3)", () => {
  it("offers every other open type but never the one the member holds", async () => {
    mocks.request.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { id: 19 }
      : path.endsWith("/ticket/") ? ticket : path.endsWith("/change-type/") ? { status: "available" } : []));
    show();
    const select = await screen.findByLabelText("New ticket type") as HTMLSelectElement;
    const labels = Array.from(select.options).map(option => option.textContent ?? "");
    expect(labels.some(label => label.startsWith("Supporter"))).toBe(true);
    expect(labels.some(label => label.startsWith("General"))).toBe(false);
  });

  it("hides the card when the held type is the only one on sale", async () => {
    mocks.tenant.mockResolvedValue({ ...shop, ticket_types: [type(1, "General")] });
    mocks.request.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { id: 19 }
      : path.endsWith("/ticket/") ? ticket : path.endsWith("/change-type/") ? { status: "available" } : []));
    show();
    expect(await screen.findByRole("heading", { name: "Workshop" })).toBeVisible();
    expect(await screen.findByRole("heading", { name: "Transfer this ticket" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Change ticket type" })).toBeNull();
  });
});

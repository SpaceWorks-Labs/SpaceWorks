import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { PublicEventDetailPage } from "./PublicEventDetailPage";
import { TenantProvider } from "../../lib/tenant";
import { StructuredApiError } from "../../lib/api";

// A phone: the action card collapses into the fixed bottom bar whose button opens the sheet.
Object.defineProperty(window, "matchMedia", { configurable: true, value: (query: string) => ({ matches: false, media: query,
  addEventListener: () => undefined, removeEventListener: () => undefined }) });

const { tenantPublicRequest, memberRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  tenantPublicRequest, tenantMemberRequest: tenantPublicRequest, memberRequest,
  bootstrapTenant: async () => ({ makerspace: { id: 1, name: "Lab" }, branding: {}, theme: {}, modules: ["events"], features: [] }) }));

const event = {
  public_token: "token", title: "Members' welding night", description: "", starts_at: "2099-11-01T10:00:00Z",
  ends_at: "2099-11-01T12:00:00Z", location: "Lab", capacity: 5, payment_amount: "0.00", currency: "inr",
  availability: "Available", registration_requires_approval: false, registration_open: true,
  registration_audience: "members", custom_form: null, image_url: null, status: "published", series: null, tags: [],
  category: null, ticket_types: [], promo_codes_enabled: false,
};

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, throwOnError: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/events/token"]}><TenantProvider>
    <Routes><Route path="/m/:slug/events/:publicToken" element={<PublicEventDetailPage />} /></Routes>
  </TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  tenantPublicRequest.mockReset().mockResolvedValue(event);
  memberRequest.mockReset();
});

// persona-fx-events-r2 F5: the phone bar says what the sheet offers, not a Register the sheet does not have.
it("offers Become a member, not Register, on a members-only event for a signed-out visitor", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in" }));
  show();
  const bar = await screen.findByRole("button", { name: "Become a member" });
  expect(bar).not.toHaveAttribute("aria-disabled");
  expect(screen.queryByRole("button", { name: "Register" })).toBeNull();
});

it("keeps Register for an active member of the space", async () => {
  memberRequest.mockResolvedValue({ memberships: [{ makerspace: { slug: "lab" }, membership_status: "active" }] });
  show();
  expect(await screen.findByRole("button", { name: "Register" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Become a member" })).toBeNull();
});

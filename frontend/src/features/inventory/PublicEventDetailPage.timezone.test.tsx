import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PublicEventDetailPage } from "./PublicEventDetailPage";
import { TenantProvider } from "../../lib/tenant";
import { formatEventDateTime } from "../events/formatEventDateTime";

// The revamp's action card is a phone sheet below 768px; these tests drive the inline tablet/desktop card.
Object.defineProperty(window, "matchMedia", { configurable: true, value: (query: string) => ({ matches: true, media: query,
  addEventListener: () => undefined, removeEventListener: () => undefined }) });

const { tenantPublicRequest, tenantPublicRequestBlob } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn(), tenantPublicRequestBlob: vi.fn() }));
// The registration card waits for the space's features before choosing ordinary or programme entry.
// The live price preview posts its own quote; these tests script the registration requests in order.
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest, tenantMemberRequest: tenantPublicRequest, tenantPublicRequestBlob,
  bootstrapTenant: async () => ({ makerspace: { id: 1, name: "Lab" }, branding: {}, theme: {}, modules: [], features: [] }) }));

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, throwOnError: false, experimental_prefetchInRender: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/events/token"]}><TenantProvider><Link to="/m/lab/events/next">Next event</Link><Routes><Route path="/m/:slug/events/:publicToken" element={<PublicEventDetailPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  return client;
}
beforeEach(() => { tenantPublicRequest.mockReset(); tenantPublicRequestBlob.mockReset(); });
const event = {
  public_token: "token", title: "Wood workshop", description: "Learn to carve", starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T12:00:00Z", location: "Lab", capacity: 5,
  payment_amount: "25.00", currency: "inr", availability: "Available", registration_requires_approval: false, registration_open: true,
  registration_audience: "invite", custom_form: null, image_url: null, status: "published", series: null, tags: ["wood"], category: { id: 1, name: "Workshops", slug: "workshops" },
  ticket_types: [{ id: 3, name: "Public", amount: "25.00", audience: "public", spots_left: 5 }], promo_codes_enabled: true,
};

// UIUX-AUDIT-1.0.0 (UX-A, decision 627): the event's time is shown on the event's own clock, not the device's.
describe("public event time zone", () => {
  it("shows the start and end in the event's time zone", async () => {
    tenantPublicRequest.mockResolvedValue({ ...event, timezone_name: "Asia/Kolkata" });
    show();
    await screen.findByRole("heading", { name: event.title });
    // The venue clock, labelled with its zone so a remote reader does not take it for their own time.
    const zoned = (value: string) => formatEventDateTime(value, "Asia/Kolkata");
    expect(zoned(event.starts_at)).toMatch(/3:30|15:30/); // 10:00 UTC is 15:30 in Kolkata
    expect(zoned(event.starts_at)).toMatch(/GMT\+5:30|IST/);
    expect(screen.getAllByText(zoned(event.starts_at)).length).toBeGreaterThan(0);
    expect(screen.getByText(`Until ${zoned(event.ends_at)}`)).toBeVisible();
  });

  it("keeps the date chip on the same local day as the event schedule", async () => {
    const starts = "2026-11-01T01:30:00Z";
    const timeZone = "America/Los_Angeles";
    tenantPublicRequest.mockResolvedValue({ ...event, starts_at: starts, timezone_name: timeZone });
    show();
    const label = new Intl.DateTimeFormat(navigator.language, { dateStyle: "long", timeZone }).format(new Date(starts));
    const chip = await screen.findByLabelText(label);
    expect(within(chip).getByText("31")).toBeVisible();
    expect(chip).toHaveAttribute("datetime", starts);
  });
});

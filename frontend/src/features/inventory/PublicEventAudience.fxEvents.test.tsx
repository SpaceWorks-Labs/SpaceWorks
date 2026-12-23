import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import type { PublicEventDetail } from "../events/eventTicketTypes";
import { EventRegistrationEntry } from "./EventRegistrationEntry";
import { PublicEventCard, eventActionLabel, eventAudienceChip } from "./PublicEventCard";

// persona-fx-events F2 (decision 2141: no waitlist promise on orderable sold-out events) and
// F15 (decision 2150: an audience chip, and "Become a member" instead of a Register that refuses).

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), memberRequest,
  bootstrapTenant: async () => ({ makerspace: { id: 1, name: "Lab", slug: "lab" }, branding: {}, theme: {}, modules: ["events"], features: [] }) }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));

const base = {
  public_token: "token", title: "Wood workshop", description: "", starts_at: "2027-11-01T10:00:00Z", ends_at: "2027-11-01T12:00:00Z",
  location: "", capacity: 5, payment_amount: "0", currency: "inr", availability: "Available", registration_requires_approval: false,
  registration_open: true, registration_audience: "accounts", custom_form: null, image_url: null, status: "published", series: null,
  ticket_types: [], promo_codes_enabled: false,
} as unknown as PublicEventDetail;
const event = (overrides: Partial<PublicEventDetail>) => ({ ...base, ...overrides }) as PublicEventDetail;

function show(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/events/token"]}><TenantProvider><Routes>
    <Route path="/m/:slug/events/:publicToken" element={ui} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { memberRequest.mockReset(); });

describe("sold-out ticket-order events (F2)", () => {
  it("label an orderable full event Sold out and keep the waitlist for plain registration", () => {
    const full = event({ availability: "Full" });
    expect(eventActionLabel(full, true)).toBe("Sold out");
    expect(eventActionLabel(full, false)).toBe("Join waitlist");
    expect(eventActionLabel(event({ availability: "Full", registration_audience: "invite" }), true)).toBe("Join waitlist");
  });

  it("render no Join waitlist text on an orderable full event card", () => {
    show(<PublicEventCard event={event({ availability: "Full" })} href="/m/lab/events/token" timeZone="UTC" calendarPending={false} onCalendar={() => undefined} ordersEnabled />);
    expect(screen.getByRole("link", { name: "Sold out" })).toBeVisible();
    expect(screen.queryByText("Join waitlist")).toBeNull();
  });
});

describe("audience chip and members-only entry (F15)", () => {
  it("names who may register on the card", () => {
    expect(eventAudienceChip(event({ registration_audience: "members" }))).toBe("Members only");
    expect(eventAudienceChip(event({ registration_audience: "accounts" }))).toBe("Free account needed");
    expect(eventAudienceChip(event({ registration_audience: "invite" }))).toBeUndefined();
    show(<PublicEventCard event={event({ registration_audience: "members" })} href="/m/lab/events/token" timeZone="UTC" calendarPending={false} onCalendar={() => undefined} />);
    expect(screen.getByText("Members only")).toBeVisible();
  });

  it("offers a signed-out visitor Become a member instead of Register", async () => {
    memberRequest.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in." }));
    show(<EventRegistrationEntry event={event({ registration_audience: "members" })} makerspaceSlug="lab" organisation="Lab" />);
    expect(await screen.findByRole("link", { name: "Become a member" })).toHaveAttribute("href", expect.stringContaining("member"));
    expect(screen.queryByRole("button", { name: "Register" })).toBeNull();
  });

  it("offers a signed-in non-member Become a member", async () => {
    memberRequest.mockResolvedValue({ memberships: [{ makerspace: { slug: "other" }, membership_status: "active" }] });
    show(<EventRegistrationEntry event={event({ registration_audience: "members" })} makerspaceSlug="lab" organisation="Lab" />);
    expect(await screen.findByText("This event is for members of Lab.")).toBeVisible();
  });

  it("keeps Register for an active member and never checks membership for an accounts event", async () => {
    memberRequest.mockResolvedValue({ memberships: [{ makerspace: { slug: "lab" }, membership_status: "active" }] });
    show(<EventRegistrationEntry event={event({ registration_audience: "members" })} makerspaceSlug="lab" organisation="Lab" />);
    expect(await screen.findByRole("button", { name: "Register" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Become a member" })).toBeNull();
  });

  it("does not ask about membership for an accounts event", () => {
    show(<EventRegistrationEntry event={event({ registration_audience: "accounts" })} makerspaceSlug="lab" organisation="Lab" />);
    expect(screen.getByRole("button", { name: "Register" })).toBeVisible();
    expect(memberRequest).not.toHaveBeenCalledWith("/memberships/me");
  });
});

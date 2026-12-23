import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PublicEventsPage } from "./PublicEventsPage";
import { TenantProvider } from "../../lib/tenant";

const { tenantPublicRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({
  ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest,
}));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));

function event(title: string, amount: string, approval = false) {
  return {
    public_token: title, title, description: "", starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T12:00:00Z",
    location: "Lab", capacity: 5, availability: "Available", payment_amount: amount, currency: "inr",
    registration_requires_approval: approval, registration_open: true, effective_registration_cutoff_at: null,
    image_url: null, status: "published", custom_form: null, series: null,
  };
}

function PreviousLocation() {
  const navigate = useNavigate();
  return <button type="button" onClick={() => navigate(-1)}>Previous URL</button>;
}

function show(url = "/m/lab/events") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}><TenantProvider><PreviousLocation /><Routes><Route path="/m/:slug/events" element={<PublicEventsPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { tenantPublicRequest.mockReset(); });

describe("public event prices", () => {
  it("excludes unavailable member-only tickets from the free-events filter", async () => {
    tenantPublicRequest.mockResolvedValue([
      { ...event("Members only", "0"), ticket_types: [], ticket_selection_required: true },
      event("Free public workshop", "0"),
    ]);
    show();
    await screen.findByText("Members only", { selector: ".title-section" });
    fireEvent.change(screen.getByLabelText("Filter"), { target: { value: "free" } });
    expect(screen.queryByText("Members only", { selector: ".title-section" })).toBeNull();
    expect(screen.getByText("Free public workshop", { selector: ".title-section" })).toBeVisible();
  });

  it("shows paid and free prices before opening registration", async () => {
    tenantPublicRequest.mockResolvedValue([event("Paid", "125.50"), event("Free class", "0.00")]);
    show();
    expect(await screen.findByText("₹125.50")).toBeVisible();
    expect(screen.getByText("Free")).toBeVisible();
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("keeps the price visible beside an approval application form", async () => {
    tenantPublicRequest.mockResolvedValue([event("Reviewed", "80.00", true)]);
    show();
    await screen.findByText("₹80.00");
    expect(screen.getByRole("link", { name: "Apply" })).toHaveAttribute("href", "/m/lab/events/Reviewed");
    expect(screen.getByText("₹80.00")).toBeVisible();
  });
  it("filters by tenant category and tag and links each event detail", async () => {
    const wood = { ...event("Wood", "0"), category: { id: 1, name: "Workshops", slug: "workshops" }, tags: ["wood"] };
    const social = { ...event("Social", "0"), category: { id: 2, name: "Meetups", slug: "meetups" }, tags: ["community"] };
    tenantPublicRequest.mockResolvedValue([wood, social]);
    show();
    await screen.findByText("Wood", { selector: ".title-section" });
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "workshops" } });
    expect(screen.queryByText("Social", { selector: ".title-section" })).toBeNull();
    expect(screen.getByText("Wood", { selector: ".title-section" }).closest("a")).toHaveAttribute("href", "/m/lab/events/Wood");
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "community" } });
    expect(screen.queryByText("Wood", { selector: ".title-section" })).toBeNull();
    expect(screen.getByText("Social", { selector: ".title-section" })).toBeVisible();
  });

  it("restores category and tag from the URL and on Back", async () => {
    tenantPublicRequest.mockResolvedValue([
      { ...event("Wood", "0"), category: { id: 1, name: "Workshops", slug: "workshops" }, tags: ["wood"] },
      { ...event("Social", "0"), category: { id: 2, name: "Meetups", slug: "meetups" }, tags: ["community"] },
    ]);
    show("/m/lab/events?category=workshops&tag=wood");
    await screen.findByRole("heading", { name: "Wood" });
    expect(screen.getByLabelText("Category")).toHaveValue("workshops");
    expect(screen.getByLabelText("Tag")).toHaveValue("wood");
    expect(screen.getByText("1 matching event")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Tag"), { target: { value: "community" } });
    expect(screen.getByText("0 matching events")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Previous URL" }));
    expect(screen.getByLabelText("Tag")).toHaveValue("wood");
    expect(screen.getByRole("heading", { name: "Wood" })).toBeVisible();
  });

  it("uses the event zone for its date chip, times, and registration cutoff", async () => {
    const starts = "2026-11-01T01:30:00Z", ends = "2026-11-01T03:30:00Z", cutoff = "2026-10-31T02:30:00Z";
    const zone = "America/Los_Angeles";
    // Times read on the event's clock and carry the zone name, so a reader elsewhere does not take them for local time.
    const local = new Intl.DateTimeFormat(navigator.language, { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: zone, timeZoneName: "short" });
    const date = new Intl.DateTimeFormat(navigator.language, { dateStyle: "long", timeZone: zone });
    tenantPublicRequest.mockResolvedValue([{ ...event("Evening workshop", "0"), timezone_name: zone, capacity: 25000,
      starts_at: starts, ends_at: ends, registration_open: false, effective_registration_cutoff_at: cutoff }]);
    show();
    expect(await screen.findByLabelText(date.format(new Date(starts)))).toHaveTextContent("31");
    expect(screen.getByText(`${local.format(new Date(starts))} – ${local.format(new Date(ends))}`)).toBeVisible();
    expect(screen.getByText(`Registration closed · ${local.format(new Date(cutoff))}`)).toBeVisible();
    expect(screen.getByText(new Intl.NumberFormat(navigator.language).format(25000))).toBeVisible();
  });

  it("shows each event's cover, description, status, capacity and closing time", async () => {
    tenantPublicRequest.mockResolvedValue([
      { ...event("Laser basics", "0"), description: "Learn to cut acrylic.", image_url: "https://img.test/laser.png" },
      { ...event("Closed class", "0"), capacity: null, registration_open: false, effective_registration_cutoff_at: "2026-10-30T10:00:00Z" },
    ]);
    show();
    await screen.findByText("Laser basics", { selector: ".title-section" });
    expect(document.querySelector('img[src="https://img.test/laser.png"]')).not.toBeNull();
    expect(screen.getByText("Learn to cut acrylic.")).toBeVisible();
    expect(screen.getAllByText("Published")).toHaveLength(2);
    expect(screen.getByText("5")).toBeVisible();
    expect(screen.getByText("Unlimited")).toBeVisible();
    expect(screen.getByText(/^Registration closed · /)).toBeVisible();
    expect(screen.getByRole("link", { name: "View event" })).toHaveAttribute("href", "/m/lab/events/Closed class");
  });

});

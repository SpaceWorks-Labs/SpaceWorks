import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PublicEventsPage } from "../inventory/PublicEventsPage";
import { PublicBookingsPage } from "../bookings/PublicBookingsPage";
import { TenantProvider } from "../../lib/tenant";
import { expectNoA11yViolations } from "../../test/axe";
import { wokuOff, wokuOn, wokus } from "../../test/woku";

const { request, state } = vi.hoisted(() => ({ request: vi.fn(), state: { timeZone: "" } }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest: request }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: state.timeZone ? { makerspace: { timezone: state.timeZone }, branding: {}, theme: {}, modules: [], features: [] } : undefined }) }));
vi.mock("../shop/useShopSpace", () => ({ useMemberSession: () => ["authenticated", vi.fn()] }));
vi.mock("../bookings/PublicBookingForm", () => ({ PublicBookingForm: () => <h3>Booking form</h3> }));
vi.mock("../../components/layouts/useLayoutMedia", () => ({ useLayoutMedia: () => true }));

function Location() {
  const location = useLocation(); const navigate = useNavigate();
  return <><output>{location.search}</output><output data-testid="discovery-hash">{location.hash}</output><button onClick={() => navigate(-1)}>Back</button></>;
}
function show(path: string, previous?: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={previous ? [previous, path] : [path]}><TenantProvider><Routes>
      <Route path="/m/:slug/events" element={<PublicEventsPage />} />
      <Route path="/m/:slug/bookings" element={<PublicBookingsPage />} />
    </Routes><Location /></TenantProvider></MemoryRouter>
  </QueryClientProvider>) };
}
// Bookable spaces are a DRF page (publicBookingsApi collects every page): the paged envelope, not a bare array.
function page(results: unknown[]) {
  return { count: results.length, next: null, previous: null, results };
}
function event(title: string, amount = "0.00", month = "11") {
  return { public_token: title, title, description: "Workshop", location: "Lab", starts_at: `2026-${month}-01T10:00:00`, ends_at: `2026-${month}-01T12:00:00`,
    payment_amount: amount, currency: "inr", availability: "Available", capacity: 8, registration_open: true,
    registration_requires_approval: false, status: "published", custom_form: null, series: null, image_url: null };
}
function space(name: string, kind = "bench", published = true, names = false) {
  return { public_token: name, name, description: "Bookable workspace", location: "Lab", kind, capacity: 8, approval_mode: "approve",
    custom_form: null, image_url: "", show_public_availability: published, show_public_booker_names: names };
}
beforeEach(() => { state.timeZone = ""; request.mockReset(); vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-10-11T00:00:00Z")); });
afterEach(() => { vi.restoreAllMocks(); wokuOff(); });

it("restores event search/free/month filters from a deep link and renders the month calendar", async () => {
  request.mockResolvedValue([event("Woodwork"), event("Woodwork paid", "25"), event("Electronics"), event("Woodwork December", "0", "12")]);
  const view = show("/m/lab/events?q=wood&filter=free&view=calendar&month=2026-11");
  expect(await screen.findByText("Woodwork", { selector: ".title-section" })).toBeVisible();
  expect(screen.queryByText("Woodwork paid", { selector: ".title-section" })).toBeNull();
  expect(screen.queryByText("Woodwork December", { selector: ".title-section" })).toBeNull();
  expect(screen.getByRole("searchbox", { name: "Search events" })).toHaveValue("wood");
  expect(screen.getByRole("table")).toHaveAccessibleName(/Upcoming public events/);
  const eventLink = within(screen.getByRole("table")).getByRole("link", { name: "Woodwork" });
  expect(eventLink).toHaveAttribute("href", "/m/lab/events?q=wood&filter=free&view=calendar&month=2026-11#event-Woodwork");
  expect(document.querySelector("#event-Woodwork")).toHaveAttribute("tabindex", "-1");
  await expectNoA11yViolations(view.container);
});

it("replaces the history entry for search and month edits and preserves Back to the prior page", async () => {
  wokuOn();
  request.mockResolvedValue([event("Woodwork"), event("Electronics")]);
  show("/m/lab/events", "/m/lab/events?q=wood");
  await screen.findByText("Woodwork", { selector: ".title-section" });
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "no" } });
  fireEvent.change(search, { target: { value: "no-match" } });
  fireEvent.change(screen.getByLabelText("Month"), { target: { value: "2026-12" } });
  expect(screen.getByText("No matching events. Try another search, filter or month.")).toBeVisible();
  expect(wokus()).toEqual(["lost-page"]);
  expect(screen.getByText("?q=no-match&month=2026-12")).toBeVisible();
  fireEvent.click(screen.getByText("Back"));
  expect(screen.getByText("?q=wood")).toBeVisible();
  expect(screen.getByText("Woodwork", { selector: ".title-section" })).toBeVisible();
});

it("filters bookable spaces by name and kind and opens the resource page to book", async () => {
  request.mockResolvedValue(page([space("Bench A"), space("Meeting A", "meeting")]));
  show("/m/lab/bookings?q=a&filter=meeting");
  expect(await screen.findByText("Meeting A", { selector: ".title-section" })).toBeVisible();
  expect(screen.queryByText("Bench A", { selector: ".title-section" })).toBeNull();
  // screens-07 F5: one page per resource, with its rules; the filtered list stays one step back.
  fireEvent.click(screen.getByText("Choose a time"));
  expect(screen.queryByText("Meeting A", { selector: ".title-section" })).toBeNull();
  fireEvent.click(screen.getByText("Back"));
  expect(screen.getByText("?q=a&filter=meeting")).toBeVisible();
  expect(await screen.findByText("Meeting A", { selector: ".title-section" })).toBeVisible();
});

it("shows busy intervals without exposing disabled booker names or promising availability", async () => {
  request.mockImplementation(async (_slug, path) => path.includes("availability") ? { availability: [{ starts_at: "2026-11-02T10:00:00", ends_at: "2026-11-02T12:00:00", booker_name: "Private person" }] } : page([space("Bench A")]));
  const view = show("/m/lab/bookings?view=calendar&month=2026-11");
  expect(await screen.findByRole("table")).toHaveAccessibleName(/Bench A published bookings/);
  expect(screen.getByText(/Booked/)).toBeVisible();
  expect(screen.queryByText(/Private person/)).toBeNull();
  expect(screen.getByText(/Empty dates do not guarantee/)).toBeVisible();
  await expectNoA11yViolations(view.container);
});

it("does not query hidden availability, and explains the publication policy", async () => {
  request.mockResolvedValue(page([space("Private calendar", "bench", false)]));
  show("/m/lab/bookings?view=calendar&month=2026-11");
  expect(await screen.findByText(/Availability is not published/)).toBeVisible();
  expect(request.mock.calls.some(([, path]) => path.includes("availability"))).toBe(false);
  expect(screen.queryByRole("table")).toBeNull();
});

it("filters event months using the makerspace timezone from bootstrap", async () => {
  state.timeZone = "Asia/Kolkata";
  request.mockResolvedValue([{ ...event("Midnight workshop"), starts_at: "2026-10-31T20:00:00Z", ends_at: "2026-10-31T21:00:00Z" }]);
  show("/m/lab/events?view=calendar&month=2026-11");
  expect(await screen.findByText("Midnight workshop", { selector: ".title-section" })).toBeVisible();
  expect(screen.getByRole("table")).toHaveAccessibleName(/Asia\/Kolkata/);
});

it.each(["events", "bookings"])("shows a %s refresh error without claiming there are no matches", async (surface) => {
  request.mockResolvedValue(surface === "events" ? [event("Workshop")] : page([space("Bench A")]));
  const view = show(`/m/lab/${surface}`);
  await screen.findByText(surface === "events" ? "Workshop" : "Bench A", { selector: ".title-section" });
  const { StructuredApiError } = await import("../../lib/api");
  request.mockRejectedValue(new StructuredApiError(404, { detail: "inventory is turned off for this makerspace.", code: "module_disabled", module: "public_inventory" }));
  await act(async () => { await view.client.invalidateQueries(); });
  // A typed module_disabled 404 means the module is off: the page says so (and offers no retry).
  await waitFor(() => expect(screen.getByText(`${surface === "events" ? "Events" : "Bookings"} aren't turned on at this makerspace.`)).toBeVisible());
  expect(screen.queryByText(/No matching/)).toBeNull();
  expect(screen.queryByText(surface === "events" ? "Workshop" : "Bench A", { selector: ".title-section" })).toBeNull();
});

it("routes an event link from the calendar without dropping the active filters", async () => {
  request.mockResolvedValue([event("Woodwork")]);
  show("/m/lab/events?q=wood&view=calendar&month=2026-11");
  const calendar = await screen.findByRole("table");
  fireEvent.click(within(calendar).getByRole("link", { name: "Woodwork" }));
  expect(screen.getByTestId("discovery-hash")).toHaveTextContent("#event-Woodwork");
  expect(screen.getByText("?q=wood&view=calendar&month=2026-11")).toBeVisible();
  expect(screen.getByRole("table")).toBeInTheDocument();
});

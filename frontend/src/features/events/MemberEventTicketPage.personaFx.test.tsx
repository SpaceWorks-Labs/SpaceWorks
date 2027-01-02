// persona-fx-public F3/F4: an account-only guest (no membership) cancels and sees the check-in QR on the ticket page itself,
// and finds certificates on the event history page.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TenantProvider } from "../../lib/tenant";
import { MemberEventTicketPage } from "./MemberEventTicketPage";
import { MemberEventHistoryPage } from "./MemberEventHistoryPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn(), staff: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  memberRequest: mocks.request, memberRequestBlob: mocks.blob, staffRequest: mocks.staff, getAccessToken: () => "session",
}));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: { makerspace: { id: 7, name: "Lab" } } }) }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in</p> }));
vi.mock("./eventPresentation/PhotoChoice", () => ({ PhotoChoice: () => null }));

const future = new Date(Date.now() + 7 * 86400000).toISOString();
const ticket = (over: object = {}) => ({ registration_id: 4, status: "registered", ticket_png_available: true, attended_at: null,
  can_cancel: true, cancellation_cutoff_at: future,
  event: { id: 9, status: "published", title: "Wood workshop", description: "", starts_at: future, ends_at: future, location: "Lab", public_token: "pt", timezone_name: "UTC" }, ...over });

function show(path: string, element: React.ReactNode, route: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><TenantProvider><Routes>
    <Route path={route} element={element} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}
const showTicket = () => show("/m/lab/member/events/4/ticket", <MemberEventTicketPage />, "/m/:slug/member/events/:registrationId/ticket");

let read: () => unknown;
beforeEach(() => {
  vi.clearAllMocks();
  read = () => ticket();
  URL.createObjectURL = vi.fn(() => "blob:qr");
  URL.revokeObjectURL = vi.fn();
  mocks.blob.mockResolvedValue(new Blob(["<svg/>"], { type: "image/svg+xml" }));
  mocks.request.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { id: 19 } : path.endsWith("/ticket/") ? read() : {}));
});

describe("account-only event guest", () => {
  it("cancels from the ticket page and sees the cutoff", async () => {
    showTicket();
    expect(await screen.findByRole("button", { name: "Cancel registration" })).toBeEnabled();
    expect(screen.getByText(/^Cancel before /).closest("time")).toHaveAttribute("dateTime", future);
  });

  it("is told plainly when the cancellation deadline has passed", async () => {
    read = () => ticket({ can_cancel: false });
    showTicket();
    expect(await screen.findByText("The cancellation deadline has passed. Contact staff.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel registration" })).toBeNull();
  });

  it("shows the check-in QR inline, named after the event", async () => {
    showTicket();
    const qr = await screen.findByRole("img", { name: "Check-in QR code for Wood workshop" });
    expect(qr).toHaveAttribute("src", "blob:qr");
    expect(mocks.blob).toHaveBeenCalledWith("/member/makerspaces/7/event-registrations/4/qr");
  });

  it("does not fetch a QR for a place that is not confirmed", async () => {
    read = () => ticket({ status: "pending_approval", ticket_png_available: false });
    showTicket();
    expect(await screen.findByText("Your check-in code appears once the makerspace confirms your place.")).toBeInTheDocument();
    expect(mocks.blob).not.toHaveBeenCalled();
  });

  it("lists certificates on the event history page", async () => {
    mocks.request.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { id: 19 }
      : path.includes("certificates") ? [] : { counts: { registered: 0, attended: 0, cancelled: 0, speaking: 0 }, registrations: { results: [], count: 0 }, speaking: { results: [], count: 0 } }));
    show("/m/lab/member/events/history", <MemberEventHistoryPage />, "/m/:slug/member/events/history");
    expect(await screen.findByRole("heading", { name: "Certificates" })).toBeInTheDocument();
    expect(await screen.findByText("No certificates yet. They appear here once organisers issue them.")).toBeInTheDocument();
    expect(mocks.request).toHaveBeenCalledWith(expect.stringMatching(/^\/member\/makerspaces\/7\/.*certificates/));
  });

  it("r2 F2: after confirming a cancel, says it worked, moves focus there and no longer says Ready for event check-in", async () => {
    mocks.staff.mockImplementation(async () => { read = () => ticket({ status: "cancelled", can_cancel: false, ticket_png_available: false }); return { status: "cancelled" }; });
    showTicket();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel registration" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel it" }));
    const notice = await screen.findByText("You cancelled this registration.");
    await waitFor(() => expect(notice.closest("[tabindex='-1']")).toHaveFocus());
    expect(screen.getByText("If you paid, any refund follows the event's cancellation policy.")).toBeInTheDocument();
    expect(screen.queryByText("Ready for event check-in")).toBeNull();
    expect(screen.queryByText("Your check-in code appears once the makerspace confirms your place.")).toBeNull();
    expect(mocks.staff).toHaveBeenCalledWith("/member/makerspaces/7/event-registrations/4/cancel/", expect.objectContaining({ method: "POST" }));
  });

  it("r2 F2: a registration cancelled elsewhere gets the neutral wording", async () => {
    read = () => ticket({ status: "cancelled", can_cancel: false, ticket_png_available: false });
    showTicket();
    expect(await screen.findByText("This registration was cancelled.")).toBeInTheDocument();
    expect(screen.queryByText("Ready for event check-in")).toBeNull();
  });

  it.each(["waitlisted", "pending_approval"])("r2 F2: a %s place is not 'ready for event check-in'", async (status) => {
    read = () => ticket({ status, ticket_png_available: false });
    showTicket();
    expect(await screen.findByRole("button", { name: "Cancel registration" })).toBeInTheDocument();
    expect(screen.queryByText("Ready for event check-in")).toBeNull();
  });

  it("r2 F3: a QR that fails to load is not presented as 'Show this code', and Try again loads it", async () => {
    mocks.blob.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    showTicket();
    expect(await screen.findByText("Your check-in code could not be loaded. Try again, or download the ticket: it carries the same code.")).toBeInTheDocument();
    expect(screen.queryByText(/^Show this code at event check-in/)).toBeNull();
    expect(screen.queryByRole("img", { name: /^Check-in QR code/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("img", { name: "Check-in QR code for Wood workshop" })).toHaveAttribute("src", "blob:qr");
    expect(screen.getByText("Show this code at event check-in. The downloadable ticket carries the same code.")).toBeInTheDocument();
  });
});

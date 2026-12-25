// line-web-02 round 2, P3 (events member surfaces): one regression test per fixed item.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { HelpDetail } from "../../features/events/contributions/HelpDetail";
import { PublicVolunteerCards } from "../../features/events/contributions/PublicVolunteerCards";
import { EventDiscoverPage } from "../../features/events/EventDiscoverPage";
import { MemberEventEquipment } from "../../features/events/MemberEventEquipment";
import { MemberEventTicketPage } from "../../features/events/MemberEventTicketPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), blob: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  memberRequest: mocks.request, staffRequest: mocks.request, publicV1Request: mocks.request,
  memberRequestBlob: mocks.blob, getAccessToken: () => "session",
}));
vi.mock("../../features/inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: { makerspace: { id: 7 } } }) }));
vi.mock("../../features/members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Ticket account sign in</p> }));
vi.mock("../../features/events/eventPresentation/PhotoChoice", () => ({ PhotoChoice: () => null }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
async function advance(ms: number) { await act(async () => { await vi.advanceTimersByTimeAsync(ms); }); }

beforeEach(() => { mocks.request.mockReset(); mocks.blob.mockReset(); vi.useFakeTimers({ shouldAdvanceTime: true }); });
afterEach(() => { vi.useRealTimers(); });

describe("P3-F3 ticket polling", () => {
  const PATH = "/member/makerspaces/7/event-registrations/4/ticket/";
  const base = { registration_id: 4, status: "registered", ticket_png_available: true, attended_at: null,
    event: { id: 9, status: "published", title: "Workshop", description: "", starts_at: "2026-11-01T10:00:00Z",
      ends_at: "2026-11-01T12:00:00Z", location: "Lab", public_token: "public-token", timezone_name: "UTC" } };
  const reads = () => mocks.request.mock.calls.filter(([path]) => path === PATH).length;
  async function show(over: { status?: string; eventStatus?: string }) {
    mocks.request.mockImplementation((path: string) => path === "/auth/me" ? Promise.resolve({ id: 19 })
      : path === PATH ? Promise.resolve({ ...base, status: over.status ?? "registered", event: { ...base.event, status: over.eventStatus ?? "published" } })
      : Promise.reject(new StructuredApiError(404, {})));
    render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={["/m/lab/member/events/4/ticket"]}><TenantProvider><Routes>
      <Route path="/m/:slug/member/events/:registrationId/ticket" element={<MemberEventTicketPage />} />
    </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
    await waitFor(() => expect(reads()).toBe(1));
    await advance(0);
  }
  it("P3-F3 polls a registered ticket of a published event", async () => {
    await show({});
    await advance(5100);
    expect(reads()).toBeGreaterThan(1);
  });
  it.each([["waitlisted", "published"], ["registered", "completed"], ["registered", "cancelled"]])(
    "P3-F3 does not poll a %s ticket of a %s event", async (status, eventStatus) => {
      await show({ status, eventStatus });
      await advance(12_000);
      expect(reads()).toBe(1);
    });
});

describe("P3-F4 help conversation refresh", () => {
  const help = { id: 601, event_id: 42, version: 1, state: "claimed", category: "Soldering", summary: "Check it.", allowed_actions: [] };
  const commentCalls = () => mocks.request.mock.calls.filter(([path]) => String(path).includes("comments/")).length;
  function show() {
    render(<QueryClientProvider client={client()}>
      <HelpDetail scope={{ accountId: 17, makerspaceId: 9, eventId: 42 }} helpId={601} surface="member" onClose={vi.fn()} />
    </QueryClientProvider>);
  }
  const hide = (hidden: boolean) => Object.defineProperty(document, "visibilityState", { configurable: true, get: () => hidden ? "hidden" : "visible" });
  afterEach(() => hide(false));

  it("P3-F4 re-reads comments every 30 s while the tab is visible, then backs off after a failure", async () => {
    let fail = false;
    mocks.request.mockImplementation(async (path: string) => {
      if (!String(path).includes("comments/")) return help;
      if (fail) throw new StructuredApiError(500, {});
      return { count: 0, next: null, previous: null, results: [] };
    });
    show();
    await screen.findByText("No messages yet");
    expect(commentCalls()).toBe(1);
    await advance(30_100);
    expect(commentCalls()).toBe(2);
    fail = true;
    await advance(30_100);
    expect(commentCalls()).toBe(3);
    // The failed read doubles the wait (60 s): nothing at +30 s, a retry by +60 s.
    await advance(30_000);
    expect(commentCalls()).toBe(3);
    await advance(31_000);
    expect(commentCalls()).toBe(4);
  });

  it("P3-F4 does not refresh comments while the tab is hidden", async () => {
    hide(true);
    mocks.request.mockImplementation(async (path: string) => String(path).includes("comments/")
      ? { count: 0, next: null, previous: null, results: [] } : help);
    show();
    await screen.findByText("No messages yet");
    await advance(70_000);
    expect(commentCalls()).toBe(1);
  });
});

describe("P3-F5 equipment read failures", () => {
  const show = () => render(<MemoryRouter><QueryClientProvider client={client()}>
    <MemberEventEquipment makerspaceId={7} registrationId={21} requestHref="/inventory" historyHref="/history" />
  </QueryClientProvider></MemoryRouter>);
  it("P3-F5 shows the error block with Retry for a 500", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(500, {}));
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load event equipment. Try again.");
    expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  });
  it("P3-F5 keeps a concealed 404 hidden", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(404, {}));
    const { container } = show();
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    await advance(10);
    expect(container.textContent).toBe("");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("P3-F8 and P3-F9 discovery", () => {
  const event = { description: "", image_url: null, date: "2026-11-01T10:00:00Z", location: "Lab", makerspace_name: "Forge",
    availability: "Available", registration_count: null };
  const Where = () => <output data-testid="where">{useLocation().search}</output>;
  const page = (results: unknown[], count = results.length) => mocks.request.mockImplementation(async (path: string) =>
    path.includes("/organizers/") ? { next: null, results: [] } : { count, next: "more", results });
  const show = (entry: string) => render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={[entry]}>
    <Where /><EventDiscoverPage /></MemoryRouter></QueryClientProvider>);

  it("P3-F8 restores the filters and page from the URL", async () => {
    page([{ ...event, url: "/one", title: "Laser intro" }]);
    show("/discover/events?q=laser&tag=cnc&page=2");
    expect(await screen.findByText("Laser intro")).toBeVisible();
    const call = mocks.request.mock.calls.map(([p]) => String(p)).find(p => p.startsWith("/discover/events/?"))!;
    const params = new URLSearchParams(call.split("?")[1]);
    expect(params.get("q")).toBe("laser"); expect(params.get("tag")).toBe("cnc"); expect(params.get("page")).toBe("2");
    expect(screen.getByLabelText("Search")).toHaveValue("laser");
    expect(screen.getByLabelText("Tag")).toHaveValue("cnc");
  });
  it("P3-F8 writes an applied search and the next page back to the URL", async () => {
    // The pager shows only when the total is more than one page (screens-06-r2 F6).
    page([{ ...event, url: "/one", title: "Laser intro" }], 60);
    show("/discover/events");
    await screen.findByText("Laser intro");
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "weld" } });
    fireEvent.submit(screen.getByRole("form", { name: "Find events" }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("q=weld"));
    fireEvent.click(await screen.findByRole("button", { name: /next/i }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("page=2"));
    expect(screen.getByTestId("where")).toHaveTextContent("q=weld");
  });
  it("P3-F9 drops a malformed image address without breaking the results", async () => {
    page([{ ...event, url: "/one", title: "Laser intro", image_url: "http://", image_alt: "x" }]);
    show("/discover/events");
    expect(await screen.findByText("Laser intro")).toBeVisible();
    expect(screen.queryByRole("img", { name: "x" })).toBeNull();
    expect(screen.queryByText(/Image unavailable/)).toBeNull();
  });
  it("P3-F9 encodes the volunteer programme token", async () => {
    mocks.request.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
    render(<QueryClientProvider client={client()}><PublicVolunteerCards publicToken="a/../b" onApply={vi.fn()} /></QueryClientProvider>);
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    expect(mocks.request.mock.calls[0][0]).toBe("/public/event-programmes/a%2F..%2Fb/volunteer-postings/");
  });
});

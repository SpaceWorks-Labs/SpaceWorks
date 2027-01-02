import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"),
  memberRequest: mocks.request, getAccessToken: () => "session" }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: { makerspace: { id: 7, name: "Lab" } } }) }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>History account sign in</p> }));

import { MemberEventHistoryPage } from "./MemberEventHistoryPage";
import { wokuOff, wokuOn, wokus } from "../../test/woku";

const event = (id: number, title: string) => ({ id, title, starts_at: "2026-09-01T10:00:00Z", ends_at: "2026-09-01T12:00:00Z", location: "Lab", status: "completed" });
let historyResult: () => Promise<unknown>;

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/events/history"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/events/history" element={<MemberEventHistoryPage />} />
  </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  mocks.request.mockReset();
  historyResult = () => Promise.resolve({ counts: { registered: 1, attended: 1, cancelled: 0, speaking: 1 },
    registrations: [{ registration_id: 3, status: "attended", event: event(1, "Open night") }],
    speaking: [{ speaker_id: 9, role: "speaker", occurred_at: "2026-08-01T10:00:00Z", event: event(2, "Lightning talks") }] });
  mocks.request.mockImplementation((path: string) => path === "/auth/me" ? Promise.resolve({ id: 19 }) : historyResult());
});

describe("member event history", () => {
  it("shows registrations and talks for an account with no membership", async () => {
    show();
    expect(await screen.findByText("Lightning talks")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Spoke at" })).toBeVisible();
    expect(screen.getByText("Open night")).toBeVisible();
    expect(mocks.request).toHaveBeenCalledWith("/member/makerspaces/7/event-history/?paged=1&list=registrations&page=1");
  });

  it("opens the ticket of a live registration and of no cancelled one (screens-05 F3)", async () => {
    historyResult = () => Promise.resolve({ counts: { registered: 1, attended: 0, cancelled: 1, speaking: 0 }, speaking: [],
      registrations: [{ registration_id: 3, status: "registered", event: event(1, "Open night") },
        { registration_id: 4, status: "cancelled", event: event(2, "Called off") }] });
    show();
    await screen.findByText("Called off");
    const tickets = screen.getAllByRole("link").map(link => link.getAttribute("href")).filter(href => href?.includes("/ticket"));
    expect(tickets).toEqual(["/m/lab/member/events/3/ticket"]);
  });

  it("pages registrations past the first 24 (line-web-02-r3 F3)", async () => {
    const page = (path: string) => {
      const second = path.includes("list=registrations&page=2");
      const rows = second ? [{ registration_id: 99, status: "attended", event: event(99, "Oldest night") }]
        : Array.from({ length: 24 }, (_, index) => ({ registration_id: index + 1, status: "registered", event: event(index + 1, `Night ${index + 1}`) }));
      return { counts: { registered: 25, attended: 1, cancelled: 0, speaking: 0 },
        registrations: { count: 25, next: second ? null : "/n", previous: second ? "/p" : null, results: rows },
        speaking: { count: 0, next: null, previous: null, results: [] } };
    };
    mocks.request.mockImplementation((path: string) => Promise.resolve(path === "/auth/me" ? { id: 19 } : path.includes("event-history") ? page(path) : { count: 0, next: null, previous: null, results: [], certificates: [] }));
    show();
    expect(await screen.findByText("Night 1")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Oldest night")).toBeVisible();
    expect(mocks.request).toHaveBeenCalledWith("/member/makerspaces/7/event-history/?paged=1&list=registrations&page=2");
  });

  it("shows each event in its own zone, not the viewer's (line-web-02-r3 F4)", async () => {
    historyResult = () => Promise.resolve({ counts: { registered: 1, attended: 0, cancelled: 0, speaking: 0 },
      registrations: [{ registration_id: 3, status: "registered", event: { ...event(1, "Zoned night"), timezone_name: "Asia/Kolkata" } }],
      speaking: [] });
    show();
    expect(await screen.findByText("Zoned night")).toBeVisible();
    expect(screen.getByText(/3:30\sPM GMT\+5:30|3:30\sPM IST/)).toBeVisible();
  });

  it("answers a 403 with a friendly empty state, not an error", async () => {
    wokuOn();
    historyResult = () => Promise.reject(new StructuredApiError(403, { detail: "You do not have permission." }));
    show();
    expect(await screen.findByText(/No event history here yet/)).toBeVisible();
    expect(screen.queryByText("You do not have permission.")).toBeNull();
    expect(wokus()).toEqual(["nothing-here"]);
    wokuOff();
  });

  it("tells a newcomer the same when the space answers not found", async () => {
    historyResult = () => Promise.reject(new StructuredApiError(404, { detail: "Not found.", code: "not_found" }));
    show();
    expect(await screen.findByText(/No event history here yet/)).toBeVisible();
    expect(screen.queryByText("Not found.")).toBeNull();
  });

  it("still says so when events are turned off", async () => {
    historyResult = () => Promise.reject(new StructuredApiError(404, { detail: "Off.", code: "module_disabled" }));
    show();
    expect(await screen.findByText("Events aren't turned on at this makerspace.")).toBeVisible();
    expect(screen.queryByText(/No event history here yet/)).toBeNull();
  });

  it("asks a signed-out visitor to sign in", async () => {
    mocks.request.mockImplementation(() => Promise.reject(new StructuredApiError(401, { detail: "Sign in." })));
    show();
    await waitFor(() => expect(screen.getByText("History account sign in")).toBeVisible());
  });
});

it("says that events are switched off here", async () => {
  historyResult = () => Promise.reject(new StructuredApiError(404, { code: "module_disabled", detail: "Module disabled." }));
  show();
  expect(await screen.findByText("Events aren't turned on at this makerspace.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

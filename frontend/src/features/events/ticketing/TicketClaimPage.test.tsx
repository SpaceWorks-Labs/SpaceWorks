import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { TenantProvider } from "../../../lib/tenant";
import { TicketClaimPage } from "./TicketClaimPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), logout: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request, logout: mocks.logout, getAccessToken: () => "session" }));
vi.mock("../../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to claim</p> }));

const preview = { event_id: 5, makerspace_id: 7, event_title: "Robot night", starts_at: "2026-12-01T18:00:00Z",
  ticket_type: "General", from_name: "Asha", email_matches: true };

function show(kind: "claim" | "transfer" = "claim") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/ticket-claims/tok"]}><TenantProvider><Routes>
    <Route path="/m/:slug/member/ticket-claims/:token" element={<TicketClaimPage kind={kind} />} />
  </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { vi.clearAllMocks(); });

describe("ticket claim page", () => {
  it("claims the seat for the signed-in, matching account", async () => {
    mocks.request.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? { registration_id: 31, event_id: 5, status: "registered" } : preview));
    show();
    expect(await screen.findByText(/Robot night/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Claim my place" }));
    await waitFor(() => expect(mocks.request).toHaveBeenCalledWith("/member/ticket-claims/tok/", expect.objectContaining({ method: "POST" })));
    expect(await screen.findByText("Your place is confirmed.")).toBeVisible();
  });

  it("shows the ticket as theirs when the answer to an earlier press was lost (screens-05-r2 F4)", async () => {
    mocks.request.mockResolvedValue({ ...preview, registration_id: 31 });
    show("transfer");
    expect(await screen.findByText("The ticket is now yours.")).toBeVisible();
    expect(screen.getByRole("link", { name: "View my ticket" })).toHaveAttribute("href", "/m/lab/member/events/31/ticket");
    expect(screen.queryByRole("button", { name: "Accept the ticket" })).toBeNull();
  });

  it("asks a visitor to sign in first: no account-less registration", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in." }));
    show();
    expect(await screen.findByText("Sign in to claim")).toBeVisible();
  });

  it("lets the wrong account sign out and stay on this ticket (screens-05 F11)", async () => {
    mocks.request.mockResolvedValue({ ...preview, email_matches: false, timezone_name: "Asia/Kolkata" });
    mocks.logout.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Sign-out is unavailable." })).mockResolvedValueOnce(undefined);
    const reload = vi.fn();
    vi.stubGlobal("location", { ...window.location, reload });
    try {
      show();
      const leave = await screen.findByRole("button", { name: "Sign out and use another account" });
      expect(screen.getByText(/11:30\sPM GMT\+5:30/)).toBeVisible();
      fireEvent.click(leave);
      expect(await screen.findByText("Sign-out is unavailable.")).toBeVisible();
      expect(reload).not.toHaveBeenCalled();
      fireEvent.click(leave);
      await waitFor(() => expect(reload).toHaveBeenCalledOnce());
      expect(mocks.logout).toHaveBeenLastCalledWith("person");
    } finally { vi.unstubAllGlobals(); }
  });

  it("says that the offer was taken back or replaced (screens-05-r2 F3, r3 F5)", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(404, { detail: "This offer was cancelled or replaced.", code: "claim_invalid", reason: "cancelled" }));
    show("transfer");
    expect(await screen.findByText("This offer was cancelled or replaced. Look for a newer email, or ask the sender.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Accept the ticket" })).toBeDisabled();
  });

  it("refuses an account whose email does not match", async () => {
    mocks.request.mockResolvedValue({ ...preview, email_matches: false });
    show("transfer");
    expect(await screen.findByText(/different email address/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Accept the ticket" })).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByRole("button", { name: "Accept the ticket" })).toHaveAccessibleDescription("Sign in with the address the ticket was sent to.");
  });
});

describe("a link that names no space (journeys-leads-2 F2)", () => {
  function open() {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/member/ticket-transfers/tok"]}><TenantProvider><Routes>
        <Route path="/member/ticket-transfers/:token" element={<TicketClaimPage kind="transfer" />} />
      </Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  }

  it("still leads to the ticket and the events of its space", async () => {
    mocks.request.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? { registration_id: 31, event_id: 5, status: "registered" } : { ...preview, makerspace_slug: "lab" }));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Accept the ticket" }));
    expect(await screen.findByRole("link", { name: "View my ticket" })).toHaveAttribute("href", "/m/lab/member/events/31/ticket");
    expect(screen.getByRole("link", { name: "All events" })).toHaveAttribute("href", "/m/lab/events");
  });

  it("offers a way out that works when the link is spent", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(404, { code: "claim_invalid", detail: "Gone." }));
    open();
    expect(await screen.findByRole("link", { name: "Back to the start page" })).toHaveAttribute("href", "/");
  });
});

describe("claiming a bought seat (decision 2246)", () => {
  it("shows the questions on the claim page too", async () => {
    mocks.request.mockResolvedValue({ ...preview,
      custom_form: [{ id: "diet", label: "Dietary needs", type: "short_text", options: [], required: true }] });
    show("claim");
    expect(await screen.findByRole("textbox", { name: /Dietary needs/ })).toBeVisible();
  });
});

describe("accepting a transferred ticket (decision 2196)", () => {
  it("asks the new holder for the waiver and the required answers and sends their own", async () => {
    mocks.request.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? { registration_id: 31, event_id: 5, status: "registered" }
      : { ...preview, host_waiver: { id: 4, version: "2", body: "Mind the tools." },
        custom_form: [{ id: "diet", label: "Dietary needs", type: "short_text", options: [], required: true }] }));
    show("transfer");
    expect(await screen.findByText("Mind the tools.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Accept the ticket" }));
    expect(await screen.findByText("Accept the current host waiver.")).toBeVisible();
    expect(mocks.request.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("checkbox", { name: /I accept this host waiver/ }));
    fireEvent.change(screen.getByRole("textbox", { name: /Dietary needs/ }), { target: { value: "Vegan" } });
    fireEvent.click(screen.getByRole("button", { name: "Accept the ticket" }));
    expect(await screen.findByText("The ticket is now yours.")).toBeVisible();
    const sent = mocks.request.mock.calls.find(([, init]) => init?.method === "POST")![1] as RequestInit;
    expect(JSON.parse(sent.body as string)).toEqual({ host_waiver_id: 4, host_waiver_version: "2",
      host_waiver_accepted: true, custom_answers: { diet: "Vegan" } });
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { TenantProvider } from "../../../lib/tenant";
import { TicketClaimPage } from "./TicketClaimPage";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"),
  memberRequest: mocks.request, getAccessToken: () => "session" }));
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

  it("asks a visitor to sign in first: no account-less registration", async () => {
    mocks.request.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in." }));
    show();
    expect(await screen.findByText("Sign in to claim")).toBeVisible();
  });

  it("refuses an account whose email does not match", async () => {
    mocks.request.mockResolvedValue({ ...preview, email_matches: false });
    show("transfer");
    expect(await screen.findByText(/different email address/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Accept the ticket" })).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByRole("button", { name: "Accept the ticket" })).toHaveAccessibleDescription("Sign in with the address the ticket was sent to.");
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

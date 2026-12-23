import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// persona-fx-public F1/F2/F5: the account notice comes before Register, sign-in lands back on Register
// with a spoken cue, and a paid place says "Pay for your place" rather than "See you there".
const { request, signedIn } = vi.hoisted(() => ({ request: vi.fn(), signedIn: { value: false } }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), tenantPublicRequest: request, tenantMemberRequest: request,
  getAccessToken: () => signedIn.value ? "token" : null, refreshAccessToken: () => Promise.resolve(false) }));
vi.mock("../../lib/tenant", async (importOriginal) => ({ ...await importOriginal<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", bootstrap: { charges_tracked: { events: true } } }) }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: ({ onAuthenticated, initialMode }: { context: ReactNode; onAuthenticated: () => void; initialMode?: string }) =>
  <section aria-label="Member sign in" data-mode={initialMode}><button type="button" onClick={onAuthenticated}>Finish sign-in</button></section> }));

import { EventRegistrationForm } from "./EventRegistrationForm";

const view = (paymentsHref = "") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><MemoryRouter>
  <EventRegistrationForm makerspaceSlug="venue" publicToken="event" waitlist={false} approvalRequired={false} customForm={null} paymentsHref={paymentsHref} /></MemoryRouter></QueryClientProvider>);

describe("EventRegistrationForm account notice", () => {
  beforeEach(() => { request.mockReset(); request.mockResolvedValue({ status: "registered" }); signedIn.value = false; });

  it("tells a signed-out visitor about the account before they press Register", async () => {
    view();
    expect(await screen.findByText("You'll need a free account to register (about 2 minutes).")).toBeVisible();
    expect(request).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByRole("region", { name: "Member sign in" })).toHaveAttribute("data-mode", "signup");
  });

  it("returns focus to Register after signing in and says what to do next", async () => {
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in" }));
    fireEvent.click(within(screen.getByRole("region", { name: "Member sign in" })).getByRole("button", { name: "Finish sign-in" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Register" })).toHaveFocus());
    expect(screen.getByRole("status")).toHaveTextContent("Signed in. Press Register to finish.");
    expect(screen.queryByText("You'll need a free account to register (about 2 minutes).")).toBeNull();
    expect(request).not.toHaveBeenCalled();
  });

  it("shows no notice to a signed-in member", async () => {
    signedIn.value = true;
    view();
    await screen.findByRole("button", { name: "Register" });
    expect(screen.queryByText("You'll need a free account to register (about 2 minutes).")).toBeNull();
  });

  it("asks a registered member to pay for a paid place", async () => {
    signedIn.value = true;
    view("/member/payments");
    fireEvent.click(await screen.findByRole("button", { name: "Register" }));
    expect(await screen.findByText("Pay for your place")).toBeVisible();
    expect(screen.queryByText("See you there")).toBeNull();
  });
});

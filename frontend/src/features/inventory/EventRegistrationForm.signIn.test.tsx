import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): a signed-out visitor could fill in the whole registration, then got the
// sentence "Sign in to register for this event." with no way to sign in. The panel now appears in
// place, the answers survive, and Register works once signed in.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), tenantPublicRequest: request, tenantMemberRequest: request }));
vi.mock("../../lib/tenant", async (importOriginal) => ({ ...await importOriginal<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", bootstrap: { charges_tracked: {} } }) }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: ({ context, onAuthenticated }: { context: ReactNode; onAuthenticated: () => void }) =>
  <section aria-label="Member sign in">{context}<button type="button" onClick={onAuthenticated}>Finish sign-in</button></section> }));

import { StructuredApiError } from "../../lib/api";
import { EventRegistrationForm } from "./EventRegistrationForm";

const schema = [{ id: "diet", label: "Dietary needs", type: "short_text", options: [], required: false }];
const view = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><MemoryRouter>
  <EventRegistrationForm makerspaceSlug="venue" publicToken="event" waitlist={false} approvalRequired={false}
    customForm={schema as never} /></MemoryRouter></QueryClientProvider>);

describe("EventRegistrationForm for a signed-out visitor", () => {
  beforeEach(() => { request.mockReset(); });

  it("offers sign-in in place, keeps the answers, then registers", async () => {
    request.mockImplementation((_slug: string, path: string) => String(path).includes("/register/")
      ? request.mock.calls.filter(([, p]) => String(p).includes("/register/")).length === 1
        ? Promise.reject(new StructuredApiError(401, { detail: "Authentication credentials were not provided." }))
        : Promise.resolve({ status: "registered" })
      : Promise.resolve({}));
    view();
    fireEvent.change(screen.getByLabelText(/Dietary needs/), { target: { value: "Vegetarian" } });
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    const panel = await screen.findByRole("region", { name: "Member sign in" });
    expect(within(panel).getByText("Sign in to register for this event. Your answers stay on this page.")).toBeVisible();
    expect(screen.queryByText("Authentication credentials were not provided.")).toBeNull();
    expect(screen.getByLabelText(/Dietary needs/)).toHaveValue("Vegetarian");
    fireEvent.click(within(panel).getByRole("button", { name: "Finish sign-in" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Member sign in" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByText("Registration received")).toBeVisible();
  });

  it("explains a full event (409) without offering sign-in", async () => {
    request.mockImplementation((_slug: string, path: string) => String(path).includes("/register/")
      ? Promise.reject(new StructuredApiError(409, { detail: "Registration for this event is closed.", code: "registration_closed" }))
      : Promise.resolve({}));
    view();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Registration for this event is closed.");
    expect(screen.queryByRole("region", { name: "Member sign in" })).toBeNull();
  });
});

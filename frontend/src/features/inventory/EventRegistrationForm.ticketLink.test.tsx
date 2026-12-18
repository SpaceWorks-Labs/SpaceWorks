import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

// DEFECTS-UXA B5 (UX-A E11): the register answer now names the place (`registration_id`), so success offers the ticket.
const { request, tenant } = vi.hoisted(() => ({ request: vi.fn(), tenant: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), tenantPublicRequest: request, tenantMemberRequest: request }));
// The real path builder, on the mode the mocked tenant reports (central or single-space).
vi.mock("../../lib/tenant", async (importOriginal) => { const actual = await importOriginal<typeof import("../../lib/tenant")>();
  return { ...actual, useTenant: tenant, useOptionalTenant: tenant, useTenantPath: (slug: string) => (sub = "") => actual.tenantPath(tenant().mode, slug, sub) }; });
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => null }));

import { EventRegistrationForm } from "./EventRegistrationForm";

const register = (answer: object) => request.mockImplementation((_slug: string, path: string) =>
  Promise.resolve(String(path).includes("/register/") ? answer : {}));
const view = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><MemoryRouter>
  <EventRegistrationForm makerspaceSlug="venue" publicToken="event" waitlist={false} approvalRequired={false} customForm={[]} /></MemoryRouter></QueryClientProvider>);

beforeEach(() => { request.mockReset(); tenant.mockReturnValue({ mode: "central", bootstrap: { charges_tracked: {} } }); });

describe("EventRegistrationForm success: open the ticket (B5)", () => {
  it("links a confirmed place to its ticket page", async () => {
    register({ status: "registered", registration_id: 41 });
    view();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("link", { name: "Open ticket" })).toHaveAttribute("href", "/m/venue/member/events/41/ticket");
  });

  it("builds the link without the tenant prefix on a single-space install", async () => {
    tenant.mockReturnValue({ mode: "single", bootstrap: { charges_tracked: {} } });
    register({ status: "registered", registration_id: 41 });
    view();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("link", { name: "Open ticket" })).toHaveAttribute("href", "/member/events/41/ticket");
  });

  it("points a pending application at its registration, not a ticket", async () => {
    register({ status: "pending_approval", registration_id: 42 });
    view();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("link", { name: "See your registration" })).toHaveAttribute("href", "/m/venue/member/events/42/ticket");
    expect(screen.queryByRole("link", { name: "Open ticket" })).toBeNull();
  });

  it("offers no link when the answer names no place (a decoy or an older server)", async () => {
    register({ status: "registered" });
    view();
    fireEvent.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByText("Registration received")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Open ticket" })).toBeNull();
  });
});

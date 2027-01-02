/**
 * persona-fx-public r2 F1: the whole path. "Join now" on the space's page lands on the member area with the
 * Create account form open; "Get a day pass" opens sign-in; with self sign-up closed the visitor gets sign-in
 * and the reason, not a dead Create account button.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ memberRequest: vi.fn(), bootstrapTenant: vi.fn(), refreshAccessToken: vi.fn(), publicV1Request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), ...api }));
vi.mock("../auth/SocialSignInButtons", () => ({ SocialSignInButtons: () => null }));

import { StructuredApiError } from "../../lib/api";
import { MembershipSection } from "../public/MakerspaceMoreSections";
import { MemberArea } from "./MemberArea";

let config: object = {};
function show(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}><Routes>
    <Route path="/m/:slug" element={<MembershipSection policy="open" path={(part = "") => `/m/forge${part ? `/${part}` : ""}`} />} />
    <Route path="/m/:slug/member" element={<MemberArea />} />
  </Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  Object.values(api).forEach(mock => mock.mockReset());
  config = {};
  api.refreshAccessToken.mockResolvedValue(undefined);
  api.bootstrapTenant.mockRejectedValue(new Error("offline"));
  api.memberRequest.mockImplementation((path: string) => path === "/memberships/me"
    ? Promise.reject(new StructuredApiError(401, { detail: "Sign in." })) : Promise.resolve([]));
  api.publicV1Request.mockImplementation((path: string) => Promise.resolve(path === "/config" ? config
    : path.startsWith("/handles/check?") ? { available: true, suggestion: "member" } : {}));
});

describe("arriving to get an account", () => {
  it("Join now opens the Create account form", async () => {
    show("/m/forge");
    fireEvent.click(screen.getByRole("link", { name: "Join now" }));
    expect(await screen.findByRole("radio", { name: "Create account" })).toBeChecked();
    expect(screen.getByLabelText("Name")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create account" })).toBeInTheDocument();
  });

  it("a shared sign-up link opens the same form", async () => {
    show("/m/forge/member?mode=signup");
    expect(await screen.findByRole("radio", { name: "Create account" })).toBeChecked();
  });

  it("Get a day pass opens sign-in for a signed-out visitor", async () => {
    show("/m/forge/member#day-passes");
    expect(await screen.findByRole("radio", { name: "Sign in" })).toBeChecked();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
  });

  it("with self sign-up closed, offers sign-in and says to ask staff instead of a dead button", async () => {
    config = { member_accounts: { enabled: false } };
    show("/m/forge/member?mode=signup");
    expect(await screen.findByText("This space does not run self sign-up. Ask a staff member to add you.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create account" })).toBeNull();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });
});

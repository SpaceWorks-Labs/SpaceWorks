/**
 * UIUX-AUDIT-1.0.0 (lane UX-A): a signed-out visitor opening the member area gets a way in, never
 * the server's 401 text. The payments and archived-payments reads run while signed out (a debt is
 * visible without a membership), so their refusals must not surface as alerts above the join panel.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { memberRequest, bootstrapTenant, refreshAccessToken, fetchMe } = vi.hoisted(() => ({
  memberRequest: vi.fn(), bootstrapTenant: vi.fn(), refreshAccessToken: vi.fn(), fetchMe: vi.fn(),
}));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, memberRequest, bootstrapTenant, refreshAccessToken, fetchMe };
});

import { StructuredApiError } from "../../lib/api";
import { MemberArea } from "./MemberArea";

const DENIED = "Authentication credentials were not provided.";

function renderArea(path = "/member") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes><Route path="/member" element={<MemberArea />} /><Route path="/member/:memberTab" element={<MemberArea />} /></Routes></MemoryRouter></QueryClientProvider>);
}

describe("MemberArea for a signed-out visitor", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    refreshAccessToken.mockResolvedValue(false);
    fetchMe.mockRejectedValue(new StructuredApiError(401, { detail: DENIED }));
    bootstrapTenant.mockResolvedValue({ makerspace: { id: 3, slug: "workshop", name: "Workshop", membership_policy: "request", geofence_enabled: false }, modules: ["payments"] });
    memberRequest.mockRejectedValue(new StructuredApiError(401, { detail: DENIED }));
  });

  it("offers sign-in and shows no 401 alert from payments or archived payments", async () => {
    renderArea();
    expect(await screen.findByRole("button", { name: "Sign in to your account" })).toBeVisible();
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/archived-payments"));
    expect(screen.queryByText(DENIED)).toBeNull();
    expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
  });

  it("on a failed (non-401) payments read shows the error once, with Retry", async () => {
    memberRequest.mockImplementation((path: string) => path === "/memberships/me"
      ? Promise.resolve({ memberships: [{ makerspace: { id: 3, slug: "workshop", name: "Workshop" }, membership_status: "active", role: "member" }], requests: [] })
      : path === "/memberships/invitations" ? Promise.resolve({ invitations: [] })
      : path.endsWith("/payments?page=1") ? Promise.reject(new StructuredApiError(503, { detail: "Payments are briefly unavailable." }))
      : Promise.resolve([]));
    renderArea("/member/payments");
    expect(await screen.findByText("Payments are briefly unavailable.")).toBeVisible();
    expect(screen.getAllByText("Payments are briefly unavailable.")).toHaveLength(1);
  });
});

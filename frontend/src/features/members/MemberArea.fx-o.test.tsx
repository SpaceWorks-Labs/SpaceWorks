import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { bootstrapTenant, memberRequest, StructuredApiError } from "../../lib/api";
import { MemberArea } from "./MemberArea";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false),
  getAccessToken: vi.fn().mockReturnValue(""),
}));
vi.mock("../notifications/MyNotificationSettings", () => ({ MyNotificationSettings: () => <p>Channels editor</p> }));

it.each(["overview", "payments"])("treats prospect-only payment and messaging refusals as expected on %s", async tab => {
  vi.mocked(bootstrapTenant).mockResolvedValue({
    makerspace: { id: 7, slug: "lab", name: "Lab", public_code: "LAB7", location: "", geofence_enabled: false, membership_policy: "request" },
    branding: {}, theme: {}, modules: ["member_accounts"], features: [], workflows: [], email_enabled: false,
    frontend: { type: "makerspace", hostname: "", allowed_origins: [] }, public_api: { base_url: "", publishable_key: "", inventory_path: "" },
  } as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(memberRequest).mockImplementation(async path => {
    if (path === "/memberships/me") return { memberships: [], requests: [] };
    if (path === "/auth/me") return { id: 4 };
    if (path === "/memberships/invitations") return { invitations: [] };
    if (path.endsWith("/payments?page=1")) {
      throw new StructuredApiError(403, { code: "permission_denied", detail: "An active membership or an existing charge is required." });
    }
    if (path.endsWith("/personal/preferences")) throw new StructuredApiError(404, { code: "not_found" });
    return [];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/" + tab]}><Routes>
    <Route path="/m/:slug/member/:memberTab" element={<MemberArea />} />
  </Routes></MemoryRouter></QueryClientProvider>);
  await screen.findByRole("navigation", { name: "Member portal" });
  await waitFor(() => expect(client.getQueryState(["member", "lab", "payments", 7, 1])?.error)
    .toMatchObject({ status: 403, code: "permission_denied" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith(expect.stringMatching(/\/personal\/preferences$/)));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByText("Channels editor")).toBeNull();
  // The page's always-mounted announcer repeats the empty message (decision 2178); the visible copy is the <p>.
  if (tab === "payments") expect(await screen.findByText("Nothing to pay. You are all settled.", { selector: "p" })).toBeVisible();
});

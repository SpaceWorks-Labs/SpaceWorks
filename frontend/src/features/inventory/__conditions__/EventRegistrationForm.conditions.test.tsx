import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { API_V1_URL, cacheTenantPublishableKey, clearAccessToken, setAccessToken } from "../../../lib/api/client";
import { EventRegistrationForm } from "../EventRegistrationForm";

vi.mock("../../../lib/tenant", async (original) => ({
  ...await original<typeof import("../../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", bootstrap: { modules: ["events"], charges_tracked: {} } }),
}));
vi.mock("../../payments/PricePreview", () => ({ PricePreview: () => null }));

it("explains the members-only refusal for a walk-in claim session", async () => {
  const token = "header." + btoa(JSON.stringify({ token_type: "claim_access", user_id: 41 })) + ".signature";
  cacheTenantPublishableKey("forge", "forge-test-key", false);
  setAccessToken(token, "person");
  const fetchRegistration = vi.fn().mockResolvedValue(new Response(JSON.stringify({
    code: "membership_required", detail: "An active membership is required.",
  }), { status: 403, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetchRegistration);
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  try {
    render(<QueryClientProvider client={client}><MemoryRouter>
      <EventRegistrationForm makerspaceSlug="forge" publicToken="walk-in-event" waitlist={false}
        approvalRequired={false} audience="members" customForm={null} />
    </MemoryRouter></QueryClientProvider>);

    fireEvent.click(screen.getByRole("button", { name: "Register" }));

    expect(await screen.findByText(
      "This needs an active membership of this space. Join or renew from your member area, or ask space staff if you think your membership should be active.",
    )).toBeVisible();
    expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 403, code: "membership_required" });
    expect(fetchRegistration).toHaveBeenCalledExactlyOnceWith(`${API_V1_URL}/public/forge/events/walk-in-event/register/`, {
      method: "POST",
      body: JSON.stringify({ website: "", custom_answers: {} }),
      headers: expect.objectContaining({ Authorization: "Bearer " + token }),
    });
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(screen.queryByText("Registration received")).toBeNull();
    expect(invalidate).not.toHaveBeenCalled();
  } finally {
    vi.unstubAllGlobals();
    await clearAccessToken("person");
  }
});

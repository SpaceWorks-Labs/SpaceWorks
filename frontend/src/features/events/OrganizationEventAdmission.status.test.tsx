import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { cacheTenantPublishableKey, clearAccessToken, setAccessToken } from "../../lib/api";
import { OrganizationEventAdmission } from "./OrganizationEventAdmission";
import type { PublicEventDetail } from "./eventTicketTypes";

vi.mock("./EventConsentRepairForm", () => ({
  EventConsentRepairForm: ({ onRepaired }: { onRepaired: () => void }) =>
    <button type="button" onClick={onRepaired}>Save consent</button>,
}));

const event = {
  title: "Workshop", public_token: "event-one", registration_open: true, registration_requires_approval: false,
  availability: "Available", registration_audience: "participating_organizations",
} as PublicEventDetail;
const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });

afterEach(() => { vi.unstubAllGlobals(); clearAccessToken(); });

it("announces the consent repair in the status node that existed before it (line-web-02-r5 F2)", async () => {
  setAccessToken("access");
  cacheTenantPublishableKey("venue", "pk-venue");
  vi.stubGlobal("fetch", vi.fn(async (url: string) => url.endsWith("/auth/me") ? json({ id: 17 }) : json({
    eligible: false, reason: "host_waiver_required", consent_repair_required: true,
    host_waiver: { id: 4, version: "v2", body: "Host terms" },
  })));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><OrganizationEventAdmission event={event} makerspaceSlug="venue" /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Check registration eligibility" }));
  const save = await screen.findByRole("button", { name: "Save consent" });
  const status = screen.getByRole("status");
  expect(status).toHaveTextContent("");
  fireEvent.click(save);
  expect(screen.getByRole("status")).toBe(status);
  expect(status).toHaveTextContent("Your registration consent has been updated.");
  client.clear();
});

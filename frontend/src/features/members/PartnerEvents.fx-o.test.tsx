import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PartnerEvents } from "./PartnerEvents";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
const event = {
  id: 4, title: "Partner workshop", starts_at: "2027-11-01T10:00:00Z", ends_at: "2027-11-01T12:00:00Z",
  host_name: "Host", host_slug: "host", registration_open: true, registration_requires_approval: false,
  registration_audience: "participating_organizations", host_waiver: null, custom_form: null, series: null,
  ticket_selection_required: false, ticket_types: [], promo_codes_enabled: false,
};

it("invalidates the payments tab when a partner registration succeeds", async () => {
  request.mockImplementation((_path, init) => Promise.resolve(init?.method === "POST"
    ? { registration_id: 8, status: "registered", amount_due: "100.00" } : [event]));
  const client = new QueryClient();
  const key = ["member", "partner", "payments"];
  client.setQueryData(key, []);
  render(<QueryClientProvider client={client}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: /Register/ }));
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
});

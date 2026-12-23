import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { FeaturedActivities } from "./FeaturedActivities";

const { tenantPublicRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), tenantPublicRequest }));
vi.mock("../../lib/charges", async (original) => ({ ...(await original<object>()), useChargesOn: () => false }));

// A full, orderable (members, no approval) event with its registration open.
const fullEvent = { public_token: "tok-1", title: "Robot night", starts_at: "2099-03-02T18:00:00Z",
  ends_at: "2099-03-02T20:00:00Z", location: "", registration_open: true, registration_requires_approval: false,
  registration_audience: "members", availability: "Full", payment_amount: "0.00", currency: "usd",
  ticket_types: [], ticket_selection_required: false, tags: [] };

function mount(ordersEnabled?: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>
    <FeaturedActivities slug="lab" path={(part = "") => `/m/lab/${part}`} ordersEnabled={ordersEnabled} />
  </MemoryRouter></QueryClientProvider>);
}

beforeEach(() => tenantPublicRequest.mockReset().mockResolvedValue([fullEvent]));

// persona-fx-events-r2 F5: the home page card uses the same label as the events page (decision 2141).
it("labels a full orderable event Sold out when the space sells ticket orders", async () => {
  mount(true);
  expect(await screen.findByRole("link", { name: "Sold out" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Join waitlist" })).toBeNull();
});

it("keeps Join waitlist when ticket orders are off", async () => {
  mount();
  expect(await screen.findByRole("link", { name: "Join waitlist" })).toBeInTheDocument();
});

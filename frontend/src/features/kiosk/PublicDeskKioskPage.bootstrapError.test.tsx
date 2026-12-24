import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { bootstrapTenant, StructuredApiError } from "../../lib/api";
import { PublicDeskKioskPage } from "./PublicDeskKioskPage";

// line-web-03-r3 F7: a central public desk whose space failed to load says so, with a Retry that refetches.
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), bootstrapTenant: vi.fn() }));
vi.mock("../../lib/tenant", async original => ({ ...await original<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "central" }), useTenantPath: () => (part = "") => `/m/lab/${part}` }));
vi.mock("../inventory/PublicInventoryPage", () => ({ PublicInventoryPage: ({ embedded }: { embedded: (parts: { body: unknown; request: unknown }) => unknown }) =>
  embedded({ body: <p>Catalogue</p>, request: <p>Request panel</p> }) }));
vi.mock("./useStationConnection", () => ({ useStationConnection: () => true }));

beforeEach(() => { vi.mocked(bootstrapTenant).mockReset(); });

it("shows the bootstrap failure with a Retry that refetches", async () => {
  vi.mocked(bootstrapTenant).mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Space did not load." }))
    .mockResolvedValueOnce({ makerspace: { id: 7, name: "Lab" }, branding: {}, modules: [], features: [] } as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <PublicDeskKioskPage slug="lab" /></MemoryRouter></QueryClientProvider>);
  // persona-fx-public r2 F10: the outage reads as translated copy; the server's own sentence is not shown.
  expect(await screen.findByText("Couldn't load this space. Try again.")).toBeInTheDocument();
  expect(screen.queryByText("Space did not load.")).toBeNull();
  expect(screen.queryByText("Catalogue")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Catalogue")).toBeInTheDocument();
  expect(bootstrapTenant).toHaveBeenCalledTimes(2);
});

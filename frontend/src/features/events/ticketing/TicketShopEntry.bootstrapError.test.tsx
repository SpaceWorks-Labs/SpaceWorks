import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { bootstrapTenant, StructuredApiError } from "../../../lib/api";
import { TicketShopEntry } from "./TicketShopEntry";

// line-web-03-r3 F7: on a central `/m/:slug` event page a failed bootstrap shows its error and a Retry that
// refetches, never an endless "Loading tickets…".
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), bootstrapTenant: vi.fn() }));
vi.mock("../../../lib/tenant", async original => ({ ...await original<typeof import("../../../lib/tenant")>(),
  useTenant: () => ({ mode: "central" }), useOptionalTenant: () => ({ mode: "central" }) }));
vi.mock("./EventTicketShop", () => ({ EventTicketShop: ({ makerspaceId }: { makerspaceId: number }) => <p>Shop for {makerspaceId}</p> }));

beforeEach(() => { vi.mocked(bootstrapTenant).mockReset(); });

it("shows the bootstrap failure with a Retry that refetches", async () => {
  vi.mocked(bootstrapTenant).mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Space did not load." }))
    .mockResolvedValueOnce({ makerspace: { id: 7 } } as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <TicketShopEntry makerspaceSlug="lab" publicToken="tok" /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("Space did not load.")).toBeInTheDocument();
  expect(screen.queryByText("Loading tickets…")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Shop for 7")).toBeInTheDocument();
  expect(bootstrapTenant).toHaveBeenCalledTimes(2);
});

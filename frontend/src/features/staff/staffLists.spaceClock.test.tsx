/** Decision 2306: staff lists of space-tied times (the Requests hub's due day, planned shortages, a machine's bookings)
 *  read on the SPACE's clock. Pacific/Chatham (+13:45 in summer) is nobody's reader zone here, so the old text differed. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { RequestsHubRow } from "../requestsHub/RequestsHubRow";
import type { HubRow } from "../requestsHub/requestsHubApi";
import type { Machine } from "./machinesApi";
import { MachineRelatedTab } from "./panels/machine/MachineRelatedTab";
import { PlannedShortages } from "./panels/PlannedShortages";
import { StaffListContext } from "./StaffListContext";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));

const zone = "Pacific/Chatham";
const inSpace = (children: ReactNode) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>{children}
  </StaffListContext.Provider></MemoryRouter></QueryClientProvider>;

it("shows a loan's due day in the Requests hub on the space's calendar", () => {
  const row: HubRow = { type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "", status: "issued",
    created_at: "2026-11-18T10:00:00Z", due_at: "2026-12-19T12:30:00Z", overdue: false, requester: null, assignee: null,
    link: { tab: "requests", filters: { id: "12" } }, quick_actions: [] };
  render(inSpace(<RequestsHubRow row={row} makerspaceId={2} routing={{ slug: "lab", guestOnly: false, singleTenantLocked: false }} onOnlyRequester={vi.fn()} />));
  expect(screen.getByText(/Due Dec 20, 2026, GMT\+13:45/)).toBeVisible(); // named: space-clock-r2 F5
});

it("shows when a planned shortage is needed on the space's clock", async () => {
  request.mockResolvedValue([{ subject_kind: "booking", subject_id: 5, subject_title: "Bench", starts_at: "2026-12-19T12:30:00Z", product_id: 1,
    product_name: "Solder wire", remaining_planned: 3, available_quantity: 1, shortage_quantity: 2, replenishment_quantity: 10 }]);
  render(inSpace(<PlannedShortages makerspaceId={2} slug="lab" enabledModules={[]} />));
  expect(await screen.findByText(/Dec 20, 2026,? 2:15\sAM GMT\+13:45/)).toBeVisible();
});

it("shows a machine's time bookings on the space's clock", async () => {
  request.mockImplementation(async (path: string) => path.includes("machine-bookings")
    ? { count: 1, next: null, previous: null, results: [{ id: 3, machine_id: 12, machine_name: "Laser A", member_name: "Alice", status: "confirmed",
      starts_at: "2026-12-19T12:30:00Z", ends_at: "2026-12-19T13:30:00Z" }] } : { count: 0, next: null, previous: null, results: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 4, timezone: zone, enabled_modules: ["bookings"], enabled_features: ["machines.time_booking"] } }}>
      <MachineRelatedTab machine={{ id: 12, name: "Laser A", machine_type: { id: 3, slug: "laser", name: "Laser" } } as unknown as Machine}
        makerspaceId={4} canManageMachines onJump={vi.fn()} jumps={[]} />
    </StaffListContext.Provider></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/Dec 20, 2026,? 2:15\sAM GMT\+13:45 – Dec 20, 2026,? 3:15\sAM GMT\+13:45/)).toBeVisible();
});

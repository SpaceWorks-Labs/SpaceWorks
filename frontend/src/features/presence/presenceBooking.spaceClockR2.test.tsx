/** space-clock-r2 F5 (presence): the booking beside a check-in reads on the space's clock and names the zone. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../staff/StaffListContext";
import { PresenceRelatedDialog } from "./PresenceRelatedDialog";

const api = vi.hoisted(() => ({ related: vi.fn() }));
vi.mock("./api", async original => ({ ...(await original<object>()), presenceApi: { related: api.related } }));

it("shows the booking's times on the space's clock", async () => {
  api.related.mockResolvedValue({ event: null, machine_sessions: [], booking: { space_name: "Room 1",
    arrived_at: "2026-12-19T12:30:00Z", starts_at: "2026-12-19T12:30:00Z", ends_at: "2026-12-19T13:30:00Z" } });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: "Pacific/Chatham" } }}>
      <PresenceRelatedDialog makerspaceId={2} accountId={5} name="Ada" onClose={() => {}} /></StaffListContext.Provider></QueryClientProvider>);
  expect(await screen.findByText(/Arrived 02:15\sAM · 02:15\sAM–03:15\sAM GMT\+13:45/)).toBeVisible();
});

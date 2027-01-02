/** Decision 2306: when a machine is expected back is shown and typed on the space's clock. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../../StaffListContext";
import { DowntimePanel } from "./DowntimePanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", () => ({ staffRequest }));

const zone = "Pacific/Chatham";
const downtime = { summary: { days: 30, uptime_percent: 96.25, periods: 1, mean_hours_to_repair: 4.5 }, periods: [
  { id: 2, kind: "offline", reason: "Laser tube", expected_back_at: "2026-12-19T12:30:00Z", started_at: "2026-11-01T09:00:00Z", ended_at: null }] };
const show = (canEdit: boolean) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>
    <DowntimePanel machineId={4} canEdit={canEdit} /></StaffListContext.Provider></QueryClientProvider>);

it("shows when the machine is expected back on the space's clock", async () => {
  staffRequest.mockResolvedValue(downtime);
  show(false);
  expect(await screen.findByText(/Expected back Dec 20, 2026,? 2:15\sAM GMT\+13:45/)).toBeVisible();
});

it("types the expected-back time on the space's clock, across the clock change", async () => {
  staffRequest.mockResolvedValue(downtime);
  show(true);
  const input = await screen.findByLabelText(`Expected back (space time, ${zone})`);
  expect(input).toHaveValue("2026-12-20T02:15");
  fireEvent.change(input, { target: { value: "2027-04-05T09:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save downtime" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machines/4/downtime",
    { method: "PATCH", body: JSON.stringify({ reason: "Laser tube", expected_back_at: "2027-04-04T20:15:00.000Z" }) }));
});

/** space-clock-r2 F2, decision 2339: a form saved without touching its time keeps the stored moment. Berlin's 02:30 on
 *  25 October 2026 comes twice; the stored one is the second (01:30Z), which reading the text back would turn into
 *  the first (00:30Z). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../StaffListContext";
import { DowntimePanel } from "./machine/DowntimePanel";
import { ReturnDueModal } from "./QueuesModals";
import { localDateTimeValue } from "./requestQueueDates";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const zone = "Europe/Berlin";
const second = "2026-10-25T01:30:00Z";

it("keeps the stored due moment when the due dialog is saved unchanged", () => {
  const onSubmit = vi.fn();
  render(<ReturnDueModal row={{ id: 7, return_due_at: second } as never} open pending={false} error="" timeZone={zone}
    onClose={vi.fn()} onSubmit={onSubmit} defaultValue={localDateTimeValue(second, zone)} />);
  expect(screen.getByLabelText(`Return due date and time (space time, ${zone})`)).toHaveValue("2026-10-25T02:30");
  fireEvent.click(screen.getByRole("button", { name: "Save due date" }));
  expect(onSubmit).toHaveBeenCalledWith({ returnDueAt: second });
});

it("keeps the stored expected-back moment when only the reason is edited", async () => {
  staffRequest.mockResolvedValue({ summary: { days: 30, uptime_percent: 96, periods: 1, mean_hours_to_repair: 4 }, periods: [
    { id: 2, kind: "offline", reason: "Laser tube", expected_back_at: second, started_at: "2026-10-01T09:00:00Z", ended_at: null }] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>
      <DowntimePanel machineId={4} canEdit /></StaffListContext.Provider></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "New tube" } });
  fireEvent.click(screen.getByRole("button", { name: "Save downtime" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machines/4/downtime",
    { method: "PATCH", body: JSON.stringify({ reason: "New tube", expected_back_at: second }) }));
});

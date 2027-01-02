/** space-clock-r2 F1: "Expected back" is typed on the space's clock in every form that sets it, and the outage preview
 *  asks with the same instant. Pacific/Chatham: 2026-12-20T02:15 there is 2026-12-19T12:30Z. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";

import type { Machine } from "../machinesApi";
import { OverviewTab } from "../panels/machine/OverviewTab";
import { StaffListContext } from "../StaffListContext";
import type { IssueDetail } from "./repairsApi";
import { ServiceStateDialog } from "./ServiceStateDialog";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../ImageUploader", () => ({ ImageUploader: () => null }));
vi.mock("../panels/MachinePublicSettings", () => ({ MachinePublicSettings: () => null }));
vi.mock("../pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));

const zone = "Pacific/Chatham";
const typed = "2026-12-20T02:15";
const instant = "2026-12-19T12:30:00.000Z";
const label = `Expected back (space time, ${zone})`;
const wrap = (children: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 4, timezone: zone } }}>{children}
  </StaffListContext.Provider></QueryClientProvider>);

it("sends the machine's expected-back time typed on the space's clock", async () => {
  const machine = { id: 4, name: "Laser A", location: "", notes: "", firmware_version: "", camera_feed_url: "", status: "idle",
    usage_hours: "3", is_active: true, image_url: null, machine_type: { id: 7, name: "Laser cutters" } } as unknown as Machine;
  staffRequest.mockResolvedValue(machine);
  wrap(<OverviewTab machine={machine} makerspaceId={4} canManageMachines={false} canEdit={false} canOperate canRetire={false} canUnretire={false} />);
  fireEvent.change(screen.getByLabelText("Machine status"), { target: { value: "offline" } });
  fireEvent.change(screen.getByLabelText(label), { target: { value: typed } });
  fireEvent.click(screen.getByRole("button", { name: "Set status" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machines/4/set-status",
    { method: "POST", body: JSON.stringify({ status: "offline", expected_back_at: instant }) }));
});

it("takes a room out of service until the space's time, and previews the outage with that instant", async () => {
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { state: "out_of_service:block", outage_id: 1, affected_bookings: [] }
    : { already_out_of_service: false, booking_count: 0, bookings: [], events: [], other_event_bookings: 0 });
  wrap(<ServiceStateDialog makerspaceId={4} onClose={() => {}}
    issue={{ id: 1, title: "Leak", subject_type: "bookable_space", subject_id: 6, subject_label: "Room 1" } as IssueDetail} />);
  fireEvent.change(await screen.findByLabelText(label), { target: { value: typed } });
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
    `/admin/makerspaces/4/room-outages/impact?room_id=6&expected_back_at=${encodeURIComponent(instant)}`, expect.anything()));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({ method: "POST",
    body: expect.stringContaining(`"expected_back_at":"${instant}"`) })));
});

it("does not set the status while the expected-back time is no date (space-clock-r6 F1)", async () => {
  staffRequest.mockReset();
  const machine = { id: 4, name: "Laser A", location: "", notes: "", firmware_version: "", camera_feed_url: "", status: "idle",
    usage_hours: "3", is_active: true, image_url: null, machine_type: { id: 7, name: "Laser cutters" } } as unknown as Machine;
  staffRequest.mockResolvedValue(machine);
  wrap(<OverviewTab machine={machine} makerspaceId={4} canManageMachines={false} canEdit={false} canOperate canRetire={false} canUnretire={false} />);
  fireEvent.change(screen.getByLabelText("Machine status"), { target: { value: "offline" } });
  fireEvent.change(screen.getByLabelText(label), { target: { value: "20266-12-20T02:15" } });
  fireEvent.click(screen.getByRole("button", { name: "Set status" }));
  expect(await screen.findByText("Enter a valid date")).toBeVisible();
  expect(staffRequest.mock.calls.filter(([path]) => String(path).endsWith("/set-status"))).toEqual([]);
});

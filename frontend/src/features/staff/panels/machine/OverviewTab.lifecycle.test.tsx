import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import type { Machine } from "../../machinesApi";
import { machineRefusalText } from "../../machineRefusals";
import { OverviewTab } from "./OverviewTab";

// UI-EDIT-A 1.0.0: FLOW-MACH decisions 1124/1131 in the machine overview. A retired machine is read-only with the reason
// (PATCH answers 409 machine_retired); retiring a machine with live work explains what still needs it.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("../../ImageUploader", () => ({ ImageUploader: () => <p>photo uploader</p> }));
vi.mock("../MachinePublicSettings", () => ({ MachinePublicSettings: () => null }));

const machine = { id: 4, name: "Laser A", location: "", notes: "", firmware_version: "", camera_feed_url: "", status: "idle",
  usage_hours: "3", is_active: true, image_url: null, machine_type: { id: 7, name: "Laser cutters" } } as unknown as Machine;
function mount(row: Machine, props: Partial<{ canRetire: boolean; canUnretire: boolean; pricing: boolean }> = {}) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  client.setQueryData(["staff", "makerspaces"], [{ id: 1, enabled_modules: ["machines"],
    enabled_features: ["charges.enabled", "charges.machines", ...(props.pricing ? ["charges.pricing"] : [])] }]);
  const view = render(<QueryClientProvider client={client}><OverviewTab machine={row} makerspaceId={1}
    canManageMachines canEdit canOperate canRetire={props.canRetire ?? false} canUnretire={props.canUnretire ?? false} /></QueryClientProvider>);
  return { ...view, client };
}
beforeEach(() => { staffRequest.mockReset(); });

it("offers the machine overview price override only while charges.pricing is on", async () => {
  const path = "/admin/makerspace/1/pricing/overrides/machine/4";
  staffRequest.mockResolvedValue({ currency: "inr", editable: false, components: [
    { component: "per_hour", label: "Hourly fee", mode: "inherit", effective_amount: "100.00", effective_source: "default", unit: "hour" },
  ] });
  const off = mount(machine);
  expect(screen.getByRole("textbox", { name: "Name" })).toBeEnabled();
  expect(screen.queryByRole("heading", { name: "Price" })).toBeNull();
  expect(staffRequest).not.toHaveBeenCalledWith(path);
  off.unmount();

  mount(machine, { pricing: true });
  expect(await screen.findByRole("heading", { name: "Price" })).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith(path);
});

describe("machine edits by lifecycle state", () => {
  it("an active machine's details, photo and status are editable", () => {
    mount(machine);
    expect(screen.getByRole("textbox", { name: "Name" })).toBeEnabled();
    expect(screen.getByText("photo uploader")).toBeInTheDocument();
    expect(screen.getByLabelText("Machine status")).toBeEnabled();
  });

  it("a retired machine is read-only and says how to change it", () => {
    mount({ ...machine, is_active: false } as Machine, { canUnretire: true });
    expect(screen.getByRole("textbox", { name: "Name" })).toBeDisabled();
    expect(screen.getByLabelText("Machine status")).toBeDisabled();
    expect(screen.queryByText("photo uploader")).not.toBeInTheDocument();
    expect(screen.getByText(/This machine is retired, so its details and status are read-only\. Reactivate it/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Reactivate/ })).toBeInTheDocument();
  });

  it("invalidates downtime and lockout state after retirement", async () => {
    staffRequest.mockResolvedValue({ ...machine, status: "offline", is_active: false });
    const { client } = mount(machine, { canRetire: true });
    const downtime = ["machine-downtime", 4];
    const lockout = ["machine-lockout", 4];
    client.setQueryData(downtime, {});
    client.setQueryData(lockout, {});
    fireEvent.click(screen.getByRole("button", { name: /^Retire/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Retire" }));
    await waitFor(() => expect(client.getQueryState(downtime)?.isInvalidated).toBe(true));
    expect(client.getQueryState(lockout)?.isInvalidated).toBe(true);
  });

  it("explains a retire refused for live work in plain words", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(409, { code: "machine_has_live_work", detail: "raw", booking_ids: [1, 2], service_request_ids: [9] }));
    mount(machine, { canRetire: true });
    fireEvent.click(screen.getByRole("button", { name: /^Retire/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Retire" }));
    expect(await screen.findByText(/Still waiting on it: 2 upcoming bookings and 1 active job\. Resolve them first, then retire it\./)).toBeInTheDocument();
  });
});

describe("FLOW-MACH refusal copy", () => {
  it.each([
    [{ code: "machine_retired", detail: "raw" }, /retired, so it can't be changed\. Reactivate it first/],
    [{ code: "space_has_live_bookings", detail: "raw", count: 3, booking_ids: [1, 2, 3] }, /3 upcoming bookings still use this space/],
    [{ code: "space_has_live_bookings", detail: "raw", count: 1, booking_ids: [1] }, /1 upcoming booking still uses this space/],
    [{ code: "machine_has_live_work", detail: "raw", booking_ids: [], service_request_ids: [4] }, /Still waiting on it: 1 active job./],
  ])("409 %o", (body, copy) => expect(machineRefusalText(new StructuredApiError(409, body))).toMatch(copy));

  it("keeps an unknown refusal's own message", () => expect(machineRefusalText(new StructuredApiError(400, { detail: "Machine is retired." }))).toBe("Machine is retired."));
});

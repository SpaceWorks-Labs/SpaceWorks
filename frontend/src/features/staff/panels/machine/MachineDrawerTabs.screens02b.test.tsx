import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import type { Machine } from "../../machinesApi";
import { DowntimePanel } from "./DowntimePanel";
import { LinkedJob } from "./LinkedJob";
import { MachineDrawer } from "./MachineDrawer";
import { MachineGlance } from "./MachineGlance";
import { MachineReminderPolicy } from "./MachineReminderPolicy";
import { MaintenanceSchedules } from "./MaintenanceSchedules";
import { MaintenanceTab } from "./MaintenanceTab";
import { OverviewTab } from "./OverviewTab";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../ImageUploader", () => ({ ImageUploader: () => null }));
vi.mock("../MachinePublicSettings", () => ({ MachinePublicSettings: () => null }));
vi.mock("../../pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));

const wrap = (node: ReactNode) => <QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>;
let client: QueryClient;
const empty = { count: 0, next: null, previous: null, results: [] };
const machine = { id: 4, name: "Laser A", location: "Bay 1", notes: "", firmware_version: "", camera_feed_url: "", status: "idle", usage_hours: "3",
  is_active: true, image_url: null, can_operate: true, can_edit: true, can_delegate: false, machine_type: { id: 7, name: "Laser cutters", slug: "laser" } } as unknown as Machine;
beforeEach(() => { staffRequest.mockReset(); client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); });

describe("OverviewTab keeps what is typed (screens-02b F3)", () => {
  const tab = (row: Machine) => wrap(<OverviewTab machine={row} makerspaceId={1} canManageMachines={false} canEdit canOperate canRetire={false} canUnretire={false} />);

  it("keeps typed notes and a chosen status when the machine is read again, and shows the new values elsewhere", () => {
    const { rerender } = render(tab(machine));
    fireEvent.change(screen.getByLabelText("Notes", { selector: "input, textarea, select" }), { target: { value: "Lens replaced" } });
    fireEvent.change(screen.getByLabelText("Machine status", { selector: "input, textarea, select" }), { target: { value: "maintenance" } });
    rerender(tab({ ...machine, location: "Bay 2", usage_hours: "4" } as Machine));
    expect(screen.getByLabelText("Notes", { selector: "input, textarea, select" })).toHaveValue("Lens replaced");
    expect(screen.getByLabelText("Machine status", { selector: "input, textarea, select" })).toHaveValue("maintenance");
    expect(screen.getByLabelText("Location", { selector: "input, textarea, select" })).toHaveValue("Bay 2");
  });

  it("goes back to the saved values on Discard", () => {
    render(tab(machine));
    fireEvent.change(screen.getByLabelText("Location", { selector: "input, textarea, select" }), { target: { value: "Bay 9" } });
    fireEvent.click(screen.getByRole("button", { name: /Discard/ }));
    expect(screen.getByLabelText("Location", { selector: "input, textarea, select" })).toHaveValue("Bay 1");
  });
});

describe("MachineGlance never claims all is well after a failed check (screens-02b F4)", () => {
  it("names the failure and asks the failed check again", async () => {
    let up = false;
    staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("maintenance/schedules") && !up) throw new StructuredApiError(503, { detail: "Down" });
      return path.endsWith("/consumables") ? [] : empty;
    });
    render(wrap(<MachineGlance machine={machine} makerspaceId={5} tabs={["Overview", "Consumables", "Maintenance", "Sessions"]} onJump={vi.fn()} maintenanceAllowed sessionsShown />));
    expect(await screen.findByText("Some checks could not be loaded.")).toBeVisible();
    await screen.findByText("None linked");
    expect(screen.queryByText("Nothing needs attention on this machine.")).toBeNull();
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Nothing needs attention on this machine.")).toBeVisible();
  });
});

describe("MaintenanceTab (screens-02b F7, S4)", () => {
  const schedule = { id: 1, machine_id: 4, description: "Clean the optics", interval_days: 1, trigger: "both", usage_hours: "1", job_count: 2, anchor: "calendar",
    next_due: "2026-12-01", is_active: true, overdue: false, blocks_use: true };

  it("completes a schedule in a dialog, and pages to a machine's older entries (r2 F6)", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("maintenance/schedules") ? { ...empty, count: 1, results: [schedule] }
      : path.includes("maintenance") && path.includes("log") ? { ...empty, count: 150, results: [{ id: 5, summary: path.endsWith("?page=2") ? "First belt" : "Belt changed", performed_at: "2026-12-01T00:00:00Z", parts_note: "", documents: [], cost: null }] }
        : path.endsWith("/downtime") ? { summary: { days: 30, uptime_percent: 100, periods: 0, mean_hours_to_repair: null }, periods: [] }
          : path.endsWith("/lockout") ? { locked: false, schedules: [] } : empty);
    render(wrap(<MaintenanceTab makerspaceId={1} machineId={4} canEdit canOperate enabled retired={false} />));
    fireEvent.click(await screen.findByRole("button", { name: "Complete" }));
    const dialog = screen.getByRole("dialog", { name: "Complete scheduled maintenance" });
    expect(within(dialog).getByLabelText("Summary")).toHaveValue("Clean the optics");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("Belt changed")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("First belt")).toBeVisible();
    expect(screen.queryByText("Belt changed")).toBeNull();
  });

  it("writes the interval and the usage rule as whole sentences with the right plural (F22)", () => {
    render(wrap(<MaintenanceSchedules makerspaceId={1} machineId={4} schedules={[schedule] as never} canEdit retired={false} onComplete={vi.fn()} />));
    expect(screen.getByText(/Usage: 1 hour or 2 jobs\./)).toHaveTextContent(/Every day \(fixed calendar\)/);
  });
});

describe("a deep link to a tab the person cannot open (screens-02b F12)", () => {
  it("falls back to Overview instead of an empty panel", async () => {
    staffRequest.mockImplementation(async (path: string) => path === "/admin/machines/4" ? { ...machine, can_operate: false, can_edit: false } : path.endsWith("/consumables") ? [] : empty);
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/?detail_tab=Maintenance"]}>
      <MachineDrawer machineId={4} makerspaceId={1} canManageMachines={false} maintenanceEnabled onClose={vi.fn()} /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByRole("tab", { name: "Overview", selected: true })).toBeVisible();
    expect(screen.getByLabelText("Location", { selector: "input, textarea, select" })).toHaveValue("Bay 1");
  });
});

describe("a linked job that failed to load (screens-02b F20)", () => {
  it("offers a retry for a server failure and blames access only for a refusal", async () => {
    staffRequest.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Down" })).mockResolvedValue({ id: 8, title: "Gear", status: "accepted" });
    const { unmount } = render(wrap(<LinkedJob jobId={8} />));
    expect(await screen.findByText("Couldn't load this job. Try again.")).toBeVisible();
    expect(screen.queryByText(/outside your machines/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Retry|Try again/ }));
    expect(await screen.findByRole("heading", { name: "Gear" })).toBeInTheDocument();
    unmount();
    client.clear();
    staffRequest.mockReset().mockRejectedValue(new StructuredApiError(404, { detail: "Not found." }));
    render(wrap(<LinkedJob jobId={8} />));
    expect(await screen.findByText("Couldn't load this job. It may be outside your machines.")).toBeVisible();
  });
});

describe("\"Saved\" goes away on the next edit (screens-02b F28)", () => {
  it("in the reminder policy", async () => {
    staffRequest.mockResolvedValue({ cert_reminder_days: null, reminder_lead_days: 3, grace_days: null });
    render(wrap(<MachineReminderPolicy makerspaceId={1} machineTypeId={3} />));
    fireEvent.click(await screen.findByRole("button", { name: "Save policy" }));
    await screen.findByText("Policy saved.");
    fireEvent.change(screen.getByLabelText(/Maintenance lead days/), { target: { value: "9" } });
    await waitFor(() => expect(screen.queryByText("Policy saved.")).toBeNull());
  });

  it("in the open downtime period", async () => {
    staffRequest.mockResolvedValue({ summary: { days: 30, uptime_percent: 96, periods: 1, mean_hours_to_repair: null },
      periods: [{ id: 2, kind: "offline", reason: "Tube", expected_back_at: null, started_at: "2026-11-01T09:00:00Z", ended_at: null }] });
    render(wrap(<DowntimePanel machineId={4} canEdit />));
    fireEvent.click(await screen.findByRole("button", { name: "Save downtime" }));
    await screen.findByText("Saved.");
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Waiting for a part" } });
    await waitFor(() => expect(screen.queryByText("Saved.")).toBeNull());
  });
});

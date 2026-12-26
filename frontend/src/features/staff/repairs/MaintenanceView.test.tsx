import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Makerspace } from "../panels/shared";
import { MaintenanceView } from "./MaintenanceView";
import { answers } from "../../../test/lostAnswers";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest }));
vi.mock("./subjectsApi", () => ({ useSubjectOptions: () => ({ options: [], loading: false }) }));
vi.mock("../panels/machine/MaintenanceFeedControl", () => ({ MaintenanceFeedControl: () => <p>Maintenance calendar control</p> }));

const schedule = (patch = {}) => ({ id: 5, subject_type: "inventory_product", subject_id: 3, subject_label: "Drill press",
  description: "Oil the column", interval_days: 30, next_due: "2099-01-10", is_active: true, ...patch });
const itemFeatures = ["loans.enabled", "inventory.maintenance"];
const tree = (client: QueryClient, manager: boolean, features: string[]) => <QueryClientProvider client={client}>
  <MaintenanceView makerspace={{ id: 4, enabled_features: features } as Makerspace} manager={manager} /></QueryClientProvider>;
const show = (manager: boolean, features = itemFeatures) =>
  render(tree(new QueryClient({ defaultOptions: { queries: { retry: false } } }), manager, features));

beforeEach(() => { staffRequest.mockReset(); });

describe("MaintenanceView schedule edit", () => {
  it("shows cached item schedules only while inventory.maintenance is on", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    const roomFeatures = ["bookings.room_maintenance"];
    const room = schedule({ id: 6, subject_type: "bookable_space", subject_label: "Meeting room", description: "Check room lights" });
    client.setQueryData(["repairs", "maintenance", 4], { machine_schedules: [], schedules: [schedule(), room] });
    const view = render(tree(client, true, roomFeatures));
    expect(screen.getByText("Check room lights")).toBeVisible();
    expect(screen.queryByText("Oil the column")).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit schedule: Oil the column" })).toBeNull();

    view.rerender(tree(client, true, [...roomFeatures, ...itemFeatures]));
    expect(screen.getByText("Oil the column")).toBeVisible();
    expect(screen.getByRole("button", { name: "Edit schedule: Oil the column" })).toBeVisible();
  });

  it("edits an item schedule with PATCH subject-maintenance", async () => {
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method
      ? schedule({ interval_days: 14 }) : { machine_schedules: [], schedules: [schedule()] }));
    show(true);
    fireEvent.click(await screen.findByRole("button", { name: "Edit schedule: Oil the column" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Every (days)"), { target: { value: "14" } });
    fireEvent.click(within(dialog).getByLabelText("Active (untick to pause)"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save schedule" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/subject-maintenance/5", { method: "PATCH",
      body: JSON.stringify({ description: "Oil the column", interval_days: 14, next_due: "2099-01-10", is_active: false }) }));
  });

  it("shows paused schedules to managers only, and no Edit to technicians", async () => {
    staffRequest.mockResolvedValue({ machine_schedules: [], schedules: [schedule(), schedule({ id: 6, description: "Belt check", is_active: false })] });
    const { unmount } = show(true);
    expect(await screen.findByText("Belt check")).toBeInTheDocument();
    expect(screen.getByText("Paused")).toBeInTheDocument();
    unmount();
    show(false);
    expect(await screen.findByText("Oil the column")).toBeInTheDocument();
    expect(screen.queryByText("Belt check")).toBeNull();
    expect(screen.queryByRole("button", { name: /Edit schedule/ })).toBeNull();
  });
});

describe("MaintenanceView calendar feed (decision 220(d)3)", () => {
  const due = { id: 8, machine_id: 2, machine_name: "Laser A", description: "Align mirrors", next_due: "2099-01-10" };

  it("offers a covering technician the feed for the machines they cover", async () => {
    staffRequest.mockResolvedValue({ machine_schedules: [due], schedules: [] });
    show(false, ["maintenance.calendar_feed"]);
    expect(await screen.findByText("Maintenance calendar control")).toBeInTheDocument();
  });

  it("hides it with the feed switched off or no covered machines", async () => {
    staffRequest.mockResolvedValue({ machine_schedules: [due], schedules: [] });
    const { unmount } = show(false, []);
    expect(await screen.findByText("Align mirrors")).toBeInTheDocument();
    expect(screen.queryByText("Maintenance calendar control")).toBeNull();
    unmount();
    staffRequest.mockResolvedValue({ machine_schedules: [], schedules: [schedule()] });
    show(false, ["maintenance.calendar_feed", ...itemFeatures]);
    expect(await screen.findByText("Oil the column")).toBeInTheDocument();
    expect(screen.queryByText("Maintenance calendar control")).toBeNull();
  });
});

it("money-once: the same run after a lost answer keeps its key, and the list is loaded again", async () => {
  const sent = answers(staffRequest, "/admin/subject-maintenance/5/run", ["lost", {}], () => ({ machine_schedules: [], schedules: [schedule()] }));
  show(true);
  fireEvent.click(await screen.findByRole("button", { name: /^Oil the column/ }));
  const dialog = within(await screen.findByRole("dialog"));
  fireEvent.change(dialog.getByLabelText("What was done"), { target: { value: "Oiled" } });
  fireEvent.change(dialog.getByLabelText("Cost (optional)"), { target: { value: "30" } });
  const reads = staffRequest.mock.calls.length;
  fireEvent.click(dialog.getByRole("button", { name: "Log maintenance" }));
  expect(await dialog.findByText(/Your change may already be saved/)).toBeInTheDocument();
  await waitFor(() => expect(staffRequest.mock.calls.length).toBeGreaterThan(reads + 1));
  fireEvent.click(dialog.getByRole("button", { name: "Log maintenance" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(sent.keys()[1]).toBe(sent.keys()[0]);
});

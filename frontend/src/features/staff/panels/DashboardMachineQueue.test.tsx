import { setRouteSessionContext } from "../../../lib/api/sessionContext";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { DashboardMachineQueue, isDashboardMachineQueue } from "./DashboardMachineQueue";
const { staffRequest, getMachineTypes } = vi.hoisted(() => ({ staffRequest: vi.fn(), getMachineTypes: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));
vi.mock("../machinesApi", () => ({ getMachineTypes, machineKeys: { types: (id: number) => ["types", id] }, collectionResults: (rows: unknown[]) => rows ?? [] }));
function mount(queue: string, enabled = true) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[`/m/forge/admin/machines?work_queue=${queue}&page=2`]}><DashboardMachineQueue makerspaceId={7} slug="forge" single={false} guest={false} enabled={enabled} /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { setRouteSessionContext("person"); staffRequest.mockReset(); getMachineTypes.mockReset(); });
it("recognizes only explicit work queues from URL state", () => {
  expect(isDashboardMachineQueue("maintenance_overdue")).toBe(true);
  expect(isDashboardMachineQueue("toString")).toBe(false);
  expect(isDashboardMachineQueue("__proto__")).toBe(false);
});
it("filters print jobs by status and the global built-in type ID, excluding a tenant slug collision", async () => {
  getMachineTypes.mockResolvedValue([{ id: 99, slug: "3d_printer", is_builtin: false, makerspace: 7 }, { id: 3, slug: "3d_printer", is_builtin: true, makerspace: null, name: "3D printer" }]);
  staffRequest.mockResolvedValue({ count: 25, next: null, previous: "p1", results: [{ id: 1, title: "Gear", status: "pending" }] });
  mount("pending_prints");
  expect(await screen.findByText("Gear")).toBeVisible();
  expect(screen.getByText("Pending")).toBeVisible();
  // The job list is the standard page envelope (decision 2096): the URL's page is requested and a pager is shown.
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/machine-service/requests?status=pending&machine_type_id=3&page=2");
  expect(screen.getByRole("navigation", { name: "Pagination" })).toHaveTextContent("Page 2 of 2");
});
it("opens the dashboard's machine-job tiles as a queue of every machine type, each job linking to its detail", async () => {
  for (const key of ["jobs_to_review", "jobs_in_progress", "jobs_awaiting_collection"]) expect(isDashboardMachineQueue(key)).toBe(true);
  getMachineTypes.mockResolvedValue([]);
  staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 41, title: "Laser coasters", status: "pending" }] });
  mount("jobs_to_review");
  expect(await screen.findByRole("link", { name: /Laser coasters/ })).toHaveAttribute("href", "/m/forge/admin/machines?job=41");
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/machine-service/requests?status=pending&page=2");
  expect(screen.queryByText(/No built-in printer type/)).toBeNull();
});
it("uses the paginated, server-scoped overdue list and links to its machine's maintenance tab", async () => {
  staffRequest.mockResolvedValue({ count: 30, results: [{ id: 5, machine_id: 9, machine_name: "Laser", description: "Clean optics", next_due: "2026-10-01" }] });
  mount("maintenance_overdue");
  expect(await screen.findByRole("link", { name: /Laser: Clean optics/ })).toHaveAttribute("href", "/m/forge/admin/machines?machine=9&detail_tab=Maintenance");
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/maintenance-overdue?page=2");
  expect(getMachineTypes).not.toHaveBeenCalled();
});
it("makes no module-off queue requests", async () => {
  mount("pending_prints", false);
  expect(await screen.findByRole("alert")).toHaveTextContent("module is disabled");
  await waitFor(() => expect(staffRequest).not.toHaveBeenCalled()); expect(getMachineTypes).not.toHaveBeenCalled();
});
it("hides an already-cached maintenance list when its module becomes disabled", () => {
  const client = new QueryClient();
  client.setQueryData(["dashboard-maintenance-queue", 7, 1], { count: 1, results: [{ id: 5, machine_id: 9, machine_name: "Private laser", description: "Clean optics", next_due: "2026-10-01" }] });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/admin/machines?work_queue=maintenance_overdue"]}>
    <DashboardMachineQueue makerspaceId={7} single guest={false} enabled={false} />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByRole("alert")).toHaveTextContent("module is disabled");
  expect(screen.queryByText(/Private laser/)).not.toBeInTheDocument();
  expect(staffRequest).not.toHaveBeenCalled();
});
it("reads the due date as one sentence (screens-06-r2 F7)", async () => {
  const soon = new Date(); soon.setDate(soon.getDate() + 2);
  staffRequest.mockResolvedValue({ count: 30, results: [{ id: 5, machine_id: 9, machine_name: "Laser", description: "Clean optics", next_due: soon.toISOString() }] });
  mount("maintenance_overdue");
  expect((await screen.findByText("in 2 days")).parentElement).toHaveTextContent("Due in 2 days");
});

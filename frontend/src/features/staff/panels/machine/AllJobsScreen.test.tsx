import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AllowedTabsContext } from "../../areaOverview/allowedTabsContext";
import { AllJobsScreen, groupJobs } from "./AllJobsScreen";
import { LinkedJob } from "./LinkedJob";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const laser = { id: 7, slug: "laser", name: "Laser cutters" };
const printer = { id: 8, slug: "printer", name: "3D printers" };
const machines = [
  { id: 1, name: "Laser A", machine_type: laser, is_active: true },
  { id: 2, name: "Laser B", machine_type: laser, is_active: true },
  { id: 3, name: "Prusa", machine_type: printer, is_active: true },
] as never[];
const job = (id: number, title: string, type: string, machine: { id: number; name: string } | null, member = { id: 40, display: "Asha" }, status = "pending") => ({
  id, title, status, machine_type: type, machine: null, assigned_machine: machine ? { ...machine, status: "idle" } : null,
  requester: { ...member, username: member.display.toLowerCase() }, requester_name: member.display, created_at: "2026-11-01T09:00:00Z",
});
const jobs = [
  job(1, "Sign", "laser", { id: 1, name: "Laser A" }),
  job(2, "Coaster", "laser", { id: 2, name: "Laser B" }, { id: 41, display: "Ravi" }),
  job(3, "Bracket", "printer", null),
  job(4, "Old box", "laser", { id: 1, name: "Laser A" }, undefined, "collected"),
];

const ACTIVE = ["pending", "changes_requested", "quoted", "accepted", "in_progress", "completed", "failed"];
const ACTIVE_PARAM = `status=${ACTIVE.join(",")}`;
type Row = ReturnType<typeof job>;
/** A stand-in for the server (paged-lists-r1 F1): it narrows by every filter and counts each status. */
function serve(path: string, all: Row[] = jobs) {
  const params = new URL(path, "http://test").searchParams;
  const term = (params.get("q") ?? "").toLowerCase();
  const narrowed = all.filter(row => {
    const on = row.assigned_machine?.id ?? null;
    const machine = params.get("job_machine");
    return (!machine || (machine === "none" ? on === null : String(on) === machine))
      && (!params.get("requester") || String(row.requester.id) === params.get("requester"))
      && (!term || row.title.toLowerCase().includes(term) || row.requester_name.toLowerCase().includes(term) || `#${row.id}` === term);
  });
  const wanted = params.get("status")?.split(",");
  const results = wanted ? narrowed.filter(row => wanted.includes(row.status)) : narrowed;
  const statuses: Record<string, number> = {};
  for (const row of narrowed) statuses[row.status] = (statuses[row.status] ?? 0) + 1;
  return { count: results.length, next: null, previous: null, results, counts: { statuses, total: narrowed.length, unpaid: 0 } };
}

function Where() { const location = useLocation(); return <p data-testid="where">{location.search}</p>; }
function show(node: React.ReactNode, entry = "/admin/machines?view=jobs", tabs: string[] = ["machines"]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[entry]}><AllowedTabsContext.Provider value={tabs}>{node}<Where /></AllowedTabsContext.Provider></MemoryRouter>
  </QueryClientProvider>);
}

describe("All jobs across machine types (A15)", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation(async (path: string) => String(path).includes("saved-views")
      ? { count: 0, next: null, previous: null, results: [] } : serve(String(path)));
  });

  it("groups by type then machine with unassigned jobs last", () => {
    const groups = groupJobs(jobs as never[], machines);
    expect(groups.map(group => [group.label, group.count])).toEqual([["3D printers", 1], ["Laser cutters", 3]]);
    expect(groups[1].machines.map(row => row.label)).toEqual(["Laser A", "Laser B"]);
    expect(groups[0].machines[0].label).toBe("No machine yet");
  });

  it("reads every type from one request, hides finished jobs by default and keeps saved views", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />);
    expect(await screen.findByText("Sign")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/5/machine-service/requests?counts=true&page=1&${ACTIVE_PARAM}`);
    expect(screen.queryByText("Old box")).toBeNull();
    const laserGroup = screen.getByText("Laser cutters").closest("details")!;
    expect(within(laserGroup).getByRole("region", { name: "Laser B" })).toHaveTextContent("Coaster");
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/5/saved-views?entity=machine_jobs&page=1"));
  });

  it("filters by machine and member from the URL", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_machine=1&jobs_member=40");
    expect(await screen.findByText("Sign")).toBeVisible();
    expect(screen.queryByText("Coaster")).toBeNull();
    expect(screen.queryByText("Bracket")).toBeNull();
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/5/machine-service/requests?counts=true&page=1&${ACTIVE_PARAM}&job_machine=1&requester=40`);
  });

  it("opens a job with ?job= so the detail drawer shows it", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />);
    (await screen.findByText("Sign")).click();
    await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("job=1"));
  });

  it("shows the status queues as tabs with counts and switches queue in the URL (DEEP-UX-4)", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />);
    expect(await screen.findByRole("tab", { name: "Active 3" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Collected 1" }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("jobs_status=collected"));
    expect(await screen.findByText("Old box")).toBeVisible();
    expect(screen.queryByText("Sign")).toBeNull();
  });

  it("finds a job by member name or job number", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_q=ravi");
    expect(await screen.findByText("Coaster")).toBeVisible();
    expect(screen.queryByText("Sign")).toBeNull();
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/5/machine-service/requests?counts=true&page=1&${ACTIVE_PARAM}&q=ravi`);
  });

  it("filters, searches and counts on the server, so a tab covers every page and starts again at page 1 (paged-lists-r1)", async () => {
    // 30 collected jobs: more than one page, counted by the server rather than from the rows on screen.
    const many = [jobs[0], ...Array.from({ length: 30 }, (_, n) => job(100 + n, `Tray ${n}`, "laser", { id: 1, name: "Laser A" }, undefined, "collected"))];
    staffRequest.mockImplementation(async (path: string) => String(path).includes("saved-views")
      ? { count: 0, next: null, previous: null, results: [] } : { ...serve(String(path), many), next: "p-next" });
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_page=2");
    expect(await screen.findByRole("tab", { name: "Collected 30" })).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/5/machine-service/requests?counts=true&page=2&${ACTIVE_PARAM}`);
    fireEvent.click(screen.getByRole("tab", { name: "Collected 30" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/5/machine-service/requests?counts=true&page=1&status=collected"));
    expect(screen.getByTestId("where").textContent).not.toContain("jobs_page");
    expect(await screen.findByText("Tray 0")).toBeVisible();
    fireEvent.click(within(screen.getByRole("navigation", { name: "Pagination" })).getByRole("button", { name: "Next" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/5/machine-service/requests?counts=true&page=2&status=collected"));
  });

  it("opens the Active tab for an unknown jobs_status rather than sending it (paged-lists-r2 F3)", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_status=bogus");
    expect(await screen.findByText("Sign")).toBeVisible();
    expect(screen.getByRole("tab", { name: "Active 3" })).toHaveAttribute("aria-selected", "true");
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/5/machine-service/requests?counts=true&page=1&${ACTIVE_PARAM}`);
    expect(staffRequest.mock.calls.map(([path]) => String(path)).filter(path => path.includes("bogus"))).toEqual([]);
  });

  it("says when the server could not check every requester-name match, above the rows, and only then (paged-lists-r3 F1, r4)", async () => {
    staffRequest.mockImplementation(async (path: string) => String(path).includes("saved-views")
      ? { count: 0, next: null, previous: null, results: [] }
      : { ...serve(String(path)), search_incomplete: /q=(ravi|zebedee)/.test(String(path)) });
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_q=ravi");
    const notice = (await screen.findByText(/^Too many jobs match this name to check them all/)).closest("[role=status]");
    expect(notice).not.toBeNull();
    // r4: the notice sits above the list, so a full page cannot look complete.
    expect(notice!.compareDocumentPosition(await screen.findByText("Coaster")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    cleanup();
    // A capped search that leaves no rows still says so, beside the filtered-empty state.
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_q=zebedee");
    expect(await screen.findByText("No jobs match these filters.")).toBeVisible();
    expect(screen.getByText(/^Too many jobs match this name to check them all/)).toBeVisible();
    cleanup();
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_q=sign");
    expect(await screen.findByText("Sign")).toBeVisible();
    expect(screen.queryByText(/Too many jobs match this name/)).toBeNull();
  });

  it("shows a filtered empty state with a way back", async () => {
    show(<AllJobsScreen makerspaceId={5} machines={machines} onBack={vi.fn()} />, "/admin/machines?view=jobs&jobs_q=nothing");
    expect(await screen.findByText("No jobs match these filters.")).toBeVisible();
  });
});

describe("job detail drawer (A18)", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("shows the job's facts with the machine as a deep link", async () => {
    staffRequest.mockResolvedValue({ ...jobs[0], description: "Engrave the sign.", estimated_minutes: 30 });
    show(<LinkedJob jobId={1} />, "/m/lab/admin/machines?job=1");
    expect(await screen.findByText("Engrave the sign.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Laser A" })).toHaveAttribute("href", "/m/lab/admin/machines?machine=1");
    expect(screen.getByText("Asha")).toBeVisible();
  });

  it("keeps the machine as plain text when Machines is not open to this person", async () => {
    staffRequest.mockResolvedValue(jobs[0]);
    show(<LinkedJob jobId={1} />, "/m/lab/admin/machines?job=1", []);
    expect(await screen.findByText("Laser A")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Laser A" })).toBeNull();
  });
});

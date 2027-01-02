import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AllowedTabsContext } from "../areaOverview/allowedTabsContext";
import { IssueQueue, repairQueueQuery } from "./IssueQueue";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", source: "staff", title: "Lens cracked",
  state: "reported", priority: "normal", quote_state: "none", reporter_name: "", assignees: [], work_order_id: null,
  created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T10:00:00Z", fixed_at: null, closed_at: null };
const counts = { reported: 2, triaged: 1, assigned: 0, in_progress: 3, fixed: 4, closed: 1, rejected: 0 };
const calls = () => staffRequest.mock.calls.map(([path]) => String(path));

function show(entry = "/admin/repairs", tabs = ["machines"]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[entry]}><AllowedTabsContext.Provider value={tabs}>
      <IssueQueue makerspace={{ id: 3 } as never} mine={false} canOpen={false} onOpen={vi.fn()} />
    </AllowedTabsContext.Provider></MemoryRouter></QueryClientProvider>);
}

describe("repairs queues (DEEP-UX-4)", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation(async (path: string) => path.includes("saved-views")
      ? { count: 0, next: null, previous: null, results: [] }
      : { count: 1, next: null, previous: null, results: [issue], state_counts: counts });
  });

  it("counts every queue from the server's state counts", async () => {
    show();
    expect(await screen.findByRole("tab", { name: "Open 6" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "New reports 2" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Being fixed 4" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Fixed and closed 5" })).toBeInTheDocument();
  });

  it("sends area and assigned-to-me from the URL", async () => {
    show("/admin/repairs?rp_state=working&rp_area=rooms&rp_assigned=me");
    await waitFor(() => expect(calls()).toContain("/admin/makerspaces/3/issues?state=triaged,assigned,in_progress&page=1&area=rooms&assigned=me"));
  });

  it("links the repaired machine when the viewer can open machines, and says who is on it", async () => {
    show();
    expect(await screen.findByRole("link", { name: "Open Laser A" })).toHaveAttribute("href", expect.stringContaining("machine=2"));
    expect(screen.getByText(/Not assigned yet/)).toBeInTheDocument();
  });

  it("hides the subject link from a viewer without that console tab", async () => {
    show("/admin/repairs", []);
    await screen.findByText("Lens cracked");
    expect(screen.queryByRole("link", { name: "Open Laser A" })).toBeNull();
  });

  it("switches queue from a tab", async () => {
    show();
    fireEvent.click(await screen.findByRole("tab", { name: "Fixed and closed 5" }));
    await waitFor(() => expect(calls()).toContain("/admin/makerspaces/3/issues?state=fixed,closed,rejected&page=1"));
  });

  it("builds the same query for any list that reuses a queue", () => {
    expect(repairQueueQuery({ state: "reported", page: 2 })).toBe("state=reported&page=2");
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getStaffAccess } from "../staffAccess";
import { AccountabilityPanel } from "../panels/AccountabilityPanel";
import type { Makerspace } from "../panels/shared";
import { ServiceStateList } from "./ServiceStateList";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function wrap(node: ReactNode) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/admin/repairs"]}>{node}</MemoryRouter></QueryClientProvider>);
}
const rows = [
  { subject_type: "machine", subject_id: 12, name: "Laser A", machine_type: "Laser", status: "idle", in_service: true },
  { subject_type: "machine", subject_id: 13, name: "Lathe", machine_type: "Lathe", status: "maintenance", in_service: false },
];

describe("service state (MC6)", () => {
  beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockImplementation(() => new Promise(() => {})); });

  it("takes a covered machine out of service with a reason, without a repair job", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST"
      ? { state: "out_of_service", outage_id: null, affected_bookings: [] } : rows));
    wrap(<ServiceStateList makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "Take out of service" }));
    const submit = screen.getAllByRole("button", { name: "Take out of service" }).at(-1)!;
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "Why is Laser A out of service?" }), { target: { value: "Mirror cracked" } });
    fireEvent.click(submit);
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/service-state", expect.objectContaining({ method: "POST" })));
    const body = JSON.parse(api.staffRequest.mock.calls.find(([, init]) => init?.method === "POST")![1].body);
    expect(body).toEqual({ subject_type: "machine", subject_id: 12, in_service: false, reason: "Mirror cracked" });
  });

  it("brings a machine back in service in one click", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST" ? { state: "in_service", outage_id: null, affected_bookings: [] } : rows));
    wrap(<ServiceStateList makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "Back in service" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/service-state",
      expect.objectContaining({ body: JSON.stringify({ subject_type: "machine", subject_id: 13, in_service: true }) })));
  });

  it("lists the bookings an outage hits, and an old refusal ends when another row opens (screens-04-r2 F5)", async () => {
    const both = rows.map(row => ({ ...row, in_service: true }));
    let answer = () => Promise.reject(new Error("The machine is running a job."));
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? answer() : Promise.resolve(both));
    wrap(<ServiceStateList makerspaceId={4} />);
    const take = async (name: string, index: number) => {
      fireEvent.click((await screen.findAllByRole("button", { name: "Take out of service" }))[index]);
      fireEvent.change(screen.getByRole("textbox", { name: `Why is ${name} out of service?` }), { target: { value: "Broken" } });
    };
    await take("Laser A", 0);
    fireEvent.click(screen.getAllByRole("button", { name: "Take out of service" })[1]);
    expect(await screen.findByText("The machine is running a job.")).toBeVisible();
    await take("Lathe", 2);
    await waitFor(() => expect(screen.queryByText("The machine is running a job.")).toBeNull());
    answer = (() => Promise.resolve({ state: "maintenance", outage_id: null, affected_bookings: [
      { id: 81, starts_at: "2026-12-24T10:00:00Z", ends_at: "2026-12-24T11:00:00Z", status: "confirmed" },
      { id: 82, starts_at: "2026-12-24T12:00:00Z", ends_at: "2026-12-24T13:00:00Z", status: "pending" }] })) as never;
    fireEvent.click(screen.getAllByRole("button", { name: "Take out of service" })[2]);
    expect(await screen.findByText(/#81 · .*\(Confirmed\)/)).toBeVisible();
    expect(screen.getByText(/#82 · .*\(Pending\)/)).toBeVisible();
    expect(screen.getByText(/Their bookers were emailed/)).toBeVisible();
    expect(screen.queryByText(/Only the first/)).toBeNull();
  });

  it("says when the list is cut (screens-04-r2 F5)", async () => {
    api.staffRequest.mockResolvedValue(Array.from({ length: 200 }, (_, index) => ({ ...rows[0], subject_id: index + 1, name: `M${index}` })));
    wrap(<ServiceStateList makerspaceId={4} />);
    expect(await screen.findByText(/Only the first 200 machines are listed/)).toBeVisible();
  });
});

describe("accountability for the Inventory Manager (IN8)", () => {
  beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockImplementation(() => new Promise(() => {})); });

  it("opens the tab for view_inventory but not for a handout-only desk", () => {
    expect(getStaffAccess(["view_inventory", "edit_inventory", "accept_request"], false, false).allowedTabs).toContain("accountability");
    expect(getStaffAccess(["view_inventory", "issue_request"], false, false).allowedTabs).not.toContain("accountability");
  });

  it("shows overdue and repeat damage only, with no restriction tools", async () => {
    api.staffRequest.mockResolvedValue({ overdue: [], problem_reports: [], repeat_offenders: [{ requester_id: 3, username: "asha", damaged: 2, missing: 0, total_issues: 2, total_quantity: 2, access_status: "active" }],
      restrictions: [], anonymous_accountability: null, truncated: { overdue: false, problem_reports: false, repeat_offenders: false } });
    wrap(<AccountabilityPanel makerspace={{ id: 4, slug: "lab", name: "Lab" } as Makerspace} isSuperadmin={false} inventoryView />);
    expect(await screen.findByText("asha")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Problems/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /Restricted/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Restrict/ })).toBeNull();
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import { RequestsHub } from "./RequestsHub";
import type { HubRow, RequestsHub as Hub } from "./requestsHubApi";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const row = (overrides: Partial<HubRow> = {}): HubRow => ({
  type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "", status: "pending_approval",
  created_at: "2026-11-18T10:00:00Z", due_at: null, overdue: false, requester: { id: 3, name: "Grace Hopper" }, assignee: null,
  link: { tab: "requests", filters: { id: "12" } }, quick_actions: ["accept", "reject"], ...overrides,
});
const hub = (rows: HubRow[], extra: Partial<Hub> = {}): Hub => ({
  count: rows.length, next: null, previous: null, page: 1, page_size: 24, results: rows, total: rows.length, errors: [],
  types: [{ key: "loan_request", area: "lending", pending: 1, matching: 1, statuses: ["pending_approval"], has_assignee: false, has_due: false },
    { key: "booking", area: "bookings", pending: 0, matching: 0, statuses: ["pending"], has_assignee: false, has_due: true }],
  ...extra,
});

function show(path = "/m/lab/admin/decisions", client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[path]}><RequestsHub makerspace={{ id: 4, slug: "lab" }} guestOnly={false} singleTenantLocked={false} /></MemoryRouter>
  </QueryClientProvider>);
}

describe("RequestsHub", () => {
  beforeEach(() => { api.staffRequest.mockReset(); });

  it("lists waiting items with their type counts and links each row to its own page", async () => {
    api.staffRequest.mockResolvedValue(hub([row()]));
    const { container } = show();
    const link = await screen.findByRole("link", { name: /Oscilloscope/ });
    expect(link.getAttribute("href")).toContain("/m/lab/admin/requests?id=12");
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspace/4/requests-hub", expect.anything());
    expect(screen.getByRole("tab", { name: /Borrow requests 1/ })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Bookings/ })).not.toBeInTheDocument(); // nothing waiting, not chosen
    expect(screen.getByText("1 waiting")).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("filters by type through the URL-backed tab strip", async () => {
    api.staffRequest.mockResolvedValue(hub([row()]));
    show();
    fireEvent.click(await screen.findByRole("tab", { name: /Borrow requests/ }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspace/4/requests-hub?type=loan_request", expect.anything()));
  });

  it("accepts inline through the bulk route and asks for a reason before rejecting", async () => {
    api.staffRequest.mockImplementation((path: string) => Promise.resolve(path.startsWith("/admin/bulk/") ? { decided: 1, ids: [12] } : hub([row()])));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Accept: Oscilloscope" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/bulk/requests/accept",
      { method: "POST", body: JSON.stringify({ ids: [12], reason: "" }) }));
    fireEvent.click(screen.getByRole("button", { name: "Reject: Oscilloscope" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(await within(dialog).findByText(/Write a reason/)).toBeInTheDocument();
    expect(api.staffRequest).not.toHaveBeenCalledWith("/admin/bulk/requests/reject", expect.anything());
    fireEvent.change(within(dialog).getByRole("textbox", { name: /Reason/ }), { target: { value: "Out of stock" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/bulk/requests/reject",
      { method: "POST", body: JSON.stringify({ ids: [12], reason: "Out of stock" }) }));
  });

  it("invalidates the request queues and inventory after a quick accept reserves stock", async () => {
    api.staffRequest.mockImplementation(async (path: string) =>
      path === "/admin/bulk/requests/accept" ? { decided: 1, ids: [12] } : hub([row()]));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    show(undefined, client);

    fireEvent.click(await screen.findByRole("button", { name: "Accept: Oscilloscope" }));

    await waitFor(() => {
      for (const key of ["pending", "accepted", "active", "request-history", "inventory", "inventory-all", "requests-hub", "dashboard"]) {
        expect(invalidate).toHaveBeenCalledWith({ queryKey: [key, 4] });
      }
    });
  });

  it("spells out overdue in words and shows the type name when a row has no title", async () => {
    api.staffRequest.mockResolvedValue(hub([row({ type: "volunteer_hours", title: "", quick_actions: [], overdue: true,
      due_at: "2026-11-01T10:00:00Z" })]));
    show();
    expect(await screen.findByText("Volunteer hours")).toBeInTheDocument();
    expect(screen.getByText(/Overdue since/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Accept/ })).not.toBeInTheDocument();
  });

  it("names the types that failed to load and keeps the rest", async () => {
    api.staffRequest.mockResolvedValue(hub([row()], { errors: ["booking"] }));
    show();
    expect(await screen.findByText(/Some requests couldn't load: Bookings/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Oscilloscope/ })).toBeInTheDocument();
  });

  it("explains an empty hub and a filtered-out one", async () => {
    api.staffRequest.mockResolvedValue(hub([], { total: 0 }));
    show();
    expect(await screen.findByText(/Nothing is waiting on you/)).toBeInTheDocument();
    api.staffRequest.mockResolvedValue(hub([], { total: 0 }));
    show("/m/lab/admin/decisions?overdue=true");
    expect(await screen.findByText(/Nothing waiting matches these filters/)).toBeInTheDocument();
  });
});

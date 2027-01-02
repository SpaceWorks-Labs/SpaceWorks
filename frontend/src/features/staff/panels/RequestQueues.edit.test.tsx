import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { StaffListContext } from "../StaffListContext";
import { Queues } from "./Queues";

// UI-EDIT-A 1.0.0 (decision 1121): request edits per state. Which edit controls each queue (= request state) offers,
// and what a refused edit says when the request already moved on (409 invalid_transition from the workflow module).
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
vi.mock("./QueuesModals", () => ({ AssignIssueModal: () => null, RejectRequestModal: () => null, ReturnRequestModal: () => null,
  ReturnDueModal: ({ open }: { open: boolean }) => open ? <div role="dialog" aria-label="Set due" /> : null }));
vi.mock("./QueuesAcceptModal", () => ({
  AcceptRequestModal: ({ open, error, onSubmit }: { open: boolean; error: string; onSubmit: (rows: unknown[]) => void }) => open
    ? <div role="dialog" aria-label="Accept"><p>{error}</p><button type="button" onClick={() => onSubmit([])}>Submit accept</button></div> : null,
}));

const item = { id: 1, product_name: "Drill", requested_quantity: 1, accepted_quantity: 1, issued_quantity: 0, storage_location: "" };
const base = { id: 42, requester_username: "ada", requester_display: "Ada", requested_for: "Club", return_due_at: null, return_reminder_sent_at: null, items: [item] };
const empty = { count: 0, results: [] };
function serve(endpoint: string, status: string) {
  request.mockImplementation((path: string) => Promise.resolve(path.includes(endpoint) && !path.includes("overdue=true") ? { count: 1, results: [{ ...base, status }] } : empty));
}
function mount(url: string, actions: string[]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter initialEntries={[url]}><StaffListContext.Provider value={{ ownerName: "Desk", canShare: false, actions }}>
      <Queues makerspace={{ id: 7 } as never} guestOnly={false} />
    </StaffListContext.Provider></MemoryRouter></QueryClientProvider>);
}
async function menuItems() {
  fireEvent.click(await screen.findByRole("button", { name: "More actions for request #42" }));
  // A confirming action carries an ellipsis ("Cancel request…"); compare without it.
  return within(screen.getByRole("menu")).getAllByRole("menuitem").map(node => (node.textContent ?? "").replace(/…$/, ""));
}
beforeEach(() => { request.mockReset(); });

describe("request edit controls per state", () => {
  it("offers no due date on a pending request, whose due date the workflow refuses before acceptance", async () => {
    serve("pending-requests", "pending_approval");
    mount("/admin/requests?queue=pending", ["accept_request", "reject_request", "issue_request"]);
    expect(await menuItems()).not.toContain("Set due");
  });

  it("offers Set due and Cancel on an accepted request to a reviewer", async () => {
    serve("accepted-requests", "accepted");
    mount("/admin/requests?queue=accepted", ["accept_request", "issue_request"]);
    const items = await menuItems();
    expect(items).toContain("Set due");
    expect(items).toContain("Cancel request");
  });

  it("offers Set due on an issued loan, but not Cancel", async () => {
    serve("active-loans", "issued");
    mount("/admin/requests?queue=active", ["accept_request", "issue_request"]);
    const items = await menuItems();
    expect(items).toContain("Set due");
    expect(items).not.toContain("Cancel request");
  });

  it("hides Set due and Cancel from a handover desk without accept_request", async () => {
    serve("active-loans", "issued");
    mount("/admin/requests?queue=active", ["issue_request", "return_request"]);
    const items = await menuItems();
    expect(items).not.toContain("Set due");
    expect(items).not.toContain("Cancel request");
  });

  it("offers nothing to edit on a closed request in history", async () => {
    serve("request-history", "returned");
    mount("/admin/requests?history=true", ["accept_request", "issue_request"]);
    const items = await menuItems();
    expect(items).not.toContain("Set due");
    expect(items).not.toContain("Cancel request");
  });
});

describe("a request that already moved on", () => {
  it("explains a stale accept in plain words and refreshes the queue", async () => {
    let pendingReads = 0;
    request.mockImplementation((path: string) => {
      if (path.endsWith("/accept")) return Promise.reject(new StructuredApiError(409, { code: "invalid_transition", detail: "Invalid request transition." }));
      if (path.includes("pending-requests")) { pendingReads += 1; return Promise.resolve({ count: 1, results: [{ ...base, status: "pending_approval" }] }); }
      return Promise.resolve(empty);
    });
    mount("/admin/requests?queue=pending", ["accept_request", "reject_request"]);
    fireEvent.click((await screen.findAllByRole("button", { name: "Accept" }))[0]);
    const before = pendingReads;
    fireEvent.click(screen.getByRole("button", { name: "Submit accept" }));
    expect(await screen.findByText(/already moved on: someone else may have acted on it/)).toBeInTheDocument();
    expect(screen.queryByText("Invalid request transition.")).not.toBeInTheDocument();
    await waitFor(() => expect(pendingReads).toBeGreaterThan(before));
  });
});

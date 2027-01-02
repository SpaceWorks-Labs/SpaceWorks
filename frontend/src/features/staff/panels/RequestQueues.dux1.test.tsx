import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StaffListContext } from "../StaffListContext";
import { Queues } from "./Queues";
import { requestQueueQuery } from "./requestQueueApi";
import { effectiveOrdering, requestTabHref } from "./requestTabs";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
vi.mock("./QueuesModals", () => ({ AssignIssueModal: () => null, RejectRequestModal: () => null, ReturnDueModal: () => null, ReturnRequestModal: () => null }));
vi.mock("./QueuesAcceptModal", () => ({ AcceptRequestModal: () => null }));
const empty = { count: 0, results: [] };
const late = { id: 42, requester_username: "ada", requester_display: "Ada", status: "issued", requested_for: "Robotics club",
  requester_contact_email: "ada@example.test", return_due_at: "2020-01-01T10:00:00Z", return_reminder_sent_at: null,
  items: [{ id: 1, product_id: 5, product_name: "Drill", requested_quantity: 1, accepted_quantity: 1, issued_quantity: 1, storage_location: "B3" }] };
const calls = (fragment: string) => request.mock.calls.map(([path]) => path as string).filter(path => path.includes(fragment));
function Location() { return <output data-testid="location">{useLocation().search}</output>; }
function mount(url: string, actions = ["accept_request", "issue_request", "return_request", "upload_evidence"]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[url]}><StaffListContext.Provider value={{ ownerName: "Desk", canShare: false, actions }}>
      <Queues makerspace={{ id: 7 } as never} guestOnly={false} /><Location />
    </StaffListContext.Provider></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); request.mockResolvedValue(empty); });

describe("DEEP-UX-1 request queues", () => {
  it("badges the Overdue tab and opens it on the shared page-one query, most overdue first", async () => {
    request.mockImplementation((path: string) => Promise.resolve(path.includes("overdue=true") ? { count: 3, results: [late] } : empty));
    mount("/admin/requests?queue=pending");
    expect(await screen.findByRole("link", { name: "Overdue 3" })).toBeVisible();
    fireEvent.click(screen.getByRole("link", { name: "Overdue 3" }));
    expect(await screen.findByText("Robotics club")).toBeVisible();
    expect(screen.getByText(/Past their return date/)).toBeVisible();
    const overdue = calls("active-loans?overdue=true");
    expect(new Set(overdue).size).toBe(1);
    expect(overdue[0]).toContain("ordering=return_due_at");
  });
  it("offers the borrower's email from an overdue row", async () => {
    request.mockImplementation((path: string) => Promise.resolve(path.includes("overdue=true") ? { count: 1, results: [late] } : empty));
    mount("/admin/requests?queue=overdue");
    await screen.findByText("Robotics club");
    fireEvent.click(screen.getByRole("button", { name: "More actions for request #42" }));
    expect(screen.getByRole("menuitem", { name: /Email the borrower/ })).toHaveAttribute("href", expect.stringContaining("mailto:ada@example.test"));
  });
  it("narrows history by status with a removable chip and sorts it by recently closed", async () => {
    mount("/admin/requests?queue=history&status=closed_with_issue");
    await waitFor(() => expect(calls("request-history?status=closed_with_issue")).not.toHaveLength(0));
    expect(calls("request-history?")[0]).toContain("ordering=-updated_at");
    fireEvent.click(await screen.findByRole("button", { name: "Remove status Closed with issue" }));
    await waitFor(() => expect(screen.getByTestId("location").textContent).not.toContain("status="));
  });
  it("keeps the item filter across tabs but drops a queue-only status", async () => {
    mount("/admin/requests?queue=history&status=returned&item=5&itemName=Drill");
    expect(await screen.findByRole("button", { name: "Remove item Drill" })).toBeVisible();
    await waitFor(() => expect(calls("request-history?")[0]).toContain("product=5"));
    fireEvent.click(screen.getByRole("link", { name: "Active loans" }));
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("queue=active"));
    const url = screen.getByTestId("location").textContent!;
    expect(url).toContain("item=5"); expect(url).not.toContain("status=");
  });
});

describe("request queue query helpers", () => {
  it("sends only the filters a queue can take", () => {
    expect(requestQueueQuery("pending", { status: "returned", due: "today", product: "5" })).toBe("product=5");
    expect(requestQueueQuery("overdue", { status: "partially_returned" })).toBe("overdue=true&status=partially_returned");
    expect(requestQueueQuery("active", { due: "soon", createdAfter: "2026-01-01" })).toBe("created_after=2026-01-01&due=soon");
    expect(requestQueueQuery("history", { product: "abc" })).toBe("");
  });
  it("falls back to each queue's own sort and drops a sort the target tab lacks", () => {
    expect(effectiveOrdering("history", "")).toBe("-updated_at");
    expect(effectiveOrdering("overdue", "-created_at")).toBe("return_due_at");
    const url = new URL(requestTabHref("/admin/requests", "?queue=history&ordering=-updated_at&status=returned&due=today&item=5", "pending"), "https://x.test");
    expect(Object.fromEntries(url.searchParams)).toEqual({ queue: "pending", item: "5" });
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StaffListContext } from "../../StaffListContext";
import { HandoverConsole } from "./HandoverConsole";
const { request, notify, staffGet } = vi.hoisted(() => ({ request: vi.fn(), notify: vi.fn(), staffGet: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../../lib/api")), staffRequest: request }));
vi.mock("../../../../components/ui/toastStore", () => ({ toast: notify }));
// The finished-jobs list is the standard page envelope (decision 2096): 30 waiting, 24 a page, 7 unpaid on
// every page (the server's counts). The server narrows by `q`, so this stand-in does too (paged-lists-r1).
vi.mock("../shared", () => ({ useStaffGet: (...args: unknown[]) => {
  staffGet(...args);
  const term = new URL(String(args[1]), "http://test").searchParams.get("q")?.toLowerCase() ?? "";
  const rows = [
    { id: 5, title: "Drill mount", requester_name: "Ada", completed_at: new Date(Date.now() - 86_400_000).toISOString(), machine: { name: "Printer" },
      payment: { id: 90, subject_type: "machine_service_request", status: "pending", amount: "12.00", currency: "usd" } },
    { id: 6, title: "Gear", requester_name: "Jo", payment: null, completed_at: new Date(Date.now() - 20 * 86_400_000).toISOString() },
    { id: 7, title: "Bracket", requester_name: "Kit", completed_at: new Date(Date.now() - 86_400_000).toISOString(),
      payment: { id: 91, subject_type: "machine_service_request", status: "canceled", amount: "10.00", currency: "usd" } },
  ].filter(row => row.requester_name.toLowerCase().includes(term));
  return { data: { count: 30, next: "p2", previous: null, results: rows, counts: { statuses: { completed: 30 }, total: 30, unpaid: 7 },
    search_incomplete: term === "zebedee" || term === "ada" },
    isLoading: false, isError: false };
} }));
beforeEach(() => { request.mockReset(); request.mockResolvedValue({}); notify.mockReset(); });

function mount(actions: string[] = ["collect_service_request"]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>
    <StaffListContext.Provider value={{ ownerName: "desk", canShare: false, actions, makerspace: { id: 1 } }}>
      <HandoverConsole makerspaceId={1} enabled />
    </StaffListContext.Provider></QueryClientProvider>);
  return { invalidate };
}

it("searches requesters on the server, shows unpaid money, and hands over through the collect dialog (MC3)", async () => {
  const { invalidate } = mount();
  expect(screen.getByRole("heading", { name: "Ready to collect", level: 1 })).toBeVisible();
  // UX-B P2: money goes through the shared formatMoney ("$12.00"), not the old ad hoc "USD 12.00".
  expect(screen.getByText("Unpaid $12.00")).toBeVisible();
  fireEvent.change(screen.getByRole("searchbox", { name: "Search by requester" }), { target: { value: "Ada" } });
  // The search runs on the server over every page (paged-lists-r1 F1).
  await waitFor(() => expect(screen.queryByText("Gear")).toBeNull());
  expect(staffGet).toHaveBeenLastCalledWith(["machine-service-handover", 1, "Ada", 1],
    "/admin/makerspaces/1/machine-service/requests?status=completed&counts=true&q=Ada&page=1", true);
  fireEvent.click(screen.getByRole("button", { name: "Hand over" }));
  fireEvent.change(screen.getByRole("textbox", { name: /Pickup code/ }), { target: { value: " 4821 " } });
  fireEvent.change(screen.getByRole("textbox", { name: /Collected by/ }), { target: { value: "Sam" } });
  fireEvent.click(screen.getByRole("button", { name: "Mark collected" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/machine-service/requests/5/collect",
    { method: "POST", body: JSON.stringify({ pickup_code: "4821", collector_name: "Sam" }) }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-service-handover", 1] }));
  expect(notify).toHaveBeenCalledWith("Handed to Ada.");
});

it("says the charge is due when pay-before-pickup refuses, and offers no cash button without authority", async () => {
  const { StructuredApiError } = await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api");
  request.mockRejectedValueOnce(new StructuredApiError(409, { detail: "This job's charge must be settled before pickup.", code: "payment_due" }));
  mount();
  fireEvent.click(screen.getAllByRole("button", { name: "Hand over" })[0]);
  fireEvent.click(screen.getByRole("button", { name: "Mark collected" }));
  expect(await screen.findByText(/must be paid before pickup/)).toBeVisible();
  expect(screen.queryByText(/may have been handed over already/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Mark offline" })).toBeNull();
});

it("lets a desk holding record_payment record the job's cash on the row", () => {
  mount(["collect_service_request", "record_payment"]);
  expect(screen.getByRole("button", { name: "Mark offline" })).toBeVisible();
  // Waiving forgives debt: subject authority (manage_machines) only.
  expect(screen.queryByRole("button", { name: "Payment actions" })).toBeNull();
});

it("offers Not collected only after 14 days and posts the uncollected action", async () => {
  mount();
  expect(screen.queryByRole("button", { name: "More for Drill mount" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "More for Gear" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Mark not collected" }));
  fireEvent.click(screen.getByRole("button", { name: "Mark not collected" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/machine-service/requests/6/uncollected", { method: "POST", body: "{}" }));
});

it("refreshes the job board, the job lists and the Pickups count after a hand-over or Not collected (UX-B P2 stale lists)", async () => {
  const { invalidate } = mount();
  fireEvent.click(screen.getByRole("button", { name: "More for Gear" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Mark not collected" }));
  fireEvent.click(screen.getByRole("button", { name: "Mark not collected" }));
  await waitFor(() => expect(notify).toHaveBeenCalledWith("Marked not collected. The member has been told."));
  for (const queryKey of [["machine-service-handover", 1], ["machine-job-board", 1], ["machine-service-requests", 1], ["dashboard", 1]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("reads one page of finished jobs, counts every page and pages through the rest (decision 2096)", () => {
  staffGet.mockReset();
  mount();
  expect(staffGet).toHaveBeenLastCalledWith(["machine-service-handover", 1, "", 1],
    "/admin/makerspaces/1/machine-service/requests?status=completed&counts=true&page=1", true);
  expect(screen.getByText("Waiting").parentElement).toHaveTextContent("30");
  // Unpaid is the server's count over every page, not the one unpaid row loaded here.
  expect(screen.getByText("Unpaid").parentElement).toHaveTextContent("7");
  const pager = screen.getByRole("navigation", { name: "Pagination" });
  expect(pager).toHaveTextContent("Page 1 of 2");
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(staffGet).toHaveBeenLastCalledWith(["machine-service-handover", 1, "", 2],
    "/admin/makerspaces/1/machine-service/requests?status=completed&counts=true&page=2", true);
});

it("shows no Unpaid pill for a cancelled charge: it is not owed (paged-lists-r2 F2)", () => {
  mount(["collect_service_request", "record_payment"]);
  expect(screen.getByText("Bracket")).toBeVisible();
  expect(screen.queryByText("Unpaid $10.00")).toBeNull();
  expect(screen.getAllByText(/^Unpaid \$/)).toHaveLength(1); // the pending $12.00 charge only
  expect(screen.getAllByRole("button", { name: "Mark offline" })).toHaveLength(1);
});

it("says when the server could not check every requester-name match, above the rows, and only then (paged-lists-r3 F1, r4)", async () => {
  mount();
  expect(screen.queryByText(/Too many jobs match this name/)).toBeNull();
  const search = screen.getByRole("searchbox", { name: "Search by requester" });
  fireEvent.change(search, { target: { value: "Ada" } });
  const notice = (await screen.findByText(/^Too many jobs match this name to check them all/)).closest("[role=status]");
  expect(notice).not.toBeNull();
  // r4: the notice sits above the list, so a full page cannot look complete.
  expect(notice!.compareDocumentPosition(screen.getByText("Drill mount")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  // A capped search that leaves no rows still says so, beside the filtered-empty state.
  fireEvent.change(search, { target: { value: "zebedee" } });
  expect(await screen.findByText("No jobs match this requester. Try another name.")).toBeVisible();
  expect(screen.getByText(/^Too many jobs match this name to check them all/).closest("[role=status]")).not.toBeNull();
  fireEvent.change(search, { target: { value: "Kit" } });
  await waitFor(() => expect(screen.queryByText(/Too many jobs match this name/)).toBeNull());
  expect(screen.getByText("Bracket")).toBeVisible();
});

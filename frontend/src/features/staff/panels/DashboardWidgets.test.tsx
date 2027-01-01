import { setRouteSessionContext } from "../../../lib/api/sessionContext";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { DashboardPanel } from "./DashboardPanel";
// A real audit page; `backend/tests/answer_contracts/test_small_answers.py` proves it.
import auditPage from "../../../../../backend/tests/answer_contracts/fixtures/audit-log-page.json";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
const makerspace = { id: 3, name: "Lab", slug: "lab", public_code: "lab", telegram_group_chat_id: "",
  frontend_domain: null, hidden_from_central_directory: false };
const page = { count: 0, next: null, previous: null, results: [] };
beforeEach(() => { setRouteSessionContext("person");
  request.mockReset();
  request.mockImplementation(async (path: string) => path.endsWith("dashboard") ? { scope_mode: "full" } : page);
});
function show(actions?: string[], allowedTabs?: string[]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><DashboardPanel makerspace={makerspace} canManageMakerspace={false} actions={actions} allowedTabs={allowedTabs} /></MemoryRouter>
  </QueryClientProvider>);
}
it("fails closed without explicit authority and never fetches unpermitted widgets", async () => {
  show(undefined, ["audit", "requests"]);
  await waitFor(() => expect(screen.queryByRole("status", { name: "Loading content" })).toBeNull());
  expect(request).toHaveBeenCalledTimes(1);
  expect(screen.queryByText("Recent activity")).toBeNull();
  expect(screen.queryByText("Due within 3 days")).toBeNull();
});
it.each([["manage_bookings"], ["accept_request", "view_inventory"]])("does not fetch due loans for %s", async (...actions) => {
  show(actions, ["requests", "bookings"]);
  await waitFor(() => expect(screen.queryByRole("status", { name: "Loading content" })).toBeNull());
  expect(request.mock.calls.some(([path]) => path.includes("active-loans"))).toBe(false);
});
it("shows projected audit fields without metadata and links to the scoped audit tab", async () => {
  request.mockImplementation(async (path: string) => path.endsWith("dashboard") ? { scope_mode: "full" }
    : { ...page, results: [{ id: 1, actor_display: "Priya", action_label: "Request issued", created_at: new Date().toISOString(), meta: { secret: "never render" } }] });
  show(["view_audit"], ["audit"]);
  expect(await screen.findByText(/Request issued/)).toBeVisible();
  expect(screen.queryByText(/never render/)).toBeNull();
  expect(screen.getByRole("link", { name: "See all activity →" })).toHaveAttribute("href", "/m/lab/admin/audit");
});
it("links an activity row to its record when the server sends one (api-contract F8)", async () => {
  request.mockImplementation(async (path: string) => path.endsWith("dashboard") ? { scope_mode: "full" } : auditPage);
  show(["view_audit"], ["audit"]);
  expect(await screen.findByRole("link", { name: auditPage.results[0].action_label })).toHaveAttribute("href", auditPage.results[0].target_link.path);
});
it("loads due loans with the existing active prefix and deep links to the active tab", async () => {
  request.mockImplementation(async (path: string) => path.endsWith("dashboard") ? { scope_mode: "full" } : !path.includes("due=today") ? page
    : { ...page, results: [{ id: 42, requester_username: "Meera", return_due_at: new Date(Date.now() + 86400000).toISOString(), items: [] }] });
  show(["issue_request"], ["requests"]);
  expect(await screen.findByRole("link", { name: /Meera/ })).toHaveAttribute("href", "/m/lab/admin/requests?queue=active&ordering=return_due_at&id=42");
  expect(request).toHaveBeenCalledWith("/admin/makerspace/3/active-loans?due=today&page=1&page_size=5&ordering=return_due_at");
});
it("quick add reuses existing creation targets and supports closing the chooser", async () => {
  show(["edit_inventory", "manage_events"], ["inventory", "events"]);
  fireEvent.click(screen.getByRole("button", { name: "Quick add" }));
  expect(screen.getByRole("dialog", { name: "Quick add" })).toBeVisible();
  expect(screen.getByRole("link", { name: "New item" })).toHaveAttribute("href", "/m/lab/admin/inventory?create=item");
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
it("still shows a loan due soon when many are overdue (screens-02a F6)", async () => {
  const loan = (id: number, name: string, days: number) => ({ id, requester_username: name, return_due_at: new Date(Date.now() + days * 86400000).toISOString(), items: [] });
  request.mockImplementation(async (path: string) => path.endsWith("dashboard") ? { scope_mode: "full" }
    : path.includes("overdue=true") ? { ...page, count: 30, results: [1, 2, 3, 4, 5].map(id => loan(id, `Late ${id}`, -id)) }
    : path.includes("due=soon") ? { ...page, count: 1, results: [loan(42, "Meera", 2)] } : page);
  show(["issue_request"], ["requests"]);
  expect(await screen.findByRole("link", { name: /Meera/ })).toBeVisible();
  expect(screen.queryByText("Nothing needs you right now.")).toBeNull();
});

it("names a recent entry a move brought without its name apart from the system's own (2445)", async () => {
  const entry = (id: number, action_label: string, actor_display: string | null, actor_not_carried = false) =>
    ({ id, action_label, actor_display, actor_not_carried, created_at: new Date().toISOString(), target_link: null });
  request.mockImplementation(async (path: string) => path.endsWith("dashboard") ? { scope_mode: "full" } : { ...page, results: [
    entry(1, "Imported entry", null, true), entry(2, "System entry", null), entry(3, "Own entry", "Priya")] });
  show(["view_audit"], ["audit"]);
  for (const [label, actor] of [["Imported entry", "Name not carried over by the move"], ["System entry", "Space Works"], ["Own entry", "Priya"]]) {
    expect((await screen.findByText(label)).closest("li")).toHaveTextContent(actor);
  }
});

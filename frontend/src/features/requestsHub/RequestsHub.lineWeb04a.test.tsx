/** line-web-04a P3-F1: after Back/Forward the search box shows the URL's search, not the old text. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { RequestsHub } from "./RequestsHub";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function GoTo({ to }: { to: string }) {
  const navigate = useNavigate();
  return <button type="button" onClick={() => navigate(to)}>go</button>;
}

it("empties the search box when the URL loses its search", async () => {
  api.staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, page: 1, page_size: 24, results: [], total: 0, errors: [], types: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/admin/decisions?q=abc"]}>
      <GoTo to="/m/lab/admin/decisions" />
      <RequestsHub makerspace={{ id: 4, slug: "lab" }} guestOnly={false} singleTenantLocked={false} />
    </MemoryRouter>
  </QueryClientProvider>);
  const box = await screen.findByRole("searchbox", { name: "Search requests" }).catch(() => screen.getByLabelText("Search requests"));
  expect(box).toHaveValue("abc");
  fireEvent.click(screen.getByRole("button", { name: "go" }));
  await waitFor(() => expect(screen.getByLabelText("Search requests")).toHaveValue(""));
  // The cleared box must not write the old search back into the URL.
  await new Promise(resolve => setTimeout(resolve, 400));
  expect(screen.getByLabelText("Search requests")).toHaveValue("");
});

const toastSpy = vi.hoisted(() => vi.fn());
vi.mock("../../components/ui/toastStore", async original => ({ ...(await original<object>()), toast: toastSpy }));

/** line-web-04a P3-F2: the success toast survives the decided row leaving the list. */
it("confirms an inline accept even though the accepted row leaves the list", async () => {
  const waiting = { type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "", status: "pending_approval",
    created_at: "2026-11-18T10:00:00Z", due_at: null, overdue: false, requester: { id: 3, name: "Grace Hopper" }, assignee: null,
    link: { tab: "requests", filters: { id: "12" } }, quick_actions: ["accept"] };
  let decided = false;
  api.staffRequest.mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/bulk/")) { decided = true; return { decided: 1, ids: [12] }; }
    const results = decided ? [] : [waiting];
    return { count: results.length, next: null, previous: null, page: 1, page_size: 24, results, total: results.length, errors: [], types: [] };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/admin/decisions"]}>
      <RequestsHub makerspace={{ id: 4, slug: "lab" }} guestOnly={false} singleTenantLocked={false} />
    </MemoryRouter>
  </QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Accept: Oscilloscope" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Accept: Oscilloscope" })).toBeNull());
  await waitFor(() => expect(toastSpy).toHaveBeenCalledTimes(1));
  expect(toastSpy.mock.calls[0][0]).toMatch(/Oscilloscope\. Done\./);
});

/** P3-F2, deterministic: the row is gone before the server answers (refetch, filter change, navigation). */
it("still confirms the decision when the row unmounted before the answer came back", async () => {
  toastSpy.mockReset();
  const waiting = { type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "", status: "pending_approval",
    created_at: "2026-11-18T10:00:00Z", due_at: null, overdue: false, requester: { id: 3, name: "Grace Hopper" }, assignee: null,
    link: { tab: "requests", filters: { id: "12" } }, quick_actions: ["accept"] };
  let answer: (value: unknown) => void = () => undefined;
  api.staffRequest.mockImplementation((path: string) => path.startsWith("/admin/bulk/")
    ? new Promise(resolve => { answer = resolve; })
    : Promise.resolve({ count: 1, next: null, previous: null, page: 1, page_size: 24, results: [waiting], total: 1, errors: [], types: [] }));
  const view = render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/admin/decisions"]}>
      <RequestsHub makerspace={{ id: 4, slug: "lab" }} guestOnly={false} singleTenantLocked={false} />
    </MemoryRouter>
  </QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Accept: Oscilloscope" }));
  await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/bulk/requests/accept", expect.anything()));
  view.unmount();
  answer({ decided: 1, ids: [12] });
  await waitFor(() => expect(toastSpy).toHaveBeenCalledTimes(1));
});

it("keeps the rows and says the list is old when a refresh fails (screens-08 F33)", async () => {
  const { StructuredApiError } = await import("../../lib/api/errors");
  const row = { type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "", status: "pending_approval",
    created_at: "2026-11-18T10:00:00Z", due_at: null, overdue: false, requester: { id: 3, name: "Grace Hopper" }, assignee: null,
    link: { tab: "requests", filters: { id: "12" } }, quick_actions: [] };
  api.staffRequest.mockReset().mockResolvedValue({ count: 1, next: null, previous: null, page: 1, page_size: 24, results: [row], total: 1, errors: [], types: [] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/admin/decisions"]}>
    <RequestsHub makerspace={{ id: 4, slug: "lab" }} guestOnly={false} singleTenantLocked={false} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("Oscilloscope")).toBeVisible();
  api.staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Unavailable" }));
  await client.invalidateQueries();
  expect(await screen.findByText(/Couldn't refresh/)).toBeVisible();
  expect(screen.getByText("Oscilloscope")).toBeVisible();
});

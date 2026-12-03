import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { MemoryRouter } from "react-router-dom";
import { apiError, NetworkError } from "../../../lib/api/errors";
import { RequestsHubRow } from "../RequestsHubRow";
import type { HubRow } from "../requestsHubApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest }));
beforeEach(() => { staffRequest.mockReset(); });
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });

const row: HubRow = {
  type: "loan_request", area: "lending", id: "12", title: "Oscilloscope", subtitle: "",
  status: "pending_approval", created_at: "2026-11-18T10:00:00Z", due_at: null, overdue: false,
  requester: null, assignee: null, link: { tab: "requests", filters: { id: "12" } }, quick_actions: ["accept", "reject"],
};

function show() {
  const cache = client();
  render(<QueryClientProvider client={cache}><MemoryRouter><RequestsHubRow row={row} makerspaceId={4}
    routing={{ slug: "lab", guestOnly: false, singleTenantLocked: false }} onOnlyRequester={vi.fn()} /></MemoryRouter></QueryClientProvider>);
  return cache;
}

it("retries an unavailable quick acceptance with the original request", async () => {
  staffRequest.mockRejectedValueOnce(apiError(503, { code: "service_unavailable", detail: "Requests are unavailable." }))
    .mockResolvedValue({ decided: 1, ids: [12] });
  const cache = show();
  fireEvent.click(screen.getByRole("button", { name: "Accept: Oscilloscope" }));
  expect(await screen.findByText("Requests are unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  const call = ["/admin/bulk/requests/accept", { method: "POST", body: '{"ids":[12],"reason":""}' }];
  expect(staffRequest.mock.calls).toEqual([call, call]);
});

it("retries a network failure inside the rejection dialog using the submitted reason", async () => {
  staffRequest.mockRejectedValueOnce(new NetworkError()).mockResolvedValue({ decided: 1, ids: [12] });
  show();
  fireEvent.click(screen.getByRole("button", { name: "Reject: Oscilloscope" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Reason" }), { target: { value: "No stock" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
  expect(await within(dialog).findByText("We couldn't reach the server. Check your connection, then try again.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  const call = ["/admin/bulk/requests/reject", { method: "POST", body: '{"ids":[12],"reason":"No stock"}' }];
  expect(staffRequest.mock.calls).toEqual([call, call]);
});

it("keeps Retry off a typed quick-decision refusal", async () => {
  staffRequest.mockRejectedValue(apiError(403, { code: "permission_denied", detail: "You do not have permission to perform this action." }));
  const cache = show();
  fireEvent.click(screen.getByRole("button", { name: "Accept: Oscilloscope" }));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith("/admin/bulk/requests/accept", { method: "POST", body: '{"ids":[12],"reason":""}' });
});

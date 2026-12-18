import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { BulkDecisionBar } from "../BulkDecisionBar";

type Result = { decided: number; ids: number[] };
const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init: RequestInit) => Promise<Result>>() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest: request }));

const rows = [{ id: 1, label: "Request 1" }, { id: 2, label: "Request 2" }];
const decisions = [{ key: "accept", label: "Accept" }, { key: "reject", label: "Reject", danger: true, needsReason: true }];
const path = (key: string) => `/admin/bulk/requests/${key}`;
const result = { decided: 2, ids: [1, 2] };
const reasonLabel = "Reason (shown to the person; needed to decline)";

beforeEach(() => { request.mockReset(); });

function prepare() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const refresh = vi.fn<() => void>();
  render(<QueryClientProvider client={client}>
    <BulkDecisionBar title="Decide several requests" rows={rows} decisions={decisions} path={path} onDone={refresh} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all 2" }));
  return { client, refresh };
}

function confirmReject(reason: string) {
  fireEvent.change(screen.getByRole("textbox", { name: reasonLabel }), { target: { value: reason } });
  fireEvent.click(screen.getByRole("button", { name: "Reject… (2)" }));
  const dialog = screen.getByRole("dialog", { name: "Reject 2 selected?" });
  expect(dialog).toHaveAccessibleDescription("All 2 selected are decided together, and this cannot be undone from here.");
  const confirm = within(dialog).getByRole("button", { name: "Reject (2)" });
  expect(request).not.toHaveBeenCalled();
  return confirm;
}

const accept = () => screen.getByRole("button", { name: "Accept (2)" });
const acceptWrite = [path("accept"), { method: "POST", body: JSON.stringify({ ids: [1, 2], reason: "" }) }];

it.each(["accept", "reject"])("posts one %s batch while pending and refreshes only on success", async key => {
  let finish!: (value: Result) => void;
  request.mockReturnValue(new Promise(resolve => { finish = resolve; }));
  const { refresh } = prepare();
  const confirm = key === "reject" ? confirmReject("  Closed for maintenance  ") : accept();
  fireEvent.click(confirm);
  await waitFor(() => expect(confirm).toBeDisabled());
  if (key === "reject") {
    expect(within(screen.getByRole("dialog", { name: "Reject 2 selected?" })).getByRole("button", { name: "Cancel" })).toBeDisabled();
  }
  fireEvent.click(confirm);
  expect(refresh).not.toHaveBeenCalled();
  await act(async () => { finish(result); });
  expect(await screen.findByText("Done: 2 decided.")).toBeVisible();
  expect(refresh).toHaveBeenCalledOnce();
  expect(request.mock.calls).toEqual([[path(key), { method: "POST",
    body: JSON.stringify({ ids: [1, 2], reason: key === "reject" ? "Closed for maintenance" : "" }),
  }]]);
});

const hidden = "This item doesn't exist or you can't access it.";
it.each([
  { status: 403, code: "permission_denied", kind: "actor", body: { detail: "You do not have permission to perform this action." }, copy: "You do not have permission to perform this action." },
  { status: 404, code: "not_found", kind: "actor", body: { detail: "Not found." }, copy: hidden },
  { status: 404, code: "module_disabled", kind: "actor", body: { module: "request_workflow", detail: "request_workflow is turned off for this makerspace." }, copy: "request_workflow is turned off for this makerspace." },
  { status: 409, code: "bulk_failed", kind: "stale row", body: { failed_id: 2, cause: { detail: "Request is no longer pending." } }, copy: "Nothing was changed. Request 2 could not be decided: Request is no longer pending. Untick it and try again." },
  { status: 409, code: "bulk_failed", kind: "hidden row", body: { failed_id: 2, cause: "not_found" }, copy: `Nothing was changed. Request 2 could not be decided: ${hidden} Untick it and try again.` },
])("keeps the batch selected on $kind refusal $status $code without Retry", async ({ status, code, body, copy }) => {
  request.mockRejectedValue(new StructuredApiError(status, { ...body, code }));
  const { client, refresh } = prepare();
  fireEvent.click(accept());
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "Select all 2" })).toBeChecked();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(refresh).not.toHaveBeenCalled();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(request.mock.calls).toEqual([acceptWrite]);
});

it("puts a server reason refusal on the reason field", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { reason: ["A reason is required for this decision."] }));
  const { client, refresh } = prepare();
  fireEvent.click(confirmReject("Needs approval"));
  const copy = "A reason is required for this decision.";
  expect(await screen.findByText(copy)).toBeVisible();
  const reason = screen.getByRole("textbox", { name: reasonLabel });
  expect(reason).toHaveAccessibleDescription(copy);
  expect(reason).toHaveValue("Needs approval");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(refresh).not.toHaveBeenCalled();
  expect(request.mock.calls).toEqual([[path("reject"), { method: "POST", body: JSON.stringify({ ids: [1, 2], reason: "Needs approval" }) }]]);
});

it("offers Retry for a batch outage and resends the confirmed payload", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Batch decisions are temporarily unavailable." }))
    .mockResolvedValueOnce(result);
  const { client } = prepare();
  fireEvent.click(accept());
  expect(await screen.findByText("Batch decisions are temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Done: 2 decided.")).toBeVisible();
  expect(request.mock.calls).toEqual([acceptWrite, acceptWrite]);
});
